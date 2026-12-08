"""Foreground dry-run strategy command."""

from __future__ import annotations

import re
from collections import defaultdict
from contextlib import nullcontext
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from time import perf_counter, sleep, time
from typing import TYPE_CHECKING, Literal

import click
from rich import box
from rich.console import Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from bot.core.console import console
from bot.services.mt5 import MT5ServiceError
from bot.services.strategy import (
    ACTIVE_VOTE_THRESHOLD,
    HISTORY_COUNT,
    Breakout,
    evaluate_all,
    vote_counts,
    vote_direction,
)
from bot.services.strategy_execution import StrategyExecution
from bot.services.strategy_selection import EntryWatch, select_rule
from bot.services.timeframe import Timeframe

from .mt5.order import connection

if TYPE_CHECKING:
    from bot.core.settings import Settings
    from bot.services.mt5 import MT5Service
    from bot.services.strategy import Decision


COMPACT_WIDTH = 72


def check_quote(
    signal: Breakout, bid: Decimal, ask: Decimal, settings: Settings
) -> str:
    price = ask if signal.side == "buy" else bid
    deviation = abs(price - signal.entry)
    spread = ask - bid
    if spread > settings.MAX_SPREAD:
        return "Spread too wide"
    if deviation > settings.MAX_ENTRY_DEVIATION:
        return "Entry too far"
    valid_levels = (
        signal.stop < bid and ask < signal.target
        if signal.side == "buy"
        else signal.target < bid and ask < signal.stop
    )
    if not valid_levels:
        return "Outside SL/TP"
    return "Passed"


def vote_summary(buys: int, sells: int, total: int, settings: Settings) -> str:
    if not total:
        return "No enabled strategies"
    counts = f"BUY {buys}   SELL {sells}   Abstain {total - buys - sells}"
    if settings.STRATEGY_CONSENSUS_ENTRY and not settings.STRATEGY_IGNORE_ABSTAINS:
        return f"{counts}   Need {total * ACTIVE_VOTE_THRESHOLD // 100 + 1} of {total}"
    if not settings.STRATEGY_IGNORE_ABSTAINS:
        return f"{counts}   Need {total // 2 + 1} of {total}"
    active = buys + sells
    if not active:
        return f"{counts}\nNo active votes"
    return (
        f"{counts}\nActive votes · BUY {buys / active:.2%}   SELL {sells / active:.2%}"
        f"   Need >{ACTIVE_VOTE_THRESHOLD}%"
    )


def report(
    last_bar: int,
    decisions: list[Decision],
    service: MT5Service,
    settings: Settings,
    elapsed: float,
    *,
    execution: str | None = None,
    timeframe: Timeframe = Timeframe.M1,
    selection: str = "",
) -> Group:
    closed = datetime.fromtimestamp(
        last_bar + timeframe.seconds - settings.mt5_quote_utc_offset_seconds,
        UTC,
    )
    signals = [d for d in decisions if d.signal]
    mode = "Demo execution" if execution is not None else "Dry run"
    header = Text(f"{settings.MT5_SYMBOL}  ·  {timeframe.name}  ·  {mode}")
    header.append(f"\n{selection}")
    if execution is not None:
        header.append(f"\nMT5 · {execution}", style="bold")
    header.append(f"\nCandle closed {closed:%Y-%m-%d %H:%M} UTC")
    header.append(
        f"\n{len(decisions)} strategies   {len(signals)} candidates   "
        f"Scan {elapsed:.1f} ms",
        style="dim",
    )
    buys, sells = vote_counts(decisions)
    header.append("\n" + vote_summary(buys, sells, len(decisions), settings))
    parts: list[Panel | Text | Table] = [
        Panel(header, title="Strategy monitor", title_align="left", border_style="cyan")
    ]
    if signals:
        parts.extend(signal_table(signals, service, settings))

    statuses: dict[str, list[str]] = defaultdict(list)
    for decision in decisions:
        if decision.signal is None:
            statuses[decision.status].append(decision.name)
    if statuses:
        table = Table(box=box.SIMPLE, expand=True, show_edge=False, padding=(0, 1))
        table.add_column("Status", style="bold", max_width=19)
        table.add_column("Strategies", ratio=1)
        for status, names in statuses.items():
            label = {"waiting for consecutive bars": "Warming up"}.get(
                status, status.capitalize()
            )
            table.add_row(
                f"{label} ({len(names)})", Text(", ".join(names), style="dim")
            )
        return Group(*parts, table)
    return Group(*parts)


def signal_table(
    signals: list[Decision],
    service: MT5Service,
    settings: Settings,
) -> tuple[Text, Table]:
    table = Table(box=box.SIMPLE, expand=True, show_edge=False, padding=(0, 1))
    table.add_column("Strategy", ratio=2)
    table.add_column("Side")
    compact = console.width < COMPACT_WIDTH
    if compact:
        table.add_column("Levels", ratio=2)
    else:
        for label in ("Entry", "Stop", "Target"):
            table.add_column(label, justify="right")
    table.add_column("Quote check", ratio=2)
    try:
        tick = service.fresh_quote(settings)
    except MT5ServiceError as exc:
        quote = None
        summary = Text(f"Quote unavailable · {exc}", style="yellow")
    else:
        bid, ask = Decimal(str(tick["bid"])), Decimal(str(tick["ask"]))
        quote = bid, ask
        age = time() + settings.mt5_quote_utc_offset_seconds - tick["time_msc"] / 1000
        summary = Text(
            f"Bid {bid}   Ask {ask}   Spread {ask - bid}   Quote age {age:.2f}s"
        )
    for decision in signals:
        signal = decision.signal
        if signal is None:
            continue
        buy = signal.side == "buy"
        side = Text(signal.side.upper(), style="bold green" if buy else "bold red")
        price = signal.entry if quote is None else quote[1 if buy else 0]
        signal = replace(signal, target=price + 2 * (price - signal.stop))
        check = Text("Unavailable", style="yellow")
        if quote is not None:
            bid, ask = quote
            status = check_quote(signal, bid, ask, settings)
            check = Text(status, style="green" if status == "Passed" else "yellow")
            deviation = abs((ask if buy else bid) - signal.entry)
            check.append(f" · drift {deviation}", style="dim")
        levels = [str(signal.entry), str(signal.stop), str(signal.target)]
        if compact:
            levels = [f"Entry {signal.entry}\nSL {signal.stop}\nTP {signal.target}"]
        table.add_row(decision.name, side, *levels, check)
    return summary, table


def parse_volume(volume: str | None, *, submit: bool) -> Decimal | None:
    if volume is None:
        return None
    if not submit:
        raise click.UsageError("--volume requires --submit")
    try:
        lots = Decimal(volume)
    except InvalidOperation as exc:
        raise click.BadParameter(
            "Enter a decimal lot size", param_hint="--volume"
        ) from exc
    if not lots.is_finite() or lots <= 0:
        raise click.BadParameter(
            "Lot size must be finite and positive", param_hint="--volume"
        )
    return lots


@dataclass
class FrameScan:
    bar: int
    decisions: list[Decision]
    buys: int
    sells: int
    direction: Literal["buy", "sell"] | None


def timeframe_report(
    settings: Settings,
    current: dict[Timeframe, FrameScan],
    errors: dict[Timeframe, str],
    *,
    buys: int,
    sells: int,
    last_outcome: str,
    rankings: dict[Timeframe, str | None],
) -> Group:
    table = Table(title=f"{settings.MT5_SYMBOL} · All timeframes", box=box.SIMPLE)
    for label in (
        "Timeframe",
        "Closed UTC",
        "BUY",
        "SELL",
        "Abstain",
        "Vote",
        "Entry policy" if settings.STRATEGY_CONSENSUS_ENTRY else "Selected rule",
    ):
        table.add_column(label)
    for p in Timeframe:
        scan = current.get(p)
        if scan is None:
            table.add_row(
                p.name,
                "—",
                "—",
                "—",
                "—",
                errors.get(p, "Waiting for candle"),
                (
                    "Rule consensus"
                    if settings.STRATEGY_CONSENSUS_ENTRY
                    else rankings.get(p) or "Insufficient data"
                ),
            )
        else:
            stamp = scan.bar + p.seconds - settings.mt5_quote_utc_offset_seconds
            table.add_row(
                p.name,
                datetime.fromtimestamp(stamp, UTC).strftime("%d %b %H:%M"),
                str(scan.buys),
                str(scan.sells),
                str(len(scan.decisions) - scan.buys - scan.sells),
                scan.direction.upper() if scan.direction else "Abstain",
                (
                    "Rule consensus"
                    if settings.STRATEGY_CONSENSUS_ENTRY
                    else rankings.get(p) or "Insufficient data"
                ),
            )
    voters = "active" if settings.STRATEGY_IGNORE_ABSTAINS else "enabled"
    return Group(
        Text(
            f"Each timeframe needs >90% of {voters} rules on one side"
            if settings.STRATEGY_CONSENSUS_ENTRY
            else "Timeframe votes · "
            + vote_summary(buys, sells, len(Timeframe), settings)
        ),
        Text(last_outcome),
        table,
    )


def refresh_timeframes(
    service: MT5Service,
    settings: Settings,
    snapshots: dict[Timeframe, FrameScan],
    errors: dict[Timeframe, str],
    now: float,
    periods: tuple[Timeframe, ...],
) -> list[Timeframe]:
    updated = []
    rules = settings.strategy_rules
    for period in periods:
        previous = snapshots.get(period)
        if previous and now < previous.bar + 2 * period.seconds:
            continue
        try:
            bars = service.candle_bars(settings.MT5_SYMBOL, HISTORY_COUNT, period)
            result = evaluate_all(
                bars, now, previous.bar if previous else 0, period, rules=rules
            )
        except MT5ServiceError as exc:
            errors[period] = str(exc)
        else:
            if result:
                bar, decisions = result
                buys, sells = vote_counts(decisions)
                direction = vote_direction(
                    buys,
                    sells,
                    len(decisions),
                    ignore_abstains=settings.STRATEGY_IGNORE_ABSTAINS,
                    consensus_entry=settings.STRATEGY_CONSENSUS_ENTRY,
                )
                snapshots[period] = FrameScan(bar, decisions, buys, sells, direction)
                errors.pop(period, None)
                updated.append(period)
                continue
            errors[period] = "Waiting for a closed candle"
        snapshots.pop(period, None)
    return updated


def scan_timeframes(
    service: MT5Service,
    settings: Settings,
    *,
    once: bool,
    submit: bool,
    volume: Decimal | None,
    periods: tuple[Timeframe, ...],
) -> None:
    snapshots: dict[Timeframe, FrameScan] = {}
    errors: dict[Timeframe, str] = {}
    engines: dict[Timeframe, StrategyExecution] = {}
    journal = Path.home() / ".foxbot" / "strategy.sqlite3"
    if submit:
        engines[periods[0]] = StrategyExecution(
            service, settings, journal, volume=volume, timeframe=periods[0]
        )
    rankings = {}
    for period in periods:
        if settings.STRATEGY_CONSENSUS_ENTRY:
            rankings[period] = None
            continue
        try:
            rankings[period] = select_rule(
                service,
                settings,
                period,
                time() + settings.mt5_quote_utc_offset_seconds,
            )
        except MT5ServiceError:
            rankings[period] = None
    watches: dict[Timeframe, EntryWatch] = {}
    interactive = console.is_interactive and not once
    display = (
        Live(console=console, auto_refresh=False) if interactive else nullcontext()
    )
    consensus = settings.STRATEGY_CONSENSUS_ENTRY
    outcome = (
        "Waiting for >90% rule agreement"
        if consensus
        else "Waiting for live price crossing"
    )
    with display as live:
        if not once:
            console.print("Waiting for a fresh closed candle")
        while True:
            started = perf_counter()
            now = time() + settings.mt5_quote_utc_offset_seconds
            updated = refresh_timeframes(
                service, settings, snapshots, errors, now, periods
            )
            now = time() + settings.mt5_quote_utc_offset_seconds
            current = {
                p: v for p, v in snapshots.items() if now < v.bar + 2 * p.seconds
            }
            buys = sum(v.direction == "buy" for v in current.values())
            sells = sum(v.direction == "sell" for v in current.values())
            direction = vote_direction(
                buys,
                sells,
                len(periods),
                ignore_abstains=settings.STRATEGY_IGNORE_ABSTAINS,
            )
            triggered = []
            for period in updated:
                if consensus:
                    scan = current.get(period)
                    if (
                        scan
                        and scan.direction
                        and now - (scan.bar + period.seconds)
                        < settings.MAX_SIGNAL_AGE_SECONDS
                    ):
                        triggered.append(period)
                    continue
                watches.pop(period, None)
                scan = current.get(period)
                if scan:
                    for decision in scan.decisions:
                        if (
                            decision.name == rankings[period]
                            and decision.signal
                            and decision.signal.side == scan.direction
                        ):
                            watches[period] = EntryWatch(decision.signal, scan.bar)
            for period, watch in watches.items():
                scan = current.get(period)
                if not scan or scan.bar != watch.bar or scan.direction != direction:
                    watch.previous = None
                    continue
                if watch.observe(service, settings, period, now):
                    triggered.append(period)
            if consensus and updated and not triggered:
                outcome = (
                    "Skipped · candle expired"
                    if any(current[p].direction for p in updated if p in current)
                    else "Skipped · insufficient rule agreement"
                )
            if triggered:
                period = max(
                    triggered, key=lambda p: (current[p].bar + p.seconds, -p.seconds)
                )
                scan = current[period]
                outcome = (
                    f"{period.name} · {scan.direction} · >90% rule agreement"
                    if consensus
                    else f"{period.name} · {rankings[period]} · live trigger crossed"
                )
                if submit:
                    if period not in engines:
                        engines[period] = StrategyExecution(
                            service, settings, journal, volume=volume, timeframe=period
                        )
                    outcome = engines[period].execute(
                        scan.bar, scan.decisions, selected=rankings[period]
                    )
            if len(periods) == 1 and periods[0] in current:
                period = periods[0]
                scan = current[period]
                view = report(
                    scan.bar,
                    scan.decisions,
                    service,
                    settings,
                    (perf_counter() - started) * 1000,
                    execution=outcome if submit else None,
                    timeframe=period,
                    selection=(
                        "Rule consensus"
                        if consensus
                        else f"Selected rule · {rankings[period] or 'Insufficient data'}"
                    )
                    + ("" if submit else f" · {outcome}"),
                )
            elif len(periods) == 1:
                view = Text(errors.get(periods[0], "Waiting for a fresh closed candle"))
            else:
                view = timeframe_report(
                    settings,
                    current,
                    errors,
                    buys=buys,
                    sells=sells,
                    last_outcome=outcome,
                    rankings=rankings,
                )
            if live is not None:
                live.update(view, refresh=True)
            elif updated or triggered or once:
                console.print(view)
            if once:
                return
            sleep(1)


@click.group()
def strategy() -> None:
    """Evaluate market-data strategies."""


@strategy.command("run")
@click.option("--once", is_flag=True, help="Evaluate the latest closed bar and exit.")
@click.option(
    "--submit",
    is_flag=True,
    help="Execute eligible signals on the configured demo account.",
)
@click.option(
    "--volume",
    metavar="LOTS",
    help="Exact order size for --submit (default: automatic risk sizing).",
)
@click.option(
    "--timeframe",
    "-t",
    "timeframe_name",
    type=click.Choice(
        ["ALL", *(period.name for period in Timeframe)], case_sensitive=False
    ),
    default="ALL",
    show_default=True,
    help="MT5 candle timeframe for all strategies.",
)
def run(once: bool, submit: bool, volume: str | None, timeframe_name: str) -> None:
    """Monitor XAUUSD strategies in dry-run mode by default."""
    lots = parse_volume(volume, submit=submit)
    with connection() as (service, settings):
        symbol = settings.MT5_SYMBOL
        if not re.fullmatch(r"XAUUSD[A-Za-z0-9._-]*", symbol):
            raise click.ClickException("MT5_SYMBOL must be XAUUSD with optional suffix")

        periods = (
            tuple(Timeframe)
            if timeframe_name == "ALL"
            else (Timeframe[timeframe_name],)
        )
        scan_timeframes(
            service, settings, once=once, submit=submit, volume=lots, periods=periods
        )
