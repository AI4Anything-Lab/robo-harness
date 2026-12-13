"""Two bounded parameters for the simulated Stack release experiment."""

from __future__ import annotations

import hashlib

from vibe import VIBE_ROOT

HEIGHTS = range(24, 31)
STEPS = range(3, 8)
AXIS = (30, 5)
_AXIS_SHA256 = "be30e831304401a867fb172b69249fef13a526493434188088a4b58098d720ec"


def release_policy(release_mm: int, settle_steps: int) -> str:
    """Reproduce the published Axis (30, 5), Axis3 (30, 3) and Gentle (24, 5)."""
    if type(release_mm) is not int or release_mm not in HEIGHTS:
        raise ValueError("Choose an integer release offset from 24 to 30 mm.")
    if type(settle_steps) is not int or settle_steps not in STEPS:
        raise ValueError("Choose 3 to 7 settling steps for the final retreat.")
    template = VIBE_ROOT.parent / "examples/robo/stack-axis.py.txt"
    raw = template.read_bytes()
    if hashlib.sha256(raw).hexdigest() != _AXIS_SHA256:
        raise ValueError(
            "Stack Axis changed. Restore the published template or use --candidate."
        )
    source = raw.decode()
    if release_mm != AXIS[0]:
        source = source.replace(
            "place[2] + 0.03]", f"place[2] + {release_mm / 1000:g}]"
        )
    if release_mm == HEIGHTS.start:
        source = source.replace(
            "        lower = ",
            "        # Release 6 mm lower to reduce the free fall onto the support.\n        lower = ",
        )
    if settle_steps != AXIS[1]:
        source = (
            source.replace(
                "        # Let the arm settle for two extra cycles after release.\n", ""
            ).removesuffix("settle_steps=5)\n")
            + f"settle_steps={settle_steps})\n"
        )
    return source
