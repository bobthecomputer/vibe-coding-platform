from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.mission_control import ControlRoomStore
from grant_agent.mission_receipts import load_mission_receipts
from grant_agent.mission_watchdog import (
    FAKE_RUNNING_STOP_REASON,
    build_mission_watchdog_report,
    enforce_fake_running_missions,
    evaluate_fake_running_mission,
    _mission_event_stats_by_mission,
)
from grant_agent.models import (
    STUCK_MISSION_RECEIPT_SCHEMA_VERSION,
    DelegatedRuntimeSession,
    MissionEvent,
)


def _build_stuck_mission(root: pathlib.Path, *, hours_old: float = 5.0):
    """Fixture modeled on mission_b882c61bbf: hours in `running`, repeated
    missing_required_output events, re-queued hermes lanes with pid 0, no proof."""
    store = ControlRoomStore(root)
    workspace = store.load_workspaces()[0]
    mission = store.create_mission(
        workspace_id=workspace.workspace_id,
        runtime_id="hermes",
        objective="Make the operator dashboard understandable and useful.",
        success_checks=["Simulator first screen explains state"],
        mode="Autopilot",
        verification_commands=[],
        max_runtime_seconds=43200,
    )
    created = datetime.now(timezone.utc) - timedelta(hours=hours_old)
    mission.created_at = created.isoformat()
    mission.updated_at = datetime.now(timezone.utc).isoformat()
    mission.state.status = "running"
    mission.state.remaining_runtime_seconds = 3600
    mission.proof.summary = "Initial Fluxio plan built from docs-first planning."
    mission.proof.changed_files = []
    mission.proof.artifacts = []
    mission.delegated_runtime_sessions = [
        DelegatedRuntimeSession(
            delegated_id=f"delegate_{index:08d}",
            runtime_id="hermes",
            launch_command="/volume1/Saclay/projects/syntelos/runtime/bin/hermes chat",
            mission_id=mission.mission_id,
            status="queued",
            detail="No healthy worker can currently claim this job.",
            pid=0,
            heartbeat_status="unknown",
        )
        for index in range(3)
    ]
    store.save_missions([mission])
    for index in range(4):
        store.append_event(
            MissionEvent(
                mission_id=mission.mission_id,
                kind="mission.auto_resume_dispatched",
                message="Auto resume dispatched.",
                metadata={"artifactGateStatus": "missing_required_output", "attempt": index},
            )
        )
    return store, mission


class FakeRunningDetectionTests(unittest.TestCase):
    def test_watchdog_flags_fake_running_mission(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            store, mission = _build_stuck_mission(root)

            report = build_mission_watchdog_report(
                root=root,
                missions=store.load_missions(),
                workspaces=store.load_workspaces(),
                stale_minutes=60,
                fake_running_minutes=120,
            )

            issues = {item["kind"]: item for item in report["issues"]}
            self.assertIn("fake_running_mission", issues)
            issue = issues["fake_running_mission"]
            self.assertEqual(issue["severity"], "bad")
            self.assertEqual(issue["missionId"], mission.mission_id)
            evidence_text = " ".join(issue["evidence"])
            self.assertIn("missingOutputStreak=4", evidence_text)
            self.assertIn("artifactGateStatus=missing_required_output", evidence_text)

    def test_recent_mission_is_not_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            store, _mission = _build_stuck_mission(root, hours_old=0.5)

            report = build_mission_watchdog_report(
                root=root,
                missions=store.load_missions(),
                workspaces=store.load_workspaces(),
                stale_minutes=60,
                fake_running_minutes=120,
            )

            self.assertNotIn(
                "fake_running_mission",
                {item["kind"] for item in report["issues"]},
            )

    def test_mission_with_real_proof_is_not_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            store, mission = _build_stuck_mission(root)
            missions = store.load_missions()
            missions[0].proof.changed_files = ["web/src/SimulatorCard.tsx"]
            store.save_missions(missions)

            stats = _mission_event_stats_by_mission(root)
            result = evaluate_fake_running_mission(
                store.load_missions()[0],
                stats=stats,
                now=datetime.now(timezone.utc),
                threshold_minutes=120,
            )
            self.assertIsNone(result)

    def test_remote_worker_with_fresh_lease_is_not_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            store, _mission = _build_stuck_mission(root)
            mission = store.load_missions()[0]
            session = mission.delegated_runtime_sessions[0]
            session.status = "running"
            session.assigned_host = "remote-worker"
            session.lease_status = "active"
            session.worker_heartbeat_at = datetime.now(timezone.utc).isoformat()
            store.save_missions([mission])

            result = evaluate_fake_running_mission(
                store.load_missions()[0],
                stats=_mission_event_stats_by_mission(root),
                now=datetime.now(timezone.utc),
                threshold_minutes=30,
            )

            self.assertIsNone(result)

    def test_enforcement_blocks_mission_and_writes_stuck_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            store, mission = _build_stuck_mission(root)
            async_dir = root / ".agent_control" / "mission_async"
            async_dir.mkdir(parents=True, exist_ok=True)
            log_path = async_dir / f"mission_{mission.mission_id}_20260707T121545Z.log"
            log_path.write_text("resume attempt produced no output\n", encoding="utf-8")

            records = enforce_fake_running_missions(root=root, store=store)

            self.assertEqual(len(records), 1)
            record = records[0]
            self.assertEqual(record["missionId"], mission.mission_id)
            self.assertEqual(record["decision"], "blocked")
            self.assertEqual(record["stopReason"], FAKE_RUNNING_STOP_REASON)

            reloaded = store.load_missions()[0]
            self.assertEqual(reloaded.state.status, "blocked")
            self.assertEqual(reloaded.state.stop_reason, FAKE_RUNNING_STOP_REASON)
            self.assertTrue(
                any("fake_running_no_output" in item for item in reloaded.proof.blocked_by)
            )
            self.assertIn("no changed files", reloaded.proof.summary)

            receipts = load_mission_receipts(root, mission_id=mission.mission_id)
            self.assertEqual(len(receipts), 1)
            receipt = receipts[0]
            self.assertEqual(receipt["schema"], STUCK_MISSION_RECEIPT_SCHEMA_VERSION)
            self.assertEqual(receipt["decision"], "blocked")
            self.assertEqual(receipt["artifact_gate_status"], "missing_required_output")
            self.assertEqual(receipt["missing_output_event_count"], 4)
            self.assertGreaterEqual(receipt["elapsed_minutes"], 120)
            self.assertEqual(receipt["changed_files"], [])
            self.assertEqual(receipt["artifacts"], [])
            self.assertTrue(receipt["latest_events"])
            self.assertIn("resume attempt produced no output", receipt["last_stdout"])
            self.assertIn("mission-action", receipt["next_action"])

            events = [
                json.loads(line)
                for line in (root / ".agent_control" / "mission_events.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
                if line.strip()
            ]
            kinds = [event["kind"] for event in events]
            self.assertIn("mission.fake_running_blocked", kinds)

    def test_enforcement_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            store, mission = _build_stuck_mission(root)

            first = enforce_fake_running_missions(root=root, store=store)
            second = enforce_fake_running_missions(root=root, store=store)

            self.assertEqual(len(first), 1)
            self.assertEqual(second, [])
            receipts = load_mission_receipts(root, mission_id=mission.mission_id)
            self.assertEqual(len(receipts), 1)

    def test_blocked_fake_running_mission_surfaces_repair_step(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            store, mission = _build_stuck_mission(root)
            enforce_fake_running_missions(root=root, store=store)

            report = build_mission_watchdog_report(
                root=root,
                missions=store.load_missions(),
                workspaces=store.load_workspaces(),
                stale_minutes=60,
            )

            issues = {item["kind"]: item for item in report["issues"]}
            self.assertNotIn("fake_running_mission", issues)
            self.assertIn("mission_blocked_or_failed", issues)
            self.assertIn("stuck-mission receipt", issues["mission_blocked_or_failed"]["firstStep"])


if __name__ == "__main__":
    unittest.main()
