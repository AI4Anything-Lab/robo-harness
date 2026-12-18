from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import math
import time

from vibe.hardware_sim.models import (
    MotionReason,
    TargetMoveParameters,
    TargetMoveReport,
)

Position = tuple[float, float, float]


_STALL_SECONDS = 2.5


async def _advance_with_feedback(
    advance: Callable[[Position], Awaitable[None]],
    error: Position,
    timeout: float | None,
) -> bool:
    if timeout is None:
        await advance(error)
        return True
    try:
        async with asyncio.timeout(timeout):
            await advance(error)
    except TimeoutError:
        return False
    return True


def _in_tolerance(
    request: TargetMoveParameters, error: Position, angle: float | None
) -> bool:
    return (angle is None or abs(angle) < request.tolerance_orientation_rad) and all(
        abs(e) < tolerance
        for e, tolerance in zip(error, request.tolerance_xyz, strict=True)
    )


class _Progress:
    """Require a new best measured pose, not just displacement or oscillation."""

    def __init__(self, period: float) -> None:
        self.period = period
        self.best = math.inf
        self.flat_seconds = 0.0

    def stalled(
        self, request: TargetMoveParameters, error: Position, angle: float | None
    ) -> bool:
        # Compare translation and rotation in units of the requested tolerances.
        residuals = [
            abs(x) / tol for x, tol in zip(error, request.tolerance_xyz, strict=True)
        ]
        if angle is not None:
            residuals.append(abs(angle) / request.tolerance_orientation_rad)
        if not all(map(math.isfinite, residuals)):
            raise ValueError("Invalid pose feedback")
        score = math.hypot(*(max(0.0, r - 1) for r in residuals))
        if score < self.best - 0.002:
            self.best = score
            self.flat_seconds = 0.0
        else:
            self.flat_seconds += self.period
        return self.flat_seconds >= _STALL_SECONDS


async def run_target_motion(
    request: TargetMoveParameters,
    *,
    position: Callable[[], Position],
    advance: Callable[[Position], Awaitable[None]],
    cycles_used: Callable[[], int],
    cycles_remaining: Callable[[], int | None],
    stopped: Callable[[], bool],
    finish: Callable[[TargetMoveReport], None],
    interactive_period: float | None = None,
    orientation_error: Callable[[], float] | None = None,
    prepare: Callable[[], Awaitable[None]] | None = None,
) -> TargetMoveReport:
    """Feedback between control periods; never swallow caller cancellation."""
    if request.target_yaw_rad is not None and orientation_error is None:
        raise ValueError("Requested orientation requires orientation feedback")
    start = time.monotonic()
    progress = _Progress(interactive_period) if interactive_period is not None else None
    deadline = math.inf if progress else start + request.timeout_seconds
    first_cycle = cycles_used()
    settled = 0
    reason: MotionReason = "error"
    try:
        if prepare is not None and not stopped() and cycles_remaining() != 0:
            await prepare()
        while progress is not None or cycles_used() - first_cycle < request.max_steps:
            if stopped():
                raise asyncio.CancelledError
            if time.monotonic() >= deadline:
                reason = "time_limit"
                break
            remaining = cycles_remaining()
            if remaining is not None and remaining <= 0:
                reason = "cycle_budget"
                break
            if not await _advance_with_feedback(
                advance,
                _error(request.target_xyz, position()),
                request.timeout_seconds if progress else None,
            ):
                reason = "observation_timeout"
                break
            if stopped():
                raise asyncio.CancelledError
            if time.monotonic() >= deadline:
                reason = "time_limit"
                break
            error = _error(request.target_xyz, position())
            angle = (
                orientation_error()
                if request.target_yaw_rad is not None and orientation_error is not None
                else None
            )
            within = _in_tolerance(request, error, angle)
            if progress and progress.stalled(request, error, angle):
                reason = "stalled"
                break
            settled = settled + 1 if within else 0
            if settled >= request.settle_steps:
                reason = "reached"
                break
        else:
            reason = "step_limit"
    except asyncio.CancelledError:
        reason = "cancelled"
        raise
    finally:
        current = position()
        error = _error(request.target_xyz, current)
        report = TargetMoveReport(
            reached=reason == "reached",
            reason=reason,
            target_xyz=request.target_xyz,
            position_xyz=current,
            error_xyz=error,
            error_max_m=max(map(abs, error)),
            cycles=cycles_used() - first_cycle,
            settled_cycles=settled,
            elapsed_seconds=time.monotonic() - start,
            trace_uri=None,
            target_yaw_rad=request.target_yaw_rad,
            orientation_error_rad=orientation_error()
            if orientation_error is not None
            else None,
        )
        finish(report)
    return report


def _error(target: Position, current: Position) -> Position:
    return (target[0] - current[0], target[1] - current[1], target[2] - current[2])
