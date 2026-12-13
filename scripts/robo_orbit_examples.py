"""Rebuild the published Stack lab from local simulations. No model calls."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from scripts.robo_release import SEED as RELEASE_SEED, capture as record_grid
from scripts.robo_release_study import playback
from vibe import VIBE_ROOT
from vibe.cli.robo.commands import _trial, _verdict
from vibe.cli.robo.orbit import build_case, write_orbit
from vibe.hardware_sim._orbit import OrbitCapture
from vibe.hardware_sim.demo import initial_observation_digest

CASES = (
    (1203, None, "rgbd", "improvement"),
    (1204, "rgbd", "axis", "inconclusive"),
    (1217, "clearance", "axis", "inconclusive"),
    (1225, "clearance", "axis", "improvement"),
    (RELEASE_SEED, "axis", "gentle", "improvement"),
    (2297, "selected", "trim", "improvement"),
)


def _source(name: str | None) -> str | None:
    if name is None:
        return None
    return (
        (VIBE_ROOT.parent / "examples" / "robo" / f"stack-{name}.py.txt")
        .read_bytes()
        .decode()
    )


def capture(
    base: Path, seed: int, reference: str | None, candidate: str, expected: str
) -> tuple[dict[str, Any], Any]:
    a, b = OrbitCapture(), OrbitCapture()
    left, ra = _trial(
        "stack", base / "baseline", seed, _source(reference), orbit_capture=a
    )
    if left.cancelled or not left.clean or ra is None:
        raise ValueError(f"Incomplete baseline on seed {seed}")
    right, rb = _trial(
        "stack", base / "candidate", seed, _source(candidate), orbit_capture=b
    )
    if right.cancelled or not right.clean or rb is None:
        raise ValueError(f"Incomplete candidate on seed {seed}")
    matched = bool(
        left.initial_observation_sha256
        and left.initial_observation_sha256 == right.initial_observation_sha256
    )
    verdict = _verdict(left, right, matched=matched)
    if verdict != expected:
        raise ValueError(f"Review changed outcome on seed {seed} ({verdict})")
    pair = dict(
        seed=seed,
        baseline={**asdict(left), "clean": left.clean},
        candidate={**asdict(right), "clean": right.clean},
        same_observation=matched,
        verdict=verdict,
    )
    case = build_case(pair, (ra, rb), (a, b))
    case["files"] = [reference, candidate]
    if candidate == "trim":
        case["cloud"] = top_band(base / "baseline", case["initial"])
        if case["cloud"] != top_band(base / "candidate", case["initial"]):
            raise ValueError("The observed red top bands do not match")
    print(seed, verdict, flush=True)
    return case, a.model


def top_band(root: Path, start: str) -> list[list[float]]:
    """Select the top band from the policy's first recorded observation."""
    (path,) = (root / "policies").glob("*.steps.jsonl")
    with path.open(encoding="utf-8") as stream:
        step = json.loads(next(stream))
    snapshot = step["output"]["state"]
    if step["name"] != "observe" or initial_observation_digest(snapshot) != start:
        raise ValueError("The first policy observation differs from the paired layout")
    cloud = snapshot["perception"]
    top = max(p[2] for p in cloud["points"])
    return [p for p in cloud["points"] if top - 0.003 <= p[2] <= top]


def verify_release(
    cases: list[dict[str, Any]], benchmark: dict[str, Any]
) -> dict[str, Any]:
    # A curated page links the 2025 replay to the published same-seed rows.
    suite = benchmark["suites"]["stack100"]
    trial = next(case for case in cases if case["seed"] == RELEASE_SEED)
    index = trial["seed"] - suite["first_seed"]
    if suite["initial_observation_sha256"][index] != trial["initial"]:
        raise ValueError("Replay layout does not match the published study")
    for key, track in zip(trial["files"], trial["tracks"], strict=True):
        run = suite["runs"][key]
        row = run["results"][index]
        stable = next(d for d in track["details"] if d["name"] == "stable_stack")
        if (
            run["policy_sha256"] != track["policies"][0]["hash"]
            or row["status"] != track["verification"]
            or row["cycles"] != track["actions"][-1]["end"]
            or row["stable_cycles"] != stable["cycles"]
        ):
            raise ValueError(f"Replay differs from the study for {key}")
    return trial


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New output directory")
    parser.add_argument(
        "--grid", type=Path, help="Reuse a reviewed 35-run release capture"
    )
    args = parser.parse_args()
    root = args.output.absolute()
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    cases = []
    model = None
    with TemporaryDirectory() as scratch:
        for spec in CASES:
            case, model = capture(Path(scratch) / str(spec[0]), *spec)
            cases.append(case)
        if model is None or not cases:
            raise ValueError("No complete Stack scene to publish")
        benchmark = json.loads(
            (
                Path(__file__).resolve().parents[1] / "docs/assets/stack100.json"
            ).read_bytes()
        )
        trial = verify_release(cases, benchmark)
        evidence = json.loads(
            (VIBE_ROOT.parent / "docs/assets/stack-release.json").read_bytes()
        )
        grid = args.grid or Path(scratch) / "capture"
        if not args.grid:
            record_grid(grid)
        sweep = playback(grid, trial, evidence)
        write_orbit(
            root / "robo-lab.html", model, cases, benchmark=benchmark, sweep=sweep
        )
    with ZipFile(root / "robo-lab.zip", "x") as archive:
        archive.writestr(
            ZipInfo("robo-lab.html"),
            (root / "robo-lab.html").read_bytes(),
            compress_type=ZIP_DEFLATED,
            compresslevel=9,
        )


if __name__ == "__main__":
    main()
