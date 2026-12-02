"""Closed-candle indicator values and price-action triggers used by the M1 monitor."""

from collections.abc import Callable
from itertools import pairwise
from math import sqrt
from statistics import fmean

type Bar = tuple[int, float, float, float]
type Indicator = Callable[[list[Bar]], float]
type Trigger = Callable[[list[Bar]], int]


def cross(indicator: Indicator, up: float = 0, down: float = 0) -> Trigger:
    """Fire only on a fresh upward or downward crossing in equal-sized windows."""

    def direction(bars: list[Bar]) -> int:
        old = indicator(bars[:-1])
        new = indicator(bars[1:])
        if old <= up < new:
            return 1
        if old >= down > new:
            return -1
        return 0

    return direction


def closes(bars: list[Bar]) -> list[float]:
    return [bar[3] for bar in bars]


def weighted(values: list[float]) -> float:
    count = len(values)
    return sum(i * x for i, x in enumerate(values, 1)) / (count * (count + 1) / 2)


def ema(values: list[float], period: int) -> float:
    average = fmean(values[:period])
    for value in values[period:]:
        average += 2 / (period + 1) * (value - average)
    return average


def sma_distance(bars: list[Bar]) -> float:
    return bars[-1][3] - fmean(closes(bars))


def wma_distance(bars: list[Bar]) -> float:
    return bars[-1][3] - weighted(closes(bars))


def ema_distance(bars: list[Bar]) -> float:
    return bars[-1][3] - ema(closes(bars), 20)


def wma_difference(bars: list[Bar]) -> float:
    prices = closes(bars)
    return weighted(prices[-9:]) - weighted(prices)


def awesome(bars: list[Bar]) -> float:
    medians = [(high + low) / 2 for _, high, low, _ in bars]
    return fmean(medians[-5:]) - fmean(medians)


def momentum(bars: list[Bar]) -> float:
    return bars[-1][3] - bars[0][3]


def slope(bars: list[Bar]) -> float:
    """Numerator of OLS slope; the fixed denominator is positive."""
    center = (len(bars) - 1) / 2
    baseline = bars[0][3]
    return sum((i - center) * (bar[3] - baseline) for i, bar in enumerate(bars))


def triangular_distance(bars: list[Bar]) -> float:
    prices = closes(bars)
    weights = [min(i + 1, len(prices) - i) for i in range(len(prices))]
    return prices[-1] - sum(w * x for w, x in zip(weights, prices, strict=True)) / sum(
        weights
    )


def midpoint(bars: list[Bar]) -> float:
    return (max(b[1] for b in bars) + min(b[2] for b in bars)) / 2


def tenkan_kijun(bars: list[Bar]) -> float:
    return midpoint(bars[-9:]) - midpoint(bars)


def channel_center(bars: list[Bar]) -> float:
    return bars[-1][3] - midpoint(bars)


def band_score(bars: list[Bar]) -> float:
    prices = closes(bars)
    mean = fmean(prices)
    std = sqrt(fmean((p - mean) ** 2 for p in prices))
    return (prices[-1] - mean) / std if std else 0


def atr_envelope(bars: list[Bar]) -> float:
    ranges = [max(b[1], a[3]) - min(b[2], a[3]) for a, b in pairwise(bars)]
    width = fmean(ranges)
    return sma_distance(bars[1:]) / width if width else 0


def cci(bars: list[Bar]) -> float:
    typical = [(high + low + close) / 3 for _, high, low, close in bars]
    mean = fmean(typical)
    deviation = fmean(abs(p - mean) for p in typical)
    return (typical[-1] - mean) / (0.015 * deviation) if deviation else 0


def stochastic(bars: list[Bar]) -> float:
    low, high = min(b[2] for b in bars), max(b[1] for b in bars)
    return 100 * (bars[-1][3] - low) / (high - low) if high > low else 50


def stochastic_kd(bars: list[Bar]) -> float:
    values = [stochastic(bars[i : i + 14]) for i in range(3)]
    return values[-1] - fmean(values)


def cutler_rsi(bars: list[Bar]) -> float:
    moves = [b[3] - a[3] for a, b in pairwise(bars)]
    total = sum(abs(x) for x in moves)
    return 100 * sum(max(x, 0) for x in moves) / total if total else 50


def cmo(bars: list[Bar]) -> float:
    return 2 * cutler_rsi(bars) - 100


def aroon(bars: list[Bar]) -> float:
    # Newest extreme wins ties. The scale factor cancels at the zero crossing.
    high_age = max(range(len(bars)), key=lambda i: (bars[i][1], i))
    low_age = min(range(len(bars)), key=lambda i: (bars[i][2], -i))
    return high_age - low_age


def vortex(bars: list[Bar]) -> float:
    # Both Vortex lines share the same positive true-range denominator.
    return sum(abs(b[1] - a[2]) - abs(b[2] - a[1]) for a, b in pairwise(bars))


def demarker(bars: list[Bar]) -> float:
    up = sum(max(b[1] - a[1], 0) for a, b in pairwise(bars))
    down = sum(max(a[2] - b[2], 0) for a, b in pairwise(bars))
    return up / (up + down) if up + down else 0.5


def break_previous(bars: list[Bar]) -> int:
    _, high, low, _ = bars[-2]
    return int(bars[-1][3] > high) - int(bars[-1][3] < low)


def narrow_range(bars: list[Bar]) -> int:
    ranges = [bar[1] - bar[2] for bar in bars[:-1]]
    return break_previous(bars) if ranges[-1] < min(ranges[:-1]) else 0


def inside_break(bars: list[Bar]) -> int:
    mother, inside, current = bars
    if inside[1] <= mother[1] and inside[2] >= mother[2]:
        return int(current[3] > mother[1]) - int(current[3] < mother[2])
    return 0


def outside_reversal(bars: list[Bar]) -> int:
    previous, current = bars
    if current[1] > previous[1] and current[2] < previous[2]:
        return break_previous(bars)
    return 0


def failed_break(bars: list[Bar]) -> int:
    current = bars[-1]
    upper, lower = max(b[1] for b in bars[:-1]), min(b[2] for b in bars[:-1])
    if lower < current[3] < upper:
        return int(current[2] < lower) - int(current[1] > upper)
    return 0


def three_bar_reversal(bars: list[Bar]) -> int:
    first, second, last = bars
    if second[2] < first[2] and second[3] < first[3] and last[3] > second[1]:
        return 1
    if second[1] > first[1] and second[3] > first[3] and last[3] < second[2]:
        return -1
    return 0


def trend_pullback(bars: list[Bar]) -> int:
    previous = fmean(closes(bars[:-1]))
    current = fmean(closes(bars[1:]))
    last = bars[-1]
    if current > previous and last[2] < current < last[3] and bars[-2][3] > previous:
        return 1
    if current < previous and last[1] > current > last[3] and bars[-2][3] < previous:
        return -1
    return 0


def directional_state(indicator: Indicator, upper: float, lower: float) -> Trigger:
    def direction(bars: list[Bar]) -> int:
        value = indicator(bars)
        return int(value > upper) - int(value < lower)

    return direction


# Each family casts a separate directional vote at each M1 lookback.
STATE_FAMILIES: tuple[tuple[str, Trigger], ...] = (
    ("momentum", directional_state(momentum, 0, 0)),
    ("regression-slope", directional_state(slope, 0, 0)),
    ("price-wma", directional_state(wma_distance, 0, 0)),
    ("channel-center", directional_state(channel_center, 0, 0)),
    ("bollinger", directional_state(band_score, 0.5, -0.5)),
    ("cci", directional_state(cci, 50, -50)),
    ("cutler-rsi", directional_state(cutler_rsi, 55, 45)),
    ("aroon", directional_state(aroon, 0, 0)),
    ("vortex", directional_state(vortex, 0, 0)),
    ("demarker", directional_state(demarker, 0.6, 0.4)),
)


# Length includes the extra candle needed to compare successive indicator values.
TRIGGERS: tuple[tuple[str, int, Trigger], ...] = (
    ("price-sma-20", 21, cross(sma_distance)),
    ("price-wma-20", 21, cross(wma_distance)),
    ("price-ema-20", 61, cross(ema_distance)),
    ("wma-cross-9-21", 22, cross(wma_difference)),
    ("awesome-zero-5-34", 35, cross(awesome)),
    ("momentum-zero-10", 12, cross(momentum)),
    ("regression-slope-14", 15, cross(slope)),
    ("price-triangular-15", 16, cross(triangular_distance)),
    ("tenkan-kijun-9-26", 27, cross(tenkan_kijun)),
    ("channel-midpoint-20", 21, cross(channel_center)),
    ("bollinger-break-20", 21, cross(band_score, 2, -2)),
    ("bollinger-reentry-20", 21, cross(band_score, -2, 2)),
    ("atr-envelope-break-20", 22, cross(atr_envelope, 2, -2)),
    ("cci-break-20", 21, cross(cci, 100, -100)),
    ("cci-reentry-20", 21, cross(cci, -100, 100)),
    ("stochastic-break-14", 15, cross(stochastic, 80, 20)),
    ("stochastic-reentry-14", 15, cross(stochastic, 20, 80)),
    ("stochastic-kd-14-3", 17, cross(stochastic_kd)),
    ("cutler-rsi-center-14", 16, cross(cutler_rsi, 50, 50)),
    ("cutler-rsi-reentry-14", 16, cross(cutler_rsi, 30, 70)),
    ("cmo-break-20", 22, cross(cmo, 50, -50)),
    ("aroon-cross-25", 27, cross(aroon)),
    ("vortex-cross-14", 16, cross(vortex)),
    ("demarker-reentry-14", 16, cross(demarker, 0.3, 0.7)),
    ("nr7-breakout", 8, narrow_range),
    ("inside-bar-breakout", 3, inside_break),
    ("outside-bar-reversal", 2, outside_reversal),
    ("failed-channel-break-20", 21, failed_break),
    ("three-bar-reversal", 3, three_bar_reversal),
    ("sma-pullback-20", 21, trend_pullback),
    *(
        (f"{name}-state-{length}", length, trigger)
        for name, trigger in STATE_FAMILIES
        for length in (5, 10, 15, 30, 60)
    ),
)
