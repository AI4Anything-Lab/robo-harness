from __future__ import annotations

from pathlib import Path
import shlex
import sys

from vibe.app_server import SessionExitSummary
from vibe.app_server.models import TokenUsage
from vibe.core.paths import VIBE_HOME
from vibe.utils.session_id import shorten_session_id


def format_session_usage(usage: TokenUsage) -> str:
    return (
        "Total tokens used this session: "
        f"input={usage.input_tokens:,} "
        f"output={usage.output_tokens:,} "
        f"(total={usage.total_tokens:,})"
    )


def print_session_resume_message(
    summary: SessionExitSummary | None,
    *,
    workdir: Path | None = None,
    legacy_harness: bool = False,
    experimental_harness: bool = False,
) -> None:
    if summary is None or summary.session_id is None:
        return

    print()
    print(format_session_usage(summary.usage))
    print()
    # Use this installation, not an unrelated global Vibe/Robo executable.
    executable = Path(sys.executable).with_name("robo")
    args = [str(executable), "--workdir", str((workdir or Path.cwd()).resolve())]
    if summary.experimental_harness is not None:
        experimental_harness = summary.experimental_harness
        legacy_harness = not experimental_harness
    if legacy_harness:
        args.append("--legacy-harness")
    elif experimental_harness:
        args.append("--experimental-harness")
    prefix = f"VIBE_HOME={shlex.quote(str(VIBE_HOME.path))} "
    command = prefix + shlex.join(args)
    print(f"To continue this session, run: {command} --continue")
    session_id = shorten_session_id(summary.session_id)
    print(f"Or: {command} --resume {shlex.quote(session_id)}")
