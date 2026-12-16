"""Public release must fail closed when a candidate lacks distribution evidence."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess

import pytest

from scripts.macos import bundle, release


def test_macho_install_identity_is_not_a_runtime_dependency(monkeypatch, tmp_path):
    file = tmp_path / "Lib with space.dylib"
    data = f"""{file}:
Load command 1
    cmd LC_ID_DYLIB
    name /BUILD/libX.dylib (offset 24)
Load command 2
    cmd LC_LOAD_DYLIB
    name /usr/lib/libSystem.B.dylib (offset 24)
Load command 3
    cmd LC_LOAD_WEAK_DYLIB
    name /outside/libMissing.dylib (offset 24)
"""
    monkeypatch.setattr(
        bundle.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args, 0, data),
    )
    with pytest.raises(ValueError, match="/outside/libMissing.dylib"):
        bundle.relocate(tmp_path, [file])


@pytest.mark.parametrize(
    "output,exit_code",
    [
        ("Robo ready wide 1203 en ready", 0),
        ("Robo validation passed stop_ms=40 hover_mm=1.00", 1),
    ],
)
def test_startup_alone_or_failed_shutdown_cannot_pass(
    monkeypatch, tmp_path, output, exit_code
):
    def run(args, **kwargs):
        return subprocess.CompletedProcess(
            args, exit_code if "--smoke-test" in args else 0, output
        )

    monkeypatch.setattr(release.subprocess, "run", run)
    with pytest.raises((SystemExit, subprocess.CalledProcessError)):
        release.verify_app(tmp_path / "Robo.app", signed=False)


@pytest.mark.parametrize(("signed", "dirty"), [(False, False), (True, True)])
def test_public_upload_requires_clean_signed_build(tmp_path, signed, dirty):
    build = release.Build("test", dirty, "1.2.3", "4", signed)
    with pytest.raises(SystemExit, match="clean notarized"):
        release.publish(build, tmp_path / "Robo.zip", tmp_path / "checksum")


@pytest.mark.parametrize(
    ("sha", "tag", "outcome", "reason"),
    [
        ("newer", "", "success", "main branch"),
        ("abc", "refs/tags/robo-v1.0.0", "success", "already exists"),
        ("abc", "", "failure", "Snapshot Tests"),
    ],
)
def test_publication_requires_passing_checks_on_the_untagged_main_commit(
    monkeypatch, sha, tag, outcome, reason
):
    checks = {
        "check_runs": [
            {
                "name": name,
                "app": {"slug": "github-actions"},
                "conclusion": outcome if name == "Snapshot Tests" else "success",
            }
            for name in ("Pre-commit", "Tests", "Snapshot Tests")
        ]
    }
    responses = iter([sha, "true", tag, json.dumps(checks)])
    monkeypatch.setattr(release.shutil, "which", lambda _: "gh")
    monkeypatch.setattr(release, "read", lambda *_: next(responses))
    with pytest.raises(SystemExit, match=reason):
        release.check_publication("abc", "robo-v1.0.0")


def test_rejected_notarization_never_staples_or_publishes(monkeypatch, tmp_path: Path):
    responses = iter([
        "Authority=Developer ID Application: Test (runtime)",
        '{"status":"Invalid","id":"test"}',
    ])
    monkeypatch.setattr(
        release.subprocess, "check_output", lambda *args, **kwargs: next(responses)
    )
    monkeypatch.setattr(release, "archive", lambda *args: None)
    monkeypatch.setattr(
        release.subprocess,
        "run",
        lambda *args, **kwargs: pytest.fail("Must stop on rejection"),
    )
    with pytest.raises(SystemExit, match="not accepted"):
        release.notarize(tmp_path / "Robo.app", tmp_path, "test")
