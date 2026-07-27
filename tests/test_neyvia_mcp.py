from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.neyvia_mcp import MCP_PROTOCOL_VERSION, NeyviaMCPServer


def _request(server: NeyviaMCPServer, method: str, params: dict | None = None, request_id: int = 1) -> dict:
    response = server.handle({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}})
    assert response is not None
    return response


def test_initialize_and_tool_list_are_mcp_shaped_and_deterministic(tmp_path: pathlib.Path) -> None:
    server = NeyviaMCPServer(tmp_path)
    initialized = _request(
        server,
        "initialize",
        {"protocolVersion": MCP_PROTOCOL_VERSION, "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}},
    )
    first = _request(server, "tools/list", request_id=2)["result"]["tools"]
    second = _request(server, "tools/list", request_id=3)["result"]["tools"]

    assert initialized["result"]["protocolVersion"] == MCP_PROTOCOL_VERSION
    assert initialized["result"]["serverInfo"]["title"].startswith("N-E-Y-V-I-A")
    assert initialized["result"]["capabilities"]["tasks"]["requests"]["tools"]["call"] == {}
    assert first == second
    assert [tool["name"] for tool in first] == sorted(tool["name"] for tool in first)
    assert any(tool["name"] == "neyvia.time.budget" for tool in first)
    assert any(tool.get("execution", {}).get("taskSupport") == "required" for tool in first)


def test_task_tool_requires_task_augmentation_and_returns_handle(tmp_path: pathlib.Path) -> None:
    server = NeyviaMCPServer(tmp_path)
    arguments = {
        "missionId": "mission_mcp_research",
        "idempotencyKey": "research:one",
        "query": "durable systems",
    }
    denied = _request(
        server,
        "tools/call",
        {"name": "neyvia.research.start", "arguments": arguments},
    )
    accepted = _request(
        server,
        "tools/call",
        {"name": "neyvia.research.start", "arguments": arguments, "task": {"ttl": 60000}},
        request_id=2,
    )

    assert denied["error"]["code"] == -32002
    assert accepted["result"]["task"]["status"] == "working"
    assert "model-immediate-response" in next(iter(accepted["result"]["_meta"]))
    task_id = accepted["result"]["task"]["taskId"]
    status = _request(server, "tasks/get", {"taskId": task_id}, request_id=3)
    assert status["result"]["task"]["taskId"] == task_id


def test_training_batch_persists_28_children_without_poll_loop(tmp_path: pathlib.Path) -> None:
    server = NeyviaMCPServer(tmp_path)
    response = _request(
        server,
        "tools/call",
        {
            "name": "neyvia.training.batch.start",
            "arguments": {
                "missionId": "mission_28",
                "idempotencyKey": "batch:28",
                "modelCount": 28,
                "training": {"dataset": "dataset-ref"},
            },
            "task": {"ttl": 86400000},
        },
    )
    parent_id = response["result"]["task"]["taskId"]
    tasks = server.store.list_tasks(mission_id="mission_28")

    assert len(tasks) == 29
    assert sum(task["parentTaskId"] == parent_id for task in tasks) == 28
    assert all(
        task["payload"].get("wakePolicy") == "terminal_or_input_only"
        for task in tasks
        if task["parentTaskId"] == parent_id
    )


def test_completed_task_result_has_related_task_metadata(tmp_path: pathlib.Path) -> None:
    server = NeyviaMCPServer(tmp_path)
    task = server.store.submit_task(
        mission_id="mission_result",
        kind="extension.research",
        idempotency_key="result:1",
    )
    server.store.transition_task(task["taskId"], "working")
    server.store.transition_task(task["taskId"], "completed", result={"answer": 42})

    response = _request(server, "tasks/result", {"taskId": task["taskId"]})

    assert response["result"]["structuredContent"] == {"answer": 42}
    assert response["result"]["_meta"]["io.modelcontextprotocol/related-task"]["taskId"] == task["taskId"]


def test_time_budget_tool_is_synchronous(tmp_path: pathlib.Path) -> None:
    server = NeyviaMCPServer(tmp_path)
    response = _request(
        server,
        "tools/call",
        {
            "name": "neyvia.time.budget",
            "arguments": {
                "deadlineAt": "2999-01-01T00:00:00Z",
                "estimatedNextSeconds": 20,
                "verificationReserveSeconds": 10,
                "optional": True,
            },
        },
    )

    assert response["result"]["structuredContent"]["shouldContinue"] is True
    assert "task" not in response["result"]


def test_scoped_autonomy_grant_avoids_repeated_in_scope_approval_and_can_be_revoked(tmp_path: pathlib.Path) -> None:
    server = NeyviaMCPServer(tmp_path)
    granted = _request(
        server,
        "tools/call",
        {
            "name": "neyvia.autonomy.grant",
            "arguments": {
                "missionId": "mission_autonomy",
                "durationSeconds": 900,
                "allowedActions": ["extension.browser.interact", "file_write"],
                "allowedRoots": [str(tmp_path)],
                "destructiveAllowed": False,
            },
        },
    )["result"]["structuredContent"]

    allowed = _request(
        server,
        "tools/call",
        {
            "name": "neyvia.autonomy.check",
            "arguments": {
                "leaseId": granted["leaseId"],
                "action": "file_write",
                "context": {"path": str(tmp_path / "proof.txt")},
            },
        },
        request_id=2,
    )["result"]["structuredContent"]
    denied = _request(
        server,
        "tools/call",
        {
            "name": "neyvia.autonomy.check",
            "arguments": {
                "leaseId": granted["leaseId"],
                "action": "shell_command",
            },
        },
        request_id=3,
    )["result"]["structuredContent"]
    revoked = _request(
        server,
        "tools/call",
        {"name": "neyvia.autonomy.revoke", "arguments": {"leaseId": granted["leaseId"]}},
        request_id=4,
    )["result"]["structuredContent"]

    assert allowed["allowed"] is True
    assert denied["allowed"] is False
    assert denied["reason"] == "action_out_of_scope"
    assert revoked["active"] is False


def test_conversation_question_context_and_constellation_tools_share_one_durable_store(tmp_path: pathlib.Path) -> None:
    server = NeyviaMCPServer(tmp_path)
    chat = server.conversations.create_conversation(kind="chat", title="MCP conversation fabric")
    turn = server.conversations.append_turn(
        chat["conversationId"],
        role="assistant",
        content="Use durable provenance for every retained decision.",
    )
    server.conversations.put_context_atom(
        chat["conversationId"],
        kind="decision",
        content="Question Branches are read-only.",
        evidence_turn_id=turn["turnId"],
    )
    orchestration = server.conversations.create_conversation(kind="orchestration", title="MCP Constellation")

    search = _request(
        server,
        "tools/call",
        {"name": "neyvia.conversation.search", "arguments": {"query": "durable provenance"}},
    )["result"]["structuredContent"]
    branch = _request(
        server,
        "tools/call",
        {
            "name": "neyvia.question.branch",
            "arguments": {"parentConversationId": chat["conversationId"], "question": "What can this branch change?"},
        },
        request_id=2,
    )["result"]["structuredContent"]
    denied = _request(
        server,
        "tools/call",
        {
            "name": "neyvia.question.action.check",
            "arguments": {"conversationId": branch["conversationId"], "action": "file.write"},
        },
        request_id=3,
    )["result"]["structuredContent"]
    context = _request(
        server,
        "tools/call",
        {"name": "neyvia.context.retrieve", "arguments": {"query": "read-only"}},
        request_id=4,
    )["result"]["structuredContent"]
    graph = _request(
        server,
        "tools/call",
        {
            "name": "neyvia.orchestration.plan",
            "arguments": {
                "conversationId": orchestration["conversationId"],
                "tasks": [
                    {"id": "inspect", "title": "Inspect", "assignedScope": ["src"]},
                    {"id": "verify", "title": "Verify", "dependencies": ["inspect"], "assignedScope": ["tests"]},
                ],
            },
        },
        request_id=5,
    )["result"]["structuredContent"]

    assert search["results"][0]["conversationId"] == chat["conversationId"]
    assert branch["capabilityPolicy"]["readOnly"] is True
    assert denied["allowed"] is False
    assert context["items"][0]["evidenceTurnId"] == turn["turnId"]
    assert graph["nodes"][1]["wave"] == 1
