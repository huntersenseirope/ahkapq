# Validation

## Version 0.12 — English and Simplified Chinese interface

Verified locally on macOS on 10 October 2026, followed by the hosted CI run linked below. These checks describe software behavior, not strategy profitability.

### Automated checks

- **177 Python tests passed** with `python3 check.py`. Tests use temporary account storage and deterministic fixtures; they do not call paid models or market-data services.
- **6 localization tests passed** with `node --test tests/i18n.test.cjs`. These cover preference persistence and restoration, unavailable or invalid local storage, literal interpolation, anchored system-message templates, identifier preservation and Chinese coverage for marked workspace/demo labels.
- `node --check` passed for every JavaScript file in `dist/`.

The Python suite covers:

- Strategy indicators and rule conditions, causal signal generation, completed-session handling, next-open execution, fees, slippage, position sizing, holding limits, chronological comparison segments and backtests that leave the paper account unchanged.
- Broker risk limits, stale or missing quotes, duplicate prevention, protective exits, stop gaps, order expiry and restart/interruption recovery.
- Single/dual-agent orchestration, required-only connection tests, inactive credentials, provider request formats, secret exclusion, invalid responses, cancellation and workflow locks.
- SEC financial-period matching, source selection, missing values, cache expiry, response limits, throttling, verified TLS, cancellation, data-preview locks and exclusion of contact details from research and exports.
- Real local HTTP/process-restart behavior, static routes, offline demo delivery, Host/Origin/token rejection, malformed requests, persisted configuration and session-only API keys.

### Interface and native checks

Isolated browser checks exercised all five pages, narrow and desktop layouts, both directions of language switching, browser reload persistence and the shared language preference in the offline demo. Unsaved strategy, account, model and research-question drafts retained their values; password and contact fields remained populated and unsaved. Single-agent selections, selected reports, loaded backtest results and demo steps survived switching. Recognized application statuses and rule conditions rendered in Chinese.

A read-only historical-data backtest was exercised while changing language and pages. It completed and retained its results without changing the paper account. This checks retrieval, calculation and presentation; it does not establish strategy profitability. No paid AI calls or SEC requests were made for the v0.12 interface checks.

The macOS source bundle compiled and passed strict signature verification. The existing intermittent first-launch timeout remains a known issue; reopening has worked in previous checks. Its cause has not been established, and version 0.12 does not claim to fix it.

Interface localization does not rewrite entered values, account records, AI responses, SEC source documents or JSON exports.

### Offline demo and external integration scope

The synthetic demo fixture ends with **$9,906.29** from **$10,000**, two fills and **−$93.71** realized P&L including fees. Runtime and browser checks confirmed that changing language at the final step preserves its state and numeric results. This is a deterministic demonstration, not measured investment performance.

Earlier release checks verified live, read-only SEC retrieval of supported reports, standard financial facts, recent filing links and limited primary-document excerpts. Coverage remained partial when required metric categories were unavailable. Separate synthetic fixtures cover financial periods, source links, warnings and financial snapshots passed into model workflows.

![Synthetic financial-data preview showing distinct quarterly and year-to-date values](images/sec-fixture-preview.png)

Earlier releases also exercised installed Codex and Claude Code clients with real structured-output connection probes. OpenAI, Anthropic and compatible API adapters have fixture-based coverage, not verification using real paid API keys. A provider may differ from its advertised protocol.

### CI and remaining limits

The [first public release CI run](https://github.com/peizhengl/signaldesk/actions/runs/38045446794), for commit `fe6f556`, **passed on GitHub Actions**: the Python 3.11–3.14 matrix, `node --test tests/i18n.test.cjs`, syntax checks for every `dist/*.js` file, and a macOS build/signature check. See [current workflow results](https://github.com/peizhengl/signaldesk/actions/workflows/tests.yml) for later commits. There is no automated browser runner in CI; the interface checks above were local.

Windows, multi-user hosting and real-money execution are not validated. Tests establish covered software behavior, not profitable strategies, unrestricted provider compatibility, penetration-test assurance or production availability. Daily-bar backtests approximate execution and cannot reconstruct intraday paths, liquidity or continuous portfolio risk checks. Dividends are excluded, and vendor corporate-action adjustments are not independently reconstructed.

SEC collection and historical-data reads have bounded response sizes and request budgets, but standard-library OS DNS resolution is not interruptible by socket timeouts. SEC support covers standard financial facts and limited primary-document text; exhibits, custom taxonomy facts and comprehensive statement interpretation are outside that scope.


---

[📡 free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
