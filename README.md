# ReviewGate

A local help-desk simulator for one engineering question: **when is the classifier confident enough to act, and when should it ask a person?** The support queue, labels and results are synthetic. Nothing is sent anywhere.

## Run on Windows

With Python 3.10 or newer, run these in PowerShell from this folder:

```powershell
py -3 reviewgate.py
```

Open <http://127.0.0.1:8765>. No pip install, API key or cloud account. If the port is in use, run `py -3 reviewgate.py --port 8766` and open that port instead. On macOS/Linux, use `python3` in place of `py -3`.

## 45-second interview demo

1. Start at **Validation policy**. On the mock test queue the selected 78% cutoff auto-routes 147/220 tickets. 142 of those are correct (96.6%); 73 go to review. Four urgent tickets are still misrouted automatically.
2. Click **Auto-route all**. Coverage rises to 100%, automated accuracy drops to 87.3%, and 17 urgent tickets are misrouted. The difference is a routing trade-off, not an improvement in the underlying classifier.
3. Move the slider, filter to **Human review**, then open a ticket to see its model suggestion, confidence, synthetic reference label and leading factors. Switch to **Auto-routing errors** to discuss a miss.

## How it works

- The Python standard library trains a logistic regression with L2 regularization from ticket metadata. Subtle errors come from noisy labels and missing context. Subject text is shown for the demo, not scored by the model.
- The deterministic train/validation/test splits hold 800, 280 and 220 independent mock tickets. Validation selects a temperature by log loss, then chooses a threshold for maximum coverage with at least 92% validation automated accuracy and 20 accepted tickets. Neither step uses the test set.
- The browser renders held-out predictions and compares thresholds interactively. Accuracy excludes deferred tickets; deferred cases are *not* assumed correct. The term confidence means the estimated probability of the predicted class, not a guarantee.
- This is a local prototype, not a production help desk. A real rollout needs per-class cost targets, independent audits, review capacity and latency measurements, drift checks, and real labels.

## Verify

```powershell
py -3 -m unittest discover -s tests -v
```

The tests cover split isolation, calibration, cutoff selection, metric accounting, and the real local HTTP entry point.

Optional browser smoke test (only this check needs Playwright):

```powershell
py -3 -m pip install playwright
py -3 -m playwright install chromium
py -3 scripts/smoke_browser.py
```

<details><summary>Screenshot of the local dashboard</summary>

![ReviewGate dashboard showing the automatic routing and human-review trade-off](docs/reviewgate-demo.png)

</details>
