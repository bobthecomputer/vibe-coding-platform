from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .subprocess_utils import hidden_windows_subprocess_kwargs


HARNESS_JOB_SCHEMA = "neyvia.harness_job.v1"
TERMINAL_JOB_STATUSES = {"completed", "failed", "cancelled", "interrupted"}
MAX_HARNESS_JOBS = 100


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_id(value: object, fallback: str = "harness-job") -> str:
    text = "".join(
        character
        for character in str(value or "").strip()
        if character.isalnum() or character in {"-", "_"}
    )
    return (text[:100] or fallback).lower()


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(
        f"{path.name}.tmp.{os.getpid()}.{uuid.uuid4().hex[:8]}"
    )
    temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(temporary, 0o600)
    except OSError:
        pass
    temporary.replace(path)


@contextmanager
def _exclusive_job_lock(path: Path) -> Iterator[None]:
    lock_path = path.with_suffix(path.suffix + ".lock")
    deadline = time.monotonic() + 10
    descriptor = -1
    while descriptor < 0:
        try:
            descriptor = os.open(
                lock_path,
                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                0o600,
            )
        except FileExistsError:
            try:
                if time.time() - lock_path.stat().st_mtime > 60:
                    lock_path.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.monotonic() >= deadline:
                raise RuntimeError(f"Timed out waiting for Harness job lock: {path.name}")
            time.sleep(0.05)
    try:
        os.write(descriptor, f"{os.getpid()}\n".encode("ascii"))
        yield
    finally:
        try:
            os.close(descriptor)
        except OSError:
            pass
        lock_path.unlink(missing_ok=True)


class HarnessJobStore:
    def __init__(self, root: Path) -> None:
        self.root = Path(root).expanduser().resolve(strict=True)
        self.jobs_root = self.root / ".agent_control" / "harness_jobs"
        self.jobs_root.mkdir(parents=True, exist_ok=True)

    def job_path(self, job_id: object) -> Path:
        safe_id = _safe_id(job_id)
        if not safe_id.startswith("harness-job-"):
            raise ValueError("Invalid Harness job id.")
        return self.jobs_root / f"{safe_id}.json"

    def load(self, job_id: object, *, reconcile: bool = True) -> dict[str, Any]:
        path = self.job_path(job_id)
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise KeyError(f"Harness job not found: {job_id}") from exc
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Harness job record is unreadable: {path.name}") from exc
        if not isinstance(payload, dict) or payload.get("schema") != HARNESS_JOB_SCHEMA:
            raise RuntimeError(f"Harness job record has an unsupported schema: {path.name}")
        if reconcile and payload.get("status") in {"queued", "running", "cancelling"}:
            pid = int(payload.get("pid") or 0)
            command_line = _process_command_line(pid) if pid else ""
            if pid and (
                not _process_alive(pid)
                or not _is_harness_worker_command(command_line, str(payload["id"]))
            ):
                payload = self._mark_interrupted_if_stale(payload["id"], pid)
        return payload

    def _mark_interrupted_if_stale(self, job_id: object, expected_pid: int) -> dict[str, Any]:
        """Reconcile a dead worker without overwriting a newer terminal update."""

        path = self.job_path(job_id)
        with _exclusive_job_lock(path):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except FileNotFoundError as exc:
                raise KeyError(f"Harness job not found: {job_id}") from exc
            if not isinstance(payload, dict):
                raise RuntimeError(f"Harness job record is invalid: {path.name}")
            if (
                payload.get("status") not in {"queued", "running", "cancelling"}
                or int(payload.get("pid") or 0) != int(expected_pid)
            ):
                return payload
            payload.update(
                {
                    "status": "interrupted",
                    "finishedAt": _utc_now(),
                    "updatedAt": _utc_now(),
                    "error": (
                        "The Harness worker stopped before writing a terminal result. "
                        "The job can be launched again from the saved request."
                    ),
                }
            )
            _atomic_write_json(path, payload)
            return payload

    def list(self, *, limit: int = 50) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        paths = sorted(
            self.jobs_root.glob("harness-job-*.json"),
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        )
        for path in paths[: max(1, min(int(limit), MAX_HARNESS_JOBS))]:
            try:
                rows.append(self.load(path.stem))
            except (KeyError, OSError, RuntimeError, ValueError):
                continue
        return rows

    def create(self, request: dict[str, Any]) -> dict[str, Any]:
        now = _utc_now()
        job_id = f"harness-job-{uuid.uuid4().hex}"
        message = str(request.get("message") or request.get("objective") or "").strip()
        mode = (
            "orchestration"
            if str(request.get("mode") or "").strip().lower() == "orchestration"
            else "direct"
        )
        payload = {
            "schema": HARNESS_JOB_SCHEMA,
            "id": job_id,
            "status": "queued",
            "mode": mode,
            "harnessId": str(
                request.get("harnessId")
                or request.get("runtime")
                or request.get("runtimeId")
                or "codex"
            ),
            "harnessLabel": str(request.get("harnessLabel") or ""),
            "runtime": str(request.get("runtime") or request.get("runtimeId") or "codex"),
            "workspacePath": str(request.get("workspacePath") or self.root),
            "prompt": message,
            "promptPreview": " ".join(message.split())[:240],
            "request": request,
            "pid": None,
            "createdAt": now,
            "startedAt": None,
            "updatedAt": now,
            "finishedAt": None,
            "result": None,
            "error": "",
            "logPath": str(self.jobs_root / f"{job_id}.log"),
        }
        _atomic_write_json(self.job_path(job_id), payload)
        self._prune()
        return payload

    def start(self, job_id: object) -> dict[str, Any]:
        job = self.load(job_id, reconcile=False)
        if job.get("status") != "queued":
            raise RuntimeError(f"Harness job is not queued: {job.get('status')}")
        log_path = Path(str(job["logPath"]))
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_handle = log_path.open("a", encoding="utf-8")
        worker_path = Path(__file__).resolve().with_name("harness_job_worker.py")
        command = [
            sys.executable,
            str(worker_path),
            "--root",
            str(self.root),
            "--job-id",
            str(job["id"]),
        ]
        child_env = os.environ.copy()
        package_source_root = Path(__file__).resolve().parents[1]
        existing_pythonpath = str(child_env.get("PYTHONPATH") or "").strip()
        pythonpath_parts = [str(package_source_root)]
        if existing_pythonpath:
            pythonpath_parts.append(existing_pythonpath)
        child_env["PYTHONPATH"] = os.pathsep.join(pythonpath_parts)
        launch_kwargs: dict[str, Any] = {
            "cwd": str(self.root),
            "stdin": subprocess.DEVNULL,
            "stdout": log_handle,
            "stderr": subprocess.STDOUT,
            "env": child_env,
            **hidden_windows_subprocess_kwargs(),
        }
        if os.name == "nt":
            launch_kwargs["creationflags"] = int(
                launch_kwargs.get("creationflags", 0)
            ) | int(getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        else:
            launch_kwargs["start_new_session"] = True
        try:
            process = subprocess.Popen(command, **launch_kwargs)  # noqa: S603
        except (OSError, subprocess.SubprocessError) as exc:
            self.update(
                job["id"],
                status="failed",
                finishedAt=_utc_now(),
                error=f"Harness worker could not start: {type(exc).__name__}: {exc}"[:4000],
            )
            raise RuntimeError("Harness worker could not start.") from exc
        finally:
            log_handle.close()
        started = self.mark_started(
            job["id"],
            pid=process.pid,
            worker_command=command,
        )
        threading.Thread(
            target=process.wait,
            name=f"neyvia-harness-reaper-{process.pid}",
            daemon=True,
        ).start()
        return started

    def mark_started(
        self,
        job_id: object,
        *,
        pid: int,
        worker_command: list[str] | None = None,
    ) -> dict[str, Any]:
        """Record the worker PID without reviving an already terminal job."""

        path = self.job_path(job_id)
        with _exclusive_job_lock(path):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except FileNotFoundError as exc:
                raise KeyError(f"Harness job not found: {job_id}") from exc
            if not isinstance(payload, dict):
                raise RuntimeError(f"Harness job record is invalid: {path.name}")
            if payload.get("status") in TERMINAL_JOB_STATUSES:
                return payload
            current_pid = int(payload.get("pid") or 0)
            if (
                worker_command
                and payload.get("status") == "running"
                and current_pid > 0
                and current_pid != int(pid)
                and not payload.get("workerCommand")
            ):
                # On Windows, a venv launcher may spawn the real interpreter
                # and exit before the parent records the launcher PID. The
                # worker self-registers its real PID first; keep that
                # authoritative PID and attach only the verified command.
                payload["workerCommand"] = worker_command
                payload["updatedAt"] = _utc_now()
                _atomic_write_json(path, payload)
                return payload
            payload.update(
                {
                    "status": "running",
                    "pid": int(pid),
                    "startedAt": payload.get("startedAt") or _utc_now(),
                    "updatedAt": _utc_now(),
                }
            )
            if worker_command:
                payload["workerCommand"] = worker_command
            _atomic_write_json(path, payload)
            return payload

    def update(self, job_id: object, **changes: Any) -> dict[str, Any]:
        path = self.job_path(job_id)
        with _exclusive_job_lock(path):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except FileNotFoundError as exc:
                raise KeyError(f"Harness job not found: {job_id}") from exc
            if not isinstance(payload, dict):
                raise RuntimeError(f"Harness job record is invalid: {path.name}")
            payload.update(changes)
            payload["updatedAt"] = _utc_now()
            _atomic_write_json(path, payload)
            return payload

    def finish(
        self,
        job_id: object,
        *,
        result: dict[str, Any] | None = None,
        error: str = "",
    ) -> dict[str, Any]:
        current = self.load(job_id, reconcile=False)
        if current.get("status") in {"cancelled", "cancelling"}:
            return self.update(
                job_id,
                status="cancelled",
                finishedAt=_utc_now(),
                pid=None,
            )
        return self.update(
            job_id,
            status="failed" if error else "completed",
            result=result,
            error=str(error or "")[:4000],
            finishedAt=_utc_now(),
            pid=None,
        )

    def cancel(self, job_id: object) -> dict[str, Any]:
        job = self.load(job_id, reconcile=False)
        if job.get("status") in TERMINAL_JOB_STATUSES:
            return job
        pid = int(job.get("pid") or 0)
        if pid <= 0:
            return self.update(
                job["id"],
                status="cancelled",
                finishedAt=_utc_now(),
                error="Cancelled before the Harness worker started.",
            )
        command_line = _process_command_line(pid)
        expected = str(job["id"])
        if not _is_harness_worker_command(command_line, expected):
            raise RuntimeError(
                "Refusing to stop a PID that cannot be verified as this Harness worker."
            )
        self.update(job["id"], status="cancelling")
        _terminate_process_tree(pid)
        return self.update(
            job["id"],
            status="cancelled",
            pid=None,
            finishedAt=_utc_now(),
            error="Cancelled by the operator.",
        )

    def _prune(self) -> None:
        paths = sorted(
            self.jobs_root.glob("harness-job-*.json"),
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        )
        for path in paths[MAX_HARNESS_JOBS:]:
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(payload, dict) and payload.get("status") in TERMINAL_JOB_STATUSES:
                path.unlink(missing_ok=True)
                path.with_suffix(".log").unlink(missing_ok=True)


def _process_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    proc_stat = Path(f"/proc/{pid}/stat")
    if proc_stat.is_file():
        try:
            # Linux keeps an exited child visible until its parent reaps it.
            # State Z is not an executing Harness worker and must reconcile.
            remainder = proc_stat.read_text(encoding="utf-8").rsplit(")", 1)[1]
            if remainder.strip().split(maxsplit=1)[0] == "Z":
                return False
        except (IndexError, OSError):
            pass
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _is_harness_worker_command(command_line: str, job_id: str) -> bool:
    worker_markers = (
        "grant_agent.harness_job_worker",
        "grant_agent/harness_job_worker.py",
        "grant_agent\\harness_job_worker.py",
    )
    return bool(job_id) and job_id in command_line and any(
        marker in command_line for marker in worker_markers
    )


def _process_command_line(pid: int) -> str:
    proc_path = Path(f"/proc/{pid}/cmdline")
    if proc_path.is_file():
        try:
            return proc_path.read_bytes().replace(b"\0", b" ").decode(
                "utf-8",
                errors="replace",
            )
        except OSError:
            return ""
    if os.name == "nt":
        command = [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            (
                "(Get-CimInstance Win32_Process -Filter "
                f"'ProcessId = {int(pid)}').CommandLine"
            ),
        ]
    else:
        command = ["ps", "-p", str(pid), "-o", "command="]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
            **(hidden_windows_subprocess_kwargs() if os.name == "nt" else {}),
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return completed.stdout.strip() if completed.returncode == 0 else ""


def _terminate_process_tree(pid: int) -> None:
    if os.name == "nt":
        completed = subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
            **hidden_windows_subprocess_kwargs(),
        )
        if completed.returncode not in {0, 128} and _process_alive(pid):
            raise RuntimeError(f"Could not stop Harness worker PID {pid}.")
        return
    try:
        process_group = os.getpgid(pid)
    except OSError:
        process_group = pid
    try:
        os.killpg(process_group, signal.SIGTERM)
    except OSError:
        os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + 8
    while _process_alive(pid) and time.monotonic() < deadline:
        time.sleep(0.1)
    if _process_alive(pid):
        try:
            os.killpg(process_group, signal.SIGKILL)
        except OSError:
            os.kill(pid, signal.SIGKILL)
