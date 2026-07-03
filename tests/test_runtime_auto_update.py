from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.models import RuntimeInstallStatus
from grant_agent.runtime_auto_update import (
    ensure_runtime_auto_update,
    runtime_auto_update_receipt_path,
)


class _FakeRuntimeAdapter:
    def __init__(self, runtime_id: str, command: str) -> None:
        self.runtime_id = runtime_id
        self.command = command

    def update(self, root: pathlib.Path) -> dict:
        return {"command": self.command, "follow_up": f"check {self.runtime_id}"}

    def doctor(self, root: pathlib.Path) -> RuntimeInstallStatus:
        return RuntimeInstallStatus(
            runtime_id=self.runtime_id,
            label=self.runtime_id,
            detected=True,
        )


class RuntimeAutoUpdateTests(unittest.TestCase):
    def test_updates_stale_runtime_and_writes_truth_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            before = [
                RuntimeInstallStatus(
                    runtime_id="openclaw",
                    label="OpenCLAW",
                    detected=True,
                    version="2026.1.0",
                    latest_version="2026.2.0",
                    update_available=True,
                ),
                RuntimeInstallStatus(
                    runtime_id="hermes",
                    label="Hermes",
                    detected=True,
                    version="v0.9.0",
                    latest_version="v0.9.0",
                    update_available=False,
                ),
            ]
            after = [
                RuntimeInstallStatus(
                    runtime_id="openclaw",
                    label="OpenCLAW",
                    detected=True,
                    version="2026.2.0",
                    latest_version="2026.2.0",
                    update_available=False,
                ),
                before[1],
            ]
            completed = subprocess.CompletedProcess(
                args="npm update openclaw",
                returncode=0,
                stdout="updated",
                stderr="",
            )

            with mock.patch(
                "grant_agent.runtime_auto_update.runtime_adapter_map",
                return_value={
                    "openclaw": _FakeRuntimeAdapter("openclaw", "npm update openclaw"),
                    "hermes": _FakeRuntimeAdapter("hermes", "hermes update"),
                },
            ), mock.patch(
                "grant_agent.runtime_auto_update.detect_runtime_statuses",
                side_effect=[before, after],
            ), mock.patch(
                "grant_agent.runtime_auto_update.invalidate_runtime_status_cache",
            ), mock.patch(
                "grant_agent.runtime_auto_update.subprocess.run",
                return_value=completed,
            ) as run_mock:
                receipt = ensure_runtime_auto_update(
                    root,
                    runtime_ids=["openclaw", "hermes"],
                    ttl_seconds=0,
                )

            self.assertEqual(receipt["status"], "passed")
            self.assertEqual(receipt["updatedCount"], 1)
            self.assertEqual(receipt["skippedCount"], 1)
            self.assertEqual(receipt["runtimes"][0]["status"], "updated")
            self.assertEqual(receipt["runtimes"][1]["status"], "skipped")
            run_mock.assert_called_once()
            saved = json.loads(runtime_auto_update_receipt_path(root).read_text(encoding="utf-8"))
            self.assertEqual(saved["schema"], "fluxio.runtime_auto_update.v1")
            self.assertEqual(saved["status"], "passed")

    def test_dry_run_plans_without_running_or_writing_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            status = RuntimeInstallStatus(
                runtime_id="opencode",
                label="OpenCode",
                detected=True,
                version="0.1.0",
                latest_version="0.2.0",
                update_available=True,
            )
            with mock.patch(
                "grant_agent.runtime_auto_update.runtime_adapter_map",
                return_value={"opencode": _FakeRuntimeAdapter("opencode", "npm update opencode-ai")},
            ), mock.patch(
                "grant_agent.runtime_auto_update.detect_runtime_statuses",
                side_effect=[[status], [status]],
            ), mock.patch(
                "grant_agent.runtime_auto_update.invalidate_runtime_status_cache",
            ), mock.patch(
                "grant_agent.runtime_auto_update.subprocess.run",
            ) as run_mock:
                receipt = ensure_runtime_auto_update(
                    root,
                    runtime_ids=["opencode"],
                    dry_run=True,
                    ttl_seconds=0,
                )

            self.assertEqual(receipt["status"], "planned")
            self.assertEqual(receipt["runtimes"][0]["status"], "planned")
            run_mock.assert_not_called()
            self.assertFalse(runtime_auto_update_receipt_path(root).exists())

    def test_missing_requested_runtime_fails_preflight(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            missing = RuntimeInstallStatus(
                runtime_id="hermes",
                label="Hermes",
                detected=False,
                doctor_summary="hermes not found",
            )
            with mock.patch(
                "grant_agent.runtime_auto_update.runtime_adapter_map",
                return_value={"hermes": _FakeRuntimeAdapter("hermes", "hermes update")},
            ), mock.patch(
                "grant_agent.runtime_auto_update.detect_runtime_statuses",
                side_effect=[[missing], [missing]],
            ), mock.patch("grant_agent.runtime_auto_update.invalidate_runtime_status_cache"):
                receipt = ensure_runtime_auto_update(
                    root,
                    runtime_ids=["hermes"],
                    ttl_seconds=0,
                )

            self.assertEqual(receipt["status"], "failed")
            self.assertEqual(receipt["failedCount"], 1)
            self.assertEqual(receipt["runtimes"][0]["reason"], "runtime_not_detected")

    def test_update_command_success_fails_when_after_status_is_still_stale(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            before = RuntimeInstallStatus(
                runtime_id="opencode",
                label="OpenCode",
                detected=True,
                version="1.17.11",
                latest_version="1.17.13",
                update_available=True,
            )
            after = RuntimeInstallStatus(
                runtime_id="opencode",
                label="OpenCode",
                detected=True,
                version="1.17.11",
                latest_version="1.17.13",
                update_available=True,
            )
            completed = subprocess.CompletedProcess(
                args="npm install -g opencode-ai@latest",
                returncode=0,
                stdout="updated",
                stderr="",
            )
            with mock.patch(
                "grant_agent.runtime_auto_update.runtime_adapter_map",
                return_value={"opencode": _FakeRuntimeAdapter("opencode", "npm install -g opencode-ai@latest")},
            ), mock.patch(
                "grant_agent.runtime_auto_update.detect_runtime_statuses",
                side_effect=[[before], [after]],
            ), mock.patch(
                "grant_agent.runtime_auto_update.invalidate_runtime_status_cache",
            ), mock.patch(
                "grant_agent.runtime_auto_update.subprocess.run",
                return_value=completed,
            ):
                receipt = ensure_runtime_auto_update(
                    root,
                    runtime_ids=["opencode"],
                    ttl_seconds=0,
                )

            self.assertEqual(receipt["status"], "failed")
            self.assertEqual(receipt["updatedCount"], 0)
            self.assertEqual(receipt["failedCount"], 1)
            self.assertEqual(
                receipt["runtimes"][0]["reason"],
                "update_completed_but_runtime_still_reports_update_available",
            )


if __name__ == "__main__":
    unittest.main()
