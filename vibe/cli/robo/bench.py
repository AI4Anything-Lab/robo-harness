"""Run a declared set of local simulation episodes without a model session."""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import platform
from typing import Any
import webbrowser

from vibe.cli.robo.commands import _output, _trial, require_simulator
from vibe.cli.robo.comparison import checkpoint
from vibe.cli.robo.doctor import simulator_versions, source_version
from vibe.hardware_sim.demo import SCENES, DemoResult, saved_policies

_SEED_LIST_LIMIT = 10
SUITES = {
    "smoke": {name: [scene.seed] for name, scene in SCENES.items()},
    "variation": {
        "lift": [911, 912, 913],
        "stack": [1202, 1203, 1204],
        "pickplace": [1302, 1303, 1304],
    },
    "stack": {"stack": [1202, 1203, 1204, 1217, 1225]},
    "stack100": {"stack": list(range(2000, 2100))},
    "stack-next100": {"stack": list(range(2100, 2200))},
    "stack-release100": {"stack": list(range(2200, 2300))},
    "stack-recovery100": {"stack": list(range(2300, 2400))},
}


def _policies(suite: str, flags: list[str]) -> dict[str, str]:
    sources = {}
    for flag in flags:
        scene, sep, filename = flag.partition("=")
        if not sep or not filename or scene not in SUITES[suite] or scene in sources:
            raise ValueError(
                "Use --policy SCENE=FILE once per scene in the selected suite."
            )
        source = Path(filename).expanduser().read_bytes().decode()
        if not source.strip():
            raise ValueError("Policy files must not be empty.")
        sources[scene] = source
    for scene in SUITES[suite]:
        if scene not in sources:
            saved_policies(scene)
    return sources


def _plan(suite: str, sources: dict[str, str], video: bool) -> dict[str, Any]:
    policies = {}
    episodes = []
    for scene, seeds in SUITES[suite].items():
        policies[scene] = {
            "origin": "local" if scene in sources else "archived",
            "sha256": [hashlib.sha256(sources[scene].encode()).hexdigest()]
            if scene in sources
            else list(SCENES[scene].hashes),
        }
        episodes.extend(
            dict(scene=scene, seed=seed, criterion=SCENES[scene].criterion)
            for seed in seeds
        )
    plan = dict(
        schema_version=1,
        suite=suite,
        policies=policies,
        episodes=episodes,
        observation="rgbd",
        geometry_library="off",
        model_calls=0,
    )
    return dict(
        **plan,
        plan_sha256=hashlib.sha256(
            json.dumps(plan, sort_keys=True).encode()
        ).hexdigest(),
        video=video,
        source=source_version(),
        environment=dict(
            python=platform.python_version(),
            system=platform.system(),
            arch=platform.machine(),
            packages=simulator_versions(),
        ),
    )


def _status(result: DemoResult) -> str:
    if result.cancelled:
        return "cancelled"
    if not result.clean:
        return "cleanup_failed"
    if result.error:
        return "error"
    if result.verification in {"passed", "failed"}:
        return result.verification
    return "unverified"


def _record(result: DemoResult, report: dict[str, Any] | None) -> dict[str, Any]:
    motions = [
        action
        for action in (report or {}).get("actions", [])
        if action.get("reached") is not None
    ]
    missed = next((m for m in motions if not m["reached"]), None)
    return dict(
        status=_status(result),
        verification=result.verification,
        motion=dict(
            targets=len(motions),
            reached=sum(m["reached"] for m in motions),
            reason=missed.get("reason") if missed else None,
            error_mm=missed.get("error") if missed else None,
        )
        if motions
        else None,
        initial_observation_sha256=result.initial_observation_sha256,
        actions=result.actions,
        cycles=result.cycles,
        seconds=round(result.elapsed_seconds, 3),
        error=result.error,
        error_line=result.error_line,
        cleanup=dict(
            stop_ack=result.stop_ack,
            disarmed=result.disarmed,
            released=result.released,
            closed=result.closed,
            error=result.cleanup_error,
        ),
        clean=result.clean,
        report=report is not None,
        checks=[
            {"name": c["name"], "status": c["status"], "cycles": c.get("cycles")}
            for c in (report or {}).get("details", [])
        ],
    )


def _counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    counts = Counter(row["status"] for row in rows)
    return {
        key: counts[key]
        for key in (
            "passed",
            "failed",
            "error",
            "unverified",
            "cleanup_failed",
            "cancelled",
            "not_run",
        )
    }


def _save(root: Path, data: dict[str, Any], previews: dict[str, Any]) -> None:
    from vibe.cli.robo.bench_report import write_outputs

    rows = data["episodes"]
    data["counts"] = _counts(rows)
    data["scenes"] = {}
    for scene in data["policies"]:
        group = [r for r in rows if r["scene"] == scene]
        data["scenes"][scene] = {"planned": len(group), **_counts(group)}
    checkpoint(root / "bench.json", json.dumps(data, indent=2) + "\n")
    write_outputs(root, data, previews)


def _episode(
    path: Path, row: dict[str, Any], sources: dict[str, str], video: bool
) -> list[list[Any]]:
    name = row["scene"]
    try:
        result, report = _trial(
            name, path, row["seed"], sources.get(name), record_video=video
        )
    except KeyboardInterrupt:
        row.update(status="cancelled", error="interrupted", clean=False)
        return []
    except (OSError, ValueError, RuntimeError) as exc:
        row.update(status="error", error=type(exc).__name__, clean=False)
        return []
    row.update(_record(result, report))
    return (report or {}).get("frames", [])


def _run(args: argparse.Namespace) -> int:
    from vibe.cli.robo.bench_report import sample_frames

    sources = _policies(args.suite, args.policy)
    require_simulator()
    plan = _plan(args.suite, sources, not args.no_video)
    root = _output(args.out, f"bench-{args.suite}")
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    checkpoint(root / "plan.json", json.dumps(plan, indent=2) + "\n")
    rows = [
        dict(**e, status="not_run", id=f"{e['scene']}-{e['seed']}")
        for e in plan["episodes"]
    ]
    data = dict(plan, episodes=rows, planned=len(rows))
    previews: dict[str, Any] = {}
    _save(root, data, previews)
    if not args.json:
        print(
            f"  ROBO   /   {args.suite}   ·   {len(rows)} episodes   ·   {root}",
            flush=True,
        )
    for i, row in enumerate(rows, 1):
        frames = _episode(root / row["id"], row, sources, plan["video"])
        if frames:
            previews[row["id"]] = sample_frames(frames)
        _save(root, data, previews)
        if not args.json:
            print(f"  {i:2}/{len(rows)}   {row['id']:18} {row['status']}", flush=True)
        if row["status"] == "cancelled" or not row["clean"]:
            break
    index = root / "bench.html"
    if args.json:
        print((root / "bench.json").read_text(), end="")
    else:
        print(f"  Passed   {data['counts']['passed']} / {len(rows)} requested")
        print(f"  Report   {index.as_uri()}")
    if args.open:
        webbrowser.open(index.as_uri())
    if data["counts"]["cancelled"]:
        return 130
    return int(data["counts"]["passed"] != len(rows))


def run_bench(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="robo bench",
        description="Run a fixed Panda simulation suite locally. No API key or model calls.",
    )
    parser.add_argument("suite", choices=SUITES, nargs="?", default="smoke")
    parser.add_argument(
        "--list", action="store_true", help="List scenes and seeds without running them"
    )
    parser.add_argument(
        "--policy",
        metavar="SCENE=FILE",
        action="append",
        default=[],
        help="Replace a scene's archived sequence with one trusted restricted policy",
    )
    parser.add_argument("--out", type=Path, help="New results directory")
    parser.add_argument(
        "--json", action="store_true", help="Print the machine-readable summary"
    )
    parser.add_argument(
        "--open", action="store_true", help="Open the local dashboard when finished"
    )
    parser.add_argument(
        "--no-video", action="store_true", help="Skip video recording and previews"
    )
    args = parser.parse_args(argv)
    if args.list:
        if args.json:
            print(json.dumps(SUITES, indent=2))
        else:
            for name, tasks in SUITES.items():
                print(
                    f"{name:14} "
                    + "   ".join(
                        f"{scene} {seeds[0]}..{seeds[-1]} ({len(seeds)} seeds)"
                        if len(seeds) > _SEED_LIST_LIMIT
                        else f"{scene} {' '.join(map(str, seeds))}"
                        for scene, seeds in tasks.items()
                    )
                )
        return 0
    try:
        return _run(args)
    except FileExistsError:
        parser.error("Output already exists. Choose a new --out directory.")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    except KeyboardInterrupt:
        return 130
