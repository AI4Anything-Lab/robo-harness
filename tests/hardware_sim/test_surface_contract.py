from __future__ import annotations

import platform
import re
import sys
from typing import Any, cast

import pytest

from vibe.core.hardware import HardwareRuntime
from vibe.core.tools.base import InvokeContext, ToolError
from vibe.core.tools.builtins.robo import (
    RoboRunPolicy,
    RoboRunPolicyArgs,
    RoboRunPolicyConfig,
    RoboRunPolicyResult,
)
from vibe.core.tools.manager import ToolManager
from vibe.hardware_sim import RobosuiteSimulatorAdapter


@pytest.mark.asyncio
async def test_advertised_frame_example_runs_after_failed_policy_recovery(
    tmp_path, monkeypatch, build_config
):
    """Execute the model-visible example, including the historical recovery chain."""
    manager = ToolManager(lambda: build_config(), defer_mcp=True, cwd=tmp_path)
    prompt = next(
        s.description
        for s in manager.available_tool_specs()
        if s.name == "robo_run_policy"
    )
    example = re.search(r"只读帧元数据示例.*?```python\n(.*?)```", prompt, re.S)
    assert example is not None, (
        "The actual tool prompt must expose a runnable frame contract"
    )
    monkeypatch.setattr(sys, "platform", platform.system().lower())
    adapter = RobosuiteSimulatorAdapter(
        task="Stack", seed=4403, observation_mode="rgbd", show_viewer=False
    )
    runtime = HardwareRuntime(adapters=[adapter], trace_dir=tmp_path)
    device = "mujoco-panda-1"
    run = "frame-contract"
    ctx = InvokeContext(tool_call_id="frame", session_id=run, hardware_runtime=runtime)
    tool = RoboRunPolicy.from_config(lambda: RoboRunPolicyConfig(), cwd=tmp_path)

    async def execute(source, lease_id):
        return [
            event
            async for event in tool.run(
                RoboRunPolicyArgs(
                    device_id=device, lease_id=lease_id, code=source, run_id=run
                ),
                ctx,
            )
            if isinstance(event, RoboRunPolicyResult)
        ]

    try:
        manifest = (await runtime.discover())[0]
        surface = next(a for a in manifest.actions if a.name == "inspect_surface")
        assert 's["state"]["perception"]["surface_frame"]' in surface.description
        await runtime.connect(device, run_id=run)
        lease = await runtime.acquire_lease(device, owner="test", run_id=run)
        await runtime.arm(device, lease_id=lease.lease_id, run_id=run)
        before = await runtime.observe(device, run_id=run)
        frame = cast(dict[str, Any], before.state["perception"])["surface_frame"]
        result = (await execute(example[1], lease.lease_id))[0].policy
        assert result.action_count == 0
        assert result.stdout == [
            f"{before.sequence} {frame['frame_id']} {frame['image_size_wh']}"
        ]
        assert (
            result.snapshot.state["control_cycles_used"]
            == before.state["control_cycles_used"]
        )

        # The exact historical wrong path must fail before gripper_close, not
        # silently alias fields or continue physical execution.
        with pytest.raises(ToolError, match="Robo code policy failed") as failure:
            await execute(
                's = observe()\nprint(s["state"]["surface_frame"])\ngripper_close()',
                lease.lease_id,
            )
        assert "surface_frame" in str(failure.value)
        trace = runtime.read_trace(run).events
        assert any(e.kind == "stop_acknowledged" for e in trace)
        assert not any(e.kind == "command_started" for e in trace)
        with pytest.raises(ToolError) as stale:
            await execute(
                "inspect_surface(bbox_xyxy=[10,10,30,30], sequence=1)", lease.lease_id
            )
        assert "lease_required" in str(stale.value)

        # Apply the documented recovery using a NEW lease and fresh observation.
        lease2 = await runtime.acquire_lease(device, owner="test", run_id=run)
        assert lease2.lease_id != lease.lease_id
        await runtime.arm(device, lease_id=lease2.lease_id, run_id=run)
        recovered = (await execute(example[1], lease2.lease_id))[0].policy
        assert recovered.action_count == 0
        queried = (
            await execute(
                's = observe()\nr = inspect_surface(bbox_xyxy=[20,300,80,330], sequence=s["sequence"])\nprint(r["result"]["surface"]["source"]["sequence"])',
                lease2.lease_id,
            )
        )[0].policy
        assert queried.action_count == 1
        assert queried.receipts[0].status == "completed"
        assert (await runtime.stop(device, reason="test done", run_id=run)).acknowledged
        await runtime.release_lease(device, lease_id=lease2.lease_id, run_id=run)
    finally:
        await runtime.aclose()
