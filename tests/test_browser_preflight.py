from __future__ import annotations

import os
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.browser_preflight import build_browser_dependency_preflight, repair_browser_dependencies


class BrowserPreflightTests(unittest.TestCase):
    def test_preflight_reports_missing_chrome_shared_library(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            chrome = root / "chrome"
            chrome.write_text("#!/bin/sh\n", encoding="utf-8")
            completed = subprocess.CompletedProcess(
                args=[str(chrome), "--version"],
                returncode=127,
                stdout="",
                stderr=(
                    "chrome: error while loading shared libraries: libatk-1.0.so.0: "
                    "cannot open shared object file: No such file or directory"
                ),
            )

            with (
                mock.patch.dict(
                    os.environ,
                    {"PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH": str(chrome)},
                    clear=False,
                ),
                mock.patch("grant_agent.browser_preflight.subprocess.run", return_value=completed),
            ):
                payload = build_browser_dependency_preflight(root)

            self.assertEqual(payload["status"], "dependency_missing")
            self.assertFalse(payload["browserProofAvailable"])
            self.assertIn("libatk-1.0.so.0", payload["missingLibraries"])
            self.assertIn("Install", payload["installHint"])
            self.assertEqual(payload["repairPlan"]["schema"], "fluxio.browser_dependency_repair_plan.v1")
            self.assertIn("libatk1.0-0", payload["repairPlan"]["packages"])
            self.assertTrue(payload["repairPlan"]["nextAction"])

    def test_repair_dry_run_writes_planned_commands(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            chrome = root / "chrome"
            chrome.write_text("#!/bin/sh\n", encoding="utf-8")
            completed = subprocess.CompletedProcess(
                args=[str(chrome), "--version"],
                returncode=127,
                stdout="",
                stderr="chrome: error while loading shared libraries: libatk-1.0.so.0: missing",
            )

            def fake_which(value: str) -> str | None:
                if value == "apt-get":
                    return "/usr/bin/apt-get"
                if value == "sudo":
                    return "/usr/bin/sudo"
                return None

            with (
                mock.patch.dict(
                    os.environ,
                    {"PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH": str(chrome)},
                    clear=False,
                ),
                mock.patch("grant_agent.browser_preflight.shutil.which", side_effect=fake_which),
                mock.patch("grant_agent.browser_preflight.subprocess.run", return_value=completed),
            ):
                payload = repair_browser_dependencies(root, dry_run=True)

            self.assertEqual(payload["schema"], "fluxio.browser_dependency_repair.v1")
            self.assertEqual(payload["status"], "planned")
            self.assertTrue(payload["actions"])
            self.assertTrue((root / ".agent_control" / "browser_dependency_repair.json").exists())

    def test_preflight_finds_runtime_browser_cache_from_release_root(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            base = pathlib.Path(temp_dir) / "syntelos"
            root = base / "releases" / "20260505-212517"
            chrome = (
                base
                / "runtime"
                / "home"
                / ".cache"
                / "ms-playwright"
                / "chromium-123"
                / "chrome-linux64"
                / "chrome"
            )
            lib_dir = base / "runtime" / "browser-libs-bullseye" / "root" / "usr" / "lib" / "x86_64-linux-gnu"
            chrome.parent.mkdir(parents=True)
            lib_dir.mkdir(parents=True)
            chrome.write_text("#!/bin/sh\n", encoding="utf-8")
            root.mkdir(parents=True)
            completed = subprocess.CompletedProcess(
                args=[str(chrome), "--version"],
                returncode=0,
                stdout="Chromium 126.0.0.0\n",
                stderr="",
            )

            with (
                mock.patch.dict(os.environ, {"PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH": ""}, clear=False),
                mock.patch("grant_agent.browser_preflight.shutil.which", return_value=None),
                mock.patch("grant_agent.browser_preflight.subprocess.run", return_value=completed) as run_mock,
            ):
                payload = build_browser_dependency_preflight(root)

            self.assertEqual(payload["status"], "passed")
            self.assertTrue(payload["browserProofAvailable"])
            self.assertEqual(payload["chromeExecutable"], str(chrome))
            self.assertIn(str(lib_dir), payload["ldLibraryPath"])
            self.assertIn(str(lib_dir), run_mock.call_args.kwargs["env"]["LD_LIBRARY_PATH"])


if __name__ == "__main__":
    unittest.main()
