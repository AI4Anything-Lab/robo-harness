"""Offline diagnostics. No user profile, machine name or environment values."""

from __future__ import annotations

import argparse
from importlib import metadata
import importlib.util
import json
import platform
import re
import subprocess

from vibe import VIBE_ROOT, __version__


def source_version() -> str:
    checkout = VIBE_ROOT.parent
    fallback = "robo-source"
    if not (checkout / ".git").exists():
        return fallback
    try:
        result = subprocess.run(
            [
                "git",
                "describe",
                "--tags",
                "--match",
                "robo-v[0-9]*",
                "--always",
                "--dirty",
            ],
            cwd=checkout,
            capture_output=True,
            text=True,
            timeout=2,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return fallback
    label = result.stdout.strip()
    if re.fullmatch(r"robo-v\d+\.\d+\.\d+(?:-\d+-g[0-9a-f]+)?(?:-dirty)?", label):
        return label
    if re.fullmatch(r"[0-9a-f]+(?:-dirty)?", label):
        return f"robo-{label}"
    return fallback


def _package(name: str, module: str) -> str | None:
    if importlib.util.find_spec(module) is None:
        return None
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def simulator_versions() -> dict[str, str | None]:
    return {
        name: _package(name, module)
        for name, module in (
            ("mujoco", "mujoco"),
            ("robosuite", "robosuite"),
            ("opencv-python", "cv2"),
            ("numpy", "numpy"),
        )
    }


def run_doctor(argv: list[str]) -> int:
    from vibe.hardware_sim.demo import SCENES, saved_policies

    parser = argparse.ArgumentParser(
        prog="robo doctor",
        description="Check offline demo dependencies and saved policy hashes without launching a model, renderer or device.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print a compact diagnostic for issue reports",
    )
    args = parser.parse_args(argv)
    policies = {}
    for name in SCENES:
        try:
            saved_policies(name)
        except OSError:
            policies[name] = "missing"
        except ValueError:
            policies[name] = "changed"
        else:
            policies[name] = "ok"
    packages = simulator_versions()
    fixes = []
    if not all(packages.values()):
        fixes.append(
            "Run uv sync --locked --extra simulator in the Robo source checkout."
        )
    if any(s != "ok" for s in policies.values()):
        fixes.append(
            "Reinstall the Robo package, or restore the original policies in docs/demos in the source checkout."
        )
    info = dict(
        source=source_version(),
        vibe=__version__,
        python=platform.python_version(),
        system=platform.system(),
        arch=platform.machine(),
        packages=packages,
        policies=policies,
        fixes=fixes,
    )
    if args.json:
        print(json.dumps(info, indent=2))
    else:
        print(
            f"  {info['source']}   /   Vibe {__version__}\n  {info['system']} {info['arch']}   ·   Python {info['python']}\n"
        )
        for name, value in packages.items():
            print(f"  {name:16} {value or 'missing'}")
        for name, status in policies.items():
            print(f"  {name:16} {status}")
        print()
        for fix in fixes or [
            "Files and packages found. Test rendering with uv run --no-sync robo demo --open"
        ]:
            print(f"  {fix}")
    return int(bool(fixes))
