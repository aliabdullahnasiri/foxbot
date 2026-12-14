from collections import namedtuple
from decimal import Decimal
from io import StringIO
from time import time
from types import SimpleNamespace
from typing import Literal
from unittest.mock import Mock

import pytest
from click.testing import CliRunner
from mt5linux import MetaTrader5
from pydantic import SecretStr, ValidationError
from rich.console import Console

import bot.core.cli.strategy as strategy_cli
from bot.core.cli import main
from bot.core.settings import Settings
from bot.schemas.mt5.data.market_order import MarketOrder
from bot.services import mt5
from bot.services.mt5 import (
    MT5Service,
    MT5ServiceError,
)
from bot.services.strategy import FIBONACCI_RULE, RULES, Breakout, Decision
from bot.services.strategy_execution import StrategyExecution, open_journal
from bot.services.timeframe import Timeframe

SYMBOL = "XAUUSD.m"


def record(**fields):
    return namedtuple("MT5Record", fields)(**fields)


@pytest.fixture
def bridge(monkeypatch):
    remote = SimpleNamespace(
        account_info=Mock(
            return_value=record(
                trade_mode=MetaTrader5.ACCOUNT_TRADE_MODE_DEMO,
                login=1234,
                trade_allowed=True,
                trade_expert=True,
            ),
        ),
        last_error=Mock(return_value=(-1, "terminal error")),
        symbol_info=Mock(
            return_value=record(
                visible=True,
                filling_mode=1,
                trade_exemode=MetaTrader5.SYMBOL_TRADE_EXECUTION_MARKET,
                volume_min=0.01,
                volume_max=10,
                volume_step=0.01,
            ),
        ),
        symbol_select=Mock(return_value=True),
        symbol_info_tick=Mock(return_value=record(bid=2500, ask=2500.25)),
        positions_get=Mock(
            return_value=(
                record(
                    ticket=42,
                    symbol=SYMBOL,
                    volume=0.05,
                    type=MetaTrader5.POSITION_TYPE_BUY,
                    sl=2490,
                    tp=2510,
                ),
            ),
        ),
        orders_get=Mock(return_value=(record(ticket=17, symbol=SYMBOL),)),
        history_deals_get=Mock(return_value=(record(ticket=23, position_id=42),)),
        order_check=Mock(return_value=record(retcode=0, request=object())),
        order_send=Mock(side_effect=AssertionError("Unexpected order submission")),
    )
    client = Mock(spec=MetaTrader5)
    for name in dir(MetaTrader5):
        if name.isupper():
            setattr(client, name, getattr(MetaTrader5, name))
    client.initialize.return_value = True
    client.login.return_value = True
    client.eval.side_effect = lambda expression: eval(
        expression,
        {
            "mt5": remote,
            "__builtins__": {"dict": dict, "tuple": tuple, "float": float, "int": int},
        },
    )
    factory = Mock(return_value=client)
    monkeypatch.setattr(mt5, "MetaTrader5", factory)
    bridge = SimpleNamespace(
        remote=remote,
        client=client,
        factory=factory,
        allow_send=False,
    )
    yield bridge
    if not bridge.allow_send:
        remote.order_send.assert_not_called()


@pytest.fixture
def service(bridge):
    with MT5Service() as connected:
        yield connected


def test_connect_and_disconnect(bridge):
    service = MT5Service(
        "mt5.local",
        18813,
        login=1234,
        password="test-password",
        server="Demo",
    )
    assert service.connect() is service
    assert service.mt5 is bridge.client
    bridge.factory.assert_called_once_with(host="mt5.local", port=18813)
    bridge.client.initialize.assert_called_once_with()
    bridge.client.login.assert_called_once_with(
        1234,
        password="test-password",
        server="Demo",
    )
    with pytest.raises(MT5ServiceError, match="Already connected"):
        service.connect()
    service.disconnect()
    service.disconnect()
    bridge.client.shutdown.assert_called_once_with()
    with pytest.raises(MT5ServiceError, match="not connected"):
        _ = service.mt5


def test_context_manager_cleans_up_on_error(bridge):
    with pytest.raises(RuntimeError, match="operation failed"), MT5Service() as service:
        assert service.mt5 is bridge.client
        raise RuntimeError("operation failed")
    bridge.client.login.assert_not_called()
    bridge.client.shutdown.assert_called_once_with()


@pytest.mark.parametrize(
    "credentials",
    [{"login": 1234}, {"password": ""}, {"server": "Demo"}],
)
def test_connect_rejects_partial_credentials(bridge, credentials):
    with pytest.raises(ValueError, match="together"):
        MT5Service(**credentials).connect()
    bridge.factory.assert_not_called()


@pytest.mark.parametrize("stage", ["initialize", "login"])
def test_connect_handles_terminal_failure(bridge, stage):
    getattr(bridge.client, stage).return_value = False
    service = MT5Service(login=1234, password="test-password", server="Demo")
    with pytest.raises(MT5ServiceError, match=r"MT5 .* failed"):
        service.connect()
    bridge.client.shutdown.assert_called_once_with()


def test_connect_sanitizes_bridge_failure(bridge):
    bridge.factory.side_effect = OSError("bridge details")
    with pytest.raises(MT5ServiceError, match=r"^MT5 connection failed$"):
        MT5Service().connect()
    bridge.client.shutdown.assert_not_called()


def test_disconnect_clears_connection_even_if_shutdown_fails(bridge):
    service = MT5Service().connect()
    bridge.client.shutdown.side_effect = OSError("bridge unavailable")
    with pytest.raises(MT5ServiceError, match="shutdown failed"):
        service.disconnect()
    with pytest.raises(MT5ServiceError, match="not connected"):
        _ = service.mt5


def test_account_and_last_error(service, bridge):
    assert service.account() == dict(bridge.remote.account_info.return_value._asdict())
    assert service.last_error() == (-1, "terminal error")


def test_read_wraps_bridge_error(service, bridge):
    bridge.client.eval.side_effect = EOFError
    with pytest.raises(MT5ServiceError, match="bridge call failed"):
        service.account()


def test_symbol_info_selects_hidden_symbol(service, bridge):
    info = bridge.remote.symbol_info.return_value
    bridge.remote.symbol_info.side_effect = [info._replace(visible=False), info]
    assert service.symbol_info(SYMBOL)["visible"] is True
    bridge.remote.symbol_select.assert_called_once_with(SYMBOL, True)


@pytest.mark.parametrize("selects", [False, True])
def test_symbol_info_rejects_unavailable_symbol(service, bridge, selects):
    bridge.remote.symbol_info.return_value = record(visible=False)
    bridge.remote.symbol_select.return_value = selects
    with pytest.raises(MT5ServiceError, match=r"Cannot enable|still not visible"):
        service.symbol_info(SYMBOL)


def test_tick(service, bridge):
    assert service.tick(SYMBOL) == {"bid": 2500, "ask": 2500.25}
    bridge.remote.symbol_info_tick.assert_called_once_with(SYMBOL)


@pytest.mark.parametrize(("bid", "ask"), [(0, 1), (2, 1), (1, float("nan"))])
def test_tick_rejects_bad_prices(service, bridge, bid, ask):
    bridge.remote.symbol_info_tick.return_value = record(bid=bid, ask=ask)
    with pytest.raises(MT5ServiceError, match="Invalid tick prices"):
        service.tick(SYMBOL)


@pytest.fixture
def execution(bridge, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    api = MetaTrader5
    remote = bridge.remote
    remote.account_info.return_value = record(
        trade_mode=api.ACCOUNT_TRADE_MODE_DEMO,
        login=1234,
        server="Broker",
        trade_allowed=True,
        trade_expert=True,
        equity=10000.0,
        balance=10000.0,
        margin_free=10000.0,
        credit=0.0,
    )
    remote.symbol_info.return_value = record(
        visible=True,
        filling_mode=1,
        trade_exemode=api.SYMBOL_TRADE_EXECUTION_MARKET,
        trade_mode=api.SYMBOL_TRADE_MODE_FULL,
        point=0.01,
        trade_tick_size=0.01,
        trade_stops_level=10,
        trade_freeze_level=0,
        volume_min=0.01,
        volume_max=10,
        volume_step=0.01,
    )
    remote.symbol_info_tick.return_value = record(
        bid=2500,
        ask=2500.25,
        time_msc=int(time() * 1000),
    )
    remote.terminal_info = Mock(
        return_value=record(
            connected=True, trade_allowed=True, tradeapi_disabled=False
        ),
    )
    remote.positions_get.return_value = ()
    remote.orders_get.return_value = ()
    remote.history_deals_get.return_value = ()
    remote.order_calc_profit = Mock(
        side_effect=lambda _side, _symbol, lots, entry, stop: (
            -round(abs(entry - stop) * lots * 100, 8)
        ),
    )
    remote.order_calc_margin = Mock(return_value=100)
    remote.order_check.return_value = record(
        retcode=0,
        margin_free=9900,
        request=object(),
    )
    remote.order_send.side_effect = None
    remote.order_send.return_value = record(
        retcode=api.TRADE_RETCODE_DONE,
        deal=123,
        order=456,
    )
    settings = Settings(
        ENABLE_TRADING=True,
        ENABLE_REAL_TRADING=False,
        MT5_SYMBOL=SYMBOL,
        MT5_LOGIN=1234,
        MT5_SERVER="Broker",
        MT5_PASSWORD=SecretStr("fixture-password"),
        MT5_SLIPPAGE_ALLOWANCE=Decimal("0.25"),
        MT5_ROUND_TRIP_COST_PER_LOT=Decimal(5),
    )
    order = MarketOrder(
        side="buy",
        entry=Decimal(2500),
        stop=Decimal(2498),
        target=Decimal(2504),
        volume=Decimal(2),
    )
    return bridge, settings, order


@pytest.mark.parametrize(("side", "price"), [("buy", 2500.25), ("sell", 2500)])
def test_fixed_volume_order(execution, monkeypatch, side, price):
    bridge, settings, _ = execution
    monkeypatch.setattr("bot.core.settings.get_settings", lambda: settings)
    bridge.remote.account_info.return_value = record(
        login=45,
        server="Other",
        trade_mode=2,
    )
    args = [
        "mt5",
        "order",
        side,
        "--volume",
        "2",
        "--sl",
        "2498" if side == "buy" else "2504",
        "--tp",
        "2504" if side == "buy" else "2498",
    ]
    runner = CliRunner()
    preview = runner.invoke(main, args)
    assert preview.exit_code == 0, preview.output
    assert str(price) in preview.output
    bridge.remote.order_send.assert_not_called()
    bridge.allow_send = True
    submitted = runner.invoke(main, [*args, "--submit"])
    assert submitted.exit_code == 0, submitted.output
    request = bridge.remote.order_send.call_args.args[0]
    assert request["volume"] == 2
    assert request["price"] == price
    bridge.remote.order_send.assert_called_once()
    bridge.remote.order_calc_profit.assert_not_called()
    bridge.remote.order_calc_margin.assert_not_called()


def test_broker_check_failure_blocks_send(execution):
    bridge, settings, order = execution
    bridge.remote.order_check.return_value = record(retcode=1, comment="invalid stops")
    with MT5Service() as service, pytest.raises(MT5ServiceError, match="invalid stops"):
        MT5Service.execute_market_order(service, settings, order, submit=True)


@pytest.mark.parametrize(
    ("age_ms", "error"),
    [(-2270, None), (-3000, None), (-3001, "ahead"), (10001, "stale")],
)
def test_manual_order_quote_freshness(execution, service, monkeypatch, age_ms, error):
    bridge, settings, order = execution
    now = 1_800_000_000
    settings.MAX_QUOTE_AGE_SECONDS = 10
    settings.MT5_QUOTE_UTC_OFFSET_MINUTES = 120
    monkeypatch.setattr(mt5, "time", lambda: now)
    tick = bridge.remote.symbol_info_tick
    tick.return_value = tick.return_value._replace(
        time_msc=(now + 7200) * 1000 - age_ms,
    )

    if error is None:
        result = MT5Service.execute_market_order(service, settings, order)
        assert result["status"] == "dry_run"
        bridge.remote.order_check.assert_called_once()
    else:
        with pytest.raises(MT5ServiceError, match=error):
            MT5Service.execute_market_order(service, settings, order)
        bridge.remote.order_check.assert_not_called()


def test_uncertain_send_reports_failure_without_retry(execution):
    bridge, settings, order = execution
    bridge.allow_send = True
    bridge.remote.order_send.side_effect = OSError("bridge disconnected")
    with MT5Service() as service, pytest.raises(MT5ServiceError, match="uncertain"):
        MT5Service.execute_market_order(service, settings, order, submit=True)
    bridge.remote.order_send.assert_called_once()


@pytest.mark.parametrize(
    "changes",
    [{"volume": Decimal(0)}, {"stop": Decimal(2501)}, {"side": "hold"}],
)
def test_market_order_schema_rejects_invalid_fields(execution, changes):
    _, _, order = execution
    with pytest.raises(ValidationError):
        MarketOrder.model_validate(order.model_dump() | changes)


@pytest.mark.parametrize("side", ["buy", "sell"])
def test_nested_market_order(execution, monkeypatch, side):
    bridge, settings, _ = execution
    monkeypatch.setattr("bot.core.settings.get_settings", lambda: settings)
    stop, target = ("2498", "2504") if side == "buy" else ("2504", "2498")
    result = CliRunner().invoke(
        main,
        ["mt5", "order", side, "--volume", "0.02", "--sl", stop, "--tp", target],
    )
    assert result.exit_code == 0, result.output
    assert f"Preview {side} 0.02 lots" in result.output

    bridge.allow_send = True
    submitted = CliRunner().invoke(
        main,
        [
            "mt5",
            "order",
            side,
            "--volume",
            "0.02",
            "--sl",
            stop,
            "--tp",
            target,
            "--submit",
        ],
    )
    assert submitted.exit_code == 0, submitted.output
    assert "Fill price" in submitted.output
    assert (
        "Latest bid  2500" if side == "buy" else "Latest ask  2500.25"
    ) in submitted.output
    bridge.remote.order_send.assert_called_once()


@pytest.mark.parametrize("is_buy", [True, False])
def test_list_and_close_position(execution, monkeypatch, is_buy):
    bridge, settings, _ = execution
    monkeypatch.setattr("bot.core.settings.get_settings", lambda: settings)
    api = bridge.client
    bridge.remote.positions_get.return_value = (
        record(
            ticket=42,
            symbol=SYMBOL,
            volume=0.02,
            type=api.POSITION_TYPE_BUY if is_buy else api.POSITION_TYPE_SELL,
        ),
    )
    runner = CliRunner()
    args = ["mt5", "order"]
    all_positions = runner.invoke(main, [*args, "list"])
    assert all_positions.exit_code == 0
    assert SYMBOL in all_positions.output
    listed = runner.invoke(main, [*args, "list", "--ticket", "42"])
    assert listed.exit_code == 0
    assert SYMBOL in listed.output
    for cell in ("Open positions", "Ticket", "Symbol", "Side", "Lots", "42", "0.02"):
        assert cell in listed.output
    empty = runner.invoke(main, [*args, "list", "--ticket", "43"])
    assert empty.exit_code == 0
    assert "No matching open positions." in empty.output
    missing = runner.invoke(main, [*args, "close", "43", "--submit"])
    assert missing.exit_code == 1
    assert "43" in missing.output
    preview = runner.invoke(main, [*args, "close", "42"])
    assert preview.exit_code == 0
    assert "Preview close 42" in preview.output
    bridge.remote.order_send.assert_not_called()
    bridge.allow_send = True
    submitted = runner.invoke(main, [*args, "close", "42", "--submit"])
    assert submitted.exit_code == 0, submitted.output
    request = bridge.remote.order_send.call_args.args[0]
    assert request == bridge.remote.order_check.call_args.args[0]
    assert request["position"] == 42
    assert request["volume"] == 0.02
    assert request["type"] == (api.ORDER_TYPE_SELL if is_buy else api.ORDER_TYPE_BUY)
    assert request["price"] == (2500 if is_buy else 2500.25)


@pytest.mark.parametrize("side", ["buy", "sell"])
@pytest.mark.parametrize("gap", [False, True])
def test_multiple_targets_move_stop(execution, monkeypatch, side, gap):
    bridge, settings, _ = execution
    remote = bridge.remote
    buy = side == "buy"
    first, final = (2504, 2510) if buy else (2496, 2490)
    remote.account_info.return_value = record(
        login=1234,
        server="Broker",
        margin_mode=bridge.client.ACCOUNT_MARGIN_MODE_RETAIL_HEDGING,
    )
    remote.history_deals_get.return_value = None
    remote.positions_get.return_value = (
        record(
            symbol=SYMBOL,
            ticket=789,
            identifier=456,
            magic=settings.MT5_MAGIC,
            sl=2490 if buy else 2510,
            tp=final,
            type=(
                bridge.client.POSITION_TYPE_BUY
                if buy
                else bridge.client.POSITION_TYPE_SELL
            ),
        ),
    )
    if gap:
        remote.initialize = Mock(return_value=True)
        remote.last_error.return_value = (-10004, "No IPC connection")
        positions = remote.positions_get.return_value
        remote.positions_get.side_effect = [positions, None, positions]
    second = first + 2 if buy else first - 2
    fill = 2500.25 if buy else 2500
    fill_result = record(
        retcode=bridge.client.TRADE_RETCODE_DONE, deal=123, order=456, price=fill
    )
    triggers = [second] if gap else [first, second]
    remote.symbol_info_tick.side_effect = [
        remote.symbol_info_tick.return_value,
        remote.symbol_info_tick.return_value,
        *[
            record(
                bid=t if buy else t - 0.25,
                ask=t + 0.25 if buy else t,
                time_msc=int(time() * 1000),
            )
            for t in triggers
        ],
    ]
    remote.order_send.side_effect = [
        fill_result,
        *[record(retcode=bridge.client.TRADE_RETCODE_DONE, deal=0) for _ in triggers],
    ]
    bridge.allow_send = True
    monkeypatch.setattr("bot.core.settings.get_settings", lambda: settings)
    args = [
        "mt5",
        "order",
        side,
        "--volume",
        "0.02",
        "--sl",
        str(2490 if buy else 2510),
        "--tp",
        str(first),
        "--tp",
        str(second),
        "--tp",
        str(final),
        "--submit",
    ]
    monkeypatch.setattr(mt5, "sleep", lambda _: None)
    result = CliRunner().invoke(main, args)
    assert result.exit_code == 0, result.output
    assert ("Current bid" if buy else "Current ask") in result.output
    assert "Order log" in result.output
    assert result.output.count("Stop updated") == len(triggers)
    assert result.output.count("Target reached") == len(triggers)
    assert "Finished" in result.output
    assert "Recent quotes" in result.output
    assert "Complete" in result.output
    if gap:
        assert "Reconnecting" in result.output
        assert "Reconnected" in result.output
        remote.initialize.assert_called_once_with(timeout=5000)
    opening, *changes = [call.args[0] for call in remote.order_send.call_args_list]
    assert [change["sl"] for change in changes] == ([first] if gap else [fill, first])
    modification = changes[-1]
    assert opening["tp"] == final
    remote.history_deals_get.assert_not_called()
    assert modification["position"] == 789
    assert modification["action"] == bridge.client.TRADE_ACTION_SLTP
    assert modification["sl"] == first
    assert modification["tp"] == final
    assert remote.order_check.call_count == 1 + len(triggers)


def test_stop_management_requires_matching_identifier(service, execution):
    bridge, settings, _ = execution
    bridge.remote.positions_get.return_value = (
        record(symbol=SYMBOL, ticket=456, identifier=999),
    )
    with pytest.raises(MT5ServiceError, match="Cannot identify open position"):
        service.trail_targets(
            {"deal": 123, "order": 456, "price": 2500},
            "sell",
            (Decimal(2496), Decimal(2490)),
            settings,
        )


def test_cli_logs_check_failure(execution, monkeypatch):
    bridge, settings, _ = execution
    monkeypatch.setattr("bot.core.settings.get_settings", lambda: settings)
    bridge.remote.order_check.return_value = record(retcode=1, comment="invalid stops")
    result = CliRunner().invoke(
        main,
        [
            "mt5",
            "order",
            "buy",
            "--sl",
            "2490",
            "--tp",
            "2510",
            "--volume",
            "0.02",
            "--submit",
        ],
    )
    assert result.exit_code == 1
    assert "Order log" in result.output
    assert "invalid stops" in result.output
    assert "Filled" not in result.output


@pytest.mark.parametrize("restored", [True, False])
def test_stop_monitor_recovery_fails_closed(service, execution, monkeypatch, restored):
    bridge, settings, _ = execution
    remote = bridge.remote
    remote.positions_get.return_value = None
    remote.last_error.return_value = (-10004, "No IPC connection")
    remote.initialize = Mock(return_value=restored)
    monkeypatch.setattr(mt5, "sleep", lambda _: None)
    fill = {
        "deal": 123,
        "order": 456,
        "price": 2500,
        "managed_account": (1234, "Other broker"),
    }
    with pytest.raises(
        MT5ServiceError, match="Account changed" if restored else "recovery failed"
    ):
        service.trail_targets(fill, "sell", (Decimal(2496), Decimal(2490)), settings)
    assert remote.initialize.call_count == (1 if restored else 3)
    remote.order_check.assert_not_called()


@pytest.mark.parametrize("enabled", [True, False])
def test_strategy_dry_run_reads_bars_and_checks_quote(
    bridge, tmp_path, monkeypatch, enabled
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MT5_SYMBOL", SYMBOL)
    monkeypatch.setenv("STRATEGY_BREAKOUT_1_ENABLED", str(enabled).lower())
    monkeypatch.setattr(strategy_cli, "time", lambda: 181.0)
    monkeypatch.setattr(mt5, "time", lambda: 181.0)
    bridge.remote.TIMEFRAME_M1 = MetaTrader5.TIMEFRAME_M1
    bridge.remote.copy_rates_from_pos = Mock(
        return_value=(
            {"time": 60, "high": 2500, "low": 2497, "close": 2499},
            {"time": 120, "high": 2503, "low": 2499, "close": 2501},
            {"time": 180, "high": 2504, "low": 2500, "close": 2502},
        ),
    )
    bridge.remote.symbol_info_tick.return_value = record(
        bid=2501,
        ask=2501.25,
        time_msc=180500,
    )

    result = CliRunner().invoke(main, ["strategy", "run", "--once", "-t", "M1"])

    assert result.exit_code == 0, result.output
    assert "Strategy monitor" in result.output
    assert f"{82 + enabled} strategies" in result.output
    assert "1970-01-01 00:03 UTC" in result.output
    assert ("Spread 0.25" in result.output) == enabled
    assert ("breakout-1" in result.output) == enabled
    assert "BUY" in result.output
    assert ("Passed" in result.output) == enabled
    assert "Warming up" in result.output
    assert "channel-20" in result.output
    bridge.remote.copy_rates_from_pos.assert_called_once_with(
        SYMBOL,
        MetaTrader5.TIMEFRAME_M1,
        0,
        62,
    )
    assert bridge.remote.symbol_info_tick.call_count == int(enabled)
    bridge.remote.order_check.assert_not_called()
    bridge.remote.order_send.assert_not_called()


@pytest.mark.parametrize(
    "case",
    [
        (9, True, False, 0),
        (10, True, False, 1),
        (18, False, False, 0),
        (1, True, True, 1),
    ],
)
def test_all_timeframes_finish_scan_before_one_trade(
    execution, tmp_path, monkeypatch, case
):
    support, submit, ignore_abstains, expected = case
    bridge, settings, _ = execution
    settings.STRATEGY_IGNORE_ABSTAINS = ignore_abstains
    bridge.allow_send = bool(expected)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr("bot.core.settings.get_settings", lambda: settings)
    periods = {}
    for period in Timeframe:
        key = f"TIMEFRAME_{period.name}"
        value = getattr(MetaTrader5, key)
        setattr(bridge.remote, key, value)
        periods[value] = period
    closed = int(time()) - 1

    def rates(_symbol, code, _start, count):
        period = periods[code]
        rows = [
            {
                "time": closed - i * period.seconds,
                "high": 2499,
                "low": 2498,
                "close": 2499,
            }
            for i in range(count, 0, -1)
        ]
        if list(Timeframe).index(period) < support:
            rows[-1].update(high=2501, low=2499, close=2500)
        return rows

    bridge.remote.copy_rates_from_pos = Mock(side_effect=rates)

    def send(_request):
        assert bridge.remote.copy_rates_from_pos.call_count == len(Timeframe)
        return record(retcode=MetaTrader5.TRADE_RETCODE_DONE, deal=123, order=456)

    bridge.remote.order_send.side_effect = send
    monkeypatch.setattr(strategy_cli, "select_rule", lambda *_: "breakout-1")
    tick = bridge.remote.symbol_info_tick.return_value
    bridge.remote.symbol_info_tick.return_value = tick._replace(bid=2499.75, ask=2500)

    def advance(_delay):
        if bridge.remote.symbol_info_tick.return_value.ask > 2500:
            raise KeyboardInterrupt
        bridge.remote.symbol_info_tick.return_value = tick._replace(
            time_msc=tick.time_msc + 1
        )

    monkeypatch.setattr(strategy_cli, "sleep", advance)
    args = ["strategy", "run"]
    if submit:
        args.extend(["--submit", "--volume", "0.01"])
    result = CliRunner().invoke(main, args)
    assert result.exit_code == 1, result.output
    assert "All timeframes" in result.output
    assert f"BUY {support}" in result.output
    assert ("BUY 100.00%" if ignore_abstains else "Need 10 of 18") in result.output
    assert bridge.remote.copy_rates_from_pos.call_count == len(Timeframe)
    assert bridge.remote.order_send.call_count == expected


def test_strategy_live_view_refreshes_then_restores_terminal(
    bridge, tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MT5_SYMBOL", SYMBOL)
    monkeypatch.setattr(strategy_cli, "time", lambda: 181.0)
    monkeypatch.setattr(strategy_cli, "sleep", Mock(side_effect=KeyboardInterrupt))
    bridge.remote.TIMEFRAME_M1 = MetaTrader5.TIMEFRAME_M1
    bridge.remote.copy_rates_from_pos = Mock(
        return_value=(
            {"time": 60, "high": 2500, "low": 2497, "close": 2499},
            {"time": 120, "high": 2503, "low": 2499, "close": 2501},
        )
    )
    bridge.remote.symbol_info_tick.return_value = None
    stream = StringIO()
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.setenv("TTY_INTERACTIVE", "1")
    screen = Console(file=stream, force_terminal=True, width=60, height=48)
    monkeypatch.setattr(strategy_cli, "console", screen)

    result = CliRunner().invoke(main, ["strategy", "run", "-t", "M1"])

    assert result.exit_code == 1
    rendered = stream.getvalue()
    assert "Waiting for a fresh closed candle" in rendered
    assert "Quote unavailable" in rendered
    assert "Levels" in rendered
    assert "Entry 2501" in rendered
    assert "BUY" in rendered
    assert "\x1b[?25h" in rendered
    bridge.remote.order_send.assert_not_called()


def strategy_votes(
    side: Literal["buy", "sell"] = "buy", votes: int = 42
) -> list[Decision]:
    opposite = "sell" if side == "buy" else "buy"
    decisions = []
    for i, (name, _, _) in enumerate(
        rule for rule in RULES if rule[0] != FIBONACCI_RULE
    ):
        direction = side if i < votes else opposite
        stop, target = (2498, 2504) if direction == "buy" else (2504, 2498)
        decisions.append(
            Decision(
                name,
                "candidate",
                Breakout(direction, Decimal(2500), Decimal(stop), Decimal(target)),
            )
        )
    return decisions


def test_strategy_submits_sell_with_only_active_votes(execution, service, tmp_path):
    bridge, settings, _ = execution
    bridge.allow_send = True
    decisions = strategy_votes("sell", 37)
    decisions[37:] = [
        Decision(decision.name, "no signal") for decision in decisions[37:]
    ]
    engine = StrategyExecution(service, settings, tmp_path / "journal")
    bar = int(time()) - 61

    assert "no strict majority" in engine.execute(bar, decisions)
    bridge.remote.order_send.assert_not_called()

    settings.STRATEGY_IGNORE_ABSTAINS = True
    assert "filled" in engine.execute(bar, decisions)
    request = bridge.remote.order_send.call_args.args[0]
    assert request["type"] == MetaTrader5.ORDER_TYPE_SELL
    bridge.remote.order_check.assert_called_once_with(request)
    bridge.remote.order_send.assert_called_once()


def test_strategy_submission_accepts_only_enabled_rules(execution, service, tmp_path):
    bridge, settings, _ = execution
    bridge.allow_send = True
    settings.strategy_enabled = {name: name == "breakout-1" for name, _, _ in RULES}
    engine = StrategyExecution(service, settings, tmp_path / "journal")
    bar = int(time()) - 61
    decisions = strategy_votes("sell", 1)

    assert "inconsistent strategy ballot" in engine.execute(bar, decisions)
    bridge.remote.order_send.assert_not_called()
    assert "filled" in engine.execute(bar, decisions[:1])
    assert (
        bridge.remote.order_send.call_args.args[0]["type"]
        == MetaTrader5.ORDER_TYPE_SELL
    )


@pytest.mark.parametrize("side", ["buy", "sell"])
def test_strategy_sends_one_checked_risk_sized_order_across_restarts(
    execution, service, tmp_path, side
):
    bridge, settings, _ = execution
    bridge.allow_send = True
    journal = tmp_path / "attempts.sqlite3"
    engine = StrategyExecution(service, settings, journal)
    bar = int(time()) - 61
    signals = strategy_votes(side)
    assert "filled" in engine.execute(bar, signals)
    request = bridge.remote.order_send.call_args.args[0]
    signal = signals[0].signal
    assert signal is not None
    assert request["sl"] == signal.stop
    assert request["tp"] == request["price"] + 2 * (request["price"] - request["sl"])
    assert request["volume"] == (0.17 if side == "buy" else 0.10)
    assert request["comment"] == f"fb-m1-{bar}"
    assert bridge.remote.order_check.call_args.args[0] == request
    assert "already attempted" in StrategyExecution(service, settings, journal).execute(
        bar, signals
    )
    bridge.remote.order_send.assert_called_once()


@pytest.mark.parametrize(
    "case",
    [
        ("ENABLE_TRADING", False, "ENABLE_TRADING"),
        ("MT5_ROUND_TRIP_COST_PER_LOT", None, "ROUND_TRIP_COST"),
        ("MT5_SLIPPAGE_ALLOWANCE", None, "SLIPPAGE_ALLOWANCE"),
    ],
)
def test_strategy_requires_explicit_settings(execution, service, tmp_path, case):
    field, value, reason = case
    _, settings, _ = execution
    setattr(settings, field, value)
    with pytest.raises(MT5ServiceError, match=reason):
        StrategyExecution(service, settings, tmp_path / "journal")


@pytest.mark.parametrize(
    "case",
    [
        (
            "account_info",
            {"trade_mode": MetaTrader5.ACCOUNT_TRADE_MODE_REAL},
            "demo account",
        ),
        ("account_info", {"login": 999}, "demo account"),
        ("account_info", {"equity": 1}, "Risk limit exceeded"),
        ("account_info", {"margin_free": 1}, "Insufficient margin"),
        ("symbol_info", {"trade_stops_level": 1000}, "Invalid stop"),
        ("symbol_info_tick", {"ask": 2501}, "Spread or entry"),
        ("symbol_info_tick", {"time_msc": 1000}, "stale"),
        ("order_check", {"retcode": 1}, "Broker order check"),
    ],
)
def test_strategy_rejects_broker_conditions(execution, service, tmp_path, case):
    method, changes, reason = case
    bridge, settings, _ = execution
    engine = StrategyExecution(service, settings, tmp_path / "journal")
    remote = getattr(bridge.remote, method)
    remote.return_value = remote.return_value._replace(**changes)
    assert reason in engine.execute(int(time()) - 61, strategy_votes())


@pytest.mark.parametrize("method", ["positions_get", "orders_get"])
def test_strategy_requires_flat_symbol(execution, service, tmp_path, method):
    bridge, settings, _ = execution
    engine = StrategyExecution(service, settings, tmp_path / "journal")
    getattr(bridge.remote, method).return_value = (record(symbol=SYMBOL, ticket=1),)
    assert "already exists" in engine.execute(int(time()) - 61, strategy_votes())


@pytest.fixture
def previous_strategy_position(execution, service, tmp_path):
    bridge, settings, _ = execution
    engine = StrategyExecution(service, settings, tmp_path / "journal")
    bar = int(time()) - 61
    engine.reserve(bar - 60, "previous")
    engine.finish(bar - 60, "filled", 21)
    bridge.remote.positions_get.return_value = (
        record(
            ticket=34,
            identifier=33,
            type=MetaTrader5.POSITION_TYPE_BUY,
            symbol=SYMBOL,
            volume=0.01,
            magic=settings.MT5_MAGIC,
        ),
    )
    bridge.remote.history_deals_get.return_value = (
        record(
            ticket=21,
            entry=MetaTrader5.DEAL_ENTRY_IN,
            magic=settings.MT5_MAGIC,
            comment=f"fb-m1-{bar - 60}",
        ),
    )
    return bridge, engine, bar


@pytest.mark.parametrize("side", ["buy", "sell"])
def test_strategy_replaces_previous_position(previous_strategy_position, side):
    bridge, engine, bar = previous_strategy_position
    bridge.allow_send = True

    def fill(request):
        if "position" in request:
            assert request["position"] == 34
            bridge.remote.positions_get.return_value = ()
        return record(retcode=MetaTrader5.TRADE_RETCODE_DONE, deal=77)

    bridge.remote.order_send.side_effect = fill
    assert "Closed 1" in engine.execute(bar, strategy_votes(side))
    assert bridge.remote.order_send.call_count == 2
    replacement = bridge.remote.order_send.call_args.args[0]
    assert replacement["type"] == (
        MetaTrader5.ORDER_TYPE_BUY if side == "buy" else MetaTrader5.ORDER_TYPE_SELL
    )
    assert "already attempted" in engine.execute(bar, strategy_votes(side))
    assert bridge.remote.order_send.call_count == 2


def test_replacement_requires_valid_entry(previous_strategy_position):
    bridge, engine, bar = previous_strategy_position
    bridge.remote.order_check.return_value = record(retcode=1, comment="invalid")
    assert "order check failed" in engine.execute(bar, strategy_votes())
    bridge.remote.order_send.assert_not_called()


def test_uncertain_close_blocks_reopening(previous_strategy_position):
    bridge, engine, bar = previous_strategy_position
    bridge.allow_send = True
    bridge.remote.order_send.side_effect = OSError("IPC lost")
    assert "Pending reconciliation" in engine.execute(bar, strategy_votes())
    assert "Awaiting broker reconciliation" in engine.execute(bar, strategy_votes())
    comment = bridge.remote.order_send.call_args.args[0]["comment"]
    bridge.remote.positions_get.return_value = ()
    bridge.remote.history_deals_get.return_value = (
        record(
            ticket=22,
            entry=MetaTrader5.DEAL_ENTRY_OUT,
            position_id=33,
            symbol=SYMBOL,
            magic=engine.settings.MT5_MAGIC,
            comment=comment,
        ),
    )
    assert "already attempted" in engine.execute(bar, strategy_votes())
    bridge.remote.order_send.assert_called_once()


def test_strategy_requires_fresh_unambiguous_signal(execution, service, tmp_path):
    _, settings, _ = execution
    engine = StrategyExecution(service, settings, tmp_path / "journal")
    assert "expired" in engine.execute(int(time()) - 180, strategy_votes())
    votes = strategy_votes(votes=41)
    votes[-1] = Decision(votes[-1].name, "no signal")
    assert "no strict majority" in engine.execute(int(time()) - 61, votes)
    assert "ballot" in engine.execute(int(time()) - 61, votes[:1] * len(RULES))


def test_strategy_verifies_account_at_dispatch(execution, service, tmp_path):
    bridge, settings, _ = execution
    engine = StrategyExecution(service, settings, tmp_path / "journal")
    account = bridge.remote.account_info.return_value
    bridge.remote.account_info.side_effect = [
        account,
        account,
        account._replace(trade_mode=MetaTrader5.ACCOUNT_TRADE_MODE_REAL),
    ]
    assert "rejected" in engine.execute(int(time()) - 61, strategy_votes())


def test_strategy_pending_reconciles_only_with_matching_deal(
    execution, service, tmp_path
):
    bridge, settings, _ = execution
    engine = StrategyExecution(service, settings, tmp_path / "journal")
    bridge.allow_send = True
    bridge.remote.order_send.side_effect = OSError("IPC lost")
    bar = int(time()) - 61
    signals = strategy_votes()
    assert "Pending reconciliation" in engine.execute(bar, signals)
    assert "Awaiting broker reconciliation" in engine.execute(bar, signals)
    bridge.remote.history_deals_get.return_value = (
        record(
            ticket=999, magic=settings.MT5_MAGIC, symbol=SYMBOL, comment=f"fb-m1-{bar}"
        ),
    )
    assert "already attempted" in engine.execute(bar, signals)
    bridge.remote.order_send.assert_called_once()


def test_legacy_pending_order_blocks_other_timeframes(execution, service, tmp_path):
    bridge, settings, _ = execution
    journal = tmp_path / "journal"
    bar = int(time()) - 301
    with open_journal(journal) as db:
        db.execute(
            "CREATE TABLE attempts (server TEXT, login INTEGER, symbol TEXT, "
            "bar INTEGER, strategy TEXT, magic INTEGER, status TEXT, deal INTEGER, "
            "PRIMARY KEY(server,login,symbol,bar))"
        )
        db.execute(
            "INSERT INTO attempts VALUES (?,?,?,?,'old-rule',?,'pending',NULL)",
            (settings.MT5_SERVER, settings.MT5_LOGIN, SYMBOL, bar, settings.MT5_MAGIC),
        )
    engine = StrategyExecution(service, settings, journal, timeframe=Timeframe.M5)
    assert "Awaiting broker reconciliation" in engine.execute(bar, strategy_votes())
    bridge.remote.history_deals_get.return_value = (
        record(
            ticket=99, magic=settings.MT5_MAGIC, symbol=SYMBOL, comment=f"fb-m1-{bar}"
        ),
    )
    engine.reconcile()
    engine.reserve(bar, "m5-rule")
    with open_journal(journal) as db:
        assert db.execute(
            "SELECT timeframe,status,deal FROM attempts ORDER BY timeframe"
        ).fetchall() == [
            ("M1", "filled", 99),
            ("M5", "pending", None),
        ]
    bridge.remote.order_send.assert_not_called()


@pytest.mark.parametrize("consensus", [False, True])
@pytest.mark.parametrize("volume", [None, "0.03"])
@pytest.mark.parametrize("period", [Timeframe.M1, Timeframe.M5])
def test_strategy_submit_cli_executes_signal(
    execution, tmp_path, monkeypatch, volume, period, consensus
):
    bridge, settings, _ = execution
    settings.STRATEGY_CONSENSUS_ENTRY = consensus
    if consensus:
        settings.STRATEGY_IGNORE_ABSTAINS = True
        settings.strategy_enabled = {
            name: name in {"breakout-1", "fibonacci-retracement-32"}
            for name, _, _ in RULES
        }
    bridge.allow_send = True
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr("bot.core.settings.get_settings", lambda: settings)
    bar = int(time()) - period.seconds - 1
    constant = f"TIMEFRAME_{period.name}"
    setattr(bridge.remote, constant, getattr(MetaTrader5, constant))
    bridge.remote.copy_rates_from_pos = Mock(
        return_value=(
            *(
                {
                    "time": bar - i * period.seconds,
                    "high": 2499,
                    "low": 2498,
                    "close": 2499,
                }
                for i in range(61, 0, -1)
            ),
            {"time": bar, "high": 2501, "low": 2499, "close": 2500},
        )
    )
    selector = Mock(return_value="breakout-1")
    monkeypatch.setattr(strategy_cli, "select_rule", selector)
    tick = bridge.remote.symbol_info_tick.return_value
    bridge.remote.symbol_info_tick.return_value = tick._replace(bid=2499.75, ask=2500)

    def advance(_delay):
        if bridge.remote.order_send.called:
            raise KeyboardInterrupt
        if bridge.remote.symbol_info_tick.return_value.ask > 2500:
            pytest.fail("Expected one order after crossing")
        bridge.remote.symbol_info_tick.return_value = tick._replace(
            time_msc=tick.time_msc + 1
        )

    monkeypatch.setattr(strategy_cli, "sleep", advance)
    args = ["strategy", "run", "--submit"]
    args.extend(["--timeframe", period.name.lower()])
    if consensus:
        args.append("--once")
    if volume is not None:
        args.extend(["--volume", volume])
    result = CliRunner().invoke(main, args)
    assert result.exit_code == (0 if consensus else 1), result.output
    if consensus:
        selector.assert_not_called()
    assert "Demo execution" in result.output
    assert period.name in result.output
    assert (
        bridge.remote.order_send.call_args.args[0]["comment"]
        == f"fb-{period.name.lower()}-{bar}"
    )
    assert "filled" in result.output
    bridge.remote.order_send.assert_called_once()
    if volume is not None:
        assert bridge.remote.order_send.call_args.args[0]["volume"] == float(volume)


@pytest.mark.parametrize("volume", ["0.001", "0.015", "11"])
def test_strategy_cli_rejects_broker_volume_at_startup(execution, monkeypatch, volume):
    bridge, settings, _ = execution
    monkeypatch.setattr("bot.core.settings.get_settings", lambda: settings)
    result = CliRunner().invoke(
        main, ["strategy", "run", "--submit", "--volume", volume]
    )
    assert result.exit_code == 1, result.output
    assert f"cannot accept {volume} lots" in result.output
    assert "minimum 0.01" in result.output
    assert "step 0.01" in result.output
    bridge.remote.order_check.assert_not_called()
    bridge.remote.order_send.assert_not_called()


def test_strategy_rejects_requested_volume_over_budget(execution, service, tmp_path):
    bridge, settings, _ = execution
    engine = StrategyExecution(
        service, settings, tmp_path / "journal", volume=Decimal(1)
    )
    assert "Risk limit exceeded" in engine.execute(
        int(time()) - 61, strategy_votes()
    )
    bridge.remote.order_check.assert_not_called()


@pytest.mark.parametrize(
    ("args", "reason"),
    [
        (["--volume", "0.10"], "--volume requires --submit"),
        (["--submit", "--volume", "abc"], "Enter a decimal lot size"),
        (["--submit", "--volume", "NaN"], "finite and positive"),
        (["--submit", "--volume", "0"], "finite and positive"),
    ],
)
def test_strategy_cli_rejects_invalid_volume(bridge, args, reason):
    result = CliRunner().invoke(main, ["strategy", "run", *args])
    assert result.exit_code == 2, result.output
    assert reason in result.output
    bridge.factory.assert_not_called()


@pytest.mark.parametrize(("pnl", "field"), [(52, "MAX_PROFIT"), (-48, "MAX_LOSS")])
def test_daily_limit_counts_owned_deals_after_costs_and_latches(
    execution, service, tmp_path, pnl, field
):
    bridge, settings, _ = execution
    setattr(settings, field, Decimal(50))
    engine = StrategyExecution(service, settings, tmp_path / "journal")
    engine.reserve(60, "breakout-1")
    engine.finish(60, "filled", 123)
    entry = record(entry=0, ticket=123, magic=settings.MT5_MAGIC, comment="fb-m1-60")

    def history(*args, **kwargs):
        if kwargs:
            return (entry,)
        return tuple(
            record(
                symbol=SYMBOL,
                type=1,
                position_id=99,
                time_msc=i,
                ticket=i,
                profit=net,
                commission=-1,
                swap=0,
                fee=-1,
            )
            for i, net in enumerate((pnl, -pnl), 1)
        )

    bridge.remote.history_deals_get.side_effect = history
    assert "Daily strategy P&L limit reached" in engine.execute(
        int(time()) - 61, strategy_votes()
    )
    bridge.remote.order_send.assert_not_called()
