"""Display-only Panda Stack frames. No scene data is fed back to the actor."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class OrbitCapture:
    """Keep qpos snapshots until shutdown, then extract poses on private data."""

    model: Any = None
    frames: list[Any] = field(default_factory=list)
    failed: bool = False

    def record(self, simulation: Any) -> None:
        if self.failed:
            return
        try:
            raw = simulation.model._model
            if self.model is None:
                self.model = raw
            if self.model is not raw:
                raise ValueError("Model changed during capture")
            self.frames.append(simulation.data.qpos.copy())
        except Exception:
            self.failed = True
            self.frames.clear()
            self.model = None

    def poses(self, names: list[str]) -> Any:
        import mujoco
        import numpy as np

        if self.failed or not self.frames or self.model is None:
            raise ValueError("No complete scene capture")
        mj: Any = mujoco
        data = mj.MjData(self.model)
        ids = [self.model.body(name).id for name in names]
        poses = np.empty((len(self.frames), len(ids), 7), dtype="<f4")
        for index, frame in enumerate(self.frames):
            data.qpos[:] = frame
            # Only rigid bodies derived from qpos are exported. The two
            # non-physical viewer targets use mocap and are not part of the arm.
            mj.mj_kinematics(self.model, data)
            poses[index, :, :3] = data.xpos[ids]
            poses[index, :, 3:] = data.xquat[ids][:, [1, 2, 3, 0]]
        if not np.isfinite(poses).all():
            raise ValueError("Non-finite replay poses")
        return poses
