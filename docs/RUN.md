# Local setup and verification

The app uses Python 3.10 or newer and its standard library. No cloud account, model API key or package install is needed to use the app.

From the repository folder in Windows PowerShell:

```powershell
py -3 reviewgate.py
```

Open <http://127.0.0.1:8765>. You can change the port with `--port 8766`. On macOS/Linux, use `python3` instead of `py -3`.

Review decisions persist in `.reviewgate/audit.sqlite3` by default. Use a separate file for a fresh demo, for example `py -3 reviewgate.py --review-db .reviewgate/interview.sqlite3`. The app binds to loopback and does not implement multi-user access control; do not expose it on a public server.

## Test

```powershell
py -3 -m unittest discover -s tests -v
```

Optional browser smoke test:

```powershell
py -3 -m pip install playwright
py -3 -m playwright install chromium
py -3 scripts/smoke_browser.py
```

The test suite and smoke test each use a temporary review database. Existing demo decisions are unaffected.
