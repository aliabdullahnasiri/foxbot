from decimal import Decimal
from unittest.mock import Mock

import pytest
from mt5linux import MetaTrader5

from bot.core.settings import Settings
from bot.services.mt5 import MT5Service, MT5ServiceError
from bot.services.strategy import CandleSignal
from bot.services.strategy_execution import StrategyExecution, open_journal


@pytest.fixture
def entry(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("bot.services.strategy_execution.time", lambda: 181)
    settings = Settings(
        ENABLE_TRADING=True,
        MT5_LOGIN=123,
        MT5_SERVER="demo",
        MT5_SLIPPAGE_ALLOWANCE=Decimal("0.01"),
        MT5_ROUND_TRIP_COST_PER_LOT=Decimal(0),
        MT5_QUOTE_UTC_OFFSET_MINUTES=0,
        MAX_PROFIT=None,
        MAX_LOSS=None,
    )
    service = Mock(spec=MT5Service, mt5=MetaTrader5, deviation=20)
    service.account.return_value = {
        "login": 123,
        "server": "demo",
        "trade_mode": MetaTrader5.ACCOUNT_TRADE_MODE_DEMO,
        "trade_allowed": True,
        "trade_expert": True,
        "equity": 10000,
        "margin_free": 1000,
    }
    service.terminal_info.return_value = {
        "connected": True,
        "trade_allowed": True,
        "tradeapi_disabled": False,
    }
    service.symbol_info.return_value = {
        "trade_mode": MetaTrader5.SYMBOL_TRADE_MODE_FULL,
        "volume_min": 0.01,
        "volume_max": 10,
        "volume_step": 0.01,
        "point": 0.01,
        "trade_tick_size": 0.01,
        "trade_stops_level": 0,
        "trade_freeze_level": 0,
    }
    service.positions.return_value = []
    service.pending_orders.return_value = []
    service.calc_profit.return_value = Decimal(1)
    service.calc_margin.return_value = Decimal(2)
    service.get_filling_mode.return_value = 1
    service.checked_request.side_effect = lambda *args, **kwargs: (
        MT5Service.checked_request(service, *args, **kwargs)
    )
    service._order_result = MT5Service._order_result
    engine = StrategyExecution(
        service, settings, tmp_path / "journal", volume=Decimal("0.01")
    )
    signal = CandleSignal(120, "sell", Decimal(100), Decimal(1), Decimal(2))
    return engine, service, signal


def quotes(*bids):
    return [{"bid": bid, "ask": bid + 0.25, "time_msc": 181000} for bid in bids]


CHECK = {"retcode": 0, "margin_free": 900}


def test_reprice_before_single_send(entry):
    engine, service, signal = entry
    service.fresh_quote.side_effect = quotes(100, 100.25, 100.25, 100.5, 100.5, 100.5)
    service._eval.side_effect = [
        CHECK,
        CHECK,
        CHECK,
        {"retcode": MetaTrader5.TRADE_RETCODE_DONE, "deal": 42},
    ]
    assert "filled" in engine.execute(signal)
    assert service.calc_profit.call_count == service.calc_margin.call_count == 3
    request = service.checked_request.call_args.args[0]
    assert (request["price"], request["sl"], request["tp"]) == (100.5, 101.5, 98.5)
    calls = [call.args[0] for call in service._eval.call_args_list]
    assert sum("order_check" in call for call in calls) == 3
    assert sum("order_send" in call for call in calls) == 1


def test_continuous_movement_stops_after_three_checks(entry):
    engine, service, signal = entry
    service.fresh_quote.side_effect = quotes(100, 100.25, 100.25, 100.5, 100.5, 100.75)
    service._eval.return_value = CHECK
    assert "3 attempts" in engine.execute(signal)
    assert service._eval.call_count == 3
    assert all("order_check" in call.args[0] for call in service._eval.call_args_list)


def test_refresh_fails_risk_check(entry):
    engine, service, signal = entry
    service.fresh_quote.side_effect = quotes(100, 100.25, 100.25)
    service.calc_profit.side_effect = [Decimal(1), Decimal(60)]
    service._eval.return_value = CHECK
    assert "Risk limit exceeded" in engine.execute(signal)
    service._eval.assert_called_once()


def test_uncertain_send_is_not_retried(entry):
    engine, service, signal = entry
    service.fresh_quote.side_effect = quotes(100, 100)
    service._eval.side_effect = [CHECK, MT5ServiceError("connection lost")]
    assert "Pending reconciliation" in engine.execute(signal)
    service.checked_request.assert_called_once()
    with open_journal(engine.journal) as database:
        assert database.execute("SELECT status FROM attempts").fetchall() == [
            ("pending",)
        ]
