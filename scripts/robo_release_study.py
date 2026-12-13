"""Validate all release recordings, the fixed selection and five complete evaluations."""

from __future__ import annotations

import argparse
import base64
from hashlib import sha256
import json
from pathlib import Path
from typing import Any

from scripts.robo_release import CONTROLS, SEED, choose, save
from scripts.robo_stack100 import (
    RECOVERY_FIRST,
    RECOVERY_SUITE,
    RELEASE_FIRST,
    RELEASE_SUITE,
    ROOT,
    SUITES,
    policy,
    read_run,
)
from vibe.cli.robo._stack import HEIGHTS, STEPS, release_policy

Json = dict[str, Any]
FPS = 20


def _validate_track(track: Json, row: Json) -> None:
    mm, steps = row["mm"], row["steps"]
    source = release_policy(mm, steps)
    digest = sha256(source.encode()).hexdigest()
    if (
        track["policies"] != [dict(source=source, hash=digest)]
        or row["policy_sha256"] != digest
        or track["error"] is not None
        or track["fps"] != FPS
        or track["actions"][-1]["end"] != row["cycles"]
    ):
        raise ValueError(f"Invalid recording for {mm}/{steps}")
    release, stable = track["details"]
    if (
        (release["name"], release["status"])
        != ("official_stack_released", row["released"])
        or (stable["name"], stable["status"], stable["cycles"])
        != ("stable_stack", row["stable"], row["stable_cycles"])
        or row["clean"] is not True
        or track["verification"] != row["status"]
        or row["status"] not in {"passed", "failed"}
    ):
        raise ValueError(f"Invalid verifier evidence for {mm}/{steps}")


def _grid(root: Path, history: Json) -> Json:
    grid = json.loads((root / "grid.json").read_bytes())
    rows = grid["rows"]
    selected = choose(rows)
    index = SEED - history["first_seed"]
    if (
        grid["seed"] != SEED
        or grid["initial_observation_sha256"]
        != history["initial_observation_sha256"][index]
        or grid["selected"] != [selected["mm"], selected["steps"]]
        or [(r["mm"], r["steps"]) for r in rows]
        != [(h, s) for h in HEIGHTS for s in STEPS]
    ):
        raise ValueError("Release grid, layout or selection changed")
    for row in rows:
        mm, steps = row["mm"], row["steps"]
        track = json.loads((root / f"{mm}-{steps}/track.json").read_bytes())
        _validate_track(track, row)
        if name := CONTROLS.get((mm, steps)):
            reference = history["runs"][name]
            if row != dict(
                mm=mm,
                steps=steps,
                policy_sha256=reference["policy_sha256"],
                **reference["results"][index],
            ):
                raise ValueError(f"Control differs from {name}")
        row["track_sha256"] = _track_digest(track)
    return grid


def _track_digest(track: Json) -> str:
    blob = json.dumps(track, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(blob.encode()).hexdigest()


def _evaluations(
    directory: Path, previous: Json, suite: str, names: tuple[str, ...], metadata: Json
) -> Json:
    previous_set = previous["suites"].get(suite)
    starts = previous_set["initial_observation_sha256"] if previous_set else []
    runs = {}
    for name in names:
        path = directory / f"{suite}-{name}/bench.json"
        run = read_run(path, suite, sha256(policy(name)).hexdigest())
        for key in ("source", "environment"):
            value = run.pop(key)
            if metadata.setdefault(key, value) != value:
                raise ValueError(f"Inconsistent {key} in {path}")
        observations = run.pop("starts")
        if (starts and observations != starts) or len(set(observations)) != len(
            observations
        ):
            raise ValueError(f"Unmatched observations in {path}")
        starts = observations
        runs[name] = run
    first = (
        previous_set["first_seed"]
        if previous_set
        else {RELEASE_SUITE: RELEASE_FIRST, RECOVERY_SUITE: RECOVERY_FIRST}[suite]
    )
    return dict(first_seed=first, initial_observation_sha256=starts, runs=runs)


def recovery(directory: Path) -> Json:
    previous = json.loads((ROOT / "docs/assets/stack-release.json").read_bytes())
    metadata: Json = {}
    suites = {
        key: _evaluations(directory, previous, key, ("trim",), metadata)
        for key in previous["suites"]
    }
    suites[RECOVERY_SUITE] = _evaluations(
        directory, previous, RECOVERY_SUITE, ("selected", "trim"), metadata
    )
    return dict(version=1, **metadata, suites=suites)


def study(directory: Path) -> Json:
    history = json.loads((ROOT / "docs/assets/stack100.json").read_bytes())
    grid = _grid(directory / "capture", history["suites"]["stack100"])
    selected = choose(grid["rows"])
    if sha256(policy("selected")).hexdigest() != selected["policy_sha256"]:
        raise ValueError("The selected file does not match the winning recipe")
    suites = {
        key: _evaluations(directory, history, key, ("selected",), grid)
        for key in SUITES
    }
    suites[RELEASE_SUITE] = _evaluations(
        directory, history, RELEASE_SUITE, ("axis", "gentle", "selected"), grid
    )
    row = suites["stack100"]["runs"]["selected"]["results"][
        SEED - SUITES["stack100"][0]
    ]
    if any(selected[k] != v for k, v in row.items()):
        raise ValueError("Selected policy failed to reproduce its tuning result")
    return dict(
        version=1,
        source=grid.pop("source"),
        environment=grid.pop("environment"),
        grid=grid,
        suites=suites,
    )


def _band(root: Path, axis: Json, rows: list[Json], prefix: int) -> Json:
    """Share only byte-identical pose prefixes and matching WebP frames."""
    common = base64.b64decode(axis["poses"])[:prefix]
    cameras = dict(axis["samples"])
    unique = {}
    longest = b""
    variants = {}
    for row in rows:
        track = json.loads(
            (root / f"{row['mm']}-{row['steps']}/track.json").read_bytes()
        )
        if _track_digest(track) != row["track_sha256"]:
            raise ValueError("Recording differs from the published study")
        poses = base64.b64decode(track.pop("poses"), validate=True)
        if not poses.startswith(common + longest):
            raise ValueError("Poses diverge before the end of the shorter recording")
        longest = poses[prefix:]
        samples = track.pop("samples")
        for index, frame in samples:
            if cameras.get(index) != frame and unique.setdefault(index, frame) != frame:
                raise ValueError("Conflicting camera samples at the same cycle")
        variants[row["steps"]] = dict(
            track=track, bytes=len(poses), frames=[i for i, _ in samples]
        )
    return dict(
        variants=variants, poses=base64.b64encode(longest).decode(), samples=unique
    )


def playback(root: Path, trial: Json, evidence: Json) -> Json:
    grid = evidence["grid"]
    axis, gentle = trial["tracks"]
    if (
        trial["initial"] != grid["initial_observation_sha256"]
        or trial["seed"] != grid["seed"]
    ):
        raise ValueError("Release layout differs from the paired replay")
    for name, control in (("30-5", axis), ("24-5", gentle)):
        if json.loads((root / name / "track.json").read_bytes()) != control:
            raise ValueError(
                f"Release recording {name} does not match the curated pair"
            )
    # The first six actions are identical up to and including the traverse.
    width = len(base64.b64decode(axis["poses"])) // (axis["actions"][-1]["end"] + 1)
    prefix = (axis["actions"][5]["end"] + 1) * width
    bands = {
        mm: _band(root, axis, [r for r in grid["rows"] if r["mm"] == mm], prefix)
        for mm in HEIGHTS
    }
    followup = json.loads((ROOT / "docs/assets/stack-recovery.json").read_bytes())
    scores: Json = {}
    for source in (evidence, followup):
        for name, suite in source["suites"].items():
            group = scores.setdefault(
                name, dict(first_seed=suite["first_seed"], runs={})
            )
            for key, run in suite["runs"].items():
                group["runs"][key] = dict(
                    counts=run["counts"],
                    results=[
                        {k: row[k] for k in ("status", "stable_cycles", "cycles")}
                        for row in run["results"]
                    ],
                )
    return dict(
        seed=grid["seed"],
        selected=grid["selected"],
        bands=bands,
        prefix=prefix,
        scores=scores,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--recovery", action="store_true", help="Validate the five outlier-filter runs"
    )
    args = parser.parse_args()
    save(
        args.output,
        recovery(args.directory) if args.recovery else study(args.directory),
    )


if __name__ == "__main__":
    main()
