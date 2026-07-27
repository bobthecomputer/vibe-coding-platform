from __future__ import annotations

import argparse
import io
import json
import pathlib
import sys
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.cli import cmd_route_dictation
from grant_agent.model_routing import parse_route_dictation


class ModelRoutingDictationTests(unittest.TestCase):
    def test_parse_dictated_planner_specialized_executors_and_verifier(self) -> None:
        receipt = parse_route_dictation(
            (
                "GPT-5.6 Sol for front-end high, no, X high, GLM 5.2 for, not front-end, "
                "then GPT-5.6 Sol X high for planner, GLM 5.2 for front-end executor, "
                "GPT-5.6 Sol high for back-end executor. And deepseek v4Flash for verifier"
            ),
            default_runtime="hermes",
        )

        rows = {item["role"]: item for item in receipt["routeOverrides"]}

        self.assertEqual(rows["planner"]["model"], "gpt-5.6-sol")
        self.assertEqual(rows["planner"]["effort"], "xhigh")
        self.assertEqual(rows["frontend_executor"]["provider"], "openrouter")
        self.assertEqual(rows["frontend_executor"]["model"], "z-ai/glm-5.2")
        self.assertEqual(rows["frontend_executor"]["runtimeId"], "opencode")
        self.assertEqual(rows["backend_executor"]["model"], "gpt-5.6-sol")
        self.assertEqual(rows["backend_executor"]["effort"], "high")
        self.assertEqual(rows["verifier"]["model"], "deepseek/deepseek-v4-flash")
        self.assertEqual(rows["verifier"]["runtimeId"], "opencode")
        self.assertTrue(receipt["warnings"])

    def test_route_dictation_cli_prints_parse_receipt(self) -> None:
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            exit_code = cmd_route_dictation(
                argparse.Namespace(
                    text="GPT-5.6 Sol xhigh for planner, GLM 5.2 for frontend executor",
                    default_runtime="hermes",
                    preserve_models=False,
                )
            )

        payload = json.loads(buffer.getvalue())
        self.assertEqual(exit_code, 0)
        self.assertEqual(payload["schema"], "fluxio.route_dictation.v1")
        self.assertEqual(payload["routeOverrides"][0]["role"], "planner")
        self.assertEqual(payload["routeOverrides"][1]["role"], "frontend_executor")

    def test_parse_cursor_composer_and_grok_routes(self) -> None:
        receipt = parse_route_dictation(
            (
                "Composer 2.5 fast for frontend executor, "
                "GPT-5.6 Sol high for backend executor, and Grok 4.5 high for verifier"
            ),
            default_runtime="hermes",
        )

        rows = {item["role"]: item for item in receipt["routeOverrides"]}

        self.assertEqual(rows["frontend_executor"]["provider"], "cursor")
        self.assertEqual(rows["frontend_executor"]["runtimeId"], "cursor")
        self.assertEqual(rows["frontend_executor"]["model"], "composer-2.5")
        self.assertEqual(rows["backend_executor"]["provider"], "openai-codex")
        self.assertEqual(rows["verifier"]["provider"], "cursor")
        self.assertEqual(rows["verifier"]["runtimeId"], "cursor")
        self.assertEqual(rows["verifier"]["model"], "grok-4-5")

    def test_parse_gpt_56_family_and_max_effort_without_losing_variant(self) -> None:
        receipt = parse_route_dictation(
            "GPT-5.6 Sol low for planner, GPT-5.6 Luna max for verifier",
            default_runtime="hermes",
        )

        rows = {item["role"]: item for item in receipt["routeOverrides"]}
        self.assertEqual(rows["planner"]["model"], "gpt-5.6-sol")
        self.assertEqual(rows["planner"]["effort"], "low")
        self.assertEqual(rows["verifier"]["model"], "gpt-5.6-luna")
        self.assertEqual(rows["verifier"]["effort"], "max")


if __name__ == "__main__":
    unittest.main()
