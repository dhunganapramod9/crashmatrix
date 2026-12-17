"""Offline, script-free evidence viewer."""

import shlex
from html import escape
from pathlib import Path

from .model import Failure, Fault

HEADER = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>CrashMatrix · Failure trace</title>
<style>
*{box-sizing:border-box}body{margin:auto;max-width:900px;padding:5vh 5vw 10vh;background:#101318;color:#eef2fa;font:16px/1.6 system-ui;overflow-wrap:anywhere}
small,code,b{font:600 14px/1.6 ui-monospace,monospace;color:#9bd9fb}
h1{font-size:clamp(30px,5vw,48px);letter-spacing:-.04em;margin:18px 0;line-height:1.15}
h2{font-size:19px;margin-top:32px}p{color:#b9c4d6}
article,details{margin:12px 0;border:1px solid #354052;border-radius:10px;background:#181e27;padding:16px}
summary{cursor:pointer;font-weight:650}summary:hover,summary:focus{color:#9bd9fb}
em{font-style:normal;color:#ffab98}strong{color:#80e2ba}
ol{padding-left:24px;border-left:2px solid #455369;margin-left:6px}
li{padding:5px 0}li::marker{color:#839cbd}b{display:inline-block;min-width:110px}
footer{margin-top:32px;border-top:1px solid #354052;padding-top:12px}
</style></head><body><small>CRASHMATRIX &nbsp; / &nbsp; FAILURE TRACE</small>"""


def sequence(faults: list[Fault]) -> str:
    return (
        " → ".join(f"{escape(f.name)} #{f.occurrence}" for f in faults)
        or "No injected crashes"
    )


def render(failure: Failure, path: Path) -> str:
    trial = failure.trial
    violation = next(c for c in trial.checks if c.failed)
    parts = [
        HEADER,
        f"<h1>{escape(violation.name)}</h1>",
        f"<p>{escape(failure.scenario)} · Seed {failure.config.seed} · {len(trial.faults)} crashes · {failure.signature[:12]}</p>",
        f"<article>Expected <strong>{escape(violation.expected)}</strong> &nbsp; Observed <em>{escape(violation.observed)}</em></article>",
        "<h2>Fault schedule</h2>",
    ]
    if failure.reduction:
        r = failure.reduction
        status = "Single-deletion minimal" if r.one_minimal else "Budget limited"
        parts.append(
            f"<p>Original ({len(r.original)}) · {sequence(r.original)}</p><strong>{status} · {r.executions} executions</strong>"
        )
    parts.append(
        f"<p>Recorded ({len(trial.faults)}) · {sequence(trial.faults)}</p><h2>Execution timeline</h2>"
    )
    for i, a in enumerate(trial.history):
        phase = "Restart" if i else "Start"
        exit_label = "<em>SIGKILL</em>" if a.killed else "<strong>Completed</strong>"
        parts.append(
            f"<details open><summary>{phase} · Worker {i} &nbsp; {a.elapsed_ms:.1f} ms · {exit_label}</summary><ol>"
        )
        for event in a.events:
            parts.append(
                f"<li><b>{escape(event.kind)}</b> {escape(event.name)} {escape(event.detail)}</li>"
            )
        parts.append(f"</ol>{exit_label}</details>")
    parts.append("<h2>Final verification</h2>")
    for c in trial.checks:
        status = "<em>FAIL</em>" if c.failed else "<strong>PASS</strong>"
        parts.append(f"<article>{status} · {escape(str(c))}</article>")
    parts.append(
        f"<footer>Replay from the scenario directory<article><code>crashmatrix replay -- {escape(shlex.quote(str(path)))}</code></article>Worker times include startup. State and commits are scenario observations.</footer></body></html>"
    )
    return "".join(parts)
