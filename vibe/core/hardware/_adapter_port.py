from __future__ import annotations

from typing import Protocol

from pydantic import JsonValue

from vibe.core.hardware.models import (
    CommandReceipt,
    DeviceCapabilityManifest,
    DeviceSnapshot,
    HardwareCommand,
    StopReceipt,
    VerificationReport,
)


class DeviceAdapter(Protocol):
    """Async drivers must yield and propagate cancellation during teardown.

    Runtime bounds each shutdown stop, task join, disconnect and close using
    its stop timeout. This cannot preempt blocking synchronous code or a driver
    that suppresses cancellation; such drivers need process isolation.
    """

    @property
    def adapter_id(self) -> str: ...

    async def discover(self) -> list[DeviceCapabilityManifest]: ...

    async def connect(self, device_id: str) -> DeviceSnapshot: ...

    async def arm(self, device_id: str) -> DeviceSnapshot: ...

    async def disarm(self, device_id: str) -> DeviceSnapshot: ...

    async def observe(self, device_id: str) -> DeviceSnapshot: ...

    async def verify(
        self, device_id: str, criterion: str, parameters: dict[str, JsonValue]
    ) -> VerificationReport: ...

    async def execute(self, command: HardwareCommand) -> CommandReceipt: ...

    async def stop(self, device_id: str, reason: str) -> StopReceipt: ...

    async def disconnect(self, device_id: str) -> None: ...

    async def aclose(self) -> None: ...


__all__ = ["DeviceAdapter"]
