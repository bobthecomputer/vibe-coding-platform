from __future__ import annotations

import json
import pathlib
import sys
import unittest
from dataclasses import asdict

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.sub_agent_receipts import build_sub_agent_receipt


class SubAgentReceiptTests(unittest.TestCase):
    def test_builds_bounded_advisory_sub_agent_receipt(self) -> None:
        receipt = build_sub_agent_receipt(
            mission_id="mission_7",
            mission_run_id="run_7",
            assignment="Inspect runtime logs for the failing worker.",
            role="diagnostics",
            status="completed",
            inputs={
                "logPaths": [f".agent_control/logs/log_{index}.txt" for index in range(30)],
                "rawPrompt": "x" * 1000,
            },
            files_inspected=[f"src/file_{index}.py" for index in range(100)],
            findings=[
                {
                    "severity": "high",
                    "summary": "Worker heartbeat stopped before writing proof.",
                    "evidence": ["heartbeat missing", "no final receipt"],
                    "file": "src/grant_agent/runtime_worker.py",
                    "line": 42,
                }
            ],
            confidence=1.7,
            proof_paths=[".agent_control/mission_runs/mission_7/proof/log_summary.json"],
            next_recommendation="Queue proof-gap reconciliation before relaunching the worker.",
        )

        payload = asdict(receipt)
        self.assertEqual(payload["schema"], "fluxio.sub_agent_receipt.v1")
        self.assertEqual(payload["role"], "diagnostics")
        self.assertEqual(payload["status"], "completed")
        self.assertTrue(payload["advisory_only"])
        self.assertEqual(payload["confidence"], 1.0)
        self.assertEqual(len(payload["files_inspected"]), 80)
        self.assertLess(len(payload["inputs"]["rawPrompt"]), 260)
        self.assertEqual(payload["findings"][0]["severity"], "high")
        self.assertEqual(payload["proof_paths"], [".agent_control/mission_runs/mission_7/proof/log_summary.json"])

    def test_invalid_role_and_status_fall_back_to_review_partial(self) -> None:
        receipt = build_sub_agent_receipt(
            mission_id="mission_8",
            assignment="Summarize.",
            role="random extra agent",
            status="running",
            confidence=-1,
        )

        self.assertEqual(receipt.role, "review")
        self.assertEqual(receipt.status, "partial")
        self.assertEqual(receipt.confidence, 0.0)

    def test_receipt_does_not_store_giant_findings(self) -> None:
        receipt = build_sub_agent_receipt(
            mission_id="mission_9",
            assignment="Review files.",
            role="review",
            status="completed",
            findings=[
                {
                    "severity": "medium",
                    "summary": "finding " + ("x" * 1000),
                    "evidence": ["evidence " + ("y" * 1000)],
                }
                for _ in range(40)
            ],
        )

        payload = json.dumps(asdict(receipt))
        self.assertEqual(len(receipt.findings), 16)
        self.assertLess(len(payload), 10000)
        self.assertNotIn("x" * 500, payload)
        self.assertNotIn("y" * 500, payload)


if __name__ == "__main__":
    unittest.main()
