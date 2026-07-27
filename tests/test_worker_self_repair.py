from __future__ import annotations

import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock


sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.cluster import ClusterRegistry
from grant_agent.self_repair import (
    MAX_REPAIR_ATTEMPTS,
    SELF_REPAIR_JOB_KIND,
    execute_self_repair_job,
    queue_self_repair_job,
)
from grant_agent.worker import run_local_worker_once


GOOD_APP = "print('healthy')\n"
BROKEN_APP = "raise RuntimeError('controlled break')\n"


class WorkerSelfRepairTests(unittest.TestCase):
    def test_bundled_worker_repairs_and_verifies_broken_app(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            (root / "app.known-good.py").write_text(GOOD_APP, encoding="utf-8")
            (root / "app.py").write_text(BROKEN_APP, encoding="utf-8")
            host_id = "SELF-REPAIR-TEST"
            with mock.patch.dict(os.environ, {"FLUXIO_HOST_ID": host_id}, clear=False):
                registry = ClusterRegistry(root)
                health = [sys.executable, "app.py"]
                job = queue_self_repair_job(
                    registry,
                    workspace=root,
                    detect_command=health,
                    repair_command=[
                        sys.executable,
                        "-c",
                        (
                            "from pathlib import Path; "
                            "Path('app.py').write_bytes(Path('app.known-good.py').read_bytes())"
                        ),
                    ],
                    verify_command=health,
                    tracked_paths=["app.py"],
                    mission_id="mission_repair_test",
                    workspace_id="workspace_repair_test",
                    max_attempts=99,
                    total_timeout_seconds=60,
                )

                worker_result = run_local_worker_once(root, host_id=host_id)
                completed = registry.get_job(job["jobId"])
                events = registry.list_events(job_id=job["jobId"], limit=30)
                with registry._connect() as db:
                    artifact = db.execute(
                        "SELECT * FROM artifacts WHERE job_id = ?",
                        (job["jobId"],),
                    ).fetchone()

            result = worker_result["result"]
            receipt = result["repairReceipt"]
            receipt_path = pathlib.Path(result["repairReceiptPath"])
            persisted = json.loads(receipt_path.read_text(encoding="utf-8"))

            self.assertTrue(worker_result["claimed"])
            self.assertEqual(completed["status"], "completed")
            self.assertEqual((root / "app.py").read_text(encoding="utf-8"), GOOD_APP)
            self.assertTrue(receipt["proof"]["initialDetectionFailed"])
            self.assertTrue(receipt["proof"]["repairCommandPassed"])
            self.assertTrue(receipt["proof"]["finalVerificationPassed"])
            self.assertEqual(receipt["bounds"]["maxAttempts"], MAX_REPAIR_ATTEMPTS)
            self.assertEqual(receipt["proof"]["trackedPathChanges"], ["app.py"])
            self.assertEqual(persisted["receiptId"], receipt["receiptId"])
            self.assertIsNotNone(artifact)
            self.assertEqual(artifact["kind"], "self_repair_receipt")
            event_kinds = {event["kind"] for event in events}
            self.assertTrue(
                {"repair.detected", "repair.applied", "repair.verified", "job.completed"}
                <= event_kinds
            )

    def test_invalid_repair_contract_is_blocked_with_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            host_id = "SELF-REPAIR-INVALID-TEST"
            with mock.patch.dict(os.environ, {"FLUXIO_HOST_ID": host_id}, clear=False):
                registry = ClusterRegistry(root)
                job = registry.upsert_job(
                    mission_id="mission_invalid_repair",
                    workspace_id="workspace_invalid_repair",
                    lane_role="repair",
                    job_kind=SELF_REPAIR_JOB_KIND,
                    required_capabilities=["app.self_repair"],
                    payload={
                        "executionRoot": str(root),
                        "timeoutSeconds": 30,
                        "selfRepair": {"repairId": "invalid_repair"},
                    },
                )

                worker_result = run_local_worker_once(root, host_id=host_id)
                completed = registry.get_job(job["jobId"])
                events = registry.list_events(job_id=job["jobId"], limit=20)

            result = worker_result["result"]
            receipt_path = pathlib.Path(result["repairReceiptPath"])
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            self.assertEqual(completed["status"], "blocked")
            self.assertEqual(receipt["status"], "blocked")
            self.assertEqual(receipt["stopReason"], "invalid_repair_contract")
            self.assertIn("detectCommand", receipt["contractError"])
            self.assertTrue(any(event["kind"] == "repair.contract_blocked" for event in events))

    def test_failed_verification_stops_at_hard_attempt_cap(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            always_fails = [sys.executable, "-c", "raise SystemExit(1)"]
            no_op_repair = [sys.executable, "-c", "pass"]
            result = execute_self_repair_job(
                {
                    "jobId": "job_bounded_failure",
                    "jobKind": SELF_REPAIR_JOB_KIND,
                    "payload": {
                        "selfRepair": {
                            "detectCommand": always_fails,
                            "repairCommand": no_op_repair,
                            "verifyCommand": always_fails,
                            "maxAttempts": 99,
                        }
                    },
                },
                workspace=root,
                env=dict(os.environ),
                timeout_seconds=60,
            )

            receipt = result["repairReceipt"]
            self.assertEqual(result["status"], "failed")
            self.assertEqual(receipt["stopReason"], "verification_not_proven")
            self.assertEqual(receipt["bounds"]["maxAttempts"], MAX_REPAIR_ATTEMPTS)
            self.assertEqual(receipt["bounds"]["attemptsUsed"], MAX_REPAIR_ATTEMPTS)
            self.assertFalse(receipt["proof"]["finalVerificationPassed"])
            self.assertEqual(
                sum(1 for phase in receipt["phases"] if phase["phase"] == "verify"),
                MAX_REPAIR_ATTEMPTS,
            )


if __name__ == "__main__":
    unittest.main()
