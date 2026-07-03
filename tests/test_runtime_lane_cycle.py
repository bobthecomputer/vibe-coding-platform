from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.runtime_lane_cycle import (
    normalize_lane_routes,
    run_runtime_lane_cycle,
    runtime_lane_cycle_receipt_path,
)


class RuntimeLaneCycleTests(unittest.TestCase):
    def test_cycle_runs_three_separate_routes_and_records_receipt(self) -> None:
        calls: list[dict] = []

        def runner(payload: dict) -> dict:
            calls.append(payload)
            return {
                "status": "completed",
                "turnReceipt": {
                    "status": "completed",
                    "assistantMessage": f"{payload['role']} reply from {payload['runtimeId']}",
                },
                "route": payload["route"],
            }

        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            receipt = run_runtime_lane_cycle(
                root=root,
                objective="Prove the split runtime route can plan, execute, and verify.",
                runner=runner,
                default_runtime="hermes",
                mission_id="mission-lanes",
                cycle_id="cycle-a",
                route_overrides=[
                    {
                        "role": "planner",
                        "runtimeId": "hermes",
                        "provider": "openai-codex",
                        "model": "gpt-5.5",
                        "effort": "high",
                    },
                    {
                        "role": "executor",
                        "runtimeId": "opencode",
                        "provider": "openrouter",
                        "model": "deepseek/deepseek-v4-flash",
                        "effort": "medium",
                    },
                    {
                        "role": "verifier",
                        "runtimeId": "hermes",
                        "provider": "openai-codex",
                        "model": "gpt-5.5",
                        "effort": "high",
                    },
                ],
                app_context={"apps": [{"appId": "solantir", "status": "ready"}]},
            )

            saved = json.loads(
                runtime_lane_cycle_receipt_path(root, "cycle-a").read_text(encoding="utf-8")
            )

        self.assertEqual(receipt["status"], "passed")
        self.assertEqual(saved["schema"], "fluxio.runtime_lane_cycle.v1")
        self.assertEqual([call["role"] for call in calls], ["planner", "executor", "verifier"])
        self.assertEqual(calls[0]["runtimeId"], "hermes")
        self.assertEqual(calls[1]["runtimeId"], "opencode")
        self.assertEqual(calls[1]["provider"], "openrouter")
        self.assertEqual(calls[1]["model"], "deepseek/deepseek-v4-flash")
        self.assertIn("[planner]", calls[1]["message"])
        self.assertIn("planner reply from hermes", calls[1]["message"])
        self.assertIn("[executor]", calls[2]["message"])
        self.assertEqual(receipt["laneResults"][1]["requestedRoute"]["runtimeId"], "opencode")
        self.assertTrue(receipt["appContextAttached"])

    def test_missing_lane_reply_fails_and_stops_cycle(self) -> None:
        calls: list[dict] = []

        def runner(payload: dict) -> dict:
            calls.append(payload)
            if payload["role"] == "executor":
                return {"status": "completed", "turnReceipt": {"assistantMessage": ""}}
            return {"status": "completed", "turnReceipt": {"assistantMessage": "planner ok"}}

        with tempfile.TemporaryDirectory() as temp_dir:
            receipt = run_runtime_lane_cycle(
                root=pathlib.Path(temp_dir),
                objective="Stop when a lane returns no readable reply.",
                runner=runner,
                cycle_id="cycle-fail",
                route_overrides=[
                    {"role": "executor", "runtimeId": "opencode", "provider": "openrouter", "model": "glm-5.2"},
                ],
            )

        self.assertEqual(receipt["status"], "failed")
        self.assertEqual([call["role"] for call in calls], ["planner", "executor"])
        self.assertEqual(receipt["laneResults"][-1]["error"], "Lane returned no readable model reply.")
        self.assertEqual(receipt["missingRoles"], ["verifier"])

    def test_normalize_routes_keeps_runtime_aliases(self) -> None:
        rows = normalize_lane_routes(
            [
                {
                    "role": "executor",
                    "runtime": "open-code",
                    "provider": "openrouter",
                    "model": "z-ai/glm-5.2",
                }
            ],
            default_runtime="openclaw",
        )

        executor = next(item for item in rows if item["role"] == "executor")
        planner = next(item for item in rows if item["role"] == "planner")
        self.assertEqual(executor["runtimeId"], "opencode")
        self.assertEqual(planner["runtimeId"], "openclaw")


if __name__ == "__main__":
    unittest.main()
