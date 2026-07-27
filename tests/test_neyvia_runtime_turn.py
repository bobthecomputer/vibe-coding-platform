from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent import neyvia_runtime_invocation as runtime_invocation
from grant_agent.web_backend import FluxioWebBackend


class NeyviaRuntimeTurnTests(unittest.TestCase):
    def test_ready_invocation_suspends_and_registry_refreshes_shape(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            record = runtime_invocation.open_invocation(
                root,
                {
                    "mode": "primary-session",
                    "runtime": "claude-code",
                    "readiness": {"available": True, "state": "ready"},
                },
            )

            suspended = runtime_invocation.update_invocation(
                root, record["invocationId"], state="suspended"
            )
            registry = runtime_invocation.load_registry(
                root,
                provider_presence={"anthropic": True},
                launcher_lookup=lambda _: "C:/tools/claude.exe",
            )

            self.assertEqual(suspended["state"], "suspended")
            self.assertTrue(registry["invocations"][0]["readiness"]["ready"])
            self.assertEqual(
                registry["invocations"][0]["returns"],
                {"messages": [], "artifacts": [], "receipts": [], "changes": []},
            )

    def test_runtime_turn_records_real_return_channels(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            backend.neyvia_mcp.conversations.create_conversation(
                kind="orchestration",
                title="Parent orchestration",
                conversation_id="session-1",
            )
            record = runtime_invocation.open_invocation(
                root,
                {
                    "mode": "inline-tool",
                    "runtime": "claude-code",
                    "parentSessionId": "session-1",
                    "readiness": {"available": True, "state": "ready"},
                },
            )
            runtime_result = {
                "reply": "Implemented the requested change.",
                "runtime": "claude-code",
                "status": "completed",
                "elapsedMs": 42,
                "externalRuntimeSessionId": "external-1",
                "toolTimeline": [{"kind": "edit", "summary": "Updated app.py"}],
                "filesChanged": ["app.py"],
                "artifacts": [{"artifactId": "artifact-1", "path": "report.md"}],
            }
            with (
                mock.patch(
                    "grant_agent.web_backend._provider_presence",
                    return_value={"anthropic": True},
                ),
                mock.patch(
                    "grant_agent.neyvia_runtime_invocation.runtime_readiness",
                    return_value={"available": True, "state": "ready", "detail": "ready"},
                ),
                mock.patch.object(backend, "_run_agent_chat", return_value=runtime_result),
            ):
                result = backend.dispatch(
                    "run_runtime_invocation_turn_command",
                    {
                        "invocationId": record["invocationId"],
                        "message": "Make the change.",
                    },
                )

            self.assertEqual(result["invocation"]["state"], "returned")
            self.assertEqual(result["returns"]["changes"], ["app.py"])
            self.assertEqual(result["returns"]["artifacts"][0]["artifactId"], "artifact-1")
            self.assertEqual(result["returns"]["messages"][0]["role"], "user")
            self.assertEqual(result["returns"]["messages"][1]["role"], "assistant")
            self.assertEqual(result["returns"]["messages"][2]["kind"], "tool")
            self.assertEqual(result["returns"]["receipts"][0]["status"], "completed")
            self.assertEqual(result["continuity"]["schema"], "neyvia.mission_update.v1")
            self.assertEqual(result["handback"]["persistence"]["status"], "persisted")
            parent = backend.neyvia_mcp.conversations.get_conversation(
                "session-1",
                include_turns=True,
            )
            self.assertEqual(len(parent["turns"]), 3)
            self.assertEqual(parent["turns"][1]["metadata"]["author"], "claude-code")
            self.assertEqual(parent["turns"][1]["source"], "runtime-handback")
            self.assertEqual(
                parent["turns"][-1]["metadata"]["turnReceipt"]["changedFiles"],
                ["app.py"],
            )
            repeated = backend._persist_runtime_handback(result["invocation"])
            self.assertEqual(repeated["persistence"]["status"], "already-carried")
            self.assertEqual(
                len(
                    backend.neyvia_mcp.conversations.get_conversation(
                        "session-1",
                        include_turns=True,
                    )["turns"]
                ),
                3,
            )

    def test_runtime_turn_refuses_ungranted_workspace_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            record = runtime_invocation.open_invocation(
                root,
                {
                    "mode": "inline-tool",
                    "runtime": "claude-code",
                    "parentSessionId": "session-1",
                    "delegate": ["code-editing"],
                    "permissions": {"grants": []},
                    "readiness": {"available": True, "state": "ready"},
                },
            )
            with (
                mock.patch(
                    "grant_agent.web_backend._provider_presence",
                    return_value={"anthropic": True},
                ),
                mock.patch(
                    "grant_agent.neyvia_runtime_invocation.runtime_readiness",
                    return_value={"available": True, "state": "ready", "detail": "ready"},
                ),
                mock.patch.object(backend, "_run_agent_chat") as runner,
            ):
                with self.assertRaisesRegex(RuntimeError, "explicit write grant"):
                    backend.dispatch(
                        "run_runtime_invocation_turn_command",
                        {
                            "invocationId": record["invocationId"],
                            "message": "Edit the workspace.",
                            "allowMutation": True,
                        },
                    )

            runner.assert_not_called()
            current = runtime_invocation.load_registry(root)["invocations"][0]
            self.assertEqual(current["state"], "blocked")


if __name__ == "__main__":
    unittest.main()
