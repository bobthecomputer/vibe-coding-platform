from __future__ import annotations

import importlib.util
import pathlib
import tarfile
import tempfile
import unittest
from unittest import mock


ROOT = pathlib.Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "nas_setup.py"
SPEC = importlib.util.spec_from_file_location("nas_setup_module", MODULE_PATH)
assert SPEC and SPEC.loader
nas_setup = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(nas_setup)

HTTPS_MODULE_PATH = ROOT / "scripts" / "setup_nas_https.py"
HTTPS_SPEC = importlib.util.spec_from_file_location("setup_nas_https_module", HTTPS_MODULE_PATH)
assert HTTPS_SPEC and HTTPS_SPEC.loader
setup_nas_https = importlib.util.module_from_spec(HTTPS_SPEC)
HTTPS_SPEC.loader.exec_module(setup_nas_https)

RUNTIME_MODULE_PATH = ROOT / "scripts" / "nas_runtime_doctor.py"
RUNTIME_SPEC = importlib.util.spec_from_file_location("nas_runtime_doctor_module", RUNTIME_MODULE_PATH)
assert RUNTIME_SPEC and RUNTIME_SPEC.loader
nas_runtime_doctor = importlib.util.module_from_spec(RUNTIME_SPEC)
RUNTIME_SPEC.loader.exec_module(nas_runtime_doctor)

INSTALL_RUNTIME_MODULE_PATH = ROOT / "scripts" / "install_nas_runtime_stack.py"
INSTALL_RUNTIME_SPEC = importlib.util.spec_from_file_location(
    "install_nas_runtime_stack_module",
    INSTALL_RUNTIME_MODULE_PATH,
)
assert INSTALL_RUNTIME_SPEC and INSTALL_RUNTIME_SPEC.loader
install_nas_runtime_stack = importlib.util.module_from_spec(INSTALL_RUNTIME_SPEC)
INSTALL_RUNTIME_SPEC.loader.exec_module(install_nas_runtime_stack)

ECOSYSTEM_MODULE_PATH = ROOT / "scripts" / "setup_neyvia_ecosystem.py"
ECOSYSTEM_SPEC = importlib.util.spec_from_file_location(
    "setup_neyvia_ecosystem_module",
    ECOSYSTEM_MODULE_PATH,
)
assert ECOSYSTEM_SPEC and ECOSYSTEM_SPEC.loader
setup_neyvia_ecosystem = importlib.util.module_from_spec(ECOSYSTEM_SPEC)
ECOSYSTEM_SPEC.loader.exec_module(setup_neyvia_ecosystem)


class NasSetupTests(unittest.TestCase):
    def test_collect_add_users_supports_repeated_flag(self) -> None:
        users = nas_setup.collect_add_users(["theo", "sam"], "")
        self.assertEqual(users, ["theo", "sam"])

    def test_collect_add_users_supports_comma_list_and_dedupes(self) -> None:
        users = nas_setup.collect_add_users(["theo,sam", "sam"], "alex, theo")
        self.assertEqual(users, ["theo", "sam", "alex"])

    def test_collect_add_users_ignores_empty_fragments(self) -> None:
        users = nas_setup.collect_add_users(["", "  ,  "], "theo,,")
        self.assertEqual(users, ["theo"])

    def test_https_setup_splits_dns_and_ip_hosts(self) -> None:
        dns_names, ip_addresses = setup_nas_https.split_hosts(
            [
                "sysnology.tail602108.ts.net",
                "100.125.54.118",
                "sysnology.tail602108.ts.net.",
            ]
        )

        self.assertEqual(dns_names, ["sysnology.tail602108.ts.net"])
        self.assertEqual(ip_addresses, ["100.125.54.118"])

    def test_https_setup_backend_command_includes_tls_files(self) -> None:
        command = setup_nas_https.backend_start_command(
            "https://sysnology.tail602108.ts.net:47880",
            pathlib.Path("/certs/server.crt"),
            pathlib.Path("/certs/server.key"),
            47880,
        )

        self.assertIn("--public-url https://sysnology.tail602108.ts.net:47880", command)
        self.assertIn("--tls-cert-file", command)
        self.assertIn("--tls-key-file", command)

    def test_runtime_doctor_uses_packaged_bin_dirs(self) -> None:
        runtime_bin = ROOT / ".agent_control" / "runtime" / "bin"
        with mock.patch.object(nas_runtime_doctor.Path, "exists", return_value=True):
            entries = nas_runtime_doctor.runtime_path_entries([])

        self.assertIn(str(runtime_bin.resolve()), entries)
        self.assertIn(str((ROOT.parent.parent / "runtime" / "bin").resolve()), entries)

    def test_runtime_installer_maps_linux_arch_and_node_url(self) -> None:
        self.assertEqual(install_nas_runtime_stack.node_platform_arch("x86_64"), "x64")
        self.assertEqual(install_nas_runtime_stack.node_platform_arch("aarch64"), "arm64")
        self.assertEqual(
            install_nas_runtime_stack.node_dist_url("22.22.0", "x64"),
            "https://nodejs.org/dist/v22.22.0/node-v22.22.0-linux-x64.tar.xz",
        )

    def test_runtime_installer_reuses_existing_node_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            runtime_root = root / "runtime"
            node_root = runtime_root / "node-v22.22.0-linux-x64"
            node_bin = node_root / "bin"
            node_bin.mkdir(parents=True)
            (node_bin / "node").write_text("node", encoding="utf-8")
            tarball = root / "node.tar.xz"
            with tarfile.open(tarball, "w:xz") as archive:
                payload = root / "payload.txt"
                payload.write_text("payload", encoding="utf-8")
                archive.add(payload, "node-v22.22.0-linux-x64/README.md")

            current = install_nas_runtime_stack.unpack_node(tarball, runtime_root)

            self.assertEqual(current, runtime_root / "node-current")
            self.assertTrue((current / "bin" / "node").exists())

    def test_runtime_doctor_enforces_current_openclaw_node_floor(self) -> None:
        self.assertFalse(nas_runtime_doctor.openclaw_node_compatible("v22.18.0"))
        self.assertTrue(nas_runtime_doctor.openclaw_node_compatible("v22.22.3"))
        self.assertTrue(nas_runtime_doctor.openclaw_node_compatible("v22.23.1"))
        self.assertTrue(nas_runtime_doctor.openclaw_node_compatible("v24.0.0"))

    def test_ecosystem_setup_keeps_apps_in_separate_dependency_roots(self) -> None:
        project_root = pathlib.Path("/srv/neyvia")
        projects = setup_neyvia_ecosystem.discover_projects(project_root)

        self.assertEqual(
            [project.project_id for project in projects],
            ["neyvia-platform", "signal-briefs", "solentir"],
        )
        self.assertEqual(projects[1].root, project_root / "neyvia-app-signal-briefs")
        self.assertEqual(projects[2].root, project_root / "neyvia-app-solentir")

    def test_openclaw_setup_reuses_user_codex_home_and_installs_gateway(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime_root = pathlib.Path(tmp) / "runtime"
            bin_dir = runtime_root / "bin"
            bin_dir.mkdir(parents=True)
            with mock.patch.object(install_nas_runtime_stack, "run") as run_mock:
                with mock.patch.object(
                    install_nas_runtime_stack.subprocess,
                    "run",
                    return_value=mock.Mock(returncode=0),
                ):
                    install_nas_runtime_stack.configure_openclaw(runtime_root, bin_dir)

        commands = [call.args[0] for call in run_mock.call_args_list]
        self.assertTrue(
            any(
                command[-2:] == [
                    "plugins.entries.codex.config.appServer.homeScope",
                    "user",
                ]
                for command in commands
            )
        )
        self.assertTrue(any(command[1:3] == ["gateway", "install"] for command in commands))
        self.assertTrue(any(command[1:3] == ["gateway", "restart"] for command in commands))

    def test_hermes_auth_sync_uses_shared_runtime_home_without_exposing_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime_root = pathlib.Path(tmp) / "runtime"
            codex_auth = runtime_root / "home" / ".codex" / "auth.json"
            hermes_python = runtime_root / "hermes-agent" / "venv" / "bin" / "python"
            codex_auth.parent.mkdir(parents=True)
            codex_auth.write_text('{"tokens": "secret-not-read-by-installer"}', encoding="utf-8")
            hermes_python.parent.mkdir(parents=True)
            hermes_python.write_text("python", encoding="utf-8")

            with mock.patch.object(install_nas_runtime_stack, "run") as run_mock:
                synchronized = install_nas_runtime_stack.sync_codex_auth_to_hermes(
                    runtime_root,
                    required=True,
                )

        self.assertTrue(synchronized)
        command = run_mock.call_args.args[0]
        self.assertEqual(command[0], str(hermes_python))
        self.assertIn("_import_codex_cli_tokens", command[2])
        self.assertNotIn("secret-not-read-by-installer", " ".join(command))
        self.assertEqual(
            run_mock.call_args.kwargs["env"]["HOME"],
            str(runtime_root / "home"),
        )


if __name__ == "__main__":
    unittest.main()
