from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[3]
ARCHIVE = Path("docs/assets/robo-lab.zip")


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    root = tmp_path / "source [copy]"
    (root / ARCHIVE).parent.mkdir(parents=True)
    shutil.copy(ROOT / "robo", root)
    shutil.copy(ROOT / ARCHIVE, root / ARCHIVE)
    tools = root / "bin"
    tools.mkdir()
    for command in ("dirname", "mktemp", "unzip", "rm", "rmdir"):
        binary = shutil.which(command)
        if not binary:
            pytest.skip(f"{command} required for the POSIX launcher test")
        (tools / command).symlink_to(binary)
    (root / "temp files").mkdir()
    return root


def run_lab(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(root / "robo"), "lab", *args],
        cwd=root.parent,
        env={"PATH": str(root / "bin"), "TMPDIR": str(root / "temp files")},
        capture_output=True,
        input="",
        text=True,
        timeout=10,
    )


def test_lab_needs_no_python_uv_or_network(checkout: Path) -> None:
    first = run_lab(checkout)
    assert first.returncode == 0, first.stderr
    page = Path(first.stdout.strip())
    assert page.name == "robo-lab.html"
    assert page.is_relative_to(checkout / "temp files")
    with ZipFile(ROOT / ARCHIVE) as archive:
        assert page.read_bytes() == archive.read(page.name)
    second = run_lab(checkout)
    assert second.returncode == 0
    assert Path(second.stdout.strip()) != page and page.exists()
    assert not (checkout / ".venv-robo").exists()


@pytest.mark.parametrize("command", ["open", "xdg-open"])
def test_open_uses_one_local_file_and_keeps_a_fallback(
    checkout: Path, command: str
) -> None:
    opener = checkout / "bin" / command
    opener.write_text(
        '#!/bin/sh\ntest "$#" = 1 || exit 1\nprintf "%s" "$1" > "$TMPDIR/opened"\n'
    )
    opener.chmod(0o755)
    result = run_lab(checkout, "--open")
    opened = (checkout / "temp files/opened").read_text()
    assert result.returncode == 0 and opened == result.stdout.strip()
    assert Path(opened).is_file()
    if command == "open":
        opener.unlink()
    else:
        opener.write_text("#!/bin/sh\nexit 1\n")
    result = run_lab(checkout, "--open")
    assert result.returncode == 0 and Path(result.stdout.strip()).is_file()
    assert "browser" in result.stderr


def test_help_and_usage_skip_setup(checkout: Path) -> None:
    (checkout / "bin/unzip").unlink()
    assert "--open" in run_lab(checkout, "--help").stdout
    for args in [("--bad",), ("--open", "extra")]:
        result = run_lab(checkout, *args)
        assert result.returncode == 2 and "Usage" in result.stderr
    result = run_lab(checkout)
    assert result.returncode == 2 and "unzip" in result.stderr
    assert not list((checkout / "temp files").iterdir())


@pytest.mark.parametrize("broken", [True, False])
def test_invalid_archive_leaves_no_partial_replay(checkout: Path, broken: bool) -> None:
    if broken:
        (checkout / ARCHIVE).write_bytes(b"broken archive")
    else:
        with ZipFile(checkout / ARCHIVE, "w") as archive:
            archive.writestr("robo-lab.html", b"")
    result = run_lab(checkout, "--open")
    assert result.returncode == 1 and not result.stdout
    assert "Could not extract" in result.stderr
    assert not list((checkout / "temp files").iterdir())
