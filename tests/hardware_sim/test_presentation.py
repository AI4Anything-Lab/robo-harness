from __future__ import annotations

import json
import platform
import sys
from typing import Any, cast

import numpy as np
import pytest

from vibe.hardware_sim._presentation import style_model
from vibe.hardware_sim.adapter import RobosuiteSimulatorAdapter


@pytest.mark.asyncio
async def test_display_recording_preserves_actor_and_physics(tmp_path, monkeypatch):
    import mujoco

    mujoco_api = cast(Any, mujoco)

    monkeypatch.setattr(
        sys,
        "platform",
        {"Darwin": "darwin", "Linux": "linux", "Windows": "win32"}[platform.system()],
    )
    samples = []
    for style in ("classic", "industrial"):
        adapter = RobosuiteSimulatorAdapter(
            task="NutAssemblySquare",
            seed=2811,
            observation_mode="rgbd",
            show_viewer=False,
            presentation=style,
            recording_dir=tmp_path / style,
        )
        try:
            await adapter.connect("mujoco-panda-1")
            env = adapter._require_environment()
            states = []
            for _ in range(3):
                adapter._step_once(adapter._zero_action())
                rgb = adapter._camera_image()
                assert rgb is not None
                states.append((
                    env.sim.data.qpos.copy(),
                    rgb.copy(),
                    adapter._observation[adapter._camera + "_depth"].copy(),
                    env.sim.model.geom_rgba.copy(),
                    env.sim.model.geom_matid.copy(),
                ))
            samples.append(states)
        finally:
            await adapter.aclose()
    for classic, industrial in zip(*samples, strict=True):
        for a, b in zip(classic, industrial, strict=True):
            np.testing.assert_array_equal(a, b)
    directory = next((tmp_path / "industrial").glob("scene-*"))
    metadata = json.loads((directory / "metadata.json").read_text())
    assert metadata["frames"] == 4
    recorded = np.fromfile(directory / "states.f64", dtype="<f8").reshape(
        -1, metadata["width"]
    )
    np.testing.assert_array_equal(
        recorded[-1, : len(samples[1][-1][0])], samples[1][-1][0]
    )
    model = mujoco_api.MjModel.from_binary_path(str(directory / "scene.mjb"))
    original = model.geom_rgba.copy()
    style_model(model)
    assert not np.array_equal(model.geom_rgba, original)
    fresh = mujoco_api.MjModel.from_binary_path(str(directory / "scene.mjb"))
    np.testing.assert_array_equal(fresh.geom_rgba, original)


def test_recording_failure_is_display_only(tmp_path, monkeypatch):
    adapter = RobosuiteSimulatorAdapter(
        presentation="industrial", recording_dir=tmp_path
    )

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr(adapter, "_require_environment", fail)
    adapter._record_presentation_state()
    assert adapter._presentation_failed
