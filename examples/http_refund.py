"""An ambiguous HTTP commit followed by a stale reconciliation read."""

import os
import sqlite3
from contextlib import closing
from http.client import HTTPConnection, RemoteDisconnected
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from crashmatrix import Invariant, checkpoint, record

VARIANT = os.environ.get("CRASHMATRIX_VARIANT") or "lost"
RESOURCE = "/refunds/R17"


def setup(state: Path, seed: int) -> None:
    if VARIANT not in {"clean", "lost", "keyed"}:
        raise ValueError("choose clean, lost or keyed")
    with closing(sqlite3.connect(state / "provider.db")) as db:
        db.execute("CREATE TABLE credits (cents INTEGER, token TEXT UNIQUE)")
        db.execute("CREATE TABLE reads (status INTEGER)")


class Provider(HTTPServer):
    def __init__(self, state: Path) -> None:
        self.ledger = state / "provider.db"
        super().__init__(("127.0.0.1", 0), Handler)
        self.timeout = 2

    def handle_error(self, request: object, client_address: object) -> None:
        # Never let a handler error masquerade as an injected lost reply.
        raise

    def request(self, method: str) -> int:
        headers = (
            {"Idempotency-Key": "R17"}
            if VARIANT == "keyed" and method == "POST"
            else {}
        )
        with closing(
            HTTPConnection("127.0.0.1", self.server_port, timeout=2)
        ) as client:
            # Small, bodyless requests fit in the socket buffer. Service exactly
            # one request synchronously so no server thread survives a trial.
            client.request(method, RESOURCE, headers=headers)
            self.handle_request()
            with client.getresponse() as response:
                allowed = (200, 201) if method == "POST" else (200, 404)
                if response.status not in allowed:
                    raise RuntimeError(f"unexpected {method} status {response.status}")
                return response.status


class Handler(BaseHTTPRequestHandler):
    server: Provider
    timeout = 2

    def do_POST(self) -> None:
        if self.path != RESOURCE:
            raise ValueError("unexpected resource")
        with closing(sqlite3.connect(self.server.ledger)) as db:
            with db:
                inserted = db.execute(
                    "INSERT INTO credits VALUES (500, ?) ON CONFLICT(token) DO NOTHING",
                    (self.headers.get("Idempotency-Key"),),
                ).rowcount
            count = db.execute("SELECT count(*) FROM credits").fetchone()[0]
        if inserted:
            record("commit", "R17", f"500 cents credited, total credits={count}")
        else:
            record("dedup", "R17", "Returned existing credit")
        if VARIANT != "clean" and inserted and count == 1:
            record("transport", "POST R17", "Closed before response headers")
            self.close_connection = True
            return
        self.send_response_only(201 if inserted else 200)
        self.end_headers()

    def do_GET(self) -> None:
        if self.path != RESOURCE:
            raise ValueError("unexpected resource")
        with closing(sqlite3.connect(self.server.ledger)) as db:
            first = not db.execute("SELECT 1 FROM reads").fetchone()
            exists = db.execute("SELECT 1 FROM credits").fetchone()
            status = 404 if first or not exists else 200
            with db:
                db.execute("INSERT INTO reads VALUES (?)", (status,))
        record("lookup", "GET R17", str(status))
        self.send_response_only(status)
        self.end_headers()


def run(state: Path) -> None:
    outcome = state / "outcome"
    if outcome.exists() and outcome.read_text() == "confirmed":
        return
    with Provider(state) as provider:
        if outcome.exists():
            record("recovery", "R17", "Prior POST outcome unknown")
            if provider.request("GET") == 404:
                # Bug: the restart path treats a replica miss as permission to retry.
                record("retry", "POST R17", "First lookup missed")
                provider.request("POST")
        else:
            checkpoint("dispatch")
            try:
                provider.request("POST")
            except RemoteDisconnected:
                record("client", "RemoteDisconnected", "R17 outcome unknown")
                outcome.write_text("unknown")
                checkpoint("pending")
                if provider.request("GET") == 404:
                    checkpoint("first miss")
                    if provider.request("GET") != 200:
                        raise RuntimeError("refund still unresolved") from None
    outcome.write_text("confirmed")
    record("commit", "Client", "R17 confirmed")


def check(state: Path) -> list[Invariant]:
    with closing(sqlite3.connect(state / "provider.db")) as db:
        count, cents = db.execute(
            "SELECT count(*), coalesce(sum(cents),0) FROM credits"
        ).fetchone()
    return [
        Invariant("Client outcome", "confirmed", (state / "outcome").read_text()),
        Invariant("R17 credits", "1", str(count)),
        Invariant("R17 cents", "500", str(cents)),
    ]
