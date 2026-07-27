from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from grant_agent.nas_transfer import (
    BATCH_TRANSFER_SCHEMA,
    MANIFEST_SCHEMA,
    NasTransfer,
    NasTransferError,
    _copy_directory,
    discover_nas_projects_root,
    main,
)
from grant_agent.native_tools import NativeToolRegistry


class NasTransferTests(unittest.TestCase):
    @staticmethod
    def _transfer(workspace: Path, nas: Path) -> NasTransfer:
        return NasTransfer(workspace, nas, allow_local_nas_root=True)

    def test_file_send_is_verified_and_receipted_in_one_call(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            workspace = root / "workspace"
            nas = root / "projects"
            workspace.mkdir()
            nas.mkdir()
            source = workspace / "model.bin"
            source.write_bytes(b"neyvia-transfer-proof" * 4096)

            result = self._transfer(workspace, nas).send(source, "incoming/model.bin")

            destination = nas / "incoming" / "model.bin"
            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["verification"]["status"], "verified")
            self.assertEqual(hashlib.sha256(destination.read_bytes()).hexdigest(), result["verification"]["sha256"])
            self.assertTrue(Path(result["localReceiptPath"]).is_file())
            self.assertTrue(Path(result["nasReceiptPath"]).is_file())

    def test_folder_send_updates_collisions_without_deleting_unrelated_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            workspace = root / "workspace"
            source = workspace / "dataset"
            nas = root / "projects"
            (source / "nested").mkdir(parents=True)
            (nas / "incoming" / "dataset").mkdir(parents=True)
            (source / "nested" / "sample.txt").write_text("new", encoding="utf-8")
            (nas / "incoming" / "dataset" / "nested").mkdir()
            existing = nas / "incoming" / "dataset" / "nested" / "sample.txt"
            existing.write_text("old", encoding="utf-8")
            os.utime(existing, (1, 1))
            unrelated = nas / "incoming" / "dataset" / "keep.txt"
            unrelated.write_text("keep", encoding="utf-8")

            result = self._transfer(workspace, nas).send(source, "incoming/dataset")

            self.assertEqual(result["files"], 1)
            self.assertEqual(result["transferredFiles"], 1)
            self.assertEqual(result["verification"]["method"], "sha256-transferred-files")
            self.assertEqual((nas / "incoming" / "dataset" / "nested" / "sample.txt").read_text(encoding="utf-8"), "new")
            self.assertEqual(unrelated.read_text(encoding="utf-8"), "keep")

    def test_folder_send_excludes_generated_and_control_data_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            workspace = root / "workspace"
            source = workspace / "project"
            nas = root / "projects"
            nas.mkdir()
            (source / "src").mkdir(parents=True)
            (source / "src" / "app.py").write_text("print('ok')", encoding="utf-8")
            for directory in (
                ".agent_control",
                ".agent_runs_eval",
                ".git",
                "node_modules",
                ".venv",
                "build",
                "logs",
            ):
                (source / directory).mkdir(parents=True)
                (source / directory / "ignored.txt").write_text("ignored", encoding="utf-8")
            (source / "runtime.log").write_text("ignored", encoding="utf-8")
            (source / ".env").write_text("SECRET=ignored", encoding="utf-8")

            result = self._transfer(workspace, nas).send(source, "drops/project")

            destination = nas / "drops" / "project"
            self.assertTrue((destination / "src" / "app.py").is_file())
            self.assertFalse((destination / ".git").exists())
            self.assertFalse((destination / "node_modules").exists())
            self.assertFalse((destination / "runtime.log").exists())
            self.assertFalse((destination / ".env").exists())
            self.assertTrue(result["exclusions"]["enabled"])
            self.assertEqual(result["files"], 1)

    def test_include_all_deliberately_copies_normally_excluded_paths(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            workspace = root / "workspace"
            source = workspace / "project"
            nas = root / "projects"
            nas.mkdir()
            (source / ".git").mkdir(parents=True)
            (source / "node_modules").mkdir()
            (source / ".git" / "config").write_text("config", encoding="utf-8")
            (source / "node_modules" / "dep.js").write_text("dep", encoding="utf-8")
            (source / "runtime.log").write_text("log", encoding="utf-8")

            result = self._transfer(workspace, nas).send(
                source,
                "drops/project",
                include_all=True,
            )

            destination = nas / "drops" / "project"
            self.assertTrue((destination / ".git" / "config").is_file())
            self.assertTrue((destination / "node_modules" / "dep.js").is_file())
            self.assertTrue((destination / "runtime.log").is_file())
            self.assertFalse(result["exclusions"]["enabled"])
            self.assertEqual(result["files"], 3)

    def test_unchanged_folder_files_are_skipped_without_hashing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            workspace = root / "workspace"
            source = workspace / "project"
            nas = root / "projects"
            source.mkdir(parents=True)
            nas.mkdir()
            (source / "app.txt").write_text("unchanged", encoding="utf-8")
            transfer = self._transfer(workspace, nas)
            transfer.send(source, "drops/project")

            result = transfer.send(source, "drops/project")

            self.assertEqual(result["transferredFiles"], 0)
            self.assertEqual(result["skippedFiles"], 1)
            self.assertEqual(result["verification"]["status"], "not-required")
            self.assertEqual(result["verification"]["sha256Manifest"], [])

    def test_partial_file_copy_resumes_and_is_sha256_verified(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            workspace = root / "workspace"
            nas = root / "projects"
            workspace.mkdir()
            nas.mkdir()
            source = workspace / "large.bin"
            payload = b"resume-proof" * 10000
            source.write_bytes(payload)
            destination = nas / "drops" / "large.bin"
            destination.parent.mkdir(parents=True)
            partial = destination.with_name(".large.bin.neyvia-partial")
            partial.write_bytes(payload[:5000])

            result = self._transfer(workspace, nas).send(source, "drops/large.bin")

            self.assertEqual(result["resumedFromBytes"], 5000)
            self.assertEqual(destination.read_bytes(), payload)
            self.assertEqual(result["verification"]["sha256"], hashlib.sha256(payload).hexdigest())

    def test_manifest_transfers_multiple_files_with_one_combined_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            workspace = root / "workspace"
            nested = workspace / "nested"
            nas = root / "projects"
            nested.mkdir(parents=True)
            nas.mkdir()
            (workspace / "one.txt").write_text("one", encoding="utf-8")
            (nested / "two.txt").write_text("two", encoding="utf-8")
            manifest = workspace / "transfer.json"
            manifest.write_text(
                json.dumps(
                    {
                        "schema": MANIFEST_SCHEMA,
                        "destinationRoot": "releases/focused-update",
                        "entries": [
                            {"source": "one.txt", "destination": "src/one.txt"},
                            {"source": "nested/two.txt", "destination": "src/two.txt"},
                        ],
                    }
                ),
                encoding="utf-8",
            )

            result = self._transfer(workspace, nas).send_manifest(manifest)

            self.assertEqual(result["schema"], BATCH_TRANSFER_SCHEMA)
            self.assertEqual(result["transferredFiles"], 2)
            self.assertEqual(len(result["items"]), 2)
            self.assertEqual(result["verification"]["files"], 2)
            self.assertTrue((nas / "releases" / "focused-update" / "src" / "one.txt").is_file())
            self.assertTrue((nas / "releases" / "focused-update" / "src" / "two.txt").is_file())
            receipts = list((workspace / ".agent_control" / "nas_transfers").glob("*.json"))
            self.assertEqual(receipts, [Path(result["localReceiptPath"])])

    def test_manifest_preflights_every_source_before_copying(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            workspace = root / "workspace"
            nas = root / "projects"
            workspace.mkdir()
            nas.mkdir()
            (workspace / "valid.txt").write_text("valid", encoding="utf-8")
            manifest = workspace / "transfer.json"
            manifest.write_text(
                json.dumps(
                    {
                        "schema": MANIFEST_SCHEMA,
                        "destinationRoot": "drops/batch",
                        "entries": [
                            {"source": "valid.txt"},
                            {"source": "missing.txt"},
                        ],
                    }
                ),
                encoding="utf-8",
            )

            with self.assertRaises(NasTransferError):
                self._transfer(workspace, nas).send_manifest(manifest)

            self.assertFalse((nas / "drops" / "batch").exists())

    def test_robocopy_keeps_restartable_mode_without_forced_identical_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "source"
            destination = root / "destination"
            source.mkdir()
            (source / "proof.txt").write_text("proof", encoding="utf-8")

            def fake_run(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
                destination.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source / "proof.txt", destination / "proof.txt")
                return subprocess.CompletedProcess(command, 1, "", "")

            with mock.patch("grant_agent.nas_transfer.shutil.which", return_value="robocopy"), mock.patch(
                "grant_agent.nas_transfer.subprocess.run",
                side_effect=fake_run,
            ) as run:
                _copy_directory(source, destination, 60, include_all=False)

            command = run.call_args.args[0]
            self.assertIn("/Z", command)
            self.assertIn("/XD", command)
            self.assertIn("/XF", command)
            self.assertNotIn("/IS", command)
            self.assertNotIn("/IT", command)

    def test_destination_cannot_escape_nas_root(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "proof.txt"
            nas = root / "projects"
            source.write_text("proof", encoding="utf-8")
            nas.mkdir()
            with self.assertRaises(NasTransferError):
                self._transfer(root, nas).send(source, "../escape.txt")

    def test_unavailable_explicit_nas_root_fails_before_discovery_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            with mock.patch("grant_agent.nas_transfer._read_cowork_config") as read_config:
                with self.assertRaisesRegex(NasTransferError, "unavailable"):
                    discover_nas_projects_root(root / "missing" / "projects", allow_local_root=True)
            read_config.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows drive validation")
    def test_local_projects_folder_is_never_accepted_as_a_nas_root(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            local_projects = Path(temp_dir) / "Projects"
            local_projects.mkdir()
            with self.assertRaisesRegex(NasTransferError, "local Windows drive"):
                discover_nas_projects_root(local_projects)

    def test_native_tool_accepts_directories_and_returns_final_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            workspace = root / "workspace"
            source = workspace / "payload"
            nas = root / "projects"
            source.mkdir(parents=True)
            nas.mkdir()
            (source / "proof.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
            registry = NativeToolRegistry(workspace, nas_root=nas, allow_local_nas_root=True)

            receipt = registry.call("nas.transfer", {"source": str(source), "destination": "drops/payload"})

            self.assertTrue(receipt["ok"], receipt["error"])
            self.assertEqual(receipt["result"]["status"], "completed")
            self.assertEqual(receipt["result"]["verification"]["status"], "verified")
            self.assertTrue((nas / "drops" / "payload" / "proof.json").is_file())
            self.assertFalse(registry.describe("nas.transfer")["parallel_safe"])

    def test_cli_returns_failure_without_polling(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "proof.txt"
            source.write_text("proof", encoding="utf-8")
            exit_code = main(["send", str(source), "--nas-root", str(root / "missing" / "projects")])
            self.assertEqual(exit_code, 1)


if __name__ == "__main__":
    unittest.main()
