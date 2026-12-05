from __future__ import annotations

import os


def simulator_rendering_env() -> dict[str, str]:
    """Explicitly forward test rendering settings across MCP's environment filter."""
    names = (
        "MUJOCO_GL",
        "PYOPENGL_PLATFORM",
        "LP_NUM_THREADS",
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "NUMBA_NUM_THREADS",
    )
    return {name: os.environ[name] for name in names if name in os.environ}
