"""Directional consensus on closed MT5 candles."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from itertools import pairwise
from math import isfinite
from typing import TYPE_CHECKING, Literal

from bot.services.strategy_indicators import TRIGGERS, Trigger

if TYPE_CHECKING:
    from bot.core.settings import Settings
    from bot.services.mt5 import Candle
    from bot.services.timeframe import Timeframe

STRATEGY_NAME = "rule-consensus"
type Rules = tuple[tuple[str, int, Trigger], ...]


def enabled_rules(settings: Settings) -> Rules:
    return tuple(
        rule for rule in TRIGGERS
        if getattr(settings, f"STRATEGY_{rule[0].upper().replace('-', '_')}_ENABLED")
    )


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


@dataclass(frozen=True)
class Votes:
    buys: int
    sells: int
    total: int

    def direction(self, minimum: Decimal) -> Literal["buy", "sell"] | None:
        if self.buys == self.sells or max(self.buys, self.sells) * 100 < minimum * self.total:
            return None
        return "buy" if self.buys > self.sells else "sell"


def candle_votes(bars: tuple[Candle, ...], timeframe: Timeframe, rules: Rules) -> Votes:
    if not rules:
        raise ValueError("No strategy rules enabled")
    required = max(length for _, length, _ in rules)
    if len(bars) < required + 1:
        raise ValueError(f"Need {required} closed candles and a new candle")
    window = bars[-(required + 1):]
    if window[0].time <= 0 or any(
        current.time - previous.time != timeframe.seconds
        for previous, current in pairwise(window)
    ):
        raise ValueError("Waiting for consecutive candles")
    closed = window[:-1]
    if any(
        not all(isfinite(value) for value in bar[1:])
        or not 0 < bar.low <= bar.open <= bar.high
        or not bar.low <= bar.close <= bar.high
        for bar in closed
    ):
        raise ValueError("Invalid closed candle")
    history = [(bar.time, bar.high, bar.low, bar.close) for bar in closed]
    votes = [trigger(history[-length:]) for _, length, trigger in rules]
    return Votes(votes.count(1), votes.count(-1), len(votes))
