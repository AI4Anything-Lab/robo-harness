from __future__ import annotations

import argparse
from types import SimpleNamespace as N
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
import pytest

from vibe.core.types import LLMChunk, LLMMessage, Role, StopInfo
from vibe.hardware_sim import lift_smoke


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reason",
    [
        "length",
        "max_tokens",
        "max_output_tokens",
        "incomplete",
        "content_filter",
        None,
        "stop",
    ],
)
async def test_smoke_dispatch_requires_complete_generation_and_uses_declared_caps(
    tmp_path, reason
):
    snapshot = N(
        state={"perception": {"points": []}, "recording_uri": None},
        model_dump_json=lambda: "{}",
    )
    adapter = N(_environment=N(sim=N(get_state=lambda: np.zeros(1))))
    report = N(status=N(value="failed"), model_dump=lambda **k: {"status": "failed"})
    runtime = N(
        discover=AsyncMock(return_value=[N(model_dump_json=lambda: "{}")]),
        connect=AsyncMock(return_value=snapshot),
        acquire_lease=AsyncMock(return_value=N(lease_id="fake")),
        arm=AsyncMock(),
        verify=AsyncMock(return_value=report),
        stop=AsyncMock(return_value=N(acknowledged=True)),
        observe=AsyncMock(return_value=snapshot),
        release_lease=AsyncMock(),
        aclose=AsyncMock(),
    )
    backend = MagicMock()
    backend.__aenter__ = AsyncMock(return_value=backend)
    backend.__aexit__ = AsyncMock(return_value=False)
    backend.complete = AsyncMock(
        return_value=LLMChunk(
            message=LLMMessage(role=Role.assistant, content="gripper_close()\n"),
            stop=StopInfo(reason=reason) if reason else None,
        )
    )
    runner = N(run=AsyncMock(return_value=N(task_outcome="not_verified")))
    config = N(
        get_active_model=lambda: N(name="fake"),
        get_provider_for_model=lambda model: None,
    )
    with (
        patch.object(lift_smoke, "RobosuiteSimulatorAdapter", return_value=adapter),
        patch.object(lift_smoke, "HardwareRuntime", return_value=runtime),
        patch.object(lift_smoke, "create_backend", return_value=backend),
        patch.object(
            lift_smoke, "HardwarePolicyRunner", return_value=runner
        ) as constructor,
    ):
        row = await lift_smoke._trial(
            config,
            directory=tmp_path / "trial",
            seed=1,
            library="off",
            viewer=False,
            prompt_version="v1",
        )
    runtime.aclose.assert_awaited_once()
    assert (tmp_path / "trial/response.txt").read_text() == "gripper_close()\n"
    if reason == "stop":
        runner.run.assert_awaited_once()
        assert constructor.call_args.kwargs == dict(
            artifact_dir=tmp_path / "trial/policies",
            max_statements=200,
            max_actions=50,
            max_loop_iterations=50,
            timeout_seconds=120,
        )
    else:
        runtime.acquire_lease.assert_not_awaited()
        runtime.arm.assert_not_awaited()
        runner.run.assert_not_awaited()
        assert row["status"] == "generation_rejected"
        assert row["error_code"]


@pytest.mark.asyncio
async def test_protocol_records_the_runner_limits(tmp_path):
    import json

    config = N(get_active_model=lambda: N(name="fake"))
    args = argparse.Namespace(
        output=tmp_path / "run", seed=1, pairs=1, viewer=False, prompt_version="v1"
    )
    trial = AsyncMock(
        return_value={"initial_state_sha256": "same", "initial_points_sha256": "same"}
    )
    with (
        patch.object(lift_smoke, "init_harness_files_manager"),
        patch.object(lift_smoke, "load_dotenv_values"),
        patch.object(
            lift_smoke,
            "build_default_orchestrator",
            AsyncMock(return_value=N(config=config)),
        ),
        patch.object(lift_smoke, "_trial", trial),
    ):
        await lift_smoke.run(args)
    protocol = json.loads((args.output / "protocol.json").read_text())
    assert protocol["protocol_version"] == "paired-lift-smoke/2"
    assert {
        "max_statements": protocol["max_statements"],
        "max_actions": protocol["max_actions"],
        "max_loop_iterations": protocol["max_loop_iterations"],
        "timeout_seconds": protocol["policy_timeout_seconds"],
    } == lift_smoke._POLICY_LIMITS
