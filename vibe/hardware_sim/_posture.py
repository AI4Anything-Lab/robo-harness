"""Bounded robot-only kinematics for the native OSC nullspace reference."""

from __future__ import annotations

from functools import cache
import time
from typing import Any

from vibe.hardware_sim.models import TargetMoveParameters


@cache
def load_solver() -> tuple[Any, Any]:
    """Keep the optional SciPy import out of the bounded pose search."""
    from scipy.optimize import least_squares
    from scipy.spatial.transform import Rotation

    return least_squares, Rotation


class _SearchExpired(Exception):
    pass


def joint_reference(
    model: Any,
    *,
    position_indexes: list[int],
    joint_indexes: list[int],
    site_id: int,
    robot_positions: Any,
    request: TargetMoveParameters,
    deadline: float,
) -> list[float] | None:
    """Return a feasible posture hint, never a motion or a collision-free plan.

    Uses a private MjData initialized from model defaults and robot joints only.
    Object poses, contacts and task scores are not inputs. The real controller
    must still reach and settle at the exact requested Cartesian/orientation goal.
    """
    import mujoco

    mujoco_module: Any = mujoco
    import numpy as np

    least_squares, Rotation = load_solver()
    if request.target_yaw_rad is None or time.monotonic() >= deadline:
        return None
    data = mujoco_module.MjData(model)
    start = np.array(robot_positions, copy=True)
    bounds = model.jnt_range[joint_indexes]
    lower, upper = bounds[:, 0] + 0.02, bounds[:, 1] - 0.02
    yaw = request.target_yaw_rad
    c, s = np.cos(yaw), np.sin(yaw)
    target_rotation = np.array([[c, s, 0.0], [s, -c, 0.0], [0.0, 0.0, -1.0]])
    best: list[float] | None = None
    best_cost = float("inf")

    def residual(q: Any) -> Any:
        nonlocal best, best_cost
        if time.monotonic() >= deadline:
            raise _SearchExpired
        data.qpos[position_indexes] = q
        mujoco_module.mj_forward(model, data)
        position_error = data.site_xpos[site_id] - np.asarray(request.target_xyz)
        rotation_error = Rotation.from_matrix(
            target_rotation @ data.site_xmat[site_id].reshape(3, 3).T
        ).as_rotvec()
        cost = float(
            np.linalg.norm(position_error) + 0.2 * np.linalg.norm(rotation_error)
        )
        if (
            cost < best_cost
            and np.all(np.abs(position_error) < request.tolerance_xyz)
            and np.linalg.norm(rotation_error) < request.tolerance_orientation_rad
        ):
            best, best_cost = q.tolist(), cost
        return np.r_[position_error, rotation_error * 0.2, (q - start) * 0.0001]

    try:
        least_squares(
            residual,
            np.clip(start, lower + 1e-6, upper - 1e-6),
            bounds=(lower, upper),
            max_nfev=180,
            ftol=1e-9,
            xtol=1e-9,
            gtol=1e-9,
        )
    except _SearchExpired:
        pass
    return best
