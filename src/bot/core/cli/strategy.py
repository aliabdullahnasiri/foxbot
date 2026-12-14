"""Foreground XAUUSD candle monitor."""

from __future__ import annotations

from contextlib import nullcontext
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from time import sleep, time
from typing import TYPE_CHECKING

import click
from rich.live import Live
from rich.panel import Panel
from rich.text import Text

from bot.core.console import console
from bot.services.mt5 import MT5ServiceError
from bot.services.strategy import CandleSignal, candle_votes, enabled_rules
from bot.services.strategy_execution import (
    MAX_DEMO_RISK_PERCENT,
    StrategyExecution,
    strategy_quote,
)
from bot.services.timeframe import Timeframe

from .mt5.order import connection

if TYPE_CHECKING:
    from bot.core.settings import Settings
    from bot.services.mt5 import Candle, MT5Service
    from bot.services.strategy import Rules

TIMEFRAMES = {
    spelling: period
    for period in Timeframe
    for spelling in (period.name, f"{period.value}m")
}


def positive_decimal(value: str, option: str) -> Decimal:
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise click.BadParameter("Enter a decimal number", param_hint=option) from exc
    if not number.is_finite() or number <= 0:
        raise click.BadParameter("Must be finite and positive", param_hint=option)
    return number


def evaluate_candle(
    service: MT5Service,
    settings: Settings,
    period: Timeframe,
    bars: tuple[Candle, ...],
    distances: tuple[Decimal, Decimal],
    engine: StrategyExecution | None,
    rules: Rules,
) -> str:
    try:
        votes = candle_votes(bars, period, rules)
    except (ArithmeticError, ValueError) as exc:
        return f"Skipped · {exc}"
    minimum = settings.STRATEGY_MIN_SIGNAL_PERCENT
    summary = (
        f"BUY {votes.buys}/{votes.total} ({votes.buys / votes.total:.2%}) · "
        f"SELL {votes.sells}/{votes.total} ({votes.sells / votes.total:.2%}) · "
        f"Abstain {votes.total - votes.buys - votes.sells} · Minimum {minimum}%"
    )
    side = votes.direction(minimum)
    if side is None:
        return f"{summary}\nSkipped · No consensus"
    previous = bars[-2]
    signal = CandleSignal(previous.time, side, Decimal(str(previous.close)), *distances)
    heading = f"{summary}\n{signal.side.upper()} · Previous close {signal.reference}"
    if engine is not None:
        return f"{heading}\n{engine.execute(signal)}"
    try:
        quote = strategy_quote(service, settings, period, signal)
        quote.validate_levels(service.symbol_info(settings.MT5_SYMBOL))
    except MT5ServiceError as exc:
        return f"{heading}\nSkipped · {exc}"
    return (
        f"{heading} · Spread {quote.ask - quote.bid}\n"
        f"Entry {quote.price} · SL {quote.stop} · TP {quote.target}"
    )


def monitor(
    service: MT5Service,
    settings: Settings,
    period: Timeframe,
    distances: tuple[Decimal, Decimal],
    *,
    once: bool,
    engine: StrategyExecution | None,
) -> None:
    rules = enabled_rules(settings)
    if not rules:
        raise click.ClickException("No strategy rules enabled")
    count = max(length for _, length, _ in rules) + 1
    offset = settings.mt5_quote_utc_offset_seconds
    next_open = int(time() + offset) + 1 if engine else 0
    mode = (
        f"Demo execution · {engine.volume} lots · Risk limit {engine.risk_percent}%"
        if engine else "Dry run"
    )
    title = f"{settings.MT5_SYMBOL} · {period.name} · {mode}"
    display = (
        Live(console=console, auto_refresh=False)
        if console.is_interactive and not once
        else nullcontext()
    )
    if engine or not once:
        console.print(Text(f"{title} · Waiting for a new candle"))
    last_message = ""
    with display as live:
        while True:
            message = ""
            if time() + offset >= next_open:
                try:
                    bars = service.candle_bars(settings.MT5_SYMBOL, count, period)
                except MT5ServiceError as exc:
                    message = f"Candles unavailable · {exc}"
                else:
                    if not bars:
                        message = "Waiting for candle data"
                    elif bars[-1].time > time() + offset:
                        message = "Waiting for broker clock · future candle"
                    elif bars[-1].time >= next_open:
                        opened = bars[-1].time
                        next_open = opened + period.seconds
                        stamp = datetime.fromtimestamp(opened - offset, UTC)
                        outcome = evaluate_candle(
                            service, settings, period, bars, distances, engine, rules
                        )
                        message = f"Candle opened {stamp:%Y-%m-%d %H:%M} UTC\n{outcome}"
            if message and message != last_message:
                panel = Panel(Text(message), title=title, title_align="left")
                if live is None:
                    console.print(panel)
                else:
                    live.update(panel, refresh=True)
                last_message = message
            if once and (message or not engine):
                return
            sleep(1)


@click.group()
def strategy() -> None:
    """Follow XAUUSD rule consensus on closed candles."""


@strategy.command("run")
@click.option(
    "--once", is_flag=True, help="Preview once, or wait for one new candle with --submit."
)
@click.option("--submit", is_flag=True, help="Allow checked orders on the demo account.")
@click.option("--volume", metavar="LOTS", help="Exact lot size. Required for --submit.")
@click.option(
    "--risk-percent",
    metavar="PERCENT",
    help=f"Override RISK_PERCENT for this demo run only (above 0, max {MAX_DEMO_RISK_PERCENT}%).",
)
@click.option(
    "--sl-distance", help="Stop distance in price units (preview default: 1.00)."
)
@click.option(
    "--tp-distance", help="Target distance in price units (preview default: 1.00)."
)
@click.option(
    "--timeframe",
    "-t",
    type=click.Choice(tuple(TIMEFRAMES), case_sensitive=False),
    default="M1",
    show_default=True,
    help="One MT5 minute timeframe, e.g. M5 or 5m.",
)
def run(
    once: bool,
    submit: bool,
    volume: str | None,
    risk_percent: str | None,
    sl_distance: str | None,
    tp_distance: str | None,
    timeframe: str,
) -> None:
    """Monitor rule consensus in dry-run mode by default."""
    risk = None
    if risk_percent is not None:
        if not submit:
            raise click.UsageError("--risk-percent requires --submit")
        risk = positive_decimal(risk_percent, "--risk-percent")
        if risk > MAX_DEMO_RISK_PERCENT:
            raise click.BadParameter(
                f"Maximum is {MAX_DEMO_RISK_PERCENT}% of equity", param_hint="--risk-percent"
            )
    if volume is not None and not submit:
        raise click.UsageError("--volume requires --submit")
    lots = positive_decimal(volume, "--volume") if volume is not None else None
    if submit and (lots is None or sl_distance is None or tp_distance is None):
        raise click.UsageError("--submit requires --volume, --sl-distance and --tp-distance")
    distances = (
        positive_decimal(sl_distance if sl_distance is not None else "1.00", "--sl-distance"),
        positive_decimal(tp_distance if tp_distance is not None else "1.00", "--tp-distance"),
    )
    period = TIMEFRAMES[timeframe]
    with connection() as (service, settings):
        service.validate_settings(settings)
        engine = None
        if submit and lots is not None:
            engine = StrategyExecution(
                service,
                settings,
                Path.home() / ".foxbot" / "strategy.sqlite3",
                volume=lots,
                risk_percent=risk,
                timeframe=period,
            )
        monitor(service, settings, period, distances, once=once, engine=engine)
