from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

from mcp.server.fastmcp import FastMCP
from pydantic import JsonValue

from vibe.core.hardware import HardwareCommand
from vibe.core.hardware.models import CommandReceipt, CommandStatus
from vibe.hardware_sim.adapter import RobosuiteSimulatorAdapter
from vibe.hardware_sim.models import SimulatorSettings


def create_server(adapter: RobosuiteSimulatorAdapter) -> FastMCP:
    server = FastMCP("Robo MuJoCo Simulator", log_level="WARNING")

    @server.tool(name="robo_devices", structured_output=True)
    async def list_devices() -> dict[str, Any]:
        devices = await adapter.discover()
        return {"devices": [device.model_dump(mode="json") for device in devices]}

    @server.tool(name="robo_connect", structured_output=True)
    async def connect(device_id: str) -> dict[str, Any]:
        return (await adapter.connect(device_id)).model_dump(mode="json")

    @server.tool(name="robo_arm", structured_output=True)
    async def arm(device_id: str) -> dict[str, Any]:
        return (await adapter.arm(device_id)).model_dump(mode="json")

    @server.tool(name="robo_disarm", structured_output=True)
    async def disarm(device_id: str) -> dict[str, Any]:
        return (await adapter.disarm(device_id)).model_dump(mode="json")

    @server.tool(name="robo_observe", structured_output=True)
    async def observe(device_id: str) -> dict[str, Any]:
        return (await adapter.observe(device_id)).model_dump(mode="json")

    @server.tool(name="robo_verify", structured_output=True)
    async def verify(
        device_id: str, criterion: str, parameters: dict[str, JsonValue] | None = None
    ) -> dict[str, Any]:
        return (
            await adapter.verify(device_id, criterion, parameters or {})
        ).model_dump(mode="json")

    @server.tool(name="robo_execute", structured_output=True)
    async def execute(
        command_id: str,
        device_id: str,
        lease_id: str,
        action: str,
        parameters: dict[str, JsonValue] | None = None,
    ) -> dict[str, Any]:
        command = HardwareCommand(
            command_id=command_id,
            device_id=device_id,
            lease_id=lease_id,
            action=action,
            parameters=parameters or {},
        )
        started_at = datetime.now(UTC)
        try:
            return (await adapter.execute(command)).model_dump(mode="json")
        except asyncio.CancelledError:
            task = asyncio.current_task()
            if task is not None and task.cancelling():
                raise
            # A device stop raises CancelledError from the control loop without
            # cancelling this MCP handler task. It still needs a terminal wire
            # reply, otherwise the client's serialized queue remains blocked.
            return CommandReceipt(
                command_id=command.command_id,
                device_id=command.device_id,
                status=CommandStatus.FAILED,
                started_at=started_at,
                completed_at=datetime.now(UTC),
                result={"cancelled": True},
                error="Command interrupted by device stop",
            ).model_dump(mode="json")

    @server.tool(name="robo_stop", structured_output=True)
    async def stop(device_id: str, reason: str) -> dict[str, Any]:
        return (await adapter.stop(device_id, reason)).model_dump(mode="json")

    @server.tool(name="robo_disconnect", structured_output=True)
    async def disconnect(device_id: str) -> dict[str, Any]:
        await adapter.disconnect(device_id)
        return {"ok": True}

    return server


def run_server(settings: SimulatorSettings) -> None:
    adapter = RobosuiteSimulatorAdapter(
        task=settings.task,
        show_viewer=not settings.headless,
        observation_mode=settings.observation_mode,
        geometry_library=settings.geometry_library,
        surface_inspection=settings.surface_inspection,
        posture_control=settings.posture_control,
        presentation=settings.presentation,
        seed=settings.seed,
        evidence_dir=settings.evidence_dir,
        recording_dir=settings.recording_dir,
        preview_path=settings.preview_path,
        max_control_cycles=settings.max_control_cycles,
    )
    try:
        create_server(adapter).run(transport="stdio")
    finally:
        asyncio.run(adapter.aclose())


__all__ = ["create_server", "run_server"]
