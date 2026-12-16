from __future__ import annotations

from unittest.mock import AsyncMock

import httpx
from pydantic import ValidationError
import pytest

from vibe.cli.web_ui import _settings, server


@pytest.fixture
def settings_store(monkeypatch, tmp_path):
    values = {}
    monkeypatch.setattr(_settings, "SUPPORT", tmp_path)
    monkeypatch.setattr(
        _settings.keyring, "get_password", lambda service, account: values.get(account)
    )
    monkeypatch.setattr(
        _settings.keyring,
        "set_password",
        lambda service, account, value: values.update({account: value}),
    )
    monkeypatch.setattr(
        _settings.keyring,
        "delete_password",
        lambda service, account: values.pop(account),
    )
    return values, tmp_path


def test_key_not_returned_or_written_in_config(settings_store):
    values, root = settings_store
    _settings.save(_settings.Settings(model="test-model"), "private-test-key")
    assert values["api-key"] == "private-test-key"
    assert "private-test-key" not in repr(_settings.public())
    assert "private-test-key" not in (root / "settings.toml").read_text()
    assert (root / "settings.toml").stat().st_mode & 0o777 == 0o600
    _settings.save(_settings.Settings(model="new-model"))
    assert values["api-key"] == "private-test-key"
    _settings.save(_settings.load(), clear_key=True)
    assert not _settings.public()["has_key"]


@pytest.mark.parametrize(
    "url",
    [
        "file:///tmp/key",
        "https://u:secret@example.com",
        "https://example.com?key=secret",
    ],
)
def test_invalid_endpoints_are_rejected(url):
    with pytest.raises(ValidationError):
        _settings.Settings(base_url=url)


@pytest.mark.asyncio
async def test_connection_does_not_echo_provider_errors(monkeypatch, settings_store):
    class Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, *args, **kwargs):
            return httpx.Response(401, text="private-test-key")

    monkeypatch.setattr(_settings.httpx, "AsyncClient", lambda **kwargs: Client())
    with pytest.raises(ValueError, match="HTTP 401") as exc:
        await _settings.test_connection(
            _settings.Settings(model="x"), "private-test-key"
        )
    assert "private-test-key" not in str(exc.value)


@pytest.mark.asyncio
async def test_followup_retains_messages_and_stop_blocks_run(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "ROOT", tmp_path)
    (tmp_path / ".console-data").mkdir()
    console = server.Console()

    class Session:
        async def act(self, text):
            if False:
                yield None

    console.session = Session()
    await console.run("第一条")
    await console.run("第二条")
    assert [e["text"] for e in console.entries.values()] == ["第一条", "第二条"]
    console.status = "stop_failed"
    monkeypatch.setattr(server, "console", console)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=server.app), base_url="http://127.0.0.1:4180"
    ) as client:
        response = await client.post(
            "/api/task",
            json={"instruction": "继续"},
            headers={
                "Origin": "http://127.0.0.1:4180",
                "X-Console-Token": console.token,
            },
        )
    assert response.status_code == 409


@pytest.mark.asyncio
async def test_new_task_cannot_close_unconfirmed_robot():
    console = server.Console()
    console.session = AsyncMock()
    receipt = AsyncMock()
    receipt.all_acknowledged = False
    receipt.model_dump = lambda **kwargs: {"all_acknowledged": False}
    console.session.stop_hardware.return_value = receipt
    with pytest.raises(ValueError, match="停止尚未确认"):
        await console.disconnect()
    console.session.close.assert_not_awaited()


@pytest.mark.asyncio
async def test_stop_transport_failure_is_retryable():
    console = server.Console()
    console.session = AsyncMock()
    console.session.stop_hardware.side_effect = RuntimeError("transport down")
    with pytest.raises(RuntimeError):
        await console.stop()
    assert console.status == "stop_failed"
    assert console.stop_requested
