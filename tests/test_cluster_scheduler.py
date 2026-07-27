from __future__ import annotations

import os
import pathlib
import os
import sys
import tempfile
import unittest
import json
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.cluster import ClusterRegistry, build_local_worker_capabilities
from grant_agent.worker import WORKER_STATE_SCHEMA, main as worker_main, run_local_worker_once


class ClusterSchedulerTests(unittest.TestCase):
    def test_efficient_nas_worker_advertises_bounded_self_repair(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            with mock.patch.dict(
                os.environ,
                {"FLUXIO_NAS_EXECUTION_POLICY": "efficient"},
                clear=False,
            ):
                capabilities = build_local_worker_capabilities(
                    root,
                    host_id="Sysnology",
                )

            self.assertIn("app.self_repair", capabilities["capabilities"])

    def test_stale_worker_is_marked_offline(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            registry = ClusterRegistry(root)
            registry.heartbeat_host(
                {
                    "hostId": "ASUS-ROG-STRIX",
                    "hostType": "workstation",
                    "capabilities": ["runtime.launch"],
                    "workspaceMappings": {"workspace_primary": str(root)},
                }
            )
            with registry._connect() as db:
                db.execute(
                    "UPDATE hosts SET last_heartbeat_at = ? WHERE host_id = ?",
                    ("2026-01-01T00:00:00+00:00", "ASUS-ROG-STRIX"),
                )

            changed = registry.mark_stale_hosts(stale_seconds=1)

            self.assertEqual(changed, 1)
            self.assertFalse(registry.get_host("ASUS-ROG-STRIX")["online"])

    def test_scheduler_prefers_healthy_workstation_over_nas(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            with mock.patch.dict(os.environ, {"FLUXIO_HOST_ID": "Sysnology"}, clear=False):
                registry = ClusterRegistry(root)
                registry.heartbeat_host(
                    {
                        "hostId": "Sysnology",
                        "hostType": "nas_control",
                        "capabilities": ["runtime.launch"],
                        "workspaceMappings": {"workspace_primary": str(root)},
                    }
                )
                registry.heartbeat_host(
                    {
                        "hostId": "ASUS-ROG-STRIX",
                        "hostType": "workstation",
                        "role": "primary_worker",
                        "capabilities": ["runtime.launch", "browser.verify"],
                        "workspaceMappings": {"workspace_primary": str(root)},
                    }
                )
                job = registry.upsert_job(
                    mission_id="mission_primary",
                    workspace_id="workspace_primary",
                    lane_role="executor",
                    runtime_id="hermes",
                    planned_file_scope=["src/app.py"],
                )

                assigned = registry.assign_job(
                    job["jobId"],
                    allow_remote=True,
                    allow_nas_fallback=False,
                )

            self.assertTrue(assigned["ok"])
            self.assertEqual(assigned["host"]["hostId"], "ASUS-ROG-STRIX")

    def test_expired_lease_requeues_job(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            with mock.patch.dict(os.environ, {"FLUXIO_HOST_ID": "ASUS-ROG-STRIX"}, clear=False):
                registry = ClusterRegistry(root)
                registry.heartbeat_host(
                    {
                        "hostId": "ASUS-ROG-STRIX",
                        "hostType": "workstation",
                        "capabilities": ["runtime.launch"],
                    }
                )
                job = registry.upsert_job(
                    mission_id="mission_expire",
                    workspace_id="workspace_primary",
                    lane_role="executor",
                    runtime_id="hermes",
                    planned_file_scope=["src/app.py"],
                )
                assigned = registry.assign_job(job["jobId"], lease_ttl_seconds=1)
                with registry._connect() as db:
                    db.execute(
                        "UPDATE leases SET expires_at = ? WHERE lease_id = ?",
                        ("2026-01-01T00:00:00+00:00", assigned["lease"]["leaseId"]),
                    )

                changed = registry.expire_stale_leases()
                requeued = registry.get_job(job["jobId"])

            self.assertEqual(changed, 1)
            self.assertEqual(requeued["status"], "queued")
            self.assertEqual(requeued["leaseId"], "")

    def test_file_scope_conflict_prevents_duplicate_write_lease(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            with mock.patch.dict(os.environ, {"FLUXIO_HOST_ID": "ASUS-ROG-STRIX"}, clear=False):
                registry = ClusterRegistry(root)
                registry.heartbeat_host(
                    {
                        "hostId": "ASUS-ROG-STRIX",
                        "hostType": "workstation",
                        "capabilities": ["runtime.launch"],
                    }
                )
                first = registry.upsert_job(
                    mission_id="mission_one",
                    workspace_id="workspace_primary",
                    lane_role="executor",
                    runtime_id="hermes",
                    planned_file_scope=["src/app.py"],
                )
                second = registry.upsert_job(
                    mission_id="mission_two",
                    workspace_id="workspace_primary",
                    lane_role="executor",
                    runtime_id="hermes",
                    planned_file_scope=["src"],
                )

                first_assignment = registry.assign_job(first["jobId"])
                second_assignment = registry.assign_job(second["jobId"])

            self.assertTrue(first_assignment["ok"])
            self.assertFalse(second_assignment["ok"])
            self.assertEqual(second_assignment["error"], "file_scope_conflict")
            self.assertEqual(second_assignment["job"]["status"], "queued")

    def test_worker_claim_scans_past_fifty_incompatible_jobs(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            with mock.patch.dict(os.environ, {"FLUXIO_HOST_ID": "ASUS-ROG-STRIX"}, clear=False):
                registry = ClusterRegistry(root)
                host = {
                    "hostId": "ASUS-ROG-STRIX",
                    "hostType": "workstation",
                    "capabilities": ["runtime.launch"],
                    "maxConcurrentJobs": 1,
                }
                registry.heartbeat_host(host)
                for index in range(55):
                    registry.upsert_job(
                        mission_id=f"mission_incompatible_{index}",
                        workspace_id=f"workspace_{index}",
                        runtime_id="hermes",
                        required_capabilities=["gpu.missing"],
                    )
                compatible = registry.upsert_job(
                    mission_id="mission_compatible",
                    workspace_id="workspace_compatible",
                    runtime_id="hermes",
                    required_capabilities=["runtime.launch"],
                )

                claimed = registry.claim_next_job(host)

            self.assertEqual(claimed["job"]["jobId"], compatible["jobId"])

    def test_host_capacity_allows_two_isolated_mission_worktrees(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            with mock.patch.dict(os.environ, {"FLUXIO_HOST_ID": "ASUS-ROG-STRIX"}, clear=False):
                registry = ClusterRegistry(root)
                host = {
                    "hostId": "ASUS-ROG-STRIX",
                    "hostType": "workstation",
                    "capabilities": ["runtime.launch"],
                    "maxConcurrentJobs": 2,
                }
                registry.heartbeat_host(host)
                first = registry.upsert_job(
                    mission_id="mission_a",
                    workspace_id="workspace_primary:mission:mission_a",
                    runtime_id="hermes",
                    planned_file_scope=["."],
                )
                second = registry.upsert_job(
                    mission_id="mission_b",
                    workspace_id="workspace_primary:mission:mission_b",
                    runtime_id="hermes",
                    planned_file_scope=["."],
                )

                first_claim = registry.claim_next_job(host)
                second_claim = registry.claim_next_job(host)
                third_claim = registry.claim_next_job(host)

            self.assertEqual(first_claim["job"]["jobId"], first["jobId"])
            self.assertEqual(second_claim["job"]["jobId"], second["jobId"])
            self.assertIsNone(third_claim["job"])
            self.assertEqual(registry.get_host("ASUS-ROG-STRIX")["currentLoad"], 2)

    def test_fake_worker_claims_and_completes_job_with_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            with mock.patch.dict(os.environ, {"FLUXIO_HOST_ID": "ASUS-ROG-STRIX"}, clear=False):
                registry = ClusterRegistry(root)
                job = registry.upsert_job(
                    mission_id="mission_worker",
                    workspace_id="workspace_primary",
                    lane_role="executor",
                    runtime_id="hermes",
                    planned_file_scope=["out.txt"],
                    payload={
                        "command": [
                            sys.executable,
                            "-c",
                            "from pathlib import Path; Path('out.txt').write_text('ok', encoding='utf-8')",
                        ],
                        "executionRoot": str(root),
                    },
                )

                result = run_local_worker_once(root, host_id="ASUS-ROG-STRIX")
                completed = registry.get_job(job["jobId"])
                events = registry.list_events(job_id=job["jobId"], limit=20)

            self.assertTrue(result["claimed"])
            self.assertEqual(completed["status"], "completed")
            self.assertTrue((root / "out.txt").exists())
            self.assertTrue(any(event["kind"] == "job.completed" for event in events))

    def test_worker_once_persists_lifecycle_state_and_releases_pid(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)

            exit_code = worker_main(["--root", str(root), "--host-id", "NAS-WORKER", "--once"])

            state = json.loads((root / ".agent_control" / "worker_state.json").read_text(encoding="utf-8"))
            self.assertEqual(exit_code, 0)
            self.assertEqual(state["schema"], WORKER_STATE_SCHEMA)
            self.assertEqual(state["status"], "stopped")
            self.assertEqual(state["hostId"], "NAS-WORKER")
            self.assertFalse((root / ".agent_control" / "worker.pid").exists())

    def test_worker_once_records_unexpected_poll_failure(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            with mock.patch("grant_agent.worker.run_local_worker_once", side_effect=RuntimeError("database unavailable")):
                exit_code = worker_main(["--root", str(root), "--host-id", "NAS-WORKER", "--once"])

            state = json.loads((root / ".agent_control" / "worker_state.json").read_text(encoding="utf-8"))
            self.assertEqual(exit_code, 1)
            self.assertEqual(state["status"], "stopped")
            self.assertIn("database unavailable", state["lastError"])


if __name__ == "__main__":
    unittest.main()
