from __future__ import annotations

from pathlib import Path
import tomllib

import pytest

from vibe.core.config import VibeConfigSchema
from vibe.core.config.default_orchestrator import build_default_orchestrator
from vibe.core.config.harness_files import HarnessFilesManager
from vibe.core.trusted_folders import TrustedFoldersManager


def test_first_run_template_preserves_robot_execution_contract() -> None:
    root = Path(__file__).resolve().parents[3]
    data = tomllib.loads((root / "examples/robo/first-run-anthropic.toml").read_text())
    config = VibeConfigSchema.model_validate(data)
    model = config.models["robot-vision"]
    provider = next(p for p in config.providers if p.name == model.provider)

    assert config.active_model == model.alias
    assert model.supports_images
    assert provider.api_style == "anthropic"
    assert provider.api_key_env_var == "ANTHROPIC_API_KEY"
    assert not provider.api_base.endswith("/v1")
    assert not config.enable_update_checks
    assert not config.enable_telemetry
    assert not config.generation.enforce_limits
    assert not config.generation.limit_tokens
    assert not config.generation.recover_once

    server = next(s for s in config.mcp_servers if s.name == "robo-mujoco")
    assert server.transport == "stdio"
    assert server.args == ["run", "--no-sync", "robo-sim-mcp"]
    assert server.env["ROBO_SIM_OBSERVATION_MODE"] == "rgbd"
    assert server.env["ROBO_SIM_GEOMETRY_LIBRARY"] == "h1-v8-v9"
    assert {"robo_execute", "robo_arm", "robo_connect"} <= set(server.disabled_tools)


@pytest.mark.asyncio
async def test_first_run_user_profile_loads_before_project_trust(
    config_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = Path(__file__).resolve().parents[3]
    (config_dir / "config.toml").write_text(
        (root / "examples/robo/first-run-anthropic.toml").read_text()
    )
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
    checkout = tmp_path / "untrusted-checkout"
    (checkout / ".vibe").mkdir(parents=True)
    (checkout / ".vibe/config.toml").write_text("api_timeout = 17")
    trust = TrustedFoldersManager()
    manager = HarnessFilesManager(
        sources=("user", "project"), cwd=checkout, trust_store=trust
    )

    config = (await build_default_orchestrator(harness_files=manager)).config

    assert config.active_model == "robot-vision"
    assert config.api_timeout != 17
    config.require_active_provider_api_key()
    # The user profile works without trusting arbitrary project overrides.
    trust.trust_for_session(checkout)
    trusted = (await build_default_orchestrator(harness_files=manager)).config
    assert trusted.api_timeout == 17
