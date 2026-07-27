import tempfile
import unittest
from pathlib import Path

from grant_agent.mission_artifacts import (
    MISSION_RUN_ARTIFACT_DIRS,
    MISSION_RUN_ARTIFACT_LAYOUT_SCHEMA,
    build_mission_run_artifact_layout,
    mission_run_artifact_layout_payload,
    mission_run_artifact_root,
)
from grant_agent.mission_receipts import append_mission_receipt, load_mission_receipts
from grant_agent.models import FinalProofReceipt


class MissionArtifactLayoutTests(unittest.TestCase):
    def test_build_layout_creates_one_mission_run_artifact_tree(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            layout = build_mission_run_artifact_layout(root, "mission_2")

            self.assertEqual(layout.schema, MISSION_RUN_ARTIFACT_LAYOUT_SCHEMA)
            self.assertEqual(Path(layout.root), root / ".agent_control" / "mission_runs" / "mission_2")
            for dirname in MISSION_RUN_ARTIFACT_DIRS:
                self.assertTrue((Path(layout.root) / dirname).is_dir(), dirname)
            self.assertEqual(Path(layout.receipts_jsonl), Path(layout.receipts_dir) / "mission_receipts.jsonl")
            self.assertEqual(Path(layout.event_stream_jsonl), Path(layout.events_dir) / "events.jsonl")
            self.assertEqual(Path(layout.final_report_json), Path(layout.reports_dir) / "final_report.json")

    def test_layout_payload_can_be_built_without_creating_directories(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            payload = mission_run_artifact_layout_payload(root, "mission_3", create=False)

            self.assertEqual(payload["schema"], MISSION_RUN_ARTIFACT_LAYOUT_SCHEMA)
            self.assertFalse((root / ".agent_control" / "mission_runs" / "mission_3").exists())

    def test_layout_rejects_path_traversal_mission_ids(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for mission_id in ["../mission", "mission/2", "", ".."]:
                with self.subTest(mission_id=mission_id):
                    with self.assertRaises(ValueError):
                        mission_run_artifact_root(root, mission_id)

    def test_receipt_store_can_write_to_layout_receipt_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            layout = build_mission_run_artifact_layout(root, "mission_2")
            append_mission_receipt(
                Path(layout.receipts_jsonl),
                FinalProofReceipt(
                    receipt_id="receipt_final_1",
                    mission_id="mission_2",
                    host="Codex2",
                    runtime="codex",
                    workspace=str(root),
                    status="completed",
                    summary="Final proof exists.",
                    final_mission_status="completed",
                ),
            )

            receipts = load_mission_receipts(Path(layout.receipts_jsonl), limit=5, mission_id="mission_2")

            self.assertEqual(len(receipts), 1)
            self.assertEqual(receipts[0]["schema"], "fluxio.final_proof_receipt.v1")
            self.assertEqual(receipts[0]["mission_id"], "mission_2")


if __name__ == "__main__":
    unittest.main()
