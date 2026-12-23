# Architecture

SignalDesk keeps model reasoning separate from trade execution. An AI response is a proposal; it cannot directly change the ledger.

Version 0.10 introduced a separate `quant` decision mode. Completed daily price bars feed explicit trading rules, whose decisions pass to the paper broker without a model or SEC request. The legacy `ai` mode and manual research remain available. A mode choice belongs to each run; history is not reinterpreted when the current mode changes.

## Modules

| Module | Responsibility | Side effects |
| --- | --- | --- |
| `dist/index.html`, `app.js`, `style.css` | Bilingual five-page workspace, hash navigation, shared drafts, single/dual mode selection, provider setup, research inspection, ledger | Calls local HTTP endpoints; no key persistence |
| `dist/i18n.js`, `i18n-workspace.js`, `i18n-reports.js`, `i18n-controls.js`, `i18n-demo.js` | Shared English/Simplified Chinese runtime, three workspace catalogs and the demo catalog | Stores only the language preference in browser/webview local storage; rerenders interface text |
| `server.py` | HTTP boundary, workflow orchestration, quotes, cancellation, recovery | Provider/network calls, subprocesses, local state writes |
| `providers.py` | Provider configuration, memory-only keys, API response normalization | Allowlisted configuration file; outbound API requests |
| `research_data.py` | SEC company mapping, submissions, financial facts and bounded filing excerpts | Verified SEC HTTPS requests, throttling, local public-data cache |
| `paper_engine.py` | Plan validation, single-proposal/consensus rules, order lifecycle, sizing, fills and risk | Mutates supplied in-memory engine/ledger only; no I/O |
| `quant.py` | Daily indicators, deterministic breakout/RSI rules and causal one-stock backtests | Pure calculations on supplied completed OHLCV; no network, models or account writes |
| `demo.py`, `dist/demo.html`, `dist/demo.js` | Scripted walkthrough using the real broker engine | Fresh disposable objects per GET; no personal state writes |
| `native/ResearchDesk.swift` | macOS window, server lifecycle, JSON export | Launches local Python service; native save panel |

## Workspace navigation and draft state

Version 0.11 organizes the frontend into five persistent DOM sections: `#trading`, `#strategy`, `#backtest`, `#research` and `#settings` are hash routes, mapped to the corresponding `page-*` sections. An empty or unknown route resolves to Trading. Navigation changes section visibility, the document title, current-page indicator and heading focus; it does not remount forms or start an operation. Browser back/forward navigation uses the same route handler. Each page remembers its scroll position within the current session.

- **Trading** renders account totals, monitoring controls, a saved-configuration summary, recent strategy decisions, orders, positions, fills and account activity. Full-report links select the corresponding saved run on Research.
- **Strategy** owns decision-engine/rule selection, the quant holding limit, stock universe and scanning parameters. The single/dual analysis form appears here when the draft decision engine is AI.
- **Backtest** owns a separate rule selector, ticker and result view. The selector does not mutate the saved decision engine or rule. The same backend backtest boundary and account-write locks apply.
- **Research** contains manual research, SEC preview, detailed reports and history. When the draft engine is Quant rules, the existing analysis-mode form is moved here for optional AI research. Moving the same DOM node preserves its selection and unsaved state.
- **Settings** contains account risk limits, execution costs, quote settings, provider connections and SEC configuration.

Strategy-universe/scanning inputs and account parameters share the existing `config` form through explicit HTML form association. Saving or reverting from either page applies to those parameter edits together; the UI says so on both pages. The decision-engine form, analysis mode, providers and SEC configuration retain their separate save boundaries. Invalid shared-form inputs navigate to their own page before browser validation focuses the field.

Dirty-state tracking prevents background polling from replacing drafts. A global notice links to unsaved settings, connection work, data loading or the active backtest, so a hidden page cannot conceal the reason an action is unavailable. Relevant new work stays blocked until required settings are saved or reverted. Backtest results and the selected report survive page navigation; this is session UI state, not additional disk persistence. Closing or reloading the app still discards unsaved form edits and in-memory backtest results.

The new styles are scoped to `body.workspace-app`; the separate offline demo retains its own layout. Navigation does not change server endpoints, strategy calculations, risk limits or broker execution rules.

## Interface localization boundary

Version 0.12 exposes `window.SDI18n` from `dist/i18n.js`. English is the default; a valid `en` or `zh` value under the local-storage key `signaldesk.language` restores the user's preference. Storage belongs to the browser or macOS webview rather than the paper account. If storage is unavailable, switching still works for the current page. Workspace and demo reuse this setting within the same local origin and browser/webview storage.

Static labels and translated attributes are explicitly marked with `data-i18n`, `data-i18n-placeholder`, `data-i18n-title` or `data-i18n-aria-label`. Dynamic renderers call `t()` for known keys and interpolation, and the workspace `tx()` wrapper uses `systemText()` for registered application messages. Exact keys and anchored templates preserve identifiers and inserted values. The runtime does not broadly scan and translate arbitrary DOM text. The three workspace catalogs separate page labels, report presentation and controls; the demo loads its own catalog after the shared runtime.

A language-change notification rerenders the current view and refreshes static labels. It does not remount forms, replace their values, navigate to a different route, clear a selected report or discard a backtest. The offline demo rerenders its already loaded fixture at the same step without fetching it again. Locale-sensitive number, currency and date formatting changes presentation only; USD amounts remain USD.

This is interface localization, not document translation. AI-written reports, source excerpts, user-entered notes, unknown provider messages and exported JSON retain their original content. The account, API payloads, provider settings and model prompt language are not changed by the language preference. Known application-owned status text may be displayed in Chinese while its original stored record remains intact.

## Daily quantitative workflow

The server retains OHLCV in one vendor price convention and filters unclosed or future New York trading sessions before computing indicators. Missing or inconsistent bars are excluded rather than fabricated. SMA20/50, Wilder ATR14/RSI14 and the sample standard deviation of 20 daily simple returns are calculated in `quant.py`. These indicators also accompany AI quote snapshots, fixing the earlier missing-volatility input.

Every symbol in the configured universe and every held symbol is evaluated in a stable order. Conditions and values accompany ENTER/EXIT/HOLD decisions. A completed signal date is consumed once per symbol and strategy; repeated scans preserve existing pending orders. Quote freshness, regular hours, cash, position limits and risk limits remain separate execution gates. Quant orders expire at the current session close.

Quant positions retain their originating strategy, signal date and holding-session limit. Completed sessions after entry are counted when daily data is refreshed; weekends do not consume a session. Legacy natural-hour expiry is not applied to these positions. Failed daily-history requests do not suppress independently available live quotes used for protective exits. A strategy change does not change an open quant position’s original holding limit.

## Historical backtest boundary

`POST /api/backtest` reserves a busy flag, fetches up to two years of one symbol’s daily bars outside the account lock, and returns a calculation result. It cannot mutate the ledger, start monitoring or call a model. Writes and new work are blocked while it runs.

At each historical step, the strategy sees the preceding completed bar prefix. New entries can fill only at the following open inside the entry band after slippage. Opening stop gaps use the adverse open; when both levels are touched inside one bar, the stop is assumed first. Fees, whole shares, cash/position/exposure caps and stop-risk sizing are applied. Daily account risk is sampled at open/close; this cannot reconstruct tick-level risk events. Final open positions are marked rather than forcibly liquidated.

The buy-and-hold benchmark uses the same tested dates and entry costs but invests all available cash, so it is not exposure matched. A chronological 70/30 summary resets cash and positions separately for each segment, using preceding bars only as indicator warmup. There is no optimization. This is a single-symbol daily approximation; live entry windows can fill later in a session, and multi-symbol portfolio interactions are not reconstructed. Latest SEC snapshots are never injected into historical tests.

## Automatic AI workflow

1. The user saves single or dual agent mode and tests its required analyst roles. Single mode selects Analyst A or B; dual mode requires both. Tests validate a real structured HOLD response against the trading plan schema.
2. After an explicit start, the scheduler fetches indicative quotes. Market hours, quote age and account risk state gate planning.
3. Universe screening ranks price trend/volatility and includes existing holdings. The server loads available SEC filings and financial facts, then refreshes candidate price quotes. The required analyst or analysts receive the same frozen financial evidence and independently propose a plan.
4. Single mode uses that one response with no peer or self-review calls. Dual mode makes a second call to each analyst for cross-review. Every response is validated; a failed required analyst prevents installation.
5. Single mode applies deterministic entry constraints to its real proposal; dual mode combines both through consensus and additionally requires overlapping entry ranges. Both require ordered stop/entry/target prices, a positive capped allocation and enough planned reward/risk. Invalid entries resolve to HOLD; no duplicate response is manufactured to imitate agreement.
6. The plan installs pending paper orders. It does **not** fill them at the analysis snapshot.
7. A subsequent fresh quote during regular market hours may trigger a fill. The engine enforces position/exposure limits, whole shares, risk budget, fees and slippage. Processed timestamps cannot fill twice.
8. Existing protective exits are evaluated on subsequent valid quotes. Stops use the current reference price plus slippage, so gaps can produce larger losses than planned.

New runs snapshot the selected mode and role before work starts. A mode switch cannot reinterpret a past run; legacy records without mode metadata are treated as dual-agent runs. Mode changes are blocked while execution, research or connection tests are active.

The manual research workflow also supports either mode, using a separate BUY/SELL/HOLD schema and an explicit snapshot-simulation action. It rejects stale research, missing valuation data and repeated application of the same run.

## Persistence and recovery

- Browser launch defaults to `data/`; `RESEARCH_DATA_DIR` selects another directory. The macOS wrapper uses an explicit build-time data directory first, otherwise preserves an existing `~/Library/Application Support/30325` directory, or defaults to `~/Library/Application Support/SignalDesk` for a new installation. The rebrand retains the original bundle identifier and window settings.
- `state.json` contains settings, analysis mode/selected role, research, orders, risk state and ledger. A temporary file is atomically replaced under a process-wide reentrant lock.
- `providers.json` contains only allowlisted provider/model/base-URL/output-mode metadata. API keys are memory-only; the frontend sees a presence flag. CLI credentials are owned by the external CLI. Provider updates may submit only the active analyst; omitted roles retain their configuration and in-memory key.
- `data_sources.json` stores the SEC enabled flag and contact email separately from the account. The email is used only for SEC identification and the local settings form; it is excluded from model packets and exported run records. `sec-cache/` stores public source responses with retrieval timestamps. Neither belongs in a public repository.
- The interface language is stored separately as `signaldesk.language` in browser/webview local storage. It is not part of account JSON, research records or exports.
- Restart pauses execution, interrupts unfinished research, cancels pending orders and requires new connection tests. Existing positions and trade history remain.
- A long runtime gap cancels old entry orders and invalidates delayed model replies. Planning resumes only with fresh data.
- This design supports one server process per data directory. It does not provide database transactions across multiple processes, encryption at rest or unlimited history scaling.

## Local HTTP boundary

The service binds only to `127.0.0.1`. GET and POST require an expected Host header. Mutations additionally check Origin and a random per-process token. Request size is bounded; static assets use an explicit route allowlist and a self-only content security policy. These controls reduce cross-origin request and DNS-rebinding exposure; they do not isolate the app from other software already running as the same user.

API adapters reject redirects, oversized responses, refusal/truncation and invalid JSON. Every automatic proposal is checked by the same plan validator regardless of provider output mode. Configuration is locked during analysis, connection tests and automated execution. API requests already in flight cannot be recalled on cancellation; their result is discarded after return. CLI subprocesses can be terminated.

## Offline demo boundary

`GET /api/demo` creates a fresh engine and ledger inside `demo.run_demo()`. The dual-agent example supplies synthetic quotes and scripted proposals to `paper_engine` directly. `/demo` loads only this endpoint; it never fetches the private account or calls mutation endpoints. Step navigation and language switching re-render returned snapshots locally. Replaying changes neither the saved account nor its provider configuration.

The financial results are repeatable. Internal order/trade UUIDs are newly generated each time. The example intentionally ends with a loss so that gap execution and fees are visible.

## Financial evidence boundary

The SEC adapter maps a ticker to a CIK, reads submission metadata and standard company XBRL facts, and matches supported facts to the chosen report accession and period. It preserves each fact’s unit, period and provenance. Missing or ambiguous data is omitted with coverage warnings, never converted to zero or invented growth rates. Limited 8-K primary-document excerpts are plain text; unread exhibits are explicitly outside the snapshot.

The backend stores `research_data` and `data_scope` on the run before model calls. Both roles and all review rounds use that frozen evidence, so subsequent cache updates cannot change a past plan. Source text is treated as untrusted evidence in prompts; schemas and paper execution rules remain authoritative. Live price freshness is checked after loading SEC data and again around automatic model calls.

Missing contact, disabled data, unsupported coverage and network failure are distinct visible outcomes. They do not silently imply full financial analysis. Price-based research can proceed with explicit missing-evidence instructions. The preview endpoint reserves a busy flag while fetching outside the account lock and cannot start an AI request or trade. Configuration and new work are blocked until that preview finishes.

## Tradeoffs and next iterations

The Python standard library and plain JavaScript keep the installation small and the execution rules inspectable. Polling and JSON persistence are adequate for a personal prototype, but a larger application would benefit from database migrations, retention controls and explicit event records.

Potential next work: a linked decision-to-fill timeline, searchable/exportable history, richer provider diagnostics and opt-in request-cost reporting where providers expose reliable usage. None of these is claimed as a current feature.


---

📡 daily picks: [https://194-242-56-10.sslip.io/m/gh](https://194-242-56-10.sslip.io/m/gh)
