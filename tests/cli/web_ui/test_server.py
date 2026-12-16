from __future__ import annotations

from unittest.mock import AsyncMock

import httpx
import pytest
import pytest_asyncio

from vibe.cli.web_ui import server


@pytest_asyncio.fixture
async def client(monkeypatch):
    console = server.Console()
    monkeypatch.setattr(server, "console", console)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=server.app), base_url="http://127.0.0.1:4180"
    ) as client:
        yield client, console


@pytest.mark.asyncio
async def test_cross_origin_commands_are_rejected(client):
    http, console = client
    for headers in [
        {},
        {"Origin": "https://example.org", "X-Console-Token": console.token},
        {"Origin": "http://127.0.0.1:4180", "X-Console-Token": "wrong"},
    ]:
        response = await http.post(
            "/api/task", headers=headers, json={"instruction": "Lift cube"}
        )
        assert response.status_code == 403
    response = await http.get("/api/state", headers={"Host": "attacker.example"})
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_task_requires_connection_and_valid_input(client):
    http, console = client
    headers = {"Origin": "http://127.0.0.1:4180", "X-Console-Token": console.token}
    assert (
        await http.post("/api/task", headers=headers, json={"instruction": "Lift cube"})
    ).status_code == 409
    assert (
        await http.post("/api/task", headers=headers, json={"instruction": ""})
    ).status_code == 400


@pytest.mark.asyncio
async def test_expired_approval_does_not_execute(client):
    http, console = client
    headers = {"Origin": "http://127.0.0.1:4180", "X-Console-Token": console.token}
    response = await http.post(
        "/api/approve", headers=headers, json={"id": "stale", "approve": True}
    )
    assert response.status_code == 409


@pytest.mark.asyncio
async def test_stop_waits_for_receipt_and_interrupts(client):
    _, console = client
    result = AsyncMock()
    result.all_acknowledged = False
    result.model_dump = lambda **_: {"all_acknowledged": False}
    session = AsyncMock()
    session.stop_hardware.return_value = result
    console.session = session
    await console.stop()
    assert console.status == "stop_failed"
    session.interrupt.assert_awaited_once()
    result.all_acknowledged = True
    await console.stop()
    assert console.status == "stopped"


@pytest.mark.asyncio
async def test_interrupted_turn_cannot_overwrite_stop_ack(
    client, tmp_path, monkeypatch
):
    _, console = client
    monkeypatch.setattr(server, "ROOT", tmp_path)
    (tmp_path / ".console-data").mkdir()

    class InterruptedSession:
        async def act(self, message):
            console.stop_requested = True
            console.status = "stopped"
            raise RuntimeError("interrupted")
            yield

    console.session = InterruptedSession()
    await console.run("lift cube")
    assert console.status == "stopped"
    assert console.error == ""
