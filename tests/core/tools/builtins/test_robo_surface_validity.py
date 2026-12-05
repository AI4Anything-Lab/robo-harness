from __future__ import annotations

from datetime import UTC, datetime
import re

import pytest

from vibe.core.hardware import (
    DeterministicSimulatorAdapter,
    HardwarePolicyRunner,
    HardwareRuntime,
)
from vibe.core.hardware.models import ActionCapability, CommandReceipt, CommandStatus
from vibe.core.hardware.surface_observation import measure_surface
from vibe.core.hardware.surface_observation.models import SurfaceMeasurement
from vibe.core.tools.manager import ToolManager


def plane_points():
    return [[x / 100, y / 100, 0.84] for x in range(-5, 6) for y in range(-5, 6)]


class FakeSurfaceAdapter(DeterministicSimulatorAdapter):
    """Return real fitter outputs through the ordinary guarded command path."""

    def __init__(self, measurement: SurfaceMeasurement):
        super().__init__()
        self.measurement = measurement

    async def discover(self):
        manifest = (await super().discover())[0]
        return [
            manifest.model_copy(
                update={
                    "actions": [
                        *manifest.actions,
                        ActionCapability(
                            name="inspect_surface",
                            description="Read-only test surface",
                            destructive=False,
                        ),
                    ]
                }
            )
        ]

    async def execute(self, command):
        if command.action != "inspect_surface":
            return await super().execute(command)
        return CommandReceipt(
            command_id=command.command_id,
            device_id=command.device_id,
            status=CommandStatus.COMPLETED,
            started_at=datetime.now(UTC),
            completed_at=datetime.now(UTC),
            result={
                "surface": {"measurement": self.measurement.model_dump(mode="json")}
            },
        )


@pytest.mark.parametrize(
    "kind",
    [
        "measured",
        "mixed_or_nonplanar",
        "insufficient",
        "degenerate",
        "inconsistent_null",
        "inconsistent_plane",
    ],
)
@pytest.mark.asyncio
async def test_model_visible_surface_guard_blocks_unavailable_plane_and_keeps_lease(
    tmp_path, build_config, kind
):
    manager = ToolManager(lambda: build_config(), defer_mcp=True, cwd=tmp_path)
    prompt = next(
        s.description
        for s in manager.available_tool_specs()
        if s.name == "robo_run_policy"
    )
    snippet = re.search(r"表面有效性分支示例.*?```python\n(.*?)```", prompt, re.S)
    assert snippet is not None, (
        "The actual tool contract needs an executable unavailable branch"
    )
    points = plane_points()
    if kind == "mixed_or_nonplanar":
        points[60:] = [[x, y, z + 0.08] for x, y, z in points[60:]]
    elif kind == "insufficient":
        points = []
    elif kind == "degenerate":
        points = [[x / 100, 0, 1] for x in range(20)]
    measurement = measure_surface(points)
    if kind == "inconsistent_null":
        measurement = measurement.model_copy(
            update={"surface": measurement.surface.model_copy(update={"plane": None})}
        )
    elif kind == "inconsistent_plane":
        measurement = measurement.model_copy(
            update={
                "surface": measurement.surface.model_copy(
                    update={"status": "mixed_or_nonplanar"}
                )
            }
        )
    else:
        assert measurement.surface.status == kind
    adapter = FakeSurfaceAdapter(measurement)
    runtime = HardwareRuntime(adapters=[adapter], trace_dir=tmp_path)
    run = "surface-guard"
    device = "sim-arm-1"
    runner = HardwarePolicyRunner(runtime, artifact_dir=tmp_path / "policies")
    try:
        await runtime.connect(device, run_id=run)
        lease = await runtime.acquire_lease(device, owner="test", run_id=run)
        await runtime.arm(device, lease_id=lease.lease_id, run_id=run)
        source = (
            "receipt = inspect_surface()\n"
            + snippet[1]
            + '\nif surface_ready:\n    fold_cloth(cloth="shirt")'
        )
        result = await runner.run(
            source, device_id=device, lease_id=lease.lease_id, run_id=run
        )
        ready = kind == "measured"
        assert result.action_count == (2 if ready else 1)
        assert result.snapshot.state["folded_cloths"] == (["shirt"] if ready else [])
        assert ("surface_unavailable" in " ".join(result.stdout)) is (not ready)
        assert not any(
            e.kind == "stop_requested" for e in runtime.read_trace(run).events
        )
        assert (
            result.receipts[0].status == "completed"
        )  # Does NOT imply a usable plane.
        if not ready:
            # A later valid selection can use the SAME lease; unknown measurement
            # must not itself force a safety-stop/reacquire cycle.
            adapter.measurement = measure_surface(plane_points())
            recovered = await runner.run(
                source, device_id=device, lease_id=lease.lease_id, run_id=run
            )
            assert recovered.action_count == 2
            assert recovered.snapshot.state["folded_cloths"] == ["shirt"]
    finally:
        await runtime.aclose()
