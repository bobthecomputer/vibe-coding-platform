from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.model_catalog import MODEL_CATALOG_SCHEMA, build_model_catalog


class ModelCatalogTests(unittest.TestCase):
    def test_bootstrap_exposes_new_codex_models_and_model_specific_efforts(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            with mock.patch.dict("os.environ", {"CODEX_HOME": str(root / "missing")}, clear=False), mock.patch(
                "grant_agent.model_catalog.Path.home", return_value=root / "home"
            ):
                catalog = build_model_catalog(root)

        models = {item["id"]: item for item in catalog["selectableModels"]}
        self.assertEqual(catalog["schema"], MODEL_CATALOG_SCHEMA)
        self.assertIn("gpt-5.6-sol", models)
        self.assertIn("gpt-5.6-terra", models)
        self.assertIn("gpt-5.6-luna", models)
        self.assertIn("ultra", models["gpt-5.6-sol"]["reasoningEfforts"])
        self.assertNotIn("ultra", models["gpt-5.6-luna"]["reasoningEfforts"])

    def test_detected_cache_adds_models_and_hides_deprecated_5_3(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            codex_home = root / "codex"
            codex_home.mkdir()
            (codex_home / "models_cache.json").write_text(
                json.dumps(
                    {
                        "fetched_at": "2026-07-10T09:00:03Z",
                        "client_version": "0.144.0",
                        "models": [
                            {
                                "slug": "gpt-5.7-future",
                                "display_name": "GPT-5.7 Future",
                                "visibility": "list",
                                "supported_reasoning_levels": [{"effort": "high"}],
                            },
                            {
                                "slug": "gpt-5.3-codex-spark",
                                "display_name": "GPT-5.3 Codex Spark",
                                "visibility": "list",
                            },
                            {
                                "slug": "gpt-5.8-api-disabled",
                                "display_name": "GPT-5.8 API Disabled",
                                "visibility": "list",
                                "supported_in_api": False,
                            },
                            {
                                "slug": "gpt-5.6-sol",
                                "visibility": "list",
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )
            with mock.patch.dict("os.environ", {"CODEX_HOME": str(codex_home)}, clear=False), mock.patch(
                "grant_agent.model_catalog.Path.home", return_value=root / "home"
            ):
                catalog = build_model_catalog(root)

        selectable_ids = {item["id"] for item in catalog["selectableModels"]}
        deprecated_ids = {item["id"] for item in catalog["deprecatedModels"]}
        self.assertIn("gpt-5.7-future", selectable_ids)
        self.assertNotIn("gpt-5.3-codex-spark", selectable_ids)
        self.assertNotIn("gpt-5.8-api-disabled", selectable_ids)
        self.assertIn("gpt-5.3-codex-spark", deprecated_ids)
        sol = next(item for item in catalog["models"] if item["id"] == "gpt-5.6-sol")
        self.assertEqual(sol["label"], "GPT-5.6 Sol")
        self.assertIn("max", sol["reasoningEfforts"])
        self.assertIn("ultra", sol["reasoningEfforts"])
        self.assertEqual(catalog["sources"][0]["clientVersion"], "0.144.0")
