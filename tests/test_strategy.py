from decimal import Decimal

import pytest
from click.testing import CliRunner

from bot.core.cli import main
from bot.services.mt5 import Candle
from bot.services.strategy import CandleSignal, candle_signal
from bot.services.timeframe import Timeframe

STOP = Decimal("0.70")
TARGET = Decimal("0.45")


@pytest.mark.parametrize("timeframe", list(Timeframe))
@pytest.mark.parametrize(
    ("opening", "side", "stop", "target"),
    [(99, "buy", "99.55", "100.70"), (101, "sell", "100.95", "99.80")],
)
def test_only_closed_body_sets_direction_and_levels_follow_quote(
    timeframe, opening, side, stop, target
):
    closed = Candle(3600, opening, 102, 98, 100)
    current = Candle(3600 + timeframe.seconds, 100, 120, 80, 80)
    signal = candle_signal((closed, current), timeframe, STOP, TARGET)
    assert signal.bar == 3600
    assert signal.side == side
    assert signal.reference == 100
    assert signal.levels(Decimal("100.25")) == (Decimal(stop), Decimal(target))
    assert candle_signal((closed, current._replace(close=120)), timeframe, STOP, TARGET) == signal


@pytest.mark.parametrize(
    ("closed", "reason"),
    [
        (Candle(120, 10, 10, 10, 10), "Flat candle"),
        (Candle(120, 10, 11, 9, 10), "Flat candle"),
        (Candle(120, 10, 11, 9, 12), "Invalid"),
        (Candle(120, 8, 11, 9, 10), "Invalid"),
        (Candle(120, float("nan"), 11, 9, 10), "Invalid"),
        (Candle(120, 10, float("inf"), 9, 11), "Invalid"),
        (Candle(120, 10, 11, 0, 11), "Invalid"),
        (Candle(60, 10, 11, 9, 11), "consecutive"),
        (Candle(180, 10, 11, 9, 11), "consecutive"),
        (Candle(240, 10, 11, 9, 11), "consecutive"),
    ],
)
def test_invalid_ambiguous_or_gapped_candle_skipped(closed, reason):
    with pytest.raises(ValueError, match=reason):
        candle_signal((closed, Candle(180, 10, 11, 9, 10)), Timeframe.M1, STOP, TARGET)


@pytest.mark.parametrize("bars", [(), (Candle(120, 11, 11, 9, 10),)])
def test_missing_candle_skipped(bars):
    with pytest.raises(ValueError, match="Need a closed candle"):
        candle_signal(bars, Timeframe.M1, STOP, TARGET)


@pytest.mark.parametrize("value", ["NaN", "-1", "0", "Infinity"])
def test_signal_requires_protective_distances(value):
    with pytest.raises(ValueError, match="finite and positive"):
        CandleSignal(120, "buy", Decimal(100), Decimal(value), TARGET)
    with pytest.raises(ValueError, match="finite and positive"):
        CandleSignal(120, "sell", Decimal(100), STOP, Decimal(value))


def test_strategy_help_exposes_dry_run_and_demo_submission():
    result = CliRunner().invoke(main, ["strategy", "run", "--help"])
    assert result.exit_code == 0
    assert "dry-run" in result.output
    assert "--submit" in result.output
    assert "--sl-distance" in result.output
    assert "--tp-distance" in result.output
