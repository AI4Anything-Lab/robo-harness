"""Local comparison index. Links are relative so the entire run can be moved."""

from __future__ import annotations

from html import escape
import json
from pathlib import Path
from typing import Any


def _cell(root: Path, seed: int, side: str, result: dict[str, Any] | None) -> str:
    if not result:
        return '<div class="side">Not run</div>'
    status = result["error"] or result["verification"]
    detail = []
    if result["error_line"]:
        detail.append(f"line {result['error_line']}")
    detail.append(f"{result['actions']} actions")
    if result["cycles"] is not None:
        detail.append(f"{result['cycles']} cycles")
    if result["cleanup_error"] or not all(
        result[k] for k in ("stop_ack", "released", "disarmed", "closed")
    ):
        detail.append("check cleanup")
    label = escape(status.replace("_", " "))
    report = f"{seed}/{side}/report.html"
    if (root / report).is_file():
        label = f'<a href="{report}">{label} ↗</a>'
    return f'<div class="side"><span>{side}</span><b>{label}</b><small>{" · ".join(detail)}</small></div>'


def _row(root: Path, pair: dict[str, Any]) -> str:
    seed = int(pair["seed"])
    verdict = escape(pair["verdict"])
    matched = "Matched" if pair["same_observation"] else "Unconfirmed"
    return (
        f"<section><div><b>#{seed}</b><small>{matched} start</small></div>"
        + _cell(root, seed, "baseline", pair["baseline"])
        + _cell(root, seed, "candidate", pair["candidate"])
        + f'<div><strong class="{verdict}">{verdict.replace("_", " ")}</strong></div></section>'
    )


def write_comparison(root: Path, data: dict[str, Any]) -> None:
    """Checkpoint after every pair, including an interrupted baseline."""
    temporary = root / "comparison.json.tmp"
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    temporary.replace(root / "comparison.json")
    rows = "".join(_row(root, pair) for pair in data["pairs"])
    counts = "".join(
        f"<div><b>{data['counts'].get(key, 0)}</b> {key.replace('_', ' ')}</div>"
        for key in (
            "both_passed",
            "improvement",
            "regression",
            "both_failed",
            "inconclusive",
        )
    )
    scene = escape(data["scene"].title())
    total = len(data["seeds"])
    seen = len(data["pairs"])
    page = f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>Robo · {scene} comparison</title>
<style>
*{{box-sizing:border-box}}
body{{max-width:1080px;margin:auto;padding:4vw 22px;font:15px/1.5 system-ui;color:#18292c;background:#f5f6f2}}
header,section,.totals{{display:flex;justify-content:space-between;align-items:center;gap:14px}}
header{{border-bottom:1px solid #d7dedc;padding-bottom:16px}}header b{{font-size:24px;letter-spacing:-1px}}
h1{{margin:32px 0 0;font-size:clamp(30px,5vw,50px);line-height:1.13;letter-spacing:-1.8px}}
p,small{{color:#536567}}small,.side span{{display:block}}.side span,header span{{font:11px monospace;text-transform:uppercase;letter-spacing:1px}}
a{{color:#155f55;text-underline-offset:4px}}.totals{{background:#18292c;color:#e0e9e9;flex-wrap:wrap;padding:20px;border-radius:12px;margin:24px 0;font-size:13px}}
.totals b{{font:22px monospace;margin-right:3px;color:#fff}}
section{{display:grid;grid-template-columns:1fr 1.4fr 1.4fr 1fr;background:white;margin:9px 0;border:1px solid #d7dedc;border-radius:10px;padding:17px}}
.side b{{display:block;margin:3px 0}}strong{{background:#f9eee1;color:#874812;padding:6px 9px;border-radius:5px;font:13px monospace}}
.both_passed,.improvement{{color:#116447;background:#d9f3e5}}.regression,.both_failed{{background:#ffe3dc;color:#9b2c18}}
@media(max-width:690px){{section{{grid-template-columns:1fr 1fr;font-size:14px}}section div:last-child{{grid-column:2;grid-row:1;text-align:right}}.totals{{justify-content:flex-start}}}}
</style>
<header><b>Robo</b><span>Policy comparison</span></header>
<h1>{scene} · {seen} of {total} seeds</h1>
<p>Saved policy vs. local candidate · Panda / RGB-D · 0 model calls</p>
<div class="totals">{counts}</div>
{rows}
<p>Select an outcome to inspect the recording, code and cleanup. A matched start uses the initial RGB-D, calibration, joint and gripper readings. Missing checks, errors or uncertain cleanup make a pair inconclusive.</p>
<p>Keep this folder together. Linked reports contain camera frames and source code.</p></html>
"""
    temporary = root / "comparison.html.tmp"
    temporary.write_text(page, encoding="utf-8")
    temporary.replace(root / "comparison.html")
