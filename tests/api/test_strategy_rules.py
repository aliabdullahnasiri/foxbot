import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from bot import main
from bot.core.settings import get_settings
from bot.services.strategy import FIBONACCI_RULE


@pytest_asyncio.fixture
async def client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("STRATEGY_BREAKOUT_1_ENABLED", raising=False)
    (tmp_path / ".env").write_text("STRATEGY_BREAKOUT_1_ENABLED=false\n")
    async with AsyncClient(
        transport=ASGITransport(app=main()),
        base_url="http://localhost:8000",
        headers={"Origin": "http://localhost:8000"},
    ) as http:
        yield http


@pytest.mark.asyncio
async def test_dashboard_switch_overrides_dotenv_for_new_settings(client, tmp_path):
    path = "/api/strategy-rules"
    before = await client.get(path)
    assert before.status_code == 200
    assert before.json()["data"][0] == {
        "name": "breakout-1",
        "enabled": False,
        "locked": False,
    }
    previous = get_settings()
    response = await client.patch(path, json={"changes": {"breakout-1": True}})
    assert response.status_code == 200
    assert response.json()["data"][0]["enabled"] is True
    assert "breakout-1" in {name for name, _, _ in get_settings().strategy_rules}
    assert "breakout-1" not in {name for name, _, _ in previous.strategy_rules}
    assert (tmp_path / ".env").read_text() == "STRATEGY_BREAKOUT_1_ENABLED=false\n"


@pytest.mark.asyncio
async def test_protect_rule_switches_and_preserve_shell_precedence(
    client, monkeypatch, tmp_path
):
    path = "/api/strategy-rules"
    payload = {"changes": {"breakout-1": False}}
    assert (
        await client.patch(path, json=payload, headers={"Origin": "http://other.test"})
    ).status_code == 403
    assert (
        await client.patch(path, json=payload, headers={"Host": "other.test"})
    ).status_code == 403
    assert (
        await client.patch(path, json={"changes": {"bogus": True}})
    ).status_code == 422
    assert (
        await client.patch(path, json={"changes": {"breakout-1": "false"}})
    ).status_code == 422
    monkeypatch.setenv("STRATEGY_BREAKOUT_1_ENABLED", "true")
    locked = await client.get(path)
    assert locked.json()["data"][0] == {
        "name": "breakout-1",
        "enabled": True,
        "locked": True,
    }
    assert (await client.patch(path, json=payload)).status_code == 409
    assert not (tmp_path / ".env.strategy-rules.json").exists()


@pytest.mark.asyncio
async def test_fibonacci_rule_is_listed_and_opt_in(client, monkeypatch):
    monkeypatch.delenv("STRATEGY_FIBONACCI_RETRACEMENT_32_ENABLED", raising=False)
    response = await client.get("/api/strategy-rules")
    assert response.status_code == 200
    fibonacci = next(
        rule for rule in response.json()["data"] if rule["name"] == FIBONACCI_RULE
    )
    assert fibonacci == {"name": FIBONACCI_RULE, "enabled": False, "locked": False}

    saved = await client.patch(
        "/api/strategy-rules", json={"changes": {FIBONACCI_RULE: True}}
    )
    assert saved.status_code == 200
    assert FIBONACCI_RULE in {name for name, _, _ in get_settings().strategy_rules}


@pytest.mark.asyncio
async def test_daily_limits_save_validate_clear_and_respect_shell(client, monkeypatch):
    path = "/api/strategy-rules"
    saved = await client.patch(
        path, json={"limits": {"MAX_PROFIT": "100", "MAX_LOSS": "50"}}
    )
    assert saved.status_code == 200
    assert get_settings().MAX_LOSS == 50
    assert (
        await client.patch(path, json={"limits": {"MAX_LOSS": -1}})
    ).status_code == 422
    assert (
        await client.patch(path, json={"limits": {"MAX_LOSS": None}})
    ).status_code == 200
    assert get_settings().MAX_LOSS is None
    monkeypatch.setenv("MAX_PROFIT", "75")
    assert (await client.get(path)).json()["limits"]["MAX_PROFIT"] == "75"
    assert (
        await client.patch(path, json={"limits": {"MAX_PROFIT": "80"}})
    ).status_code == 409
