import pytest
from click.testing import CliRunner
from pydantic import ValidationError

from bot.core import config
from bot.core.cli import main
from bot.core.settings import Settings


def test_settings_load_env_with_environment_precedence(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("TELEGRAM_CHANNEL=@file\nTELEGRAM_API_HASH=secret\n")
    monkeypatch.setenv("TELEGRAM_CHANNEL", "@environment")
    settings = Settings()
    assert settings.TELEGRAM_CHANNEL == "@environment"
    assert "secret" not in repr(settings)


def test_strategy_ignore_abstains_is_opt_in(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("STRATEGY_IGNORE_ABSTAINS", raising=False)
    assert not Settings().STRATEGY_IGNORE_ABSTAINS
    (tmp_path / ".env").write_text("STRATEGY_IGNORE_ABSTAINS=true\n")
    assert Settings().STRATEGY_IGNORE_ABSTAINS


def test_strategy_switches_use_environment_before_dotenv(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        "STRATEGY_BREAKOUT_1_ENABLED=false\nSTRATEGY_CHANNEL_20_ENABLED=false\n"
    )
    monkeypatch.delenv("STRATEGY_BREAKOUT_1_ENABLED", raising=False)
    monkeypatch.setenv("STRATEGY_CHANNEL_20_ENABLED", "true")

    names = {name for name, _, _ in Settings().strategy_rules}
    assert "breakout-1" not in names
    assert "channel-20" in names
    assert "sma-cross-5-20" in names


def test_settings_load_mt5_credentials_from_dotenv(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name in ("MT5_LOGIN", "MT5_PASSWORD", "MT5_SERVER"):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / ".env").write_text(
        "MT5_LOGIN=12345\nMT5_PASSWORD=test-mt5-password\nMT5_SERVER=Broker-Demo\n",
    )

    settings = Settings()

    assert settings.MT5_LOGIN == 12345
    assert settings.MT5_PASSWORD.get_secret_value() == "test-mt5-password"
    assert settings.MT5_SERVER == "Broker-Demo"
    assert "test-mt5-password" not in repr(settings)


@pytest.mark.parametrize("value", ["", "   "])
def test_settings_treat_blank_mt5_login_as_unset(value, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MT5_LOGIN", value)
    assert Settings().MT5_LOGIN is None


@pytest.mark.parametrize("value", ["0", "-1", "bad"])
def test_settings_reject_invalid_mt5_login(value, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MT5_LOGIN", value)
    with pytest.raises(ValidationError, match="MT5_LOGIN"):
        Settings()


@pytest.mark.parametrize("value", ["0", "-1", "bad"])
def test_settings_reject_invalid_signal_age(value, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MAX_SIGNAL_AGE_SECONDS", value)
    with pytest.raises(ValidationError):
        Settings()


def test_cli_reports_missing_channel(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TELEGRAM_CHANNEL", "")
    monkeypatch.setattr(config, "settings", Settings())
    result = CliRunner().invoke(main, ["telegram-monitor"])
    assert result.exit_code == 1
    assert "TELEGRAM_CHANNEL" in result.output


def test_cli_lists_commands():
    result = CliRunner().invoke(main, ["--help"])
    assert result.exit_code == 0
    assert "telegram-login" in result.output
    assert "telegram-monitor" in result.output
