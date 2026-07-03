from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.cli import _sync_mission_from_result
from grant_agent.mission_control import ControlRoomStore


class CliDocsOnlyGuardTests(unittest.TestCase):
    def test_docs_only_completed_result_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            (root / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")
            store = ControlRoomStore(root)
            workspace = store.load_workspaces()[0]
            mission = store.create_mission(
                workspace_id=workspace.workspace_id,
                runtime_id="hermes",
                objective="Implement feature",
                success_checks=[],
                mode="Autopilot",
                verification_commands=["python -m unittest"],
                max_runtime_seconds=1800,
            )

            result = {
                "harness_id": "fluxio_hybrid",
                "autopilot_status": "completed",
                "autopilot_pause_reason": "",
                "changed_files": ["README.md", "docs/plan.md"],
                "plan_revisions": [{"active_step_id": "step_1", "summary": "done"}],
                "remaining_steps": [],
                "verification_failures": [],
            }

            response = _sync_mission_from_result(store, mission.mission_id, result)
            self.assertFalse(response.get("error"))
            refreshed = store.get_mission(mission.mission_id)
            assert refreshed is not None
            self.assertEqual(refreshed.state.status, "blocked")
            self.assertEqual(
                refreshed.state.last_error,
                "docs_only_completion_without_product_changes",
            )


if __name__ == "__main__":
    unittest.main()
