from __future__ import annotations

import argparse
import contextlib
import io
import json
import pathlib
import tempfile
import unittest

from grant_agent.cli import cmd_mission_orchestration
from grant_agent.mission_control import ControlRoomStore
from grant_agent.runtime_supervisor import _mission_coordination_payload


class MissionOrchestrationTests(unittest.TestCase):
    def test_cli_persists_orchestration_and_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            store = ControlRoomStore(root)
            workspace = store.load_workspaces()[0]
            mission = store.create_mission(
                workspace_id=workspace.workspace_id,
                runtime_id="hermes",
                objective="Repair two related interfaces safely.",
                success_checks=["Both interfaces remain compatible"],
                mode="Autopilot",
                verification_commands=[],
                max_runtime_seconds=3600,
            )
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                exit_code = cmd_mission_orchestration(
                    argparse.Namespace(
                        root=str(root),
                        mission_id=mission.mission_id,
                        parallel_agents=4,
                        observation_count=7,
                        merge_policy="consensus",
                        cross_mission_awareness="adapt",
                        reason="Operator test",
                    )
                )

            saved = store.get_mission(mission.mission_id)
            payload = json.loads(output.getvalue())
            self.assertEqual(exit_code, 0)
            self.assertTrue(payload["ok"])
            self.assertEqual(saved.state.parallel_agents, 4)
            self.assertEqual(saved.state.observation_count, 7)
            self.assertEqual(saved.state.merge_policy, "consensus")
            self.assertEqual(saved.state.cross_mission_awareness, "adapt")

    def test_coordination_manifest_is_read_only_peer_context(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            store = ControlRoomStore(root)
            workspace = store.load_workspaces()[0]
            first = store.create_mission(
                workspace_id=workspace.workspace_id,
                runtime_id="hermes",
                objective="Change the API schema.",
                success_checks=[],
                mode="Autopilot",
                verification_commands=[],
                max_runtime_seconds=3600,
            )
            second = store.create_mission(
                workspace_id=workspace.workspace_id,
                runtime_id="hermes",
                objective="Update the UI consumer.",
                success_checks=[],
                mode="Autopilot",
                verification_commands=[],
                max_runtime_seconds=3600,
            )
            first.state.status = "running"
            first.proof.changed_files = ["src/api/schema.py"]
            second.state.status = "running"
            second.state.cross_mission_awareness = "adapt"
            store.save_missions([first, second])

            payload = _mission_coordination_payload(
                root,
                second,
                project_workspace_id=workspace.workspace_id,
            )

            self.assertEqual(payload["awareness"], "adapt")
            self.assertEqual(payload["peers"][0]["missionId"], first.mission_id)
            self.assertEqual(payload["peers"][0]["changedFiles"], ["src/api/schema.py"])
            self.assertTrue(any("read-only" in rule for rule in payload["rules"]))


if __name__ == "__main__":
    unittest.main()
