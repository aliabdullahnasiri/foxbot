import sqlite3
from contextlib import closing
from unittest.mock import MagicMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from bot import main
from bot.api.routers.analytics import journal_path
from bot.core.settings import get_settings
from bot.services.analytics import AnalyticsService
from bot.services.mt5 import MT5IPCError
from bot.services.strategy import RULES


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MT5_SERVER", "test-server")
    monkeypatch.setenv("MT5_LOGIN", "123")
    monkeypatch.setenv("MT5_SYMBOL", "XAUUSD")
    monkeypatch.setenv("MT5_QUOTE_UTC_OFFSET_MINUTES", "60")
    return get_settings()


@pytest_asyncio.fixture
async def client(tmp_path, settings):
    app = main()
    app.dependency_overrides[journal_path] = lambda: tmp_path / "journal.db"
    app.dependency_overrides[get_settings] = lambda: settings
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as http:
        yield http


@pytest.mark.asyncio
async def test_research_contract(client):
    response = await client.get("/api/analytics/research")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["bars"] == 20000
    assert len({r["name"] for r in data["rules"]}) == 33
    published = {row["name"] for row in data["rules"]}
    assert set(data["unreported_rules"]) == {name for name, _, _ in RULES} - published
    assert data["rules"][0]["wins"] == 353
    assert all(
        round(r["wins"] * 100 / r["resolved"], 1) == r["second"] for r in data["rules"]
    )


@pytest.mark.asyncio
async def test_missing_journal_stays_absent(client, tmp_path):
    response = await client.get("/api/analytics/journal")
    assert response.status_code == 200
    assert response.json()["data"]["source"] == "missing"
    assert not (tmp_path / "journal.db").exists()


@pytest.mark.asyncio
async def test_journal_unavailable_and_page_validation(client, tmp_path):
    (tmp_path / "journal.db").write_text("not sqlite")
    response = await client.get("/api/analytics/journal")
    assert response.status_code == 503
    assert response.json()["detail"] == "Strategy journal unavailable"
    for params in ({"limit": 101}, {"offset": -1}, {"limit": "oops"}):
        assert (
            await client.get("/api/analytics/journal", params=params)
        ).status_code == 422


@pytest.mark.parametrize("legacy", [True, False])
def test_journal_scope_paging_and_legacy(tmp_path, settings, legacy):
    path = tmp_path / "journal.db"
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE attempts(server,login,symbol,bar,strategy,status)")
        db.executemany(
            "INSERT INTO attempts VALUES (?,?,?,?,?,?)",
            [
                ("test-server", 123, "XAUUSD", 7200, "rule-a", "filled"),
                ("test-server", 123, "XAUUSD", 10800, "rule-b", "fc-123"),
                ("test-server", 124, "XAUUSD", 14400, "other-account", "pending"),
                ("test-server", 123, "EURUSD", 14400, "other-symbol", "rejected"),
            ],
        )
        if not legacy:
            db.execute("ALTER TABLE attempts ADD COLUMN timeframe DEFAULT 'H1'")
        db.commit()
    before = path.read_bytes()
    first = AnalyticsService.journal(path, settings, 1, 0)
    assert first.total == 2
    assert first.counts == {"closing": 1, "filled": 1}
    assert first.attempts[0].status == "closing"
    assert first.attempts[0].timeframe == ("M1" if legacy else "H1")
    assert first.attempts[0].candle_utc.timestamp() == 7200
    assert (
        AnalyticsService.journal(path, settings, 1, 1).attempts[0].strategy == "rule-a"
    )
    assert path.read_bytes() == before
    settings.MT5_LOGIN = None
    assert AnalyticsService.journal(path, settings, 1, 0).source == "unconfigured"


@pytest.mark.asyncio
async def test_fills_report_filters_and_aggregates_partial_fills(
    client, monkeypatch, tmp_path
):
    path = tmp_path / "journal.db"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "CREATE TABLE attempts(server, login, symbol, deal, magic, strategy, timeframe, bar, status)"
        )
        db.executemany(
            "INSERT INTO attempts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    "test-server",
                    123,
                    "XAUUSD",
                    100,
                    200,
                    "breakout-1",
                    "M1",
                    7140,
                    "partial",
                ),
                (
                    "test-server",
                    124,
                    "XAUUSD",
                    104,
                    200,
                    "channel-20",
                    "M1",
                    7140,
                    "filled",
                ),
            ],
        )
    before = path.read_bytes()

    factory = MagicMock()
    terminal = factory.return_value.__enter__.return_value
    terminal.account.return_value = {
        "login": 123,
        "server": "test-server",
        "currency": "USD",
    }
    deal = {
        "ticket": 100,
        "order": 99,
        "position_id": 99,
        "magic": 200,
        "symbol": "XAUUSD",
        "type": 0,
        "entry": 0,
        "volume": 0.1,
        "price": 2030.25,
        "time": 7200,
        "profit": 0,
        "commission": -0.2,
        "swap": 0,
        "fee": 0,
    }
    terminal.deals_between.return_value = [
        deal,
        {**deal, "ticket": 101, "volume": 0.2},
        {
            **deal,
            "ticket": 102,
            "order": 103,
            "type": 1,
            "entry": 1,
            "profit": 10,
            "swap": -1,
            "fee": -0.1,
        },
        {**deal, "type": 2},
        {**deal, "symbol": "EURUSD"},
    ]
    monkeypatch.setattr("bot.services.fills.MT5Service", factory)
    response = await client.get("/api/analytics/fills", params={"days": 7})
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["orders"] == 2
    assert data["total_lots"] == "0.4"
    assert data["net"] == "8.3"
    assert [row["ticket"] for row in data["fills"]] == ["102", "101", "100"]
    assert data["fills"][0]["side"] == "Sell"
    assert data["fills"][0]["phase"] == "Exit"
    assert data["fills"][0]["time"] == "1970-01-01T01:00:00Z"
    assert {row["strategy"] for row in data["fills"]} == {"breakout-1"}
    assert data["strategies"] == [
        {"rule": "breakout-1", "orders": 2, "fills": 3, "net": "8.3"}
    ]
    assert path.read_bytes() == before

    terminal.deals_between.return_value.append(
        {**deal, "ticket": 104, "order": 104, "volume": 0.1}
    )
    mixed = (await client.get("/api/analytics/fills", params={"days": 7})).json()[
        "data"
    ]
    by_ticket = {fill["ticket"]: fill["strategy"] for fill in mixed["fills"]}
    assert by_ticket == {
        "100": "breakout-1",
        "101": "breakout-1",
        "102": None,
        "104": None,
    }

    start, end = terminal.deals_between.call_args.args
    assert end - start == 7 * 86400


@pytest.mark.asyncio
async def test_fill_history_rejects_other_accounts_and_invalid_window(
    client, monkeypatch
):

    factory = MagicMock()
    terminal = factory.return_value.__enter__.return_value
    terminal.account.return_value = {"login": 124, "server": "test-server"}
    monkeypatch.setattr("bot.services.fills.MT5Service", factory)
    assert (await client.get("/api/analytics/fills?days=91")).status_code == 422
    assert (await client.get("/api/analytics/fills")).status_code == 409
    terminal.deals_between.assert_not_called()


@pytest.mark.asyncio
async def test_fill_history_retries_one_ipc_failure(client, monkeypatch):
    factory = MagicMock()
    terminal = factory.return_value.__enter__.return_value
    terminal.account.return_value = {
        "login": 123,
        "server": "test-server",
        "currency": "USD",
    }
    terminal.deals_between.side_effect = [MT5IPCError("lost bridge"), []]
    monkeypatch.setattr("bot.services.fills.MT5Service", factory)

    response = await client.get("/api/analytics/fills")

    assert response.status_code == 200
    assert response.json()["data"]["fills"] == []
    assert factory.call_count == 2
