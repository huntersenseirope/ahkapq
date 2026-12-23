# Contributing

Use Python 3.11+ and a disposable account directory. No Python dependencies are required. Keep changes focused and describe the problem, resulting behavior and validation.

```sh
python3 check.py
python3 demo.py
node --check dist/app.js
node --check dist/demo.js
```

Add meaningful regression coverage when changing broker rules, provider boundaries or recovery. Use synthetic inputs; tests must not need real keys, paid model calls or market services. Manually verify affected browser flows and responsive layouts. On macOS, build with `python3 native/build.py` if changing the wrapper or bundled assets.

Do not commit `data/`, `.env` files, credentials, personal research exports, account history, build outputs or log files. Bug reports should include the version, environment, expected behavior and minimal synthetic reproduction. Report a secret privately to its owner and revoke it; do not post it in an issue.

Changes should preserve the distinction between model proposals and deterministic paper execution. A demo must remain isolated from the saved account and clearly identify synthetic data. Real-money execution is outside this project’s current scope.
