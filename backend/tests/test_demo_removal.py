from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient

from app import agent
from app.main import app
from app.models import GenerateRequest, TestResult as SmokeResult
from app.tools import fetch_widget_data


REQUEST = GenerateRequest(
    requestId="req-1",
    prompt="Make the page wider",
    url="https://example.com/",
    snapshot="<main>Hello</main>",
)


def test_missing_key_returns_error_instead_of_a_mod(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with TestClient(app).websocket_connect("/ws") as ws:
        ws.send_json(REQUEST.model_dump())
        reply = ws.receive_json()

    assert reply["type"] == "error"
    assert reply["requestId"] == REQUEST.requestId
    assert "ANTHROPIC_API_KEY" in reply["message"]


@pytest.mark.asyncio
async def test_model_without_a_tool_call_does_not_return_a_placeholder(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    create = AsyncMock(return_value=SimpleNamespace(content=[]))
    monkeypatch.setattr("anthropic.AsyncAnthropic", lambda: SimpleNamespace(
        messages=SimpleNamespace(create=create),
    ))
    log_run = Mock()
    monkeypatch.setattr(agent, "log_run", log_run)

    with pytest.raises(RuntimeError, match="did not return a mod or widget"):
        await agent.generate_mod(REQUEST, AsyncMock())

    assert create.await_count == agent.MAX_ATTEMPTS
    assert log_run.call_args.args[3] is False


@pytest.mark.asyncio
async def test_real_model_output_is_still_tested_and_returned(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    block = SimpleNamespace(
        type="tool_use", name="write_mod", id="tool-1",
        input={"title": "Wider page", "css": "main{max-width:none}"},
    )
    create = AsyncMock(return_value=SimpleNamespace(content=[block]))
    monkeypatch.setattr("anthropic.AsyncAnthropic", lambda: SimpleNamespace(
        messages=SimpleNamespace(create=create),
    ))
    test = AsyncMock(return_value=SmokeResult(ok=True))
    monkeypatch.setattr(agent, "run_test", test)
    log_run = Mock()
    monkeypatch.setattr(agent, "log_run", log_run)

    mod = await agent.generate_mod(REQUEST, AsyncMock())

    test.assert_awaited_once_with(REQUEST.snapshot, "main{max-width:none}", "")
    assert mod["title"] == "Wider page"
    assert mod["matches"] == ["*://*.example.com/*"]
    assert log_run.call_args.args[3] is True


@pytest.mark.asyncio
async def test_demo_widget_data_is_not_served():
    with pytest.raises(RuntimeError, match="unknown dataSource kind"):
        await fetch_widget_data({"kind": "demo", "data": {"score": 100}})
