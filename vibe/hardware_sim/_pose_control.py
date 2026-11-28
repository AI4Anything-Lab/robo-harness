"""Optional top-down gripper pose, based only on robot proprioception."""

from __future__ import annotations

import math
from typing import Any

_QUATERNION_SIZE = 4


def top_down_error(yaw: float, quaternion_xyzw: list[float]) -> Any:
    """World rotation vector; grip-site local X is the parallel-jaw closing axis."""
    import numpy as np
    from scipy.spatial.transform import Rotation

    if len(quaternion_xyzw) != _QUATERNION_SIZE or not all(
        map(math.isfinite, quaternion_xyzw)
    ):
        raise ValueError("Invalid end-effector quaternion")
    current = Rotation.from_quat(quaternion_xyzw).as_matrix()
    c, s = math.cos(yaw), math.sin(yaw)
    target = np.array([[c, s, 0.0], [s, -c, 0.0], [0.0, 0.0, -1.0]])
    return Rotation.from_matrix(target @ current.T).as_rotvec()
