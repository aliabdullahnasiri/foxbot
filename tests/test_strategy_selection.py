from decimal import Decimal
from unittest.mock import Mock

import pytest

from bot.services.strategy import Breakout
from bot.services.strategy_selection import EntryWatch, select_rule
from bot.services.timeframe import Timeframe


@pytest.mark.parametrize(
    ("side", "prices"),
    [
        ("buy", [101, 99, 101]),
        ("sell", [99, 101, 99]),
    ],
)
def test_watch_requires_two_distinct_ticks_and_consumes_one_crossing(side, prices):
    watch = EntryWatch(Breakout(side, Decimal(100), Decimal(98), Decimal(104)), 60)
    settings = Mock(MAX_SIGNAL_AGE_SECONDS=60, MAX_SPREAD=1, MAX_ENTRY_DEVIATION=2)
    service = Mock()
    service.fresh_quote.side_effect = [
        {"bid": p, "ask": p, "time_msc": t}
        for p, t in zip(
            [prices[0], prices[1], prices[1], prices[2]],
            [120000, 120000, 121000, 122000],
            strict=True,
        )
    ]
    assert [watch.observe(service, settings, Timeframe.M1, 123) for _ in range(5)] == [
        False,
        False,
        False,
        True,
        False,
    ]


def test_selection_requires_profitable_held_out_half_and_uses_timeframe():
    settings = Mock(
        MT5_SYMBOL="XAUUSD",
        MAX_SPREAD=Decimal("0.1"),
        MT5_SLIPPAGE_ALLOWANCE=Decimal("0.1"),
        MT5_ROUND_TRIP_COST_PER_LOT=Decimal(0),
    )
    settings.strategy_rules = (
        ("buy", 1, lambda _: Breakout("buy", Decimal(100), Decimal(99), Decimal(102))),
    )
    service = Mock()
    service.symbol_info.return_value = {}
    for period in (Timeframe.M1, Timeframe.M15):
        bars = [(i * period.seconds, 103, 99.5, 100) for i in range(1024)]
        service.candle_bars.return_value = bars
        assert select_rule(service, settings, period, 1024 * period.seconds) == "buy"
        service.candle_bars.assert_called_with("XAUUSD", 1025, period)
        service.candle_bars.return_value = [
            *bars[:512],
            *((t, h, 98, c) for t, h, _, c in bars[512:]),
        ]
        assert select_rule(service, settings, period, 1024 * period.seconds) is None
    service.candle_bars.return_value = bars[:10]
    assert select_rule(service, settings, Timeframe.M15, 1024 * 900) is None
