from decimal import Decimal
from typing import cast

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import (
    BaseSettings,
    EnvSettingsSource,
    InitSettingsSource,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

from bot.core.strategy_preferences import (
    LimitValue,
    read_limits,
    read_strategy_preferences,
)
from bot.services.strategy import FIBONACCI_RULE, RULES, Rule


def strategy_env_key(name: str) -> str:
    return f"STRATEGY_{name.upper().replace('-', '_')}_ENABLED"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        str_strip_whitespace=True,
        hide_input_in_errors=True,
    )

    # Telegram
    TELEGRAM_API_ID: str = ""
    TELEGRAM_API_HASH: SecretStr = SecretStr("")
    TELEGRAM_CHANNEL: str = ""
    TELEGRAM_SESSION: str = Field(default="foxbot.session", min_length=1)

    # Celery broker
    CELERY_BROKER_URL: SecretStr = SecretStr("")

    # Ollama
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "qwen2.5:3b"
    OLLAMA_TIMEOUT_SECONDS: int = Field(default=60, gt=0)

    # MetaTrader 5 account
    MT5_LOGIN: int | None = Field(default=None, gt=0)
    MT5_PASSWORD: SecretStr = SecretStr("")
    MT5_SERVER: str = ""
    MT5_SYMBOL: str = "XAUUSD"
    MT5_MAGIC: int = 20261121
    MT5_QUOTE_UTC_OFFSET_MINUTES: int = Field(default=0, ge=-840, le=840)

    # Trading limits and execution
    MAX_PROFIT: LimitValue = None
    MAX_LOSS: LimitValue = None
    RISK_PERCENT: Decimal = Field(default=Decimal("0.5"), gt=0, le=Decimal("0.5"))
    MAX_ENTRY_DEVIATION: Decimal = Field(default=Decimal(2), ge=0)
    MAX_SPREAD: Decimal = Field(default=Decimal("0.5"), ge=0)
    MAX_SIGNAL_AGE_SECONDS: int = Field(default=120, gt=0)
    MAX_QUOTE_AGE_SECONDS: int = Field(default=10, gt=0)
    ENABLE_TRADING: bool = False
    ENABLE_REAL_TRADING: bool = False
    STRATEGY_CONSENSUS_ENTRY: bool = False
    STRATEGY_IGNORE_ABSTAINS: bool = False
    strategy_enabled: dict[str, bool] = Field(default_factory=dict)
    MT5_SLIPPAGE_ALLOWANCE: Decimal | None = Field(default=None, gt=0)
    MT5_ROUND_TRIP_COST_PER_LOT: Decimal | None = Field(default=None, ge=0)

    # Logging
    LOG_LEVEL: str = "INFO"

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        env_source = cast("EnvSettingsSource", env_settings)
        dotenv_vars = cast("EnvSettingsSource", dotenv_settings).env_vars
        overrides = read_strategy_preferences()
        flags = {}
        for name, _, _ in RULES:
            key = strategy_env_key(name)
            if not env_source.case_sensitive:
                key = key.lower()
            value = env_source.env_vars.get(
                key, overrides.get(name, dotenv_vars.get(key))
            )
            if value is not None:
                flags[name] = value
        strategy_flags = InitSettingsSource(settings_cls, {"strategy_enabled": flags})
        return (
            init_settings,
            strategy_flags,
            env_settings,
            InitSettingsSource(
                settings_cls, {str(k): v for k, v in read_limits().items()}
            ),
            dotenv_settings,
            file_secret_settings,
        )

    def rule_enabled(self, name: str) -> bool:
        """Use an explicit switch when set. Fibonacci is opt-in."""
        return self.strategy_enabled.get(name, name != FIBONACCI_RULE)

    @property
    def strategy_rules(self) -> tuple[Rule, ...]:
        return tuple(rule for rule in RULES if self.rule_enabled(rule[0]))

    @property
    def mt5_quote_utc_offset_seconds(self) -> int:
        """Return the configured broker clock offset in seconds."""
        return self.MT5_QUOTE_UTC_OFFSET_MINUTES * 60

    @field_validator("MT5_LOGIN", "MAX_PROFIT", "MAX_LOSS", mode="before")
    @classmethod
    def empty_mt5_login_is_unset(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value


def get_settings() -> Settings:
    """Load current environment and local configuration when an operation starts."""
    return Settings()
