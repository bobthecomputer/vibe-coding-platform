from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.debugger_bundle import build_diagnostic_summary, write_debugger_bundle


class DebuggerBundleTests(unittest.TestCase):
    def test_writes_manifest_and_copies_existing_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            evidence = root / "receipt.json"
            evidence.write_text('{"status":"failed"}', encoding="utf-8")

            manifest = write_debugger_bundle(
                root=root,
                mission_id="mission_41",
                registry_snapshot={"host": "Codex2", "large": "x" * 1000},
                process_tree=[{"pid": 123, "command": "python worker.py"}],
                queue_state={"front": "mission_41"},
                evidence_paths=["receipt.json", "missing.log"],
            )

            manifest_path = pathlib.Path(manifest["manifestPath"])
            stored = json.loads(manifest_path.read_text(encoding="utf-8"))
            copied_path_exists = pathlib.Path(stored["copiedFiles"][0]["bundlePath"]).exists()

        self.assertEqual(stored["schema"], "fluxio.debugger_bundle.v1")
        self.assertEqual(stored["missionId"], "mission_41")
        self.assertEqual(len(stored["copiedFiles"]), 1)
        self.assertTrue(copied_path_exists)
        self.assertEqual(stored["missingFiles"], ["missing.log"])
        self.assertLess(len(stored["registrySnapshot"]["large"]), 320)

    def test_empty_bundle_records_next_action_without_fake_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manifest = write_debugger_bundle(
                root=pathlib.Path(tmp),
                mission_id="mission_empty",
            )

        self.assertEqual(manifest["copiedFiles"], [])
        self.assertIn("Provide registry", manifest["nextAction"])

    def test_diagnostic_summary_explains_failure_from_real_evidence(self) -> None:
        summary = build_diagnostic_summary(
            mission_id="mission_42",
            flight_snapshot={
                "currentPhase": "verifier",
                "stderrTail": "pytest failed",
                "nextRecoveryAction": "Run targeted repair.",
            },
            debugger_bundle={
                "copiedFiles": [{"bundlePath": ".agent_control/bundle/receipt.json"}],
            },
            latest_receipts=[
                {
                    "schema": "fluxio.backend_command_smoke_receipt.v1",
                    "status": "failed",
                    "phase": "verifier",
                    "summary": "Backend smoke failed.",
                    "nextAction": "Fix backend smoke failure.",
                    "proofPaths": [".agent_control/proof/backend.txt"],
                }
            ],
        )

        self.assertEqual(summary["schema"], "fluxio.diagnostic_summary.v1")
        self.assertEqual(summary["status"], "actionable")
        self.assertEqual(summary["whatFailed"], "Backend smoke failed.")
        self.assertEqual(summary["whereFailed"], "verifier")
        self.assertIn(".agent_control/proof/backend.txt", summary["proofPaths"])
        self.assertIn(".agent_control/bundle/receipt.json", summary["proofPaths"])
        self.assertEqual(summary["nextAction"], "Fix backend smoke failure.")

    def test_diagnostic_summary_does_not_fake_failure_without_evidence(self) -> None:
        summary = build_diagnostic_summary(mission_id="mission_unknown")

        self.assertEqual(summary["status"], "insufficient_evidence")
        self.assertEqual(summary["whatFailed"], "No concrete failure was identified.")
        self.assertEqual(summary["proofPaths"], [])


if __name__ == "__main__":
    unittest.main()
