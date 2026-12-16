from __future__ import annotations

import os
from pathlib import Path
import shutil
import sys
import tomllib
from typing import Literal
from urllib.parse import urlsplit

import httpx
import keyring
from pydantic import BaseModel, ConfigDict, Field, field_validator
import tomlkit

MAX_MODEL_NAME = 160
HTTP_REDIRECT = 300
SERVICE = "org.robo.desktop.model"
SUPPORT = Path(
    os.environ.get(
        "ROBO_APP_DATA", Path.home() / "Library/Application Support/robo-desktop"
    )
)
SCENES = {
    "Lift": "方块抓取",
    "Stack": "方块叠放",
    "PickPlace": "物体分拣",
    "PickPlaceAll": "多物体分拣",
    "NutAssemblySquare": "方形工件装配",
    "NutAssembly": "多工件装配",
}


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    base_url: str = "https://api.openai.com/v1"
    model: str = ""
    protocol: Literal["openai", "openai-responses"] = "openai"
    supports_images: bool = True
    max_output_tokens: int = Field(default=16384, ge=1024, le=65536)

    @field_validator("base_url")
    @classmethod
    def valid_url(cls, value: str) -> str:
        url = urlsplit(value.strip())
        if (
            url.username
            or url.password
            or url.query
            or url.fragment
            or not url.hostname
        ):
            raise ValueError("请输入有效的 API Base URL，不要包含密钥或查询参数")
        if url.scheme not in {"https", "http"}:
            raise ValueError("API 地址必须使用 HTTP 或 HTTPS")
        return value.strip().rstrip("/")

    @field_validator("model")
    @classmethod
    def valid_model(cls, value: str) -> str:
        if len(value.strip()) > MAX_MODEL_NAME or "\n" in value:
            raise ValueError("模型名称无效")
        return value.strip()


def load() -> Settings:
    path = SUPPORT / "settings.toml"
    return Settings(**tomllib.loads(path.read_text())) if path.exists() else Settings()


def secret() -> str:
    return keyring.get_password(SERVICE, "api-key") or ""


def public() -> dict:
    settings = load()
    return settings.model_dump() | {
        "has_key": bool(secret()),
        "configured": bool(settings.model),
        "scenes": SCENES,
    }


def save(
    settings: Settings, api_key: str | None = None, clear_key: bool = False
) -> None:
    SUPPORT.mkdir(parents=True, exist_ok=True, mode=0o700)
    if clear_key and secret():
        keyring.delete_password(SERVICE, "api-key")
    elif api_key:
        keyring.set_password(SERVICE, "api-key", api_key.strip())
    path = SUPPORT / "settings.toml"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(tomlkit.dumps(settings.model_dump()))
    temporary.chmod(0o600)
    temporary.replace(path)


async def test_connection(settings: Settings, api_key: str | None) -> None:
    if not settings.model:
        raise ValueError("请输入模型名称")
    key = api_key.strip() if api_key else secret()
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    if settings.protocol == "openai-responses":
        endpoint, payload = (
            "/responses",
            {
                "model": settings.model,
                "input": "Reply with OK",
                "max_output_tokens": 32,
            },
        )
    else:
        endpoint, payload = (
            "/chat/completions",
            {
                "model": settings.model,
                "messages": [{"role": "user", "content": "Reply with OK"}],
                "max_tokens": 32,
            },
        )
    try:
        async with httpx.AsyncClient(timeout=30, follow_redirects=False) as client:
            response = await client.post(
                settings.base_url + endpoint, headers=headers, json=payload
            )
        if response.status_code >= HTTP_REDIRECT:
            raise ValueError(
                f"API 返回 HTTP {response.status_code}，请检查地址、密钥、协议与模型权限"
            )
        data = response.json()
        if not (
            data.get("choices")
            or data.get("output")
            or data.get("status") == "completed"
        ):
            raise ValueError("API 返回格式与所选协议不符")
    except (httpx.HTTPError, ValueError) as exc:
        if isinstance(exc, ValueError) and str(exc).startswith("API"):
            raise
        raise ValueError("无法连接 API，请检查地址、网络与协议") from None


def prepare_profile(scene: str, seed: int) -> None:
    settings = load()
    if not settings.model:
        raise ValueError("请先在设置中填写 API 与模型")
    if scene not in SCENES:
        raise ValueError("不支持的场景")
    profile = SUPPORT / "profile"
    data = SUPPORT / ".console-data"
    profile.mkdir(parents=True, exist_ok=True, mode=0o700)
    data.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.environ["ROBO_MODEL_API_KEY"] = secret()
    source = Path(__file__).resolve().parents[3]
    uv = shutil.which("uv")
    if not uv:
        raise RuntimeError("找不到 App 的 Python 启动器")
    config = {
        "active_model": "robo-model",
        "enable_update_checks": False,
        "enable_telemetry": False,
        "providers": [
            {
                "name": "robo-api",
                "api_base": settings.base_url,
                "api_key_env_var": "ROBO_MODEL_API_KEY" if secret() else "",
                "api_style": settings.protocol,
            }
        ],
        "models": [
            {
                "name": settings.model,
                "alias": "robo-model",
                "provider": "robo-api",
                "supports_images": settings.supports_images,
                "max_output_tokens": settings.max_output_tokens,
            }
        ],
        "generation": {
            "enabled": True,
            "enforce_limits": False,
            "limit_tokens": False,
            "recover_once": False,
        },
        "session_logging": {"enabled": True, "generate_titles": False},
        "mcp_servers": [
            {
                "name": "robo-mujoco",
                "transport": "stdio",
                "command": uv,
                "args": [
                    "run",
                    "--no-project",
                    "--python",
                    sys.executable,
                    "python",
                    "-c",
                    "from vibe.hardware_sim.entrypoint import main; main()",
                ],
                "sampling_enabled": False,
                "startup_timeout_sec": 120.0,
                "tool_timeout_sec": 120.0,
                "disabled_tools": [
                    "robo_devices",
                    "robo_connect",
                    "robo_arm",
                    "robo_disarm",
                    "robo_observe",
                    "robo_verify",
                    "robo_execute",
                    "robo_stop",
                    "robo_disconnect",
                ],
                "env": {
                    "PYTHONPATH": str(source),
                    "ROBO_SIM_TASK": scene,
                    "ROBO_SIM_SEED": str(seed),
                    "ROBO_SIM_OBSERVATION_MODE": "rgbd",
                    "ROBO_SIM_GEOMETRY_LIBRARY": "h1-v8-v9",
                    "ROBO_SIM_SURFACE_INSPECTION": "true",
                    "ROBO_SIM_HEADLESS": "true",
                    "ROBO_EVIDENCE_DIR": str(data / "evidence"),
                    "ROBO_RECORDING_DIR": str(data / "recordings"),
                    "ROBO_SIM_PREVIEW_PATH": str(data / "preview.jpg"),
                },
            }
        ],
    }
    target = profile / "config.toml"
    target.write_text(tomlkit.dumps(config))
    target.chmod(0o600)
    (data / "preview.jpg").unlink(missing_ok=True)
