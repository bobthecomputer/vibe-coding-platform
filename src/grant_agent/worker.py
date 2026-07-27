from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import shlex
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .cluster import (
    ClusterRegistry,
    build_local_worker_capabilities,
    current_host_id,
)
from .runtimes.base import runtime_subprocess_env
from .self_repair import execute_self_repair_job, is_self_repair_job
from .subprocess_utils import hidden_windows_subprocess_kwargs


WORKER_STATE_SCHEMA = "fluxio.worker_state.v1"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _worker_state_path(root: Path) -> Path:
    return root / ".agent_control" / "worker_state.json"


def _worker_pid_path(root: Path) -> Path:
    return root / ".agent_control" / "worker.pid"


def _read_worker_state(root: Path) -> dict[str, Any]:
    try:
        payload = json.loads(_worker_state_path(root).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def _pid_is_alive(process_id: int) -> bool:
    if process_id <= 0:
        return False
    try:
        os.kill(process_id, 0)
    except OSError:
        return False
    return True


def _claim_worker_process(root: Path) -> None:
    pid_path = _worker_pid_path(root)
    try:
        existing_pid = int(pid_path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        existing_pid = 0
    if existing_pid and existing_pid != os.getpid() and _pid_is_alive(existing_pid):
        raise RuntimeError(f"Fluxio worker is already running with PID {existing_pid}.")
    pid_path.parent.mkdir(parents=True, exist_ok=True)
    pid_path.write_text(f"{os.getpid()}\n", encoding="utf-8")


def _release_worker_process(root: Path) -> None:
    pid_path = _worker_pid_path(root)
    try:
        owned_pid = int(pid_path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return
    if owned_pid == os.getpid():
        try:
            pid_path.unlink()
        except OSError:
            pass


def _write_worker_state(
    root: Path,
    *,
    status: str,
    host_id: str,
    controller: str,
    result: dict[str, Any] | None = None,
    error: str = "",
) -> dict[str, Any]:
    previous = _read_worker_state(root)
    now = _utc_now()
    claimed = bool((result or {}).get("claimed"))
    payload = {
        "schema": WORKER_STATE_SCHEMA,
        "status": status,
        "pid": os.getpid(),
        "parentPid": os.getppid() if hasattr(os, "getppid") else 0,
        "hostId": host_id,
        "mode": "controller" if controller else "local",
        "controller": controller,
        "startedAt": previous.get("startedAt") or now,
        "updatedAt": now,
        "lastClaimedJob": claimed,
        "lastJobId": str((result or {}).get("job", {}).get("jobId") or ""),
        "lastError": error,
    }
    _atomic_write_json(_worker_state_path(root), payload)
    return payload


def _json_request(
    base_url: str,
    path: str,
    payload: dict[str, Any] | None = None,
    *,
    token: str = "",
    method: str = "POST",
    timeout: float = 30.0,
) -> dict[str, Any]:
    url = urllib.parse.urljoin(base_url.rstrip("/") + "/", path.lstrip("/"))
    body = json.dumps(payload or {}).encode("utf-8") if method != "GET" else None
    request = urllib.request.Request(
        url,
        data=body,
        method=method,
        headers={"Content-Type": "application/json", "User-Agent": "fluxio-worker/1"},
    )
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        decoded = response.read().decode("utf-8", errors="replace")
    result = json.loads(decoded) if decoded.strip() else {}
    return result.get("data", result) if isinstance(result, dict) else {}


def _load_token(root: Path, token_file: str = "") -> str:
    if os.environ.get("FLUXIO_WORKER_TOKEN"):
        return str(os.environ["FLUXIO_WORKER_TOKEN"]).strip()
    if os.environ.get("FLUXIO_CLUSTER_WORKER_TOKEN"):
        return str(os.environ["FLUXIO_CLUSTER_WORKER_TOKEN"]).strip()
    candidates = []
    if token_file:
        candidates.append(Path(token_file).expanduser())
    candidates.append(root / ".agent_control" / "cluster_worker_token.txt")
    for candidate in candidates:
        try:
            token = candidate.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if token:
            return token
    return ""


def _command_args(command: object) -> list[str]:
    if isinstance(command, list):
        return [str(item) for item in command]
    try:
        return shlex.split(str(command or ""), posix=(os.name != "nt"))
    except ValueError:
        return []


def _snapshot_files(root: Path) -> dict[str, tuple[int, int]]:
    snapshot: dict[str, tuple[int, int]] = {}
    skip = {".git", ".agent_control", ".agent_runs", "node_modules", ".venv", "venv", "__pycache__"}
    if not root.exists():
        return snapshot
    scanned = 0
    for current_root, dirnames, filenames in os.walk(root):
        dirnames[:] = [item for item in dirnames if item not in skip]
        current = Path(current_root)
        for filename in filenames:
            scanned += 1
            if scanned > 8000:
                return snapshot
            path = current / filename
            try:
                stat = path.stat()
                snapshot[str(path.relative_to(root)).replace("\\", "/")] = (int(stat.st_mtime_ns), int(stat.st_size))
            except OSError:
                continue
    return snapshot


def _changed_files(before: dict[str, tuple[int, int]], after: dict[str, tuple[int, int]]) -> list[str]:
    changed = [
        path
        for path, value in after.items()
        if before.get(path) != value
    ]
    return sorted(changed)[:240]


def _workspace_mappings_from_env() -> dict[str, str]:
    raw = str(os.environ.get("FLUXIO_WORKSPACE_MAPPINGS") or "").strip()
    mappings: dict[str, str] = {}
    for pair in raw.split(";"):
        if "=" not in pair:
            continue
        key, value = pair.split("=", 1)
        if key.strip() and value.strip():
            mappings[key.strip()] = value.strip()
    return mappings


def _workspace_for_job(job: dict[str, Any], payload: dict[str, Any], root: Path) -> Path:
    workspace_id = str(job.get("workspaceId") or payload.get("workspaceId") or "").strip()
    mappings = _workspace_mappings_from_env()
    mapped = mappings.get(workspace_id) if workspace_id else ""
    workspace = Path(
        mapped
        or str(
            payload.get("execution_root")
            or payload.get("executionRoot")
            or payload.get("workspace_root")
            or payload.get("workspaceRoot")
            or root
        )
    ).expanduser()
    if not workspace.is_absolute():
        workspace = root / workspace
    return workspace.resolve()


def _materialize_coordination_manifest(workspace: Path, payload: dict[str, Any]) -> Path | None:
    coordination = payload.get("coordination")
    if not isinstance(coordination, dict) or not coordination:
        return None
    path = workspace / ".agent_control" / "mission_coordination" / "current.json"
    _atomic_write_json(path, coordination)
    return path


def execute_job(job: dict[str, Any], lease: dict[str, Any], *, root: Path) -> dict[str, Any]:
    payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    command = payload.get("command") or payload.get("launch_command") or payload.get("launchCommand")
    args = _command_args(command)
    workspace = _workspace_for_job(job, payload, root)
    timeout = max(1, int(payload.get("timeoutSeconds") or payload.get("timeout_seconds") or 1800))
    coordination_path = _materialize_coordination_manifest(workspace, payload)
    worker_env = runtime_subprocess_env(workspace)
    worker_env["FLUXIO_MISSION_ID"] = str(job.get("missionId") or payload.get("missionId") or "")
    worker_env["FLUXIO_PROJECT_WORKSPACE_ID"] = str(
        payload.get("projectWorkspaceId") or payload.get("workspaceId") or job.get("workspaceId") or ""
    )
    if coordination_path is not None:
        worker_env["FLUXIO_COORDINATION_MANIFEST"] = str(coordination_path)
    before = _snapshot_files(workspace)
    if is_self_repair_job(job):
        result = execute_self_repair_job(
            job,
            workspace=workspace,
            env=worker_env,
            timeout_seconds=timeout,
        )
        after = _snapshot_files(workspace)
        changed_files = _changed_files(before, after)
        result["changedFiles"] = sorted(
            set(changed_files) | set(result.get("changedFiles", []))
        )[:240]
        return result
    if str(payload.get("runner") or "").strip().lower() == "computer_use_twin":
        from .computer_use_twin import execute_cluster_twin_job

        return execute_cluster_twin_job(payload, root=workspace)
    if not args:
        return {
            "status": "blocked",
            "detail": "Worker claimed the job, but no executable command was provided.",
            "returnCode": -1,
            "stdout": "",
            "stderr": "",
            "changedFiles": [],
        }
    try:
        completed = subprocess.run(  # noqa: S603
            args,
            cwd=str(workspace),
            env=worker_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            **hidden_windows_subprocess_kwargs(),
        )
        after = _snapshot_files(workspace)
        return {
            "status": "completed" if completed.returncode == 0 else "failed",
            "detail": "Worker job completed." if completed.returncode == 0 else "Worker job failed.",
            "returnCode": completed.returncode,
            "stdout": completed.stdout[-4000:],
            "stderr": completed.stderr[-4000:],
            "changedFiles": _changed_files(before, after),
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "status": "failed",
            "detail": f"Worker job exceeded timeout of {timeout} seconds.",
            "returnCode": -1,
            "stdout": str(exc.stdout or "")[-4000:],
            "stderr": str(exc.stderr or "")[-4000:],
            "changedFiles": [],
        }
    except Exception as exc:
        return {
            "status": "failed",
            "detail": f"Worker could not execute job: {exc}",
            "returnCode": -1,
            "stdout": "",
            "stderr": "",
            "changedFiles": [],
        }


def _start_local_lease_heartbeat(
    registry: ClusterRegistry,
    *,
    lease_id: str,
    host_id: str,
    process_id: int,
    interval_seconds: float = 15.0,
) -> tuple[threading.Event, threading.Thread]:
    stop = threading.Event()

    def _loop() -> None:
        while not stop.wait(max(1.0, interval_seconds)):
            try:
                registry.heartbeat_lease(
                    lease_id=lease_id,
                    host_id=host_id,
                    process_id=process_id,
                )
            except Exception:
                return

    thread = threading.Thread(target=_loop, daemon=True)
    thread.start()
    return stop, thread


def _start_controller_lease_heartbeat(
    *,
    root: Path,
    controller: str,
    token: str,
    host_id: str,
    lease_id: str,
    process_id: int,
    interval_seconds: float = 15.0,
) -> tuple[threading.Event, threading.Thread]:
    stop = threading.Event()

    def _loop() -> None:
        while not stop.wait(max(1.0, interval_seconds)):
            payload = build_local_worker_capabilities(root, host_id=host_id)
            payload["leaseId"] = lease_id
            payload["processId"] = process_id
            try:
                _json_request(
                    controller,
                    "/api/cluster/worker/heartbeat",
                    payload,
                    token=token,
                )
            except Exception:
                return

    thread = threading.Thread(target=_loop, daemon=True)
    thread.start()
    return stop, thread


def run_local_worker_once(root: Path, *, host_id: str = "") -> dict[str, Any]:
    registry = ClusterRegistry(root)
    resolved_host_id = host_id or current_host_id()
    capabilities = build_local_worker_capabilities(
        root,
        host_id=resolved_host_id,
        current_load=registry.active_host_load(resolved_host_id),
    )
    claimed = registry.claim_next_job(capabilities)
    job = claimed.get("job")
    lease = claimed.get("lease")
    if not job or not lease:
        return {"ok": True, "claimed": False, "host": claimed.get("host")}
    registry.heartbeat_lease(
        lease_id=lease["leaseId"],
        host_id=capabilities["hostId"],
        process_id=os.getpid(),
    )
    registry.record_event(
        job_id=job["jobId"],
        lease_id=lease["leaseId"],
        host_id=capabilities["hostId"],
        kind="worker.started",
        message="Worker started local job execution.",
    )
    payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    workspace = _workspace_for_job(job, payload, root)
    process = registry.register_process(
        process_id=os.getpid(),
        parent_process_id=os.getppid() if hasattr(os, "getppid") else 0,
        host_id=capabilities["hostId"],
        job_id=job["jobId"],
        lease_id=lease["leaseId"],
        mission_id=str(job.get("missionId") or ""),
        kind="cluster_worker_job",
        command=str(payload.get("command") or payload.get("launchCommand") or ""),
        cwd=str(workspace),
        ttl_seconds=max(1, int(payload.get("timeoutSeconds") or payload.get("timeout_seconds") or 1800)) + 120,
    )
    stop, thread = _start_local_lease_heartbeat(
        registry,
        lease_id=lease["leaseId"],
        host_id=capabilities["hostId"],
        process_id=os.getpid(),
    )
    try:
        result = execute_job(job, lease, root=root)
    finally:
        stop.set()
        thread.join(timeout=1)
    for event in result.get("phaseEvents", []):
        if not isinstance(event, dict):
            continue
        registry.record_event(
            job_id=job["jobId"],
            lease_id=lease["leaseId"],
            host_id=capabilities["hostId"],
            kind=str(event.get("kind") or "worker.phase"),
            message=str(event.get("message") or "Worker phase completed."),
            payload=event.get("payload") if isinstance(event.get("payload"), dict) else {},
        )
    completed = registry.complete_job(
        job_id=job["jobId"],
        lease_id=lease["leaseId"],
        host_id=capabilities["hostId"],
        status=result["status"],
        detail=result["detail"],
        artifacts=result.get("artifacts", []),
        changed_files=result.get("changedFiles", []),
        result=result,
    )
    registry.complete_process(
        process_key=str(process.get("processKey") or ""),
        process_id=os.getpid(),
        host_id=capabilities["hostId"],
        status=result["status"],
        reason=result["detail"],
    )
    return {"ok": True, "claimed": True, "job": completed.get("job"), "result": result}


def run_controller_worker_once(
    *,
    root: Path,
    controller: str,
    token: str,
    host_id: str = "",
) -> dict[str, Any]:
    capabilities = build_local_worker_capabilities(root, host_id=host_id or current_host_id())
    claimed = _json_request(
        controller,
        "/api/cluster/worker/claim",
        capabilities,
        token=token,
    )
    job = claimed.get("job")
    lease = claimed.get("lease")
    if not job or not lease:
        return {"ok": True, "claimed": False, "host": claimed.get("host")}
    heartbeat_payload = dict(capabilities)
    heartbeat_payload["leaseId"] = lease["leaseId"]
    heartbeat_payload["processId"] = os.getpid()
    _json_request(
        controller,
        "/api/cluster/worker/heartbeat",
        heartbeat_payload,
        token=token,
    )
    _json_request(
        controller,
        "/api/cluster/worker/events",
        {
            "jobId": job["jobId"],
            "leaseId": lease["leaseId"],
            "hostId": capabilities["hostId"],
            "kind": "worker.started",
            "message": "Worker started remote job execution.",
        },
        token=token,
    )
    payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    workspace = _workspace_for_job(job, payload, root)
    _json_request(
        controller,
        "/api/cluster/worker/events",
        {
            "jobId": job["jobId"],
            "leaseId": lease["leaseId"],
            "hostId": capabilities["hostId"],
            "kind": "worker.process_registered",
            "message": "Worker registered remote job process.",
            "payload": {
                "processId": os.getpid(),
                "parentProcessId": os.getppid() if hasattr(os, "getppid") else 0,
                "missionId": str(job.get("missionId") or ""),
                "processKind": "cluster_worker_job",
                "command": str(payload.get("command") or payload.get("launchCommand") or ""),
                "cwd": str(workspace),
                "ttlSeconds": max(1, int(payload.get("timeoutSeconds") or payload.get("timeout_seconds") or 1800)) + 120,
            },
        },
        token=token,
    )
    stop, thread = _start_controller_lease_heartbeat(
        root=root,
        controller=controller,
        token=token,
        host_id=capabilities["hostId"],
        lease_id=lease["leaseId"],
        process_id=os.getpid(),
    )
    try:
        result = execute_job(job, lease, root=root)
    finally:
        stop.set()
        thread.join(timeout=1)
    for event in result.get("phaseEvents", []):
        if not isinstance(event, dict):
            continue
        _json_request(
            controller,
            "/api/cluster/worker/events",
            {
                "jobId": job["jobId"],
                "leaseId": lease["leaseId"],
                "hostId": capabilities["hostId"],
                "kind": str(event.get("kind") or "worker.phase"),
                "message": str(event.get("message") or "Worker phase completed."),
                "payload": event.get("payload") if isinstance(event.get("payload"), dict) else {},
            },
            token=token,
        )
    completed = _json_request(
        controller,
        "/api/cluster/worker/complete",
        {
            "jobId": job["jobId"],
            "leaseId": lease["leaseId"],
            "hostId": capabilities["hostId"],
            "status": result["status"],
            "detail": result["detail"],
            "artifacts": result.get("artifacts", []),
            "changedFiles": result.get("changedFiles", []),
            "result": result,
        },
        token=token,
    )
    _json_request(
        controller,
        "/api/cluster/worker/events",
        {
            "jobId": job["jobId"],
            "leaseId": lease["leaseId"],
            "hostId": capabilities["hostId"],
            "kind": "worker.process_completed",
            "message": "Worker job process finished.",
            "payload": {
                "processId": os.getpid(),
                "status": result["status"],
                "reason": result["detail"],
            },
        },
        token=token,
    )
    return {"ok": True, "claimed": True, "job": completed.get("job"), "result": result}


def build_worker_doctor(root: Path, *, host_id: str = "") -> dict[str, Any]:
    capabilities = build_local_worker_capabilities(root, host_id=host_id or current_host_id())
    return {
        "schema": "fluxio.worker_doctor.v1",
        "status": "ready" if capabilities["runtimes"] else "limited",
        "root": str(root),
        "capabilities": capabilities,
        "issues": [] if capabilities["runtimes"] else ["No Fluxio runtimes were detected for this worker root."],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a Fluxio cluster worker.")
    parser.add_argument("--root", default=".", help="Local worker root path")
    parser.add_argument("--controller", default="", help="NAS controller base URL")
    parser.add_argument("--host-id", default="", help="Stable worker host id")
    parser.add_argument("--token-file", default="", help="Worker token file")
    parser.add_argument("--poll-seconds", type=float, default=10.0)
    parser.add_argument(
        "--max-jobs",
        type=int,
        default=int(os.environ.get("FLUXIO_WORKER_MAX_JOBS", "1") or 1),
        help="Maximum jobs this worker may execute concurrently",
    )
    parser.add_argument(
        "--startup-gate-file",
        default="",
        help="Advertise readiness but do not claim jobs while this transaction gate exists.",
    )
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--doctor", action="store_true")
    args = parser.parse_args(argv)

    root = Path(args.root).expanduser().resolve()
    if args.doctor:
        print(json.dumps(build_worker_doctor(root, host_id=args.host_id), indent=2))
        return 0

    token = _load_token(root, args.token_file)
    if args.controller and not token:
        print(json.dumps({"ok": False, "error": "Worker token is required for remote controller polling."}, indent=2))
        return 2

    host_id = args.host_id or current_host_id()
    try:
        _claim_worker_process(root)
    except RuntimeError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 3

    _write_worker_state(
        root,
        status="starting",
        host_id=host_id,
        controller=args.controller,
    )
    exit_code = 0
    executor: concurrent.futures.ThreadPoolExecutor | None = None
    try:
        max_jobs = max(1, min(16, int(args.max_jobs or 1)))
        if not args.once:
            executor = concurrent.futures.ThreadPoolExecutor(
                max_workers=max_jobs,
                thread_name_prefix="fluxio-worker",
            )
            futures: set[concurrent.futures.Future] = set()
        while True:
            startup_gated = bool(
                args.startup_gate_file
                and Path(args.startup_gate_file).expanduser().is_file()
            )
            if startup_gated:
                capabilities = build_local_worker_capabilities(root, host_id=host_id)
                if args.controller:
                    _json_request(
                        args.controller,
                        "/api/cluster/worker/heartbeat",
                        capabilities,
                        token=token,
                    )
                else:
                    ClusterRegistry(root).heartbeat_host(capabilities)
                _write_worker_state(
                    root,
                    status="idle",
                    host_id=host_id,
                    controller=args.controller,
                    result={"claimed": False, "job": {}, "startupGated": True},
                )
                if args.once:
                    return 0
                time.sleep(max(0.25, min(1.0, float(args.poll_seconds))))
                continue
            if not args.once:
                completed = {future for future in futures if future.done()}
                for future in completed:
                    futures.remove(future)
                    try:
                        result = future.result()
                        print(json.dumps(result, indent=2))
                    except Exception as exc:
                        result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
                        print(json.dumps(result, indent=2))
                while len(futures) < max_jobs:
                    runner = run_controller_worker_once if args.controller else run_local_worker_once
                    if args.controller:
                        future = executor.submit(
                            runner,
                            root=root,
                            controller=args.controller,
                            token=token,
                            host_id=host_id,
                        )
                    else:
                        future = executor.submit(runner, root, host_id=host_id)
                    futures.add(future)
                    if len(futures) >= max_jobs:
                        break
                _write_worker_state(
                    root,
                    status="working" if futures else "idle",
                    host_id=host_id,
                    controller=args.controller,
                    result={"claimed": bool(futures), "job": {}},
                )
                concurrent.futures.wait(
                    futures,
                    timeout=max(1.0, float(args.poll_seconds)),
                    return_when=concurrent.futures.FIRST_COMPLETED,
                )
                continue
            try:
                if args.controller:
                    result = run_controller_worker_once(
                        root=root,
                        controller=args.controller,
                        token=token,
                        host_id=host_id,
                    )
                else:
                    result = run_local_worker_once(root, host_id=host_id)
                _write_worker_state(
                    root,
                    status="working" if result.get("claimed") else "idle",
                    host_id=host_id,
                    controller=args.controller,
                    result=result,
                )
                print(json.dumps(result, indent=2))
                exit_code = 0
            except Exception as exc:
                exit_code = 1
                failure = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
                _write_worker_state(
                    root,
                    status="degraded",
                    host_id=host_id,
                    controller=args.controller,
                    error=failure["error"],
                )
                print(json.dumps(failure, indent=2))
            if args.once:
                return exit_code
            time.sleep(max(1.0, float(args.poll_seconds)))
    except KeyboardInterrupt:
        return 130
    finally:
        if executor is not None:
            executor.shutdown(wait=False, cancel_futures=True)
        previous = _read_worker_state(root)
        _write_worker_state(
            root,
            status="stopped",
            host_id=host_id,
            controller=args.controller,
            error=str(previous.get("lastError") or ""),
        )
        _release_worker_process(root)


if __name__ == "__main__":
    raise SystemExit(main())
