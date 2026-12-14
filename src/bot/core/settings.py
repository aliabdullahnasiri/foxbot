from decimal import Decimal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import (
    BaseSettings,
    InitSettingsSource,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

from bot.core.strategy_preferences import LimitValue, read_limits

MAX_RISK_PERCENT = Decimal("0.5")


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

    STRATEGY_MIN_SIGNAL_PERCENT: Decimal = Field(default=Decimal(52), gt=0, le=100, decimal_places=2)
    STRATEGY_BREAKOUT_1_ENABLED: bool = True
    STRATEGY_CHANNEL_20_ENABLED: bool = True
    STRATEGY_PRICE_SMA_20_ENABLED: bool = True
    STRATEGY_PRICE_WMA_20_ENABLED: bool = True
    STRATEGY_PRICE_EMA_20_ENABLED: bool = True
    STRATEGY_MOMENTUM_ZERO_10_ENABLED: bool = True
    STRATEGY_PRICE_TRIANGULAR_15_ENABLED: bool = True
    STRATEGY_CHANNEL_MIDPOINT_20_ENABLED: bool = True
    STRATEGY_BOLLINGER_BREAK_20_ENABLED: bool = True
    STRATEGY_BOLLINGER_REENTRY_20_ENABLED: bool = True
    STRATEGY_ATR_ENVELOPE_BREAK_20_ENABLED: bool = True
    STRATEGY_CCI_BREAK_20_ENABLED: bool = True
    STRATEGY_CCI_REENTRY_20_ENABLED: bool = True
    STRATEGY_STOCHASTIC_BREAK_14_ENABLED: bool = True
    STRATEGY_STOCHASTIC_REENTRY_14_ENABLED: bool = True
    STRATEGY_STOCHASTIC_KD_14_3_ENABLED: bool = True
    STRATEGY_CUTLER_RSI_CENTER_14_ENABLED: bool = True
    STRATEGY_CUTLER_RSI_REENTRY_14_ENABLED: bool = True
    STRATEGY_DEMARKER_REENTRY_14_ENABLED: bool = True
    STRATEGY_NR7_BREAKOUT_ENABLED: bool = True
    STRATEGY_INSIDE_BAR_BREAKOUT_ENABLED: bool = True
    STRATEGY_OUTSIDE_BAR_REVERSAL_ENABLED: bool = True
    STRATEGY_FAILED_CHANNEL_BREAK_20_ENABLED: bool = True
    STRATEGY_THREE_BAR_REVERSAL_ENABLED: bool = True
    STRATEGY_MOMENTUM_STATE_5_ENABLED: bool = True
    STRATEGY_MOMENTUM_STATE_10_ENABLED: bool = True
    STRATEGY_MOMENTUM_STATE_15_ENABLED: bool = True
    STRATEGY_MOMENTUM_STATE_30_ENABLED: bool = True
    STRATEGY_REGRESSION_SLOPE_STATE_5_ENABLED: bool = True
    STRATEGY_PRICE_WMA_STATE_5_ENABLED: bool = True
    STRATEGY_PRICE_WMA_STATE_10_ENABLED: bool = True
    STRATEGY_PRICE_WMA_STATE_15_ENABLED: bool = True
    STRATEGY_PRICE_WMA_STATE_30_ENABLED: bool = True
    STRATEGY_CHANNEL_CENTER_STATE_5_ENABLED: bool = True
    STRATEGY_CHANNEL_CENTER_STATE_10_ENABLED: bool = True
    STRATEGY_CHANNEL_CENTER_STATE_15_ENABLED: bool = True
    STRATEGY_BOLLINGER_STATE_5_ENABLED: bool = True
    STRATEGY_BOLLINGER_STATE_10_ENABLED: bool = True
    STRATEGY_BOLLINGER_STATE_15_ENABLED: bool = True
    STRATEGY_BOLLINGER_STATE_30_ENABLED: bool = True
    STRATEGY_CCI_STATE_5_ENABLED: bool = True
    STRATEGY_CCI_STATE_10_ENABLED: bool = True
    STRATEGY_CCI_STATE_15_ENABLED: bool = True
    STRATEGY_CCI_STATE_30_ENABLED: bool = True
    STRATEGY_CUTLER_RSI_STATE_5_ENABLED: bool = True
    STRATEGY_CUTLER_RSI_STATE_10_ENABLED: bool = True
    STRATEGY_CUTLER_RSI_STATE_15_ENABLED: bool = True
    STRATEGY_AROON_STATE_5_ENABLED: bool = True
    STRATEGY_VORTEX_STATE_5_ENABLED: bool = True
    STRATEGY_DEMARKER_STATE_5_ENABLED: bool = True

    # Trading limits and execution
    MAX_PROFIT: LimitValue = None
    MAX_LOSS: LimitValue = None
    RISK_PERCENT: Decimal = Field(default=MAX_RISK_PERCENT, gt=0, le=MAX_RISK_PERCENT)
    MAX_ENTRY_DEVIATION: Decimal = Field(default=Decimal(2), ge=0)
    MAX_SPREAD: Decimal = Field(default=Decimal("0.5"), ge=0)
    MAX_SIGNAL_AGE_SECONDS: int = Field(default=120, gt=0)
    MAX_QUOTE_AGE_SECONDS: int = Field(default=10, gt=0)
    ENABLE_TRADING: bool = False
    ENABLE_REAL_TRADING: bool = False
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
        return (
            init_settings,
            env_settings,
            InitSettingsSource(
                settings_cls, {str(k): v for k, v in read_limits().items()}
            ),
            dotenv_settings,
            file_secret_settings,
        )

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
