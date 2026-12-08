"""Offline support-ticket triage lab. No customer data or services."""
from __future__ import annotations

import argparse
import json
import math
import random
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from dataclasses import asdict, dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

STATIC = Path(__file__).resolve().parent / "static"
FEATURES = ("Checkout", "Account", "Tracking", "Inventory", "Billing",
            "Reports (log)", "Age (log)", "No workaround", "Multiple stores")
AREAS = ("Checkout", "Account", "Tracking", "Inventory", "Billing")
SUBJECTS = {
    "Checkout": ("Checkout returns an error", "Order screen keeps spinning", "Payment retry is stuck"),
    "Account": ("Sign-in loops back to start", "Password reset email missing", "Store access denied"),
    "Tracking": ("Delivery status has not updated", "Parcel scan is missing", "Tracking link shows an old event"),
    "Inventory": ("Stock count differs across views", "Catalog change has not appeared", "Listing cannot be saved"),
    "Billing": ("Invoice does not match order", "Refund is still pending", "Receipt cannot be downloaded"),
}
AREA_EFFECT = (0.8, 0.15, -0.7, -0.1, -0.26)


@dataclass(frozen=True)
class Ticket:
    id: str
    split: str
    area: str
    subject: str
    reports: int
    age: int
    blocked: bool
    multistore: bool
    label: int

    def features(self):
        return [float(self.area == area) for area in AREAS] + [
            math.log2(self.reports) / 2, math.log2(self.age + 1) / 5,
            float(self.blocked), float(self.multistore)]


def sigmoid(x):
    if x >= 0:
        return 1 / (1 + math.exp(-x))
    e = math.exp(x)
    return e / (1 + e)


def make_tickets(seed=45):
    rng = random.Random(seed)
    result = {}
    for split, size, prefix in (("train", 800, "TR"), ("validation", 280, "VA"), ("test", 220, "TE")):
        tickets = []
        for i in range(size):
            area = rng.randrange(len(AREAS))
            reports = rng.choices([1, 2, 4, 7, 15, 30], [34, 24, 18, 13, 7, 4])[0]
            age = rng.randrange(8, 161)
            blocked = rng.random() < 0.36
            multistore = rng.random() < (0.21 if split == "test" else 0.16)
            # A mock queue policy with unobserved context; noisy data is intentional.
            log_odds = (-4.65 + 1.37 * math.log2(reports)
                        + 0.17 * math.log2(age + 1)
                        + 3.25 * blocked + 1.7 * multistore + AREA_EFFECT[area])
            log_odds += rng.gauss(0, 0.65)
            label = int(rng.random() < sigmoid(log_odds))
            name = AREAS[area]
            tickets.append(Ticket(f"{prefix}-{i + 1:03}", split, name, rng.choice(SUBJECTS[name]),
                                  reports, age, blocked, multistore, label))
        result[split] = tickets
    return result


def fit(tickets, epochs=450, step=0.65, ridge=0.0008):
    rows = [(t.features(), t.label) for t in tickets]
    weights = [0.0] * (1 + len(FEATURES))
    for _ in range(epochs):
        gradient = [0.0] * len(weights)
        for x, y in rows:
            err = sigmoid(logit(weights, x)) - y
            gradient[0] += err
            for j, value in enumerate(x, 1):
                gradient[j] += err * value
        for j in range(len(weights)):
            penalty = ridge * weights[j] if j else 0
            weights[j] -= step * (gradient[j] / len(rows) + penalty)
    return weights


def logit(weights, features):
    return weights[0] + sum(w * x for w, x in zip(weights[1:], features))


def nll(logits, labels, temperature):
    output = 0.0
    for score, label in zip(logits, labels):
        z = score / temperature
        output += max(z, 0) - label * z + math.log1p(math.exp(-abs(z)))
    return output / len(labels)


def calibrate(weights, validation):
    logits = [logit(weights, t.features()) for t in validation]
    labels = [t.label for t in validation]
    grid = [i / 20 for i in range(10, 41)]
    temperature = min(grid, key=lambda t: (nll(logits, labels, t), abs(t - 1)))
    return temperature, nll(logits, labels, 1), nll(logits, labels, temperature)


def score_tickets(weights, temperature, tickets):
    out = []
    for ticket in tickets:
        x = ticket.features()
        probability = sigmoid(logit(weights, x) / temperature)
        predicted = int(probability >= 0.5)
        pushes = sorted(
            [(name, w * value / temperature)
             for name, w, value in zip(FEATURES, weights[1:], x) if value],
            key=lambda item: (-abs(item[1]), item[0]),
        )
        out.append({**asdict(ticket), "priority_probability": probability, "prediction": predicted,
                    "confidence": max(probability, 1 - probability),
                    "factors": [{"name": name, "effect": round(value, 3)} for name, value in pushes[:3]]})
    return out


def metrics(rows, threshold):
    accepted = [r for r in rows if r["confidence"] >= threshold]
    correct = sum(r["prediction"] == r["label"] for r in accepted)
    return {"threshold": threshold, "eligible": len(rows), "automated": len(accepted),
            "review": len(rows) - len(accepted), "accuracy": correct / len(accepted) if accepted else None,
            "coverage": len(accepted) / len(rows), "auto_errors": len(accepted) - correct,
            "urgent_misses": sum(r["label"] == 1 and r["prediction"] == 0 for r in accepted),
            "false_urgent": sum(r["label"] == 0 and r["prediction"] == 1 for r in accepted)}


def choose_threshold(validation, target=0.92, min_cases=20):
    candidates = [metrics(validation, n / 100) for n in range(50, 100)]
    valid = [m for m in candidates if m["automated"] >= min_cases and m["accuracy"] >= target]
    return max(valid, key=lambda m: (m["coverage"], -m["threshold"])) if valid else None


def report():
    data = make_tickets()
    weights = fit(data["train"])
    temperature, pre_loss, post_loss = calibrate(weights, data["validation"])
    validation = score_tickets(weights, temperature, data["validation"])
    test = score_tickets(weights, temperature, data["test"])
    selection = choose_threshold(validation)
    return {"dataset": {split: len(tickets) for split, tickets in data.items()},
            "temperature": temperature, "nll_before": pre_loss, "nll_after": post_loss,
            "validation_target": 0.92, "validation_min": 20,
            "recommendation": selection, "auto_all": metrics(test, 0.5), "tickets": test,
            "validation_sweep": [metrics(validation, n / 100) for n in range(50, 100)]}


class ReviewError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def review_values(item, tickets):
    if not isinstance(item, dict):
        raise ReviewError(400, "Expected a review object.")
    ticket_id, decision, threshold = (item.get(k) for k in ("ticket", "decision", "threshold"))
    note = item.get("note", "")
    if (not isinstance(ticket_id, str) or type(decision) is not int or decision not in (0, 1)
            or type(threshold) is not int or not 50 <= threshold <= 99
            or not isinstance(note, str) or len(note) > 160):
        raise ReviewError(400, "Choose a valid route, threshold and short note.")
    ticket = tickets.get(ticket_id)
    if ticket is None:
        raise ReviewError(404, "Ticket not found in the synthetic queue.")
    if ticket["confidence"] >= threshold / 100:
        raise ReviewError(409, "This ticket isn’t in the manual queue at that threshold.")
    if decision != ticket["prediction"] and not note.strip():
        raise ReviewError(400, "Add a short reason when overriding the model.")
    return dict(ticket=ticket_id, prediction=ticket["prediction"], decision=decision,
                  threshold=threshold, confidence=ticket["confidence"], note=note.strip(),
                  recorded_at=datetime.now(timezone.utc).isoformat(timespec="milliseconds"))


class ReviewAudit:
    """Append-only review history for the local, single-operator demo."""
    def __init__(self, path, tickets):
        self.path = Path(path)
        self.tickets = {ticket["id"]: ticket for ticket in tickets}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                db.execute("""CREATE TABLE IF NOT EXISTS decisions (
                    ticket TEXT PRIMARY KEY, prediction INTEGER NOT NULL,
                    decision INTEGER NOT NULL, threshold INTEGER NOT NULL,
                    confidence REAL NOT NULL, note TEXT NOT NULL,
                    recorded_at TEXT NOT NULL)""")

    def list(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            return [dict(r) for r in db.execute(
                "SELECT * FROM decisions ORDER BY recorded_at DESC, ticket DESC")]

    def record(self, item):
        values = review_values(item, self.tickets)
        with closing(sqlite3.connect(self.path)) as db:
            try:
                with db:
                    db.execute("INSERT INTO decisions VALUES "
                               "(:ticket,:prediction,:decision,:threshold,:confidence,:note,:recorded_at)", values)
            except sqlite3.IntegrityError as exc:
                raise ReviewError(409, "This ticket already has a recorded review.") from exc
        return values


def handler(payload, audit):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/api/report":
                self.respond(payload, "application/json; charset=utf-8")
                return
            if path == "/api/reviews":
                self.respond_json({"mode": "local-sqlite", "reviews": audit.list()})
                return
            filename = {"/": "index.html", "/app.js": "app.js", "/style.css": "style.css"}.get(path)
            if filename is None:
                self.send_error(404)
                return
            suffix = filename.rsplit(".", 1)[1]
            mime = {"html": "text/html", "js": "application/javascript", "css": "text/css"}[suffix]
            self.respond((STATIC / filename).read_bytes(), mime + "; charset=utf-8")

        def do_POST(self):
            if urlsplit(self.path).path != "/api/reviews":
                self.send_error(404)
                return
            if self.headers.get_content_type() != "application/json":
                self.respond_json({"error": "Use an application/json request."}, 415)
                return
            try:
                count = int(self.headers.get("Content-Length", "0"))
                if not 0 < count <= 2048:
                    raise ValueError()
                item = json.loads(self.rfile.read(count))
            except ValueError:
                self.respond_json({"error": "Invalid or oversized review request."}, 400)
                return
            try:
                self.respond_json(audit.record(item), 201)
            except ReviewError as exc:
                self.respond_json({"error": str(exc)}, exc.status)

        def respond_json(self, document, code=200):
            body = json.dumps(document, separators=(",", ":"), allow_nan=False).encode()
            self.respond(body, "application/json; charset=utf-8", code)

        def respond(self, body, content_type, code=200):
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--review-db", type=Path, default=Path(".reviewgate") / "audit.sqlite3")
    args = parser.parse_args()
    result = report()
    payload = json.dumps(result, separators=(",", ":"), allow_nan=False).encode()
    audit = ReviewAudit(args.review_db, result["tickets"])
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler(payload, audit)) as server:
        print(f"ReviewGate on http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
