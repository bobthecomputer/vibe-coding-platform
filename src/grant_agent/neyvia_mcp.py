from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .capability_service import (
    CapabilityService,
    register_with_progressive_surface as register_capability_tools,
)
from .crashproof import CrashProofStore
from .mcp_broker import (
    PROGRESSIVE_MCP_TOOLS,
    McpOutboundBroker,
    mcp_tool_specs,
    register_with_progressive_surface as register_mcp_broker_with_progressive_surface,
)
from .neyvia_conversations import NeyviaConversationStore
from .progressive_tools import ProgressiveToolSurface, ProgressiveToolSpec, catalog_rows_without_schemas
from .ui_tools import (
    TOOL_NAMES,
    default_ui_surface,
    register_with_progressive_surface,
    ui_tool_specs,
)


MCP_PROTOCOL_VERSION = "2025-11-25"
SERVER_NAME = "neyvia-crash-proof"
SERVER_VERSION = "0.1.0"


def _object_schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
    }
    if required:
        schema["required"] = required
    return schema


class NeyviaMCPServer:
    """Sessionless MCP JSON-RPC host backed by the durable N-E-Y-V-I-A store."""

    def __init__(self, root: str | Path, *, include_default_mcp_demo: bool = False) -> None:
        self.root = Path(root).resolve()
        self.store = CrashProofStore(self.root)
        self.conversations = NeyviaConversationStore(
            self.root,
            database_path=self.store.database_path,
        )
        self.ui_tools = default_ui_surface()
        self.mcp_broker = McpOutboundBroker(
            self.root,
            include_default_demo=include_default_mcp_demo,
        )
        self.capability_os = CapabilityService(
            self.root,
            include_default_mcp_demo=include_default_mcp_demo,
        )
        self.tools = self._tool_catalog()
        self._progressive = self._build_progressive_surface()
        known_tool_names = {str(item.get("name") or "") for item in self.tools}
        for item in self._progressive.list_tools(include_schemas=True):
            if (
                item.get("category")
                not in {"capability-os", "model-tool-intelligence", "tool-authoring", "computer-use"}
                or item["name"] in known_tool_names
            ):
                continue
            self.tools.append(
                {
                    "name": item["name"],
                    "title": item["name"],
                    "description": item.get("description") or "",
                    "inputSchema": item.get("inputSchema") or {"type": "object"},
                    "annotations": item.get("annotations") or {},
                }
            )
        self.tools.sort(key=lambda item: str(item.get("name") or ""))
        # Prefer live ProgressiveToolSurface discovery; also try NAS NativeToolRegistry if present.
        self._native_ui_registered: list[str] = []
        try:
            from .native_tools import NativeToolRegistry  # type: ignore

            from .ui_tools import register_with_native_registry

            self.native_tools = NativeToolRegistry(self.root)
            self._native_ui_registered = register_with_native_registry(
                self.native_tools,
                self.ui_tools,
            )
        except Exception:
            self.native_tools = None

    def handle(self, request: dict[str, Any]) -> dict[str, Any] | None:
        request_id = request.get("id")
        if request.get("jsonrpc") != "2.0":
            return self._error(request_id, -32600, "Invalid Request")
        method = request.get("method")
        params = request.get("params") or {}
        if method == "notifications/initialized":
            return None
        try:
            if method == "initialize":
                return self._response(request_id, self._initialize(params))
            if method == "ping":
                return self._response(request_id, {})
            if method == "tools/list":
                include_schemas = bool(params.get("includeSchemas", True))
                # Progressive hot path: prefer search→describe→call. When callers
                # explicitly set includeSchemas=false, omit full input schemas.
                tools = catalog_rows_without_schemas(
                    self.tools,
                    include_schemas=include_schemas,
                )
                return self._response(
                    request_id,
                    {
                        "tools": tools,
                        "discovery": self._progressive.discovery_contract(),
                    },
                )
            if method == "tools/call":
                return self._response(request_id, self._call_tool(params))
            if method == "tasks/get":
                return self._response(request_id, {"task": self._task(params.get("taskId"))})
            if method == "tasks/list":
                tasks = [self._task(row["taskId"]) for row in self.store.list_tasks(limit=200)]
                return self._response(request_id, {"tasks": tasks})
            if method == "tasks/cancel":
                return self._response(request_id, {"task": self._cancel_task(params.get("taskId"))})
            if method == "tasks/result":
                return self._response(request_id, self._task_result(params.get("taskId")))
            return self._error(request_id, -32601, f"Method not found: {method}")
        except (KeyError, ValueError) as exc:
            return self._error(request_id, -32602, str(exc))
        except RuntimeError as exc:
            return self._error(request_id, -32002, str(exc))
        except Exception as exc:  # protocol boundary
            return self._error(request_id, -32603, str(exc))

    def _build_progressive_surface(self) -> ProgressiveToolSurface:
        surface = ProgressiveToolSurface()
        for tool in self.tools:
            # ui.* / mcp.* tools are registered with callable handlers below; skip catalog stubs here.
            name = str(tool["name"])
            if name in TOOL_NAMES or name in PROGRESSIVE_MCP_TOOLS:
                continue
            surface.register(
                ProgressiveToolSpec(
                    name=name,
                    description=str(tool.get("description") or ""),
                    category="mcp",
                    input_schema=dict(tool.get("inputSchema") or {}),
                    annotations=dict(tool.get("annotations") or {}),
                )
            )
        register_with_progressive_surface(surface, self.ui_tools)
        register_mcp_broker_with_progressive_surface(surface, self.mcp_broker)
        register_capability_tools(surface, self.capability_os)
        return surface

    def _initialize(self, params: dict[str, Any]) -> dict[str, Any]:
        requested = str(params.get("protocolVersion") or MCP_PROTOCOL_VERSION)
        protocol_version = MCP_PROTOCOL_VERSION if requested != MCP_PROTOCOL_VERSION else requested
        return {
            "protocolVersion": protocol_version,
            "capabilities": {
                "tools": {"listChanged": False},
                "tasks": {
                    "list": {},
                    "cancel": {},
                    "requests": {"tools": {"call": {}}},
                },
            },
            "serverInfo": {
                "name": SERVER_NAME,
                "title": "N-E-Y-V-I-A Crash-Proof Runtime",
                "version": SERVER_VERSION,
                "description": "Durable sparse tasks, time budgets, results, and scoped autonomy.",
            },
        }

    def _call_tool(self, params: dict[str, Any]) -> dict[str, Any]:
        name = str(params.get("name") or "")
        arguments = params.get("arguments") or {}
        definitions = {tool["name"]: tool for tool in self.tools}
        if name not in definitions:
            raise KeyError(f"Unknown tool: {name}")

        if name == "neyvia.time.now":
            now = datetime.now(timezone.utc)
            return self._tool_result(
                {
                    "utc": now.isoformat().replace("+00:00", "Z"),
                    "unixSeconds": now.timestamp(),
                    "timezone": "UTC",
                }
            )
        if name == "neyvia.tools.search":
            return self._tool_result(
                {
                    "schema": "neyvia.progressive_tools.search.v1",
                    "flow": ["search", "describe", "call"],
                    "tools": self._progressive.search(
                        str(arguments.get("query") or ""),
                        limit=int(arguments.get("limit") or 8),
                    ),
                }
            )
        if name == "neyvia.tools.describe":
            return self._tool_result(self._progressive.describe(str(arguments.get("name") or "")))
        if (
            name.startswith("capability.")
            or name.startswith("artifact.")
            or name.startswith("model.tools.")
            or name.startswith("tool.author.")
            or name.startswith("computer_use.")
        ):
            result = self._progressive.call(
                name,
                arguments if isinstance(arguments, dict) else {},
            )
            status = str(result.get("status") or "") if isinstance(result, dict) else ""
            return self._tool_result(
                result,
                is_error=status
                in {
                    "approval_required",
                    "permission_denied",
                    "adapter_required",
                    "failed",
                },
            )
        if name in TOOL_NAMES:
            result = self.ui_tools.call(name, arguments if isinstance(arguments, dict) else {})
            return self._tool_result(result, is_error=not bool(result.get("ok", True)))
        if name in PROGRESSIVE_MCP_TOOLS:
            result = self._progressive.call(name, arguments if isinstance(arguments, dict) else {})
            if name == "mcp.call" and isinstance(result, dict):
                is_error = not bool(result.get("ok", False)) or str(result.get("status") or "") in {
                    "approval_required",
                    "auth_required",
                    "failed",
                }
                return self._tool_result(result, is_error=is_error)
            return self._tool_result(result)
        if name == "neyvia.time.budget":
            return self._tool_result(
                self.store.time_snapshot(
                    deadline_at=arguments.get("deadlineAt"),
                    estimated_next_seconds=arguments.get("estimatedNextSeconds", 0),
                    verification_reserve_seconds=arguments.get("verificationReserveSeconds", 0),
                    optional=bool(arguments.get("optional", False)),
                )
            )
        if name == "neyvia.task.status":
            task = self.store.get_task(str(arguments.get("taskId") or ""))
            return self._tool_result(task)
        if name == "neyvia.result.summary":
            summary = self.store.summarize_result_set(
                str(arguments.get("resultSetId") or ""),
                sample_limit=int(arguments.get("sampleLimit", 5)),
            )
            return self._tool_result(summary)
        if name == "neyvia.autonomy.check":
            result = self.store.autonomy_allows(
                str(arguments.get("leaseId") or ""),
                action=str(arguments.get("action") or ""),
                context=dict(arguments.get("context") or {}),
            )
            return self._tool_result(result, is_error=not result["allowed"])
        if name == "neyvia.autonomy.grant":
            policy = {
                "allowedActions": list(arguments.get("allowedActions") or []),
                "allowedRoots": list(arguments.get("allowedRoots") or []),
                "allowedDomains": list(arguments.get("allowedDomains") or []),
                "destructiveAllowed": bool(arguments.get("destructiveAllowed", False)),
                "publicCommunicationAllowed": bool(arguments.get("publicCommunicationAllowed", False)),
                "maxSpend": max(0, float(arguments.get("maxSpend", 0) or 0)),
            }
            if not policy["allowedActions"]:
                raise ValueError("allowedActions must contain at least one bounded action or '*'")
            lease = self.store.create_autonomy_lease(
                mission_id=str(arguments.get("missionId") or "").strip(),
                session_id=str(arguments.get("sessionId") or "").strip(),
                parent_lease_id=str(arguments.get("parentLeaseId") or "").strip() or None,
                duration_seconds=min(max(1, int(arguments.get("durationSeconds", 3600))), 86400),
                policy=policy,
            )
            return self._tool_result(lease)
        if name == "neyvia.autonomy.revoke":
            return self._tool_result(
                self.store.revoke_autonomy_lease(str(arguments.get("leaseId") or ""))
            )
        if name == "neyvia.conversation.search":
            return self._tool_result(
                self.conversations.search(
                    str(arguments.get("query") or ""),
                    workspace_id=str(arguments.get("workspaceId") or "").strip() or None,
                    kind=str(arguments.get("kind") or "").strip() or None,
                    limit=int(arguments.get("limit") or 30),
                )
            )
        if name == "neyvia.conversation.list":
            return self._tool_result(
                {
                    "schema": "neyvia.conversation-list.v1",
                    "conversations": self.conversations.list_conversations(
                        workspace_id=str(arguments.get("workspaceId") or "").strip() or None,
                        kind=str(arguments.get("kind") or "").strip() or None,
                        limit=int(arguments.get("limit") or 80),
                    ),
                }
            )
        if name == "neyvia.question.branch":
            return self._tool_result(
                self.conversations.create_question_branch(
                    str(arguments.get("parentConversationId") or ""),
                    question=str(arguments.get("question") or ""),
                    title_mode=str(arguments.get("titleMode") or "automatic"),
                )
            )
        if name == "neyvia.question.action.check":
            result = self.conversations.action_allowed(
                str(arguments.get("conversationId") or ""),
                str(arguments.get("action") or ""),
            )
            return self._tool_result(result, is_error=not result["allowed"])
        if name == "neyvia.context.retrieve":
            return self._tool_result(
                self.conversations.retrieve_context(
                    str(arguments.get("query") or ""),
                    workspace_id=str(arguments.get("workspaceId") or "").strip() or None,
                    exclude_conversation_id=str(arguments.get("excludeConversationId") or "").strip() or None,
                    limit=int(arguments.get("limit") or 8),
                )
            )
        if name == "neyvia.orchestration.plan":
            return self._tool_result(
                self.conversations.create_concurrency_plan(
                    str(arguments.get("conversationId") or ""),
                    tasks=list(arguments.get("tasks") or []),
                    max_parallel=int(arguments.get("maxParallel") or 4),
                )
            )
        if name == "neyvia.orchestration.graph":
            return self._tool_result(
                self.conversations.agent_graph(str(arguments.get("conversationId") or ""))
            )

        if definitions[name].get("execution", {}).get("taskSupport") == "required" and not params.get("task"):
            raise RuntimeError(f"{name} requires task-augmented execution")
        task = self._submit_extension_task(name, arguments)
        return {
            "task": self._task(task["taskId"]),
            "_meta": {
                "io.modelcontextprotocol/model-immediate-response": (
                    f"N-E-Y-V-I-A accepted durable task {task['taskId']}. "
                    "Continue other work; inspect it only at a milestone or terminal state."
                )
            },
        }

    def _submit_extension_task(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        mission_id = str(arguments.get("missionId") or "").strip()
        idempotency_key = str(arguments.get("idempotencyKey") or "").strip()
        if not mission_id or not idempotency_key:
            raise ValueError("missionId and idempotencyKey are required")
        kinds = {
            "neyvia.research.start": "extension.research",
            "neyvia.browser.start": "extension.browser",
            "neyvia.computer.start": "extension.computer-use",
            "neyvia.training.batch.start": "extension.model-training-batch",
        }
        payload = dict(arguments)
        task = self.store.submit_task(
            mission_id=mission_id,
            kind=kinds[name],
            idempotency_key=idempotency_key,
            payload=payload,
            deadline_at=arguments.get("deadlineAt"),
            permission_lease_id=arguments.get("autonomyLeaseId"),
        )
        if name == "neyvia.training.batch.start" and not task["deduplicated"]:
            model_count = max(1, min(int(arguments.get("modelCount", 1)), 128))
            for index in range(model_count):
                self.store.submit_task(
                    mission_id=mission_id,
                    kind="model.train",
                    idempotency_key=f"{idempotency_key}:model:{index:03d}",
                    parent_task_id=task["taskId"],
                    payload={
                        "batchTaskId": task["taskId"],
                        "modelIndex": index,
                        "training": arguments.get("training") or {},
                        "wakePolicy": "terminal_or_input_only",
                    },
                    deadline_at=arguments.get("deadlineAt"),
                    permission_lease_id=arguments.get("autonomyLeaseId"),
                )
        return task

    def _cancel_task(self, task_id: Any) -> dict[str, Any]:
        task = self.store.get_task(str(task_id or ""))
        if task["status"] not in {"completed", "failed", "cancelled"}:
            task = self.store.transition_task(task["taskId"], "cancelled")
        return self._task(task["taskId"])

    def _task_result(self, task_id: Any) -> dict[str, Any]:
        task = self.store.get_task(str(task_id or ""))
        if task["status"] not in {"completed", "failed", "cancelled", "input_required"}:
            raise RuntimeError("task result is not available yet")
        payload = task["result"] if task["status"] == "completed" else task["error"] or task["checkpoint"] or task
        return {
            **self._tool_result(payload, is_error=task["status"] in {"failed", "cancelled"}),
            "_meta": {"io.modelcontextprotocol/related-task": {"taskId": task["taskId"]}},
        }

    def _task(self, task_id: Any) -> dict[str, Any]:
        task = self.store.get_task(str(task_id or ""))
        status = {
            "queued": "working",
            "waiting": "working",
            "working": "working",
            "input_required": "input_required",
            "completed": "completed",
            "failed": "failed",
            "cancelled": "cancelled",
        }[task["status"]]
        return {
            "taskId": task["taskId"],
            "status": status,
            "statusMessage": self._status_message(task),
            "createdAt": task["createdAt"],
            "lastUpdatedAt": task["updatedAt"],
            "pollInterval": 5000,
        }

    @staticmethod
    def _status_message(task: dict[str, Any]) -> str:
        if task["status"] == "queued":
            return "Persisted and waiting for an eligible background worker."
        if task["status"] == "waiting":
            return "Background work is waiting for its deterministic wake time."
        if task["status"] == "input_required":
            return "N-E-Y-V-I-A needs user input before continuing."
        return f"Task is {task['status'].replace('_', ' ')}."

    @staticmethod
    def _tool_result(payload: Any, *, is_error: bool = False) -> dict[str, Any]:
        structured = payload if isinstance(payload, dict) else {"value": payload}
        return {
            "content": [{"type": "text", "text": json.dumps(structured, ensure_ascii=False)}],
            "structuredContent": structured,
            "isError": is_error,
        }

    @staticmethod
    def _response(request_id: Any, result: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    @staticmethod
    def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}

    @staticmethod
    def _tool_catalog() -> list[dict[str, Any]]:
        mission_task_properties = {
            "missionId": {"type": "string", "minLength": 1},
            "idempotencyKey": {"type": "string", "minLength": 1},
            "deadlineAt": {"type": "string", "format": "date-time"},
            "autonomyLeaseId": {"type": "string"},
        }
        task_tools = [
            (
                "neyvia.research.start",
                "Start Resumable Research",
                "Persist a research request and return immediately with a durable task handle.",
                {**mission_task_properties, "query": {"type": "string", "minLength": 1}},
                ["missionId", "idempotencyKey", "query"],
            ),
            (
                "neyvia.browser.start",
                "Start Resumable Browser Work",
                "Persist a browser objective with checkpoint and recovery semantics.",
                {**mission_task_properties, "objective": {"type": "string"}, "startUrl": {"type": "string"}},
                ["missionId", "idempotencyKey", "objective"],
            ),
            (
                "neyvia.computer.start",
                "Start Resumable Computer Use",
                "Persist a bounded desktop objective that background workers can checkpoint and resume.",
                {**mission_task_properties, "objective": {"type": "string"}, "application": {"type": "string"}},
                ["missionId", "idempotencyKey", "objective"],
            ),
            (
                "neyvia.training.batch.start",
                "Start Sparse Model Training Batch",
                "Persist one to 128 model-training jobs without holding a model turn while they run.",
                {
                    **mission_task_properties,
                    "modelCount": {"type": "integer", "minimum": 1, "maximum": 128},
                    "training": {"type": "object"},
                },
                ["missionId", "idempotencyKey", "modelCount"],
            ),
        ]
        catalog = [
            {
                "name": name,
                "title": title,
                "description": description,
                "inputSchema": _object_schema(properties, required),
                "execution": {"taskSupport": "required"},
                "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True},
            }
            for name, title, description, properties, required in task_tools
        ]
        catalog.extend(
            [
                {
                    "name": "neyvia.time.now",
                    "title": "Current Time",
                    "description": "Return a precise UTC timestamp without using a model turn to infer time.",
                    "inputSchema": _object_schema({}),
                    "annotations": {"readOnlyHint": True},
                },
                {
                    "name": "neyvia.tools.search",
                    "title": "Search Tools (Progressive)",
                    "description": "Search callable tools without dumping full schemas. Prefer search → describe → call.",
                    "inputSchema": _object_schema(
                        {
                            "query": {"type": "string"},
                            "limit": {"type": "integer", "minimum": 1, "maximum": 20},
                        }
                    ),
                    "annotations": {"readOnlyHint": True},
                },
                {
                    "name": "neyvia.tools.describe",
                    "title": "Describe Tool (Progressive)",
                    "description": "Return one tool schema after search. Do not list all schemas by default.",
                    "inputSchema": _object_schema(
                        {"name": {"type": "string", "minLength": 1}},
                        ["name"],
                    ),
                    "annotations": {"readOnlyHint": True},
                },
                {
                    "name": "neyvia.time.budget",
                    "title": "Deadline Budget",
                    "description": "Decide deterministically whether optional work fits before a deadline and verification reserve.",
                    "inputSchema": _object_schema(
                        {
                            "deadlineAt": {"type": "string", "format": "date-time"},
                            "estimatedNextSeconds": {"type": "number", "minimum": 0},
                            "verificationReserveSeconds": {"type": "number", "minimum": 0},
                            "optional": {"type": "boolean"},
                        }
                    ),
                    "annotations": {"readOnlyHint": True},
                },
                {
                    "name": "neyvia.task.status",
                    "title": "Durable Task Status",
                    "description": "Read a persisted task status and checkpoint.",
                    "inputSchema": _object_schema({"taskId": {"type": "string"}}, ["taskId"]),
                    "annotations": {"readOnlyHint": True},
                },
                {
                    "name": "neyvia.result.summary",
                    "title": "Result Set Summary",
                    "description": "Return a compact deduplicated summary instead of injecting every intermediate result.",
                    "inputSchema": _object_schema(
                        {"resultSetId": {"type": "string"}, "sampleLimit": {"type": "integer", "minimum": 0, "maximum": 20}},
                        ["resultSetId"],
                    ),
                    "annotations": {"readOnlyHint": True},
                },
                {
                    "name": "neyvia.autonomy.grant",
                    "title": "Grant Scoped Autonomy",
                    "description": "Create an expiring mission or session permission lease so repeated in-scope approvals are unnecessary.",
                    "inputSchema": _object_schema(
                        {
                            "missionId": {"type": "string", "minLength": 1},
                            "sessionId": {"type": "string"},
                            "parentLeaseId": {"type": "string"},
                            "durationSeconds": {"type": "integer", "minimum": 1, "maximum": 86400},
                            "allowedActions": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                            "allowedRoots": {"type": "array", "items": {"type": "string"}},
                            "allowedDomains": {"type": "array", "items": {"type": "string"}},
                            "destructiveAllowed": {"type": "boolean"},
                            "publicCommunicationAllowed": {"type": "boolean"},
                            "maxSpend": {"type": "number", "minimum": 0},
                        },
                        ["missionId", "durationSeconds", "allowedActions"],
                    ),
                    "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False},
                },
                {
                    "name": "neyvia.autonomy.check",
                    "title": "Autonomy Lease Check",
                    "description": "Check an action against a scoped, expiring permission lease and return a concrete reason.",
                    "inputSchema": _object_schema(
                        {
                            "leaseId": {"type": "string"},
                            "action": {"type": "string"},
                            "context": {"type": "object"},
                        },
                        ["leaseId", "action"],
                    ),
                    "annotations": {"readOnlyHint": True},
                },
                {
                    "name": "neyvia.autonomy.revoke",
                    "title": "Revoke Scoped Autonomy",
                    "description": "Immediately revoke a permission lease and all child use that depends on it.",
                    "inputSchema": _object_schema({"leaseId": {"type": "string"}}, ["leaseId"]),
                    "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True},
                },
                {
                    "name": "neyvia.conversation.list",
                    "title": "List Unified Conversations",
                    "description": "List Chat and Orchestration conversations together in meaningful-activity recency order.",
                    "inputSchema": _object_schema(
                        {
                            "workspaceId": {"type": "string"},
                            "kind": {"type": "string", "enum": ["chat", "orchestration"]},
                            "limit": {"type": "integer", "minimum": 1, "maximum": 1000},
                        }
                    ),
                    "annotations": {"readOnlyHint": True},
                },
                {
                    "name": "neyvia.conversation.search",
                    "title": "Search Conversation Fabric",
                    "description": "Search titles, dialogue, context atoms, artifacts, and orchestration evidence with provenance.",
                    "inputSchema": _object_schema(
                        {
                            "query": {"type": "string", "minLength": 1},
                            "workspaceId": {"type": "string"},
                            "kind": {"type": "string", "enum": ["chat", "orchestration"]},
                            "limit": {"type": "integer", "minimum": 1, "maximum": 100},
                        },
                        ["query"],
                    ),
                    "annotations": {"readOnlyHint": True},
                },
                {
                    "name": "neyvia.question.branch",
                    "title": "Create Read-Only Question Branch",
                    "description": "Create a durable Ask branch that inherits parent context but cannot mutate files, systems, or external services.",
                    "inputSchema": _object_schema(
                        {
                            "parentConversationId": {"type": "string", "minLength": 1},
                            "question": {"type": "string", "minLength": 1},
                            "titleMode": {"type": "string", "enum": ["off", "suggest", "automatic"]},
                        },
                        ["parentConversationId", "question"],
                    ),
                    "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False},
                },
                {
                    "name": "neyvia.question.action.check",
                    "title": "Check Question Branch Action",
                    "description": "Enforce the host-level read-only policy for an Ask branch before a tool can run.",
                    "inputSchema": _object_schema(
                        {"conversationId": {"type": "string"}, "action": {"type": "string"}},
                        ["conversationId", "action"],
                    ),
                    "annotations": {"readOnlyHint": True},
                },
                {
                    "name": "neyvia.context.retrieve",
                    "title": "Retrieve Cited Context",
                    "description": "Return a bounded, expiring Context Atlas packet from authorized prior conversations.",
                    "inputSchema": _object_schema(
                        {
                            "query": {"type": "string", "minLength": 1},
                            "workspaceId": {"type": "string"},
                            "excludeConversationId": {"type": "string"},
                            "limit": {"type": "integer", "minimum": 1, "maximum": 50},
                        },
                        ["query"],
                    ),
                    "annotations": {"readOnlyHint": True},
                },
                {
                    "name": "neyvia.orchestration.plan",
                    "title": "Build Dependency-Aware Constellation",
                    "description": "Create a bounded parallel execution graph that preserves dependencies and separates overlapping write scopes.",
                    "inputSchema": _object_schema(
                        {
                            "conversationId": {"type": "string", "minLength": 1},
                            "tasks": {"type": "array", "minItems": 1, "items": {"type": "object"}},
                            "maxParallel": {"type": "integer", "minimum": 1, "maximum": 16},
                        },
                        ["conversationId", "tasks"],
                    ),
                    "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False},
                },
                {
                    "name": "neyvia.orchestration.graph",
                    "title": "Read Constellation Graph",
                    "description": "Read agent nodes, lifecycle stages, dependencies, and the latest synthesis result.",
                    "inputSchema": _object_schema({"conversationId": {"type": "string"}}, ["conversationId"]),
                    "annotations": {"readOnlyHint": True},
                },
            ]
        )
        for spec in ui_tool_specs():
            catalog.append(
                {
                    "name": str(spec["name"]),
                    "title": str(spec["name"]),
                    "description": str(spec["description"]),
                    "inputSchema": dict(spec.get("input_schema") or {}),
                    "annotations": {
                        "readOnlyHint": str(spec.get("mutability_class") or "read") == "read",
                        "compactOnly": True,
                        "treeOmitted": True,
                    },
                }
            )
        for spec in mcp_tool_specs():
            catalog.append(
                {
                    "name": str(spec["name"]),
                    "title": str(spec["name"]),
                    "description": str(spec["description"]),
                    "inputSchema": dict(spec.get("input_schema") or {}),
                    "annotations": {
                        "readOnlyHint": str(spec.get("mutability_class") or "read") == "read",
                        "brokered": True,
                        "schemasDeferred": True,
                    },
                }
            )
        return sorted(catalog, key=lambda tool: tool["name"])
