import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from bot import main
from bot.core.settings import get_settings


@pytest_asyncio.fixture
async def client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MAX_PROFIT", raising=False)
    monkeypatch.delenv("MAX_LOSS", raising=False)
    (tmp_path / ".env").write_text("MAX_LOSS=25\n")
    async with AsyncClient(
        transport=ASGITransport(app=main()),
        base_url="http://localhost:8000",
        headers={"Origin": "http://localhost:8000"},
    ) as http:
        yield http


@pytest.mark.asyncio
async def test_limits_replace_rule_switches_and_keep_dotenv(client, tmp_path):
    path = "/api/strategy-rules"
    before = await client.get(path)
    assert before.status_code == 200
    assert before.json() == {
        "limits": {"MAX_LOSS": "25", "MAX_PROFIT": None},
        "locked_limits": [],
    }
    response = await client.patch(path, json={"changes": {"breakout-1": True}})
    assert response.status_code == 422
    assert not (tmp_path / ".env.strategy-rules.json").exists()
    assert (await client.patch(path, json={"limits": {"MAX_LOSS": 15}})).status_code == 200
    assert get_settings().MAX_LOSS == 15
    assert (tmp_path / ".env").read_text() == "MAX_LOSS=25\n"


@pytest.mark.asyncio
async def test_protect_daily_limit_updates(client, tmp_path):
    path = "/api/strategy-rules"
    payload = {"limits": {"MAX_LOSS": None}}
    assert (
        await client.patch(path, json=payload, headers={"Origin": "http://other.test"})
    ).status_code == 403
    assert (
        await client.patch(path, json=payload, headers={"Host": "other.test"})
    ).status_code == 403
    for limits in ({}, {"INVALID": 10}, {"MAX_PROFIT": 0}, {"MAX_LOSS": "NaN"}):
        assert (await client.patch(path, json={"limits": limits})).status_code == 422
    assert not (tmp_path / ".env.strategy-limits.json").exists()


@pytest.mark.asyncio
async def test_invalid_saved_limits_fail_closed(client, tmp_path):
    path = tmp_path / ".env.strategy-limits.json"
    path.write_text("not JSON")
    assert (await client.get("/api/strategy-rules")).status_code == 503
    response = await client.patch("/api/strategy-rules", json={"limits": {"MAX_PROFIT": 1}})
    assert response.status_code == 503
    assert path.read_text() == "not JSON"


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
    assert get_settings().MAX_PROFIT == 100
    monkeypatch.setenv("MAX_PROFIT", "75")
    locked = await client.get(path)
    assert locked.json()["limits"]["MAX_PROFIT"] == "75"
    assert locked.json()["locked_limits"] == ["MAX_PROFIT"]
    assert (
        await client.patch(path, json={"limits": {"MAX_PROFIT": "80"}})
    ).status_code == 409
