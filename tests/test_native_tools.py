from __future__ import annotations

import json
import importlib.util
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from grant_agent.action_executor import HybridExecutionAdapter
from grant_agent.models import PlannedStep
from grant_agent.native_tools import NativeToolRegistry


class _PreviewHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        body = b"<!doctype html><html><head><title>Neyvia Preview</title></head><body><main>Native preview proof</main></body></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


class NativeToolTests(unittest.TestCase):
    def test_catalog_search_describe_and_workspace_call_are_receipted(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "README.md").write_text("Neyvia native tool proof\n", encoding="utf-8")
            registry = NativeToolRegistry(root)

            matches = registry.search("take a screenshot")
            self.assertEqual(matches[0]["name"], "preview.screenshot")
            self.assertNotIn("inputSchema", matches[0])
            described = registry.describe("preview.inspect")
            self.assertEqual(described["inputSchema"]["required"], ["url"])
            self.assertEqual(described["schema_version"], "1.1")
            self.assertEqual(described["mutability_class"], "read")
            self.assertIn("page.inspect", described["capabilities"])
            receipt = registry.call("workspace.search", {"query": "Neyvia"})

            self.assertTrue(receipt["ok"])
            self.assertEqual(receipt["result"]["count"], 1)
            self.assertTrue(Path(receipt["receipt_path"]).is_file())
            persisted = json.loads(Path(receipt["receipt_path"]).read_text(encoding="utf-8"))
            self.assertEqual(persisted["schema"], "fluxio.native_tool_receipt.v1")

    def test_tool_protocol_rejects_wrong_types_and_out_of_range_values(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            registry = NativeToolRegistry(Path(temp_dir))

            wrong_type = registry.call("workspace.search", {"query": "Neyvia", "maxResults": "many"})
            out_of_range = registry.call("workspace.search", {"query": "Neyvia", "maxResults": 500})

            self.assertFalse(wrong_type["ok"])
            self.assertIn("must be integer", wrong_type["error"])
            self.assertFalse(out_of_range["ok"])
            self.assertIn("must be at most 200", out_of_range["error"])
            snapshot = registry.snapshot()
            self.assertEqual(snapshot["protocolVersion"], "1.1")
            self.assertIn("validate", snapshot["discovery"]["flow"])

    def test_live_skill_iteration_is_a_receipted_native_tool(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            workspace = temp_root / "workspace"
            workspace.mkdir()
            home = temp_root / "home"
            skill_path = home / ".codex" / "skills" / "live-proof" / "SKILL.md"
            skill_path.parent.mkdir(parents=True)
            original = """---
name: live-proof
description: Improve a skill during the Agent session that is actively using it.
---

# Live proof

Read the current evidence.
"""
            revised = original.replace("Read the current evidence.", "Read the current evidence and record a version receipt.")
            skill_path.write_text(original, encoding="utf-8")

            with mock.patch.object(Path, "home", return_value=home):
                registry = NativeToolRegistry(workspace)
                current = registry.call("skill.live.read", {"skillId": "live-proof", "path": str(skill_path)})
                receipt = registry.call(
                    "skill.live.iterate",
                    {
                        "skillId": "live-proof",
                        "path": str(skill_path),
                        "content": revised,
                        "expectedSha256": current["result"]["sha256"],
                        "sessionId": "chat-live-tool",
                        "request": "Make version proof explicit.",
                    },
                )

            self.assertTrue(current["ok"], current["error"])
            self.assertTrue(receipt["ok"], receipt["error"])
            self.assertEqual(receipt["result"]["sessionId"], "chat-live-tool")
            self.assertEqual(skill_path.read_text(encoding="utf-8"), revised)
            self.assertTrue(Path(receipt["receipt_path"]).is_file())
            self.assertTrue(Path(receipt["result"]["receiptPath"]).is_file())
            described = registry.describe("skill.live.iterate")
            self.assertTrue(described["requires_approval"])
            self.assertFalse(described["parallel_safe"])

    def test_preview_inspect_reads_a_real_local_http_surface(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            server = ThreadingHTTPServer(("127.0.0.1", 0), _PreviewHandler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}/preview"
                receipt = NativeToolRegistry(root).call("preview.inspect", {"url": url})
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)

            self.assertTrue(receipt["ok"])
            self.assertTrue(receipt["result"]["reachable"])
            self.assertEqual(receipt["result"]["title"], "Neyvia Preview")
            self.assertIn("Native preview proof", receipt["result"]["text"])

    def test_harness_selects_screenshot_as_a_native_tool_action(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            adapter = HybridExecutionAdapter()
            policy = adapter.build_policy("builder")
            scope = adapter.prepare_scope(root, "mission_native_tools", requested_scope="direct")
            proposal = adapter.build_action_proposal(
                PlannedStep(
                    step_id="step_preview",
                    title="Capture screenshot",
                    description="Take visual proof from http://127.0.0.1:8123/preview",
                ),
                "Capture the preview screenshot.",
                root,
                [],
                "hermes",
                scope,
                policy,
            )

            self.assertEqual(proposal.kind, "native_tool")
            self.assertEqual(proposal.args["tool"], "preview.screenshot")
            self.assertEqual(
                proposal.args["arguments"]["url"],
                "http://127.0.0.1:8123/preview",
            )
            self.assertFalse(proposal.requires_approval)

    def test_visual_search_catalog_and_ui_inspiration_contract(self) -> None:
        class StubVisualRegistry(NativeToolRegistry):
            def _web_image_search(self, args: dict) -> dict:
                return {
                    "query": args["query"],
                    "provider": "stub-images",
                    "results": [
                        {
                            "title": "Calm agent command center",
                            "image": "https://example.test/ui.png",
                            "thumbnail": "https://example.test/ui-thumb.png",
                            "url": "https://example.test/case-study",
                            "width": 1440,
                            "height": 900,
                            "source": "Example",
                            "sourceDomain": "example.test",
                        }
                    ],
                }

        with tempfile.TemporaryDirectory() as temp_dir:
            registry = StubVisualRegistry(Path(temp_dir))
            matches = registry.search("find UI inspiration")
            self.assertEqual(matches[0]["name"], "ui.inspiration.search")
            receipt = registry.call(
                "ui.inspiration.search",
                {
                    "query": "approval queue",
                    "surface": "agent command center",
                    "platform": "desktop web app",
                    "style": "calm dark",
                    "limit": 8,
                },
            )

            self.assertTrue(receipt["ok"])
            self.assertEqual(receipt["result"]["boardType"], "ui-inspiration")
            self.assertEqual(receipt["result"]["provider"], "stub-images")
            self.assertIn("approval queue agent command center desktop web app calm dark", receipt["result"]["searchQuery"])
            self.assertEqual(receipt["result"]["results"][0]["sourceDomain"], "example.test")

    def test_annotation_rectangle_is_clamped_and_w3c_capture_is_real(self) -> None:
        rectangle = NativeToolRegistry._normalize_percentage_rectangle(
            {"x": 95, "y": -5, "width": 20, "height": 0}
        )
        self.assertEqual(rectangle, {"x": 95.0, "y": 0.0, "width": 5.0, "height": 0.5})

        if importlib.util.find_spec("playwright.sync_api") is None:
            self.skipTest("Playwright is not installed in this test runtime")
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            server = ThreadingHTTPServer(("127.0.0.1", 0), _PreviewHandler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}/preview"
                receipt = NativeToolRegistry(root).call(
                    "preview.annotate",
                    {
                        "url": url,
                        "rectangle": {"x": 10, "y": 12, "width": 30, "height": 24},
                        "comment": "Tighten this card",
                        "viewport": {"width": 800, "height": 600},
                        "delayMs": 0,
                    },
                )
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)

            self.assertTrue(receipt["ok"], receipt["error"])
            result = receipt["result"]
            self.assertEqual(result["annotation"]["@context"], "http://www.w3.org/ns/anno.jsonld")
            self.assertEqual(result["annotation"]["geometry"]["type"], "RECTANGLE")
            self.assertIn("xywh=percent:10.0,12.0,30.0,24.0", result["annotation"]["target"]["selector"]["value"])
            self.assertEqual(len(result["artifacts"]), 4)
            self.assertTrue(all(Path(path).is_file() for path in result["artifacts"]))

    def test_harness_selects_ui_inspiration_as_native_tool_action(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            adapter = HybridExecutionAdapter()
            policy = adapter.build_policy("builder")
            scope = adapter.prepare_scope(root, "mission_ui_inspiration", requested_scope="direct")
            proposal = adapter.build_action_proposal(
                PlannedStep(
                    step_id="step_visual_research",
                    title="Find UI inspiration",
                    description="Find calm approval queue and live preview interface references.",
                ),
                "Research UI inspiration before implementing the review tools.",
                root,
                [],
                "hermes",
                scope,
                policy,
            )

            self.assertEqual(proposal.kind, "native_tool")
            self.assertEqual(proposal.args["tool"], "ui.inspiration.search")


if __name__ == "__main__":
    unittest.main()
