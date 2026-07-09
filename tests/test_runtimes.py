from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.runtimes.hermes import HermesRuntimeAdapter
from grant_agent.runtimes.openclaw import OpenClawRuntimeAdapter
from grant_agent.runtimes.opencode import OpenCodeRuntimeAdapter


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

    def test_openclaw_rewrites_codex_auth_route_to_current_openai_model_id(self) -> None:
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
        self.assertIn("--model openai/gpt-5.5", command)
        self.assertNotIn("openai-codex/gpt-5.5", command)
        self.assertEqual(launch["route_contract"]["provider"], "openai")
        self.assertEqual(launch["route_contract"]["canonical_model_id"], "openai/gpt-5.5")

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
