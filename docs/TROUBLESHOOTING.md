# Setup and troubleshooting

## Python or macOS build fails

Run `python3 --version`; use Python 3.11 or newer. Browser mode needs no `pip install`. The native wrapper also needs Xcode Command Line Tools and an installed Python interpreter. Start with browser mode if you only want to inspect the project.

## Port already in use

Close the existing SignalDesk app or server. To run a separate browser preview, use a different port **and** data directory:

```sh
RESEARCH_PORT=8876 RESEARCH_DATA_DIR=/tmp/signaldesk-preview python3 server.py
```

Open `http://127.0.0.1:8876`. Do not run two servers against one data directory. The macOS wrapper always uses port 8765.

## Start button is disabled

In **Quant rules** mode, save the strategy and finish any preview/backtest; no AI test is required. In **AI trade plans** mode, save the analysis mode and provider settings. Single mode requires a successful test only for the selected analyst; dual mode requires both. A changed model needs a new test. Unsaved selections must be saved or reverted before starting. Pause active paper trading and wait for research or connection tests before editing configuration. Restart clears API keys and connection readiness.

## Every plan says HOLD or no new order

Check **Decision engine** first. AI trade plans are discretionary recommendations. Quant rules instead show the actual condition values: the breakout threshold and moving average, or RSI threshold. Completed daily bars change once per session; repeatedly clicking the scan button does not create a new signal or repeat an already consumed entry. Missing data is displayed explicitly.

A rule signal is not a fill: the next price still needs to enter its range while fresh and within regular hours, with sufficient cash, risk and position capacity. Backtest output separately counts opening gaps skipped outside the band. A model producing few trades or losing money is a valid result, not a reason to silently relax its rules. The daily backtest’s next-open attempts differ from live monitoring throughout an order window.

## CLI not found or login expired

Install the official Codex or Claude Code client and complete its login in a terminal. Confirm the executable is on PATH. Use a model available to that account. The app does not collect your account password.

## SEC reports are missing or incomplete

Pause paper trading, enter your contact email under **Financial reports & company filings**, and save. Unsaved data settings block new research until saved or reverted. Preview one ticker to check coverage without using your AI allowance.

Unavailable or partial coverage is shown beside the company, with source warnings. The app supports standard facts tied to 10-Q / 10-K reports; custom tags and other report formats may not yield comparable metrics. An 8-K listing does not mean its exhibits or full announcement text were read. Quarter and year-to-date values are labelled separately.

If SEC rejects or times out a request, wait and retry later. Requests use verified HTTPS and a declared contact; the app does not bypass access restrictions. Public responses are cached to reduce repeated requests. New research can continue with prices and explicit missing-data notices. Do not include the contact email or local data directory in public screenshots or bug reports.

## API authentication, quota or schema error

- **Invalid/expired key:** re-enter the key in AI connections; keys are not persisted between launches.
- **Access/model not found:** check that the model ID is available to this API account and that the base URL is correct.
- **Quota/rate limit:** check provider billing or allowance and retry later. A ChatGPT or Claude subscription is not an API key.
- **Structured output unsupported:** for a compatible endpoint, try JSON object or prompt mode. The returned plan must still pass local validation.
- **Redirect rejected:** use the provider’s final API base URL. Remote HTTP is intentionally unsupported; local loopback HTTP is allowed.

Do not include API keys in bug reports, screenshots or exported diagnostic material.

## No orders or fills

HOLD is valid in both modes. A single proposal may fail price or reward/risk rules. In dual mode, analysts may also disagree or propose non-overlapping entry ranges. Even after ENTER, a fill needs a subsequent fresh quote in regular market hours, within the agreed range after slippage, and sufficient cash/risk capacity. Check the plan, pending orders and activity log.

Yahoo data can be delayed or unavailable. Pausing or closing the app stops monitoring. Existing paper positions remain on restart; this is not an always-on hosted service.

## Your previous records are in another language

Version 0.12 supports English and Simplified Chinese interface text through the header language button. Model instructions still request English. Historical research, AI-written reports, source excerpts and exported records retain their original language; switching the interface does not rewrite them.


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
