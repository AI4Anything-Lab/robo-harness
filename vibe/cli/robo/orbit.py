"""Portable, read-only 3D playback of a pair of verified Stack traces."""

from __future__ import annotations

import base64
import gzip
from pathlib import Path
from typing import Any

from vibe.cli.robo.comparison import replay_ready
from vibe.cli.robo.report import write_page
from vibe.hardware_sim._orbit import OrbitCapture

_BODIES = [
    *(f"robot0_link{i}" for i in range(8)),
    "gripper0_right_right_gripper",
    "gripper0_right_leftfinger",
    "gripper0_right_rightfinger",
    "cubeA_main",
    "cubeB_main",
]
_UNITS = 50000
_MAX_INDEX = 65535
_FPS = 20


def _encoded(data: Any) -> str:
    return base64.b64encode(data.tobytes()).decode("ascii")


def _geometry(model: Any) -> dict[str, Any]:
    """Bake each visual mesh into its link frame. Never include collision meshes."""
    import mujoco
    import numpy as np

    mj: Any = mujoco
    meshes = []
    for i in range(model.ngeom):
        name = model.body(int(model.geom_bodyid[i])).name
        if name not in _BODIES or model.geom_group[i] != 1:
            continue
        mesh = model.geom_dataid[i]
        if model.geom_type[i] != mj.mjtGeom.mjGEOM_MESH or mesh < 0:
            continue
        start = model.mesh_vertadr[mesh]
        xyz = model.mesh_vert[start : start + model.mesh_vertnum[mesh]]
        start = model.mesh_faceadr[mesh]
        faces = model.mesh_face[start : start + model.mesh_facenum[mesh]]
        rot = np.empty(9)
        mj.mju_quat2Mat(rot, model.geom_quat[i])
        local = np.rint((xyz @ rot.reshape(3, 3).T + model.geom_pos[i]) * _UNITS)
        if not np.isfinite(local).all() or np.abs(local).max() > np.iinfo(np.int16).max:
            raise ValueError("Link outside replay bounds")
        vertices, remap = np.unique(local.astype("<i2"), axis=0, return_inverse=True)
        if len(vertices) > _MAX_INDEX:
            raise ValueError("Mesh exceeds replay index range")
        material = model.geom_matid[i]
        color = model.mat_rgba[material] if material >= 0 else model.geom_rgba[i]
        meshes.append({
            "link": _BODIES.index(name),
            "color": [int(round(v * 255)) for v in color[:3]],
            "points": _encoded(vertices),
            "faces": _encoded(remap.reshape(-1)[faces].astype("<u2")),
        })
    if {m["link"] for m in meshes} != set(range(len(_BODIES) - 2)):
        raise ValueError("Incomplete Panda geometry")
    return dict(
        units=_UNITS,
        meshes=meshes,
        bodies=_BODIES,
        cubes=[
            model.geom(name).size.tolist() for name in ("cubeA_g0_vis", "cubeB_g0_vis")
        ],
    )


def _samples(track: dict[str, Any]) -> list[list[Any]]:
    """Small camera fallback for browsers without a usable 3D context."""
    import cv2
    import numpy as np

    frames = track["frames"]
    ends = {a["end"] for a in track["actions"]}
    stride = max(1, len(frames) // 12)
    result = []
    for i, (index, jpeg) in enumerate(frames):
        if i % stride and index not in ends and i != len(frames) - 1:
            continue
        pixels = cv2.imdecode(
            np.frombuffer(base64.b64decode(jpeg), dtype=np.uint8), cv2.IMREAD_COLOR
        )
        ok, webp = cv2.imencode(".webp", pixels, [cv2.IMWRITE_WEBP_QUALITY, 68])
        if not ok:
            raise ValueError("Missing fallback frame")
        result.append([index, _encoded(webp)])
    return result


def _track(report: dict[str, Any], capture: OrbitCapture) -> dict[str, Any]:
    if (
        len(capture.frames) != report["count"]
        or report["scene"] != "stack"
        or report["fps"] != _FPS
        or (report["actions"][-1]["end"] if report["actions"] else 0) + 2
        != report["count"]
    ):
        raise ValueError("3D capture did not match the recording")
    poses = capture.poses(_BODIES)
    # Omit the final stop frame. Verification is for the last action.
    return {
        **{
            k: report.get(k)
            for k in (
                "mode",
                "policies",
                "actions",
                "fps",
                "verification",
                "error",
                "details",
            )
        },
        "poses": _encoded(poses[:-1]),
        "samples": [f for f in _samples(report) if f[0] < len(poses) - 1],
    }


def build_case(
    pair: dict[str, Any],
    reports: tuple[dict[str, Any], dict[str, Any]],
    captures: tuple[OrbitCapture, OrbitCapture],
) -> dict[str, Any]:
    if not replay_ready(pair, *reports, allow_still=True):
        raise ValueError("Pair lacks aligned evidence")
    start = pair["baseline"]["initial_observation_sha256"]
    if not start or start != pair["candidate"]["initial_observation_sha256"]:
        raise ValueError("Initial observations differ")
    return dict(
        seed=pair["seed"],
        verdict=pair["verdict"],
        initial=start,
        tracks=[
            _track(report, capture)
            for report, capture in zip(reports, captures, strict=True)
        ],
    )


def write_orbit(
    output: Path,
    model: Any,
    cases: list[dict[str, Any]],
    *,
    benchmark: dict[str, Any] | None = None,
    sweep: dict[str, Any] | None = None,
) -> None:
    from vibe.cli.robo.doctor import simulator_versions, source_version

    versions = simulator_versions()
    write_page(
        output,
        "orbit.html",
        dict(
            version=1,
            geometry=_geometry(model),
            cases=cases,
            curated=benchmark is not None,
            benchmark=benchmark,
            sweep=sweep,
            mujoco=versions["mujoco"],
            robosuite=versions["robosuite"],
            source=source_version(),
        ),
        script=gzip.decompress(
            Path(__file__).with_name("orbit.js.gz").read_bytes()
        ).decode(),
    )
