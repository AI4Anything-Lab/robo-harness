from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.conftest import build_test_agent_loop, build_test_vibe_config
from tests.mock.utils import mock_llm_chunk
from tests.stubs.fake_backend import FakeBackend
from vibe.core.agents.models import BuiltinAgentName
from vibe.core.types import FunctionCall, ToolCall, ToolResultEvent


@pytest.mark.asyncio
@pytest.mark.parametrize("contact", [1, 1.0, {"nested": [1]}, True])
async def test_feedback_preserves_json_types(tmp_path, contact):
    from vibe.core.hardware import (
        DeterministicSimulatorAdapter,
        HardwarePolicyRunner,
        HardwareRuntime,
    )
    from vibe.core.hardware.models import DeviceSnapshot
    from vibe.core.tools.builtins.robo import (
        RoboRunPolicy,
        RoboRunPolicyConfig,
        RoboRunPolicyResult,
    )

    class CachedFrameAdapter(DeterministicSimulatorAdapter):
        cached_frame: DeviceSnapshot | None = None
        reads = 0

        async def observe(self, device_id: str) -> DeviceSnapshot:
            if self.cached_frame is None:
                self.cached_frame = await super().observe(device_id)
            output = self.cached_frame.model_dump(mode="json")
            original = {"nested": [True]} if isinstance(contact, dict) else True
            output["state"]["contact"] = original if self.reads == 0 else contact
            self.reads += 1
            return DeviceSnapshot.model_validate(output)

    runtime = HardwareRuntime(
        adapters=[CachedFrameAdapter()], trace_dir=tmp_path / "trace"
    )
    try:
        await runtime.connect("sim-arm-1", run_id="test")
        lease = await runtime.acquire_lease("sim-arm-1", owner="test", run_id="test")
        await runtime.arm("sim-arm-1", lease_id=lease.lease_id, run_id="test")
        result = await HardwarePolicyRunner(
            runtime, artifact_dir=tmp_path / "policies"
        ).run(
            "observe()", device_id="sim-arm-1", lease_id=lease.lease_id, run_id="test"
        )
        tool = RoboRunPolicy.from_config(lambda: RoboRunPolicyConfig(), cwd=tmp_path)
        feedback = json.loads(tool.get_result_text(RoboRunPolicyResult(policy=result)))
        step = feedback["policy"]["steps"][0]
        restored = (
            feedback["policy"]["snapshot"] if "output_ref" in step else step["output"]
        )
        assert json.dumps(restored, sort_keys=True) == json.dumps(
            result.steps[0].output, sort_keys=True
        )
        assert ("output_ref" in step) is (contact is True)
    finally:
        await runtime.aclose()


@pytest.mark.asyncio
async def test_model_feedback_deduplicates_steps_but_preserves_full_evidence(tmp_path):
    backend = FakeBackend([])
    agent = build_test_agent_loop(
        config=build_test_vibe_config(enabled_tools=["robo_run_policy"]),
        backend=backend,
        agent_name=BuiltinAgentName.AUTO_APPROVE,
    )
    runtime = agent.hardware_runtime
    try:
        await runtime.connect("sim-arm-1", run_id="test")
        lease = await runtime.acquire_lease("sim-arm-1", owner="test", run_id="test")
        await runtime.arm("sim-arm-1", lease_id=lease.lease_id, run_id="test")
        code = 'before = observe()\nfold_cloth(cloth="shirt")\nreport = verify("cloth_folded", cloth="shirt")\nprint(report["status"])'
        agent.backend = FakeBackend([
            [
                mock_llm_chunk(
                    tool_calls=[
                        ToolCall(
                            id="policy",
                            index=0,
                            function=FunctionCall(
                                name="robo_run_policy",
                                arguments=json.dumps({
                                    "device_id": "sim-arm-1",
                                    "lease_id": lease.lease_id,
                                    "code": code,
                                }),
                            ),
                        )
                    ]
                )
            ],
            [mock_llm_chunk(content="Done")],
        ])
        events = [e async for e in agent.act("Fold the shirt")]
        event = next(e for e in events if isinstance(e, ToolResultEvent))
        assert event.error is None
        assert event.result is not None
        full = event.result.model_dump(mode="json")["policy"]
        message = next(
            m
            for m in agent.messages
            if m.role == "tool" and m.name == "robo_run_policy"
        )
        assert message.content is not None
        feedback = json.loads(message.content)
        assert feedback["feedback_contract"] == "robo-policy-feedback-v1"
        compact = feedback["policy"]
        for key in ["snapshot", "report", "receipts", "stdout", "task_outcome"]:
            assert compact[key] == full[key]
        assert "source" not in compact
        assert len(compact["steps"]) == len(full["steps"])
        for original, projected in zip(full["steps"], compact["steps"], strict=True):
            if "output_ref" in projected:
                value = feedback
                for key in projected["output_ref"].removeprefix("#/").split("/"):
                    value = value[int(key)] if isinstance(value, list) else value[key]
                assert value == original["output"]
            else:
                assert projected == original
        assert full["steps"][0]["output"]
        assert message.tool_result is not None
        saved_policy = message.tool_result.output["policy"]
        assert isinstance(saved_policy, dict)
        assert saved_policy["steps"] == full["steps"]
        source = Path(full["source_uri"].removeprefix("file://"))
        assert source.read_text() == code
        assert (
            json.loads(source.with_suffix(".json").read_text())["steps"]
            == full["steps"]
        )
    finally:
        await agent.aclose()


@pytest.mark.asyncio
async def test_feedback_retains_unique_outputs_across_retention_windows(tmp_path):
    from vibe.core.hardware import HardwarePolicyRunner, HardwareRuntime
    from vibe.core.tools.builtins.robo import (
        RoboRunPolicy,
        RoboRunPolicyConfig,
        RoboRunPolicyResult,
    )

    runtime = HardwareRuntime.simulated(trace_dir=tmp_path / "trace")
    try:
        await runtime.connect("sim-arm-1", run_id="test")
        lease = await runtime.acquire_lease("sim-arm-1", owner="test", run_id="test")
        await runtime.arm("sim-arm-1", lease_id=lease.lease_id, run_id="test")
        result = await HardwarePolicyRunner(
            runtime, artifact_dir=tmp_path / "policies"
        ).run(
            'verify("cloth_folded", cloth="shirt")\nfor i in range(51):\n    home()\nstop("test cleanup")',
            device_id="sim-arm-1",
            lease_id=lease.lease_id,
            run_id="test",
        )
        tool = RoboRunPolicy.from_config(lambda: RoboRunPolicyConfig(), cwd=tmp_path)
        feedback = json.loads(tool.get_result_text(RoboRunPolicyResult(policy=result)))
        full = result.model_dump(mode="json")
        assert len(full["receipts"]) == 50
        assert len([s for s in full["steps"] if s["kind"] == "action"]) == 51
        for original, projected in zip(
            full["steps"], feedback["policy"]["steps"], strict=True
        ):
            if "output_ref" in projected:
                value = feedback
                for key in projected["output_ref"].removeprefix("#/").split("/"):
                    value = value[int(key)] if isinstance(value, list) else value[key]
                assert value == original["output"]
            else:
                assert projected == original
        stop = next(s for s in feedback["policy"]["steps"] if s["kind"] == "stop")
        assert stop["output"]["acknowledged"] is True
    finally:
        await runtime.aclose()
