from __future__ import annotations

import hashlib
import json
from pathlib import Path
from zipfile import ZipFile


def test_published_replay_matches_the_player_and_reviewed_sources() -> None:
    repo = Path(__file__).resolve().parents[3]
    assets = repo / "docs/assets"
    with ZipFile(assets / "stack-1203.zip") as archive:
        assert archive.namelist() == ["stack-1203.html"]
        html = archive.read("stack-1203.html").decode()
    template = (repo / "vibe/cli/robo/replay.html").read_text()
    before, after = template.split("<!--ROBODATA-->")
    assert html.startswith(before) and html.endswith(after)
    assert "/Users/" not in html and "file:///" not in html
    data = json.loads(html[len(before) : -len(after)])
    evidence = json.loads((assets / "stack-comparison.json").read_text())
    recorded = next(p for p in evidence["pairs"] if p["seed"] == 1203)
    assert data["verdict"] == recorded["verdict"] == "improvement"
    for name, expected in [
        ("baseline", evidence["baseline_sha256"]),
        ("candidate", [evidence["candidate_sha256"]]),
    ]:
        track = data[name]
        assert track["scene"] == "stack" and track["seed"] == recorded["seed"]
        assert track["verification"] == recorded[name]["verification"]
        stable = next(c for c in track["details"] if c["name"] == "stable_stack")
        assert stable["cycles"] >= 20 if name == "candidate" else stable["cycles"] == 0
        assert track["synced"] and track["frames"]
        assert track["actions"][-1]["end"] == recorded[name]["cycles"]
        assert [
            hashlib.sha256(p["source"].encode()).hexdigest() for p in track["policies"]
        ] == expected
        assert [p["hash"] for p in track["policies"]] == expected
