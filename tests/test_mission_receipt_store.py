import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from grant_agent.mission_receipts import (
    ReceiptValidationError,
    append_mission_receipt,
    load_mission_receipts,
    mission_receipts_path,
    validate_mission_receipt,
)
from grant_agent.models import ExecutionReceipt, PlanReceipt, VerificationReceipt


class MissionReceiptStoreTests(unittest.TestCase):
    def test_concurrent_appends_preserve_every_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)

            def append(index: int) -> None:
                append_mission_receipt(
                    root,
                    ExecutionReceipt(
                        receipt_id=f"receipt_concurrent_{index}",
                        mission_id="mission_concurrent",
                        host="Codex2",
                        runtime="codex",
                        workspace=str(root),
                        status="completed",
                        summary=f"Concurrent execution {index}.",
                    ),
                    max_receipts=50,
                )

            with ThreadPoolExecutor(max_workers=8) as executor:
                list(executor.map(append, range(24)))

            receipts = load_mission_receipts(root, limit=50, mission_id="mission_concurrent")
            self.assertEqual(len(receipts), 24)
            self.assertEqual(
                {receipt["receipt_id"] for receipt in receipts},
                {f"receipt_concurrent_{index}" for index in range(24)},
            )

    def test_append_and_load_valid_receipts_with_bounded_retention(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for index in range(4):
                append_mission_receipt(
                    root,
                    ExecutionReceipt(
                        receipt_id=f"receipt_exec_{index}",
                        mission_id="mission_2",
                        host="Codex2",
                        runtime="codex",
                        workspace=str(root),
                        status="completed",
                        summary=f"Execution {index}.",
                        changed_files=[f"file_{index}.py"],
                    ),
                    max_receipts=3,
                )

            path = mission_receipts_path(root)
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            receipts = load_mission_receipts(root, limit=10)

            self.assertEqual(path, root / ".agent_control" / "mission_receipts.jsonl")
            self.assertEqual([row["receipt_id"] for row in rows], ["receipt_exec_1", "receipt_exec_2", "receipt_exec_3"])
            self.assertEqual([receipt["receipt_id"] for receipt in receipts], ["receipt_exec_1", "receipt_exec_2", "receipt_exec_3"])
            self.assertEqual(receipts[-1]["changed_files"], ["file_3.py"])

    def test_load_filters_by_mission_before_limit_and_skips_bad_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = mission_receipts_path(root)
            path.write_text("{bad json}\n", encoding="utf-8")
            for index in range(5):
                append_mission_receipt(
                    root,
                    PlanReceipt(
                        receipt_id=f"receipt_plan_target_{index}",
                        mission_id="mission_target",
                        host="Sysnology",
                        runtime="hermes",
                        workspace="/volume1/Saclay/projects/vibe-coding-platform",
                        status="planned",
                        summary="Target plan.",
                        goal_restatement="Run target mission.",
                    ),
                )
                append_mission_receipt(
                    root,
                    PlanReceipt(
                        receipt_id=f"receipt_plan_other_{index}",
                        mission_id="mission_other",
                        host="Sysnology",
                        runtime="hermes",
                        workspace="/volume1/Saclay/projects/vibe-coding-platform",
                        status="planned",
                        summary="Other plan.",
                        goal_restatement="Run other mission.",
                    ),
                )

            receipts = load_mission_receipts(root, limit=3, mission_id="mission_target")

            self.assertEqual(
                [receipt["receipt_id"] for receipt in receipts],
                ["receipt_plan_target_2", "receipt_plan_target_3", "receipt_plan_target_4"],
            )
            self.assertTrue(all(receipt["mission_id"] == "mission_target" for receipt in receipts))

    def test_validate_rejects_unknown_schema_and_bad_verification_decision(self) -> None:
        valid = VerificationReceipt(
            receipt_id="receipt_verify_1",
            mission_id="mission_2",
            host="Codex2",
            runtime="pytest",
            workspace="C:/Users/paul/projects/vibe-coding-platform",
            status="accepted",
            summary="Verification accepted.",
            decision="accepted",
        )
        payload = validate_mission_receipt(valid)
        self.assertEqual(payload["decision"], "accepted")

        with self.assertRaises(ReceiptValidationError):
            validate_mission_receipt({**payload, "schema": "fluxio.unknown_receipt.v1"})

        with self.assertRaises(ReceiptValidationError):
            validate_mission_receipt({**payload, "decision": "maybe"})

    def test_append_rejects_incomplete_payload_without_writing_fake_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with self.assertRaises(ReceiptValidationError):
                append_mission_receipt(
                    root,
                    {
                        "schema": "fluxio.execution_receipt.v1",
                        "receipt_id": "receipt_missing_fields",
                    },
                )

            self.assertFalse(mission_receipts_path(root).exists())


if __name__ == "__main__":
    unittest.main()
