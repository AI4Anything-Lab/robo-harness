from __future__ import annotations

import pytest

from vibe.app_server import SessionExitSummary
from vibe.app_server.models import TokenUsage
from vibe.cli.session_exit import print_session_resume_message


def test_print_session_resume_message_skips_output_without_session_id(
    capsys: pytest.CaptureFixture[str],
) -> None:
    print_session_resume_message(None)

    assert capsys.readouterr().out == ""


def test_print_session_resume_message_prints_resume_commands_and_usage(
    capsys: pytest.CaptureFixture[str],
) -> None:
    print_session_resume_message(
        SessionExitSummary(
            session_id="12345678-1234-1234-1234-123456789abc",
            usage=TokenUsage(input_tokens=14_867, output_tokens=6, total_tokens=14_873),
        )
    )

    output = capsys.readouterr().out
    assert output.startswith(
        "\nTotal tokens used this session: input=14,867 output=6 (total=14,873)\n\n"
    )
    assert "VIBE_HOME=" in output
    assert "--resume 12345678" in output


def test_print_session_resume_message_prints_zero_usage_for_resumed_run_without_llm_activity(
    capsys: pytest.CaptureFixture[str],
) -> None:
    print_session_resume_message(
        SessionExitSummary(session_id="12345678", usage=TokenUsage())
    )

    output = capsys.readouterr().out
    assert output.startswith(
        "\nTotal tokens used this session: input=0 output=0 (total=0)\n\n"
    )


def test_resume_command_preserves_profile_mode_and_shell_quoting(
    tmp_path, monkeypatch, capsys
):
    import shlex

    profile = tmp_path / "profile '[red] $not_a_secret"
    workspace = tmp_path / "project '[blue]"
    monkeypatch.setenv("VIBE_HOME", str(profile))
    print_session_resume_message(
        SessionExitSummary(session_id="12345678", usage=TokenUsage()),
        workdir=workspace,
        legacy_harness=True,
    )
    output = capsys.readouterr().out
    command = next(
        line.removeprefix("Or: ")
        for line in output.splitlines()
        if line.startswith("Or: ")
    )
    words = shlex.split(command)
    assert words[0] == f"VIBE_HOME={profile}"
    assert words[words.index("--workdir") + 1] == str(workspace)
    assert "--legacy-harness" in words
    assert words[-2:] == ["--resume", "12345678"]
    assert "--auto-approve" not in words


@pytest.mark.parametrize("resolved_unified", [True, False])
def test_resume_uses_resolved_backend_not_raw_request(resolved_unified, capsys):
    print_session_resume_message(
        SessionExitSummary(
            session_id="12345678",
            usage=TokenUsage(),
            experimental_harness=resolved_unified,
        ),
        legacy_harness=resolved_unified,
        experimental_harness=not resolved_unified,
    )
    output = capsys.readouterr().out
    assert ("--experimental-harness" in output) is resolved_unified
    assert ("--legacy-harness" in output) is not resolved_unified
