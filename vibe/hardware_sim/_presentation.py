"""Display-only industrial styling and exact state recording, never actor input."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, BinaryIO
from uuid import uuid4


class SceneRecorder:
    """Record a model plus qpos/mocap frames without changing simulator state."""

    def __init__(self, directory: Path, frequency: int) -> None:
        self.directory = directory / f"scene-{uuid4().hex}"
        self.directory.mkdir(parents=True)
        self.frequency = frequency
        self.frames = 0
        self.width = 0
        self._stream: BinaryIO | None = None
        self._dimensions: tuple[int, int] | None = None

    def write(self, model: Any, data: Any) -> None:
        import mujoco

        mujoco_module: Any = mujoco
        import numpy as np

        raw = getattr(model, "_model", model)
        if self._stream is None:
            mujoco_module.mj_saveModel(raw, str(self.directory / "scene.mjb"))
            self._dimensions = (raw.nq, raw.nmocap)
            self.width = raw.nq + raw.nmocap * 7
            self._stream = (self.directory / "states.f64").open("wb")
        if self._dimensions != (raw.nq, raw.nmocap):
            raise ValueError("Presentation model dimensions changed")
        values = np.r_[
            data.qpos, data.mocap_pos.reshape(-1), data.mocap_quat.reshape(-1)
        ]
        self._stream.write(np.asarray(values, dtype="<f8").tobytes())
        self.frames += 1

    def close(self) -> None:
        if self._stream is not None:
            self._stream.close()
            self._stream = None
        (self.directory / "metadata.json").write_text(
            json.dumps(
                {
                    "version": "robo-presentation-state-v1",
                    "frames": self.frames,
                    "width": self.width,
                    "frequency": self.frequency,
                    "purpose": "display only; not actor perception or autonomous replay",
                },
                indent=2,
            )
            + "\n"
        )


def style_model(model: Any) -> None:
    """Style a PRIVATE render model. Never pass the physics/actor model here."""
    import mujoco

    mujoco_module: Any = mujoco

    for index in range(model.ngeom):
        name = (
            mujoco_module.mj_id2name(model, mujoco_module.mjtObj.mjOBJ_GEOM, index)
            or ""
        )
        color = None
        if name == "floor":
            color = (0.055, 0.075, 0.095, 1.0)
        elif name.startswith("wall_"):
            color = (0.09, 0.12, 0.16, 1.0)
        elif "table" in name:
            color = (0.19, 0.24, 0.29, 1.0)
        elif "SquareNut" in name:
            color = (0.82, 0.87, 0.93, 1.0)
        elif "peg1" in name:
            color = (0.30, 0.65, 0.78, 1.0)
        elif "peg2" in name:
            color = (0.30, 0.36, 0.43, 1.0)
        if color is not None:
            model.geom_matid[index] = -1
            model.geom_rgba[index] = color
    model.vis.headlight.ambient[:] = (0.3, 0.3, 0.3)
    model.vis.headlight.diffuse[:] = (0.75, 0.8, 0.85)
    model.vis.headlight.specular[:] = (0.35, 0.35, 0.35)


def configure_camera(camera: Any) -> None:
    camera.lookat[:] = [-0.15, 0.02, 0.96]
    camera.distance = 2.65
    camera.azimuth = 135
    camera.elevation = -27


def decorate_scene(scene: Any) -> None:
    """Non-physical viewer geoms: plinth, gantry, lighting and safety markings."""
    import mujoco

    mujoco_module: Any = mujoco
    import numpy as np

    def box(
        position: tuple[float, float, float],
        size: tuple[float, float, float],
        color: tuple[float, float, float, float],
    ) -> None:
        if scene.ngeom >= scene.maxgeom:
            return
        geom = scene.geoms[scene.ngeom]
        mujoco_module.mjv_initGeom(
            geom,
            mujoco_module.mjtGeom.mjGEOM_BOX,
            np.array(size),
            np.array(position),
            np.eye(3).reshape(-1),
            np.array(color),
        )
        geom.category = mujoco_module.mjtCatBit.mjCAT_DECOR
        geom.segid = -1
        scene.ngeom += 1

    dark = (0.07, 0.10, 0.14, 1.0)
    steel = (0.25, 0.32, 0.40, 1.0)
    cyan = (0.1, 0.75, 0.88, 1.0)
    yellow = (0.95, 0.67, 0.12, 1.0)
    box((0, 0, 0.38), (0.42, 0.55, 0.36), dark)
    box((0, -0.555, 0.72), (0.40, 0.006, 0.014), cyan)
    # Gantry behind the workcell, outside the manipulation area.
    for y in (-0.74, 0.74):
        box((-0.98, y, 0.9), (0.035, 0.035, 0.90), steel)
        box((-0.985, y, 0.92), (0.04, 0.007, 0.75), cyan)
    box((-0.98, 0, 1.80), (0.035, 0.78, 0.035), steel)
    box((-0.975, 0, 1.76), (0.04, 0.62, 0.008), cyan)
    # A rear utility cabinet and floor hazard markings; no invented safety state.
    box((-1.12, 0.0, 0.65), (0.10, 0.57, 0.64), dark)
    for y in (-0.45, -0.15, 0.15, 0.45):
        box((-1.005, y, 0.70), (0.006, 0.12, 0.44), steel)
    for x in np.arange(-0.7, 0.8, 0.12):
        box((float(x), -0.85, 0.003), (0.036, 0.035, 0.003), yellow)
        box((float(x), 0.85, 0.003), (0.036, 0.035, 0.003), yellow)
