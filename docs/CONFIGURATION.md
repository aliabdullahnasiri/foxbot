# Configuration Guide

Copy `.env.example` to an untracked local `.env`. Settings load these values from the environment or the local file.

```dotenv
TELEGRAM_API_ID=
TELEGRAM_API_HASH=
TELEGRAM_CHANNEL=
TELEGRAM_SESSION=foxbot.session

CELERY_BROKER_URL=

OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen2.5:3b
OLLAMA_TIMEOUT_SECONDS=60

MT5_LOGIN=
MT5_PASSWORD=
MT5_SERVER=
MT5_SYMBOL=XAUUSD
MT5_MAGIC=20261121
MT5_QUOTE_UTC_OFFSET_MINUTES=0

MAX_ENTRY_DEVIATION=2.0
MAX_SPREAD=0.5
MAX_SIGNAL_AGE_SECONDS=120
MAX_QUOTE_AGE_SECONDS=10
ENABLE_TRADING=false
STRATEGY_IGNORE_ABSTAINS=false

LOG_LEVEL=INFO
```

For an explicit MT5 login, set `MT5_LOGIN` to the positive numeric ID of the selected account and provide `MT5_PASSWORD` and `MT5_SERVER` together.

Set `MT5_QUOTE_UTC_OFFSET_MINUTES` to the broker timestamp's offset from UTC in minutes. After applying that offset, FoxBot accepts quotes up to three seconds ahead of the local clock and rejects quotes older than `MAX_QUOTE_AGE_SECONDS`.

Set `STRATEGY_IGNORE_ABSTAINS=true` to qualify strategy entries only when BUY or SELL has more than 90% of the active votes. The strategy monitor and demo submission both use this threshold. See the strategy monitor options in the [README](../README.md).

The [example environment file](../.env.example) lists all 84 strategy switches and enables 50. Set a switch such as `STRATEGY_BREAKOUT_1_ENABLED=false` to exclude that strategy from voting. An omitted switch defaults to `true`, except the opt-in Fibonacci retracement rule.

The dashboard's **Rules** page lets you review switches and save changes to
`.env.strategy-rules.json` beside `.env`. Use the same working directory for
the dashboard and strategy monitor. Shell environment switches take precedence
and appear locked in the dashboard. Dashboard preferences take precedence over
switches in `.env`. Restart the strategy monitor after saving so the next run
loads the new switches.

These price limits are **example configuration values**, not proven broker-safe settings; verify them against the current symbol and volatility. Convert numeric values using `Decimal` when performing risk calculations.

## Daily strategy limits

Set `MAX_PROFIT` and `MAX_LOSS` to positive amounts in account currency.
For example, `MAX_PROFIT=100` and `MAX_LOSS=50` stop new entries after net
realized strategy P&L reaches +100 or −50 during a UTC day. Each limit is
optional. The calculation includes profit, commissions, fees and swaps on
deals belonging to journal-verified strategy positions for the configured
account and symbol. An earlier crossing continues to block entries until the
next UTC day. Positions retain their existing protective orders.

Edit the limits under **Rules → Daily trading limits** at `/analytics/#rules`.
Saving creates `.env.strategy-limits.json` next to `.env`. A blank dashboard
override disables that limit. Shell settings take precedence over dashboard
overrides, followed by `.env`. Restart the strategy monitor to load changes.

## Setup

1. Install Python 3.12 and `uv`, then run `uv sync` from the repository root.
2. Start Ollama at the configured URL and pull the configured model, for example with `ollama pull qwen2.5:3b`.
3. Set your Telegram API credentials and channel. Run `uv run bot telegram-login` and then `uv run bot telegram-monitor`.
4. Start with a demo terminal and run `uv run bot mt5 order --help`.

## Manual MT5 orders

Use `uv run bot mt5 order sell --volume LOTS --sl STOP --tp TARGET`, replacing the placeholders with your lot size and prices. Buy orders use the ask and sell orders use the bid. Add `--entry PRICE` to set a reference for the entry deviation check.

To submit, enable `ENABLE_TRADING=true` and add `--submit`. Each invocation can open a new position. Check the terminal before retrying an uncertain order.

Manual submission uses the connected terminal account, including real accounts. The command uses your exact volume and skips account eligibility checks and portfolio risk calculations. Python callers can use `mt5.buy(symbol, volume, sl=stop, tp=target)` or `mt5.sell(symbol, volume, sl=stop, tp=target)`.
