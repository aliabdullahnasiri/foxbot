from decimal import Decimal
from hashlib import shake_256
from itertools import batched

import pytest
from click.testing import CliRunner

from bot.core.cli import main
from bot.core.cli.strategy import check_quote
from bot.core.settings import Settings
from bot.services.strategy import (
    FIBONACCI_RULE,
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
    for consensus in (False, True):
        assert vote_direction(
            buys, sells, len(RULES), ignore_abstains=True, consensus_entry=consensus
        ) == expected


@pytest.mark.parametrize(
    ("buys", "sells", "total", "expected"),
    [(9, 0, 10, None), (75, 0, 84, None), (76, 0, 84, "buy"),
     (0, 76, 84, "sell"), (0, 0, 0, None)],
)
def test_consensus_counts_every_enabled_rule(buys, sells, total, expected):
    assert vote_direction(
        buys, sells, total, ignore_abstains=False, consensus_entry=True
    ) == expected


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
    assert len({name for name, _, _ in RULES}) == len(RULES) == 84
    bars = tuple((i * 60, 100, 100, 100) for i in range(61))
    result = evaluate_all((*bars, (3660, 110, 99, 109)), 3660, -1)
    assert result is not None
    assert all(d.status == "no signal" for d in result[1])


@pytest.fixture
def fib_candles():
    bars = [(i * 60, 145.0, 135.0, 140.0) for i in range(33)]
    bars[9] = (540, 135.0, 100.0, 125.0)
    bars[26:] = [
        (1560, 200.0, 172.0, 186.0),
        (1620, 193.0, 171.0, 180.0),
        (1680, 184.0, 161.0, 170.0),
        (1740, 173.0, 151.0, 158.0),
        (1800, 163.0, 145.0, 150.0),
        (1860, 154.0, 139.0, 144.0),
        (1920, 155.0, 141.0, 151.0),
    ]
    return tuple(bars)


@pytest.mark.parametrize(
    ("side", "entry", "stop", "target"),
    [("buy", "151", "121.4", "227.2"), ("sell", "249", "278.6", "172.8")],
)
def test_fibonacci_uses_confirmed_swings_and_fibonacci_levels(
    fib_candles, side, entry, stop, target
):
    if side == "sell":
        fib_candles = tuple(
            (stamp, 400 - high_low, 400 - low_high, 400 - close)
            for stamp, low_high, high_low, close in fib_candles
        )
    rules = tuple(rule for rule in RULES if rule[0] == FIBONACCI_RULE)
    current = evaluate_all(fib_candles, 1980, -1, rules=rules)
    assert current
    assert current[1][0].signal == Breakout(
        side, Decimal(entry), Decimal(stop), Decimal(target)
    )
    open_candle = evaluate_all(fib_candles, 1979, -1, rules=rules)
    assert open_candle
    assert open_candle[1][0].status == "waiting for consecutive bars"


@pytest.mark.parametrize(
    ("index", "values"),
    [
        (31, (154, 125, 132)),  # previous close beyond the zone
        (31, (154, 120, 144)),  # earlier breach of the stop
        (32, (155, 140, 149)),  # no midpoint reclaim
        (32, (193, 140, 190)),  # recovery leaves insufficient reward
        (25, (200, 135, 140)),  # tied high cannot confirm the swing
    ],
)
def test_fibonacci_abstains_when_structure_or_reward_fails(fib_candles, index, values):
    bars = list(fib_candles)
    bars[index] = (bars[index][0], *values)
    rule = next(rule for rule in RULES if rule[0] == FIBONACCI_RULE)
    assert rule[2](bars) is None

@pytest.mark.parametrize(
    ("side", "stop", "target"), [("buy", "101", "99"), ("sell", "99", "101")]
)
def test_quote_check_rejects_inverted_levels(side, stop, target):
    price = Decimal(100)
    signal = Breakout(side, price, Decimal(stop), Decimal(target))
    assert check_quote(signal, price, price, Settings()) == "Outside SL/TP"
