from __future__ import annotations

import asyncio
from pathlib import Path
import platform
import sys
from typing import Any, cast

import pytest

from tests.hardware_sim._env import simulator_rendering_env
from vibe.core.hardware import (
    HardwareCommand,
    HardwarePolicyRunner,
    HardwareRuntime,
    HardwareRuntimeError,
    MCPStdioDeviceAdapter,
)
from vibe.core.tools.mcp.pool import MCPConnectionPool
from vibe.hardware_sim import RobosuiteSimulatorAdapter


@pytest.mark.asyncio
async def test_policy_reads_table_without_motion_and_keeps_frame_provenance(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        sys,
        "platform",
        {"Darwin": "darwin", "Linux": "linux", "Windows": "win32"}[platform.system()],
    )
    adapter = RobosuiteSimulatorAdapter(
        task="NutAssembly",
        seed=2911,
        observation_mode="rgbd",
        geometry_library="off",
        show_viewer=False,
        evidence_dir=tmp_path / "evidence",
    )
    runtime = HardwareRuntime(adapters=[adapter], trace_dir=tmp_path)
    device = "mujoco-panda-1"
    try:
        manifest = (await runtime.discover())[0]
        action = next(a for a in manifest.actions if a.name == "inspect_surface")
        assert not action.destructive
        await runtime.connect(device, run_id="surfaces")
        lease = await runtime.acquire_lease(device, owner="test", run_id="surfaces")
        await runtime.arm(device, lease_id=lease.lease_id, run_id="surfaces")
        before = await runtime.observe(device, run_id="surfaces")
        runner = HardwarePolicyRunner(runtime, artifact_dir=tmp_path / "policies")
        result = await runner.run(
            's = observe()\nr = inspect_surface(bbox_xyxy=[205,250,300,310], reference_bbox_xyxy=[205,250,300,310], sequence=s["sequence"])\nr2 = inspect_surface(bbox_xyxy=[205,250,300,310], sequence=s["sequence"])\nprint(r2["result"]["surface"])',
            device_id=device,
            lease_id=lease.lease_id,
            run_id="surfaces",
        )
        assert result.action_count == 2
        assert len({r.command_id for r in result.receipts}) == 2
        assert len(result.receipts) == 2
        assert all(r.status == "completed" for r in result.receipts)
        report = cast(dict[str, Any], result.receipts[0].result["surface"])
        assert report["measurement"]["surface"]["status"] == "measured"
        assert report["region"]["feedback"]["next_step"] == "review_measured_patch"
        assert report["reference_region"]["feedback"]["valid_pixel_fraction"] == 1
        assert report["measurement"]["relative_height_m"] == pytest.approx(0, abs=1e-8)
        assert report["measurement"]["surface"]["plane"]["centroid_xyz"][
            2
        ] == pytest.approx(0.82, abs=0.002)
        assert report["source"]["sequence"] == before.sequence
        after = await runtime.observe(device, run_id="surfaces")
        a = cast(dict[str, Any], after.state["perception"])["surface_frame"]
        assert after.sequence == before.sequence
        assert a == report["source"]
        assert cast(dict[str, Any], result.receipts[1].result["surface"])["source"] == a
        repeated = await runner.run(
            f"inspect_surface(bbox_xyxy=[205,250,300,310], sequence={before.sequence})",
            device_id=device,
            lease_id=lease.lease_id,
            run_id="surfaces",
        )
        assert repeated.receipts[0].status == "completed"
        assert (
            cast(dict[str, Any], repeated.receipts[0].result["surface"])["source"] == a
        )
        assert a["simulation_time_s"] == report["source"]["simulation_time_s"]
        assert before.state["control_cycles_used"] == after.state["control_cycles_used"]
        assert before.state["joint_positions"] == after.state["joint_positions"]
        assert report["source"]["rgbd_uri"].endswith(".npz")
        assert report["measurement"]["support_contact"] == "unknown"
        assert (
            await runtime.stop(
                device, reason="surface test complete", run_id="surfaces"
            )
        ).acknowledged
        await runtime.release_lease(device, lease_id=lease.lease_id, run_id="surfaces")
    finally:
        await runtime.aclose()


@pytest.mark.asyncio
async def test_surface_query_preserves_guards_and_explains_stale_or_invalid_regions(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        sys,
        "platform",
        {"Darwin": "darwin", "Linux": "linux", "Windows": "win32"}[platform.system()],
    )
    adapter = RobosuiteSimulatorAdapter(
        task="Lift", observation_mode="rgbd", show_viewer=False
    )
    runtime = HardwareRuntime(adapters=[adapter], trace_dir=tmp_path)
    device = "mujoco-panda-1"
    try:
        initial = await runtime.connect(device, run_id="guards")
        lease = await runtime.acquire_lease(device, owner="test", run_id="guards")
        command = HardwareCommand(
            device_id=device,
            lease_id=lease.lease_id,
            action="inspect_surface",
            parameters={"sequence": initial.sequence, "bbox_xyxy": [10, 10, 50, 50]},
        )
        with pytest.raises(HardwareRuntimeError) as unarmed:
            await runtime.execute(command, run_id="guards")
        assert unarmed.value.code == "not_armed"
        armed = await runtime.arm(device, lease_id=lease.lease_id, run_id="guards")
        stale = await runtime.execute(command, run_id="guards")
        assert stale.status == "failed" and "Stale" in (stale.error or "")
        out_of_bounds = HardwareCommand(
            device_id=device,
            lease_id=lease.lease_id,
            action="inspect_surface",
            parameters={"sequence": armed.sequence, "bbox_xyxy": [300, 300, 500, 500]},
        )
        invalid = await runtime.execute(out_of_bounds, run_id="guards")
        assert invalid.status == "failed" and "inside the current image" in (
            invalid.error or ""
        )
        after = await runtime.observe(device, run_id="guards")
        assert armed.state["control_cycles_used"] == after.state["control_cycles_used"]
        assert armed.state["joint_positions"] == after.state["joint_positions"]
        assert (
            await runtime.stop(device, reason="guard test complete", run_id="guards")
        ).acknowledged
        await runtime.release_lease(device, lease_id=lease.lease_id, run_id="guards")
    finally:
        await runtime.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("interruption", ["cancel", "stop", "disconnect"])
async def test_cancelling_read_only_computation_does_not_publish_a_completed_query(
    monkeypatch, interruption
):
    monkeypatch.setattr(
        sys,
        "platform",
        {"Darwin": "darwin", "Linux": "linux", "Windows": "win32"}[platform.system()],
    )
    adapter = RobosuiteSimulatorAdapter(observation_mode="rgbd", show_viewer=False)
    device = "mujoco-panda-1"
    try:
        await adapter.connect(device)
        before = await adapter.arm(device)
        task = asyncio.create_task(
            adapter.execute(
                HardwareCommand(
                    device_id=device,
                    lease_id="adapter-boundary-test",
                    action="inspect_surface",
                    parameters={
                        "sequence": before.sequence,
                        "bbox_xyxy": [0, 0, 384, 384],
                    },
                )
            )
        )
        # The adapter's first suspension is its pure CPU computation off-thread.
        await asyncio.sleep(0)
        if interruption == "cancel":
            task.cancel()
        elif interruption == "stop":
            assert (await adapter.stop(device, "concurrent stop")).acknowledged
        else:
            await adapter.disconnect(device)
        with pytest.raises(asyncio.CancelledError):
            await task
        if interruption == "cancel":
            after = await adapter.observe(device)
            assert after.sequence == before.sequence
            assert (
                after.state["control_cycles_used"]
                == before.state["control_cycles_used"]
            )
            assert after.state["joint_positions"] == before.state["joint_positions"]
            assert (await adapter.stop(device, "cancel test complete")).acknowledged
    finally:
        await adapter.aclose()


@pytest.mark.asyncio
@pytest.mark.timeout(30)
async def test_surface_query_crosses_stdio_mcp_and_refreshes_after_motion(tmp_path):
    pool = MCPConnectionPool()
    adapter = MCPStdioDeviceAdapter(
        adapter_id="robo-mujoco",
        command=[sys.executable, "-m", "vibe.hardware_sim.entrypoint"],
        pool=pool,
        env={
            **simulator_rendering_env(),
            "ROBO_SIM_HEADLESS": "1",
            "ROBO_SIM_GEOMETRY_LIBRARY": "off",
            "ROBO_SIM_OBSERVATION_MODE": "rgbd",
            "ROBO_EVIDENCE_DIR": str(tmp_path / "evidence"),
        },
        cwd=str(Path.cwd()),
        startup_timeout_sec=20,
        tool_timeout_sec=20,
    )
    runtime = HardwareRuntime(adapters=[adapter], trace_dir=tmp_path)
    device = "mujoco-panda-1"
    try:
        await runtime.connect(device, run_id="mcp-surfaces")
        lease = await runtime.acquire_lease(device, owner="test", run_id="mcp-surfaces")
        before = await runtime.arm(
            device, lease_id=lease.lease_id, run_id="mcp-surfaces"
        )
        query = HardwareCommand(
            device_id=device,
            lease_id=lease.lease_id,
            action="inspect_surface",
            parameters={"sequence": before.sequence, "bbox_xyxy": [0, 0, 80, 80]},
        )
        receipt = await runtime.execute(query, run_id="mcp-surfaces")
        assert receipt.status == "completed"
        feedback = cast(dict[str, Any], receipt.result["surface"])["region"]["feedback"]
        assert feedback["version"] == "surface-selection-v1"
        assert len(feedback["subregions"]) <= 4
        source = cast(dict[str, Any], receipt.result["surface"])["source"]
        assert (
            source == cast(dict[str, Any], before.state["perception"])["surface_frame"]
        )
        again = await runtime.execute(
            query.model_copy(update={"command_id": "second-surface-query"}),
            run_id="mcp-surfaces",
        )
        assert again.status == "completed"
        assert cast(dict[str, Any], again.result["surface"])["source"] == source
        assert (
            await runtime.observe(device, run_id="mcp-surfaces")
        ).sequence == before.sequence
        await runtime.execute(
            HardwareCommand(
                device_id=device,
                lease_id=lease.lease_id,
                action="move_cartesian",
                parameters={"delta_xyz": [0, 0, 0], "steps": 1},
            ),
            run_id="mcp-surfaces",
        )
        stale = await runtime.execute(query, run_id="mcp-surfaces")
        assert stale.status == "failed" and "Stale" in (stale.error or "")
        fresh = await runtime.observe(device, run_id="mcp-surfaces")
        next_frame = cast(dict[str, Any], fresh.state["perception"])["surface_frame"]
        assert next_frame["frame_id"] != source["frame_id"]
        assert next_frame["simulation_time_s"] > source["simulation_time_s"]
        assert next_frame["control_cycles_used"] == source["control_cycles_used"] + 1
        assert (
            await runtime.stop(
                device, reason="mcp test complete", run_id="mcp-surfaces"
            )
        ).acknowledged
        await runtime.release_lease(
            device, lease_id=lease.lease_id, run_id="mcp-surfaces"
        )
    finally:
        await runtime.aclose()
        await pool.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("transition", ["move", "home", "stop", "disarm", "reconnect"])
async def test_surface_sequence_reuse_ends_at_state_change(monkeypatch, transition):
    monkeypatch.setattr(
        sys,
        "platform",
        {"Darwin": "darwin", "Linux": "linux", "Windows": "win32"}[platform.system()],
    )
    adapter = RobosuiteSimulatorAdapter(observation_mode="rgbd", show_viewer=False)
    device = "mujoco-panda-1"
    try:
        await adapter.connect(device)
        before = await adapter.arm(device)
        query = HardwareCommand(
            device_id=device,
            lease_id="adapter-boundary-test",
            action="inspect_surface",
            parameters={"sequence": before.sequence, "bbox_xyxy": [10, 10, 50, 50]},
        )
        assert (await adapter.execute(query)).status == "completed"
        if transition in {"move", "home"}:
            await adapter.execute(
                HardwareCommand(
                    device_id=device,
                    lease_id="adapter-boundary-test",
                    action="home" if transition == "home" else "move_cartesian",
                    parameters={}
                    if transition == "home"
                    else {"delta_xyz": [0, 0, 0], "steps": 1},
                )
            )
        elif transition == "stop":
            assert (await adapter.stop(device, "invalidate frame")).acknowledged
            await adapter.arm(device)
        elif transition == "disarm":
            await adapter.disarm(device)
            await adapter.arm(device)
        else:
            await adapter.disconnect(device)
            await adapter.connect(device)
            await adapter.arm(device)
        stale = await adapter.execute(query)
        assert stale.status == "failed" and "Stale" in (stale.error or "")
        fresh = await adapter.observe(device)
        assert fresh.sequence > before.sequence
        current = query.model_copy(
            update={"parameters": {**query.parameters, "sequence": fresh.sequence}}
        )
        assert (await adapter.execute(current)).status == "completed"
        assert (await adapter.stop(device, "test complete")).acknowledged
    finally:
        await adapter.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("task", "seed", "boxes", "references"),
    [
        (
            "Stack",
            3012,
            [[185, 264, 194, 268], [160, 262, 171, 268]],
            [[150, 296, 210, 312]] * 2,
        ),
        (
            "NutAssembly",
            3013,
            [[356, 184, 370, 212], [148, 176, 180, 186]],
            [[290, 190, 335, 235], [50, 185, 95, 230]],
        ),
    ],
)
async def test_model_selected_region_pairs_reuse_one_observation(
    tmp_path, monkeypatch, task, seed, boxes, references
):
    """Replay ROI/loop patterns from saved CLI failures; not autonomous success."""
    monkeypatch.setattr(
        sys,
        "platform",
        {"Darwin": "darwin", "Linux": "linux", "Windows": "win32"}[platform.system()],
    )
    adapter = RobosuiteSimulatorAdapter(
        task=task,
        seed=seed,
        observation_mode="rgbd",
        geometry_library="off",
        show_viewer=False,
        evidence_dir=tmp_path / "evidence",
    )
    runtime = HardwareRuntime(adapters=[adapter], trace_dir=tmp_path)
    device = "mujoco-panda-1"
    try:
        await runtime.connect(device, run_id="replay")
        lease = await runtime.acquire_lease(device, owner="replay", run_id="replay")
        before = await runtime.arm(device, lease_id=lease.lease_id, run_id="replay")
        runner = HardwarePolicyRunner(runtime, artifact_dir=tmp_path / "policies")
        result = await runner.run(
            's = observe()\nseq = s["sequence"]\n'
            f"boxes = {boxes}\nrefs = {references}\n"
            "for i in range(2):\n"
            "    r = inspect_surface(bbox_xyxy=boxes[i], sequence=seq, reference_bbox_xyxy=refs[i])\n"
            '    print(r["result"]["surface"])',
            device_id=device,
            lease_id=lease.lease_id,
            run_id="replay",
        )
        assert result.action_count == 2
        assert len(result.receipts) == 2
        assert all(r.status == "completed" for r in result.receipts)
        sources = [
            cast(dict[str, Any], r.result["surface"])["source"] for r in result.receipts
        ]
        assert sources[0] == sources[1]
        assert (
            sources[0]
            == cast(dict[str, Any], before.state["perception"])["surface_frame"]
        )
        after = await runtime.observe(device, run_id="replay")
        assert after.sequence == before.sequence
        assert after.state["control_cycles_used"] == 0
        assert after.state["joint_positions"] == before.state["joint_positions"]
        assert (
            await runtime.stop(device, reason="replay complete", run_id="replay")
        ).acknowledged
        await runtime.release_lease(device, lease_id=lease.lease_id, run_id="replay")
    finally:
        await runtime.aclose()
