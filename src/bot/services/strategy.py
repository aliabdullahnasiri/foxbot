"""Read-only XAUUSD rules evaluated on contiguous, closed candles."""

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from itertools import pairwise
from math import isfinite
from typing import Literal

from bot.services.strategy_indicators import TRIGGERS, Bar, Trigger
from bot.services.timeframe import Timeframe

MINUTE = 60
BREAKOUT_BARS = 2
FAST = 5
SLOW = 20


@dataclass(frozen=True)
class Breakout:
    side: Literal["buy", "sell"]
    entry: Decimal
    stop: Decimal
    target: Decimal


def candidate(close: float, stop: float) -> Breakout | None:
    entry, risk_stop = Decimal(str(close)), Decimal(str(stop))
    target = entry + (entry - risk_stop)
    if entry == risk_stop or target <= 0:
        return None
    return Breakout("buy" if entry > risk_stop else "sell", entry, risk_stop, target)


def range_breakout(bars: list[Bar]) -> Breakout | None:
    close = bars[-1][3]
    previous = bars[:-1]
    if close > max(high for _, high, _, _ in previous):
        return candidate(close, bars[-2][2])
    if close < min(low for _, _, low, _ in previous):
        return candidate(close, bars[-2][1])
    return None


def sma_cross(bars: list[Bar]) -> Breakout | None:
    closes = [Decimal(str(bar[3])) for bar in bars]

    # Compare sums on a common scale to avoid division and rounding.
    def difference(window: list[Decimal]) -> Decimal:
        fast = sum(window[-FAST:], Decimal(0))
        slow = sum(window[-SLOW:], Decimal(0))
        return fast * SLOW - slow * FAST

    previous, current = difference(closes[:-1]), difference(closes)
    _, high, low, close = bars[-1]
    if previous <= 0 < current:
        return candidate(close, low)
    if previous >= 0 > current:
        return candidate(close, high)
    return None


def candle_rule(trigger: Trigger) -> Callable[[list[Bar]], Breakout | None]:
    def evaluate_window(bars: list[Bar]) -> Breakout | None:
        direction = trigger(bars)
        if not direction:
            return None
        _, high, low, close = bars[-1]
        return candidate(close, low if direction > 0 else high)

    return evaluate_window


FIBONACCI_RULE = "fibonacci-retracement-32"
FIBONACCI_LOOKBACK = 32
FIBONACCI_PIVOT_RADIUS = 2
FIBONACCI_ZONE_START = Decimal("0.5")
FIBONACCI_ZONE_END = Decimal("0.618")
FIBONACCI_STOP = Decimal("0.786")
FIBONACCI_EXTENSION = Decimal("0.272")
FIBONACCI_MIN_REWARD = Decimal("1.5")


def _swing_pivots(
    candles: list[tuple[Decimal, Decimal, Decimal]],
) -> list[tuple[int, Literal["high", "low"], Decimal]]:
    """Find strict pivots with two confirmed candles on each side."""
    radius = FIBONACCI_PIVOT_RADIUS
    pivots = []
    for index in range(radius, len(candles) - radius):
        high, low, _ = candles[index]
        adjacent = (
            candles[index - radius : index] + candles[index + 1 : index + radius + 1]
        )
        high_pivot = all(high > candle[0] for candle in adjacent)
        low_pivot = all(low < candle[1] for candle in adjacent)
        if high_pivot != low_pivot:
            if high_pivot:
                pivots.append((index, "high", high))
            else:
                pivots.append((index, "low", low))
    return pivots


def fibonacci_retracement(bars: list[Bar]) -> Breakout | None:
    """Trade a confirmed recovery from the 50%-61.8% zone of the latest swing."""
    candles = [
        (Decimal(str(high)), Decimal(str(low)), Decimal(str(close)))
        for _, high, low, close in bars
    ]
    pivots = _swing_pivots(candles[:-1])
    if not pivots:
        return None
    end_index, end_kind, end = pivots[-1]
    origin = next(
        (price for _, kind, price in reversed(pivots[:-1]) if kind != end_kind), None
    )
    if origin is None:
        return None

    rising = end_kind == "high"
    direction = 1 if rising else -1
    distance = (end - origin) * direction
    if distance <= 0:
        return None
    midpoint = end - direction * distance * FIBONACCI_ZONE_START
    deep_edge = end - direction * distance * FIBONACCI_ZONE_END
    stop = end - direction * distance * FIBONACCI_STOP
    target = end + direction * distance * FIBONACCI_EXTENSION
    previous, entry = candles[-2][2], candles[-1][2]
    # Use signed comparisons so rising and falling swings use the same rules.
    if not (
        (previous - deep_edge) * direction >= 0
        and (midpoint - previous) * direction >= 0
        and (entry - midpoint) * direction > 0
        and (end - entry) * direction > 0
    ):
        return None

    pullback = candles[end_index + 1 :]
    adverse_index = 1 if rising else 0
    favorable_index = 0 if rising else 1
    invalidated = any(
        (candle[adverse_index] - stop) * direction <= 0 for candle in pullback
    )
    overshot = any(
        (candle[favorable_index] - end) * direction > 0 for candle in pullback[:-1]
    )
    risk = abs(entry - stop)
    if (
        invalidated
        or overshot
        or target <= 0
        or abs(target - entry) < risk * FIBONACCI_MIN_REWARD
    ):
        return None
    return Breakout("buy" if rising else "sell", entry, stop, target)


type Rule = tuple[str, int, Callable[[list[Bar]], Breakout | None]]

RULES: tuple[Rule, ...] = (
    ("breakout-1", BREAKOUT_BARS, range_breakout),
    ("channel-20", SLOW + 1, range_breakout),
    ("sma-cross-5-20", SLOW + 1, sma_cross),
    *((name, length, candle_rule(trigger)) for name, length, trigger in TRIGGERS),
    (FIBONACCI_RULE, FIBONACCI_LOOKBACK + 1, fibonacci_retracement),
)
ACTIVE_VOTE_THRESHOLD = 90
HISTORY_COUNT = max(length for _, length, _ in RULES) + 1


@dataclass(frozen=True)
class Decision:
    name: str
    status: str
    signal: Breakout | None = None


def vote_counts(decisions: list[Decision]) -> tuple[int, int]:
    sides = [decision.signal.side for decision in decisions if decision.signal]
    return sides.count("buy"), sides.count("sell")


def vote_direction(
    buys: int,
    sells: int,
    total: int,
    *,
    ignore_abstains: bool,
    consensus_entry: bool = False,
) -> Literal["buy", "sell"] | None:
    if ignore_abstains:
        qualifies = max(buys, sells) * 100 > ACTIVE_VOTE_THRESHOLD * (buys + sells)
    elif consensus_entry:
        qualifies = max(buys, sells) * 100 > ACTIVE_VOTE_THRESHOLD * total
    else:
        qualifies = max(buys, sells) > total // 2
    if not qualifies:
        return None
    return "buy" if buys > sells else "sell"


def evaluate_all(
    bars: tuple[Bar, ...],
    now: float,
    after: int,
    timeframe: Timeframe = Timeframe.M1,
    *,
    rules: tuple[Rule, ...] = RULES,
) -> tuple[int, list[Decision]] | None:
    interval = timeframe.seconds
    closed = sorted(bar for bar in bars if bar[0] + interval <= now)
    if not closed:
        return None
    stamp = closed[-1][0]
    if stamp <= after or now >= stamp + 2 * interval:
        return None

    decisions = []
    for name, length, rule in rules:
        window = closed[-length:]
        if len(window) < length or any(
            b[0] - a[0] != interval for a, b in pairwise(window)
        ):
            decisions.append(Decision(name, "waiting for consecutive bars"))
        elif any(
            not all(isfinite(v) for v in (high, low, close))
            or not 0 < low <= close <= high
            for _, high, low, close in window
        ):
            decisions.append(Decision(name, "invalid candle"))
        else:
            signal = rule(window)
            decisions.append(
                Decision(name, "candidate" if signal else "no signal", signal)
            )
    return stamp, decisions


def evaluate(
    bars: tuple[Bar, ...],
    now: float,
    after: int,
) -> tuple[int, Breakout | None] | None:
    """Original two-bar breakout interface."""
    if sum(bar[0] + MINUTE <= now for bar in bars) < BREAKOUT_BARS:
        return None
    result = evaluate_all(bars, now, after)
    return (result[0], result[1][0].signal) if result else None
