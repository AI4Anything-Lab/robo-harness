"""Record the complete Stack release grid and choose one candidate before evaluation."""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
from typing import Any

from scripts.robo_stack100 import ROOT, _episode
from vibe.cli.robo._stack import HEIGHTS, STEPS, release_policy
from vibe.cli.robo.bench import _plan, _record
from vibe.cli.robo.commands import _trial
from vibe.cli.robo.orbit import _track
from vibe.hardware_sim._orbit import OrbitCapture

SEED = 2025
CONTROLS = {(30, 5): "axis", (24, 5): "gentle", (30, 3): "axis3"}


def choose(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Prefer a verified pass, then fewer cycles, more stability, higher target, shorter wait."""
    return min(
        (r for r in rows if r["status"] == "passed"),
        key=lambda r: (r["cycles"], -r["stable_cycles"], -r["mm"], r["steps"]),
    )


def save(path: Path, data: Any) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, separators=(",", ":"), allow_nan=False)
        stream.write("\n")


def _capture_one(
    path: Path, mm: int, steps: int, start: str
) -> tuple[str, dict[str, Any]]:
    source = release_policy(mm, steps)
    digest = sha256(source.encode()).hexdigest()
    orbit = OrbitCapture()
    result, report = _trial("stack", path, SEED, source, orbit_capture=orbit)
    if (
        result.cancelled
        or not result.clean
        or result.error
        or report is None
        or result.initial_observation_sha256 != start
    ):
        raise ValueError(f"Unconfirmed release run for {path.name}")
    if result.policy_sha256 != [digest] or not report["synced"]:
        raise ValueError(f"Unconfirmed policy or stream for {path.name}")
    if (
        report["scene"] != "stack"
        or report["seed"] != SEED
        or report["verification"] != result.verification
        or [p["hash"] for p in report["policies"]] != [digest]
        or [p["source"] for p in report["policies"]] != [source]
    ):
        raise ValueError(f"Unconfirmed release run for {path.name}")
    row = _episode(dict(seed=SEED, **_record(result, report)))
    track = _track(report, orbit)
    if track["actions"][-1]["end"] != row["cycles"]:
        raise ValueError(f"Cycle mismatch on {path.name}")
    save(path / "track.json", track)
    return digest, row


def capture(root: Path) -> None:
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    history = json.loads((ROOT / "docs/assets/stack100.json").read_bytes())
    suite = history["suites"]["stack100"]
    index = SEED - suite["first_seed"]
    start = suite["initial_observation_sha256"][index]
    plan = _plan("stack-release100", {"stack": release_policy(30, 5)}, False)
    grid = [(mm, steps) for mm in HEIGHTS for steps in STEPS]
    save(
        root / "plan.json",
        dict(
            seed=SEED,
            grid=grid,
            evaluation=plan["episodes"],
            rank=["cycles", "-stable_cycles", "-mm", "steps"],
        ),
    )
    rows = []
    for mm, steps in grid:
        key = f"{mm}-{steps}"
        digest, row = _capture_one(root / key, mm, steps, start)
        if name := CONTROLS.get((mm, steps)):
            control = suite["runs"][name]
            if digest != control["policy_sha256"] or row != control["results"][index]:
                raise ValueError(f"Published {name} control changed")
        rows.append(dict(mm=mm, steps=steps, policy_sha256=digest, **row))
        print(key, row["status"], row["stable_cycles"], row["cycles"], flush=True)
    selected = choose(rows)
    save(
        root / "grid.json",
        dict(
            version=1,
            seed=SEED,
            initial_observation_sha256=start,
            source=plan["source"],
            environment=plan["environment"],
            rows=rows,
            selected=[selected["mm"], selected["steps"]],
        ),
    )
    (root / "selected.py.txt").write_bytes(
        release_policy(selected["mm"], selected["steps"]).encode()
    )
    print("Selected", selected, flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory", type=Path, help="New directory for all 35 recordings"
    )
    capture(parser.parse_args().directory.absolute())


if __name__ == "__main__":
    main()
