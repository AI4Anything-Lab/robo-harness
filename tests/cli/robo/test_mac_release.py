"""Public release must fail closed when a candidate lacks distribution evidence."""

from __future__ import annotations

from base64 import urlsafe_b64encode
import csv
from hashlib import sha256
import json
from pathlib import Path
import runpy
import subprocess
import sys

import pytest

from scripts.macos import bundle, release


def test_copied_interpreter_uses_its_installed_prefix(tmp_path):
    module = tmp_path / "_sysconfigdata__darwin_darwin.py"
    prefix = "/Users/tester's Mac/编译"
    config = {
        "prefix": prefix,
        "BINDIR": f"{prefix}/bin",
        "DESTDIRS": f"{prefix}/lib {prefix}/include",
        "MULTIARCH": "",
        "SIZEOF_LONG": 8,
    }
    module.write_text(f"# CPython\nbuild_time_vars = {config!r}\n")
    bundle.relocate_sysconfig(tmp_path)
    assert "/Users/tester" not in module.read_text()
    result = runpy.run_path(str(module))["build_time_vars"]
    assert result["prefix"] == sys.base_prefix
    assert result["BINDIR"] == f"{sys.base_prefix}/bin"
    assert result["DESTDIRS"] == f"{sys.base_prefix}/lib {sys.base_prefix}/include"
    assert result["SIZEOF_LONG"] == 8 and result["MULTIARCH"] == ""


def test_installed_metadata_matches_signed_files_and_excludes_build_scripts(tmp_path):
    record = tmp_path / "demo.dist-info" / "RECORD"
    record.parent.mkdir()
    record.write_text(
        "../../../bin/helper,sha256=build,22\n"
        "pruned.txt,sha256=omitted,8\n"
        '"lib,local.dylib",sha256=before,5\n'
        "demo.dist-info/RECORD,,\n"
    )
    (tmp_path / "lib,local.dylib").write_bytes(b"signed")
    bundle.refresh_records(tmp_path)
    expected = urlsafe_b64encode(sha256(b"signed").digest()).decode().rstrip("=")
    assert list(csv.reader(record.read_text().splitlines())) == [
        ["lib,local.dylib", f"sha256={expected}", "6"],
        ["demo.dist-info/RECORD", "", ""],
    ]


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
        ("Robo validation passed stop_ms=40 place_error_mm=1.00", 1),
        ("Robo validation passed stop_ms=40 place_error_mm=25.00 stages=2", 0),
        ("Robo validation passed stop_ms=1501 place_error_mm=1.00 stages=2", 0),
        ("Robo validation passed stop_ms=40 place_error_mm=NaN stages=2", 0),
        ("Robo validation passed stop_ms=40 place_error_mm=1.00 stages=1", 0),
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


def test_full_simulator_self_test_is_accepted(monkeypatch, tmp_path):
    output = "Robo validation passed stop_ms=40 place_error_mm=1.00 stages=2"

    def run(args, **kwargs):
        return subprocess.CompletedProcess(args, 0, output)

    monkeypatch.setattr(release.subprocess, "run", run)
    assert release.verify_app(tmp_path / "Robo.app", signed=False) == output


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
