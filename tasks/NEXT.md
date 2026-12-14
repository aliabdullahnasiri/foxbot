# Next Coding-Agent Task

**T01 — Create the smallest runnable FoxBot foundation.**

Read `PROJECT_CONTEXT.md`, `AGENTS.md`, `CLAUDE.md`, and `docs/REQUIREMENTS.md`. Inspect the repository first; don't overwrite existing correct work.

The Python 3.12 foundation uses `uv`, locked dependencies, `.env.example`, `.gitignore`, typed configuration in `src/bot/core/settings.py`, and the installed `bot` CLI. Keep `ENABLE_TRADING=false` and `ENABLE_REAL_TRADING=false` by default. Verify the foundation with the CLI help and configuration tests before closing T01.

Run available tests and linting; report exact commands and results. Update `tasks/BACKLOG.md` when T01 is done and replace this file with the next task (T02).

Progress: `.gitignore` is in place for local credentials, Telegram sessions, logs, and Python artifacts. `.env.example` includes the documented settings and defaults to dry run. The scaffold targets Python 3.12 and declares locked runtime and development dependencies, including Celery.

The Telegram worker now follows the EMS package layout. FastAPI application creation and `GET /health` are implemented, with Black added for formatting.

Type checking covers source and tests with the project virtual environment. Telethon async return types and user checks are explicit.

CLI commands use Click. Typed Settings load environment variables and .env values when core configuration is imported, with secret masking and numeric validation.

Celery imports its application class directly so the editor can resolve the constructor.

Telegram integration lives in `bot/core/telegram.py`. The shared Settings instance is exposed by `bot/core/config.py`, following EMS.

Pytest uses function-scoped async fixture loops, and the health test exercises the app directly via HTTPX ASGI transport.

The Telegram monitor uses the shared logger in `bot/core/logger.py`.

Queue workers require an explicit Celery broker URL. The foreground Telegram monitor can run without one.


The Telegram monitor accepts new posts from the signed-in account's other devices as well as posts from other accounts.

The async Ollama client and sample extraction guide are in place. T03 still tracks independent verification of the extracted fields against the source.

The shared Rich console is available from `bot.core.console`.

The Ollama client loads its signal extraction instructions from `bot/prompts/signal.md`.

T02 is complete. Ollama output passes through the EMS-style signal data schema before logging. T03 still requires independent source-text verification.

The Telegram worker uses the validated signal returned by the Ollama client so integer and fractional prices retain their exact decimal values.

The synchronous MT5 adapter in `bot.services.mt5` has mocked coverage for connection, demo validation, broker queries, order checks, and request construction. T06 still tracks Windows terminal verification. Telegram submission remains gated on T07 and T08.

Settings loads the MT5 demo login, masked password, and server from the local environment. The example configuration documents the three fields.

MT5 settings tests use a temporary working directory and the standard settings constructor to isolate dotenv loading.

The manual MT5 command opens fixed-volume market positions on the connected account. It supports previews, broker order checks. Account eligibility and portfolio risk checks apply to the planned Telegram execution work. Windows terminal verification remains pending.

Manual order inputs now use the frozen Pydantic MarketOrder schema in bot.schemas.mt5.data.market_order. MT5Service owns the order execution helpers.

The packaged CLI provides `mt5 order buy|sell|list|close`, including checked full-position closes by ticket. Live terminal verification remains pending. The CLI package mirrors the public command tree in `core/cli/mt5/order.py`. All manual order commands now use the spaced `mt5 order` group. Position listings use a Rich table.

The source and test trees pass `uv run ruff check src tests --select ALL` with repository-specific exceptions in `pyproject.toml`.

Manual buy/sell orders support repeatable TP levels with foreground stop management. Demo terminal verification remains pending.

Foreground stop management now identifies the open position directly from the opening order ticket. Mocked coverage includes unavailable deal history and a changed position ticket.

Manual fills now display Rich receipts and exit-side quotes. The foreground stop monitor charts recent quotes and shows stop progress.

Manual stop management now trails one level behind each intermediate TP, starting at the actual fill price when TP1 is reached.

Manual buy and sell commands display a session order log alongside foreground stop monitoring.

Foreground stop monitoring recovers from transient terminal IPC read failures, with bounded retries and original-account verification.

The MT5 adapter splits target validation, monitor reads and recovery, and stop updates into focused methods for the full Ruff check.

The MT5 execution fixture uses typed settings in a temporary directory to isolate it from the project dotenv file.

Git ignores Prowl's local index refresh lock.

The M1 XAUUSD strategy dry run is available via `bot strategy run`. Verify
market data and bridge latency on the demo terminal under T06. T07 and T08
remain prerequisites for strategy order submission.

The strategy monitor now evaluates breakout-1, channel-20, and sma-cross-5-20 together. Compare their forward results on the configured broker before drawing conclusions about hit rates.

The strategy monitor now runs 33 rules. The README lists their triggers and historical comparison. Forward validation on new broker data remains open.

The strategy CLI now displays a Rich live view and static snapshots.

Strategy signals can submit with `strategy run --submit` on the configured demo account. Mocked submission and reconciliation are covered. Broker-side demo fill verification is pending.

MT5 order quote validation allows up to three seconds of clock skew after applying the configured UTC offset. Mocked manual order checks cover the reported skew, the tolerance boundary, and stale quotes.

Strategy submission accepts `--volume LOTS` for an exact size subject to broker volume, risk, and margin checks. Omitting it uses automatic risk sizing.

Pyright checks source and tests with warnings enabled. MT5 broker-value conversion, SMA arithmetic, and strategy test fixtures now pass those checks along with Ruff and Black.

Strategy submission checks fixed lot sizes against the connected broker at startup.

The strategy monitor now evaluates 83 rules and requires 42 same-side votes for demo submission. Forward validation of the added rules and majority policy remains open.

The strategy CLI supports intraday MT5 timeframes with M1 as the default. The order journal preserves existing M1 attempts and checks unresolved orders across timeframes.

New eligible majority candles replace journal-verified strategy positions on the configured demo symbol. Broker-side replacement verification remains pending.

Default strategy monitoring now scans all 18 intraday timeframes. A live dry run returned all 18 ballots. All-timeframe demo execution uses a 10-of-18 majority and has mocked coverage.

`STRATEGY_IGNORE_ABSTAINS=true` makes demo strategy entries require more than 90% of active votes at each voting stage. The monitor shows the active BUY and SELL percentages.

The timeframe scanner and demo entry rechecks pass Ruff with `--select ALL`. Pyright reports zero errors and warnings, and all 216 tests pass.

All 83 strategies have individual environment switches. Disabled rules are excluded from evaluation and the strategy vote denominator.

The local and example configurations enable 50 strategies selected using the existing XAUUSD M1 sample and published indicator coverage. Forward and other-timeframe validation remain open.

The local FastAPI and React analytics workspace is available at /analytics/.
It covers the published M1 comparison and read-only strategy attempt history.

Research now shows both sample rates by rule name. Journal statuses and
small-screen tables have been refined for operator review.

Analytics uses Radix Select for its dropdowns and TanStack Table for the rule
breakdown and execution journal. The rule breakdown pages through ten rows at a time.

The analytics workspace now uses an accessible search field, labeled sorting controls
and a selected-rule panel with second-half outcomes and expandable study methodology.

Research and Journal now show responsive skeletons and a loading bar while
reports load, with a 650 ms minimum presentation time for successful requests.

Research includes a win/loss chart covering the published rates in either study half
and lists the remaining registered strategies with unavailable results.

Filled orders now reports broker deal history and execution totals for the
configured account and symbol. Verify broker history against the operator terminal.

The filled-orders layout wraps large totals and displays fills as a vertical
list on narrower screens. Expand a fill to read tickets and cost details.

Filled orders serializes terminal history reads and retries one transient IPC
failure. Account mismatches show a separate message with recovery steps.

Filled orders displays profit directly in each row and rounds summary volume
and monetary amounts to two decimal places for display.

Fill history supports order and deal ticket search, combined side, execution
type and profit filters, six sort options, and configurable page sizes.

Filled orders groups advanced filters in a dialog with Apply and Cancel.
Workspace navigation, dropdowns and the filter dialog use reduced-motion-aware transitions.

Fill history uses a compact toolbar and floating search labels with a tinted
focus state. Controls wrap on narrow screens.

Select controls display floating captions above selected values, using the
same tinted focus treatment as search inputs.

Filled orders links verified broker deals to the strategy journal and charts
attributed orders and net results by rule.

MUI X Charts renders the research comparisons, strategy win/loss rates and
filled-order attribution charts.

Filled orders charts show the ten most active linked strategy rules without
internal scrollbars, plus daily fills, cumulative net, and closing deal outcomes.

The Research win/loss chart displays ten ranked strategies per page without
an internal scrollbar. All published rates remain available through paging.

Research pairs the ranked win/loss chart with a sample comparison and a
selected-rule donut. Rule details in the separate comparison panel open
directly from chart bars.

Research, Journal and Filled orders have layout-matched loading placeholders.
The loading bar stays at the viewport edge and refreshes retain the current
report when the selected page and filters are unchanged.

The local Rules page stages and saves individual strategy switches for the
next monitor launch. Shell-defined rule switches remain locked.

The opt-in Fibonacci retracement rule uses confirmed swings, a 50–61.8%
pullback, a 78.6% stop and a 127.2% extension target. Historical performance
and broker execution validation remain open.

Strategy submission now requires a validated timeframe rule and a live crossing. The monitor uses 2R targets and optional daily realized P&L limits. Verify quote crossings, historical selection and UTC-day accounting on the demo terminal.

Daily profit and loss inputs now share the floating labels and keyboard focus treatment used by analytics search fields.

Implemented opt-in per-timeframe demo entry on >90% of all enabled rules. Broker-side consensus fill verification remains open.

Closed-candle consensus now honors the active-vote setting in the monitor and demo execution. Live demo fill verification remains open.

Demo entry and recheck now show separate per-order risk and margin comparisons. Live fill verification remains open.

Demo strategy runs accept `--risk-percent` above 0 through 100 without changing saved settings.

Demo entries retry pre-send quote changes twice within the same candle reservation. Live demo verification remains open.

The single-timeframe monitor now uses 50 switchable closed-candle rules and an inclusive STRATEGY_MIN_SIGNAL_PERCENT (52 by default). Verify demo behavior and migrate legacy MT5 tests referencing removed selection APIs.
