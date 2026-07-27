from __future__ import annotations

import argparse
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.cli import (
    _launch_async_mission_resume,
    _mission_budget_settings,
    _pid_exists,
    _invoke_engine,
    _mission_poll_interval_seconds,
    _run_mission_watchdog_pass,
    _mission_should_continue_after_result,
    bootstrap_project,
    build_parser,
    cmd_mission_action,
    cmd_mission_start,
    cmd_workspace_save,
)
from grant_agent.checkpoints import CheckpointStore
from grant_agent.cluster import ClusterRegistry
from grant_agent.mission_control import ControlRoomStore
from grant_agent.mission_watchdog import write_watchdog_supervisor_state
from grant_agent.models import DelegatedRuntimeSession, RunState, RuntimeInstallStatus
from grant_agent.runtime_supervisor import DelegatedRuntimeSupervisor


def _init_git_repo(root: pathlib.Path) -> None:
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "fluxio@example.com"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "Fluxio"], cwd=root, check=True)
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=root, check=True, capture_output=True)


class CliPreferenceTests(unittest.TestCase):
    @staticmethod
    def _engine_result(root: pathlib.Path, session_name: str) -> dict:
        return {
            "status": "ok",
            "session_path": str(root / ".agent_runs" / session_name),
            "autopilot_status": "completed",
            "autopilot_pause_reason": "",
            "verification_failures": [],
            "remaining_steps": [],
        }

    def _run_json_command(self, command, **kwargs) -> tuple[int, dict]:
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            exit_code = command(argparse.Namespace(**kwargs))
        return exit_code, json.loads(buffer.getvalue())

    def test_workspace_save_persists_runtime_contract_preferences(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            bootstrap_project(root)
            (root / "README.md").write_text("# Demo\n", encoding="utf-8")

            exit_code, payload = self._run_json_command(
                cmd_workspace_save,
                root=str(root),
                name="Fluxio Workspace",
                path=str(root),
                default_runtime="hermes",
                user_profile="experimental",
                preferred_harness="legacy_autonomous_engine",
                routing_strategy="uniform_quality",
                route_overrides_json=json.dumps(
                    [
                        {
                            "role": "planner",
                            "provider": "minimax",
                            "model": "MiniMax-M2.7",
                            "effort": "high",
                        }
                    ]
                ),
                auto_optimize_routing="true",
                minimax_auth_mode="minimax-portal-oauth",
                commit_message_style="detailed",
                execution_target_preference="isolated_worktree",
                workspace_id=None,
            )

            self.assertEqual(exit_code, 0)
            self.assertEqual(
                payload["workspace"]["preferred_harness"],
                "legacy_autonomous_engine",
            )
            self.assertEqual(payload["workspace"]["routing_strategy"], "uniform_quality")
            self.assertEqual(
                payload["workspace"]["commit_message_style"],
                "detailed",
            )
            self.assertEqual(
                payload["workspace"]["execution_target_preference"],
                "isolated_worktree",
            )
            self.assertEqual(
                payload["workspace"]["route_overrides"][0]["provider"],
                "minimax",
            )
            self.assertTrue(payload["workspace"]["auto_optimize_routing"])
            self.assertEqual(
                payload["workspace"]["minimax_auth_mode"],
                "minimax-portal-oauth",
            )
            self.assertEqual(
                payload["snapshot"]["workspaces"][0]["preferred_harness"],
                "legacy_autonomous_engine",
            )
            self.assertEqual(
                payload["snapshot"]["workspaces"][0]["execution_target_preference"],
                "isolated_worktree",
            )
            self.assertEqual(
                payload["snapshot"]["workspaces"][0]["route_overrides"][0]["model"],
                "MiniMax-M2.7",
            )

    def test_workspace_save_can_skip_expensive_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            bootstrap_project(root)

            with mock.patch.object(
                ControlRoomStore,
                "build_snapshot",
                side_effect=AssertionError("full snapshot must not run"),
            ):
                parsed_args = build_parser().parse_args(
                    [
                        "workspace-save",
                        "--root",
                        str(root),
                        "--name",
                        "Fast workspace save",
                        "--path",
                        str(root),
                        "--default-runtime",
                        "hermes",
                        "--skip-snapshot",
                    ]
                )
                parsed_values = vars(parsed_args).copy()
                parsed_values.pop("command", None)
                exit_code, payload = self._run_json_command(
                    cmd_workspace_save,
                    **parsed_values,
                )

            self.assertEqual(exit_code, 0)
            self.assertNotIn("snapshot", payload)
            self.assertEqual(payload["workspace"]["name"], "Fast workspace save")
            persisted = ControlRoomStore(root).load_workspaces()
            self.assertEqual(len(persisted), 1)
            self.assertEqual(persisted[0].workspace_id, payload["workspace"]["workspace_id"])

    def test_invoke_engine_honors_legacy_harness_preference(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            bootstrap_project(root)
            (root / "README.md").write_text("# Demo\n", encoding="utf-8")
            _init_git_repo(root)

            with mock.patch(
                "grant_agent.cli.detect_default_verification_commands",
                return_value=["python -m pytest tests -q"],
            ):
                with mock.patch(
                    "grant_agent.cli.AutonomousEngine.run",
                    return_value={
                        "status": "ok",
                        "session_path": str(root / ".agent_runs" / "session_legacy"),
                        "autopilot_status": "completed",
                        "autopilot_pause_reason": "",
                        "verification_failures": [],
                        "remaining_steps": [],
                    },
                ) as mocked_run:
                    result = _invoke_engine(
                        root=root,
                        objective="Compare the legacy harness contract.",
                        docs=["README.md"],
                        mode_name="autopilot",
                        profile_name="hands_free_builder",
                        persona_override=None,
                        iterations=2,
                        verify_commands=[],
                        project_profile="Legacy harness contract test",
                        resume_from=None,
                        resume_checkpoint=None,
                        checkpoint_every=1,
                        pause_on_verification_failure=True,
                        runtime_id="hermes",
                        mission_id="mission_legacy",
                        harness_preference="legacy_autonomous_engine",
                        routing_strategy_override="uniform_quality",
                        execution_target_preference="isolated_worktree",
                    )

            self.assertTrue(mocked_run.called)
            self.assertEqual(mocked_run.call_args.kwargs["verify_commands"], [])
            self.assertEqual(result["effective_verify_commands"], [])
            self.assertEqual(result["harness_id"], "legacy_autonomous_engine")
            self.assertEqual(result["effective_harness"], "legacy_autonomous_engine")
            self.assertEqual(
                result["effective_execution_target_preference"],
                "isolated_worktree",
            )
            planner = next(item for item in result["route_configs"] if item["role"] == "planner")
            executor = next(item for item in result["route_configs"] if item["role"] == "executor")
            self.assertEqual(planner["model"], "gpt-5.6-sol")
            self.assertEqual(executor["model"], "gpt-5.6-sol")
            self.assertNotEqual(result["execution_scope"]["execution_root"], str(root))
            self.assertEqual(result["execution_scope"]["execution_target"], "worktree")
            self.assertEqual(
                result["execution_policy"]["profile_name"],
                "hands_free_builder",
            )

    def test_mission_start_promotes_deadline_objective_to_long_run_contract(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            bootstrap_project(root)
            (root / "README.md").write_text("# Demo\n", encoding="utf-8")

            save_code, save_payload = self._run_json_command(
                cmd_workspace_save,
                root=str(root),
                name="Fluxio Workspace",
                path=str(root),
                default_runtime="hermes",
                user_profile="experimental",
                preferred_harness="fluxio_hybrid",
                routing_strategy="profile_default",
                route_overrides_json="[]",
                auto_optimize_routing="false",
                minimax_auth_mode="none",
                commit_message_style="scoped",
                execution_target_preference="profile_default",
                workspace_id=None,
            )
            self.assertEqual(save_code, 0)
            workspace_id = save_payload["workspace"]["workspace_id"]

            runtime_status = RuntimeInstallStatus(
                runtime_id="hermes",
                label="Hermes",
                detected=True,
                doctor_summary="Hermes is ready.",
            )
            adapter = mock.Mock()
            adapter.doctor.return_value = runtime_status
            fixed_now = datetime(2026, 4, 16, 22, 0, tzinfo=timezone.utc)

            with (
                mock.patch("grant_agent.cli.runtime_adapter_map", return_value={"hermes": adapter}),
                mock.patch(
                    "grant_agent.cli.detect_default_verification_commands",
                    return_value=["python -m pytest tests -q"],
                ),
                mock.patch("grant_agent.cli.load_telegram_destination", return_value=""),
                mock.patch("grant_agent.cli._now_local", return_value=fixed_now),
                mock.patch(
                    "grant_agent.cli.mission_time_budget_window",
                    return_value={"remainingSeconds": 36000},
                ),
                mock.patch(
                    "grant_agent.cli._invoke_engine",
                    return_value=self._engine_result(root, "session_deadline"),
                ) as mocked_invoke,
            ):
                exit_code, payload = self._run_json_command(
                    cmd_mission_start,
                    root=str(root),
                    workspace_id=workspace_id,
                    runtime="hermes",
                    objective="Work on the app until 8 a.m.",
                    success_check=["Mission keeps running until the deadline"],
                    mode="Autopilot",
                    budget_hours=4,
                    run_until="pause_on_failure",
                    profile="experimental",
                    escalation_destination="",
                )

            self.assertEqual(exit_code, 0)
            self.assertEqual(
                payload["mission"]["run_budget"]["run_until_behavior"],
                "continue_until_blocked",
            )
            self.assertEqual(
                payload["mission"]["run_budget"]["max_runtime_seconds"],
                36000,
            )
            self.assertTrue(payload["mission"]["run_budget"]["deadline_at"])
            self.assertEqual(
                mocked_invoke.call_args.kwargs["max_runtime_override"],
                36000,
            )
            self.assertFalse(mocked_invoke.call_args.kwargs["pause_on_handoff"])

    def test_mission_start_accepts_relative_stop_minutes_timer(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            bootstrap_project(root)
            (root / "README.md").write_text("# Demo\n", encoding="utf-8")

            save_code, save_payload = self._run_json_command(
                cmd_workspace_save,
                root=str(root),
                name="Fluxio Workspace",
                path=str(root),
                default_runtime="hermes",
                user_profile="experimental",
                preferred_harness="fluxio_hybrid",
                routing_strategy="profile_default",
                route_overrides_json="[]",
                auto_optimize_routing="false",
                minimax_auth_mode="none",
                commit_message_style="scoped",
                execution_target_preference="profile_default",
                workspace_id=None,
            )
            self.assertEqual(save_code, 0)
            workspace_id = save_payload["workspace"]["workspace_id"]

            runtime_status = RuntimeInstallStatus(
                runtime_id="hermes",
                label="Hermes",
                detected=True,
                doctor_summary="Hermes is ready.",
            )
            adapter = mock.Mock()
            adapter.doctor.return_value = runtime_status
            fixed_now = datetime(2026, 4, 16, 22, 0, tzinfo=timezone.utc)

            with (
                mock.patch("grant_agent.cli.runtime_adapter_map", return_value={"hermes": adapter}),
                mock.patch(
                    "grant_agent.cli.detect_default_verification_commands",
                    return_value=["python -m pytest tests -q"],
                ),
                mock.patch("grant_agent.cli.load_telegram_destination", return_value=""),
                mock.patch("grant_agent.cli._now_local", return_value=fixed_now),
                mock.patch(
                    "grant_agent.cli.mission_time_budget_window",
                    return_value={"remainingSeconds": 2100},
                ),
                mock.patch(
                    "grant_agent.cli._invoke_engine",
                    return_value=self._engine_result(root, "session_relative_timer"),
                ) as mocked_invoke,
            ):
                exit_code, payload = self._run_json_command(
                    cmd_mission_start,
                    root=str(root),
                    workspace_id=workspace_id,
                    runtime="hermes",
                    objective="Refine the launch copy and keep scope tight.",
                    success_check=["Mission pauses after the relative timer window"],
                    mode="Autopilot",
                    budget_hours=4,
                    relative_stop_minutes=35,
                    run_until="pause_on_failure",
                    profile="experimental",
                    escalation_destination="",
                )

            self.assertEqual(exit_code, 0)
            self.assertEqual(
                payload["mission"]["run_budget"]["run_until_behavior"],
                "continue_until_blocked",
            )
            self.assertEqual(
                payload["mission"]["run_budget"]["max_runtime_seconds"],
                2100,
            )
            self.assertTrue(payload["mission"]["run_budget"]["deadline_at"])
            self.assertEqual(
                mocked_invoke.call_args.kwargs["max_runtime_override"],
                2100,
            )
            self.assertFalse(mocked_invoke.call_args.kwargs["pause_on_handoff"])

    def test_mission_start_accepts_per_run_model_route_overrides(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            bootstrap_project(root)
            (root / "README.md").write_text("# Demo\n", encoding="utf-8")

            save_code, save_payload = self._run_json_command(
                cmd_workspace_save,
                root=str(root),
                name="Fluxio Workspace",
                path=str(root),
                default_runtime="hermes",
                user_profile="advanced",
                preferred_harness="fluxio_hybrid",
                routing_strategy="profile_default",
                route_overrides_json="[]",
                auto_optimize_routing="false",
                minimax_auth_mode="none",
                commit_message_style="scoped",
                execution_target_preference="profile_default",
                workspace_id=None,
            )
            self.assertEqual(save_code, 0)
            workspace_id = save_payload["workspace"]["workspace_id"]

            runtime_status = RuntimeInstallStatus(
                runtime_id="hermes",
                label="Hermes",
                detected=True,
                doctor_summary="Hermes is ready.",
            )
            adapter = mock.Mock()
            adapter.doctor.return_value = runtime_status
            route_overrides = [
                {"role": "planner", "provider": "openai", "model": "gpt-5.5", "effort": "high"},
                {"role": "backend", "provider": "openai", "model": "gpt-5.5", "effort": "high"},
                {"role": "frontend", "provider": "openai", "model": "gpt-5.5", "effort": "high"},
                {
                    "role": "verifier",
                    "provider": "openrouter",
                    "model": "openrouter/deepseek/deepseek-v4-pro",
                    "effort": "high",
                },
            ]

            with (
                mock.patch("grant_agent.cli.runtime_adapter_map", return_value={"hermes": adapter}),
                mock.patch(
                    "grant_agent.cli.detect_default_verification_commands",
                    return_value=["python -m pytest tests -q"],
                ),
                mock.patch("grant_agent.cli.load_telegram_destination", return_value=""),
                mock.patch(
                    "grant_agent.cli.mission_time_budget_window",
                    return_value={"remainingSeconds": 7200},
                ),
                mock.patch(
                    "grant_agent.cli._invoke_engine",
                    return_value=self._engine_result(root, "session_route_override"),
                ) as mocked_invoke,
            ):
                exit_code, payload = self._run_json_command(
                    cmd_mission_start,
                    root=str(root),
                    workspace_id=workspace_id,
                    runtime="hermes",
                    objective="Use the selected run model for this mission.",
                    success_check=["The mission uses the selected model route"],
                    mode="Autopilot",
                    budget_hours=2,
                    run_until="pause_on_failure",
                    profile="advanced",
                    route_overrides_json=json.dumps(route_overrides),
                    escalation_destination="",
                )

            self.assertEqual(exit_code, 0)
            self.assertEqual(payload["mission"]["route_configs"], route_overrides)
            self.assertEqual(
                mocked_invoke.call_args.kwargs["route_overrides_override"],
                route_overrides,
            )

    def test_mission_resume_uses_latest_checkpoint_for_continuity(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            bootstrap_project(root)
            (root / "README.md").write_text("# Demo\n", encoding="utf-8")
            store = ControlRoomStore(root)
            workspace = store.load_workspaces()[0]

            mission = store.create_mission(
                workspace_id=workspace.workspace_id,
                runtime_id="hermes",
                objective="Resume with the latest continuity checkpoint",
                success_checks=[],
                mode="Autopilot",
                verification_commands=["python -m pytest tests -q"],
                max_runtime_seconds=7200,
                run_until_behavior="continue_until_blocked",
            )
            session_path = root / ".agent_runs" / "session_resume"
            checkpoint_path = CheckpointStore(session_path).save(
                session_id="session_resume",
                iteration=3,
                run_state=RunState(
                    objective=mission.objective,
                    plan_steps=["Resume mission"],
                    acceptance_checks=[],
                ),
                context={"used_tokens": 120},
                doc_sources=["README.md"],
            )
            mission.state.latest_session_id = "session_resume"
            mission.state.status = "running"
            store.update_mission(mission)

            with (
                mock.patch(
                    "grant_agent.cli.mission_time_budget_window",
                    return_value={"remainingSeconds": 1800},
                ),
                mock.patch(
                    "grant_agent.cli._invoke_engine",
                    return_value=self._engine_result(root, "session_resume"),
                ) as mocked_invoke,
            ):
                exit_code, _payload = self._run_json_command(
                    cmd_mission_action,
                    root=str(root),
                    mission_id=mission.mission_id,
                    action="resume",
                )

            self.assertEqual(exit_code, 0)
            self.assertEqual(
                mocked_invoke.call_args.kwargs["resume_from"],
                "session_resume",
            )
            self.assertEqual(
                mocked_invoke.call_args.kwargs["resume_checkpoint"],
                str(checkpoint_path),
            )
            self.assertFalse(mocked_invoke.call_args.kwargs["pause_on_handoff"])

    def test_mission_budget_settings_parses_days_timer_from_objective(self) -> None:
        fixed_now = datetime(2026, 5, 7, 12, 0, tzinfo=timezone.utc)
        settings = _mission_budget_settings(
            objective="Run this Golf 40 mission for 2 days and keep going.",
            budget_hours=12,
            run_until_behavior="pause_on_failure",
            now=fixed_now,
        )
        self.assertEqual(settings["max_runtime_seconds"], 2 * 24 * 3600)
        self.assertEqual(settings["run_until_behavior"], "continue_until_blocked")
        self.assertTrue(settings["deadline_at"])

    def test_mission_loop_pauses_while_delegated_runtime_is_running(self) -> None:
        mission = argparse.Namespace(
            run_budget=argparse.Namespace(
                run_until_behavior="continue_until_blocked",
                deadline_at=None,
            )
        )
        should_continue = _mission_should_continue_after_result(
            mission,
            {
                "status": "ok",
                "autopilot_status": "paused",
                "autopilot_pause_reason": "delegated_runtime_running",
                "remaining_steps": ["wait"],
            },
        )
        self.assertFalse(should_continue)
        self.assertGreaterEqual(_mission_poll_interval_seconds(mission), 1)

    def test_mission_loop_stops_when_delegated_runtime_running_but_pause_mode(self) -> None:
        mission = argparse.Namespace(
            run_budget=argparse.Namespace(
                run_until_behavior="pause_on_failure",
                deadline_at=None,
            )
        )
        should_continue = _mission_should_continue_after_result(
            mission,
            {
                "status": "ok",
                "autopilot_status": "paused",
                "autopilot_pause_reason": "delegated_runtime_running",
                "remaining_steps": ["wait"],
            },
        )
        self.assertFalse(should_continue)
        self.assertEqual(_mission_poll_interval_seconds(mission), 0)

    def test_mission_start_launch_async_dispatches_background_resume(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            bootstrap_project(root)
            (root / "README.md").write_text("# Demo\n", encoding="utf-8")

            save_code, save_payload = self._run_json_command(
                cmd_workspace_save,
                root=str(root),
                name="Fluxio Workspace",
                path=str(root),
                default_runtime="hermes",
                user_profile="builder",
                preferred_harness="fluxio_hybrid",
                routing_strategy="profile_default",
                route_overrides_json="[]",
                auto_optimize_routing="false",
                minimax_auth_mode="none",
                commit_message_style="scoped",
                execution_target_preference="profile_default",
                workspace_id=None,
            )
            self.assertEqual(save_code, 0)
            workspace_id = save_payload["workspace"]["workspace_id"]

            runtime_status = RuntimeInstallStatus(
                runtime_id="hermes",
                label="Hermes",
                detected=True,
                doctor_summary="Hermes is ready.",
            )
            adapter = mock.Mock()
            adapter.doctor.return_value = runtime_status

            with (
                mock.patch("grant_agent.cli.runtime_adapter_map", return_value={"hermes": adapter}),
                mock.patch(
                    "grant_agent.cli.detect_default_verification_commands",
                    return_value=["python -m pytest tests -q"],
                ),
                mock.patch("grant_agent.cli.load_telegram_destination", return_value=""),
                mock.patch(
                    "grant_agent.cli._launch_async_mission_resume",
                    return_value={
                        "pid": 4242,
                        "logPath": str(root / ".agent_control" / "mission_async" / "mission.log"),
                        "command": ["python", "-m", "grant_agent.cli", "mission-action"],
                    },
                ),
                mock.patch("grant_agent.cli._run_mission_engine_cycles") as mocked_cycles,
            ):
                exit_code, payload = self._run_json_command(
                    cmd_mission_start,
                    root=str(root),
                    workspace_id=workspace_id,
                    runtime="hermes",
                    objective="Long mission should dispatch asynchronously.",
                    success_check=[],
                    mode="Autopilot",
                    budget_hours=48,
                    run_until="continue_until_blocked",
                    profile="builder",
                    escalation_destination="",
                    route_overrides_json="[]",
                    relative_stop_minutes=0,
                    code_execution=False,
                    code_execution_memory="4g",
                    code_execution_container_id="",
                    code_execution_required=False,
                    launch_async=True,
                )

            self.assertEqual(exit_code, 0)
            self.assertTrue(payload["launchedAsync"])
            self.assertEqual(payload["dispatch"]["pid"], 4242)
            self.assertEqual(payload["mission"]["state"]["status"], "running")
            mocked_cycles.assert_not_called()

    def test_launch_async_mission_resume_skips_duplicate_active_worker(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            bootstrap_project(root)
            events_path = root / ".agent_control" / "mission_events.jsonl"
            events_path.parent.mkdir(parents=True, exist_ok=True)
            events_path.write_text(
                json.dumps(
                    {
                        "mission_id": "mission_guard",
                        "kind": "mission.resume_dispatched",
                        "metadata": {
                            "pid": 6262,
                            "logPath": str(root / "mission.log"),
                            "command": [
                                "python",
                                "-m",
                                "grant_agent.cli",
                                "mission-action",
                                "--mission-id",
                                "mission_guard",
                                "--action",
                                "resume",
                            ],
                        },
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            with (
                mock.patch("grant_agent.cli._pid_exists", return_value=True),
                mock.patch(
                    "grant_agent.cli._process_command",
                    return_value=(
                        "python -m grant_agent.cli mission-action "
                        "--mission-id mission_guard --action resume"
                    ),
                ),
                mock.patch("grant_agent.cli.subprocess.Popen") as mocked_popen,
            ):
                dispatch = _launch_async_mission_resume(root, "mission_guard")

            self.assertTrue(dispatch["skipped"])
            self.assertEqual(dispatch["pid"], 6262)
            self.assertEqual(dispatch["reason"], "mission_resume_already_running")
            mocked_popen.assert_not_called()

    def test_launch_async_mission_resume_detaches_posix_child(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            bootstrap_project(root)
            store = ControlRoomStore(root)
            workspace = store.load_workspaces()[0]
            mission = store.create_mission(
                workspace_id=workspace.workspace_id,
                runtime_id="hermes",
                objective="Detach the background resume process",
                success_checks=[],
                mode="Autopilot",
                verification_commands=[],
                max_runtime_seconds=3600,
            )
            process = mock.Mock(pid=7373)

            with (
                mock.patch("grant_agent.cli.sys.platform", "linux"),
                mock.patch("grant_agent.cli._active_mission_async_dispatches", return_value=[]),
                mock.patch("grant_agent.cli._mission_storage_pressure_blocker", return_value={}),
                mock.patch("grant_agent.cli.subprocess.Popen", return_value=process) as mocked_popen,
            ):
                dispatch = _launch_async_mission_resume(root, mission.mission_id)

            self.assertEqual(dispatch["pid"], 7373)
            self.assertTrue(mocked_popen.call_args.kwargs["start_new_session"])

    def test_launch_async_mission_resume_queues_bundled_worker_job_when_selected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            bootstrap_project(root)
            store = ControlRoomStore(root)
            workspace = store.load_workspaces()[0]
            mission = store.create_mission(
                workspace_id=workspace.workspace_id,
                runtime_id="hermes",
                objective="Launch through the bundled worker",
                success_checks=[],
                mode="Autopilot",
                verification_commands=[],
                max_runtime_seconds=0,
            )

            with (
                mock.patch.dict(
                    os.environ,
                    {
                        "FLUXIO_MISSION_DISPATCH_MODE": "cluster_worker",
                        "FLUXIO_MISSION_WORKER_HOST_ID": "Sysnology",
                    },
                    clear=False,
                ),
                mock.patch("grant_agent.cli._mission_storage_pressure_blocker", return_value={}),
                mock.patch("grant_agent.cli.subprocess.Popen") as mocked_popen,
            ):
                first = _launch_async_mission_resume(root, mission.mission_id)
                duplicate = _launch_async_mission_resume(root, mission.mission_id)

            self.assertTrue(first["jobId"].startswith("job_"))
            self.assertEqual(first["queue"], "cluster_registry")
            self.assertEqual(first["worker"], "grant_agent.worker")
            self.assertEqual(first["preferredHost"], "Sysnology")
            self.assertTrue(duplicate["skipped"])
            self.assertEqual(duplicate["jobId"], first["jobId"])
            mocked_popen.assert_not_called()

            job = ClusterRegistry(root).get_job(first["jobId"])
            self.assertEqual(job["missionId"], mission.mission_id)
            self.assertEqual(job["jobKind"], "mission_resume")
            self.assertEqual(job["status"], "queued")
            self.assertEqual(job["payload"]["dispatchSource"], "composer_arrow")
            self.assertIn("mission-action", job["payload"]["command"])

    def test_windows_pid_check_rejects_localized_no_task_output(self) -> None:
        completed = subprocess.CompletedProcess(
            args=["tasklist"],
            returncode=0,
            stdout="Information : aucune tâche en service ne correspond aux critères spécifiés.\n",
            stderr="",
        )
        with (
            mock.patch("grant_agent.cli.os.name", "nt"),
            mock.patch("grant_agent.cli.subprocess.run", return_value=completed),
        ):
            self.assertFalse(_pid_exists(42944))

    def test_mission_action_resume_launch_async_dispatches_background_worker(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            bootstrap_project(root)
            (root / "README.md").write_text("# Demo\n", encoding="utf-8")
            store = ControlRoomStore(root)
            workspace = store.load_workspaces()[0]

            mission = store.create_mission(
                workspace_id=workspace.workspace_id,
                runtime_id="hermes",
                objective="Dispatch resume in background",
                success_checks=[],
                mode="Autopilot",
                verification_commands=["python -m pytest tests -q"],
                max_runtime_seconds=7200,
            )
            store.update_mission(mission)

            runtime_status = RuntimeInstallStatus(
                runtime_id="hermes",
                label="Hermes",
                detected=True,
                doctor_summary="Hermes is ready.",
            )
            adapter = mock.Mock()
            adapter.doctor.return_value = runtime_status

            with (
                mock.patch("grant_agent.cli.runtime_adapter_map", return_value={"hermes": adapter}),
                mock.patch(
                    "grant_agent.cli._launch_async_mission_resume",
                    return_value={
                        "pid": 5252,
                        "logPath": str(root / ".agent_control" / "mission_async" / "mission.log"),
                        "command": ["python", "-m", "grant_agent.cli", "mission-action"],
                    },
                ),
                mock.patch("grant_agent.cli._run_mission_engine_cycles") as mocked_cycles,
            ):
                exit_code, payload = self._run_json_command(
                    cmd_mission_action,
                    root=str(root),
                    mission_id=mission.mission_id,
                    action="resume",
                    launch_async=True,
                )

            self.assertEqual(exit_code, 0)
            self.assertEqual(payload["schema"], "fluxio.mission_action_compact_receipt.v1")
            self.assertTrue(payload["launchedAsync"])
            self.assertEqual(payload["dispatch"]["pid"], 5252)
            self.assertEqual(payload["mission"]["state"]["status"], "running")
            self.assertNotIn("snapshot", payload)
            mocked_cycles.assert_not_called()

    def test_mission_stop_preserves_terminal_session_history(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            bootstrap_project(root)
            store = ControlRoomStore(root)
            workspace = store.load_workspaces()[0]
            mission = store.create_mission(
                workspace_id=workspace.workspace_id,
                runtime_id="hermes",
                objective="Keep completed runtime history intact",
                success_checks=[],
                mode="Autopilot",
                verification_commands=[],
                max_runtime_seconds=3600,
            )
            completed = DelegatedRuntimeSession(
                delegated_id="delegate_completed",
                runtime_id="hermes",
                launch_command="hermes chat",
                mission_id=mission.mission_id,
                status="completed",
            )
            queued = DelegatedRuntimeSession(
                delegated_id="delegate_queued",
                runtime_id="hermes",
                launch_command="hermes chat",
                mission_id=mission.mission_id,
                status="queued",
            )
            mission.delegated_runtime_sessions = [completed, queued]
            store.update_mission(mission)
            stopped_queued = DelegatedRuntimeSession(
                **{**queued.__dict__, "status": "stopped"}
            )

            with (
                mock.patch("grant_agent.cli._stop_async_mission_resumes", return_value=[]),
                mock.patch.object(
                    DelegatedRuntimeSupervisor,
                    "stop_session",
                    return_value=stopped_queued,
                ) as stop_session,
                mock.patch.dict(os.environ, {"FLUXIO_MISSION_ACTION_COMPACT": "1"}),
            ):
                exit_code, payload = self._run_json_command(
                    cmd_mission_action,
                    root=str(root),
                    mission_id=mission.mission_id,
                    action="stop",
                    launch_async=False,
                    budget_hours=4,
                    operator_value_score=-1,
                    operator_outcome="",
                    operator_closeout_note="",
                )

            self.assertEqual(exit_code, 0)
            persisted = store.get_mission(mission.mission_id)
            self.assertEqual(persisted.delegated_runtime_sessions[0].status, "completed")
            self.assertEqual(persisted.delegated_runtime_sessions[1].status, "stopped")
            stop_session.assert_called_once()

    def test_one_shot_watchdog_preserves_active_ongoing_supervisor(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            bootstrap_project(root)
            write_watchdog_supervisor_state(
                root,
                {
                    "schema": "fluxio.mission_watchdog_supervisor.v1",
                    "root": str(root),
                    "processPid": 4242,
                    "status": "clear",
                    "loopMode": "ongoing",
                    "supervisorActive": True,
                    "processAlive": True,
                    "startedAt": "2026-07-01T00:00:00+00:00",
                    "lastRunAt": "2026-07-01T00:00:00+00:00",
                    "nextRunAt": "2026-07-01T00:20:00+00:00",
                    "intervalSeconds": 1200,
                    "staleMinutes": 60,
                    "runsCompleted": 7,
                    "lastProblemCount": 0,
                    "lastIssueCount": 0,
                },
            )
            args = argparse.Namespace(
                root=str(root),
                stale_minutes=60,
                no_write_report=False,
                notify_telegram=False,
                notify_clear=False,
                notification_dry_run=False,
                telegram_destination="",
                notify_ntfy=False,
                ntfy_topic="",
                interval_seconds=1200,
                advance_self_improvement=False,
                self_improvement_interval_minutes=60,
                self_improvement_max_steps=1,
            )

            with (
                mock.patch("grant_agent.cli._watchdog_loop_pid_active", return_value=True),
                mock.patch(
                    "grant_agent.cli.write_browser_dependency_preflight",
                    return_value={
                        "schema": "fluxio.browser_dependency_preflight.v1",
                        "status": "passed",
                        "browserProofAvailable": True,
                    },
                ),
            ):
                payload = _run_mission_watchdog_pass(
                    args=args,
                    root=root,
                    started_at="2026-07-01T00:05:00+00:00",
                    runs_completed=1,
                    loop_mode="one_shot",
                )

            supervisor = payload["supervisor"]
            self.assertEqual(supervisor["loopMode"], "ongoing")
            self.assertEqual(supervisor["processPid"], 4242)
            self.assertEqual(supervisor["runsCompleted"], 7)
            self.assertEqual(supervisor["oneShotProcessPid"], os.getpid())

    def test_ongoing_watchdog_pass_writes_process_alive(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            bootstrap_project(root)
            args = argparse.Namespace(
                root=str(root),
                stale_minutes=60,
                no_write_report=False,
                notify_telegram=False,
                notify_clear=False,
                notification_dry_run=False,
                telegram_destination="",
                notify_ntfy=False,
                ntfy_topic="",
                interval_seconds=1200,
                advance_self_improvement=False,
                self_improvement_interval_minutes=60,
                self_improvement_max_steps=1,
            )

            with mock.patch(
                "grant_agent.cli.write_browser_dependency_preflight",
                return_value={
                    "schema": "fluxio.browser_dependency_preflight.v1",
                    "status": "passed",
                    "browserProofAvailable": True,
                },
            ):
                payload = _run_mission_watchdog_pass(
                    args=args,
                    root=root,
                    started_at="2026-07-01T00:05:00+00:00",
                    runs_completed=1,
                    loop_mode="ongoing",
                )

            supervisor = payload["supervisor"]
            self.assertEqual(supervisor["loopMode"], "ongoing")
            self.assertEqual(supervisor["processPid"], os.getpid())
            self.assertTrue(supervisor["processAlive"])
            self.assertTrue(supervisor["supervisorActive"])


if __name__ == "__main__":
    unittest.main()

