from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from grant_agent.harness_registry import (
    build_harness_catalog,
    harness_gateway_environment,
    read_harness_instruction,
    save_harness_instruction,
    save_harness_profile,
)
from grant_agent.runtimes.managed_cli import normalize_managed_cli_model


class HarnessRegistryTests(unittest.TestCase):
    def test_catalog_exposes_native_neyvia_and_seven_delegated_harnesses(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            catalog = build_harness_catalog(Path(directory))

        self.assertEqual(len(catalog["harnesses"]), 8)
        self.assertEqual(
            [item["harnessId"] for item in catalog["harnesses"]],
            [
                "neyvia-agent",
                "fluxio-hybrid",
                "codex",
                "claude-code",
                "grok-build",
                "kimi-code",
                "opencode",
                "cursor",
            ],
        )
        self.assertIn("GROK_MODELS_BASE_URL", catalog["openSurfaces"]["grok-build"]["gateway"])

    def test_instruction_editor_is_workspace_bounded_and_keeps_backup(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = save_harness_instruction(root, "CLAUDE.md", "# First")
            second = save_harness_instruction(root, "CLAUDE.md", "# Second")
            loaded = read_harness_instruction(root, "CLAUDE.md")

            self.assertTrue(first["ok"])
            self.assertTrue(Path(second["backupPath"]).exists())
            self.assertEqual(loaded["content"], "# Second\n")
            with self.assertRaises(ValueError):
                save_harness_instruction(root, "../CLAUDE.md", "escape")

    def test_profile_stores_no_secret_and_builds_claude_gateway_environment(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            profile = save_harness_profile(
                root,
                {
                    "id": "claude-lab",
                    "label": "Claude lab gateway",
                    "harnessId": "claude-code",
                    "model": "claude-sonnet-4-5",
                    "smallModel": "claude-haiku-4-5",
                    "baseUrl": "https://gateway.example/v1",
                    "credentialEnv": "ANTHROPIC_API_KEY",
                    "credentialKind": "api-key",
                    "compatibilityMode": "anthropic-gateway",
                    "secret": "must-not-persist",
                },
            )
            env = harness_gateway_environment(
                root,
                "claude-code",
                profile["id"],
                {"ANTHROPIC_API_KEY": "runtime-only-secret"},
            )
            raw = (root / ".agent_control/harness_profiles.json").read_text(encoding="utf-8")

        self.assertEqual(env["ANTHROPIC_BASE_URL"], "https://gateway.example/v1")
        self.assertEqual(env["ANTHROPIC_MODEL"], "claude-sonnet-4-5")
        self.assertEqual(env["ANTHROPIC_API_KEY"], "runtime-only-secret")
        self.assertEqual(env["FLUXIO_HARNESS_COMPAT"], "anthropic-gateway")
        self.assertNotIn("must-not-persist", raw)

    def test_claude_profile_rejects_codex_oauth_proxy_modes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            profile = save_harness_profile(
                root,
                {
                    "id": "claude-codex-proxy",
                    "harnessId": "claude-code",
                    "baseUrl": "http://127.0.0.1:8317",
                    "credentialEnv": "CLIPROXY_API_KEY",
                    "compatibilityMode": "cliproxy",
                },
            )
            with self.assertRaisesRegex(ValueError, "cannot use Codex OAuth"):
                harness_gateway_environment(
                    root,
                    "claude-code",
                    profile["id"],
                    {"CLIPROXY_API_KEY": "not-forwarded"},
                )

    def test_grok_profile_maps_openai_compatible_proxy(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            profile = save_harness_profile(
                root,
                {
                    "id": "grok-open-proxy",
                    "harnessId": "grok-build",
                    "baseUrl": "http://127.0.0.1:8317/v1",
                    "credentialEnv": "OPEN_PROXY_KEY",
                    "compatibilityMode": "openai-compatible",
                    "model": "open-router-model",
                },
            )
            env = harness_gateway_environment(
                root,
                "grok-build",
                profile["id"],
                {"OPEN_PROXY_KEY": "proxy-secret"},
            )
            raw = (root / ".agent_control/harness_profiles.json").read_text(encoding="utf-8")

        self.assertEqual(env["GROK_MODELS_BASE_URL"], "http://127.0.0.1:8317/v1")
        self.assertEqual(env["XAI_API_KEY"], "proxy-secret")
        self.assertEqual(env["OPEN_PROXY_KEY"], "proxy-secret")
        self.assertEqual(env["FLUXIO_HARNESS_MODEL"], "open-router-model")
        self.assertNotIn("proxy-secret", raw)

    def test_grok_custom_models_and_explicit_claude_gateway_aliases(self) -> None:
        self.assertEqual(
            normalize_managed_cli_model("grok-build", "research/custom-grok"),
            "research/custom-grok",
        )
        with self.assertRaises(ValueError):
            normalize_managed_cli_model("claude-code", "foreign-model")
        self.assertEqual(
            normalize_managed_cli_model("claude-code", "foreign-model", allow_custom=True),
            "foreign-model",
        )


if __name__ == "__main__":
    unittest.main()
