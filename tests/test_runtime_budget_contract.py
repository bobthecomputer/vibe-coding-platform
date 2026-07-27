from __future__ import annotations

import os
import pathlib
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent import cli as cli_module
from grant_agent.cli import (
    _auto_extend_runtime_budget_for_unattended_resume,
    _mission_budget_settings,
    _run_mission_engine_cycles,
)
from grant_agent.mission_control import (
    CONTROL_PROJECT_ROOT_ENV,
    ControlRoomStore,
    _mission_runtime_budget_exhausted,
    mission_time_budget_window,
)


class RuntimeBudgetContractTests(unittest.TestCase):
    def _store_and_workspace(self, root: pathlib.Path):
        (root / "README.md").write_text("# Runtime budget contract\n", encoding="utf-8")
        store = ControlRoomStore(root)
        return store, store.load_workspaces()[0]

    def test_omitted_budget_is_unlimited_and_not_forwarded_to_engine(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            store, workspace = self._store_and_workspace(root)
            settings = _mission_budget_settings(
                "Run the AUV simulator mission.",
                None,
                "continue_until_blocked",
            )
            mission = store.create_mission(
                workspace_id=workspace.workspace_id,
                runtime_id="hermes",
                objective="Run the AUV simulator mission.",
                success_checks=[],
                mode="Autopilot",
                verification_commands=[],
                max_runtime_seconds=settings["max_runtime_seconds"],
                run_until_behavior=settings["run_until_behavior"],
                deadline_at=settings["deadline_at"],
                runtime_budget_enforced=settings["enforced"],
            )

            self.assertFalse(mission.run_budget.enforced)
            self.assertEqual(mission.run_budget.max_runtime_seconds, 0)
            self.assertEqual(mission.state.time_budget_status, "unlimited")
            window = mission_time_budget_window(
                mission,
                now=datetime.now(timezone.utc) + timedelta(days=30),
            )
            self.assertFalse(window["enforced"])
            self.assertEqual(window["remainingSeconds"], 0)
            self.assertFalse(_mission_runtime_budget_exhausted(mission))

            completed = {
                "status": "ok",
                "autopilot_status": "completed",
                "autopilot_pause_reason": "",
                "remaining_steps": [],
            }
            with (
                mock.patch.object(cli_module, "_invoke_engine", return_value=completed) as invoke,
                mock.patch.object(
                    cli_module,
                    "_sync_mission_from_result",
                    return_value={"mission": {"mission_id": mission.mission_id}},
                ),
            ):
                _run_mission_engine_cycles(
                    store=store,
                    mission=mission,
                    workspace=workspace,
                    project_profile="runtime budget contract",
                )
            self.assertIsNone(invoke.call_args.kwargs["max_runtime_override"])

    def test_explicit_budget_remains_enforced(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            store, workspace = self._store_and_workspace(root)
            settings = _mission_budget_settings(
                "Run a bounded diagnostic.",
                2,
                "continue_until_blocked",
            )
            mission = store.create_mission(
                workspace_id=workspace.workspace_id,
                runtime_id="hermes",
                objective="Run a bounded diagnostic.",
                success_checks=[],
                mode="Autopilot",
                verification_commands=[],
                max_runtime_seconds=settings["max_runtime_seconds"],
                runtime_budget_enforced=settings["enforced"],
            )
            mission.state.status = "running"
            mission.state.elapsed_runtime_seconds = 7200
            mission.state.remaining_runtime_seconds = 0
            mission.state.time_budget_status = "budget_exhausted"

            self.assertTrue(mission.run_budget.enforced)
            self.assertEqual(mission.run_budget.max_runtime_seconds, 7200)
            self.assertTrue(_mission_runtime_budget_exhausted(mission))
            self.assertEqual(
                _auto_extend_runtime_budget_for_unattended_resume(
                    mission,
                    trigger="manual_resume",
                ),
                {},
            )

    def test_resume_clears_legacy_implicit_budget_without_inventing_hours(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            store, workspace = self._store_and_workspace(root)
            mission = store.create_mission(
                workspace_id=workspace.workspace_id,
                runtime_id="hermes",
                objective="Continue the AUV mission.",
                success_checks=[],
                mode="Autopilot",
                verification_commands=[],
                max_runtime_seconds=0,
                run_until_behavior="continue_until_blocked",
                runtime_budget_enforced=False,
            )
            # Reproduce a pre-marker mission row whose implicit 12-hour timer blocked it.
            mission.run_budget.max_runtime_seconds = 43200
            mission.run_budget.focus_window_hours = 12
            mission.state.status = "blocked"
            mission.state.stop_reason = "runtime_budget"
            mission.state.last_error = "runtime_budget"
            mission.state.time_budget_status = "paused"
            mission.state.remaining_runtime_seconds = 0
            mission.proof.blocked_by = ["runtime_budget", "keep-this-real-blocker"]

            receipt = _auto_extend_runtime_budget_for_unattended_resume(
                mission,
                trigger="manual_resume",
            )

            self.assertEqual(receipt["reasonCode"], "implicit_runtime_budget_cleared")
            self.assertEqual(receipt["addedSeconds"], 0)
            self.assertFalse(mission.run_budget.enforced)
            self.assertEqual(mission.run_budget.max_runtime_seconds, 0)
            self.assertIsNone(mission.run_budget.deadline_at)
            self.assertEqual(mission.state.time_budget_status, "unlimited")
            self.assertEqual(mission.state.status, "queued")
            self.assertIsNone(mission.state.stop_reason)
            self.assertIsNone(mission.state.last_error)
            self.assertEqual(mission.proof.blocked_by, ["keep-this-real-blocker"])

    def test_control_store_uses_configured_authority_root(self) -> None:
        with tempfile.TemporaryDirectory() as requested_dir, tempfile.TemporaryDirectory() as authority_dir:
            requested = pathlib.Path(requested_dir)
            authority = pathlib.Path(authority_dir)
            with mock.patch.dict(
                os.environ,
                {CONTROL_PROJECT_ROOT_ENV: str(authority)},
                clear=False,
            ):
                store = ControlRoomStore(requested)

            self.assertEqual(store.requested_root, requested.resolve())
            self.assertEqual(store.root, authority.resolve())
            self.assertEqual(store.missions_path, authority.resolve() / ".agent_control" / "missions.json")
            self.assertFalse((requested / ".agent_control" / "missions.json").exists())


if __name__ == "__main__":
    unittest.main()
