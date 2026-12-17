"""Measure which recovery decisions are possible after an ambiguous POST."""

import argparse
import json
import os
import sqlite3
import sys
import tempfile
import threading
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from http.client import HTTPConnection, RemoteDisconnected
from http.server import BaseHTTPRequestHandler, HTTPServer
from itertools import product
from pathlib import Path
from typing import Any

from crashmatrix import Config, Fault, Invariant, checkpoint, record
from crashmatrix.artifacts import digest, write
from crashmatrix.decision import Observation, Policy, solve
from crashmatrix.engine import execute
from crashmatrix.model import Trial


@dataclass(frozen=True)
class World:
    committed: bool
    expired: bool = False
    misses: int = 0


WORLDS = {
    "aborted": World(False),
    "retained": World(True, False, 2),
    "visible": World(True, True),
    "one_miss": World(True, True, 1),
    "two_misses": World(True, True, 2),
}
QUERIES = ("status", "receipt")
ACTIONS = ("accept", "retry")
SCRIPT = Path(__file__).resolve()


class Provider(HTTPServer):
    def __init__(self, db: Path, world: World) -> None:
        self.db = db
        self.world = world
        self.posts = 0
        self.reads = 0
        self.error: BaseException | None = None
        with closing(sqlite3.connect(db)) as conn:
            conn.executescript("""
            CREATE TABLE effects(id INTEGER PRIMARY KEY);
            CREATE TABLE receipts(token TEXT PRIMARY KEY, effect INTEGER);
            """)
        super().__init__(("127.0.0.1", 0), Handler)

    def handle_error(self, request: object, client_address: object) -> None:
        self.error = sys.exc_info()[1]


class Handler(BaseHTTPRequestHandler):
    server: Provider
    timeout = 2

    def reply(self, value: str) -> None:
        body = value.encode()
        self.send_response_only(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        if self.path != "/charge" or self.headers.get("Idempotency-Key") != "R17":
            raise ValueError("unexpected operation")
        server = self.server
        server.posts += 1
        initial = server.posts == 1
        if initial and not server.world.committed:
            self.close_connection = True
            return
        with closing(sqlite3.connect(server.db)) as db:
            with db:
                if not db.execute(
                    "SELECT 1 FROM receipts WHERE token='R17'"
                ).fetchone():
                    effect = db.execute("INSERT INTO effects DEFAULT VALUES").lastrowid
                    db.execute("INSERT INTO receipts VALUES ('R17',?)", (effect,))
            if initial:
                # Advance the retention window logically, after the atomic commit.
                if server.world.expired:
                    with db:
                        db.execute("DELETE FROM receipts")
                self.close_connection = True
                return
        self.reply("confirmed")

    def do_GET(self) -> None:
        server = self.server
        with closing(sqlite3.connect(server.db)) as db:
            if self.path == "/audit":
                self.reply(
                    str(db.execute("SELECT count(*) FROM effects").fetchone()[0])
                )
                return
            if self.path == "/status":
                server.reads += 1
                visible = (
                    server.reads > server.world.misses
                    and db.execute("SELECT 1 FROM effects").fetchone() is not None
                )
            elif self.path == "/receipt":
                visible = db.execute("SELECT 1 FROM receipts").fetchone() is not None
            else:
                raise ValueError("unexpected query")
            self.reply("found" if visible else "missing")


@contextmanager
def provider(world: World) -> Iterator[Provider]:
    with (
        tempfile.TemporaryDirectory() as tmp,
        Provider(Path(tmp) / "provider.db", world) as server,
    ):
        thread = threading.Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()
            if server.error:
                raise RuntimeError("provider error") from server.error


# Only the client and verifier below run in the disposable interpreters.
def request(path: str) -> str:
    port = json.loads(os.environ["CRASHMATRIX_VARIANT"])["port"]
    with closing(HTTPConnection("127.0.0.1", port, timeout=2)) as conn:
        conn.request(
            "POST" if path == "charge" else "GET",
            "/" + path,
            headers={"Idempotency-Key": "R17"},
        )
        with conn.getresponse() as response:
            if response.status != 200:
                raise RuntimeError(f"unexpected status {response.status}")
            return response.read().decode()


def run(state: Path) -> None:
    try:
        request("charge")
    except RemoteDisconnected:
        (state / "intent").write_text("R17 unknown")
        record("client", "RemoteDisconnected")
        checkpoint("pending")
    raise RuntimeError("expected disconnect and termination")


def recover(state: Path) -> None:
    record("client", (state / "intent").read_text())
    node = json.loads(os.environ["CRASHMATRIX_VARIANT"])["plan"]
    while node["choice"] in QUERIES:
        query = node["choice"]
        answer = request(query)
        record("read", query, answer)
        node = node["branches"][answer]
    action = node["choice"]
    if action == "retry":
        if request("charge") != "confirmed":
            raise RuntimeError("retry failed")
    elif action != "accept":
        raise ValueError("unknown recovery action")
    record("action", action)


def check(state: Path) -> list[Invariant]:
    return [Invariant("R17 credits", "1", request("audit"))]


def experiment(world: World, plan: Policy) -> Trial:
    with provider(world) as server:
        variant = json.dumps({"port": server.server_port, "plan": asdict(plan)})
        trial = execute(SCRIPT, [Fault("pending")], Config(variant=variant))
        if (
            trial.history[0].events[0].name != "RemoteDisconnected"
            or trial.history[1].events[0].name != "R17 unknown"
        ):
            raise RuntimeError("unexpected client observations before recovery")
        if server.posts != 1 + int(trial.history[-1].events[-1].name == "retry"):
            raise RuntimeError("unexpected POST count")
        return trial


def fixed(prefix: tuple[str, ...], action: str) -> Policy:
    result = Policy(action)
    for query in reversed(prefix):
        result = Policy(query, {"found": result, "missing": result})
    return result


def measure(
    world: str, prefix: tuple[str, ...], action: str
) -> tuple[Observation, int]:
    trial = experiment(WORLDS[world], fixed(prefix, action))
    replies = tuple(e.detail for e in trial.history[-1].events if e.kind == "read")
    return Observation(world, prefix, replies, action, not trial.signature), int(
        trial.checks[0].observed
    )


def study() -> dict[str, Any]:
    rows = []
    counts = []
    for size in range(4):
        for prefix in product(QUERIES, repeat=size):
            for world, action in product(WORLDS, ACTIONS):
                row, count = measure(world, prefix, action)
                rows.append(row)
                counts.append(count)
    results = []
    validated = []
    full_policy = None
    for horizon in range(4):
        for count in (2, 3, 4, 5):
            worlds = tuple(WORLDS)[:count]
            decision = solve(
                [r for r in rows if r.world in worlds],
                worlds=worlds,
                queries=QUERIES,
                actions=ACTIONS,
                horizon=horizon,
            )
            if horizon == 3 and worlds == tuple(WORLDS):
                full_policy = decision.policy
            results.append({"worlds": worlds, "horizon": horizon, **asdict(decision)})
            # Execute every synthesized policy at its first feasible bound.
            if decision.policy and decision.policy.depth == horizon:
                for world in worlds:
                    trial = experiment(WORLDS[world], decision.policy)
                    if trial.signature:
                        raise RuntimeError(f"synthesized policy failed in {world}")
                    validated.append(
                        {
                            "world": world,
                            "horizon": horizon,
                            "events": [asdict(e) for e in trial.history[-1].events],
                            "credits": int(trial.checks[0].observed),
                        }
                    )
            print(
                f"{count} worlds, {horizon} reads: {decision.policy or decision.conflict}"
            )
    # Withhold one extra read of lag from synthesis, then test generalization.
    if full_policy is None:
        raise RuntimeError("no policy available for holdout")
    holdout = World(committed=True, expired=True, misses=3)
    challenge = experiment(holdout, full_policy)
    print("Held-out provider:", challenge.checks[0])
    return {
        "source": digest(SCRIPT),
        "holdout": {
            "provider": asdict(holdout),
            "policy": asdict(full_policy),
            "events": [asdict(e) for e in challenge.history[-1].events],
            "credits": int(challenge.checks[0].observed),
        },
        "observations": [
            {**asdict(r), "credits": n} for r, n in zip(rows, counts, strict=True)
        ],
        "decisions": results,
        "executions": validated,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write(args.output, json.dumps(study(), indent=2) + "\n")
