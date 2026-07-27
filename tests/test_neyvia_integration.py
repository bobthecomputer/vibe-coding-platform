from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from grant_agent.sdk import FluxioClient, NeyviaClient
from grant_agent.web_backend import FluxioWebBackend, PRODUCT_NAME


class NeyviaIntegrationTests(unittest.TestCase):
    def test_visible_brand_and_compatibility_names_are_both_explicit(self) -> None:
        root = Path(__file__).resolve().parents[1]
        tauri = (root / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8")
        mark = (root / "web" / "src" / "fluxio" / "FluxioBrandMark.jsx").read_text(encoding="utf-8")
        shell = (root / "web" / "src" / "fluxio" / "FluxioReferenceShell.jsx").read_text(encoding="utf-8")

        self.assertEqual(PRODUCT_NAME, "Neyvia")
        self.assertIn('"productName": "Neyvia"', tauri)
        self.assertIn("mountain, road, and", mark)
        self.assertIn('aria-label="Open Neyvia Agent"', shell)
        self.assertIn("What should Neyvia do today?", shell)
        self.assertIs(NeyviaClient, FluxioClient)

    def test_backend_exposes_catalog_and_executes_native_tool_receipts(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "README.md").write_text("Neyvia backend tool proof", encoding="utf-8")
            backend = FluxioWebBackend(root, root)

            catalog = backend.dispatch("get_native_tool_catalog_command", {"root": str(root)})
            receipt = backend.dispatch(
                "call_native_tool_command",
                {
                    "root": str(root),
                    "tool": "workspace.search",
                    "arguments": {"query": "Neyvia"},
                },
            )

            self.assertEqual(catalog["runtimeId"], "neyvia-native-tools")
            self.assertTrue(any(item["name"] == "preview.screenshot" for item in catalog["tools"]))
            self.assertTrue(receipt["ok"])
            self.assertEqual(receipt["result"]["count"], 1)

    def test_sdk_native_tool_and_nas_helpers_use_the_backend_contract(self) -> None:
        client = NeyviaClient()
        with mock.patch.object(client, "dispatch", return_value={"ok": True}) as dispatch:
            client.native_tools(query="screenshot")
            client.call_native_tool("preview.inspect", {"url": "https://example.com"})
            client.nas_message_send(
                recipient="nas-worker",
                message="proof",
                attachments=["report.pdf"],
                nas_root="Y:/projects/vibe-coding-platform",
            )

        self.assertEqual(dispatch.call_args_list[0].args[0], "get_native_tool_catalog_command")
        self.assertEqual(dispatch.call_args_list[1].args[0], "call_native_tool_command")
        self.assertEqual(dispatch.call_args_list[2].args[1]["tool"], "nas.message.send")


if __name__ == "__main__":
    unittest.main()

