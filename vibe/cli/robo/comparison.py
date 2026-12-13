"""Local comparison index. Links are relative so the entire run can be moved."""

from __future__ import annotations

from html import escape
import json
from pathlib import Path
from typing import Any


def _outcome(result: dict[str, Any] | None) -> str:
    if not result:
        return "Not run"
    if result["cancelled"]:
        return "cancelled"
    return result["error"] or result["verification"]


def print_pair(pair: dict[str, Any]) -> None:
    a, b = pair["baseline"], pair["candidate"]
    left = a["cycles"] if a["cycles"] is not None else "-"
    right = b["cycles"] if b and b["cycles"] is not None else "-"
    print(
        f"  {pair['seed']:6}   {_outcome(a):14} →  {_outcome(b):14} {pair['verdict']}"
        f"   ·   cycles {left} → {right}",
        flush=True,
    )


def _stationary(report: dict[str, Any], result: dict[str, Any]) -> bool:
    # Initial and stop frames only. Never infer an idle arm from missing receipts.
    if result.get("error") or result.get("verification") not in {"passed", "failed"}:
        return False
    if (
        result.get("actions") != 0
        or result.get("cycles") != 0
        or not report.get("policies")
    ):
        return False
    return (
        report.get("scene") == "stack"
        and report.get("actions") == []
        and (report.get("count"), [frame[0] for frame in report.get("frames", [])])
        == (2, [0, 1])
    )


def replay_ready(
    pair: dict[str, Any],
    left: dict[str, Any],
    right: dict[str, Any],
    *,
    allow_still: bool = False,
) -> bool:
    if not pair["same_observation"]:
        return False
    for report, side in ((left, "baseline"), (right, "candidate")):
        result = pair[side]
        if not report["synced"] and not (allow_still and _stationary(report, result)):
            return False
        if not result["clean"] or result["cancelled"]:
            return False
        if (
            report.get("seed") != pair["seed"]
            or report.get("scene") != result["scene"]
            or [p["hash"] for p in report["policies"]] != result["policy_sha256"]
            or (
                not result["error"] and report["verification"] != result["verification"]
            )
        ):
            return False
    return True


def write_replay(
    path: Path, pair: dict[str, Any], left: dict[str, Any], right: dict[str, Any]
) -> None:
    from vibe.cli.robo.report import write_page

    if not replay_ready(pair, left, right):
        return
    write_page(
        path / "replay.html",
        "replay.html",
        dict(baseline=left, candidate=right, verdict=pair["verdict"]),
    )


def _cell(root: Path, seed: int, side: str, result: dict[str, Any] | None) -> str:
    if not result:
        return '<div class="side">Not run</div>'
    status = _outcome(result)
    detail = []
    if result["error_line"]:
        detail.append(f"line {result['error_line']}")
    detail.append(f"{result['actions']} actions")
    if result["cycles"] is not None:
        detail.append(f"{result['cycles']} cycles")
    if not result["clean"]:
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
    replay = f"{seed}/replay.html"
    link = (
        f'<a class="replay" href="{replay}">Replay pair ↗</a>'
        if (root / replay).is_file()
        else ""
    )
    if (root / str(seed) / "orbit.html").is_file():
        link += f'<a class="replay" href="{seed}/orbit.html">3D view ↗</a>'
    return (
        f"<section><div><b>#{seed}</b><small>{matched} start</small></div>"
        + _cell(root, seed, "baseline", pair["baseline"])
        + _cell(root, seed, "candidate", pair["candidate"])
        + f'<div><strong class="{verdict}">{verdict.replace("_", " ")}</strong>{link}</div></section>'
    )


def _markdown(data: dict[str, Any], custom: bool) -> str:
    """Keep paths, policy text, device identifiers and frames out of PRs."""
    pairs, seeds = data["pairs"], data["seeds"]
    baseline = pairs[0]["baseline"]
    flags = ("--baseline baseline.py " if custom else "") + "--candidate candidate.py"
    reference = "baseline.py" if custom else "archived"
    candidate = "candidate.py"
    instruction = "Use the reviewed policy files under the example names below. Check SHA-256 before running."
    if release := data.get("release"):
        reference = "Axis"
        candidate = f"{release['mm']} mm, {release['steps']} steps"
        flags = (
            f"--release-mm {release['mm']} --settle-steps {release['steps']} --orbit"
        )
        instruction = "Run from the Robo source checkout with uv installed. Check the policy hashes below."
    lines = [
        f"## Robo / {data['scene']} / {len(pairs)} of {len(seeds)} pairs recorded",
        "",
        f"`{data['source']}` · Panda · RGB-D · H1 off · 0 model calls",
        "",
        "| Seed | Start matched | Baseline | Candidate | Cleanup (A / B) | Verdict |",
        "| ---: | --- | --- | --- | --- | --- |",
    ]
    for pair in pairs:
        a, b = pair["baseline"], pair["candidate"]
        match = "yes" if pair["same_observation"] else "unconfirmed"
        cleanup = " / ".join(
            "n/a" if side is None else "ok" if side["clean"] else "unconfirmed"
            for side in (a, b)
        )
        lines.append(
            f"| {pair['seed']} | {match} | {_outcome(a)} | {_outcome(b)} | {cleanup} | {pair['verdict']} |"
        )
    lines.extend([
        "",
        "Only matched, verified pairs with confirmed cleanup count toward comparisons.",
        "",
        "### Reproduce",
        "",
        instruction,
        "",
        "```sh",
        f"./robo compare {data['scene']} --seeds {' '.join(map(str, seeds))} {flags}",
        "```",
        "",
        *[
            f"- Baseline {i} (`{reference}`) · `{digest}`"
            for i, digest in enumerate(baseline["policy_sha256"], 1)
        ],
        f"- Candidate (`{candidate}`) · `{data['candidate_sha256']}`",
    ])
    return "\n".join(lines) + "\n"


def checkpoint(output: Path, text: str) -> None:
    temporary = output.with_suffix(output.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(output)


def write_comparison(root: Path, data: dict[str, Any]) -> None:
    """Checkpoint after every pair, including an interrupted baseline."""
    checkpoint(root / "comparison.json", json.dumps(data, indent=2) + "\n")
    custom = data["pairs"][0]["baseline"]["mode"] == "custom"
    checkpoint(root / "comparison.md", _markdown(data, custom))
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
    description = (
        "Custom baseline" if custom else "Saved policy"
    ) + " vs. local candidate"
    if release := data.get("release"):
        description = (
            f"Axis (30 mm, 5 steps) vs. {release['mm']} mm, {release['steps']} steps"
        )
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
.replay{{display:block;margin-top:10px;font-size:14px;font-weight:650}}
.side b{{display:block;margin:3px 0}}strong{{background:#f9eee1;color:#874812;padding:6px 9px;border-radius:5px;font:13px monospace}}
.both_passed,.improvement{{color:#116447;background:#d9f3e5}}.regression,.both_failed{{background:#ffe3dc;color:#9b2c18}}
@media(max-width:690px){{section{{grid-template-columns:1fr 1fr;font-size:14px}}section div:last-child{{grid-column:2;grid-row:1;text-align:right}}.totals{{justify-content:flex-start}}}}
</style>
<header><b>Robo</b><span>Policy comparison</span></header>
<h1>{scene} · {seen} of {total} seeds</h1>
<p>{escape(description)} · Panda / RGB-D · 0 model calls · <a download href="comparison.md">PR summary ↓</a></p>
<div class="totals">{counts}</div>
{rows}
<p>Select an outcome to inspect the recording, code and cleanup. A matched start uses the initial RGB-D, calibration, joint and gripper readings. Missing checks, errors or uncertain cleanup make a pair inconclusive.</p>
<p>Keep this folder together. Linked reports contain camera frames and source code.</p></html>
"""
    checkpoint(root / "comparison.html", page)
