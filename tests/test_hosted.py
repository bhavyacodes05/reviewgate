"""Exercise the real Vercel ASGI entry point; dependencies are optional for CLI users."""
import os
import unittest
from pathlib import Path
from urllib.parse import urlsplit

try:
    from fastapi.testclient import TestClient
    from app import COOKIE_NAME, create_app
except ImportError:
    TestClient = None


@unittest.skipIf(TestClient is None, "Hosted tests need FastAPI and httpx")
class HostedTest(unittest.TestCase):
    def test_zero_database_mode_serves_entire_demo(self):
        with TestClient(create_app()) as client:
            self.assertIn('id="threshold"', client.get("/").text)
            self.assertIn("fetch(", client.get("/app.js").text)
            self.assertIn(".audit", client.get("/style.css").text)
            self.assertEqual(len(client.get("/api/report").json()["tickets"]), 220)
            audit = client.get("/api/reviews")
            self.assertEqual(audit.json(), {"mode": "browser-session", "reviews": []})
            self.assertNotIn("set-cookie", audit.headers)
            self.assertEqual(client.post("/api/reviews", json={}).status_code, 409)
            self.assertEqual(client.get("/not-found").status_code, 404)

    def test_missing_secret_does_not_silently_share_fallback(self):
        with TestClient(create_app(database_url="unused")) as client:
            self.assertEqual(client.get("/api/report").status_code, 200)
            self.assertEqual(client.get("/api/reviews").status_code, 503)

    def check_scoped_flow(self, app):
        base_url = "https://reviewgate.test"
        with TestClient(app, base_url=base_url) as alice, TestClient(app, base_url=base_url) as bob:
            first = alice.get("/api/reviews")
            self.assertEqual(first.json(), {"mode": "postgres", "reviews": []})
            header = first.headers["set-cookie"].lower()
            self.assertIn("httponly", header)
            self.assertIn("secure", header)
            self.assertIn("samesite=strict", header)
            self.assertIn("no-store", first.headers["cache-control"])
            self.assertEqual(bob.get("/api/reviews").json()["reviews"], [])
            self.assertNotEqual(alice.cookies.get(COOKIE_NAME), bob.cookies.get(COOKIE_NAME))
            candidate = next(t for t in alice.get("/api/report").json()["tickets"] if t["confidence"] < .78)
            body = {"ticket": candidate["id"], "threshold": 78, "decision": 1 - candidate["prediction"],
                    "note": "Mock reproduction — two stores"}
            self.assertEqual(alice.post("/api/reviews", json=body,
                                        headers={"sec-fetch-site": "cross-site"}).status_code, 403)
            self.assertEqual(alice.post("/api/reviews", json={**body, "note": ""}).status_code, 400)
            self.assertEqual(alice.post("/api/reviews", content=b"x" * 2049,
                                        headers={"content-type": "application/json"}).status_code, 413)
            accepted = alice.post("/api/reviews", json=body)
            self.assertEqual(accepted.status_code, 201)
            self.assertEqual(accepted.json()["note"], "Mock reproduction — two stores")
            self.assertEqual(alice.post("/api/reviews", json=body).status_code, 409)
            self.assertEqual(alice.get("/api/reviews").json()["reviews"], [accepted.json()])
            self.assertEqual(bob.get("/api/reviews").json()["reviews"], [])
            self.assertEqual(bob.post("/api/reviews", json=body).status_code, 201)

            # A guess or modified cookie signature cannot retrieve another visitor's reviews.
            signed = alice.cookies.get(COOKIE_NAME)
            tampered = signed[:-1] + ("a" if signed[-1] != "a" else "b")
            with TestClient(app, base_url=base_url, cookies={COOKIE_NAME: tampered}) as bad:
                self.assertEqual(bad.post("/api/reviews", json=body).status_code, 403)
                self.assertEqual(bad.get("/api/reviews").json()["reviews"], [])

    def test_durable_route_cookie_isolation(self):
        # Test the auth scope and real ASGI requests independently of Postgres availability.
        from reviewgate import ReviewError

        class StubStore:
            def __init__(self, _):
                self.data = {}
            def list(self, scope):
                return list(self.data.get(scope, {}).values())
            def record(self, scope, row):
                group = self.data.setdefault(scope, {})
                if row["ticket"] in group:
                    raise ReviewError(409, "Duplicate review.")
                group[row["ticket"]] = row
                return row

        self.check_scoped_flow(create_app("unused", "x" * 40, postgres_factory=StubStore))

    @unittest.skipUnless(os.getenv("REVIEWGATE_TEST_DATABASE_URL"), "No disposable local Postgres configured")
    def test_durable_route_real_postgres(self):
        import psycopg
        url = os.environ["REVIEWGATE_TEST_DATABASE_URL"]
        parts = urlsplit(url)
        if parts.hostname not in ("127.0.0.1", "localhost", "::1") or parts.path != "/reviewgate_test":
            self.fail("Use a disposable loopback database named reviewgate_test only.")
        with psycopg.connect(url) as conn:
            migration = Path(__file__).resolve().parents[1] / "migrations" / "001_reviews.sql"
            conn.execute(migration.read_text(encoding="utf-8"))
        self.check_scoped_flow(create_app(url, "x" * 40))
