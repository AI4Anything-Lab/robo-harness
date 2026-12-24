"""Local, simulator-only execution of the published Panda policies."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine, Mapping
from dataclasses import dataclass, field
import hashlib
from importlib.resources import files
import json
import math
from pathlib import Path
import re
import time
from typing import Any

from vibe import VIBE_ROOT
from vibe.core.hardware import (
    HardwarePolicyError,
    HardwarePolicyRunner,
    HardwareRuntime,
    HardwareRuntimeError,
    RunEvent,
)
from vibe.hardware_sim import MUJOCO_PANDA_DEVICE_ID as PANDA, RobosuiteSimulatorAdapter
from vibe.hardware_sim._orbit import OrbitCapture
from vibe.hardware_sim.models import SimulatorTask


@dataclass(frozen=True)
class Scene:
    task: SimulatorTask
    seed: int
    criterion: str
    goal: str
    hashes: tuple[str, ...]


SCENES = {
    "lift": Scene(
        "Lift",
        911,
        "lift_object",
        "Grasp and lift the red cube",
        ("3db8e1605be2150af097d69e9fea41b2e2ecc8969cacb29e658166c951c5cc8f",),
    ),
    "stack": Scene(
        "Stack",
        1202,
        "stack_objects",
        "Stack red on green and let go",
        (
            "0ce9951402d62c09ace96073ccded36b7b531f672d25c1dc9c1ec760be1be272",
            "5b8a5c845702617c66482ef390db8f4dbb90510cd7c31547f688c65bb7b3fe03",
        ),
    ),
    "pickplace": Scene(
        "PickPlace",
        1302,
        "place_object",
        "Sort the can into its bin",
        ("5173c594932be75448eb8c6aaf0874778d47157331f4f3d842c5d04120aa6c7a",),
    ),
}


def saved_policies(name: str) -> list[str]:
    root = files("vibe.hardware_sim").joinpath("policies", name)
    if not root.is_dir():
        root = VIBE_ROOT.parent / "docs" / "demos" / name
    sources = []
    for index, digest in enumerate(SCENES[name].hashes, 1):
        source = (root / f"policy-{index}.py.txt").read_bytes()
        if hashlib.sha256(source).hexdigest() != digest:
            raise ValueError(
                "Published policy changed. Reinstall the package or restore docs/demos in the source checkout; use --policy for a local experiment."
            )
        sources.append(source.decode())
    return sources


@dataclass
class DemoResult:
    scene: str
    seed: int
    criterion: str
    mode: str
    policy_sha256: list[str]
    initial_observation_sha256: str | None = None
    actions: int = 0
    cycles: int | None = None
    observation: str = "rgbd"
    model_calls: int = 0
    geometry_library: str = "off"
    policy_ids: list[str] = field(default_factory=list)
    verification: str = "not_verified"
    stop_ack: bool = False
    disarmed: bool = False
    released: bool = False
    closed: bool = False
    elapsed_seconds: float = 0
    error: str | None = None
    error_line: int | None = None
    cleanup_error: str | None = None
    cancelled: bool = False

    @property
    def clean(self) -> bool:
        return (
            self.cleanup_error is None
            and self.stop_ack
            and self.disarmed
            and self.released
            and self.closed
        )

    @property
    def passed(self) -> bool:
        return (
            self.verification == "passed"
            and self.error is None
            and not self.cancelled
            and self.clean
        )


def initial_observation_digest(state: Mapping[str, object]) -> str | None:
    perception = state.get("perception")
    frame = perception.get("surface_frame") if isinstance(perception, dict) else None
    if not isinstance(frame, dict):
        return None
    observed: list[object] = []
    for key in ("rgbd_sha256", "calibration_sha256"):
        digest = frame.get(key)
        if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
            return None
        observed.append(digest)
    for key, size in (("joint_positions", 7), ("gripper_positions", 2)):
        values = state.get(key)
        if (
            not isinstance(values, list)
            or len(values) != size
            or not all(
                isinstance(value, int | float)
                and not isinstance(value, bool)
                and math.isfinite(value)
                for value in values
            )
        ):
            return None
        observed.append(values)
    return hashlib.sha256(json.dumps(observed).encode()).hexdigest()


async def _finish_cleanup(
    operation: Coroutine[Any, Any, None], result: DemoResult
) -> None:
    # The first SIGINT cancels the CLI task. Keep the driver teardown alive
    # and join it before reading acknowledgements or writing the summary.
    task = asyncio.create_task(operation)
    try:
        await asyncio.shield(task)
    except asyncio.CancelledError:
        result.cancelled = True
        await task


async def _release(runtime: HardwareRuntime, result: DemoResult, lease_id: str) -> None:
    # disarm sends stop first and refuses to proceed without its ACK.
    await runtime.disarm(PANDA, run_id=result.scene)
    result.disarmed = True
    await runtime.release_lease(PANDA, lease_id=lease_id, run_id=result.scene)
    result.released = True


async def _execute(
    runtime: HardwareRuntime, root: Path, result: DemoResult, sources: list[str]
) -> None:
    run = result.scene
    await runtime.discover()
    snapshot = await runtime.connect(PANDA, run_id=run)
    result.initial_observation_sha256 = initial_observation_digest(snapshot.state)
    lease = await runtime.acquire_lease(PANDA, owner="robo-demo", run_id=run)
    try:
        await runtime.arm(PANDA, lease_id=lease.lease_id, run_id=run)
        runner = HardwarePolicyRunner(runtime, artifact_dir=root / "policies")
        for source in sources:
            policy = await runner.run(
                source, device_id=PANDA, lease_id=lease.lease_id, run_id=run
            )
            result.policy_ids.append(policy.policy_id)
            cycles = policy.snapshot.state.get("control_cycles_used")
            result.cycles = cycles if isinstance(cycles, int) else None
        report = await runtime.verify(PANDA, criterion=result.criterion, run_id=run)
        (root / "verification.json").write_text(report.model_dump_json(indent=2))
        result.verification = report.status.value
    finally:
        try:
            await _finish_cleanup(_release(runtime, result, lease.lease_id), result)
        except Exception as exc:
            result.cleanup_error = type(exc).__name__
        # A cancelled policy has no return value. Count actual dispatches, including
        # earlier commands that may have rolled out of the runtime's ring buffer.
        events = runtime.read_trace(run).events
        if events and events[0].sequence > 1:
            with (root / f"{run}.jsonl").open(encoding="utf-8") as stream:
                events = [RunEvent.model_validate_json(line) for line in stream]
        result.actions = sum(event.kind == "command_started" for event in events)
        last_stop = next(
            (e.kind for e in reversed(events) if e.kind.startswith("stop_")), None
        )
        result.stop_ack = last_stop == "stop_acknowledged"


async def simulate(
    name: str,
    *,
    root: Path,
    seed: int,
    viewer: bool,
    policy: str | None,
    record_video: bool = True,
    orbit_capture: OrbitCapture | None = None,
) -> DemoResult:
    scene = SCENES[name]
    sources = saved_policies(name) if policy is None else [policy]
    result = DemoResult(
        scene=name,
        seed=seed,
        criterion=scene.criterion,
        mode="custom"
        if policy is not None
        else "replay"
        if seed == scene.seed
        else "new_seed",
        policy_sha256=[hashlib.sha256(s.encode()).hexdigest() for s in sources],
    )
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    runtime = HardwareRuntime(
        adapters=[
            RobosuiteSimulatorAdapter(
                task=scene.task,
                seed=seed,
                show_viewer=viewer,
                observation_mode="rgbd",
                geometry_library="off",
                recording_dir=root / "recordings" if record_video else None,
                orbit_capture=orbit_capture,
                evidence_dir=root / "evidence",
            )
        ],
        trace_dir=root,
    )
    start = time.monotonic()
    try:
        await _execute(runtime, root, result, sources)
    except asyncio.CancelledError:
        result.cancelled = True
    except HardwarePolicyError as exc:
        result.error = exc.code
        result.error_line = exc.line
    except HardwareRuntimeError as exc:
        result.error = exc.code
    except Exception as exc:
        result.error = type(exc).__name__
    finally:
        try:
            await _finish_cleanup(runtime.aclose(), result)
            result.closed = not runtime.close_failures
        except Exception as exc:
            result.cleanup_error = type(exc).__name__
        if result.cancelled and not result.error:
            result.error = "cancelled"
        if result.error:
            result.cycles = None
        result.elapsed_seconds = round(time.monotonic() - start, 3)
    return result
