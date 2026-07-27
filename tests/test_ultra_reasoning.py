from __future__ import annotations

import pathlib
import sys
import unittest
from types import SimpleNamespace
from unittest import mock


sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent import cli as cli_module
from grant_agent.fluxio_harness import normalize_route_overrides
from grant_agent.mission_control import (
    apply_agent_reasoning_effort_to_launch,
    normalize_agent_reasoning_effort,
)
from grant_agent.models import ExecutionScope, Mission, MissionRunBudget
from grant_agent.runtimes.base import build_mission_resume_objective
from grant_agent.ultra_reasoning import (
    ULTRA_REASONING_SCHEMA,
    ULTRA_SUCCESS_CHECK,
    build_ultra_launch_profile,
    ultra_runtime_settings,
)


class UltraReasoningTests(unittest.TestCase):
    def test_narrow_change_selects_direct_verified_topology(self) -> None:
        profile = build_ultra_launch_profile(
            objective="Fix the typo in the settings label.",
            success_checks=["The label renders correctly."],
            route_overrides=[],
            budget_hours=4,
        )

        diagnostic = profile["diagnostic"]
        self.assertEqual(diagnostic["selectedTopology"], "direct_verified")
        self.assertFalse(diagnostic["candidateSearchEligible"])
        self.assertEqual(profile["executionTargetPreference"], "isolated_worktree")
        self.assertEqual(profile["parallelAgents"], 1)

    def test_uncertain_cross_surface_task_is_candidate_eligible_but_not_simulated(self) -> None:
        profile = build_ultra_launch_profile(
            objective=(
                "Research and compare the best architecture for authentication session runtime "
                "state across the frontend, backend API, database, and deployment worker."
            ),
            success_checks=["Integration tests pass.", "Browser smoke test passes."],
            route_overrides=[],
            budget_hours=8,
        )

        orchestration = profile["missionContract"]["orchestration"]
        self.assertTrue(orchestration["candidateSearch"]["eligible"])
        self.assertFalse(orchestration["candidateSearch"]["enabled"])
        self.assertFalse(orchestration["capabilities"]["independentCandidateTournament"])

    def test_ultra_defaults_to_sol_low_and_luna_xhigh(self) -> None:
        profile = build_ultra_launch_profile(
            objective="Implement and verify reconnect support.",
            success_checks=["Reconnect integration test passes."],
            route_overrides=[
                {"role": "summarizer", "provider": "openai-codex", "model": "gpt-5.6-sol"},
            ],
            budget_hours=4,
        )

        routes = profile["routeOverrides"]
        by_role = {item["role"]: item for item in routes}
        self.assertEqual(by_role["planner"]["model"], "gpt-5.6-sol")
        self.assertEqual(by_role["planner"]["effort"], "low")
        self.assertEqual(by_role["executor"]["model"], "gpt-5.6-sol")
        self.assertEqual(by_role["executor"]["effort"], "low")
        self.assertEqual(by_role["verifier"]["model"], "gpt-5.6-luna")
        self.assertEqual(by_role["verifier"]["effort"], "xhigh")
        self.assertIn("summarizer", by_role)
        self.assertNotIn("terra", " ".join(str(item).lower() for item in routes))

    def test_ultra_worker_effort_is_configurable_and_capability_adapted(self) -> None:
        profile = build_ultra_launch_profile(
            objective="Implement and verify reconnect support.",
            success_checks=["Reconnect integration test passes."],
            route_overrides=[],
            budget_hours=4,
            ultra_config={"workerEffort": "high"},
        )

        routes = {item["role"]: item for item in profile["routeOverrides"]}
        self.assertEqual(routes["planner"]["requestedEffort"], "high")
        self.assertEqual(routes["planner"]["effort"], "high")
        self.assertEqual(routes["executor"]["effort"], "high")
        self.assertEqual(routes["verifier"]["effort"], "high")
        resolutions = profile["missionContract"]["orchestration"]["workerPolicy"]["effortResolutions"]
        self.assertTrue(all(item["strategy"] == "exact" for item in resolutions))

    def test_ultra_replaces_explicit_terra_delegated_routes(self) -> None:
        profile = build_ultra_launch_profile(
            objective="Investigate and verify a runtime repair.",
            success_checks=["Tests pass."],
            route_overrides=[
                {
                    "role": "executor",
                    "provider": "openai-codex",
                    "model": "gpt-5.6-terra",
                    "effort": "max",
                }
            ],
            budget_hours=4,
        )

        routes = {item["role"]: item for item in profile["routeOverrides"]}
        self.assertEqual(routes["executor"]["model"], "gpt-5.6-sol")
        self.assertEqual(routes["executor"]["effort"], "low")
        resolutions = {
            item["role"]: item
            for item in profile["missionContract"]["orchestration"]["workerPolicy"]["effortResolutions"]
        }
        self.assertEqual(
            resolutions["executor"]["operatorPolicy"],
            "terra_excluded_from_delegated_ultra_workers",
        )
        self.assertEqual(resolutions["executor"]["requestedModel"], "gpt-5.6-terra")

    def test_ultra_supports_models_without_reasoning_effort(self) -> None:
        profile = build_ultra_launch_profile(
            objective="Review a provider-independent implementation.",
            success_checks=["Tests pass."],
            route_overrides=[
                {"role": "executor", "provider": "minimax", "model": "MiniMax-M3", "effort": "high"},
                {"role": "planner", "provider": "example", "model": "custom-model", "effort": "max"},
            ],
            budget_hours=4,
        )

        routes = {item["role"]: item for item in profile["routeOverrides"]}
        self.assertEqual(routes["executor"]["requestedEffort"], "high")
        self.assertEqual(routes["executor"]["effort"], "default")
        self.assertEqual(routes["planner"]["requestedEffort"], "max")
        self.assertEqual(routes["planner"]["effort"], "default")
        resolutions = {
            item["role"]: item
            for item in profile["missionContract"]["orchestration"]["workerPolicy"]["effortResolutions"]
        }
        self.assertEqual(resolutions["executor"]["strategy"], "omitted_unsupported")
        self.assertEqual(resolutions["planner"]["strategy"], "omitted_unknown")

    def test_ultra_clamps_max_when_model_stops_at_xhigh(self) -> None:
        profile = build_ultra_launch_profile(
            objective="Verify a GPT-5.4 route.",
            success_checks=["Tests pass."],
            route_overrides=[
                {"role": "verifier", "provider": "openai-codex", "model": "gpt-5.4", "effort": "max"},
            ],
            budget_hours=4,
        )
        verifier = next(item for item in profile["routeOverrides"] if item["role"] == "verifier")
        self.assertEqual(verifier["requestedEffort"], "max")
        self.assertEqual(verifier["effort"], "xhigh")

    def test_reasoning_effort_compiles_the_ultra_contract(self) -> None:
        launch = apply_agent_reasoning_effort_to_launch(
            reasoning_effort="ultra-reasoning",
            objective="Implement live preview reconnect support.",
            success_checks=["Reconnect test passes."],
            route_overrides=[],
            mode="Autopilot",
            budget_hours=2,
        )

        self.assertEqual(launch["reasoningEffort"], "ultra")
        self.assertEqual(launch["mode"], "Deep Run")
        self.assertEqual(launch["budgetHours"], 4.0)
        self.assertEqual(launch["missionContract"]["schema"], ULTRA_REASONING_SCHEMA)
        self.assertIn(ULTRA_SUCCESS_CHECK, launch["successChecks"])
        self.assertEqual(launch["executionTargetPreference"], "isolated_worktree")

    def test_runtime_prompt_contains_ultra_boundaries(self) -> None:
        launch = apply_agent_reasoning_effort_to_launch(
            reasoning_effort="ultra",
            objective="Implement reconnect support.",
            success_checks=["Tests pass."],
            route_overrides=[],
            mode="Autopilot",
            budget_hours=4,
        )
        mission = Mission(
            mission_id="mission_ultra_prompt",
            workspace_id="workspace_test",
            runtime_id="hermes",
            objective=launch["objective"],
            success_checks=launch["successChecks"],
            mission_contract=launch["missionContract"],
        )

        prompt = build_mission_resume_objective(mission)

        self.assertIn("Orchestration profile: Ultra", prompt)
        self.assertIn("planner gpt-5.6-sol low", prompt)
        self.assertIn("verifier gpt-5.6-luna xhigh", prompt)
        self.assertIn("fail closed", prompt)

    def test_runtime_settings_reject_non_ultra_contracts(self) -> None:
        self.assertFalse(ultra_runtime_settings({})["enabled"])
        self.assertFalse(
            ultra_runtime_settings({"schema": "fluxio.mission.other.v1"})["enabled"]
        )

    def test_reasoning_effort_normalization_keeps_ultra_out_of_turn_modes(self) -> None:
        self.assertEqual(normalize_agent_reasoning_effort("Ultra"), "ultra")
        self.assertEqual(normalize_agent_reasoning_effort("ultra_reasoning"), "ultra")
        self.assertEqual(normalize_agent_reasoning_effort("X High"), "xhigh")

    def test_product_ultra_is_never_emitted_as_provider_wire_effort(self) -> None:
        routes = normalize_route_overrides(
            [
                {
                    "role": "executor",
                    "provider": "openai-codex",
                    "model": "gpt-5.6-sol",
                    "effort": "ultra",
                }
            ]
        )

        self.assertEqual(routes[0]["effort"], "xhigh")

    def test_engine_cycle_blocks_before_invoke_when_isolation_is_unavailable(self) -> None:
        launch = apply_agent_reasoning_effort_to_launch(
            reasoning_effort="ultra",
            objective="Implement reconnect support.",
            success_checks=["Tests pass."],
            route_overrides=[],
            mode="Autopilot",
            budget_hours=4,
        )
        mission = Mission(
            mission_id="mission_ultra_blocked",
            workspace_id="workspace_test",
            runtime_id="hermes",
            objective=launch["objective"],
            success_checks=launch["successChecks"],
            mission_contract=launch["missionContract"],
            run_budget=MissionRunBudget(mode="Deep Run", max_runtime_seconds=3600),
        )

        class FakeStore:
            def __init__(self, value: Mission) -> None:
                self.value = value
                self.events = []

            def get_mission(self, mission_id: str) -> Mission:
                return self.value

            def update_mission(self, value: Mission) -> None:
                self.value = value

            def append_event(self, value: object) -> None:
                self.events.append(value)

        store = FakeStore(mission)
        workspace = SimpleNamespace(root_path=".", user_profile="builder")
        unavailable = ExecutionScope(
            requested="isolated",
            strategy="direct",
            execution_root=".",
            workspace_root=".",
            isolated=False,
            status="fallback",
            detail="Git isolation is unavailable.",
        )

        with (
            mock.patch.object(cli_module, "prepare_execution_scope", return_value=unavailable),
            mock.patch.object(cli_module, "sync_mission_state_snapshot", return_value={}),
            mock.patch.object(cli_module, "_invoke_engine") as invoke_engine,
        ):
            result = cli_module._run_mission_engine_cycles(
                store=store,
                mission=mission,
                workspace=workspace,
                project_profile="Ultra test",
            )

        invoke_engine.assert_not_called()
        self.assertEqual(result["result"]["status"], "blocked")
        self.assertEqual(store.value.state.stop_reason, "ultra_isolation_unavailable")
        self.assertEqual(store.value.execution_scope.status, "blocked")


if __name__ == "__main__":
    unittest.main()
