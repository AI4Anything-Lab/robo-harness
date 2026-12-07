from __future__ import annotations

from pathlib import Path
import shlex

from vibe.app_server import SessionExitSummary
from vibe.app_server.models import TokenUsage
from vibe.cli.launch_command import format_launch_command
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
    if summary.experimental_harness is not None:
        experimental_harness = summary.experimental_harness
        legacy_harness = not experimental_harness
    command = format_launch_command(
        workdir=workdir,
        legacy_harness=legacy_harness,
        experimental_harness=experimental_harness,
    )
    print(f"To continue this session, run: {command} --continue")
    session_id = shorten_session_id(summary.session_id)
    print(f"Or: {command} --resume {shlex.quote(session_id)}")
