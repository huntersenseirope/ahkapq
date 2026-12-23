# Changelog

## 0.12 — 2026-10-10

- Add an English/Simplified Chinese header toggle to all workspace pages and the offline demo, with the preference saved locally in the browser or macOS webview.
- Localize interface labels, application status messages, strategy conditions and demo explanations through explicit translation catalogs.
- Preserve the active page, unsaved fields, selected research, backtest results and current demo step when switching languages; the demo is not fetched or restarted again.
- Keep account data, form values, AI-written reports, external source content and exported JSON in their original form. Model prompts and trading behavior are unchanged.
- Add six local Node.js localization checks alongside the existing 177-test Python suite.
- Update the offline demo's connection-setup link to the Settings page.

## 0.11 — 2026-10-10

- Separate the workspace into Trading, Strategy, Backtest, Research and Settings, with Trading as the default view.
- Add persistent sidebar navigation on desktop and compact navigation on narrow windows; page changes preserve form drafts, selected reports and backtest results.
- Summarize the saved strategy, risk limits and latest signal on Trading, with direct links to the full report and relevant settings.
- Keep quant rules and universe controls on Strategy; show AI analysis mode on Strategy for AI trade plans or on Research for optional research in quant mode.
- Give Backtest its own rule selector so either baseline can be tested without changing the saved trading strategy.
- Move AI connections, SEC contact and account limits into Settings; keep filing previews and research records on Research.
- Add visible cross-page draft notices and shared parameter save/revert controls; route invalid inputs to their page and block new work while required settings are unsaved.
- Refresh the visual hierarchy with a navy sidebar, teal actions, focused cards and responsive tables. Trading rules and broker execution behavior remain unchanged.

## 0.10 — 2026-10-10

- Add daily quantitative trading independent of AI approval: 20-day breakout and RSI mean reversion, with inspectable conditions and ATR-based protective levels.
- Retain completed OHLCV and supply ATR, RSI and realized volatility to AI research; previously the ranking volatility was not passed to analysts.
- Add single-stock historical backtests, cost-aware fills, equity curves, buy-and-hold comparison, chronological 70/30 summaries and JSON export.
- Deduplicate daily signals, preserve pending orders on repeat scans and expire quant orders at the session close.
- Count quant holding limits in completed trading sessions; preserve original strategy/holding metadata on positions across configuration changes.
- Keep quote-based protective monitoring when daily history cannot be refreshed.
- Separate insufficient data, unmet conditions, signals, orders and fills in the UI. Quant mode requires no AI connection or SEC contact.
- Increase the native wrapper’s startup grace period for a newly replaced bundle and detect an exited service promptly.

## 0.9 — 2026-10-10

- Add official SEC financial reports, standardized reported metrics and recent company filings to single and dual agent research.
- Save a contact email locally for SEC requests, excluded from AI prompts and research exports.
- Preview company data without invoking an AI; show source links, reporting periods, limited excerpts and missing-data warnings.
- Freeze financial evidence per plan, use the same snapshot across analysts and retain it in history and JSON exports.
- Refresh automatic price snapshots after fetching filings; retain execution and risk checks.
- Add SEC adapter, workflow, privacy and HTTP regression coverage.
- Separate earlier plan failures from an active plan and show the current analysis stage without hiding operational warnings.

## 0.8 — 2026-10-10

- Rename the product to SignalDesk with a new app icon, preserving existing account data and macOS settings.
- Add selectable single or dual agent modes for automatic paper trading and manual research.
- Show one AI connection in single mode and two named analyst connections in dual mode; preview the layout immediately when switching without clearing drafts.
- Single mode calls only the selected Analyst A or B once, with unchanged execution and account risk limits.
- Require credentials and connection tests only for active analysts; preserve inactive provider settings.
- Record mode and participating analysts in each new research run; retain legacy dual-agent records.
- Lock mode changes while trading, researching or testing connections.
- Add mode-specific regression and HTTP integration coverage.

## 0.7 — 2026-10-09

- Add an isolated browser demo using scripted analysts and the real paper engine.
- Demonstrate quote freshness, sizing/fees, duplicate prevention and gap-stop execution.
- Translate interface, new prompts, engine messages and native menus into English.
- Add first-use guidance and a visible no-account demo entry point.
- Expand to 75 tests, including real HTTP and subprocess-restart coverage.
- Add CI JavaScript checks and macOS build/signature verification.
- Add screenshots, architecture, validation, troubleshooting, contribution guide and MIT license.

## 0.6

- Add per-analyst provider/model configuration for local Codex and Claude Code, OpenAI, Anthropic and compatible APIs.
- Keep API keys in memory, validate structured connection probes and invalidate readiness after configuration changes.

## Earlier prototype

- Two-analyst independent analysis and cross-review, quote screening, deterministic consensus, local paper ledger, risk limits, cancellation and recovery.


---

📡 daily picks: [https://194-242-56-10.sslip.io/m/gh](https://194-242-56-10.sslip.io/m/gh)
