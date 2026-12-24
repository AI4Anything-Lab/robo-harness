from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import shutil

import pytest

from vibe.hardware_sim import demo


@pytest.mark.parametrize("scene", list(demo.SCENES))
def test_source_policies_keep_published_bytes(scene):
    policies = demo.saved_policies(scene)
    assert (
        tuple(sha256(source.encode()).hexdigest() for source in policies)
        == demo.SCENES[scene].hashes
    )


@pytest.mark.parametrize("scene", list(demo.SCENES))
def test_packaged_policies_work_without_source_checkout(
    tmp_path: Path, monkeypatch, scene
):
    source = demo.VIBE_ROOT.parent / "docs" / "demos" / scene
    package = tmp_path / "installed"
    shutil.copytree(source, package / "policies" / scene)
    monkeypatch.setattr(demo, "VIBE_ROOT", tmp_path / "no-checkout")
    monkeypatch.setattr(demo, "files", lambda name: package)
    policies = demo.saved_policies(scene)
    assert (
        tuple(sha256(p.encode()).hexdigest() for p in policies)
        == demo.SCENES[scene].hashes
    )
    (package / "policies" / scene / "policy-1.py.txt").write_text("observe()")
    with pytest.raises(ValueError, match="Published policy changed"):
        demo.saved_policies(scene)
    (package / "policies" / scene / "policy-1.py.txt").unlink()
    with pytest.raises(FileNotFoundError):
        demo.saved_policies(scene)
