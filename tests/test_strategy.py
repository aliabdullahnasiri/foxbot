from contextlib import nullcontext
from decimal import Decimal
from unittest.mock import Mock

import pytest
from click.testing import CliRunner
from pydantic import ValidationError

import bot.core.cli.strategy as strategy_cli
from bot.core.cli import main
from bot.core.settings import Settings
from bot.services.mt5 import Candle
from bot.services.strategy import CandleSignal, Votes, candle_votes, enabled_rules
from bot.services.strategy_indicators import TRIGGERS
from bot.services.timeframe import Timeframe

STOP = Decimal("0.70")
TARGET = Decimal("0.45")


@pytest.mark.parametrize("timeframe", list(Timeframe))
@pytest.mark.parametrize(
    ("step", "side", "stop", "target"),
    [(1, "buy", "99.55", "100.70"), (-1, "sell", "100.95", "99.80")],
)
def test_consensus_overrides_body_and_levels_follow_quote(
    timeframe, step, side, stop, target
):
    bars = tuple(
        Candle(index * timeframe.seconds, price + step * 0.1, price + 0.5, price - 0.5, price)
        for index in range(1, 63)
        for price in [100 + (index - 61) * step]
    )
    settings = Settings(STRATEGY_MIN_SIGNAL_PERCENT=Decimal(52))
    engine = Mock()
    rules = enabled_rules(settings)
    assert len({name for name, _, _ in rules}) == len(rules) == 50
    votes = candle_votes(bars, timeframe, rules)
    assert candle_votes((*bars[:-1], bars[-1]._replace(close=120)), timeframe, rules) == votes
    strategy_cli.evaluate_candle(Mock(), settings, timeframe, bars, (STOP, TARGET), engine, rules)
    engine.execute.assert_called_once()
    signal = engine.execute.call_args.args[0]
    assert signal.bar == bars[-2].time
    assert signal.side == side
    assert signal.reference == 100
    assert signal.levels(Decimal("100.25")) == (Decimal(stop), Decimal(target))
    settings.STRATEGY_MIN_SIGNAL_PERCENT = Decimal(100)
    engine.reset_mock()
    result = strategy_cli.evaluate_candle(
        Mock(), settings, timeframe, bars, (STOP, TARGET), engine, rules
    )
    assert "No consensus" in result
    engine.execute.assert_not_called()


def test_threshold_and_abstentions(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("STRATEGY_MIN_SIGNAL_PERCENT", "60.01")
    monkeypatch.setenv("STRATEGY_CHANNEL_20_ENABLED", "false")
    settings = Settings()
    assert len(enabled_rules(settings)) == 49
    assert Votes(30, 0, 50).direction(settings.STRATEGY_MIN_SIGNAL_PERCENT) is None
    assert Votes(30, 0, 50).direction(Decimal(60)) == "buy"
    assert Votes(0, 50, 50).direction(Decimal(100)) == "sell"
    assert Votes(10, 10, 50).direction(Decimal(20)) is None
    assert Votes(0, 0, 50).direction(Decimal(1)) is None


@pytest.mark.parametrize("value", ["0", "-1", "100.01", "NaN", "Infinity", "bad"])
def test_invalid_threshold(monkeypatch, value):
    monkeypatch.setenv("STRATEGY_MIN_SIGNAL_PERCENT", value)
    with pytest.raises(ValidationError, match="STRATEGY_MIN_SIGNAL_PERCENT"):
        Settings()


def test_flat_history_never_reaches_execution():
    bars = tuple(Candle(index * 60, 10, 10, 10, 10) for index in range(1, 63))
    engine = Mock()
    result = strategy_cli.evaluate_candle(
        Mock(), Settings(), Timeframe.M1, bars, (STOP, TARGET), engine, TRIGGERS
    )
    assert "No consensus" in result
    engine.execute.assert_not_called()
    with pytest.raises(ValueError, match="No strategy rules"):
        candle_votes(bars, Timeframe.M1, ())


@pytest.mark.parametrize(
    ("closed", "reason"),
    [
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
        bars = (Candle(60, 10, 11, 9, 10), closed, Candle(180, 10, 11, 9, 10))
        candle_votes(bars, Timeframe.M1, TRIGGERS[:1])


@pytest.mark.parametrize("bars", [(), (Candle(120, 11, 11, 9, 10),)])
def test_missing_candle_skipped(bars):
    with pytest.raises(ValueError, match="Need 61 closed candles"):
        candle_votes(bars, Timeframe.M1, TRIGGERS)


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
    assert "--risk-percent" in result.output


@pytest.mark.parametrize("value", ["0", "-1", "100.001", "NaN", "Infinity", "bad"])
def test_invalid_risk_rejected_before_connection(monkeypatch, value):
    connection = Mock()
    monkeypatch.setattr(strategy_cli, "connection", connection)
    result = CliRunner().invoke(main, ["strategy", "run", "--submit", "--risk-percent", value])
    assert result.exit_code == 2
    assert "--risk-percent" in result.output
    connection.assert_not_called()


def test_risk_requires_submission():
    result = CliRunner().invoke(main, ["strategy", "run", "--risk-percent", "0.2"])
    assert result.exit_code == 2
    assert "--risk-percent requires --submit" in result.output


@pytest.mark.parametrize("value", [None, "0.25", "0.5", "0.501", "2", "100"])
def test_risk_override_is_local_to_run(monkeypatch, value):
    settings = Settings(RISK_PERCENT=Decimal("0.3"))
    engine = Mock()
    monitor = Mock()
    monkeypatch.setattr(strategy_cli, "connection", lambda: nullcontext((Mock(), settings)))
    monkeypatch.setattr(strategy_cli, "StrategyExecution", engine)
    monkeypatch.setattr(strategy_cli, "monitor", monitor)
    args = [
        "strategy", "run", "--submit", "--volume", "0.01",
        "--sl-distance", "2", "--tp-distance", "4",
    ]
    if value is not None:
        args.extend(["--risk-percent", value])
    result = CliRunner().invoke(main, args)
    assert result.exit_code == 0, result.output
    assert engine.call_args.kwargs["risk_percent"] == (Decimal(value) if value else None)
    assert monitor.call_args.args[1] is engine.call_args.args[1]
    assert settings.RISK_PERCENT == Decimal("0.3")
