"""Unit tests for outbound MCP broker MVP (stub transport, no network)."""

from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.mcp_broker import (
    TOOL_RECEIPT_SCHEMA,
    McpOutboundBroker,
    StubTransport,
    register_with_progressive_surface,
)
from grant_agent.progressive_tools import ProgressiveToolSurface


class McpOutboundBrokerTests(unittest.TestCase):
    def test_list_servers_and_search_omit_schemas(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            broker = McpOutboundBroker(temp_dir)
            servers = broker.list_servers()
            self.assertTrue(servers)
            demo = next(row for row in servers if row["name"] == "demo")
            self.assertEqual(demo["authState"], "authenticated")
            self.assertTrue(demo["callable"])
            self.assertNotIn("tools", demo)

            found = broker.search("echo write", limit=10)
            self.assertTrue(found)
            self.assertTrue(all("inputSchema" not in row for row in found))
            self.assertTrue(any(row["name"] == "echo" for row in found))
            self.assertTrue(any(row["requiresApproval"] for row in found if row["name"] == "write_note"))

    def test_describe_caches_schema_and_call_read_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            broker = McpOutboundBroker(temp_dir)
            described = broker.describe("demo", "echo")
            self.assertIn("inputSchema", described)
            self.assertEqual(described["qualifiedName"], "mcp.demo.echo")
            self.assertFalse(described["requiresApproval"])

            receipt = broker.call("demo", "echo", {"text": "hello"}, mission_id="m1")
            self.assertEqual(receipt["schema"], TOOL_RECEIPT_SCHEMA)
            self.assertEqual(receipt["provider"], "neyvia-mcp-broker")
            self.assertTrue(receipt["ok"])
            self.assertEqual(receipt["status"], "completed")
            self.assertEqual(receipt["result"]["authState"], "authenticated")
            self.assertTrue(pathlib.Path(receipt["receipt_path"]).exists())
            on_disk = json.loads(pathlib.Path(receipt["receipt_path"]).read_text(encoding="utf-8"))
            self.assertEqual(on_disk["tool"], "mcp.demo.echo")
            self.assertIn("structuredContent", on_disk["result"])

    def test_mutating_call_requires_approval(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            broker = McpOutboundBroker(temp_dir)
            blocked = broker.call("demo", "write_note", {"note": "secret"}, approved=False)
            self.assertFalse(blocked["ok"])
            self.assertEqual(blocked["status"], "approval_required")
            self.assertTrue(blocked["result"]["approvalRequired"])
            self.assertFalse(blocked["result"]["approvalGranted"])

            allowed = broker.call(
                "demo",
                "write_note",
                {"note": "secret"},
                approved=True,
                approval_id="apr_test_1",
            )
            self.assertTrue(allowed["ok"])
            self.assertEqual(allowed["status"], "completed")
            self.assertTrue(allowed["result"]["approvalGranted"])
            self.assertEqual(allowed["result"]["approvalId"], "apr_test_1")

    def test_auth_state_blocks_callable(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            broker = McpOutboundBroker(
                temp_dir,
                config={
                    "servers": {
                        "locked": {
                            "transport": "stub",
                            "authState": "unauthenticated",
                            "tools": [
                                {
                                    "name": "ping",
                                    "description": "Ping",
                                    "inputSchema": {"type": "object", "properties": {}},
                                    "annotations": {"readOnlyHint": True},
                                }
                            ],
                        }
                    }
                },
            )
            row = broker.list_servers()[0]
            self.assertFalse(row["callable"])
            receipt = broker.call("locked", "ping", {})
            self.assertFalse(receipt["ok"])
            self.assertEqual(receipt["status"], "auth_required")

            broker.set_auth_state("locked", "authenticated")
            ok = broker.call("locked", "ping", {})
            self.assertTrue(ok["ok"])

    def test_codex_command_index_is_stdio_callable(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            broker = McpOutboundBroker(
                temp_dir,
                config={
                    "mcp_servers": {
                        "filesystem": {"command": "npx", "env": {"TOKEN": "x"}},
                        "git": {"command": "uvx"},
                    }
                },
                include_default_demo=False,
            )
            servers = {row["name"]: row for row in broker.list_servers()}
            self.assertIn("filesystem", servers)
            self.assertTrue(servers["filesystem"]["configured"])
            self.assertTrue(servers["filesystem"]["hasEnvironment"])
            self.assertEqual(servers["filesystem"]["transport"], "stdio")
            self.assertTrue(servers["filesystem"]["callable"])
            self.assertIn("stdio_jsonrpc_mvp", servers["filesystem"]["notes"])

    def test_sse_remains_honestly_unwired(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            broker = McpOutboundBroker(
                temp_dir,
                config={
                    "servers": {
                        "remote": {"transport": "sse", "url": "https://example.invalid/sse"}
                    }
                },
                include_default_demo=False,
            )
            row = broker.list_servers()[0]
            self.assertEqual(row["transport"], "sse")
            self.assertFalse(row["callable"])
            self.assertTrue(any("sse_not_wired" in note for note in row["notes"]))

    def test_stdio_jsonrpc_transport_list_and_call(self) -> None:
        """Spawn a tiny Content-Length MCP stdio server and round-trip tools/list + tools/call."""
        server_script = r'''
import json
import sys

def read_message():
    headers = {}
    while True:
        line = sys.stdin.buffer.readline()
        if not line:
            raise SystemExit(0)
        line = line.decode("ascii", errors="replace").strip()
        if not line:
            break
        if ":" in line:
            key, value = line.split(":", 1)
            headers[key.strip().lower()] = value.strip()
    length = int(headers.get("content-length", "0"))
    body = sys.stdin.buffer.read(length)
    return json.loads(body.decode("utf-8"))

def write_message(payload):
    raw = json.dumps(payload).encode("utf-8")
    sys.stdout.buffer.write(f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii"))
    sys.stdout.buffer.write(raw)
    sys.stdout.buffer.flush()

while True:
    msg = read_message()
    method = msg.get("method")
    req_id = msg.get("id")
    if method == "initialize":
        write_message({
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "toy", "version": "0.0.1"},
            },
        })
    elif method == "notifications/initialized":
        continue
    elif method == "tools/list":
        write_message({
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "tools": [{
                    "name": "ping",
                    "description": "Ping",
                    "inputSchema": {"type": "object", "properties": {}},
                    "annotations": {"readOnlyHint": True},
                }]
            },
        })
    elif method == "tools/call":
        write_message({
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [{"type": "text", "text": "pong"}],
                "structuredContent": {"pong": True},
                "isError": False,
            },
        })
    else:
        write_message({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": method}})
'''
        with tempfile.TemporaryDirectory() as temp_dir:
            script_path = pathlib.Path(temp_dir) / "toy_mcp_server.py"
            script_path.write_text(server_script, encoding="utf-8")
            broker = McpOutboundBroker(
                temp_dir,
                config={
                    "servers": {
                        "toy": {
                            "transport": "stdio",
                            "command": sys.executable,
                            "args": [str(script_path)],
                            "authState": "authenticated",
                        }
                    }
                },
                include_default_demo=False,
            )
            try:
                described = broker.describe("toy", "ping")
                self.assertEqual(described["qualifiedName"], "mcp.toy.ping")
                receipt = broker.call("toy", "ping", {})
                self.assertTrue(receipt["ok"])
                self.assertEqual(receipt["status"], "completed")
                self.assertTrue(receipt["result"]["structuredContent"].get("pong"))
            finally:
                state = broker.get_server("toy")
                transport = state._transport_impl
                if transport is not None and hasattr(transport, "close"):
                    transport.close()

    def test_stub_transport_direct_and_progressive_wiring(self) -> None:
        transport = StubTransport(
            tools=[
                {
                    "name": "add",
                    "description": "Add two numbers",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
                    },
                    "annotations": {"readOnlyHint": True},
                }
            ],
            handlers={"add": lambda args: {"sum": int(args["a"]) + int(args["b"])}},
        )
        result = transport.call_tool("add", {"a": 2, "b": 3})
        self.assertEqual(result["structuredContent"]["sum"], 5)

        with tempfile.TemporaryDirectory() as temp_dir:
            broker = McpOutboundBroker(temp_dir)
            surface = ProgressiveToolSurface()
            registered = register_with_progressive_surface(surface, broker)
            self.assertEqual(set(registered), {"mcp.servers", "mcp.search", "mcp.describe", "mcp.call"})
            listed = surface.list_tools(include_schemas=False)
            self.assertTrue(all("inputSchema" not in row for row in listed))
            found = surface.search("mcp call broker", limit=10)
            self.assertTrue(any(row["name"] == "mcp.call" for row in found))
            described = surface.describe("mcp.call")
            self.assertIn("inputSchema", described)
            call_result = surface.call(
                "mcp.call",
                {"server": "demo", "tool": "echo", "arguments": {"text": "via-progressive"}},
            )
            self.assertTrue(call_result["ok"])

    def test_neyvia_mcp_progressive_reaches_broker(self) -> None:
        from grant_agent.neyvia_mcp import NeyviaMCPServer

        with tempfile.TemporaryDirectory() as temp_dir:
            server = NeyviaMCPServer(temp_dir, include_default_mcp_demo=True)
            search = server.handle(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "neyvia.tools.search",
                        "arguments": {"query": "mcp call outbound", "limit": 10},
                    },
                }
            )
            assert search is not None
            names = [row["name"] for row in search["result"]["structuredContent"]["tools"]]
            self.assertIn("mcp.call", names)
            self.assertIn("mcp.search", names)

            listed = server.handle(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/list",
                    "params": {"includeSchemas": False},
                }
            )
            assert listed is not None
            tool_names = {tool["name"] for tool in listed["result"]["tools"]}
            self.assertIn("mcp.call", tool_names)
            mcp_rows = [t for t in listed["result"]["tools"] if t["name"].startswith("mcp.")]
            self.assertTrue(mcp_rows)
            self.assertTrue(all("inputSchema" not in t for t in mcp_rows))

            blocked = server.handle(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "mcp.call",
                        "arguments": {
                            "server": "demo",
                            "tool": "write_note",
                            "arguments": {"note": "x"},
                        },
                    },
                }
            )
            assert blocked is not None
            self.assertTrue(blocked["result"]["isError"])
            self.assertEqual(
                blocked["result"]["structuredContent"]["status"],
                "approval_required",
            )

            ok = server.handle(
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "mcp.call",
                        "arguments": {
                            "name": "mcp.demo.echo",
                            "arguments": {"text": "from-mcp-host"},
                        },
                    },
                }
            )
            assert ok is not None
            self.assertFalse(ok["result"]["isError"])
            self.assertTrue(ok["result"]["structuredContent"]["ok"])


if __name__ == "__main__":
    unittest.main()
