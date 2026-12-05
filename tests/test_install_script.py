from __future__ import annotations

from pathlib import Path
import shlex
import subprocess

import pytest

INSTALL_SCRIPT = Path(__file__).resolve().parents[1] / "scripts/install.sh"


@pytest.mark.parametrize("existing_tools", [False, True])
def test_source_installer_prints_guide_without_download_or_package_changes(
    tmp_path, existing_tools
):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    invoked = tmp_path / "invoked"
    if existing_tools:
        for name in ("uv", "brew", "curl", "wget", "vibe", "robo"):
            executable = bin_dir / name
            executable.write_text(
                f"#!/bin/sh\nprintf invoked > {shlex.quote(str(invoked))}\nexit 99\n"
            )
            executable.chmod(0o755)
    before = {p.name: p.read_bytes() for p in bin_dir.iterdir()}
    result = subprocess.run(
        ["/bin/bash", str(INSTALL_SCRIPT)],
        cwd=tmp_path,
        env={"PATH": str(bin_dir)},
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0
    assert "no software was installed or upgraded" in result.stdout
    assert "https://github.com/AI4Anything-Lab/robo-harness/releases" in result.stdout
    assert not invoked.exists()
    assert {p.name: p.read_bytes() for p in bin_dir.iterdir()} == before
