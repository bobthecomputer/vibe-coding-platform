from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

from grant_agent import cli_installer
from grant_agent.cli_installer import (
    INSTALLER_SCHEMA,
    installer_status,
    perform_cli_action,
)


ARCHIVE_BYTES = b"neyvia verified npm fixture"
ARCHIVE_INTEGRITY = "sha512-" + base64.b64encode(
    hashlib.sha512(ARCHIVE_BYTES).digest()
).decode("ascii")


def _release(_package: str, *, version: str = "latest") -> dict[str, object]:
    resolved = "2.1.0" if version == "latest" else version
    return {
        "package": "@anthropic-ai/claude-code",
        "version": resolved,
        "integrity": ARCHIVE_INTEGRITY,
        "tarball": "https://registry.npmjs.org/fixture.tgz",
        "downloadBytes": 123,
        "unpackedBytes": 456,
        "registry": "https://registry.npmjs.org",
    }


def _runner(command: list[str], **_kwargs):
    if "pack" in command:
        destination = Path(command[command.index("--pack-destination") + 1])
        archive = destination / "anthropic-ai-claude-code-2.1.0.tgz"
        archive.write_bytes(ARCHIVE_BYTES)
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps(
                [{"filename": archive.name, "integrity": ARCHIVE_INTEGRITY}]
            ),
            stderr="",
        )
    if "install" in command:
        prefix = Path(command[command.index("--prefix") + 1])
        suffix = ".cmd" if os.name == "nt" else ""
        target = prefix / "node_modules" / ".bin" / f"claude{suffix}"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("fixture", encoding="utf-8")
        if os.name != "nt":
            target.chmod(0o755)
        return SimpleNamespace(returncode=0, stdout="installed", stderr="")
    return SimpleNamespace(returncode=0, stdout="2.1.0", stderr="")


def test_managed_install_is_approval_gated_and_keeps_system_path_unchanged(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "managed"
    before_path = os.environ.get("PATH")
    blocked = perform_cli_action(
        tmp_path,
        "claude-code",
        "install",
        runtime_root=runtime_root,
        npm_path="npm",
        resolver=_release,
        runner=_runner,
    )
    installed = perform_cli_action(
        tmp_path,
        "claude-code",
        "install",
        approved=True,
        approval_id="approval-install",
        runtime_root=runtime_root,
        npm_path="npm",
        resolver=_release,
        runner=_runner,
    )

    assert blocked["status"] == "approval_required"
    assert installed["ok"] is True
    assert installed["schema"] == INSTALLER_SCHEMA
    assert installed["systemPathChanged"] is False
    assert os.environ.get("PATH") == before_path
    assert Path(installed["launcherPath"]).exists()
    assert Path(installed["receiptPath"]).exists()
    assert installer_status("claude-code", runtime_root=runtime_root)["ready"] is True


def test_repair_retains_previous_install_and_uninstall_removes_only_managed_files(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "managed"
    first = perform_cli_action(
        tmp_path,
        "claude-code",
        "install",
        approved=True,
        approval_id="approval-first",
        runtime_root=runtime_root,
        npm_path="npm",
        resolver=_release,
        runner=_runner,
    )
    repaired = perform_cli_action(
        tmp_path,
        "claude-code",
        "repair",
        approved=True,
        approval_id="approval-repair",
        runtime_root=runtime_root,
        npm_path="npm",
        resolver=_release,
        runner=_runner,
    )
    unrelated = runtime_root / "unrelated.txt"
    unrelated.write_text("keep", encoding="utf-8")
    removed = perform_cli_action(
        tmp_path,
        "claude-code",
        "uninstall",
        approved=True,
        approval_id="approval-uninstall",
        runtime_root=runtime_root,
    )

    assert first["ok"] is True
    assert repaired["previousInstallRetained"] is True
    assert removed["status"] == "uninstalled"
    assert installer_status("claude-code", runtime_root=runtime_root)["managed"] is False
    assert unrelated.read_text(encoding="utf-8") == "keep"


def test_failed_repair_preserves_previous_launcher(tmp_path: Path) -> None:
    runtime_root = tmp_path / "managed"
    installed = perform_cli_action(
        tmp_path,
        "claude-code",
        "install",
        approved=True,
        approval_id="approval-first",
        runtime_root=runtime_root,
        npm_path="npm",
        resolver=_release,
        runner=_runner,
    )
    launcher = Path(installed["launcherPath"])
    before = launcher.read_bytes()

    def fail_runner(_command: list[str], **_kwargs):
        return SimpleNamespace(returncode=1, stdout="", stderr="fixture failure")

    failed = perform_cli_action(
        tmp_path,
        "claude-code",
        "repair",
        approved=True,
        approval_id="approval-repair",
        runtime_root=runtime_root,
        npm_path="npm",
        resolver=_release,
        runner=fail_runner,
    )

    assert failed["status"] == "failed"
    assert failed["previousInstallPreserved"] is True
    assert launcher.read_bytes() == before
    assert installer_status("claude-code", runtime_root=runtime_root)["ready"] is True


def test_integrity_mismatch_never_replaces_the_active_launcher(tmp_path: Path) -> None:
    runtime_root = tmp_path / "managed"
    installed = perform_cli_action(
        tmp_path,
        "claude-code",
        "install",
        approved=True,
        approval_id="approval-first",
        runtime_root=runtime_root,
        npm_path="npm",
        resolver=_release,
        runner=_runner,
    )
    launcher = Path(installed["launcherPath"])
    before = launcher.read_bytes()

    def tampered_runner(command: list[str], **kwargs):
        result = _runner(command, **kwargs)
        if "pack" in command:
            destination = Path(command[command.index("--pack-destination") + 1])
            (destination / json.loads(result.stdout)[0]["filename"]).write_bytes(b"tampered")
        return result

    failed = perform_cli_action(
        tmp_path,
        "claude-code",
        "update",
        approved=True,
        approval_id="approval-update",
        runtime_root=runtime_root,
        npm_path="npm",
        resolver=_release,
        runner=tampered_runner,
    )

    assert failed["status"] == "failed"
    assert "integrity" in failed["detail"].lower()
    assert launcher.read_bytes() == before


def test_unmanaged_launcher_collision_is_blocked_before_download(tmp_path: Path) -> None:
    runtime_root = tmp_path / "managed"
    suffix = ".cmd" if os.name == "nt" else ""
    launcher = runtime_root / "bin" / f"claude{suffix}"
    launcher.parent.mkdir(parents=True)
    launcher.write_text("unrelated owner", encoding="utf-8")
    runner_called = False

    def unexpected_runner(_command: list[str], **_kwargs):
        nonlocal runner_called
        runner_called = True
        return SimpleNamespace(returncode=1, stdout="", stderr="must not run")

    result = perform_cli_action(
        tmp_path,
        "claude-code",
        "install",
        approved=True,
        approval_id="approval-install",
        runtime_root=runtime_root,
        npm_path="npm",
        resolver=_release,
        runner=unexpected_runner,
    )

    assert result["ok"] is False
    assert result["status"] == "launcher_conflict"
    assert result["collision"]["kind"] == "unmanaged_launcher_collision"
    assert launcher.read_text(encoding="utf-8") == "unrelated owner"
    assert runner_called is False


def test_other_managed_runtime_cannot_claim_the_same_launcher(tmp_path: Path) -> None:
    runtime_root = tmp_path / "managed"
    suffix = ".cmd" if os.name == "nt" else ""
    launcher = (runtime_root / "bin" / f"claude{suffix}").resolve()
    other_install = (runtime_root / "packages" / "other-runtime" / "1").resolve()
    other_install.mkdir(parents=True)
    manifest = {
        "schema": cli_installer.MANIFEST_SCHEMA,
        "state": "active",
        "runtimeId": "other-runtime",
        "installDir": str(other_install),
        "launcherPath": str(launcher),
    }
    manifest_path = runtime_root / "manifests" / "other-runtime.json"
    manifest_path.parent.mkdir(parents=True)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    result = perform_cli_action(
        tmp_path,
        "claude-code",
        "install",
        approved=True,
        approval_id="approval-install",
        runtime_root=runtime_root,
        npm_path="npm",
        resolver=_release,
        runner=_runner,
    )

    assert result["status"] == "launcher_conflict"
    assert result["collision"] == {
        "kind": "managed_launcher_collision",
        "ownerRuntimeId": "other-runtime",
        "launcherPath": str(launcher),
    }
    assert not launcher.exists()


def test_launcher_promotion_failure_rolls_manifest_and_launcher_back(
    tmp_path: Path,
    monkeypatch,
) -> None:
    runtime_root = tmp_path / "managed"
    installed = perform_cli_action(
        tmp_path,
        "claude-code",
        "install",
        approved=True,
        approval_id="approval-first",
        runtime_root=runtime_root,
        npm_path="npm",
        resolver=_release,
        runner=_runner,
    )
    launcher = Path(installed["launcherPath"])
    before = launcher.read_bytes()
    real_write = cli_installer.atomic_write_text
    failed_once = False

    def fail_first_launcher_write(path, text, **kwargs):
        nonlocal failed_once
        if Path(path) == launcher and not failed_once:
            failed_once = True
            raise OSError("fixture promotion failure")
        return real_write(path, text, **kwargs)

    monkeypatch.setattr(cli_installer, "atomic_write_text", fail_first_launcher_write)
    failed = perform_cli_action(
        tmp_path,
        "claude-code",
        "update",
        approved=True,
        approval_id="approval-update",
        runtime_root=runtime_root,
        npm_path="npm",
        resolver=_release,
        runner=_runner,
    )

    assert failed["status"] == "failed"
    assert launcher.read_bytes() == before
    assert installer_status("claude-code", runtime_root=runtime_root)["ready"] is True
