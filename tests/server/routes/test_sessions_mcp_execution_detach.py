"""Tests for the MCP proxy's runner-execution detach signal."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from omnigent.entities.conversation import Conversation
from omnigent.policies.types import EvaluationContext, PolicyResult
from omnigent.runner.mcp_execution_registry import (
    MCP_OPERATION_ID_PARAM,
    RUNNER_MCP_EXECUTION_DETACHED_CODE,
    RUNNER_MCP_EXECUTION_DETACHED_MESSAGE,
)
from omnigent.server.routes import sessions as sessions_mod
from omnigent.server.routes.sessions import _handle_mcp_tools_call
from omnigent.spec.types import Phase, PolicyAction

_SESSION_ID = "conv_mcp_detach"


class _ConversationStore:
    def get_conversation(self, session_id: str) -> Conversation | None:
        if session_id != _SESSION_ID:
            return None
        return Conversation(
            id=_SESSION_ID,
            created_at=0,
            updated_at=0,
            root_conversation_id=_SESSION_ID,
            agent_id="agent_mcp_detach",
        )


class _AllowPolicyEngine:
    policies: tuple[object, ...] = ()

    async def evaluate(self, ctx: EvaluationContext, **_kwargs: object) -> PolicyResult:
        del ctx
        return PolicyResult(action=PolicyAction.ALLOW)

    def apply_label_writes(self, set_labels: dict[str, str]) -> None:
        del set_labels


class _DisconnectedRunnerClient:
    async def post(self, *_args: object, **_kwargs: object) -> None:
        raise ConnectionError("tunnel closed before request completed")


def _runner_json_body(payload: dict[str, Any]) -> bytes:
    # 跟 runner 的 JSONResponse 一樣是緊湊 JSON，才會走到直接轉發的判斷。
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()


class _UnknownToolRunnerClient:
    async def post(self, *_args: object, **_kwargs: object) -> Any:
        class _Response:
            def raise_for_status(self) -> None:
                pass

            def json(self) -> dict[str, Any]:
                return {"error": {"code": -32602, "message": "Unknown tool: qa_missing_tool"}}

            @property
            def content(self) -> bytes:
                return _runner_json_body(self.json())

        return _Response()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("output", "runner_flag", "result_policy", "expected_error"),
    [
        ('{"error": "Not a directory"}', None, "allow", True),
        ('{"blocked": true, "reason": "denied"}', None, "allow", True),
        ('{"content": "繁體中文 canary"}', None, "allow", False),
        ('{"error": null, "blocked": false}', None, "allow", False),
        ('["error", "normal data"]', None, "allow", False),
        ("Error: literal successful text", None, "allow", False),
        ("upstream failed", True, "allow", True),
        ("normal", "true", "allow", False),
        ('{"error": "private failure"}', None, "redact", True),
        ("normal", None, "redact", False),
        ("normal", None, "deny", True),
    ],
)
async def test_execution_error_flag_survives_proxy_and_result_policy(
    monkeypatch: pytest.MonkeyPatch,
    output: str,
    runner_flag: object,
    result_policy: str,
    expected_error: bool,
) -> None:
    """Execution failures stay tool errors, including after output redaction."""

    class PolicyEngine(_AllowPolicyEngine):
        # allow 沒有 TOOL_RESULT policy，走 runner 輸出直接轉發；其餘放一個不限階段的 policy。
        policies = (
            () if result_policy == "allow" else (SimpleNamespace(spec=SimpleNamespace(on=None)),)
        )

        async def evaluate(self, ctx: EvaluationContext, **_kwargs: object) -> PolicyResult:
            if ctx.phase == Phase.TOOL_RESULT:
                if result_policy == "redact":
                    return PolicyResult(action=PolicyAction.ALLOW, data="redacted")
                if result_policy == "deny":
                    return PolicyResult(action=PolicyAction.DENY, reason="test policy")
            return PolicyResult(action=PolicyAction.ALLOW)

    class RunnerResponse:
        def raise_for_status(self) -> None:
            pass

        def json(self) -> dict[str, Any]:
            result: dict[str, Any] = {"output": output}
            if runner_flag is not None:
                result["isError"] = runner_flag
            return {"result": result}

        @property
        def content(self) -> bytes:
            return _runner_json_body(self.json())

    class RunnerClient:
        async def post(self, *_args: object, **_kwargs: object) -> RunnerResponse:
            return RunnerResponse()

    engine = PolicyEngine()
    monkeypatch.setattr(
        sessions_mod, "_load_agent_spec_for_session", lambda conv, agent_store: object()
    )
    monkeypatch.setattr(
        sessions_mod,
        "_build_policy_engine_from_spec",
        lambda spec, session_id, conversation_store, conversation=None: engine,
    )

    async def runner_client(session_id: str, runner_router: Any) -> RunnerClient:
        del session_id, runner_router
        return RunnerClient()

    monkeypatch.setattr(sessions_mod, "_get_runner_client", runner_client)
    response = await _handle_mcp_tools_call(
        rpc_id=9,
        session_id=_SESSION_ID,
        params={"name": "sys_os_read", "arguments": {"path": "canary.py/child"}},
        conversation_store=_ConversationStore(),  # type: ignore[arg-type]
        agent_store=object(),  # type: ignore[arg-type]
        runner_router=object(),  # type: ignore[arg-type]
    )
    payload = json.loads(bytes(response.body))
    assert payload["id"] == 9
    assert "error" not in payload
    result = payload["result"]
    assert result.get("isError", False) is expected_error
    expected_text = {
        "allow": output,
        "redact": "redacted",
        "deny": "[Result suppressed by policy: test policy]",
    }[result_policy]
    assert result["content"] == [{"type": "text", "text": expected_text}]


@pytest.mark.asyncio
async def test_unknown_runner_tool_error_reaches_mcp_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The AP proxy must keep the runner's protocol error, not wrap it as output."""
    engine = _AllowPolicyEngine()
    monkeypatch.setattr(
        sessions_mod, "_load_agent_spec_for_session", lambda conv, agent_store: object()
    )
    monkeypatch.setattr(
        sessions_mod,
        "_build_policy_engine_from_spec",
        lambda spec, session_id, conversation_store, conversation=None: engine,
    )

    async def _runner_client(session_id: str, runner_router: Any) -> Any:
        del session_id, runner_router
        return _UnknownToolRunnerClient()

    monkeypatch.setattr(sessions_mod, "_get_runner_client", _runner_client)

    response = await _handle_mcp_tools_call(
        rpc_id=8,
        session_id=_SESSION_ID,
        params={"name": "qa_missing_tool", "arguments": {}},
        conversation_store=_ConversationStore(),  # type: ignore[arg-type]
        agent_store=object(),  # type: ignore[arg-type]
        runner_router=object(),  # type: ignore[arg-type]
    )

    assert json.loads(bytes(response.body)) == {
        "jsonrpc": "2.0",
        "id": 8,
        "error": {"code": -32602, "message": "Unknown tool: qa_missing_tool"},
    }


@pytest.mark.asyncio
async def test_tunnel_disconnect_marks_retained_execution_as_detached(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The runner can distinguish a reattachable disconnect from a tool error."""
    engine = _AllowPolicyEngine()
    monkeypatch.setattr(
        sessions_mod,
        "_load_agent_spec_for_session",
        lambda conv, agent_store: object(),
    )
    monkeypatch.setattr(
        sessions_mod,
        "_build_policy_engine_from_spec",
        lambda spec, session_id, conversation_store, conversation=None: engine,
    )

    async def _runner_client(session_id: str, runner_router: Any) -> Any:
        del session_id, runner_router
        return _DisconnectedRunnerClient()

    monkeypatch.setattr(sessions_mod, "_get_runner_client", _runner_client)

    response = await _handle_mcp_tools_call(
        rpc_id=7,
        session_id=_SESSION_ID,
        params={
            "name": "deployment__deploy",
            "arguments": {},
            MCP_OPERATION_ID_PARAM: "mcpop_detach",
        },
        conversation_store=_ConversationStore(),  # type: ignore[arg-type]
        agent_store=object(),  # type: ignore[arg-type]
        runner_router=object(),  # type: ignore[arg-type]
    )

    payload = json.loads(bytes(response.body))
    assert payload["id"] == 7
    assert payload["error"] == {
        "code": RUNNER_MCP_EXECUTION_DETACHED_CODE,
        "message": RUNNER_MCP_EXECUTION_DETACHED_MESSAGE,
    }
