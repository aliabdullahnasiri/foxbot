"""Chronological, per-timeframe comparison against recent broker bars."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from itertools import pairwise
from math import isfinite
from typing import TYPE_CHECKING

from bot.services.mt5 import MT5ServiceError

if TYPE_CHECKING:
    from bot.core.settings import Settings
    from bot.services.mt5 import MT5Service
    from bot.services.strategy import Breakout, Rule
    from bot.services.strategy_indicators import Bar
    from bot.services.timeframe import Timeframe


SAMPLE_BARS = 1024
MIN_TRADES = 20


def study(bars: list[Bar], rule: Rule, seconds: int, cost: float) -> float | None:
    """Estimate net R on non-overlapping setups, with adverse same-bar ordering."""
    _, length, evaluate = rule
    results = []
    index = length
    while index < len(bars):
        window = bars[index - length : index]
        next_bar = bars[index]
        if any(b[0] - a[0] != seconds for a, b in pairwise([*window, next_bar])):
            index += 1
            continue
        signal = evaluate(window)
        index += 1
        if not signal:
            continue
        entry, stop = float(signal.entry), float(signal.stop)
        risk = abs(entry - stop)
        if not next_bar[2] < entry < next_bar[1] or risk <= 0:
            continue
        buy = signal.side == "buy"
        target = entry + 2 * (entry - stop)
        bar = next_bar
        while True:
            stopped = bar[2] <= stop if buy else bar[1] >= stop
            won = bar[1] >= target if buy else bar[2] <= target
            if stopped or won:
                results.append((-1 if stopped else 2) - cost / risk)
                break
            if index == len(bars) or bars[index][0] != bar[0] + seconds:
                # Mark open exposure at the last observable close.
                results.append(((bar[3] - entry) * (1 if buy else -1) - cost) / risk)
                break
            bar = bars[index]
            index += 1
    return sum(results) / len(results) if len(results) >= MIN_TRADES else None


def select_rule(
    service: MT5Service, settings: Settings, period: Timeframe, now: float
) -> str | None:
    slip, fee = settings.MT5_SLIPPAGE_ALLOWANCE, settings.MT5_ROUND_TRIP_COST_PER_LOT
    if slip is None or fee is None:
        return None
    bars = sorted(
        b
        for b in service.candle_bars(settings.MT5_SYMBOL, SAMPLE_BARS + 1, period)
        if b[0] + period.seconds <= now
    )[-SAMPLE_BARS:]
    if len(bars) < SAMPLE_BARS or any(
        not all(isfinite(x) for x in b) or not 0 < b[2] <= b[3] <= b[1] for b in bars
    ):
        return None
    info = service.symbol_info(settings.MT5_SYMBOL)
    price_fee = Decimal(0)
    if fee:
        try:
            tick_value = Decimal(str(info.get("trade_tick_value_loss")))
            tick_size = Decimal(str(info.get("trade_tick_size")))
            if not all(v.is_finite() and v > 0 for v in (tick_value, tick_size)):
                return None
            price_fee = fee * tick_size / tick_value
        except InvalidOperation:
            return None
    cost = float(settings.MAX_SPREAD + 2 * slip + price_fee)
    split = len(bars) // 2
    scores = []
    for rule in settings.strategy_rules:
        score = study(bars[:split], rule, period.seconds, cost)
        if score is not None and score > 0:
            scores.append((score, rule[0], rule))
    if scores:
        _, name, winner = max(scores)
        validation = study(bars[split:], winner, period.seconds, cost)
        if validation is not None and validation > 0:
            return name
    return None


@dataclass
class EntryWatch:
    signal: Breakout
    bar: int
    previous: Decimal | None = None
    last_tick: int = 0
    consumed: bool = False

    def observe(
        self, service: MT5Service, settings: Settings, period: Timeframe, now: float
    ) -> bool:
        close = self.bar + period.seconds
        if self.consumed or not close <= now < close + min(
            period.seconds, settings.MAX_SIGNAL_AGE_SECONDS
        ):
            return False
        try:
            tick = service.fresh_quote(settings)
        except MT5ServiceError:
            self.previous = None
            return False
        stamp = tick["time_msc"]
        if stamp < close * 1000 or stamp <= self.last_tick:
            return False
        self.last_tick = stamp
        bid, ask = Decimal(str(tick["bid"])), Decimal(str(tick["ask"]))
        if ask - bid > settings.MAX_SPREAD:
            self.previous = None
            return False
        buy = self.signal.side == "buy"
        price = ask if buy else bid
        previous, self.previous = self.previous, price
        if previous is None:
            return False
        entry = self.signal.entry
        crossed = previous <= entry < price if buy else previous >= entry > price
        if crossed and abs(price - entry) <= settings.MAX_ENTRY_DEVIATION:
            self.consumed = True
        return self.consumed
