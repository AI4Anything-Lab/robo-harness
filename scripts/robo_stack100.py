"""Build the Stack100 policy variants and compact, shareable benchmark evidence."""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SUITES = {
    "stack100": (2000, ("rgbd", "axis3", "rgbd5", "axis", "gentle")),
    "stack-next100": (2100, ("axis", "gentle")),
}
RELEASE_SUITE = "stack-release100"
RELEASE_FIRST = 2200
RECOVERY_SUITE = "stack-recovery100"
RECOVERY_FIRST = 2300
SIZE = 100
STABLE = 20
CLEAN = dict(stop_ack=True, disarmed=True, released=True, closed=True, error=None)


def _digest(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def policy(name: str) -> bytes:
    original = {"axis3": "axis", "rgbd5": "rgbd"}.get(name, name)
    source = (ROOT / f"examples/robo/stack-{original}.py.txt").read_bytes()
    if original == name:
        return source
    before, after = (b"5", b"3") if name == "axis3" else (b"3", b"5")
    source = source.replace(
        b"        # Let the arm settle for two extra cycles after release.\n", b""
    )
    end = b"settle_steps=" + before + b")\n"
    if not source.endswith(end):
        raise ValueError(f"Review the final move in {original}")
    return source.removesuffix(end) + b"settle_steps=" + after + b")\n"


def _episode(row: dict[str, Any]) -> dict[str, Any]:
    if (
        row["clean"] is not True
        or row["cleanup"] != CLEAN
        or row["report"] is not True
        or not re.fullmatch("[0-9a-f]{64}", row["initial_observation_sha256"])
    ):
        raise ValueError(f"Incomplete evidence on seed {row['seed']}")
    outcome = row["status"]
    motion = row["motion"] or {}
    if outcome == "error":
        if (
            row["verification"] != "not_verified"
            or row["error"] != "action_failed"
            or motion.get("reason") != "step_limit"
            or row["checks"]
        ):
            raise ValueError(f"Review error on seed {row['seed']}")
    elif (
        outcome not in {"passed", "failed"}
        or outcome != row["verification"]
        or row["error"] is not None
        or not isinstance(row["cycles"], int)
        or [item["name"] for item in row["checks"]]
        != ["official_stack_released", "stable_stack"]
    ):
        raise ValueError(f"Invalid verdict on seed {row['seed']}")
    checks = {item["name"]: item for item in row["checks"]}
    release = checks.get("official_stack_released", {}).get("status")
    stable = checks.get("stable_stack", {})
    if outcome != "error":
        if release not in {"passed", "failed"} or stable["status"] not in {
            "passed",
            "failed",
        }:
            raise ValueError(f"Unknown checks on seed {row['seed']}")
        if (
            (outcome == "passed") != (release == stable["status"] == "passed")
            or not isinstance(stable["cycles"], int)
            or (stable["status"] == "passed" and stable["cycles"] < STABLE)
        ):
            raise ValueError(f"Contradictory checks on seed {row['seed']}")
    return dict(
        status=outcome,
        released=release,
        stable=stable.get("status"),
        stable_cycles=stable.get("cycles"),
        cycles=row["cycles"],
        clean=True,
        error=row["error"],
        reason=motion.get("reason"),
        error_mm=motion.get("error_mm"),
    )


def read_run(path: Path, suite: str, sha: str | None = None) -> dict[str, Any]:
    data = json.loads(path.read_bytes())
    if suite == RECOVERY_SUITE:
        first = RECOVERY_FIRST
    elif suite == RELEASE_SUITE:
        first = RELEASE_FIRST
    else:
        first = SUITES[suite][0]
    hashes = data["policies"]["stack"]["sha256"]
    if len(hashes) != 1 or not re.fullmatch("[0-9a-f]{64}", hashes[0]):
        raise ValueError("Expected one reviewed local policy")
    episodes = [
        dict(scene="stack", seed=seed, criterion="stack_objects")
        for seed in range(first, first + SIZE)
    ]
    plan = dict(
        schema_version=1,
        suite=suite,
        policies={"stack": {"origin": "local", "sha256": hashes}},
        episodes=episodes,
        observation="rgbd",
        geometry_library="off",
        model_calls=0,
    )
    if sha is not None and sha != hashes[0]:
        raise ValueError(f"Policy hash mismatch in {path}")
    if (
        data["plan_sha256"] != _digest(json.dumps(plan, sort_keys=True).encode())
        or any(data[k] != v for k, v in plan.items() if k != "episodes")
        or data["planned"] != SIZE
        or len(data["episodes"]) != SIZE
    ):
        raise ValueError(f"Plan or policy mismatch in {path}")
    results = []
    starts = []
    for expected, row in zip(episodes, data["episodes"], strict=True):
        if any(row[k] != v for k, v in expected.items()):
            raise ValueError(f"Seed order or criterion mismatch in {path}")
        results.append(_episode(row))
        starts.append(row["initial_observation_sha256"])
    counts = Counter(row["status"] for row in results)
    if counts != Counter(data["counts"]):
        raise ValueError(f"Incorrect totals in {path}")
    return dict(
        policy_sha256=hashes[0],
        plan_sha256=data["plan_sha256"],
        counts={key: counts[key] for key in ("passed", "failed", "error")},
        starts=starts,
        results=results,
        environment=data["environment"],
        source=data["source"],
    )


def pack(root: Path) -> dict[str, Any]:
    payload: dict[str, Any] = {"version": 1, "suites": {}}
    for suite, (first, names) in SUITES.items():
        runs = {}
        starts: list[str] = []
        for name in names:
            path = root / f"{suite}-{name}" / "bench.json"
            run = read_run(path, suite, _digest(policy(name)))
            for key in ("environment", "source"):
                value = run.pop(key)
                if payload.setdefault(key, value) != value:
                    raise ValueError(f"Mixed {key} in {path}")
            observations = run.pop("starts")
            if starts and starts != observations:
                raise ValueError(f"Initial observations differ in {path}")
            starts = observations
            runs[name] = run
        payload["suites"][suite] = {
            "first_seed": first,
            "initial_observation_sha256": starts,
            "runs": runs,
        }
    return payload


def compare(path: Path, reference: str | None) -> None:
    summary = path / "bench.json" if path.is_dir() else path
    suite = json.loads(summary.read_bytes())["suite"]
    run = read_run(summary, suite)
    reference = reference or ("selected" if suite == RECOVERY_SUITE else "axis")
    if suite == RECOVERY_SUITE or reference == "trim":
        asset = "stack-recovery"
    elif suite == RELEASE_SUITE or reference == "selected":
        asset = "stack-release"
    else:
        asset = "stack100"
    evidence = json.loads((ROOT / f"docs/assets/{asset}.json").read_bytes())
    benchmark = evidence["suites"][suite]
    if reference not in benchmark["runs"]:
        raise ValueError(f"No published {reference} result for {suite}")
    baseline = benchmark["runs"][reference]
    print(
        f"{suite}  {reference} {baseline['counts']['passed']}/{SIZE}  candidate {run['counts']['passed']}/{SIZE}"
    )
    print(f"Candidate SHA-256  {run['policy_sha256']}")
    if run["environment"] != evidence["environment"]:
        print("Environment differs from the published run.")
    changes: dict[str, list[int]] = {
        k: []
        for k in (
            "unmatched",
            "inconclusive",
            "improved",
            "regressed",
            "both failed",
            "both passed",
        )
    }
    delta = 0
    for i, (a, b) in enumerate(zip(baseline["results"], run["results"], strict=True)):
        if benchmark["initial_observation_sha256"][i] != run["starts"][i]:
            key = "unmatched"
        elif "error" in {a["status"], b["status"]}:
            key = "inconclusive"
        elif a["status"] == b["status"]:
            key = "both " + b["status"]
            if key == "both passed":
                delta += b["cycles"] - a["cycles"]
        else:
            key = "improved" if b["status"] == "passed" else "regressed"
        changes[key].append(benchmark["first_seed"] + i)
    for name, seeds in changes.items():
        numbers = "" if name == "both passed" else " ".join(map(str, seeds))
        print(f"{name:14} {len(seeds):3}  {numbers}".rstrip())
    if shared := len(changes["both passed"]):
        print(
            f"Mean control cycle change on {shared} shared passes  {delta / shared:+.2f}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    tasks = parser.add_subparsers(required=True, dest="task")
    variants = tasks.add_parser("variants", help="Create two single-change variants")
    variants.add_argument("directory", type=Path)
    build = tasks.add_parser("pack", help="Validate and compact seven complete runs")
    build.add_argument("directory", type=Path)
    build.add_argument("output", type=Path)
    diff = tasks.add_parser(
        "compare", help="Compare a local suite with a published run"
    )
    diff.add_argument("path", type=Path)
    diff.add_argument("--against", choices=["axis", "gentle", "selected", "trim"])
    args = parser.parse_args()
    try:
        if args.task == "variants":
            args.directory.mkdir(parents=True, exist_ok=False)
            for name in ("rgbd5", "axis3"):
                (args.directory / f"{name}.py.txt").write_bytes(policy(name))
        elif args.task == "compare":
            compare(args.path, args.against)
        else:
            payload = pack(args.directory)
            with args.output.open("x", encoding="utf-8") as stream:
                json.dump(payload, stream, separators=(",", ":"), allow_nan=False)
                stream.write("\n")
    except (KeyError, TypeError, ValueError, OSError) as exc:
        parser.error(f"Check Stack100 evidence ({exc})")


if __name__ == "__main__":
    main()
