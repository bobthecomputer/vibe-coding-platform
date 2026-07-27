from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent import context_import, progressive_setup
from grant_agent.continuity_policy import (
    MissionContinuityStore,
    classify_gpu_control_action,
    proportional_verification,
)


class ProgressiveSetupTests(unittest.TestCase):
    def test_first_run_is_resumable_and_optional_clis_do_not_block_the_shell(self) -> None:
        catalog = {
            "schema": "neyvia.cli_catalog/1",
            "entries": [
                {
                    "runtimeId": "claude-code",
                    "label": "Claude Code",
                    "state": "available_to_install",
                    "usefulFor": "Project coding",
                    "actions": ["install", "skip"],
                    "publisher": {"value": "Anthropic", "confidence": "verified"},
                    "officialSource": {"value": "https://example.invalid", "confidence": "verified"},
                }
            ],
            "optional": True,
            "continueWithoutAny": True,
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            with (
                mock.patch.object(progressive_setup, "build_catalog", return_value=catalog),
                mock.patch.object(
                    progressive_setup,
                    "connection_status",
                    return_value={"state": "setup_required", "detail": "Connect when needed."},
                ),
            ):
                initial = progressive_setup.build_progressive_setup(
                    root, provider_presence={"openai": False}
                )
                progressive_setup.update_first_run_state(
                    root,
                    {
                        "goals": ["software"],
                        "permissionsReviewed": True,
                        "skippedRuntimeIds": ["claude-code"],
                    },
                )
                resumed = progressive_setup.build_progressive_setup(
                    root, provider_presence={"openai": True}
                )

        self.assertTrue(initial["shellCanOpen"])
        self.assertEqual(len(initial["stages"]), 3)
        self.assertTrue(initial["stages"][1]["continueWithoutAny"])
        self.assertTrue(resumed["missionCanStart"])
        self.assertFalse(resumed["stages"][1]["items"][0]["selected"])


class SelectiveContextImportTests(unittest.TestCase):
    def test_preview_redacts_credentials_and_imports_only_selected_items(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            export = root / "claude-export.json"
            export.write_text(
                json.dumps(
                    {
                        "messages": [
                            {"id": "one", "role": "user", "content": "Keep this"},
                            {
                                "id": "two",
                                "role": "assistant",
                                "content": "token sk-abcdefghijklmnopqrstuvwxyz123456",
                                "attachments": [{"name": "private.zip"}],
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            preview = context_import.preview_export("claude-code", export)
            receipt = context_import.import_selection(
                root,
                provider="claude-code",
                export_path=export,
                selected_item_ids=["two"],
                expected_sha256=preview["source"]["sha256"],
            )
            rows = [
                json.loads(line)
                for line in pathlib.Path(receipt["contentPath"]).read_text(encoding="utf-8").splitlines()
            ]

        self.assertEqual(preview["counts"]["available"], 2)
        self.assertEqual(preview["counts"]["credentialRedactions"], 1)
        self.assertEqual(receipt["importedItems"], 1)
        self.assertEqual(receipt["excludedItems"], 1)
        self.assertNotIn("abcdefghijklmnopqrstuvwxyz", rows[0]["content"])
        self.assertTrue(receipt["lineage"]["selectionExplicit"])


class MissionContinuityTests(unittest.TestCase):
    def test_restart_recovery_suppresses_completed_duplicate(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            first = MissionContinuityStore(root)
            first.create_or_update(
                "mission-1",
                goal="Finish the job",
                patch={"status": "running", "currentStep": "Transfer file"},
            )
            completed = first.record_tool_attempt(
                "mission-1",
                tool="file-transfer",
                idempotency_key="transfer-1",
                action={"kind": "file_transfer"},
                outcome="verified",
                evidence={"targetExists": True, "sizeMatches": True},
            )
            restarted = MissionContinuityStore(root)
            duplicate = restarted.record_tool_attempt(
                "mission-1",
                tool="file-transfer",
                idempotency_key="transfer-1",
                action={"kind": "file_transfer"},
                outcome="verified",
            )
            recovery = restarted.recover("mission-1")

        self.assertFalse(completed["duplicateSuppressed"])
        self.assertTrue(duplicate["duplicateSuppressed"])
        self.assertEqual(recovery["status"], "resume")
        self.assertIn("transfer-1", recovery["duplicateProtection"])
        self.assertEqual(
            proportional_verification({"kind": "file_transfer"})["checks"],
            ["target_exists", "size_or_hash_matches"],
        )

    def test_gpu_policy_prefers_checkpoint_and_requires_paid_start_approval(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = MissionContinuityStore(temp_dir)
            store.create_or_update(
                "gpu-mission",
                patch={
                    "gpuPolicy": {
                        "maxConcurrentInstances": 1,
                        "maxEstimatedHourlyCost": 2.0,
                        "preferExistingCheckpoint": True,
                    }
                },
            )
            decision = store.evaluate_gpu_action(
                "gpu-mission",
                {"action": "start_instance", "paid": True, "estimatedHourlyCost": 1.5},
                {"runningInstances": 0, "validCheckpoint": True},
            )
            blocked = store.evaluate_gpu_action(
                "gpu-mission",
                {"action": "start_instance", "paid": True, "estimatedHourlyCost": 3.0},
                {"runningInstances": 1, "validCheckpoint": False},
            )

        self.assertTrue(decision["allowed"])
        self.assertTrue(decision["approvalRequired"])
        self.assertTrue(decision["preferResume"])
        self.assertFalse(blocked["allowed"])
        self.assertEqual(len(blocked["blockers"]), 2)

    def test_gpu_policy_classifies_release_and_bounds_repetitive_observation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = MissionContinuityStore(temp_dir)
            store.create_or_update(
                "gpu-observation",
                patch={
                    "gpuPolicy": {
                        "minObservationIntervalSeconds": 15,
                        "maxConsecutiveUnchangedObservations": 3,
                    }
                },
            )
            rapid = store.evaluate_gpu_action(
                "gpu-observation",
                {"action": "inspect_gpu"},
                {
                    "secondsSinceLastObservation": 2,
                    "consecutiveUnchangedObservations": 1,
                },
            )
            unchanged = store.evaluate_gpu_action(
                "gpu-observation",
                {"action": "inspect_gpu"},
                {
                    "secondsSinceLastObservation": 30,
                    "consecutiveUnchangedObservations": 3,
                },
            )
            urgent = store.evaluate_gpu_action(
                "gpu-observation",
                {"action": "inspect_gpu", "stateChangeExpected": True},
                {
                    "secondsSinceLastObservation": 2,
                    "consecutiveUnchangedObservations": 3,
                },
            )

        self.assertEqual(classify_gpu_control_action("Close all GPUs"), "stop_instance")
        self.assertEqual(classify_gpu_control_action("Resume checkpoint"), "resume_instance")
        self.assertEqual(classify_gpu_control_action("Inspect instance"), "inspect_gpu")
        self.assertFalse(rapid["allowed"])
        self.assertTrue(rapid["pollBackoffRequired"])
        self.assertFalse(unchanged["allowed"])
        self.assertTrue(unchanged["pollBackoffRequired"])
        self.assertTrue(urgent["allowed"])
        self.assertFalse(urgent["pollBackoffRequired"])


class RuntimeUiContractTests(unittest.TestCase):
    def test_managed_cli_surface_uses_the_durable_runtime_turn(self) -> None:
        root = pathlib.Path(__file__).resolve().parents[1]
        shell = (root / "web" / "src" / "fluxio" / "FluxioShell.jsx").read_text(
            encoding="utf-8"
        )
        panel = (
            root / "web" / "src" / "fluxio" / "NeyviaProductModePanels.jsx"
        ).read_text(encoding="utf-8")
        surface = (
            root / "web" / "src" / "fluxio" / "NeyviaShellSurfaces.jsx"
        ).read_text(encoding="utf-8")

        self.assertIn("sendRuntimeInvocationTurn", shell)
        self.assertIn("await onRequestAction", panel)
        self.assertNotIn("queued_not_executed", shell)
        self.assertNotIn("queued_not_executed", panel)
        self.assertNotIn("queued_not_executed", surface)


if __name__ == "__main__":
    unittest.main()
