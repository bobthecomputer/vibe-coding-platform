from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest
from unittest import mock


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import glm_ui_redesign_proof


class GlmUiRedesignProofTests(unittest.TestCase):
    def test_proof_harness_copies_ui_writes_brief_and_requires_changed_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            (root / "web" / "src" / "fluxio").mkdir(parents=True)
            (root / "desktop-ui").mkdir()
            (root / "web" / "index.html").write_text("<div id=\"root\"></div>\n", encoding="utf-8")
            (root / "web" / "src" / "fluxio" / "FluxioShell.jsx").write_text(
                "export function FluxioShell(){ return <main>Old</main>; }\n",
                encoding="utf-8",
            )
            (root / "web" / "src" / "fluxio" / "styles.css").write_text(
                ".old { color: gray; }\n",
                encoding="utf-8",
            )
            (root / "desktop-ui" / "app.js").write_text("console.log('desktop');\n", encoding="utf-8")

            class FakeBackend:
                def __init__(self, *_args, **_kwargs) -> None:
                    pass

                def _run_agent_chat(self, payload):  # noqa: ANN001
                    copy_root = pathlib.Path(payload["workspacePath"])
                    shell = copy_root / "web" / "src" / "fluxio" / "FluxioShell.jsx"
                    shell.write_text(
                        "export function FluxioShell(){ return <main>GLM route proof</main>; }\n",
                        encoding="utf-8",
                    )
                    (copy_root / "REDESIGN_HANDOFF.md").write_text(
                        "# Redesign Handoff\n\nChanged FluxioShell.jsx.\n",
                        encoding="utf-8",
                    )
                    return {
                        "reply": "GLM redesigned the copied UI files.",
                        "runtime": payload["runtime"],
                        "route": {
                            "provider": payload["route"]["provider"],
                            "model": "glm-5.2",
                            "model_id": "opencode-go/glm-5.2",
                            "effort": payload["route"]["effort"],
                        },
                    }

            with mock.patch.object(glm_ui_redesign_proof, "FluxioWebBackend", FakeBackend):
                receipt = glm_ui_redesign_proof.run_glm_ui_redesign_proof(
                    root,
                    proof_id="test-proof",
                )

            self.assertEqual(receipt["status"], "passed")
            self.assertEqual(receipt["expectedRoute"]["provider"], "opencode-go")
            self.assertEqual(receipt["expectedRoute"]["model"], "opencode-go/glm-5.2")
            self.assertEqual(receipt["expectedModelId"], "opencode-go/glm-5.2")
            self.assertTrue(receipt["routeMatches"])
            self.assertIn("web/src/fluxio/FluxioShell.jsx", receipt["changedFiles"])
            self.assertEqual(receipt["changedUiFiles"], ["web/src/fluxio/FluxioShell.jsx"])
            self.assertTrue(pathlib.Path(receipt["briefPath"]).is_file())
            self.assertTrue(pathlib.Path(receipt["handoffPath"]).is_file())
            self.assertTrue(pathlib.Path(receipt["receiptPath"]).is_file())

    def test_metadata_only_changes_do_not_pass_the_proof(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            (root / "web" / "src").mkdir(parents=True)
            (root / "web" / "index.html").write_text("<div id=\"root\"></div>\n", encoding="utf-8")
            (root / "web" / "src" / "App.jsx").write_text(
                "export function App(){ return <main>Old</main>; }\n",
                encoding="utf-8",
            )

            class FakeBackend:
                def __init__(self, *_args, **_kwargs) -> None:
                    pass

                def _run_agent_chat(self, payload):  # noqa: ANN001
                    copy_root = pathlib.Path(payload["workspacePath"])
                    (copy_root / ".git").mkdir()
                    (copy_root / ".git" / "config").write_text("[core]\n", encoding="utf-8")
                    (copy_root / "AGENTS.md").write_text("agent metadata\n", encoding="utf-8")
                    (copy_root / "REDESIGN_HANDOFF.md").write_text(
                        "# Redesign Handoff\n\nNo UI files changed.\n",
                        encoding="utf-8",
                    )
                    return {
                        "reply": "I created workspace metadata.",
                        "runtime": payload["runtime"],
                        "route": {
                            "provider": payload["route"]["provider"],
                            "model": "glm-5.2",
                            "model_id": "opencode-go/glm-5.2",
                            "effort": payload["route"]["effort"],
                        },
                    }

            with mock.patch.object(glm_ui_redesign_proof, "FluxioWebBackend", FakeBackend):
                receipt = glm_ui_redesign_proof.run_glm_ui_redesign_proof(
                    root,
                    proof_id="metadata-only-proof",
                )

            self.assertEqual(receipt["status"], "failed")
            self.assertEqual(receipt["changedUiFiles"], [])
            self.assertIn(".git/config", receipt["changedFiles"])

    def test_handoff_artifact_can_satisfy_reply_when_openclaw_has_no_chat_reply(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            (root / "web" / "src" / "fluxio").mkdir(parents=True)
            (root / "web" / "src" / "fluxio" / "RuntimeOperationsPanel.jsx").write_text(
                "export function RuntimeOperationsPanel(){ return <section>Old</section>; }\n",
                encoding="utf-8",
            )

            class FakeBackend:
                def __init__(self, *_args, **_kwargs) -> None:
                    pass

                def _chat_route(self, payload):  # noqa: ANN001
                    return {
                        "provider": payload["route"]["provider"],
                        "model": "glm-5.2",
                        "model_id": "opencode-go/glm-5.2",
                        "effort": payload["route"]["effort"],
                    }

                def _run_agent_chat(self, payload):  # noqa: ANN001
                    copy_root = pathlib.Path(payload["workspacePath"])
                    panel = copy_root / "web" / "src" / "fluxio" / "RuntimeOperationsPanel.jsx"
                    panel.write_text(
                        "export function RuntimeOperationsPanel(){ return <section>Route proof</section>; }\n",
                        encoding="utf-8",
                    )
                    (copy_root / "REDESIGN_HANDOFF.md").write_text(
                        "# Redesign Handoff\n\nChanged RuntimeOperationsPanel.jsx through GLM-5.2.\n",
                        encoding="utf-8",
                    )
                    raise RuntimeError("OpenClaw finished without a readable model reply.")

            with mock.patch.object(glm_ui_redesign_proof, "FluxioWebBackend", FakeBackend):
                receipt = glm_ui_redesign_proof.run_glm_ui_redesign_proof(
                    root,
                    runtime="openclaw",
                    proof_id="artifact-no-reply-proof",
                )

            self.assertEqual(receipt["status"], "passed")
            self.assertTrue(receipt["artifactCompleteNoReply"])
            self.assertIn("Changed RuntimeOperationsPanel.jsx", receipt["reply"])
            self.assertEqual(receipt["changedUiFiles"], ["web/src/fluxio/RuntimeOperationsPanel.jsx"])


if __name__ == "__main__":
    unittest.main()
