# FoxBot — Implementation Backlog

Use this ordered checklist; update when work is completed. Keep the scope small.

- [ ] **T01 Foundation**: `uv` Python 3.12 project, dependencies, configuration, `.env.example`, `.gitignore`, README.
- [x] **T02 Domain models**: Pydantic signal model, `Decimal` conversion, input validation.
- [ ] **T03 Ollama**: async native HTTP client, JSON response parsing, source-text checks, timeout/error behavior.
- [x] **T04 Telegram**: Telethon sign-in, configured channel NewMessage handler, no history execution. The Celery monitor logs candidate IDs and schema-validated extractions. Source verification is tracked in T03.
- [ ] **T06 MT5 adapter**: fixed-volume manual market orders use a Pydantic schema and are covered with a mocked bridge. Windows terminal verification remains.
- [ ] **T07 Risk sizing**: implement equity-based sizing and margin controls for Telegram execution.
- [ ] **T08 Order execution**: TP1/SL market order, checks, idempotency, reconciliation of ambiguous result. The manual command supports both modes. Telegram wiring and terminal verification remain.
- [ ] **T09 Wire together**: main orchestration, dry-run default, clear logs and graceful shutdown.
- [ ] **T10 Tests and documentation**: parser/risk/execution/state tests and README usage.

Do not start a larger feature while the current milestone is incomplete.

The packaged CLI provides `mt5 order buy|sell|list|close`, including checked full-position closes by ticket. Manual buy and sell orders support repeated TP levels and foreground stop adjustments. Live terminal verification remains pending.

Manual stop management now trails one level behind each intermediate TP, starting at the actual fill price when TP1 is reached.

- [x] XAUUSD M1 strategy prototype: foreground dry run with breakout and quote checks.
- [ ] Verify the guarded strategy submission path with a user-initiated demo order.
- [x] Monitor all three M1 rules together with either the `boot` or `bot` command.
- [x] Add 30 closed-bar rules and compare all 33 on the same historical broker sample.

- [x] Display strategy signals, quote checks and inactive rules in a Rich live monitor.

- [x] Add opt-in risk-sized demo execution to the strategy monitor with durable duplicate checks.

- [x] Add 50 directional strategy variants and require a strict majority of all 83 rules for demo entry.

- [x] Support selectable intraday MT5 timeframes for strategy monitoring and demo entry.

- [x] Close previous strategy positions and recheck one replacement entry per new eligible majority candle.

- [x] Scan all supported intraday timeframes before deciding on one majority-aligned trade.

- [x] Add an opt-in strategy vote threshold of more than 90% of BUY and SELL votes.

- [x] Expose an environment switch for each strategy and exclude disabled rules from voting.

- [x] Build the local strategy research and execution journal dashboard in the FoxBot repository.

- [x] Add validated timeframe selection, live crossing entries, 1:2 strategy targets and configurable daily realized P&L limits.

Implemented opt-in per-timeframe demo entry on >90% of all enabled rules. Broker-side consensus fill verification remains open.

Closed-candle consensus now honors the active-vote setting in the monitor and demo execution. Live demo fill verification remains open.

- [x] Explain per-order risk and free margin rejections separately without relaxing limits.
- [x] Allow demo-only `--risk-percent` overrides above the saved 0.5% ceiling, up to 100% of equity.
- [x] Rebuild demo entries on pre-send quote changes with at most three broker checks.
- [x] Restore the selected 50 rules and gate previews and demo entries on configurable same-side agreement.
