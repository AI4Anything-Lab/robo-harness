from __future__ import annotations

import argparse
import asyncio
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict
from datetime import datetime
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from typing import Any
from uuid import uuid4
import webbrowser

from vibe.hardware_sim._orbit import OrbitCapture
from vibe.hardware_sim.demo import SCENES, DemoResult, simulate


def _summary(result: DemoResult, root: Path) -> None:
    print(
        f"  {result.criterion}   {result.verification.upper()}   ·   {result.elapsed_seconds:.2f} s wall time"
    )
    for label, ok in (
        ("Stop ACK", result.stop_ack),
        ("Disarmed", result.disarmed),
        ("Lease released", result.released),
        ("Closed", result.closed),
    ):
        print(f"  {'✓' if ok else '?'} {label}", end=" ")
    print()
    if result.error or result.cleanup_error:
        line = f" at line {result.error_line}" if result.error_line else ""
        print(
            f"  Error   {result.error or result.cleanup_error}{line}", file=sys.stderr
        )
    print(f"  Evidence   {root}")


def require_simulator() -> None:
    if any(importlib.util.find_spec(m) is None for m in ("robosuite", "mujoco", "cv2")):
        raise ValueError(
            "Install the simulator with uv sync --locked --extra simulator"
        )


def _trial(
    name: str,
    root: Path,
    seed: int,
    policy: str | None,
    *,
    viewer: bool = False,
    record_video: bool = True,
    orbit_capture: OrbitCapture | None = None,
) -> tuple[DemoResult, dict[str, Any] | None]:
    require_simulator()
    if root.exists():
        raise ValueError("Output already exists. Choose a new --out directory.")
    # Keep dependency banners out of machine-readable stdout.
    # Store simulator diagnostics locally (the dependency logs absolute paths).
    with (
        tempfile.TemporaryFile(mode="w+", encoding="utf-8") as log,
        redirect_stderr(log),
        redirect_stdout(log),
    ):
        result = asyncio.run(
            simulate(
                name,
                root=root,
                seed=seed,
                viewer=viewer,
                policy=policy,
                record_video=record_video,
                orbit_capture=orbit_capture,
            )
        )
        log.seek(0)
        (root / "simulator.log").write_text(log.read())
    from vibe.cli.robo.report import write_report

    payload = json.dumps(
        {"directory": str(root), "passed": result.passed, **asdict(result)}, indent=2
    )
    (root / "result.json").write_text(payload + "\n")
    report = None
    if (root / f"{name}.jsonl").is_file():
        try:
            report = write_report(root, root / "report.html")
        except (OSError, ValueError, TypeError):
            print(
                "Report unavailable. Check the run artifacts with robo report.",
                file=sys.stderr,
            )
    return result, report


def _output(path: Path | None, prefix: str) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return (
        (path or Path("robo-runs") / f"{prefix}-{stamp}-{uuid4().hex[:6]}")
        .expanduser()
        .absolute()
    )


def _run(args: argparse.Namespace) -> int:
    scene = SCENES[args.scene]
    seed = scene.seed if args.seed is None else args.seed
    if not 0 <= seed < 2**32:
        raise ValueError("Choose a seed between 0 and 4294967295.")
    root = _output(args.out, f"{args.scene}-{seed}")
    policy = args.policy.expanduser().read_bytes().decode() if args.policy else None
    if not args.json:
        print(f"\n  ROBO   /   {scene.task}   ·   seed {seed}   ·   RGB-D   ·   MuJoCo")
        print(
            f"  {scene.goal}\n  {'Local policy' if policy is not None else 'Saved policy'}   ·   0 model calls   ·   Ctrl+C to stop\n",
            flush=True,
        )
    result, _ = _trial(args.scene, root, seed, policy, viewer=args.viewer)
    if args.json:
        print((root / "result.json").read_text(), end="")
    else:
        _summary(result, root)
    report = root / "report.html"
    if report.is_file():
        if not args.json:
            print(f"  Report     {report.as_uri()}")
        if args.open:
            webbrowser.open(report.as_uri())
    if result.cancelled:
        return 130
    return 0 if result.passed else 1


def run_demo(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="robo demo",
        description="Run saved policies in a fresh local Panda simulation. No model or API key.",
    )
    parser.add_argument("scene", choices=SCENES, nargs="?", default="lift")
    parser.add_argument(
        "--list", action="store_true", help="List the built-in scenes and exit"
    )
    parser.add_argument(
        "--out",
        type=Path,
        help="New run directory (default: unique folder under robo-runs/)",
    )
    parser.add_argument(
        "--open", action="store_true", help="Open the offline report in your browser"
    )
    parser.add_argument(
        "--viewer",
        action="store_true",
        help="Show the native simulator window during the run",
    )
    parser.add_argument(
        "--seed", type=int, help="Change the initial scene for a new experiment"
    )
    parser.add_argument(
        "--policy",
        type=Path,
        help="Run one trusted local restricted policy instead of the saved policies",
    )
    parser.add_argument(
        "--json", action="store_true", help="Print the run summary as JSON"
    )
    args = parser.parse_args(argv)
    if args.list:
        if args.json:
            print(
                json.dumps(
                    {name: asdict(scene) for name, scene in SCENES.items()}, indent=2
                )
            )
            return 0
        print("Robo   /   Saved policies · MuJoCo · RGB-D · no model calls\n")
        for name, scene in SCENES.items():
            print(f"  {name:12} {scene.seed:4}   {scene.criterion:16} {scene.goal}")
        return 0
    try:
        return _run(args)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    except KeyboardInterrupt:
        return 130


def run_report(argv: list[str]) -> int:
    from vibe.cli.robo.report import write_report

    parser = argparse.ArgumentParser(
        prog="robo report",
        description="Inspect local hardware traces offline. Full reports include policy source and camera frames.",
    )
    parser.add_argument(
        "directory", type=Path, help="A demo run or the hardware-runs directory"
    )
    parser.add_argument(
        "--run", help="Trace ID when multiple runs share the same directory"
    )
    parser.add_argument(
        "--policies", type=Path, help="Separate policies directory for audit runs"
    )
    parser.add_argument(
        "--out", type=Path, help="New HTML file (default: report.html in run directory)"
    )
    parser.add_argument(
        "--summary-only",
        action="store_true",
        help="Exclude camera frames, check descriptions and policy source",
    )
    args = parser.parse_args(argv)
    path = args.out or args.directory / "report.html"
    try:
        write_report(
            args.directory,
            path,
            run=args.run,
            policies=args.policies,
            summary_only=args.summary_only,
        )
    except FileExistsError:
        parser.error("Report already exists. Choose another filename with --out.")
    except OSError as exc:
        parser.error(exc.strerror or "Could not read artifacts or write report.")
    except (ValueError, TypeError, AttributeError) as exc:
        parser.error(
            str(exc)
            if type(exc) is ValueError
            else "Invalid or incomplete hardware evidence."
        )
    print(f"  Report   {path.absolute()}")
    return 0


def _verdict(baseline: DemoResult, candidate: DemoResult, *, matched: bool) -> str:
    if not matched or any(
        not r.clean
        or r.error
        or r.cancelled
        or r.verification not in {"passed", "failed"}
        for r in (baseline, candidate)
    ):
        return "inconclusive"
    if baseline.passed == candidate.passed:
        return "both_passed" if candidate.passed else "both_failed"
    return "improvement" if candidate.passed else "regression"


def _pair(
    path: Path,
    scene: str,
    seed: int,
    reference: str | None,
    source: str,
    *,
    orbit: bool = False,
    release: dict[str, int] | None = None,
) -> dict[str, Any]:
    from vibe.cli.robo.comparison import write_replay

    captures = (OrbitCapture(), OrbitCapture()) if orbit else None
    baseline, left = _trial(
        scene,
        path / "baseline",
        seed,
        reference,
        orbit_capture=captures[0] if captures else None,
    )
    candidate = None
    right = None
    matched = False
    verdict = "inconclusive"
    if not baseline.cancelled and baseline.clean:
        candidate, right = _trial(
            scene,
            path / "candidate",
            seed,
            source,
            orbit_capture=captures[1] if captures else None,
        )
        matched = bool(
            baseline.initial_observation_sha256
            and baseline.initial_observation_sha256
            == candidate.initial_observation_sha256
        )
        verdict = _verdict(baseline, candidate, matched=matched)
    pair = dict(
        seed=seed,
        baseline={**asdict(baseline), "clean": baseline.clean},
        candidate={**asdict(candidate), "clean": candidate.clean}
        if candidate
        else None,
        same_observation=matched,
        verdict=verdict,
    )
    if matched and left and right:
        try:
            write_replay(path, pair, left, right)
        except (OSError, ValueError):
            print(
                f"Replay unavailable for seed {seed}. See the individual reports.",
                file=sys.stderr,
            )
        if captures:
            from vibe.cli.robo.orbit import build_case, write_orbit

            try:
                case = build_case(pair, (left, right), captures)
                if release:
                    case["release"] = release
                write_orbit(path / "orbit.html", captures[0].model, [case])
            except Exception as exc:
                print(
                    f"3D replay unavailable for seed {seed} ({type(exc).__name__}). See the individual reports.",
                    file=sys.stderr,
                )
    return pair


def _sources(args: argparse.Namespace) -> tuple[str | None, str, dict[str, int] | None]:
    if args.release_mm is not None:
        from vibe.cli.robo._stack import AXIS, release_policy

        if args.scene != "stack" or args.baseline is not None:
            raise ValueError(
                "Use release settings with Stack and its built-in Axis baseline."
            )
        if args.settle_steps is None:
            raise ValueError("Use --release-mm and --settle-steps together.")
        recipe = dict(mm=args.release_mm, steps=args.settle_steps)
        return (
            release_policy(*AXIS),
            release_policy(args.release_mm, args.settle_steps),
            recipe,
        )
    if args.settle_steps is not None:
        raise ValueError("Use --release-mm and --settle-steps together.")
    source = args.candidate.expanduser().read_bytes().decode()
    reference = (
        args.baseline.expanduser().read_bytes().decode() if args.baseline else None
    )
    return reference, source, None


def _comparison(args: argparse.Namespace) -> int:
    from collections import Counter
    import hashlib

    from vibe.cli.robo.comparison import print_pair, write_comparison
    from vibe.cli.robo.doctor import source_version

    seeds = args.seeds
    if args.orbit and args.scene != "stack":
        raise ValueError("Use --orbit with Stack.")
    if len(set(seeds)) != len(seeds) or not all(0 <= s < 2**32 for s in seeds):
        raise ValueError("Use distinct seeds between 0 and 4294967295.")
    reference, source, release = _sources(args)
    revision = source_version()
    digest = hashlib.sha256(source.encode()).hexdigest()
    root = _output(args.out, f"compare-{args.scene}")
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    counts: Counter[str] = Counter()
    pairs = []
    if not args.json:
        print(
            f"  ROBO   /   {args.scene}   ·   {len(seeds)} pairs   ·   RGB-D   ·   0 model calls\n  Evidence   {root}",
            flush=True,
        )
    cancelled = False
    for seed in seeds:
        pair = _pair(
            root / str(seed),
            args.scene,
            seed,
            reference,
            source,
            orbit=args.orbit,
            release=release,
        )
        baseline, candidate = pair["baseline"], pair["candidate"]
        counts[pair["verdict"]] += 1
        pairs.append(pair)
        if not args.json:
            print_pair(pair)
        payload = dict(
            scene=args.scene,
            source=revision,
            candidate_sha256=digest,
            directory=str(root),
            seeds=seeds,
            counts=counts,
            pairs=pairs,
        )
        if release:
            payload["release"] = release
        write_comparison(root, payload)
        cancelled = baseline["cancelled"] or bool(candidate and candidate["cancelled"])
        if cancelled or not candidate or not candidate["clean"]:
            break
    if args.json:
        print((root / "comparison.json").read_text(), end="")
    else:
        print(f"  Compare    {(root / 'comparison.html').as_uri()}")
        print(f"  Markdown   {root / 'comparison.md'}")
    target = root / str(seeds[0]) / "orbit.html"
    if not args.orbit or len(seeds) != 1 or not target.is_file():
        target = root / "comparison.html"
    elif not args.json:
        print(f"  3D view    {target.as_uri()}")
    if args.open:
        webbrowser.open(target.as_uri())
    if cancelled:
        return 130
    return 0 if counts["improvement"] + counts["both_passed"] == len(seeds) else 1


def run_compare(argv: list[str]) -> int:
    from vibe.cli.robo._stack import HEIGHTS, STEPS

    parser = argparse.ArgumentParser(
        prog="robo compare",
        description="Evaluate a trusted policy against an archived or local baseline. Each side runs in a new simulator.",
    )
    parser.add_argument("scene", choices=SCENES)
    parser.add_argument(
        "--orbit",
        action="store_true",
        help="Add an offline 3D replay to eligible Stack pairs",
    )
    parser.add_argument(
        "--baseline",
        type=Path,
        help="One trusted local policy to use in place of the archived sequence",
    )
    candidate = parser.add_mutually_exclusive_group(required=True)
    candidate.add_argument("--candidate", type=Path, help="One restricted policy file")
    candidate.add_argument(
        "--release-mm",
        type=int,
        choices=HEIGHTS,
        metavar="24..30",
        help="Stack target above the estimated support in mm. Compare with Axis (30 mm, 5 steps).",
    )
    parser.add_argument(
        "--settle-steps",
        type=int,
        choices=STEPS,
        metavar="3..7",
        help="Final retreat settling steps, required with --release-mm",
    )
    parser.add_argument(
        "--seeds",
        type=int,
        nargs="+",
        required=True,
        help="Space-separated scene seeds, one pair per seed",
    )
    parser.add_argument(
        "--out",
        type=Path,
        help="New directory for comparison.json and both runs per seed",
    )
    parser.add_argument(
        "--open", action="store_true", help="Open the offline side-by-side comparison"
    )
    parser.add_argument(
        "--json", action="store_true", help="Print the comparison as JSON"
    )
    args = parser.parse_args(argv)
    try:
        return _comparison(args)
    except FileExistsError:
        parser.error("Output already exists. Choose another directory.")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    except KeyboardInterrupt:
        return 130
