from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, Mock

import pytest

from vibe.core.hardware.models import CommandReceipt
from vibe.hardware_sim.adapter import RobosuiteSimulatorAdapter
from vibe.hardware_sim.server import create_server


@pytest.mark.asyncio
async def test_device_stop_returns_failed_mcp_reply_instead_of_abandoning_request():
    adapter = Mock(spec=RobosuiteSimulatorAdapter)
    adapter.execute = AsyncMock(side_effect=asyncio.CancelledError)
    server = create_server(adapter)
    _, result = await server.call_tool(
        "robo_execute",
        {
            "command_id": "move-1",
            "device_id": "panda",
            "lease_id": "lease-1",
            "action": "move_to",
            "parameters": {"target_xyz": [0, 0, 1]},
        },
    )
    receipt = CommandReceipt.model_validate(result)
    assert receipt.status == "failed"
    assert receipt.command_id == "move-1"
    assert receipt.result["cancelled"] is True
    assert receipt.error is not None and "stop" in receipt.error


@pytest.mark.asyncio
async def test_mcp_handler_task_cancellation_still_propagates():
    started = asyncio.Event()

    async def execute(command):
        started.set()
        await asyncio.Event().wait()

    adapter = Mock(spec=RobosuiteSimulatorAdapter)
    adapter.execute = execute
    server = create_server(adapter)
    task = asyncio.create_task(
        server.call_tool(
            "robo_execute",
            {
                "command_id": "move-1",
                "device_id": "panda",
                "lease_id": "lease-1",
                "action": "move_to",
            },
        )
    )
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
