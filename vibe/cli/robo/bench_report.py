"""Portable views over a benchmark checkpoint."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from vibe.cli.robo.comparison import checkpoint


def sample_frames(frames: list[list[Any]]) -> list[str]:
    """Keep a small contact sheet separate from the machine-readable results."""
    size = min(9, len(frames))
    return [
        frames[round(i * (len(frames) - 1) / max(1, size - 1))][1] for i in range(size)
    ]


def _junit(data: dict[str, Any]) -> str:
    counts = data["counts"]
    suite = ET.Element(
        "testsuite",
        name=f"robo.{data['suite']}",
        tests=str(data["planned"]),
        failures=str(counts["failed"]),
        skipped=str(counts["not_run"]),
        errors=str(
            sum(
                counts[k]
                for k in ("cancelled", "cleanup_failed", "error", "unverified")
            )
        ),
        time=f"{sum(row.get('seconds', 0) for row in data['episodes']):.3f}",
    )
    for row in data["episodes"]:
        case = ET.SubElement(
            suite,
            "testcase",
            classname=f"robo.{row['scene']}",
            name=row["id"],
            time=str(row.get("seconds", 0)),
        )
        status = row["status"]
        if status == "not_run":
            ET.SubElement(case, "skipped", message="Not run")
        elif status == "failed":
            ET.SubElement(case, "failure", message=f"{row['criterion']} failed")
        elif status != "passed":
            ET.SubElement(
                case, "error", type=status, message=row.get("error") or status
            )
    return ET.tostring(suite, encoding="unicode", xml_declaration=True) + "\n"


def _markdown(data: dict[str, Any]) -> str:
    lines = [
        f"## Robo {data['suite']} · {data['counts']['passed']} / {data['planned']} passed",
        "",
        f"`{data['source']}` · RGB-D · H1 off · 0 model calls",
        "",
        " · ".join(
            f"{name} {scene['passed']}/{scene['planned']}"
            for name, scene in data["scenes"].items()
        ),
        "",
        " · ".join(
            f"{name} {version or 'unknown'}"
            for name, version in data["environment"]["packages"].items()
        ),
        "",
        f"Plan SHA-256 `{data['plan_sha256']}`",
        "",
        "| Scene | Seed | Outcome | Independent check | Targets reached | Actions | Cycles | Cleanup |",
        "| --- | ---: | --- | --- | ---: | ---: | ---: | --- |",
    ]
    for row in data["episodes"]:
        cleanup = (
            "n/a" if "clean" not in row else "ok" if row["clean"] else "unconfirmed"
        )
        cycles = row.get("cycles")
        motion = row.get("motion")
        targets = f"{motion['reached']}/{motion['targets']}" if motion else "-"
        lines.append(
            f"| {row['scene']} | {row['seed']} | {row['status']} | {row.get('verification', '-')} | "
            f"{targets} | {row.get('actions', '-')} | {cycles if cycles is not None else '-'} | {cleanup} |"
        )
    command = f"uv run --no-sync robo bench {data['suite']}"
    lines.extend(["", "### Reproduce", ""])
    for name, policy in data["policies"].items():
        if policy["origin"] == "local":
            command += f" --policy {name}={name}.py"
        lines.append(
            f"- {name} ({policy['origin']}) · "
            + ", ".join(f"`{digest}`" for digest in policy["sha256"])
        )
    if not data["video"]:
        command += " --no-video"
    if any(p["origin"] == "local" for p in data["policies"].values()):
        lines.extend([
            "",
            "Use reviewed local policies matching the hashes above under the example names.",
        ])
    lines.extend(["", "```sh", command, "```", ""])
    return "\n".join(lines)


def write_outputs(root: Path, data: dict[str, Any], previews: dict[str, Any]) -> None:
    checkpoint(root / "junit.xml", _junit(data))
    checkpoint(root / "bench.md", _markdown(data))
    template = Path(__file__).with_name("bench.html").read_text(encoding="utf-8")
    payload = json.dumps(
        dict(**data, previews=previews), separators=(",", ":"), allow_nan=False
    )
    checkpoint(
        root / "bench.html",
        template.replace("<!--ROBODATA-->", payload.replace("<", "\\u003c")),
    )
