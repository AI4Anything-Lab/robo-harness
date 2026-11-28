"""Render recorded states from an isolated, styled model; no simulation stepping."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
from typing import Any


def _encoder(output: Path, frequency: int) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            "1280x720",
            "-r",
            str(frequency),
            "-i",
            "pipe:0",
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(output),
        ],
        stdin=subprocess.PIPE,
    )


def render(directory: Path, output: Path, *, still: bool = False) -> None:
    import mujoco

    mujoco_module: Any = mujoco
    import numpy as np

    from vibe.hardware_sim._presentation import (
        configure_camera,
        decorate_scene,
        style_model,
    )

    if output.exists():
        raise FileExistsError(output)
    metadata = json.loads((directory / "metadata.json").read_text())
    model = mujoco_module.MjModel.from_binary_path(str(directory / "scene.mjb"))
    width = model.nq + model.nmocap * 7
    if metadata["width"] != width:
        raise ValueError("Recorded dimensions do not match model")
    states = np.fromfile(directory / "states.f64", dtype="<f8").reshape(-1, width)
    if len(states) != metadata["frames"] or not np.isfinite(states).all():
        raise ValueError("Incomplete or invalid state recording")
    style_model(model)
    model.vis.global_.offwidth = 1280
    model.vis.global_.offheight = 720
    data = mujoco_module.MjData(model)
    camera = mujoco_module.MjvCamera()
    configure_camera(camera)
    option = mujoco_module.MjvOption()
    option.geomgroup[:2] = (0, 1)
    output.parent.mkdir(parents=True, exist_ok=True)
    process = None
    try:
        if not still:
            process = _encoder(output, metadata["frequency"])
        with mujoco_module.Renderer(model, height=720, width=1280) as renderer:
            for state in states[:1] if still else states:
                data.qpos[:] = state[: model.nq]
                if model.nmocap:
                    data.mocap_pos[:] = state[
                        model.nq : model.nq + model.nmocap * 3
                    ].reshape(-1, 3)
                    data.mocap_quat[:] = state[model.nq + model.nmocap * 3 :].reshape(
                        -1, 4
                    )
                mujoco_module.mj_forward(model, data)
                renderer.update_scene(data, camera=camera, scene_option=option)
                decorate_scene(renderer.scene)
                image = renderer.render()
                if still:
                    from PIL import Image

                    Image.fromarray(image).save(output)
                else:
                    assert process is not None and process.stdin is not None
                    process.stdin.write(image.tobytes())
    finally:
        if process is not None:
            assert process.stdin is not None
            process.stdin.close()
            if process.wait() != 0:
                raise RuntimeError("Presentation video encoder failed")
    print(f"Rendered {1 if still else len(states)} recorded frames: {output}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--still", action="store_true")
    args = parser.parse_args()
    render(args.directory, args.output, still=args.still)


if __name__ == "__main__":
    main()
