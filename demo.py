"""Generate a self-contained report from fresh runs of the refund example."""

import os
from html import escape
from pathlib import Path
from unittest.mock import patch

from crashmatrix import sweep

POLICIES = {
    "late": "Record after payment",
    "early": "Record before payment",
    "payload": "Key by payment details",
    "intent": "Key by request ID",
}

HEADER = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CrashMatrix / Refund experiment</title>
<style>
body{margin:6vh auto;padding:0 5vw;max-width:990px;background:#10161e;color:#ecf2ff;
font:16px/1.55 system-ui}small,code,b{font: bold 13px monospace;letter-spacing:.06em}
small{color:#71dfc3}h1{font-size:clamp(32px,5vw,60px);letter-spacing:-.05em;line-height:1.06}
p{color:#bdcadb;max-width:68ch}section{padding:16px 0;border-top:1px solid #364250}
h2{font-size:18px;margin:0 0 12px}h2 span{float:right;color:#b8c7db;font:14px monospace}
summary{cursor:pointer;list-style:none;display:grid;grid-template-columns:repeat(11,1fr);gap:4px}
b{text-align:center;padding:12px 0;border-radius:4px;background:#16453f;color:#8df5dc}
.fail{background:#672e25;color:#ffbaa0}.skip{background:#202b38;color:#8495ab}
details details{margin:10px 0;padding:10px;background:#1b2634}
details details summary{display:block}summary:hover{filter:brightness(1.25)}
code{color:#9edaf6;line-height:2}em{color:#ffbaa0;font-style:normal}
</style><body><small>CRASHMATRIX &nbsp; / &nbsp; EXPERIMENT 01</small>
<h1>Two $5 refunds.<br>What survives a crash?</h1>
<p>Each policy gets a clean control (C), then one worker kill per checkpoint.
01–05 cover request A, 06–10 cover B. Both must settle exactly once.</p>
<p>Green cells passed. <em>× marks a violation.</em> A dash means the control failed
and the trial was skipped. Expand a row to inspect the traces.</p>"""


def report() -> str:
    parts = [HEADER]
    for policy, name in POLICIES.items():
        with patch.dict(os.environ, POLICY=policy):
            rows = sweep(Path(__file__).with_name("refunds.py"))
        failures = sum(bool(r["errors"]) for r in rows)
        count = len(rows[0]["trace"]) + 1
        parts.append(
            f"<section><h2><span>{failures} / {len(rows)} failed</span>{name}</h2><details><summary>"
        )
        for i in range(count):
            label = f"{i:02}" if i else "C"
            if i >= len(rows):
                parts.append('<b class="skip">–</b>')
            elif rows[i]["errors"]:
                parts.append(f'<b class="fail">{label}×</b>')
            else:
                parts.append(f"<b>{label}</b>")
        parts.append("</summary>")
        for i, row in enumerate(rows):
            label = escape(row["trace"][-1]) if i else "Control"
            result = escape(" / ".join(row["errors"])) or "Pass"
            if row["errors"]:
                result = f"<em>{result}</em>"
            parts.append(f"<details><summary>{i:02} · {label} — {result}</summary>")
            parts.append("<code>" + escape(" → ".join(row["trace"])) + "</code>")
            if i:
                parts.append(
                    "<p><em>SIGKILL</em> → restart</p><code>"
                    + escape(" → ".join(row["recovery"]) or "No pending work")
                    + "</code>"
                )
            parts.append("</details>")
        parts.append("</details></section>")
    return (
        "".join(parts)
        + "<p>Local SQLite simulation · one crash per trial · no network calls</p></body></html>"
    )


if __name__ == "__main__":
    print(report())
