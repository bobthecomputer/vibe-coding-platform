from __future__ import annotations

import pathlib
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.runtimes.base import runtime_subprocess_env
from grant_agent.runtimes.codex import CodexRuntimeAdapter
from grant_agent.runtimes.cursor import CursorRuntimeAdapter
from grant_agent.runtimes.hermes import HermesRuntimeAdapter
from grant_agent.runtimes.openclaw import OpenClawRuntimeAdapter
from grant_agent.runtimes.opencode import OpenCodeRuntimeAdapter
from grant_agent.runtimes.neyvia import NeyviaRuntimeAdapter


class RuntimeAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.openclaw_latest_patcher = mock.patch(
            "grant_agent.runtimes.openclaw.latest_openclaw_release",
            return_value={
                "version": "2026.4.14",
                "sourceUrl": "https://www.npmjs.com/package/openclaw",
            },
        )
        self.hermes_latest_patcher = mock.patch(
            "grant_agent.runtimes.hermes.latest_hermes_release",
            return_value={
                "version": "v0.9.0",
                "sourceUrl": "https://github.com/NousResearch/hermes-agent/blob/main/RELEASE_v0.9.0.md",
            },
        )
        self.opencode_latest_patcher = mock.patch(
            "grant_agent.runtimes.opencode.latest_opencode_release",
            return_value={
                "version": "0.2.0",
                "sourceUrl": "https://www.npmjs.com/package/opencode-ai",
            },
        )
        self.openclaw_latest_patcher.start()
        self.hermes_latest_patcher.start()
        self.opencode_latest_patcher.start()

    def tearDown(self) -> None:
        self.opencode_latest_patcher.stop()
        self.hermes_latest_patcher.stop()
        self.openclaw_latest_patcher.stop()
        super().tearDown()

    @mock.patch("grant_agent.runtimes.openclaw.subprocess.run")
    @mock.patch("grant_agent.runtimes.openclaw.shutil.which")
    def test_openclaw_adapter_detects_runtime(
        self, which_mock: mock.Mock, run_mock: mock.Mock
    ) -> None:
        which_mock.return_value = "openclaw"
        run_mock.return_value = mock.Mock(stdout="2026.2.15\n", stderr="")

        adapter = OpenClawRuntimeAdapter()
        with tempfile.TemporaryDirectory() as temp_dir:
            status = adapter.doctor(pathlib.Path(temp_dir))

        self.assertTrue(status.detected)
        self.assertEqual(status.version, "2026.2.15")
        self.assertEqual(status.latest_version, "2026.4.14")
        self.assertTrue(status.update_available)
        self.assertGreaterEqual(len(status.capabilities), 1)

    def test_runtime_env_uses_managed_home_when_system_home_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            runtime_bin = root / "runtime" / "bin"
            runtime_bin.mkdir(parents=True)
            (runtime_bin / ("opencode.cmd" if sys.platform == "win32" else "opencode")).write_text(
                "",
                encoding="utf-8",
            )
            missing_home = root / "missing-home"

            with mock.patch.dict(os.environ, {"HOME": str(missing_home)}, clear=False):
                env = runtime_subprocess_env(root)

            runtime_home = root / "runtime" / "home"
            self.assertEqual(pathlib.Path(env["HOME"]), runtime_home)
            self.assertEqual(pathlib.Path(env["XDG_DATA_HOME"]), runtime_home / ".local" / "share")
            self.assertEqual(pathlib.Path(env["XDG_CONFIG_HOME"]), runtime_home / ".config")
            self.assertEqual(pathlib.Path(env["XDG_CACHE_HOME"]), runtime_home / ".cache")
            self.assertTrue((runtime_home / ".local" / "share").exists())

    def test_runtime_env_prefers_managed_home_when_it_contains_runtime_auth(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            runtime_bin = root / "runtime" / "bin"
            runtime_home = root / "runtime" / "home"
            user_home = root / "real-user-home"
            runtime_bin.mkdir(parents=True)
            user_home.mkdir()
            hermes_home = runtime_home / ".hermes"
            hermes_home.mkdir(parents=True)
            (runtime_bin / ("hermes.cmd" if sys.platform == "win32" else "hermes")).write_text(
                "",
                encoding="utf-8",
            )
            (hermes_home / "auth.json").write_text(
                '{"providers":{"minimax-oauth":{}}}',
                encoding="utf-8",
            )

            with mock.patch.dict(os.environ, {"HOME": str(user_home)}, clear=False):
                env = runtime_subprocess_env(root)

            self.assertEqual(pathlib.Path(env["HOME"]), runtime_home)
            self.assertEqual(pathlib.Path(env["HERMES_HOME"]), hermes_home)
            self.assertEqual(pathlib.Path(env["FLUXIO_RUNTIME_HOME"]), runtime_home)
            self.assertEqual(pathlib.Path(env["SYNTELOS_RUNTIME_HOME"]), runtime_home)

    def test_runtime_env_parses_shell_export_provider_keys(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            runtime_bin = root / "runtime" / "bin"
            runtime_home = root / "runtime" / "home"
            runtime_bin.mkdir(parents=True)
            runtime_home.mkdir(parents=True)
            (runtime_bin / ("hermes.cmd" if sys.platform == "win32" else "hermes")).write_text(
                "",
                encoding="utf-8",
            )
            (runtime_home / ".fluxio_provider_env").write_text(
                "export OPENCODE_API_KEY=test-key\n",
                encoding="utf-8",
            )

            env = runtime_subprocess_env(root)

            self.assertEqual(env["OPENCODE_API_KEY"], "test-key")
            self.assertNotIn("export OPENCODE_API_KEY", env)

    @mock.patch("grant_agent.runtimes.opencode.subprocess.run")
    @mock.patch("grant_agent.runtimes.opencode.runtime_which")
    def test_opencode_adapter_reports_stale_native_runtime(
        self, which_mock: mock.Mock, run_mock: mock.Mock
    ) -> None:
        which_mock.return_value = "opencode"
        run_mock.return_value = mock.Mock(stdout="opencode 0.1.0\n", stderr="")

        adapter = OpenCodeRuntimeAdapter()
        with tempfile.TemporaryDirectory() as temp_dir:
            status = adapter.doctor(pathlib.Path(temp_dir))

        self.assertTrue(status.detected)
        self.assertEqual(status.version, "0.1.0")
        self.assertEqual(status.latest_version, "0.2.0")
        self.assertTrue(status.update_available)
        self.assertEqual(status.update_command, "npm install -g opencode-ai@latest")
        self.assertIn("latest npm release", status.doctor_summary)

    @mock.patch("grant_agent.runtimes.hermes.shutil.which")
    def test_hermes_adapter_reports_missing_runtime(self, which_mock: mock.Mock) -> None:
        which_mock.return_value = None

        adapter = HermesRuntimeAdapter()
        with tempfile.TemporaryDirectory() as temp_dir:
            status = adapter.doctor(pathlib.Path(temp_dir))

        self.assertFalse(status.detected)
        self.assertIn("Install Hermes", status.doctor_summary)

    @mock.patch("grant_agent.runtimes.hermes.subprocess.run")
    @mock.patch("grant_agent.runtimes.hermes.shutil.which")
    @mock.patch("grant_agent.runtimes.hermes.os.name", "nt")
    def test_hermes_adapter_detects_runtime_inside_wsl(
        self,
        which_mock: mock.Mock,
        run_mock: mock.Mock,
    ) -> None:
        def _which(name: str) -> str | None:
            if name == "wsl":
                return "C:/Windows/System32/wsl.exe"
            return None

        which_mock.side_effect = _which
        run_mock.return_value = mock.Mock(
            returncode=0,
            stdout="Hermes Agent v0.4.0\n",
            stderr="",
        )

        adapter = HermesRuntimeAdapter()
        with tempfile.TemporaryDirectory() as temp_dir:
            status = adapter.doctor(pathlib.Path(temp_dir))

        self.assertTrue(status.detected)
        self.assertEqual(status.command, "wsl:hermes")
        self.assertTrue(status.update_available)
        self.assertIn("latest upstream release", status.doctor_summary)

    @mock.patch("grant_agent.runtimes.hermes.subprocess.run")
    @mock.patch("grant_agent.runtimes.hermes.shutil.which")
    def test_hermes_adapter_prefers_release_version_over_stale_commit_warning(
        self,
        which_mock: mock.Mock,
        run_mock: mock.Mock,
    ) -> None:
        which_mock.return_value = "hermes"
        run_mock.return_value = mock.Mock(
            stdout="Hermes Agent v0.9.0 (2026.4.13)\nUpdate available: 1563 commits behind\n",
            stderr="",
        )

        adapter = HermesRuntimeAdapter()
        with tempfile.TemporaryDirectory() as temp_dir:
            status = adapter.doctor(pathlib.Path(temp_dir))

        self.assertEqual(status.version, "v0.9.0")
        self.assertFalse(status.update_available)

    def test_cursor_adapter_registered_in_adapter_map(self) -> None:
        from grant_agent.runtimes import runtime_adapter_map

        adapters = runtime_adapter_map()
        self.assertIn("cursor", adapters)
        self.assertEqual(adapters["cursor"].label, "Cursor CLI")

    def test_codex_and_own_are_registered_as_spawnable_runtimes(self) -> None:
        from grant_agent.runtimes import runtime_adapter_map

        adapters = runtime_adapter_map()
        self.assertIsInstance(adapters["codex"], CodexRuntimeAdapter)
        self.assertIsInstance(adapters["neyvia-agent"], NeyviaRuntimeAdapter)

    @mock.patch("grant_agent.runtimes.codex.runtime_which", return_value="codex")
    def test_codex_launch_uses_official_jsonl_exec_bridge(
        self,
        _which_mock: mock.Mock,
    ) -> None:
        adapter = CodexRuntimeAdapter()
        mission = mock.Mock(
            mission_id="mission_codex_spawn",
            objective="Inspect the workspace and report readiness.",
            route_configs=[
                {
                    "role": "executor",
                    "provider": "openai-codex",
                    "model": "gpt-5.6-sol",
                    "effort": "high",
                }
            ],
        )
        workspace = mock.Mock(root_path=r"C:\repo")

        launch = adapter.start_mission(mission, workspace)

        command = str(launch["launch_command"])
        self.assertIn("grant_agent.external_cli_bridge", command)
        self.assertIn("--runtime codex", command)
        self.assertIn("--model gpt-5.6-sol", command)
        self.assertEqual(launch["route_contract"]["transport"], "codex-exec-jsonl")

    @mock.patch("grant_agent.runtimes.neyvia.runtime_which", return_value="neyvia-agent")
    def test_own_launch_uses_native_agent_receipt(
        self,
        _which_mock: mock.Mock,
    ) -> None:
        adapter = NeyviaRuntimeAdapter()
        mission = mock.Mock(
            mission_id="mission_own_spawn",
            objective="Inspect the workspace with progressive tools.",
            route_configs=[
                {
                    "role": "executor",
                    "provider": "responses-compatible",
                    "model": "gpt-5.6-sol",
                    "effort": "high",
                }
            ],
        )
        workspace = mock.Mock(root_path=r"C:\repo")

        launch = adapter.start_mission(mission, workspace)

        command = str(launch["launch_command"])
        self.assertIn("neyvia-agent", command)
        self.assertIn("--session-id mission_own_spawn", command)
        self.assertIn("--max-turns 12", command)
        self.assertIn("--json", command)
        self.assertEqual(launch["runtime_id"], "neyvia-agent")

    @mock.patch.object(CursorRuntimeAdapter, "_wsl_cursor_version", return_value=None)
    @mock.patch("grant_agent.runtimes.cursor.runtime_which", return_value=None)
    def test_cursor_adapter_reports_missing_cli(
        self, which_mock: mock.Mock, wsl_mock: mock.Mock
    ) -> None:
        adapter = CursorRuntimeAdapter()
        workspace_root = pathlib.Path(tempfile.gettempdir())
        status = adapter.detect(workspace_root)
        self.assertFalse(status.detected)
        self.assertIn("cursor-agent", (status.install_hint or ""))
        which_mock.assert_called_once_with("cursor-agent", workspace_root)

    @mock.patch("grant_agent.runtimes.cursor.runtime_which", return_value="cursor-agent")
    def test_cursor_launch_uses_print_mode_and_route_model(self, which_mock: mock.Mock) -> None:
        adapter = CursorRuntimeAdapter()
        mission = mock.Mock(
            mission_id="mission_cursor12",
            objective="Upgrade the operator dashboard",
            route_configs=[
                {
                    "role": "executor",
                    "provider": "cursor",
                    "model": "gpt-5.5",
                    "effort": "high",
                }
            ],
        )
        workspace = mock.Mock(root_path="C:\repo")

        launch = adapter.start_mission(mission, workspace)

        command = str(launch["launch_command"])
        self.assertIn("--print", command)
        self.assertIn("--output-format text", command)
        self.assertIn("--model gpt-5.5", command)
        self.assertIn("operator dashboard", command)
        self.assertEqual(launch["runtime_id"], "cursor")
        self.assertEqual(launch["route_contract"]["provider"], "cursor")

    def test_openclaw_launch_uses_session_id_and_json_output(self) -> None:
        adapter = OpenClawRuntimeAdapter()
        mission = mock.Mock(
            mission_id="mission_abcd1234",
            objective='Fix "quote" handling',
            route_configs=[
                {
                    "role": "executor",
                    "provider": "openai",
                    "model": "gpt-5.4-mini",
                    "effort": "medium",
                }
            ],
        )
        workspace = mock.Mock(root_path=r"C:\repo")

        launch = adapter.start_mission(mission, workspace)

        command = str(launch["launch_command"])
        self.assertIn("agents add", command)
        self.assertIn("--agent fluxio_mission_abcd1234_", command)
        self.assertIn("--model openai/gpt-5.4-mini", command)
        self.assertIn("--session-id fluxio_mission_abcd1234", command)
        self.assertIn("--thinking medium", command)
        self.assertIn("--json", command)
        self.assertIn("Fix", command)
        self.assertIn("quote", command)
        self.assertIn("handling", command)
        self.assertEqual(
            launch["route_contract"]["canonical_model_id"],
            "openai/gpt-5.4-mini",
        )

    def test_openclaw_routes_codex_auth_through_native_app_server_provider(self) -> None:
        adapter = OpenClawRuntimeAdapter()
        mission = mock.Mock(
            mission_id="mission_codex1234",
            objective="Continue with Codex auth",
            route_configs=[
                {
                    "role": "executor",
                    "provider": "openai-codex",
                    "model": "gpt-5.5",
                    "effort": "high",
                }
            ],
        )
        workspace = mock.Mock(root_path=r"C:\repo")

        launch = adapter.start_mission(mission, workspace)

        command = str(launch["launch_command"])
        self.assertIn("--model codex/gpt-5.5", command)
        self.assertNotIn("openai-codex/gpt-5.5", command)
        self.assertEqual(launch["route_contract"]["provider"], "codex")
        self.assertEqual(launch["route_contract"]["canonical_model_id"], "codex/gpt-5.5")

    def test_openclaw_launch_can_use_local_agent_mode_for_web_backend_env_auth(self) -> None:
        adapter = OpenClawRuntimeAdapter()
        mission = mock.Mock(
            mission_id="mission_local1234",
            objective="Use web backend provider env for OpenClaw",
            route_configs=[
                {
                    "role": "executor",
                    "provider": "openai",
                    "model": "gpt-5.4-mini",
                    "effort": "low",
                }
            ],
        )
        workspace = mock.Mock(root_path=r"C:\repo")

        with mock.patch.dict("os.environ", {"SYNTELOS_OPENCLAW_AGENT_MODE": "local"}):
            launch = adapter.start_mission(mission, workspace)

        self.assertIn("--local", str(launch["launch_command"]))

    def test_hermes_launch_uses_wsl_bash_lc_when_hermes_only_in_wsl(self) -> None:
        adapter = HermesRuntimeAdapter()
        mission = mock.Mock(
            mission_id="mission_abcd1234",
            objective="Run from WSL",
            route_configs=[
                {
                    "role": "executor",
                    "provider": "openai",
                    "model": "gpt-5.4",
                    "effort": "high",
                }
            ],
        )
        workspace = mock.Mock(root_path=r"C:\repo")

        with mock.patch("grant_agent.runtimes.hermes.shutil.which", return_value=None):
            with mock.patch.object(adapter, "_wsl_hermes_available", return_value=True):
                launch = adapter.start_mission(mission, workspace)

        command = str(launch["launch_command"])
        self.assertTrue(command.startswith("wsl bash -lc "))
        self.assertIn("hermes chat", command)
        self.assertIn("--provider openai-codex", command)
        self.assertIn("--model gpt-5.4", command)
        self.assertEqual(launch["route_contract"]["provider"], "openai-codex")

    @mock.patch("grant_agent.runtimes.hermes._runtime_which", return_value="hermes")
    def test_hermes_provider_only_route_uses_compatible_codex_model(
        self, which_mock: mock.Mock
    ) -> None:
        adapter = HermesRuntimeAdapter()
        mission = mock.Mock(
            mission_id="mission_provider_only",
            objective="Prove Hermes readiness",
            route_configs=[
                {
                    "role": "executor",
                    "provider": "openai-codex",
                    "model": "",
                    "effort": "low",
                }
            ],
        )
        workspace = mock.Mock(root_path="/workspace")

        launch = adapter.start_mission(mission, workspace)

        self.assertEqual(launch["route_contract"]["model"], "gpt-5.6-sol")
        self.assertIn("--model gpt-5.6-sol", str(launch["launch_command"]))
        self.assertIn("--provider openai-codex", str(launch["launch_command"]))

    def test_openclaw_launch_uses_planner_route_during_plan_phase(self) -> None:
        adapter = OpenClawRuntimeAdapter()
        mission = mock.Mock(
            mission_id="mission_plan1234",
            objective="Plan the migration",
            route_configs=[
                {
                    "role": "planner",
                    "provider": "openai",
                    "model": "gpt-5.4",
                    "effort": "high",
                },
                {
                    "role": "executor",
                    "provider": "openai",
                    "model": "gpt-5.4-mini",
                    "effort": "medium",
                },
            ],
            state=SimpleNamespace(current_cycle_phase="plan", status="running"),
        )
        workspace = mock.Mock(root_path=r"C:\repo")

        launch = adapter.start_mission(mission, workspace)

        self.assertEqual(launch["route_contract"]["role"], "planner")
        self.assertEqual(launch["route_contract"]["phase"], "plan")
        self.assertEqual(
            launch["route_contract"]["canonical_model_id"],
            "openai/gpt-5.4",
        )

    def test_hermes_launch_uses_verifier_route_during_verify_phase(self) -> None:
        adapter = HermesRuntimeAdapter()
        mission = mock.Mock(
            mission_id="mission_verify1234",
            objective="Verify the patch",
            route_configs=[
                {
                    "role": "planner",
                    "provider": "openai",
                    "model": "gpt-5.4",
                    "effort": "high",
                },
                {
                    "role": "executor",
                    "provider": "openai",
                    "model": "gpt-5.4-mini",
                    "effort": "medium",
                },
                {
                    "role": "verifier",
                    "provider": "openai",
                    "model": "gpt-5.4",
                    "effort": "high",
                },
            ],
            state=SimpleNamespace(current_cycle_phase="verify", status="running"),
        )
        workspace = mock.Mock(root_path=r"C:\repo")

        with mock.patch("grant_agent.runtimes.hermes.shutil.which", return_value="hermes"):
            launch = adapter.start_mission(mission, workspace)

        self.assertEqual(launch["route_contract"]["role"], "verifier")
        self.assertEqual(launch["route_contract"]["phase"], "verify")
        self.assertIn("--model gpt-5.4", str(launch["launch_command"]))

    def test_opencode_go_routes_use_current_go_model_ids(self) -> None:
        opencode = OpenCodeRuntimeAdapter()
        hermes = HermesRuntimeAdapter()
        openclaw = OpenClawRuntimeAdapter()
        mission = mock.Mock(
            mission_id="mission_go1234",
            objective="Use OpenCode Go MiniMax M3",
            route_configs=[
                {
                    "role": "executor",
                    "provider": "opencode-go",
                    "model": "opencode-go/minimax-m3",
                    "effort": "high",
                }
            ],
        )
        workspace = mock.Mock(root_path=r"C:\repo")

        opencode_launch = opencode.start_mission(mission, workspace)
        hermes_contract = hermes._route_contract(mission)
        openclaw_launch = openclaw.start_mission(mission, workspace)

        self.assertIn("--model opencode-go/minimax-m3", str(opencode_launch["launch_command"]))
        self.assertEqual(opencode_launch["route_contract"]["canonical_model_id"], "opencode-go/minimax-m3")
        self.assertEqual(hermes_contract["provider"], "opencode-go")
        self.assertEqual(hermes_contract["model"], "minimax-m3")
        self.assertEqual(openclaw_launch["route_contract"]["canonical_model_id"], "opencode-go/minimax-m3")

    def test_opencode_go_legacy_openrouter_aliases_normalize_to_go_ids(self) -> None:
        opencode = OpenCodeRuntimeAdapter()
        hermes = HermesRuntimeAdapter()
        openclaw = OpenClawRuntimeAdapter()
        mission = mock.Mock(
            mission_id="mission_goalias1234",
            objective="Use legacy GLM alias through OpenCode Go",
            route_configs=[
                {
                    "role": "executor",
                    "provider": "opencode-go",
                    "model": "openrouter/z-ai/glm-5.2",
                    "effort": "high",
                }
            ],
        )

        self.assertEqual(opencode._route_contract(mission)["canonical_model_id"], "opencode-go/glm-5.2")
        self.assertEqual(hermes._route_contract(mission)["model"], "glm-5.2")
        self.assertEqual(openclaw._route_contract(mission)["canonical_model_id"], "opencode-go/glm-5.2")

    @mock.patch("grant_agent.runtimes.hermes.shutil.which", return_value="hermes")
    def test_hermes_update_prefers_native_command_when_available(
        self, which_mock: mock.Mock
    ) -> None:
        adapter = HermesRuntimeAdapter()
        with tempfile.TemporaryDirectory() as temp_dir:
            update = adapter.update(pathlib.Path(temp_dir))

        self.assertEqual(update["command"], "hermes update")

    def test_hermes_update_includes_managed_venv_package_upgrade(self) -> None:
        adapter = HermesRuntimeAdapter()
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            runtime_root = root / "runtime"
            bin_dir = runtime_root / "bin"
            venv_bin = runtime_root / "hermes-agent" / "venv" / "bin"
            bin_dir.mkdir(parents=True)
            venv_bin.mkdir(parents=True)
            (bin_dir / "hermes").write_text("#!/bin/sh\n", encoding="utf-8")
            (bin_dir / "uv").write_text("#!/bin/sh\n", encoding="utf-8")
            (venv_bin / "python").write_text("#!/bin/sh\n", encoding="utf-8")

            python_path = adapter._managed_venv_python(str(bin_dir / "hermes"), root)
            command = adapter._package_upgrade_snippet(python_path)

        self.assertIn("hermes --version", command)
        self.assertIn("update available", command)
        self.assertIn("uv", command.lower())
        self.assertIn("pip install", command)
        self.assertIn("--upgrade hermes-agent", command)
        self.assertIn(str(venv_bin / "python"), command)


if __name__ == "__main__":
    unittest.main()
