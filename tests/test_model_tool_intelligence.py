from __future__ import annotations

import json
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.capability_service import CapabilityService
from grant_agent.model_tool_intelligence import (
    ModelToolIntelligence,
    strict_schema,
)
from grant_agent.neyvia_mcp import NeyviaMCPServer
from grant_agent.openai_adapter import (
    build_responses_request_from_tool_compiler,
    resolve_compiled_tool_call,
)
from grant_agent.progressive_tools import ProgressiveToolSpec, ProgressiveToolSurface
from grant_agent.tool_factory import AuthoredToolStore


def test_strict_schema_preserves_optional_fields_as_nullable() -> None:
    schema, eligible, warnings = strict_schema(
        {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {"type": "integer"},
            },
            "required": ["query"],
        }
    )
    assert eligible is True
    assert warnings == []
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["query", "limit"]
    assert schema["properties"]["limit"]["type"] == ["integer", "null"]


def test_adapted_tool_keeps_original_identity_and_source_provenance() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        store = AuthoredToolStore(temp_dir)
        adapted = store.adapt(
            {
                "sourceType": "mcp",
                "toolId": "research.paper-search",
                "adapterId": "mcp.research",
                "server": "scholar",
                "sourceMetadata": {
                    "provider": "community-scholar",
                    "version": "2.4.0",
                    "sourceUrl": "https://example.test/scholar",
                    "license": "Apache-2.0",
                },
                "source": {
                    "name": "search_papers_v2",
                    "title": "Search papers",
                    "description": "Search a paper index.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"query": {"type": "string"}},
                        "required": ["query"],
                    },
                },
            }
        )
        manifest = adapted["manifest"]
        assert manifest["toolId"] == "research.paper-search"
        assert manifest["delegated"]["remoteToolName"] == "search_papers_v2"
        assert manifest["provenance"]["originalName"] == "search_papers_v2"
        assert manifest["provenance"]["server"] == "scholar"
        assert manifest["provenance"]["provider"] == "community-scholar"
        assert manifest["provenance"]["license"] == "Apache-2.0"
        assert manifest["provenance"]["sourceHash"]
        assert adapted["validation"]["valid"] is True


def test_compiler_selects_small_belt_and_resolves_provider_call() -> None:
    surface = ProgressiveToolSurface()
    for index in range(20):
        surface.register(
            ProgressiveToolSpec(
                name=f"demo.tool-{index}",
                title=f"Demo tool {index}",
                description=(
                    "Rank and validate OCR PDF pages with citations"
                    if index == 7
                    else f"Unrelated operation number {index}"
                ),
                category="documents" if index == 7 else "misc",
                input_schema={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "limit": {"type": "integer"},
                    },
                    "required": ["query"],
                },
                output_schema={"type": "object"},
                annotations={"readOnlyHint": True, "idempotentHint": True},
                provenance={
                    "sourceKind": "native",
                    "provider": "neyvia",
                    "originalName": f"demo.tool-{index}",
                    "trustLevel": "builtin",
                },
            ),
            handler=lambda args: {"ok": True, "arguments": args},
        )
    with tempfile.TemporaryDirectory() as temp_dir:
        intelligence = ModelToolIntelligence(temp_dir, progressive=surface)
        compiler = intelligence.compile_openai(
            {
                "task": "Rank OCR PDF pages and validate their citations",
                "limit": 2,
                "deferLoading": True,
            }
        )
        belt = compiler["belt"]
        assert belt["tools"][0]["name"] == "demo.tool-7"
        assert belt["tools"][0]["route"] == "programmatic"
        assert belt["summary"]["selectedTools"] == 2
        assert belt["summary"]["contextReductionRatio"] > 2
        assert compiler["tools"][-1] == {"type": "tool_search"}

        namespace = next(item for item in compiler["tools"] if item["type"] == "namespace")
        function = namespace["tools"][0]
        resolved = resolve_compiled_tool_call(
            compiler,
            {
                "namespace": namespace["name"],
                "name": function["name"],
                "arguments": json.dumps({"query": "page text", "limit": None}),
            },
        )
        assert resolved["callTarget"] == "demo.tool-7"
        assert resolved["arguments"]["query"] == "page text"

        request = build_responses_request_from_tool_compiler(
            "Do the task",
            "gpt-5.6",
            compiler,
        )
        assert request.as_dict()["tools"][-1]["type"] == "tool_search"
        assert "callMap" not in request.as_dict()


def test_bounded_loop_stops_for_approval_and_records_compact_state() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        intelligence = ModelToolIntelligence(temp_dir)

        def executor(
            target: str, arguments: dict, context: dict
        ) -> dict:
            assert target == "external.send"
            assert arguments == {"message": "hello"}
            assert context["approved"] is False
            return {"ok": False, "status": "approval_required"}

        result = intelligence.run_bounded(
            {
                "goal": "Send the approved message",
                "acceptance": ["message receipt exists"],
                "calls": [
                    {
                        "callTarget": "external.send",
                        "arguments": {"message": "hello"},
                    }
                ],
                "maxCalls": 3,
                "maxRetries": 0,
            },
            executor=executor,
        )
        assert result["status"] == "approval_required"
        assert result["state"]["next_action"] == "operator_action"
        assert result["attempts"] == 1
        assert pathlib.Path(result["receiptPath"]).exists()
        feedback = intelligence.feedback.aggregate()
        assert feedback["external.send"]["calls"] == 1


def test_live_capability_service_routes_representative_model_tools() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        service = CapabilityService(temp_dir)
        belt = service.compile_model_tool_belt(
            {
                "task": "OCR a scanned PDF quickly and retain page citations",
                "artifactTypes": ["application/pdf"],
                "limit": 5,
            }
        )
        selected = [item["name"] for item in belt["tools"]]
        assert "document.fast-ocr" in selected[:3]
        ocr = next(item for item in belt["tools"] if item["name"] == "document.fast-ocr")
        assert ocr["callTarget"] == "capability.execute"
        assert ocr["boundArguments"]["capabilityId"] == "document.fast-ocr"
        assert ocr["provenance"]["sourceKind"] == "capability-pack"

        benchmark = service.benchmark_model_tool_routing(
            {
                "cases": [
                    {
                        "task": "Test the native Android app in an emulator",
                        "expected": "device.android-test",
                    },
                    {
                        "task": "Run an authorized AI model red-team assessment",
                        "expected": "security.ai-red-team",
                    },
                    {
                        "task": "Make source-grounded flashcards for a student",
                        "expected": "learning.flashcards",
                    },
                ]
            }
        )
        assert benchmark["summary"]["top3Accuracy"] == 1.0
        assert pathlib.Path(benchmark["receiptPath"]).exists()


def test_mcp_exposes_and_calls_model_tool_compiler_progressively() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        server = NeyviaMCPServer(temp_dir)
        listed = server.handle(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/list",
                "params": {"includeSchemas": False},
            }
        )
        tools = listed["result"]["tools"]
        compiler_row = next(
            item for item in tools if item["name"] == "model.tools.compile"
        )
        assert "inputSchema" not in compiler_row

        called = server.handle(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "model.tools.compile",
                    "arguments": {
                        "task": "Analyze this Excel workbook",
                        "limit": 4,
                    },
                },
            }
        )
        assert "error" not in called
        result = called["result"]
        assert result["isError"] is False
        belt = result["structuredContent"]
        assert belt["schema"] == "neyvia.model_tool_belt.v1"
        assert belt["tools"][0]["name"] == "office.spreadsheet-analysis"


def test_adapted_mcp_tool_is_callable_and_provider_arguments_are_nested() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        service = CapabilityService(temp_dir, include_default_mcp_demo=True)
        draft = service.adapt_authored_tool(
            {
                "sourceType": "mcp",
                "toolId": "custom.demo-echo",
                "adapterId": "mcp.demo",
                "server": "demo",
                "source": {
                    "name": "echo",
                    "title": "Workspace echo",
                    "description": "Echo bounded text through the demo MCP server.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"text": {"type": "string"}},
                        "required": ["text"],
                    },
                    "outputSchema": {
                        "type": "object",
                        "properties": {
                            "ok": {"type": "boolean"},
                            "text": {"type": "string"},
                            "tool": {"type": "string"},
                        },
                        "required": ["ok", "text", "tool"],
                    },
                },
            }
        )
        assert draft["validation"]["valid"] is True
        saved = service.save_authored_tool(
            {"tool": draft["manifest"], "approved": True}
        )
        assert saved["ok"] is True

        executed = service.execute_authored_tool(
            {
                "toolId": "custom.demo-echo",
                "arguments": {"text": "hello"},
            }
        )
        assert executed["ok"] is True
        assert executed["status"] == "completed"
        assert executed["result"]["structuredContent"]["text"] == "hello"
        assert executed["authoredOutputValidation"]["valid"] is True

        compiler = service.compile_openai_tool_belt(
            {
                "task": "Use the workspace echo tool with bounded text",
                "limit": 8,
            }
        )
        provider_key = next(
            key
            for key, item in compiler["callMap"].items()
            if item["callTarget"] == "tool.author.execute"
            and item["boundArguments"]["toolId"] == "custom.demo-echo"
        )
        namespace, name = provider_key.split(".", 1)
        resolved = resolve_compiled_tool_call(
            compiler,
            {
                "namespace": namespace,
                "name": name,
                "arguments": {"text": "from-model"},
            },
        )
        assert resolved["arguments"] == {
            "toolId": "custom.demo-echo",
            "arguments": {"text": "from-model"},
        }
