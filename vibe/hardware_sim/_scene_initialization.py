"""Settle active native nuts after reset before exposing the first observation."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import math
import time
from typing import Any, Literal

from vibe.hardware_sim.models import SceneInitializationReport

_MAX_WALL_SECONDS = 5.0
_MAX_LINEAR_SPEED = 0.005
_MAX_ANGULAR_SPEED = 0.05
_STABLE_CYCLES = 10


async def settle_nut_scene(
    environment: Any, *, cancelled: Callable[[], bool]
) -> SceneInitializationReport:
    # Native reset samples the nut above the support surface. Zero OSC displacement
    # holds the robot while gravity/contact settles the object; never teleport it.
    lower, _ = environment.action_spec
    action = lower * 0.0
    indices = (
        range(len(environment.nuts))
        if getattr(environment, "single_object_mode", 2) == 0
        else (getattr(environment, "nut_id", 0),)
    )
    joints = [environment.nuts[i].joints[0] for i in indices]
    start = time.monotonic()
    cycles = stable = 0
    reason: Literal["settled", "cycle_limit", "time_limit"] = "cycle_limit"
    dt = float(environment.control_timestep)
    minimum = math.ceil(1.0 / dt)
    maximum = min(200, math.ceil(2.0 / dt))
    for _ in range(maximum):
        await asyncio.sleep(0)
        if cancelled():
            raise asyncio.CancelledError
        if time.monotonic() - start >= _MAX_WALL_SECONDS:
            reason = "time_limit"
            break
        environment.step(action)
        cycles += 1
        # Simulator initialization check only. No pose/velocity is returned to the
        # actor, preview, or geometry helper. Do not consult the task success scorer.
        quiet = True
        for joint in joints:
            velocity = environment.sim.data.get_joint_qvel(joint)
            quiet = (
                quiet
                and all(math.isfinite(float(v)) for v in velocity)
                and (
                    max(abs(float(v)) for v in velocity[:3]) < _MAX_LINEAR_SPEED
                    and max(abs(float(v)) for v in velocity[3:]) < _MAX_ANGULAR_SPEED
                )
            )
        stable = stable + 1 if quiet else 0
        if time.monotonic() - start >= _MAX_WALL_SECONDS:
            reason = "time_limit"
            break
        if cycles >= minimum and stable >= _STABLE_CYCLES:
            reason = "settled"
            break
    await asyncio.sleep(0)
    if cancelled():
        raise asyncio.CancelledError
    return SceneInitializationReport(
        reason=reason,
        cycles=cycles,
        simulated_seconds=cycles * dt,
        elapsed_seconds=time.monotonic() - start,
    )
