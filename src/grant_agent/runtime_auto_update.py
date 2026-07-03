from __future__ import annotations

import json
import os
import subprocess
import time
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .models import RuntimeInstallStatus, utc_now_iso
from .runtimes import (
    detect_runtime_statuses,
    invalidate_runtime_status_cache,
    runtime_adapter_map,
)
from .runtimes.base import runtime_subprocess_env
from .subprocess_utils import hidden_windows_subprocess_kwargs

DEFAULT_RUNTIME_UPDATE_IDS = ("openclaw", "hermes", "opencode")
DEFAULT_UPDATE_TTL_SECONDS = 6 * 60 * 60
DEFAULT_UPDATE_TIMEOUT_SECONDS = 900


def runtime_auto_update_receipt_path(root: Path) -> Path:
    return root / ".agent_control" / "runtime_update_preflight.json"


def latest_runtime_auto_update_receipt(root: Path) -> dict[str, Any]:
    path = runtime_auto_update_receipt_path(root)
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def ensure_runtime_auto_update(
    root: Path,
    *,
    runtime_ids: list[str] | tuple[str, ...] | None = None,
    force: bool = False,
    dry_run: bool = False,
    ttl_seconds: int = DEFAULT_UPDATE_TTL_SECONDS,
    timeout_seconds: int = DEFAULT_UPDATE_TIMEOUT_SECONDS,
    extra_env: dict[str, str] | None = None,
) -> dict[str, Any]:
    root = Path(root).resolve()
    runtime_ids = tuple(
        _normalize_runtime_id(item)
        for item in (runtime_ids or DEFAULT_RUNTIME_UPDATE_IDS)
        if _normalize_runtime_id(item)
    )
    if not force and not dry_run and ttl_seconds > 0:
        cached = latest_runtime_auto_update_receipt(root)
        if _receipt_is_fresh(cached, ttl_seconds=ttl_seconds):
            cached = dict(cached)
            cached["cacheHit"] = True
            cached["skippedReason"] = "recent_successful_preflight"
            return cached

    started_at = utc_now_iso()
    started = time.monotonic()
    adapters = runtime_adapter_map()
    before_statuses = {
        item.runtime_id: item
        for item in detect_runtime_statuses(root, force=True)
        if item.runtime_id in runtime_ids
    }
    rows: list[dict[str, Any]] = []
    for runtime_id in runtime_ids:
        adapter = adapters.get(runtime_id)
        before_status = before_statuses.get(runtime_id)
        if adapter is None:
            rows.append(
                _runtime_update_row(
                    runtime_id=runtime_id,
                    status="failed",
                    reason="unknown_runtime",
                    before=before_status,
                )
            )
            continue
        if before_status is None:
            try:
                before_status = adapter.doctor(root)
            except Exception as exc:  # pragma: no cover - defensive runtime failure
                rows.append(
                    _runtime_update_row(
                        runtime_id=runtime_id,
                        status="failed",
                        reason=f"doctor_failed: {exc}",
                    )
                )
                continue
        if not before_status.detected:
            rows.append(
                _runtime_update_row(
                    runtime_id=runtime_id,
                    status="failed",
                    reason="runtime_not_detected",
                    before=before_status,
                )
            )
            continue
        update_available = bool(before_status.update_available)
        if not force and not update_available:
            rows.append(
                _runtime_update_row(
                    runtime_id=runtime_id,
                    status="skipped",
                    reason="already_current_or_update_not_reported",
                    before=before_status,
                )
            )
            continue
        update = adapter.update(root)
        command = str(update.get("command") or "").strip()
        if not command:
            rows.append(
                _runtime_update_row(
                    runtime_id=runtime_id,
                    status="failed",
                    reason="missing_update_command",
                    before=before_status,
                )
            )
            continue
        if dry_run:
            rows.append(
                _runtime_update_row(
                    runtime_id=runtime_id,
                    status="planned",
                    reason="dry_run",
                    before=before_status,
                    command=command,
                    follow_up=str(update.get("follow_up") or ""),
                )
            )
            continue
        rows.append(
            _run_runtime_update_command(
                root,
                runtime_id=runtime_id,
                command=command,
                follow_up=str(update.get("follow_up") or ""),
                before=before_status,
                timeout_seconds=timeout_seconds,
                extra_env=extra_env or {},
            )
        )

    invalidate_runtime_status_cache(root)
    after_status_objects = {
        item.runtime_id: item
        for item in detect_runtime_statuses(root, force=True)
        if item.runtime_id in runtime_ids
    }
    for row in rows:
        if row.get("status") != "updated":
            continue
        runtime_id = str(row.get("runtimeId") or "")
        after_status = after_status_objects.get(runtime_id)
        row["after"] = asdict(after_status) if after_status is not None else {}
        if after_status is None:
            row["status"] = "failed"
            row["reason"] = "update_completed_but_after_status_missing"
        elif after_status.update_available:
            row["status"] = "failed"
            row["reason"] = "update_completed_but_runtime_still_reports_update_available"
    after_statuses = {
        runtime_id: asdict(item)
        for runtime_id, item in after_status_objects.items()
    }
    failed = [row for row in rows if row.get("status") == "failed"]
    planned = [row for row in rows if row.get("status") == "planned"]
    executed = [row for row in rows if row.get("status") == "updated"]
    receipt = {
        "schema": "fluxio.runtime_auto_update.v1",
        "receiptId": f"runtime_update_{uuid.uuid4().hex[:10]}",
        "startedAt": started_at,
        "completedAt": utc_now_iso(),
        "root": str(root),
        "runtimeIds": list(runtime_ids),
        "force": bool(force),
        "dryRun": bool(dry_run),
        "status": (
            "failed"
            if failed
            else ("planned" if planned else "passed")
        ),
        "updatedCount": len(executed),
        "failedCount": len(failed),
        "skippedCount": len([row for row in rows if row.get("status") == "skipped"]),
        "durationMs": int((time.monotonic() - started) * 1000),
        "runtimes": rows,
        "afterRuntimeStatuses": after_statuses,
    }
    if not dry_run:
        path = runtime_auto_update_receipt_path(root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    return receipt


def _run_runtime_update_command(
    root: Path,
    *,
    runtime_id: str,
    command: str,
    follow_up: str,
    before: RuntimeInstallStatus,
    timeout_seconds: int,
    extra_env: dict[str, str],
) -> dict[str, Any]:
    env = runtime_subprocess_env(root)
    env.update(extra_env)
    started = time.monotonic()
    try:
        completed = subprocess.run(  # noqa: S603
            command,
            shell=True,
            cwd=str(root),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            check=False,
            **hidden_windows_subprocess_kwargs(),
        )
    except subprocess.TimeoutExpired as exc:
        return _runtime_update_row(
            runtime_id=runtime_id,
            status="failed",
            reason=f"update_timed_out_after_{timeout_seconds}s",
            before=before,
            command=command,
            follow_up=follow_up,
            duration_ms=int((time.monotonic() - started) * 1000),
            stdout=_preview(exc.stdout),
            stderr=_preview(exc.stderr),
            exit_code=124,
        )
    except OSError as exc:
        return _runtime_update_row(
            runtime_id=runtime_id,
            status="failed",
            reason=f"update_launch_failed: {exc}",
            before=before,
            command=command,
            follow_up=follow_up,
            duration_ms=int((time.monotonic() - started) * 1000),
        )
    return _runtime_update_row(
        runtime_id=runtime_id,
        status="updated" if completed.returncode == 0 else "failed",
        reason="update_command_completed" if completed.returncode == 0 else "update_command_failed",
        before=before,
        command=command,
        follow_up=follow_up,
        duration_ms=int((time.monotonic() - started) * 1000),
        stdout=_preview(completed.stdout),
        stderr=_preview(completed.stderr),
        exit_code=completed.returncode,
    )


def _runtime_update_row(
    *,
    runtime_id: str,
    status: str,
    reason: str,
    before: RuntimeInstallStatus | None = None,
    command: str = "",
    follow_up: str = "",
    duration_ms: int = 0,
    stdout: str = "",
    stderr: str = "",
    exit_code: int | None = None,
) -> dict[str, Any]:
    return {
        "runtimeId": runtime_id,
        "status": status,
        "reason": reason,
        "command": command,
        "followUp": follow_up,
        "exitCode": exit_code,
        "durationMs": duration_ms,
        "stdoutPreview": stdout,
        "stderrPreview": stderr,
        "before": asdict(before) if before is not None else {},
    }


def _receipt_is_fresh(receipt: dict[str, Any], *, ttl_seconds: int) -> bool:
    if not receipt or receipt.get("status") != "passed":
        return False
    completed_at = str(receipt.get("completedAt") or "")
    if not completed_at:
        return False
    try:
        from datetime import datetime

        parsed = datetime.fromisoformat(completed_at.replace("Z", "+00:00"))
    except ValueError:
        return False
    age_seconds = time.time() - parsed.timestamp()
    return 0 <= age_seconds <= ttl_seconds


def _normalize_runtime_id(value: object) -> str:
    normalized = str(value or "").strip().lower().replace("_", "-")
    aliases = {
        "open-code": "opencode",
        "opencode-native": "opencode",
        "openclaw-local": "openclaw",
    }
    return aliases.get(normalized, normalized)


def _preview(value: object, limit: int = 1200) -> str:
    if isinstance(value, bytes):
        text = value.decode("utf-8", errors="replace")
    else:
        text = str(value or "")
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    return text[:limit]
