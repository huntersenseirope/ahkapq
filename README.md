> 📊 **free trading signals — daily picks** · [daily picks](https://194-242-56-10.sslip.io/m/gh)

# SignalDesk — Daily Quant Strategies & AI Research

A local desktop and browser app for **daily quantitative strategies, historical backtests, and paper trading**. Explicit price rules generate signals; a deterministic broker applies execution and risk limits. Optional single- or dual-agent research can review prices and official financial filings, or produce separate AI trade plans.

**Python · JavaScript · Swift/WebKit · No Python package dependencies · MIT**

![SignalDesk Trading workspace with account summary, monitoring controls and latest signals](docs/images/workspace-trading.jpg)

> All orders and money are simulated. There is no brokerage connection or real-money execution.

## Navigating the workspace

The workspace has five pages. **Trading** is the default view; use the sidebar or the compact navigation on narrow windows.

| Page | Contents |
| --- | --- |
| **Trading** | Account totals, start/pause controls, saved strategy summary, latest signals, orders, positions, fills and activity |
| **Strategy** | Decision engine, rule strategy, holding limit, stock universe and scanning parameters |
| **Backtest** | Independent rule selection, historical tests, equity curves, fills, comparisons and export |
| **Research** | Manual AI research, company-filing previews, full strategy reports and report history |
| **Settings** | Paper cash, account risk limits, fees/slippage, AI connections and SEC contact |

A typical workflow is **Strategy → Backtest → Trading**. Research remains available separately. Switching pages preserves unsaved fields, the selected report and backtest results for the current session; it does not start trading.

Strategy and Settings share one parameter save. A visible notice identifies unsaved changes, and either page can save or revert those parameter edits together. Decision-engine selection, AI mode and connection/data settings keep their own save controls.

## Switch interface language

Version 0.12 supports **English and Simplified Chinese**. Select **中文** in the page header to switch to Chinese, or **English** to switch back. The same button is available in the offline demo. English is the default when no preference has been saved; the choice persists in that browser or macOS webview and is reused when opening the workspace or demo there.

Switching language preserves the current page, unsaved form values, selected report, backtest results and demo step. It changes interface labels and recognized application messages only. AI-written reports, SEC source content and exported JSON retain their original content; account data, model IDs, notes and other entered values are not translated or rewritten.

![SignalDesk Simplified Chinese workspace with the English switch in the header](docs/images/workspace-chinese.jpg)

## Try it without an AI account

Requires **Python 3.11+** on macOS or Linux. Download the repository ZIP, extract it, then open a terminal in the project folder:

```sh
python3 server.py
```

Open **http://127.0.0.1:8765/demo**. No keys, model calls, market-data requests or extra packages are needed for the demo. It runs the actual paper execution engine against a disposable in-memory account; it never modifies the saved workspace. Stop the server with `Ctrl+C`.

The four-step dual-agent walkthrough demonstrates:

1. Rejecting a stale quote without filling an order.
2. Applying whole-share sizing, risk limits, fees and slippage to an entry.
3. Ignoring a repeated quote instead of filling twice.
4. Exiting after a price gap at the current reference price, rather than assuming a guaranteed stop price.

The separate disagreement example returns HOLD when one analyst proposes ENTER and the other HOLD. The walkthrough uses synthetic prices and scripted analyst responses; it is not a historical backtest, a profitability claim or live model output.

![Offline walkthrough showing a simulated entry and gap-stop exit](docs/images/offline-demo.png)

## Run a daily quant strategy

Open **http://127.0.0.1:8765/** and go to **Strategy**. Under **Decision engine**, choose **Quant rules**, select a rule strategy and save. Set the stock universe and review the strategy parameters on the same page. No AI connection, model allowance or SEC email is needed for this mode. Existing installations retain AI mode until changed explicitly.

![Strategy page with quantitative rules and stock-universe controls](docs/images/workspace-strategy.jpg)

| Strategy | Entry at a completed daily close | Rule exit |
| --- | --- | --- |
| 20-day breakout | Close above the preceding 20 session highs and SMA50 | Close below SMA20 |
| RSI mean reversion | Wilder RSI14 at or below 30 | RSI14 at least 55, or close at/above SMA20 |

Both use an entry range of signal close ±0.25 ATR14, a stop 2 ATR14 below the signal close and a target 4 ATR14 above it. The configured minimum reward/risk may reject an otherwise valid signal. A holding limit defaults to 10 completed sessions after entry, independent of weekends; the original strategy and limit stay attached to an open position. These are fixed experimental baselines, not optimized or validated profitable models.

On **Backtest**, choose either rule and a ticker, then select **Run historical backtest**. This rule selection is independent of the saved trading strategy: testing a different rule does not switch the decision engine or its saved strategy. It fetches up to two years of one stock’s Yahoo daily OHLCV. It shows cost-adjusted account return, maximum drawdown, closed trades, win rate, fees, exposure, fills and an equity curve against buy-and-hold. A chronological 70/30 comparison starts each segment with fresh cash and uses earlier bars only to warm indicators. No parameter search or current financial reports enter historical tests. Export the full assumptions and results as JSON.


Signals only use completed sessions. Historical entries receive one attempt at the following open; gaps outside the entry range are skipped. Stops account for opening gaps; if both stop and target are touched within a daily bar, the stop is assumed first. The live paper monitor can enter later during its order window, so this daily backtest is an approximation, not a tick-for-tick reconstruction. Buy-and-hold invests all cash, while strategy allocations remain capped; their exposures differ.

After reviewing the backtest and account limits in **Settings**, return to **Trading** and select **Start paper trading**. All universe symbols are evaluated once per new daily signal date. A repeated scan cannot create another entry from the same signal. Pending quant orders expire at session close, and subsequent fresh regular-hours quotes are still required for fills. The Trading page summarizes the latest signal; **View full report** opens the recorded conditions and indicators in Research; unavailable data and unmet conditions are distinct from a pending or blocked order. Downward moves can trigger an exit; short selling is not implemented.

## Use your own AI

Choose **AI trade plans** on **Strategy** if you want models to generate automatic plans. Its **AI analysis mode** controls appear on that page. When Quant rules is selected, those same controls appear on **Research** for optional manual AI research. Connection settings stay in **Settings**.

1. Choose **Single agent** or **Dual agents** in the visible AI analysis mode section and save the mode. Single mode shows one **AI connection**; dual mode shows **Analyst A** and **Analyst B**.
2. Open **Settings → AI connections**. Select a provider and an available model ID for each required analyst. Enter an API key if needed, then choose **Save and test connection** in single mode or **Save and test analyst** in dual mode. Each test makes a real, small structured-output request and uses your provider allowance.
3. Test the active analyst in single mode, or both in dual mode. Review the stock universe on Strategy and account limits in Settings, then return to Trading and select **Start paper trading**. Starting the server alone never starts trading.

| Mode | Model calls per automatic plan | Connection requirement | Decision rule |
| --- | --- | --- | --- |
| Single agent | 1 | Only the selected analyst | Validate that proposal against the same price, reward/risk and account rules |
| Dual agents | 4: two independent + two cross-review | Both analysts | Require compatible actions and overlapping entry ranges, then apply the same account rules |

To run manual research, open **Research → Ask your analysts** while paper trading is paused. Single mode also uses one call for manual research. Dual manual research uses the configured review rounds (one by default). Fewer requests can reduce usage and latency, but actual cost and timing depend on the selected provider and response size. Dual review does not guarantee a better decision.

Pause before switching modes; mode changes are blocked while research or connection tests are active. The inactive analyst is not called and does not need credentials in single mode. Its connection card is hidden, and its saved configuration and unsaved fields are retained for later use. Each research record and JSON export records the mode actually used; switching the current mode does not relabel history. Existing accounts default to dual mode.

| Connection | Requirement | Adapter |
| --- | --- | --- |
| ChatGPT / Codex local login | Installed Codex CLI, `codex login`, access to the chosen model | Headless CLI with structured output |
| Claude Code local login | Installed Claude Code, `claude auth login`, access to the chosen model | Headless CLI with structured output |
| OpenAI API | Platform API key and an available model | Responses API with JSON Schema |
| Claude API | Console API key and an available model | Messages API, JSON instructions and local validation |
| OpenAI-compatible API | Provider base URL and model; key where required | Chat Completions with schema, JSON or prompt mode |

Either analyst can use any adapter, including the same provider on both sides. Provider/model availability depends on your account; the prefilled IDs are editable, not a guarantee of access. CLI login and API billing are separate connection methods. Official setup: [Codex authentication](https://developers.openai.com/codex/auth/), [Claude Code authentication](https://code.claude.com/docs/en/authentication).

API keys stay in server memory and must be re-entered after restarting. The browser clears the input after saving; state responses expose only a `has_key` flag. Changing a destination discards its previous key. Remote APIs require HTTPS; loopback HTTP is supported for local models. Redirects are rejected. CLI credentials remain managed by their official clients.

Research questions, notes, quote snapshots and paper positions go to the selected providers. Keep confidential material out of research inputs. The app is intended for one trusted user on their own machine.

## Official financial reports and company filings

Open **Settings → Financial reports & company filings**, enter a contact email and save. SEC requests identify SignalDesk and this contact in their User-Agent. The email is stored only in local `data_sources.json` and sent to SEC; it is excluded from AI prompts, research records and exports. Never commit your data directory. SEC’s [public JSON APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) need no paid API key.

While paused, open **Research → Company filings** and select **Load latest filings** to preview a company without calling an AI or placing a paper order. New AI research includes the available SEC snapshot for each candidate and existing holding. Every analyst and review round receives the same frozen snapshot, retained alongside the plan and in its JSON export.

- Latest supported 10-Q / 10-K report, filing date, reporting period and official source link.
- Available standard financial facts, such as revenue, net income, EPS, operating cash flow, capital expenditure and balance-sheet values. Each number retains its unit, period type and source; quarterly, annual and year-to-date values are distinct.
- Recent 8-K / 10-Q / 10-K filings, reported item codes and, when available, a limited primary-document excerpt from the latest 8-K. Attachments and exhibits are not read.

The SEC client uses verified HTTPS, request throttling and local caching. Coverage can be partial: custom XBRL tags, some reporting formats and companies outside this supported filing workflow are not normalized. Missing values remain unknown. A failed SEC request is visible; research may continue with price data and an explicit missing-evidence notice. This feature does not supply a comprehensive news feed, earnings calendar, analyst forecasts or verified management guidance from unread attachments. See [SEC access guidance](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data).

## What it does

- **Daily rule strategies:** completed-bar breakout and RSI signals, ATR-based protection, trading-session exits and visible condition checks.
- **Historical tests:** one-stock daily simulations, fees/slippage, causal execution, buy-and-hold comparison, chronological split and JSON export.

- **Selectable research:** one model response in single mode, or two independent proposals followed by cross-review in dual mode. Raw discussions, quote snapshots and deterministic decisions remain inspectable; plans can be exported as JSON.
- **Automatic screening:** ranks a configurable universe using recent price trend and volatility. Existing holdings are included in review.
- **Official source evidence:** SEC financial facts and recent filings, with period labels, source links, coverage warnings and frozen per-plan snapshots.
- **Rule-based validation:** both modes require valid protective levels and a minimum planned reward/risk ratio. Dual mode additionally requires compatible actions and overlapping entry ranges; disagreement results in HOLD.
- **Paper execution:** long-only whole shares, position/exposure caps, planned risk budgets, per-trade fees, slippage, stops, take-profit levels and maximum holding times.
- **Account controls:** daily loss and drawdown halts; no new entries under a risk halt. Valid quotes are still needed to simulate protective exits.
- **Recovery:** restart pauses the engine and cancels pending orders while preserving the ledger and history. Sleep/interruption invalidates old entry plans and model responses.
- **Manual research:** one-off research with an explicitly requested paper snapshot fill. The same completed run cannot be applied twice.
- **Bilingual five-page workspace:** English/Simplified Chinese Trading, Strategy, Backtest, Research and Settings pages; preserved session drafts/results, actionable provider errors, responsive navigation and an isolated bilingual offline demo.

## Build the macOS app

Requires macOS 12+, Python 3.11+ and Xcode Command Line Tools (`swiftc`). Build from the project root:

```sh
python3 native/build.py
```

Open `.build/SignalDesk.app` in Finder. The wrapper starts the local server and uses `~/Library/Application Support/SignalDesk` for new installations. Python is required separately; it is not bundled. The build is locally ad-hoc signed, not a notarized distributable release. The browser version is the simplest first-time installation.

Close any existing app or server on port 8765 before launching the wrapper. For a personal upgrade, `native/build.py --data-dir /absolute/path/to/existing/data` preserves an existing data location; this optional path is stored only in the ignored build output.

SignalDesk was previously named 30325. To preserve existing accounts, the wrapper continues using `~/Library/Application Support/30325` when that directory already exists; an explicit `--data-dir` override takes priority. The bundle identifier stays unchanged so macOS settings are retained. Renaming the app does not move, reset or publish personal data.

## Run the tests

```sh
python3 check.py
python3 demo.py
```

`check.py` creates temporary data directories. **177 automated tests** cover broker rules, single/dual mode selection, workflow failures, provider adapters, SEC financial periods and sources, secret exclusion, quote timing, duplicate prevention, cancellation, recovery and real HTTP/process-restart behavior. They use fixtures and do not call paid models or market-data services.

With Node.js installed, run the interface-localization tests and syntax checks:

```sh
node --test tests/i18n.test.cjs
for file in dist/*.js; do
  node --check "$file"
done
```

These **6 additional JavaScript tests** cover language persistence, unavailable storage, literal interpolation, recognized system-message templates and translation coverage for marked workspace/demo labels. They are separate from the 177 Python tests.

GitHub Actions runs the Python suite on Python 3.11–3.14, runs the localization tests, syntax-checks every `dist/*.js` file, and builds/verifies the macOS wrapper. The [first public release passed its hosted checks](https://github.com/peizhengl/signaldesk/actions/runs/38045446794). See [current CI results](https://github.com/peizhengl/signaldesk/actions/workflows/tests.yml) and [validation details](docs/VALIDATION.md) for the scope and remaining limits.

## Design and limitations

See [architecture](docs/ARCHITECTURE.md) for module boundaries, execution flow, storage and tradeoffs, and [troubleshooting](docs/TROUBLESHOOTING.md) for setup issues.

This is a research and software engineering project. It has no brokerage integration or real-money order execution. Yahoo quotes are indicative and may be delayed or unavailable. The daily backtester does not model order-book liquidity, partial fills, intraday price paths, dividends or tax. Vendor split handling is not independently reconstructed, and adjusted-close data is not mixed with the OHLC series. It does not provide portfolio-level multi-stock backtests. Its fixed fees/slippage are approximations, and gap losses can exceed a planned risk budget. Pausing, closing the app or sleeping stops monitoring and simulated fills.

The interface supports English and Simplified Chinese; saved records and external source content retain their original language. Model instructions still request English research responses. Windows is not currently validated. This is a single-user local service, not a public multi-user deployment.

## Contributing and license

Small, focused improvements are welcome. Include a reproducible case for changes to execution rules and run `python3 check.py`. Use synthetic fixtures, never personal account data or credentials. See [CONTRIBUTING.md](CONTRIBUTING.md).

[MIT license](LICENSE). Third-party services and models retain their own terms.


---

### 📡 Daily signals

- free trading signals — daily picks → https://194-242-56-10.sslip.io/m/gh
- [Get the picks →](https://194-242-56-10.sslip.io/m/gh)
