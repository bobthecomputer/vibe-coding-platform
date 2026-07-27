from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.verification_ladder import (
    build_backend_command_smoke_receipt,
    build_changed_file_targeted_receipt,
    build_syntax_import_receipt,
    build_ui_button_smoke_receipt,
    build_verification_capacity_policy,
    build_verification_ladder,
)


class VerificationLadderTests(unittest.TestCase):
    def test_plans_python_backend_checks(self) -> None:
        ladder = build_verification_ladder(
            mission_id="mission_10",
            changed_files=["src/grant_agent/planner.py", "tests/test_planner.py"],
            proof_artifacts=[".agent_control/proof/pytest.txt"],
        )

        self.assertEqual(ladder["schema"], "fluxio.verification_ladder.v1")
        by_id = {item["stepId"]: item for item in ladder["steps"]}
        self.assertTrue(by_id["syntax_import"]["required"])
        self.assertTrue(by_id["changed_file_targeted"]["required"])
        self.assertTrue(by_id["backend_smoke"]["required"])
        self.assertFalse(by_id["ui_button_smoke"]["required"])
        self.assertEqual(ladder["requiredStepCount"], 3)

    def test_gates_frontend_build_and_browser_verification_by_capacity(self) -> None:
        ladder = build_verification_ladder(
            mission_id="mission_ui",
            changed_files=["web/src/fluxio/FluxioShell.jsx"],
            capacity_policy={
                "allowFrontendBuild": False,
                "allowBrowserVerification": False,
            },
        )

        by_id = {item["stepId"]: item for item in ladder["steps"]}
        self.assertTrue(by_id["ui_button_smoke"]["required"])
        self.assertFalse(by_id["frontend_build"]["required"])
        self.assertTrue(by_id["frontend_build"]["capacityGated"])
        self.assertFalse(by_id["browser_verification"]["required"])
        self.assertTrue(by_id["browser_verification"]["capacityGated"])
        self.assertEqual(ladder["capacityGatedStepCount"], 2)

    def test_capacity_policy_can_enable_heavier_ui_checks(self) -> None:
        policy = build_verification_capacity_policy(
            pc_gateway_online=True,
            operator_present=True,
            time_budget_seconds=600,
        )
        ladder = build_verification_ladder(
            mission_id="mission_ui",
            changed_files=["web/src/fluxio/FluxioShell.jsx"],
            capacity_policy=policy,
        )

        by_id = {item["stepId"]: item for item in ladder["steps"]}
        self.assertEqual(policy["schema"], "fluxio.verification_capacity_policy.v1")
        self.assertTrue(by_id["frontend_build"]["required"])
        self.assertTrue(by_id["browser_verification"]["required"])
        self.assertEqual(ladder["capacityGatedStepCount"], 0)

    def test_capacity_policy_gates_heavy_checks_without_pc_or_time(self) -> None:
        policy = build_verification_capacity_policy(
            pc_gateway_online=False,
            operator_present=True,
            time_budget_seconds=120,
        )
        ladder = build_verification_ladder(
            mission_id="mission_ui_gated",
            changed_files=["web/src/fluxio/FluxioShell.jsx"],
            capacity_policy=policy,
        )

        by_id = {item["stepId"]: item for item in ladder["steps"]}
        self.assertFalse(policy["allowFrontendBuild"])
        self.assertFalse(policy["allowBrowserVerification"])
        self.assertTrue(by_id["frontend_build"]["capacityGated"])
        self.assertTrue(by_id["browser_verification"]["capacityGated"])
        self.assertTrue(policy["reasons"])

    def test_capacity_policy_keeps_browser_gated_without_operator_presence(self) -> None:
        policy = build_verification_capacity_policy(
            pc_gateway_online=True,
            operator_present=False,
            time_budget_seconds=600,
        )

        self.assertTrue(policy["allowFrontendBuild"])
        self.assertFalse(policy["allowBrowserVerification"])

    def test_ladder_bounds_changed_files(self) -> None:
        ladder = build_verification_ladder(
            mission_id="mission_large",
            changed_files=[f"src/file_{index}.py" for index in range(200)],
        )

        self.assertEqual(len(ladder["changedFiles"]), 120)

    def test_syntax_import_receipt_passes_for_valid_python_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = pathlib.Path(tmp)
            (workspace / "src").mkdir()
            (workspace / "src" / "ok.py").write_text("VALUE = 1\n", encoding="utf-8")
            (workspace / "README.md").write_text("# docs\n", encoding="utf-8")

            receipt = build_syntax_import_receipt(
                mission_id="mission_syntax",
                workspace=workspace,
                changed_files=["src/ok.py", "README.md"],
            )

        self.assertEqual(receipt["schema"], "fluxio.syntax_import_receipt.v1")
        self.assertEqual(receipt["status"], "passed")
        self.assertEqual(receipt["checkedFiles"], ["src/ok.py"])
        self.assertEqual(receipt["skippedFiles"], ["README.md"])
        self.assertEqual(receipt["exitCode"], 0)

    def test_syntax_import_receipt_fails_for_invalid_python(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = pathlib.Path(tmp)
            (workspace / "bad.py").write_text("def broken(:\n", encoding="utf-8")

            receipt = build_syntax_import_receipt(
                mission_id="mission_syntax_bad",
                workspace=workspace,
                changed_files=["bad.py"],
            )

        self.assertEqual(receipt["status"], "failed")
        self.assertNotEqual(receipt["exitCode"], 0)
        self.assertIn("SyntaxError", receipt["stderrSummary"])

    def test_syntax_import_receipt_fails_for_missing_python_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            receipt = build_syntax_import_receipt(
                mission_id="mission_syntax_missing",
                workspace=pathlib.Path(tmp),
                changed_files=["missing.py"],
            )

        self.assertEqual(receipt["status"], "failed")
        self.assertEqual(receipt["missingFiles"], ["missing.py"])

    def test_changed_file_targeted_receipt_runs_changed_tests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = pathlib.Path(tmp)
            (workspace / "tests").mkdir()
            (workspace / "tests" / "test_sample.py").write_text(
                "def test_sample():\n    assert 1 + 1 == 2\n",
                encoding="utf-8",
            )

            receipt = build_changed_file_targeted_receipt(
                mission_id="mission_targeted",
                workspace=workspace,
                changed_files=["tests/test_sample.py"],
            )

        self.assertEqual(receipt["schema"], "fluxio.changed_file_targeted_receipt.v1")
        self.assertEqual(receipt["status"], "passed")
        self.assertEqual(receipt["targetedTestFiles"], ["tests/test_sample.py"])
        self.assertEqual(receipt["exitCode"], 0)

    def test_changed_file_targeted_receipt_skips_when_no_test_target_exists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = pathlib.Path(tmp)
            (workspace / "src").mkdir()
            (workspace / "src" / "module.py").write_text("VALUE = 1\n", encoding="utf-8")

            receipt = build_changed_file_targeted_receipt(
                mission_id="mission_targeted_skip",
                workspace=workspace,
                changed_files=["src/module.py"],
            )

        self.assertEqual(receipt["status"], "skipped")
        self.assertEqual(receipt["targetedTestFiles"], [])
        self.assertIn("No direct changed-file test target", receipt["nextAction"])

    def test_changed_file_targeted_receipt_fails_for_missing_changed_test(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            receipt = build_changed_file_targeted_receipt(
                mission_id="mission_targeted_missing",
                workspace=pathlib.Path(tmp),
                changed_files=["tests/test_missing.py"],
            )

        self.assertEqual(receipt["status"], "failed")
        self.assertEqual(receipt["missingTestFiles"], ["tests/test_missing.py"])

    def test_backend_command_smoke_receipt_runs_supplied_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            receipt = build_backend_command_smoke_receipt(
                mission_id="mission_backend",
                workspace=pathlib.Path(tmp),
                commands=[[sys.executable, "-c", "print('backend ok')"]],
            )

        self.assertEqual(receipt["schema"], "fluxio.backend_command_smoke_receipt.v1")
        self.assertEqual(receipt["status"], "passed")
        self.assertEqual(receipt["commands"][0]["exitCode"], 0)
        self.assertIn("backend ok", receipt["commands"][0]["stdoutSummary"])

    def test_backend_command_smoke_receipt_fails_fast(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            receipt = build_backend_command_smoke_receipt(
                mission_id="mission_backend_fail",
                workspace=pathlib.Path(tmp),
                commands=[
                    [sys.executable, "-c", "import sys; sys.exit(3)"],
                    [sys.executable, "-c", "print('must not run')"],
                ],
            )

        self.assertEqual(receipt["status"], "failed")
        self.assertEqual(len(receipt["commands"]), 1)
        self.assertEqual(receipt["commands"][0]["exitCode"], 3)

    def test_backend_command_smoke_receipt_skips_without_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            receipt = build_backend_command_smoke_receipt(
                mission_id="mission_backend_skip",
                workspace=pathlib.Path(tmp),
            )

        self.assertEqual(receipt["status"], "skipped")
        self.assertEqual(receipt["skippedReason"], "No backend smoke command was provided.")

    def test_ui_button_smoke_receipt_passes_with_observed_interactions(self) -> None:
        receipt = build_ui_button_smoke_receipt(
            mission_id="mission_ui",
            target="http://127.0.0.1:5173",
            interactions=[
                {
                    "label": "Start mission",
                    "selector": "button[data-testid='start']",
                    "action": "click",
                    "status": "passed",
                    "observed": "Mission panel opened.",
                }
            ],
            proof_paths=[".agent_control/proof/ui-smoke.png"],
        )

        self.assertEqual(receipt["schema"], "fluxio.ui_button_smoke_receipt.v1")
        self.assertEqual(receipt["status"], "passed")
        self.assertEqual(receipt["interactions"][0]["label"], "Start mission")
        self.assertEqual(receipt["proofPaths"], [".agent_control/proof/ui-smoke.png"])

    def test_ui_button_smoke_receipt_fails_when_any_interaction_fails(self) -> None:
        receipt = build_ui_button_smoke_receipt(
            mission_id="mission_ui_fail",
            target="http://127.0.0.1:5173",
            interactions=[
                {"label": "Open queue", "status": "passed"},
                {"label": "Start mission", "status": "failed", "observed": "Button disabled."},
            ],
        )

        self.assertEqual(receipt["status"], "failed")
        self.assertEqual(receipt["interactions"][1]["observed"], "Button disabled.")

    def test_ui_button_smoke_receipt_skips_without_observed_interactions(self) -> None:
        receipt = build_ui_button_smoke_receipt(
            mission_id="mission_ui_skip",
            target="http://127.0.0.1:5173",
        )

        self.assertEqual(receipt["status"], "skipped")
        self.assertEqual(receipt["skippedReason"], "No UI interactions were observed.")


if __name__ == "__main__":
    unittest.main()
