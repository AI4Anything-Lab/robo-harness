"""Fail early when a CI host cannot produce actual MuJoCo RGB frames."""

from __future__ import annotations

from typing import Any, cast

import mujoco
import numpy as np

# MuJoCo's public native bindings are not all declared in its type stubs.
mujoco_api = cast(Any, mujoco)
model = mujoco_api.MjModel.from_xml_string(
    '<mujoco><worldbody><light pos="0 0 3"/>'
    '<geom type="sphere" size="0.2" rgba="1 0 0 1"/>'
    "</worldbody></mujoco>"
)
data = mujoco_api.MjData(model)
mujoco_api.mj_forward(model, data)
with mujoco_api.Renderer(model, height=64, width=64) as renderer:
    renderer.update_scene(data)
    pixels = renderer.render()
    assert pixels.shape == (64, 64, 3)
    assert np.ptp(pixels) > 0, "Renderer produced a blank image"
print("MuJoCo RGB rendering preflight passed")
