"""Bounded Tauri bridge into Neyvia's durable Python backend.

The browser build reaches :class:`FluxioWebBackend` over ``/api/backend``.
Tauri's asset protocol has no HTTP backend, so the desktop shell invokes this
module through one local command instead. Keeping the dispatch here means web
and desktop share the same SQLite lifecycle and runtime behavior.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any


MAX_REQUEST_BYTES = 2 * 1024 * 1024

# This is deliberately narrower than FluxioWebBackend.dispatch. Native Tauri
# commands remain authoritative for keyring, URL, filesystem-picker, and other
# operating-system operations.
ALLOWED_DESKTOP_COMMANDS = frozenset(
    {
        "append_neyvia_conversation_turn_command",
        "approval_modes_command",
        "create_neyvia_conversation_command",
        "create_neyvia_orchestration_plan_command",
        "create_neyvia_question_branch_command",
        "get_capability_os_snapshot_command",
        "get_neyvia_attention_inbox_command",
        "get_neyvia_conversation_command",
        "get_neyvia_conversations_command",
        "inspect_managed_cli_runtime_command",
        "image_playground_operation_command",
        "record_neyvia_synthesis_command",
        "reopen_neyvia_conversation_command",
        "retrieve_neyvia_context_command",
        "send_agent_chat_command",
        "set_approval_mode_command",
        "set_neyvia_conversation_project_command",
        "set_neyvia_conversation_title_command",
        "settle_neyvia_conversation_command",
        "snooze_neyvia_conversation_command",
        "transition_neyvia_agent_node_command",
        "wake_neyvia_conversation_command",
    }
)


class DesktopBridgeError(RuntimeError):
    """Raised when a desktop request cannot enter the bounded backend bridge."""


def _install_bundled_image_skill(state_root: Path) -> None:
    source = (
        Path(__file__).resolve().parents[2]
        / ".codex"
        / "skills"
        / "imagegen"
        / "SKILL.md"
    )
    destination = state_root / ".codex" / "skills" / "imagegen" / "SKILL.md"
    if destination.exists() or not source.is_file():
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def dispatch_desktop_command(
    root: Path,
    command: str,
    payload: dict[str, Any] | None = None,
) -> Any:
    normalized = str(command or "").strip()
    if normalized not in ALLOWED_DESKTOP_COMMANDS:
        raise DesktopBridgeError(f"Desktop backend command is not allowed: {normalized or '<empty>'}")
    state_root = root.expanduser().resolve()
    state_root.mkdir(parents=True, exist_ok=True)
    if normalized == "image_playground_operation_command":
        _install_bundled_image_skill(state_root)

    from .web_backend import FluxioWebBackend

    backend = FluxioWebBackend(state_root, state_root)
    return backend.dispatch(normalized, dict(payload or {}))


def main() -> int:
    parser = argparse.ArgumentParser(description="Dispatch one bounded Neyvia desktop backend command.")
    parser.add_argument("--root", required=True)
    args = parser.parse_args()

    raw = sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1)
    if len(raw) > MAX_REQUEST_BYTES:
        print(json.dumps({"ok": False, "error": "Desktop backend request is too large."}))
        return 2
    try:
        request = json.loads(raw.decode("utf-8") or "{}")
        if not isinstance(request, dict):
            raise DesktopBridgeError("Desktop backend request must be a JSON object.")
        payload = request.get("payload")
        if payload is not None and not isinstance(payload, dict):
            raise DesktopBridgeError("Desktop backend payload must be a JSON object.")
        result = dispatch_desktop_command(
            Path(args.root),
            str(request.get("command") or ""),
            payload,
        )
        print(json.dumps({"ok": True, "data": result}, ensure_ascii=False))
        return 0
    except (DesktopBridgeError, RuntimeError, ValueError, KeyError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
