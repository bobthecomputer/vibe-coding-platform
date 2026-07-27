from __future__ import annotations

from pathlib import Path
from unittest import mock

import pytest

from grant_agent.desktop_bridge import (
    DesktopBridgeError,
    _install_bundled_image_skill,
    dispatch_desktop_command,
)


def test_desktop_bridge_reads_the_durable_conversation_snapshot(tmp_path: Path) -> None:
    snapshot = dispatch_desktop_command(
        tmp_path,
        "get_neyvia_conversations_command",
        {"limit": 5},
    )

    assert snapshot["schema"] == "neyvia.conversation-snapshot.v1"
    assert snapshot["conversations"] == []


def test_desktop_bridge_rejects_commands_outside_the_product_allowlist(
    tmp_path: Path,
) -> None:
    with pytest.raises(DesktopBridgeError, match="not allowed"):
        dispatch_desktop_command(tmp_path, "delete_everything_command", {})


def test_desktop_bridge_installs_and_allows_the_bundled_image_skill(
    tmp_path: Path,
) -> None:
    _install_bundled_image_skill(tmp_path)
    installed = tmp_path / ".codex" / "skills" / "imagegen" / "SKILL.md"
    assert installed.is_file()
    assert "name: imagegen" in installed.read_text(encoding="utf-8")

    with mock.patch(
        "grant_agent.web_backend.FluxioWebBackend.dispatch",
        return_value={"status": "checked"},
    ) as dispatch:
        result = dispatch_desktop_command(
            tmp_path,
            "image_playground_operation_command",
            {"operation": "generate"},
        )

    assert result == {"status": "checked"}
    dispatch.assert_called_once()
