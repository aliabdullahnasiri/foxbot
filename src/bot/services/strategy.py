"""One momentum signal from the candle immediately preceding a new MT5 bar."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from math import isfinite
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from bot.services.mt5 import Candle
    from bot.services.timeframe import Timeframe

STRATEGY_NAME = "candle-momentum"
BAR_COUNT = 2


@dataclass(frozen=True)
class CandleSignal:
    bar: int
    side: Literal["buy", "sell"]
    reference: Decimal
    stop_distance: Decimal
    target_distance: Decimal

    def __post_init__(self) -> None:
        if self.side not in ("buy", "sell") or self.bar <= 0:
            raise ValueError("Invalid candle signal")
        for value in (self.reference, self.stop_distance, self.target_distance):
            if not value.is_finite() or value <= 0:
                raise ValueError("Prices and distances must be finite and positive")

    def levels(self, price: Decimal) -> tuple[Decimal, Decimal]:
        if self.side == "buy":
            return price - self.stop_distance, price + self.target_distance
        return price + self.stop_distance, price - self.target_distance


def candle_signal(
    bars: tuple[Candle, ...],
    timeframe: Timeframe,
    stop_distance: Decimal,
    target_distance: Decimal,
) -> CandleSignal:
    if len(bars) != BAR_COUNT:
        raise ValueError("Need a closed candle and a new candle")
    previous, current = bars
    if previous.time <= 0 or current.time - previous.time != timeframe.seconds:
        raise ValueError("Waiting for consecutive candles")
    if (
        not all(isfinite(value) for value in previous[1:])
        or not 0 < previous.low <= previous.open <= previous.high
        or not previous.low <= previous.close <= previous.high
    ):
        raise ValueError("Invalid closed candle")
    if previous.close == previous.open:
        raise ValueError("Flat candle has no direction")
    return CandleSignal(
        previous.time,
        "buy" if previous.close > previous.open else "sell",
        Decimal(str(previous.close)),
        stop_distance,
        target_distance,
    )
