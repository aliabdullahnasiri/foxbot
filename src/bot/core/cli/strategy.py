"""Foreground dry-run strategy command."""

from __future__ import annotations

import re
from collections import defaultdict
from contextlib import nullcontext
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from time import perf_counter, sleep, time
from typing import TYPE_CHECKING

import click
from rich import box
from rich.console import Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from bot.core.console import console
from bot.services.mt5 import MT5ServiceError
from bot.services.strategy import HISTORY_COUNT, MINUTE, RULES, Breakout, evaluate_all
from bot.services.strategy_execution import StrategyExecution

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
    if not min(signal.stop, signal.target) < price < max(signal.stop, signal.target):
        return "Outside SL/TP"
    return "Passed"


def report(
    last_bar: int,
    decisions: list[Decision],
    service: MT5Service,
    settings: Settings,
    elapsed: float,
    *,
    execution: str | None = None,
) -> Group:
    closed = datetime.fromtimestamp(
        last_bar + MINUTE - settings.mt5_quote_utc_offset_seconds,
        UTC,
    )
    signals = [d for d in decisions if d.signal]
    mode = "Demo execution" if execution is not None else "Dry run"
    header = Text(f"{settings.MT5_SYMBOL}  ·  M1  ·  {mode}")
    if execution is not None:
        header.append(f"\nMT5 · {execution}", style="bold")
    header.append(f"\nCandle closed {closed:%Y-%m-%d %H:%M} UTC")
    header.append(
        f"\n{len(decisions)} strategies   {len(signals)} candidates   "
        f"Scan {elapsed:.1f} ms",
        style="dim",
    )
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
def run(once: bool, submit: bool, volume: str | None) -> None:
    """Monitor XAUUSD M1 strategies in dry-run mode by default."""
    lots = parse_volume(volume, submit=submit)
    with connection() as (service, settings):
        symbol = settings.MT5_SYMBOL
        if not re.fullmatch(r"XAUUSD[A-Za-z0-9._-]*", symbol):
            raise click.ClickException("MT5_SYMBOL must be XAUUSD with optional suffix")

        executor = (
            StrategyExecution(
                service,
                settings,
                Path.home() / ".foxbot" / "strategy.sqlite3",
                volume=lots,
            )
            if submit
            else None
        )
        mode = "Demo execution" if submit else "Dry run"
        waiting = Panel(
            Text(
                f"{symbol}  ·  M1  ·  {mode}\nWaiting for a fresh closed candle"
                f"  ·  {len(RULES)} strategies"
            ),
            title="Strategy monitor",
            title_align="left",
            border_style="cyan",
        )
        interactive = console.is_interactive and not once
        display = (
            Live(waiting, console=console, auto_refresh=False)
            if interactive
            else nullcontext()
        )
        last_bar = 0
        showing_waiting = True
        with display as live:
            if live is None and not once:
                console.print(waiting)
            while True:
                started = perf_counter()
                bars = service.minute_bars(symbol, HISTORY_COUNT)
                offset = settings.mt5_quote_utc_offset_seconds
                now = time() + offset
                result = evaluate_all(bars, now, last_bar)
                if result is not None:
                    last_bar, decisions = result
                    elapsed = (perf_counter() - started) * 1000
                    showing_waiting = False
                    execution = (
                        executor.execute(last_bar, decisions) if executor else None
                    )
                    frame = report(
                        last_bar,
                        decisions,
                        service,
                        settings,
                        elapsed,
                        execution=execution,
                    )
                    if live is not None:
                        live.update(frame, refresh=True)
                    else:
                        console.print(frame)
                elif once:
                    console.print(waiting)
                elif (
                    live is not None
                    and not showing_waiting
                    and now >= last_bar + 2 * MINUTE
                ):
                    live.update(waiting, refresh=True)
                    showing_waiting = True
                if once:
                    return
                sleep(1)
