from __future__ import annotations

from pathlib import Path
import shlex
import sys

from vibe.core.paths import VIBE_HOME


def format_launch_command(
    *,
    workdir: Path | None = None,
    legacy_harness: bool = False,
    experimental_harness: bool = False,
) -> str:
    """Print a shell-safe command for this installation and profile, without secrets."""
    executable = Path(sys.executable).with_name("robo")
    args = [str(executable), "--workdir", str((workdir or Path.cwd()).resolve())]
    if legacy_harness:
        args.append("--legacy-harness")
    elif experimental_harness:
        args.append("--experimental-harness")
    return f"VIBE_HOME={shlex.quote(str(VIBE_HOME.path))} " + shlex.join(args)
