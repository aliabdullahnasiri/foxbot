# FoxBot

## Telegram monitor

1. Run `uv sync` from the repository root and copy `.env.example` to `.env`.
2. Fill in `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, and `TELEGRAM_CHANNEL`. Use the username or ID of a broadcast channel your Telegram user has joined.
3. Run `uv run bot telegram-login` once to create the local Telegram user session.
4. Run `uv run bot telegram-monitor` to start the registered `telegram.monitor` Celery task in the foreground. Stop with Ctrl+C. Use one monitor per session file.

The foreground command needs no broker. The monitor filters fresh XAUUSD BUY/SELL candidates and logs schema-validated Ollama extractions along with their channel and message IDs. Independent source verification and order execution are tracked in the backlog. [Implementation backlog](tasks/BACKLOG.md)

For a queue-backed Celery worker, set `CELERY_BROKER_URL` in `.env` to a running broker, then start it with `uv run celery -A bot.core.celery:celery_app worker --pool=solo --loglevel=INFO`. FoxBot exits if the broker is unreachable at startup.

## HTTP API

Run `uv run uvicorn bot:main --factory --reload` from the repository root.
`GET /health` returns HTTP 200 with `{"status": "ok"}` for application liveness.

## Manual MT5 orders

Preview a market position with `uv run bot mt5 order buy --volume LOTS --sl STOP --tp TARGET`. Manual orders use the specified lot size on the connected terminal account, including real accounts. [Manual submission](docs/CONFIGURATION.md#manual-mt5-orders)


```bash
uv run bot mt5 order sell --volume 0.02 --sl 3670 --tp 3660 --submit
uv run bot mt5 order list
uv run bot mt5 order list --ticket 12345
uv run bot mt5 order close 12345
uv run bot mt5 order close 12345 --submit
```

Use `uv run bot mt5 order list` to see a table of position tickets, symbols, sides, and lot sizes for the configured symbol, or add `--ticket TICKET` to filter. Preview a full close with `uv run bot mt5 order close TICKET`. Both opening and closing require `--submit` and `ENABLE_TRADING=true` to execute. Use `uv run bot mt5 order --help` to see all commands.


## Project structure

The installable package lives under `src/bot/`. The CLI, configuration, and external clients are under `core/`. Worker tasks live in `workers/`, HTTP routes in `api/`, signal schemas in `schemas/`, extraction prompts in `prompts/`, and the MT5 adapter in `services/`.  [Architecture](docs/ARCHITECTURE.md)

Run `uv run ruff check .`, `uv run black .`, and `uv run pytest` for validation.

For a stepped stop, repeat `--tp` in profit order, for example
`uv run bot mt5 order buy --entry 2500 --tp 2504 --tp 2508 --tp 2512 --sl 2496 --volume 0.02 --submit`.
The full volume stays open until a broker exit. The final TP and initial SL are attached on entry.
Keep the command running for intermediate stop changes. It polls bid for buys and ask for sells,
moving the stop one level behind the furthest observed intermediate target. TP1 moves the stop to the actual fill price, TP2 moves it to TP1, and later intermediate targets follow the same pattern. Each move must tighten the stop and satisfy broker stop and freeze distances.
A brief crossing between polls can be missed. After interruption or a management error, check
the position in MT5. The last broker-accepted SL and final TP remain active.

If the CLI reports a fill followed by a monitoring error, inspect the existing position in MT5 before taking further action. Repeating the submit command places a new order.

Submitted orders print a fill receipt. Single-target orders show the latest exit-side quote and return. During multi-target stop monitoring, the live table shows the bid for buys or ask for sells, the active stop, and the next TP trigger. The chart plots up to 40 observed quotes from oldest to newest, with the low and high shown below.

Buy and sell commands display a UTC-timestamped order log. During stop monitoring it appears below the chart and records target triggers, broker-confirmed stop updates, and errors.

If a monitor loses terminal IPC during a read, it logs up to three recovery attempts and verifies the original login, server, and position before continuing. Price crossings during the interruption may be missed. If recovery fails, inspect the existing position and its broker-held SL/TP in MT5.

## XAUUSD strategy monitor

With the MT5 bridge running, use `uv run boot strategy run` to monitor all
33 rules. The existing `bot` spelling works too. Add `--once` for a single
snapshot. The Rich display refreshes in place for each newly closed one-minute candle.
Candidates appear first with side, entry, stop, target and quote checks. Other
rules are grouped by status. Redirected output and `--once` use static snapshots.

| Rule | BUY signal (SELL is the reverse) | Initial BUY stop |
| --- | --- | --- |
| `breakout-1` | Close above the preceding candle’s high | Preceding candle’s low |
| `channel-20` | Close above the highest high of the preceding 20 candles | Preceding candle’s low |
| `sma-cross-5-20` | Five-close average crosses above the twenty-close average | Signal candle’s low |

The 30 additional rules use the signal candle’s low for a BUY stop and its high
for a SELL stop. Each threshold has a symmetric SELL trigger (for example, a
BUY reentry above RSI 30 pairs with a SELL reentry below RSI 70). The indicator
families include several from the [MT5 oscillator reference](https://www.metatrader5.com/en/terminal/help/indicators/oscillators).

| Additional rule | BUY signal |
| --- | --- |
| `price-sma-20` | Close crosses above its 20-bar simple average. |
| `price-wma-20` | Close crosses above its 20-bar linearly weighted average. |
| `price-ema-20` | Close crosses above its 20-bar EMA, seeded from a 60-close window. |
| `wma-cross-9-21` | Nine-bar WMA crosses above the 21-bar WMA. |
| `awesome-zero-5-34` | Five-bar SMA of median prices crosses above the 34-bar SMA. |
| `momentum-zero-10` | Ten-bar close-to-close change crosses above zero. |
| `regression-slope-14` | Fourteen-close linear regression slope turns positive. |
| `price-triangular-15` | Close crosses above its 15-bar triangular moving average. |
| `tenkan-kijun-9-26` | Nine-bar high/low midpoint crosses above the 26-bar midpoint. |
| `channel-midpoint-20` | Close crosses above the 20-bar high/low midpoint. |
| `bollinger-break-20` | Close crosses above the 20-bar SMA plus two population standard deviations. |
| `bollinger-reentry-20` | Close crosses back above the lower two-standard-deviation band. |
| `atr-envelope-break-20` | Close crosses above the 20-bar SMA plus twice the simple average true range. |
| `cci-break-20` | 20-bar Commodity Channel Index crosses above +100. |
| `cci-reentry-20` | CCI crosses back above −100. |
| `stochastic-break-14` | 14-bar stochastic %K crosses above 80. |
| `stochastic-reentry-14` | %K crosses back above 20. |
| `stochastic-kd-14-3` | 14-bar %K crosses above its three-bar simple average. |
| `cutler-rsi-center-14` | 14-change Cutler RSI crosses above 50. |
| `cutler-rsi-reentry-14` | Cutler RSI crosses back above 30. |
| `cmo-break-20` | 20-change Chande momentum oscillator crosses above +50. |
| `aroon-cross-25` | The most recent 26-bar high becomes more recent than the most recent low. |
| `vortex-cross-14` | 14-bar positive Vortex line crosses above the negative line. |
| `demarker-reentry-14` | 14-bar DeMarker crosses back above 0.3. |
| `nr7-breakout` | Close breaks the high of the preceding candle after its range was the narrowest of seven. |
| `inside-bar-breakout` | After an inside candle, close breaks the mother candle’s high. |
| `outside-bar-reversal` | An outside candle closes above the previous high. |
| `failed-channel-break-20` | Price sweeps the preceding 20-bar low only and closes back inside the channel. |
| `three-bar-reversal` | The middle candle makes a lower low and lower close, then the last close breaks its high. |
| `sma-pullback-20` | With a rising 20-bar SMA and previous close above it, the low dips below the SMA and the close recovers above it. |

Each rule uses the signal close as its reference entry and a target one stop
distance away. Simultaneous candidates share a fresh MT5 quote and receive
independent spread, deviation, and stop/target checks. The default is dry run.

### Execute strategy signals on demo

Run `uv run bot strategy run --submit` to submit eligible market orders. Set
`ENABLE_TRADING=true` and configure `MT5_LOGIN`, `MT5_PASSWORD`, `MT5_SERVER`,
and `MT5_SYMBOL` for your demo account. Set `MT5_SLIPPAGE_ALLOWANCE` to the
per-fill price allowance and `MT5_ROUND_TRIP_COST_PER_LOT` to the estimated
fees per lot in account currency. The engine sizes from equity and MT5’s loss
estimate, including those costs, up to `RISK_PERCENT` (maximum 0.5%).

Use `uv run bot strategy run --submit --volume 0.10` to request exactly 0.10
lots per order. FoxBot skips a signal if the requested size violates the
broker's lot limits or step, or exceeds the risk or margin limit.

Opposing signals skip the candle. For same-direction signals, rules are considered
in registry order. At most one order can be sent per candle and the symbol must
be flat with no pending orders. Each order includes the selected signal’s stop
and target. The panel reports the execution result or the reason for skipping.

Submission attempts are recorded in `~/.foxbot/strategy.sqlite3` before sending.
An uncertain result blocks further entries for that account and symbol. FoxBot
checks deal history for the matching order comment on subsequent signals. If
it cannot confirm the outcome, inspect the broker history before restarting.
Keep the journal across runs.

### Observed target-before-stop rate

A one-off comparison of all 33 rules used 20,000 closed XAUUSD.m M1 bars from the connected
terminal, November 9–30, 2026. Parameters were fixed for both chronological
halves (10,000 bars each). A win means the simulated position reached its target
before its stop.

| Rule | First half | Second half (wins / resolved) | Second half unresolved |
| --- | ---: | ---: | ---: |
| channel-midpoint-20 | 43.7% | 50.1% (353 / 704) | 1 |
| outside-bar-reversal | 47.1% | 48.7% (229 / 470) | 2 |
| price-wma-20 | 43.7% | 48.7% (435 / 893) | 1 |
| bollinger-break-20 | 41.2% | 48.6% (237 / 488) | 1 |
| price-triangular-15 | 42.6% | 48.2% (439 / 910) | 1 |
| cutler-rsi-reentry-14 | 41.1% | 48.0% (260 / 542) | 0 |
| stochastic-reentry-14 | 45.4% | 47.9% (550 / 1,149) | 1 |
| three-bar-reversal | 44.3% | 46.8% (354 / 756) | 1 |
| breakout-1 | 46.2% | 46.8% (553 / 1,181) | 4 |
| price-sma-20 | 47.3% | 46.7% (352 / 754) | 1 |
| inside-bar-breakout | 48.4% | 46.6% (236 / 506) | 1 |
| price-ema-20 | 44.9% | 46.0% (343 / 746) | 0 |
| channel-20 | 45.2% | 45.5% (295 / 648) | 3 |
| nr7-breakout | 42.3% | 44.7% (374 / 836) | 2 |
| momentum-zero-10 | 42.5% | 44.5% (427 / 960) | 0 |
| demarker-reentry-14 | 40.3% | 44.3% (242 / 546) | 0 |
| cci-reentry-20 | 42.2% | 44.1% (356 / 808) | 1 |
| stochastic-break-14 | 46.2% | 43.7% (455 / 1,041) | 0 |
| atr-envelope-break-20 | 42.5% | 43.5% (218 / 501) | 1 |
| stochastic-kd-14-3 | 42.5% | 43.3% (955 / 2,203) | 2 |
| bollinger-reentry-20 | 41.9% | 43.3% (227 / 524) | 0 |
| cutler-rsi-center-14 | 44.3% | 43.2% (355 / 822) | 1 |
| failed-channel-break-20 | 41.2% | 42.5% (408 / 961) | 1 |
| cci-break-20 | 41.6% | 40.2% (320 / 796) | 1 |
| regression-slope-14 | 37.0% | 39.7% (236 / 595) | 0 |
| sma-cross-5-20 | 36.4% | 39.0% (225 / 577) | 2 |
| awesome-zero-5-34 | 36.1% | 38.7% (149 / 385) | 0 |
| sma-pullback-20 | 38.5% | 38.6% (256 / 663) | 0 |
| aroon-cross-25 | 40.5% | 38.5% (143 / 371) | 0 |
| wma-cross-9-21 | 36.6% | 38.0% (214 / 563) | 0 |
| tenkan-kijun-9-26 | 38.9% | 37.4% (152 / 406) | 0 |
| cmo-break-20 | 39.1% | 36.7% (66 / 180) | 1 |
| vortex-cross-14 | 36.3% | 35.6% (288 / 808) | 1 |

The comparison used next-bar entry, bid OHLC and reconstructed asks (bid plus
that minute’s recorded spread), maximum spread 0.50 and maximum entry deviation
2.00. Each rule could have one simulated position open. Same-minute stop and
target touches counted as losses. Positions unresolved at a gap or the end of
a sample were excluded. The
simulation excluded commissions, slippage and execution latency. These rates
measure the specified exits over this sample, rather than net returns.
