from decimal import Decimal
from hashlib import shake_256
from itertools import batched

import pytest
from click.testing import CliRunner

from bot.core.cli import main
from bot.services.strategy import (
    RULES,
    Breakout,
    evaluate,
    evaluate_all,
    vote_direction,
)

BARS = ((60, 103, 100, 102), (120, 106, 102, 104), (180, 110, 90, 95))


@pytest.mark.parametrize(
    ("buys", "sells", "expected"),
    [(0, 37, "sell"), (10, 1, "buy"), (9, 1, None), (1, 8, None), (0, 0, None)],
)
def test_active_vote_direction_requires_more_than_ninety_percent(buys, sells, expected):
    assert vote_direction(buys, sells, len(RULES), ignore_abstains=True) == expected


def test_breakout_uses_closed_bars_and_ignores_duplicate():
    assert evaluate(BARS, 181, 0) == (
        120,
        Breakout("buy", Decimal(104), Decimal(100), Decimal(108)),
    )
    assert evaluate(BARS, 182, 120) is None


def test_stale_or_gapped_bars_do_not_trigger():
    assert evaluate(BARS[:2], 240, 0) is None
    assert evaluate((BARS[0], BARS[2]), 241, 0) == (180, None)


def test_strategy_help_exposes_dry_run_and_demo_submission():
    result = CliRunner().invoke(main, ["strategy", "run", "--help"])
    assert result.exit_code == 0
    assert "dry-run" in result.output
    assert "--submit" in result.output


def test_rules_can_signal_together_in_both_directions():
    for close, expected_side in ((102, "buy"), (98, "sell")):
        bars = tuple((i * 60, 101.0, 99.0, 100.0) for i in range(20))
        bars += ((1200, 103.0, 97.0, float(close)),)
        result = evaluate_all(bars, 1260, 0)
        assert result is not None
        stamp, decisions = result
        assert stamp == 1200
        assert [d.name for d in decisions[:3]] == [
            "breakout-1",
            "channel-20",
            "sma-cross-5-20",
        ]
        assert all(d.signal and d.signal.side == expected_side for d in decisions[:3])
        assert evaluate_all(bars, 1261, stamp) is None


def test_sma_requires_a_new_cross_and_channel_requires_a_strict_break():
    bars = tuple((i * 60, 150.0, 50.0, 100.0 + i) for i in range(21))
    result = evaluate_all(bars, 1260, 0)
    assert result is not None
    assert all(d.status == "no signal" for d in result[1][:3])


@pytest.fixture(scope="module")
def varied_bars():
    samples = shake_256(b"XAUUSD M1 test candles").digest(3600)
    close = 4000
    bars = []
    for stamp, (move, upper, lower) in enumerate(batched(samples, 3)):
        close += move % 17 - 8
        bars.append((stamp * 60, close + 1 + upper % 8, close - 1 - lower % 8, close))
    return bars


@pytest.mark.parametrize(("name", "length", "rule"), RULES, ids=[r[0] for r in RULES])
def test_rule_warms_up_and_can_generate_both_sides(name, length, rule, varied_bars):
    warmup = varied_bars[: length - 1]
    result = evaluate_all(tuple(warmup), warmup[-1][0] + 60, -1)
    assert result is not None
    assert (
        next(d.status for d in result[1] if d.name == name)
        == "waiting for consecutive bars"
    )
    sides = set()
    for end in range(length, len(varied_bars) + 1):
        window = varied_bars[end - length : end]
        signal = rule(window)
        if signal:
            assert signal.entry == window[-1][3]
            if signal.side == "buy":
                assert signal.stop < signal.entry < signal.target
            else:
                assert signal.target < signal.entry < signal.stop
            sides.add(signal.side)
            if len(sides) == 2:
                break
    assert sides == {"buy", "sell"}


def test_rules_ignore_flat_market_and_incomplete_candle():
    assert len({name for name, _, _ in RULES}) == 83
    bars = tuple((i * 60, 100, 100, 100) for i in range(61))
    result = evaluate_all((*bars, (3660, 110, 99, 109)), 3660, -1)
    assert result is not None
    assert all(d.status == "no signal" for d in result[1])
