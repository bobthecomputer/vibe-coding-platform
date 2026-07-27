from __future__ import annotations

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.launch_recommendation import build_launch_runtime_recommendation


class LaunchRecommendationTests(unittest.TestCase):
    def test_cursor_model_request_selects_cursor_runtime_and_provider(self) -> None:
        recommendation = build_launch_runtime_recommendation(
            objective="Use Cursor Agent with Grok 4.5 to review this route.",
            workspace_default_runtime="hermes",
        )

        self.assertEqual(recommendation["runtime"], "cursor")
        self.assertEqual(recommendation["modelProvider"], "cursor")
        self.assertEqual(recommendation["model"], "grok-4-5")


if __name__ == "__main__":
    unittest.main()
