import json
import re
import subprocess
import sys
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

import reviewgate

ROOT = Path(__file__).resolve().parents[1]


class ModelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = reviewgate.report()

    def test_splits_are_deterministic_and_disjoint(self):
        dataset = reviewgate.make_tickets()
        self.assertEqual(dataset, reviewgate.make_tickets())
        self.assertEqual([len(t) for t in dataset.values()], [800, 280, 220])
        self.assertEqual(len({t.id for group in dataset.values() for t in group}), 1300)
        for name, tickets in dataset.items():
            self.assertEqual({t.split for t in tickets}, {name})
            self.assertEqual({t.label for t in tickets}, {0, 1})

    def test_validation_calibration_and_selection(self):
        data = reviewgate.make_tickets()
        payload = self.payload
        self.assertLessEqual(payload["nll_after"], payload["nll_before"])
        weights = reviewgate.fit(data["train"])
        validation = reviewgate.score_tickets(weights, payload["temperature"], data["validation"])
        selection = reviewgate.choose_threshold(validation)
        self.assertEqual(selection, payload["recommendation"])
        self.assertGreaterEqual(selection["accuracy"], payload["validation_target"])
        self.assertGreaterEqual(selection["automated"], payload["validation_min"])
        self.assertTrue(all(t["split"] == "test" for t in payload["tickets"]))

    def test_accounting_and_abstain_all(self):
        rows = self.payload["tickets"]
        low = self.payload["auto_all"]
        good = reviewgate.metrics(rows, self.payload["recommendation"]["threshold"])
        none = reviewgate.metrics(rows, 1.1)
        self.assertEqual(low["automated"], 220)
        self.assertEqual(good["automated"] + good["review"], 220)
        self.assertGreater(good["accuracy"], low["accuracy"])
        self.assertLess(good["urgent_misses"], low["urgent_misses"])
        self.assertIsNone(none["accuracy"])
        self.assertEqual(none["review"], 220)


class LocalEntryPointTest(unittest.TestCase):
    def test_serve_browser_and_report_on_loopback(self):
        with subprocess.Popen([sys.executable, "reviewgate.py", "--port", "0"], cwd=ROOT,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as app:
            try:
                self.assertIsNotNone(app.stdout)
                url = re.search(r"http://127\.0\.0\.1:\d+", app.stdout.readline()).group()
                with urlopen(url, timeout=5) as response:
                    self.assertIn("text/html", response.headers["Content-Type"])
                    self.assertIn(b'id="threshold"', response.read())
                with urlopen(url + "/app.js", timeout=5) as response:
                    self.assertIn(b"/api/report", response.read())
                with urlopen(url + "/api/report", timeout=5) as response:
                    payload = json.load(response)
                self.assertEqual(len(payload["tickets"]), 220)
                self.assertEqual(payload["recommendation"]["threshold"], 0.78)
                with self.assertRaises(HTTPError) as bad:
                    urlopen(url + "/missing", timeout=5)
                self.assertEqual(bad.exception.code, 404)
            finally:
                app.terminate()
                app.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
