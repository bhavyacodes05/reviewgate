"""Vercel FastAPI entry point; the local stdlib CLI lives in reviewgate.py."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
from functools import lru_cache

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from reviewgate import STATIC, ReviewError, report, review_values

COOKIE_NAME = "reviewgate_demo_scope"
IDENTIFIER = re.compile(r"[0-9a-f]{64}")
MAX_REVIEW_BYTES = 2048
LOGGER = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def snapshot():
    data = report()
    return json.dumps(data, separators=(",", ":"), allow_nan=False), {t["id"]: t for t in data["tickets"]}


def encode_scope(identifier, secret):
    signature = hmac.new(secret, identifier.encode("ascii"), hashlib.sha256).hexdigest()
    return identifier + "." + signature


def valid_scope(token, secret):
    if not token or len(token) != 129:
        return None
    identifier, separator, signature = token.partition(".")
    if (not separator or not IDENTIFIER.fullmatch(identifier) or not IDENTIFIER.fullmatch(signature)
            or not hmac.compare_digest(token, encode_scope(identifier, secret))):
        return None
    return identifier


def protected_json(body, status=200):
    return JSONResponse(body, status_code=status, headers={
        "Cache-Control": "private, no-store", "Vary": "Cookie", "X-Content-Type-Options": "nosniff",
    })


class PostgresAudit:
    names = "ticket, prediction, decision, threshold, confidence, note, recorded_at"

    def __init__(self, database_url):
        self.database_url = database_url

    def connect(self):
        import psycopg
        from psycopg.rows import dict_row
        return psycopg.connect(self.database_url, row_factory=dict_row, connect_timeout=5,
                               client_encoding="UTF8")

    def list(self, scope):
        with self.connect() as connection:
            return connection.execute(
                f"SELECT {self.names} FROM reviewgate_decisions WHERE scope = %s "
                "ORDER BY recorded_at DESC, ticket DESC", (scope,),
            ).fetchall()

    def record(self, scope, values):
        from psycopg.errors import UniqueViolation
        try:
            with self.connect() as connection:
                connection.execute(
                    f"INSERT INTO reviewgate_decisions (scope, {self.names}) VALUES "
                    "(%(scope)s, %(ticket)s, %(prediction)s, %(decision)s, %(threshold)s,"
                    " %(confidence)s, %(note)s, %(recorded_at)s)", {**values, "scope": scope},
                )
        except UniqueViolation as exc:
            raise ReviewError(409, "This ticket already has a recorded review in this session.") from exc
        return values


def create_app(database_url="", session_secret="", postgres_factory=PostgresAudit):
    application = FastAPI(title="ReviewGate demo", docs_url=None, redoc_url=None, openapi_url=None)
    durable = bool(database_url and len(session_secret) >= 32)
    bad_config = bool(database_url and not durable)
    store = postgres_factory(database_url) if durable else None
    secret = session_secret.encode("utf-8")

    def failed_db(exc):
        # Don't interpolate database URLs, request contents or exception text into logs.
        LOGGER.error("ReviewGate Postgres request failed: %s", type(exc).__name__)
        return protected_json({"error": "Review storage is unavailable. Check the deployment configuration."}, 503)

    @application.get("/api/report")
    def get_report():
        return Response(snapshot()[0], media_type="application/json",
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    @application.get("/api/reviews")
    def get_reviews(request: Request):
        if bad_config:
            return protected_json({"error": "Review storage requires a valid session secret."}, 503)
        if store is None:
            return protected_json({"mode": "browser-session", "reviews": []})
        existing = valid_scope(request.cookies.get(COOKIE_NAME), secret)
        identifier = existing or secrets.token_hex(32)
        try:
            response = protected_json({"mode": "postgres", "reviews": store.list(identifier)})
        except Exception as exc:
            return failed_db(exc)
        if not existing:
            response.set_cookie(COOKIE_NAME, encode_scope(identifier, secret), httponly=True,
                                secure=request.url.scheme == "https" or os.getenv("VERCEL") == "1",
                                samesite="strict", path="/")
        return response

    @application.post("/api/reviews")
    async def post_review(request: Request):
        if bad_config:
            return protected_json({"error": "Review storage requires a valid session secret."}, 503)
        if store is None:
            return protected_json({"error": "Cloud demo reviews are stored in the browser tab only."}, 409)
        if request.headers.get("sec-fetch-site") == "cross-site":
            return protected_json({"error": "Cross-site review requests are not supported."}, 403)
        identifier = valid_scope(request.cookies.get(COOKIE_NAME), secret)
        if not identifier:
            return protected_json({"error": "Refresh to start a review session."}, 403)
        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
            return protected_json({"error": "Use an application/json request."}, 415)
        body = bytearray()
        try:
            async for chunk in request.stream():
                if len(body) + len(chunk) > MAX_REVIEW_BYTES:
                    return protected_json({"error": "Oversized review request."}, 413)
                body.extend(chunk)
            item = json.loads(body)
        except ValueError:
            return protected_json({"error": "Invalid review request."}, 400)
        try:
            def save():
                return store.record(identifier, review_values(item, snapshot()[1]))
            saved = await run_in_threadpool(save)
            return protected_json(saved, 201)
        except ReviewError as exc:
            return protected_json({"error": str(exc)}, exc.status)
        except Exception as exc:
            return failed_db(exc)

    application.mount("/", StaticFiles(directory=STATIC, html=True), name="workbench")
    return application


app = create_app(os.getenv("DATABASE_URL", ""), os.getenv("REVIEWGATE_SESSION_SECRET", ""))
