from __future__ import annotations

import hashlib
import json
import os
import platform
import secrets
import signal
import socket
import sqlite3
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .models import utc_now_iso
from .subprocess_utils import hidden_windows_subprocess_kwargs

CLUSTER_SCHEMA_VERSION = "fluxio.cluster_registry.v1"
DEFAULT_LEASE_TTL_SECONDS = 90
DEFAULT_HOST_STALE_SECONDS = 120
DEFAULT_PROCESS_STALE_SECONDS = 5 * 60
DEFAULT_PROCESS_TTL_SECONDS = 60 * 60
PROCESS_ACTIVE_STATUSES = {"registered", "launching", "running"}
RUNTIME_DETECTION_CACHE_SECONDS = 60.0
_RUNTIME_DETECTION_CACHE: dict[tuple[str, str], tuple[float, list[str]]] = {}
_RUNTIME_DETECTION_LOCK = threading.Lock()
NAS_EXECUTION_POLICY_DEFAULT = "efficient"
NAS_EXECUTION_POLICIES = {"control_only", "disabled", "efficient", "unrestricted"}
DEFAULT_CLUSTER_HOSTS = (
    {
        "host_id": "ASUS-ROG-STRIX",
        "label": "ASUS ROG Strix",
        "host_type": "workstation",
        "role": "primary_worker",
        "tailscale_ip": "100.88.38.20",
        "os_name": "windows",
        "max_concurrent_jobs": 2,
    },
    {
        "host_id": "Sysnology",
        "label": "Synology NAS",
        "host_type": "nas_control",
        "role": "controller_storage",
        "tailscale_ip": "100.125.54.118",
        "os_name": "linux",
        "max_concurrent_jobs": 1,
    },
    {
        "host_id": "ZENPAUL",
        "label": "ZENPAUL",
        "host_type": "workstation",
        "role": "opportunistic_worker",
        "tailscale_ip": "100.124.56.115",
        "os_name": "windows",
        "max_concurrent_jobs": 1,
    },
    {
        "host_id": "ASUSPSDLB",
        "label": "ASUSPSDLB",
        "host_type": "workstation",
        "role": "opportunistic_worker",
        "tailscale_ip": "100.126.194.37",
        "os_name": "windows",
        "max_concurrent_jobs": 1,
    },
)


class _ClosingConnection(sqlite3.Connection):
    def __exit__(self, exc_type: object, exc: object, traceback: object) -> bool:
        result = super().__exit__(exc_type, exc, traceback)
        self.close()
        return bool(result)


@dataclass
class WorkerCapabilities:
    host_id: str
    label: str = ""
    host_type: str = "workstation"
    role: str = "worker"
    tailscale_ip: str = ""
    os_name: str = ""
    runtimes: list[str] = field(default_factory=list)
    capabilities: list[str] = field(default_factory=list)
    workspace_mappings: dict[str, str] = field(default_factory=dict)
    max_concurrent_jobs: int = 1
    current_load: int = 0
    cpu_percent: float = 0.0
    memory_percent: float = 0.0


def current_host_id() -> str:
    configured = str(os.environ.get("FLUXIO_HOST_ID") or "").strip()
    if configured:
        return configured
    return (socket.gethostname() or platform.node() or "unknown-host").strip()


def current_host_type(root: Path | None = None) -> str:
    host = current_host_id().lower()
    root_text = str(root or "").replace("\\", "/").lower()
    if "sysnology" in host or root_text.startswith("/volume1/") or "/volume1/" in root_text:
        return "nas_control"
    return "workstation"


def nas_execution_policy() -> str:
    raw = str(os.environ.get("FLUXIO_NAS_EXECUTION_POLICY") or "").strip().lower()
    if not raw and "FLUXIO_ALLOW_NAS_RUNTIME_FALLBACK" in os.environ:
        return "efficient" if _truthy(os.environ.get("FLUXIO_ALLOW_NAS_RUNTIME_FALLBACK")) else "control_only"
    aliases = {
        "": NAS_EXECUTION_POLICY_DEFAULT,
        "control": "control_only",
        "controller": "control_only",
        "controller_only": "control_only",
        "off": "disabled",
        "false": "disabled",
        "0": "disabled",
        "full": "unrestricted",
        "true": "efficient",
        "1": "efficient",
        "yes": "efficient",
    }
    policy = aliases.get(raw, raw)
    return policy if policy in NAS_EXECUTION_POLICIES else NAS_EXECUTION_POLICY_DEFAULT


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_time(value: object) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = f"{text[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _json_dumps(value: object) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True)


def _json_loads(value: object, fallback: Any) -> Any:
    if value in {None, ""}:
        return fallback
    try:
        return json.loads(str(value))
    except json.JSONDecodeError:
        return fallback


def _normalize_host_id(value: object) -> str:
    text = str(value or "").strip()
    return text or current_host_id()


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class ClusterRegistry:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser().resolve()
        self.control_dir = self.root / ".agent_control"
        self.control_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.control_dir / "cluster_registry.sqlite3"
        self._ensure_schema()
        self.seed_default_hosts()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            str(self.db_path),
            timeout=30,
            factory=_ClosingConnection,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=30000")
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=NORMAL")
        connection.execute("PRAGMA foreign_keys=ON")
        return connection

    def _ensure_schema(self) -> None:
        with self._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS hosts (
                    host_id TEXT PRIMARY KEY,
                    label TEXT NOT NULL DEFAULT '',
                    host_type TEXT NOT NULL DEFAULT 'workstation',
                    role TEXT NOT NULL DEFAULT 'worker',
                    tailscale_ip TEXT NOT NULL DEFAULT '',
                    os_name TEXT NOT NULL DEFAULT '',
                    online INTEGER NOT NULL DEFAULT 0,
                    capabilities_json TEXT NOT NULL DEFAULT '[]',
                    runtimes_json TEXT NOT NULL DEFAULT '[]',
                    workspace_mappings_json TEXT NOT NULL DEFAULT '{}',
                    max_concurrent_jobs INTEGER NOT NULL DEFAULT 1,
                    current_load INTEGER NOT NULL DEFAULT 0,
                    cpu_percent REAL NOT NULL DEFAULT 0,
                    memory_percent REAL NOT NULL DEFAULT 0,
                    last_heartbeat_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    mission_id TEXT NOT NULL DEFAULT '',
                    workspace_id TEXT NOT NULL DEFAULT '',
                    lane_role TEXT NOT NULL DEFAULT '',
                    runtime_id TEXT NOT NULL DEFAULT '',
                    job_kind TEXT NOT NULL DEFAULT 'runtime_lane',
                    status TEXT NOT NULL DEFAULT 'queued',
                    preferred_host TEXT NOT NULL DEFAULT '',
                    assigned_host TEXT NOT NULL DEFAULT '',
                    lease_id TEXT NOT NULL DEFAULT '',
                    required_capabilities_json TEXT NOT NULL DEFAULT '[]',
                    planned_file_scope_json TEXT NOT NULL DEFAULT '[]',
                    required_artifacts_json TEXT NOT NULL DEFAULT '[]',
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    status_detail TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    completed_at TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS leases (
                    lease_id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL,
                    host_id TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    heartbeat_at TEXT NOT NULL DEFAULT '',
                    expires_at TEXT NOT NULL DEFAULT '',
                    process_id INTEGER NOT NULL DEFAULT 0,
                    cancel_reason TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL DEFAULT '',
                    lease_id TEXT NOT NULL DEFAULT '',
                    host_id TEXT NOT NULL DEFAULT '',
                    kind TEXT NOT NULL,
                    message TEXT NOT NULL DEFAULT '',
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS artifacts (
                    artifact_id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL DEFAULT '',
                    lease_id TEXT NOT NULL DEFAULT '',
                    host_id TEXT NOT NULL DEFAULT '',
                    kind TEXT NOT NULL DEFAULT 'artifact',
                    path TEXT NOT NULL DEFAULT '',
                    url TEXT NOT NULL DEFAULT '',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS managed_processes (
                    process_key TEXT PRIMARY KEY,
                    process_id INTEGER NOT NULL DEFAULT 0,
                    parent_process_id INTEGER NOT NULL DEFAULT 0,
                    host_id TEXT NOT NULL DEFAULT '',
                    job_id TEXT NOT NULL DEFAULT '',
                    lease_id TEXT NOT NULL DEFAULT '',
                    mission_id TEXT NOT NULL DEFAULT '',
                    kind TEXT NOT NULL DEFAULT 'process',
                    command TEXT NOT NULL DEFAULT '',
                    cwd TEXT NOT NULL DEFAULT '',
                    port INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'registered',
                    heartbeat_at TEXT NOT NULL DEFAULT '',
                    started_at TEXT NOT NULL DEFAULT '',
                    expires_at TEXT NOT NULL DEFAULT '',
                    completed_at TEXT NOT NULL DEFAULT '',
                    termination_reason TEXT NOT NULL DEFAULT '',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    updated_at TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
                CREATE INDEX IF NOT EXISTS idx_jobs_mission ON jobs(mission_id);
                CREATE INDEX IF NOT EXISTS idx_leases_job_status ON leases(job_id, status);
                CREATE INDEX IF NOT EXISTS idx_events_job ON events(job_id);
                CREATE INDEX IF NOT EXISTS idx_managed_processes_status ON managed_processes(status);
                CREATE INDEX IF NOT EXISTS idx_managed_processes_job ON managed_processes(job_id);
                """
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
            )
            db.execute(
                "INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)",
                ("schema", CLUSTER_SCHEMA_VERSION),
            )

    def seed_default_hosts(self) -> None:
        now = utc_now_iso()
        with self._connect() as db:
            for host in DEFAULT_CLUSTER_HOSTS:
                db.execute(
                    """
                    INSERT INTO hosts (
                        host_id, label, host_type, role, tailscale_ip, os_name,
                        online, capabilities_json, runtimes_json,
                        workspace_mappings_json, max_concurrent_jobs, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, 0, '[]', '[]', '{}', ?, ?)
                    ON CONFLICT(host_id) DO NOTHING
                    """,
                    (
                        host["host_id"],
                        host["label"],
                        host["host_type"],
                        host["role"],
                        host["tailscale_ip"],
                        host["os_name"],
                        int(host["max_concurrent_jobs"]),
                        now,
                    ),
                )

    def ensure_worker_token(self) -> str:
        token_path = self.control_dir / "cluster_worker_token.txt"
        env_token = str(os.environ.get("FLUXIO_CLUSTER_WORKER_TOKEN") or "").strip()
        if env_token:
            return env_token
        if token_path.exists():
            token = token_path.read_text(encoding="utf-8").strip()
            if token:
                return token
        token = secrets.token_urlsafe(32)
        token_path.write_text(token + "\n", encoding="utf-8")
        try:
            os.chmod(token_path, 0o600)
        except OSError:
            pass
        return token

    def verify_worker_token(self, authorization: str) -> bool:
        token = self.ensure_worker_token()
        candidate = str(authorization or "").strip()
        if candidate.lower().startswith("bearer "):
            candidate = candidate[7:].strip()
        return bool(candidate) and secrets.compare_digest(_sha256(candidate), _sha256(token))

    def heartbeat_host(self, payload: dict[str, Any]) -> dict[str, Any]:
        capabilities = _capabilities_from_payload(payload, self.root)
        now = utc_now_iso()
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO hosts (
                    host_id, label, host_type, role, tailscale_ip, os_name,
                    online, capabilities_json, runtimes_json,
                    workspace_mappings_json, max_concurrent_jobs, current_load,
                    cpu_percent, memory_percent, last_heartbeat_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(host_id) DO UPDATE SET
                    label=excluded.label,
                    host_type=excluded.host_type,
                    role=excluded.role,
                    tailscale_ip=excluded.tailscale_ip,
                    os_name=excluded.os_name,
                    online=1,
                    capabilities_json=excluded.capabilities_json,
                    runtimes_json=excluded.runtimes_json,
                    workspace_mappings_json=excluded.workspace_mappings_json,
                    max_concurrent_jobs=excluded.max_concurrent_jobs,
                    current_load=excluded.current_load,
                    cpu_percent=excluded.cpu_percent,
                    memory_percent=excluded.memory_percent,
                    last_heartbeat_at=excluded.last_heartbeat_at,
                    updated_at=excluded.updated_at
                """,
                (
                    capabilities.host_id,
                    capabilities.label or capabilities.host_id,
                    capabilities.host_type,
                    capabilities.role,
                    capabilities.tailscale_ip,
                    capabilities.os_name,
                    _json_dumps(capabilities.capabilities),
                    _json_dumps(capabilities.runtimes),
                    _json_dumps(capabilities.workspace_mappings),
                    max(1, int(capabilities.max_concurrent_jobs or 1)),
                    max(0, int(capabilities.current_load or 0)),
                    float(capabilities.cpu_percent or 0),
                    float(capabilities.memory_percent or 0),
                    now,
                    now,
                ),
            )
        return {"ok": True, "host": self.get_host(capabilities.host_id)}

    def get_host(self, host_id: str) -> dict[str, Any]:
        self.mark_stale_hosts()
        with self._connect() as db:
            row = db.execute("SELECT * FROM hosts WHERE host_id = ?", (host_id,)).fetchone()
        return _host_row_to_payload(row) if row else {}

    def list_hosts(self) -> list[dict[str, Any]]:
        self.mark_stale_hosts()
        with self._connect() as db:
            rows = db.execute("SELECT * FROM hosts ORDER BY host_type, host_id").fetchall()
        return [_host_row_to_payload(row) for row in rows]

    @staticmethod
    def _active_host_load_db(db: sqlite3.Connection, host_id: str) -> int:
        row = db.execute(
            """
            SELECT COUNT(*) AS active_count
            FROM leases
            JOIN jobs ON jobs.job_id = leases.job_id
            WHERE leases.host_id = ?
              AND leases.status = 'active'
              AND jobs.status IN ('leased', 'running')
            """,
            (host_id,),
        ).fetchone()
        return int(row["active_count"] if row else 0)

    def active_host_load(self, host_id: str) -> int:
        with self._connect() as db:
            return self._active_host_load_db(db, host_id)

    def _refresh_host_load_db(self, db: sqlite3.Connection, host_id: str) -> int:
        load = self._active_host_load_db(db, host_id)
        db.execute(
            "UPDATE hosts SET current_load = ?, updated_at = ? WHERE host_id = ?",
            (load, utc_now_iso(), host_id),
        )
        return load

    def mark_stale_hosts(self, stale_seconds: int = DEFAULT_HOST_STALE_SECONDS) -> int:
        cutoff = _utc_now() - timedelta(seconds=max(1, int(stale_seconds)))
        changed = 0
        with self._connect() as db:
            rows = db.execute(
                "SELECT host_id, online, last_heartbeat_at FROM hosts WHERE online = 1"
            ).fetchall()
            for row in rows:
                heartbeat = _parse_time(row["last_heartbeat_at"])
                if heartbeat is None or heartbeat < cutoff:
                    db.execute(
                        "UPDATE hosts SET online = 0, current_load = 0, updated_at = ? WHERE host_id = ?",
                        (utc_now_iso(), row["host_id"]),
                    )
                    changed += 1
        return changed

    def expire_stale_leases(self) -> int:
        now = _utc_now()
        changed = 0
        with self._connect() as db:
            rows = db.execute(
                "SELECT lease_id, job_id, expires_at FROM leases WHERE status = 'active'"
            ).fetchall()
            for row in rows:
                expires_at = _parse_time(row["expires_at"])
                if expires_at is None or expires_at >= now:
                    continue
                db.execute(
                    """
                    UPDATE leases SET status = 'expired', cancel_reason = ?,
                        updated_at = ? WHERE lease_id = ?
                    """,
                    ("lease_heartbeat_expired", utc_now_iso(), row["lease_id"]),
                )
                db.execute(
                    """
                    UPDATE jobs SET status = 'queued', assigned_host = '',
                        lease_id = '', status_detail = ?, updated_at = ?
                    WHERE job_id = ? AND lease_id = ? AND status IN ('leased', 'running')
                    """,
                    (
                        "Worker lease expired; job returned to the queue.",
                        utc_now_iso(),
                        row["job_id"],
                        row["lease_id"],
                    ),
                )
                self._append_event_db(
                    db,
                    job_id=row["job_id"],
                    lease_id=row["lease_id"],
                    host_id="",
                    kind="lease.expired",
                    message="Worker lease expired; job was requeued.",
                    payload={},
                )
                changed += 1
        return changed

    def upsert_job(
        self,
        *,
        job_id: str = "",
        mission_id: str = "",
        workspace_id: str = "",
        lane_role: str = "",
        runtime_id: str = "",
        job_kind: str = "runtime_lane",
        preferred_host: str = "",
        required_capabilities: list[str] | None = None,
        planned_file_scope: list[str] | None = None,
        required_artifacts: list[str] | None = None,
        payload: dict[str, Any] | None = None,
        status: str = "queued",
        status_detail: str = "",
    ) -> dict[str, Any]:
        resolved_job_id = job_id or f"job_{uuid.uuid4().hex[:12]}"
        now = utc_now_iso()
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO jobs (
                    job_id, mission_id, workspace_id, lane_role, runtime_id,
                    job_kind, status, preferred_host, required_capabilities_json,
                    planned_file_scope_json, required_artifacts_json, payload_json,
                    status_detail, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    mission_id=excluded.mission_id,
                    workspace_id=excluded.workspace_id,
                    lane_role=excluded.lane_role,
                    runtime_id=excluded.runtime_id,
                    job_kind=excluded.job_kind,
                    preferred_host=excluded.preferred_host,
                    required_capabilities_json=excluded.required_capabilities_json,
                    planned_file_scope_json=excluded.planned_file_scope_json,
                    required_artifacts_json=excluded.required_artifacts_json,
                    payload_json=excluded.payload_json,
                    status_detail=excluded.status_detail,
                    updated_at=excluded.updated_at
                """,
                (
                    resolved_job_id,
                    mission_id,
                    workspace_id,
                    lane_role,
                    runtime_id,
                    job_kind,
                    status,
                    preferred_host,
                    _json_dumps(required_capabilities or []),
                    _json_dumps(planned_file_scope or []),
                    _json_dumps(required_artifacts or []),
                    _json_dumps(payload or {}),
                    status_detail,
                    now,
                    now,
                ),
            )
            self._append_event_db(
                db,
                job_id=resolved_job_id,
                lease_id="",
                host_id="",
                kind="job.queued",
                message=status_detail or "Cluster job queued.",
                payload={"missionId": mission_id, "runtimeId": runtime_id, "laneRole": lane_role},
            )
        return self.get_job(resolved_job_id)

    def get_job(self, job_id: str) -> dict[str, Any]:
        with self._connect() as db:
            row = db.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
        return _job_row_to_payload(row) if row else {}

    def list_jobs(self, *, limit: int = 100) -> list[dict[str, Any]]:
        self.expire_stale_leases()
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM jobs ORDER BY updated_at DESC LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()
        return [_job_row_to_payload(row) for row in rows]

    def assign_job(
        self,
        job_id: str,
        *,
        preferred_host: str = "",
        allow_remote: bool = False,
        allow_nas_fallback: bool = True,
        lease_ttl_seconds: int = DEFAULT_LEASE_TTL_SECONDS,
    ) -> dict[str, Any]:
        self.expire_stale_leases()
        job = self.get_job(job_id)
        if not job:
            return {"ok": False, "error": f"Unknown cluster job: {job_id}"}
        conflict = self._active_scope_conflict(job)
        if conflict:
            detail = (
                "Waiting for active lease "
                f"{conflict.get('leaseId', '')} on overlapping workspace files."
            )
            self._mark_scope_waiting(job_id, detail=detail, conflict=conflict)
            return {"ok": False, "job": self.get_job(job_id), "error": "file_scope_conflict"}
        host = self.choose_host(
            job,
            preferred_host=preferred_host or job.get("preferredHost", ""),
            allow_remote=allow_remote,
            allow_nas_fallback=allow_nas_fallback,
        )
        if not host:
            self.update_job_status(
                job_id,
                "queued",
                status_detail="No healthy worker can currently claim this job.",
            )
            return {"ok": False, "job": self.get_job(job_id), "error": "no_healthy_worker"}
        lease = self._create_lease(job_id, host["hostId"], lease_ttl_seconds=lease_ttl_seconds)
        return {"ok": True, "host": host, "lease": lease, "job": self.get_job(job_id)}

    def choose_host(
        self,
        job: dict[str, Any],
        *,
        preferred_host: str = "",
        allow_remote: bool = False,
        allow_nas_fallback: bool = True,
    ) -> dict[str, Any]:
        current = current_host_id()
        hosts = self.list_hosts()
        job_runtime = str(job.get("runtimeId") or "").strip().lower()
        required = {str(item).strip().lower() for item in job.get("requiredCapabilities", []) if str(item).strip()}
        effective_allow_nas_fallback = bool(allow_nas_fallback) and _job_allows_nas_fallback(job)

        def compatible(host: dict[str, Any]) -> bool:
            if not host.get("online"):
                return False
            if int(host.get("currentLoad") or 0) >= int(host.get("maxConcurrentJobs") or 1):
                return False
            runtimes = {str(item).strip().lower() for item in host.get("runtimes", [])}
            capabilities = {str(item).strip().lower() for item in host.get("capabilities", [])}
            if job_runtime and runtimes and job_runtime not in runtimes:
                return False
            if required and not required.issubset(capabilities | runtimes):
                return False
            if host.get("hostType") == "nas_control" and not effective_allow_nas_fallback:
                return False
            if not _same_host_id(host.get("hostId", ""), current) and not _host_has_workspace_locality(host, job):
                return False
            return True

        if preferred_host:
            preferred = next((host for host in hosts if host["hostId"] == preferred_host), None)
            if preferred and compatible(preferred):
                return preferred

        candidates = [host for host in hosts if compatible(host)]
        if not allow_remote:
            candidates = [
                host
                for host in candidates
                if _same_host_id(host.get("hostId", ""), current)
            ]
        if not candidates:
            return {}

        def score(host: dict[str, Any]) -> tuple[int, int, float, str]:
            host_type = str(host.get("hostType") or "")
            role = str(host.get("role") or "")
            workstation_bonus = 0 if host_type == "workstation" else 20
            primary_bonus = 0 if role == "primary_worker" else 5
            local_bonus = 0 if _same_host_id(host.get("hostId", ""), current) else 2
            return (
                workstation_bonus + primary_bonus + local_bonus,
                int(host.get("currentLoad") or 0),
                float(host.get("memoryPercent") or 0),
                str(host.get("hostId") or ""),
            )

        return sorted(candidates, key=score)[0]

    def claim_next_job(
        self,
        host_payload: dict[str, Any],
        *,
        lease_ttl_seconds: int = DEFAULT_LEASE_TTL_SECONDS,
    ) -> dict[str, Any]:
        heartbeat = self.heartbeat_host(host_payload)
        host = heartbeat["host"]
        self.expire_stale_leases()
        with self._connect() as db:
            # Serialize capacity checks and lease creation so concurrent worker
            # threads cannot claim the same job or exceed the advertised limit.
            db.execute("BEGIN IMMEDIATE")
            active_load = self._refresh_host_load_db(db, host["hostId"])
            host = {**host, "currentLoad": active_load}
            if active_load >= int(host.get("maxConcurrentJobs") or 1):
                return {"ok": True, "job": None, "lease": None, "host": host}

            rows = db.execute(
                """
                SELECT * FROM jobs
                WHERE status = 'queued'
                ORDER BY created_at ASC
                """
            ).fetchall()
            for row in rows:
                job = _job_row_to_payload(row)
                conflict = self._active_scope_conflict(job, db=db)
                if conflict:
                    self._mark_scope_waiting(
                        job["jobId"],
                        detail=(
                            "Waiting for another active worker lease on overlapping "
                            "workspace files."
                        ),
                        conflict=conflict,
                        db=db,
                    )
                    continue
                chosen = self.choose_host(
                    job,
                    preferred_host=job.get("preferredHost", ""),
                    allow_remote=True,
                    allow_nas_fallback=_job_allows_nas_fallback(job),
                )
                if chosen.get("hostId") != host.get("hostId"):
                    continue
                lease = self._create_lease(
                    job["jobId"],
                    host["hostId"],
                    lease_ttl_seconds=lease_ttl_seconds,
                    db=db,
                )
                return {"ok": True, "job": self.get_job(job["jobId"]), "lease": lease, "host": host}
        return {"ok": True, "job": None, "lease": None, "host": host}

    def _active_scope_conflict(
        self,
        job: dict[str, Any],
        *,
        db: sqlite3.Connection | None = None,
    ) -> dict[str, Any]:
        planned_scope = _normalized_scope(job.get("plannedFileScope", []))
        if not planned_scope:
            return {}
        workspace_id = str(job.get("workspaceId") or "")
        job_id = str(job.get("jobId") or "")
        owns_db = db is None
        connection = db or self._connect()
        try:
            rows = connection.execute(
                """
                SELECT jobs.*, leases.lease_id AS active_lease_id
                FROM jobs
                JOIN leases ON leases.lease_id = jobs.lease_id
                WHERE jobs.status IN ('leased', 'running')
                    AND leases.status = 'active'
                    AND jobs.job_id != ?
                    AND jobs.workspace_id = ?
                """,
                (job_id, workspace_id),
            ).fetchall()
            for row in rows:
                other = _job_row_to_payload(row)
                other_scope = _normalized_scope(other.get("plannedFileScope", []))
                if _scopes_overlap(planned_scope, other_scope):
                    lease_id = str(row["active_lease_id"] or other.get("leaseId") or "")
                    return {
                        "jobId": other.get("jobId", ""),
                        "leaseId": lease_id,
                        "hostId": other.get("assignedHost", ""),
                        "plannedFileScope": other.get("plannedFileScope", []),
                    }
        finally:
            if owns_db:
                connection.close()
        return {}

    def _mark_scope_waiting(
        self,
        job_id: str,
        *,
        detail: str,
        conflict: dict[str, Any],
        db: sqlite3.Connection | None = None,
    ) -> None:
        owns_db = db is None
        connection = db or self._connect()
        try:
            now = utc_now_iso()
            connection.execute(
                """
                UPDATE jobs SET status = 'queued', status_detail = ?,
                    updated_at = ? WHERE job_id = ?
                """,
                (detail, now, job_id),
            )
            self._append_event_db(
                connection,
                job_id=job_id,
                lease_id="",
                host_id=str(conflict.get("hostId", "")),
                kind="job.waiting_for_file_scope",
                message=detail,
                payload={"conflict": conflict},
            )
            if owns_db:
                connection.commit()
        finally:
            if owns_db:
                connection.close()

    def heartbeat_lease(
        self,
        *,
        lease_id: str,
        host_id: str,
        process_id: int = 0,
        ttl_seconds: int = DEFAULT_LEASE_TTL_SECONDS,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        expires_at = (_utc_now() + timedelta(seconds=max(1, int(ttl_seconds)))).isoformat()
        with self._connect() as db:
            row = db.execute(
                """
                SELECT leases.*, jobs.lease_id AS job_lease_id,
                    jobs.status AS job_status
                FROM leases
                JOIN jobs ON jobs.job_id = leases.job_id
                WHERE leases.lease_id = ? AND leases.host_id = ?
                """,
                (lease_id, host_id),
            ).fetchone()
            if row is None:
                return {"ok": False, "error": "unknown_lease"}
            if (
                str(row["status"] or "") != "active"
                or str(row["job_lease_id"] or "") != lease_id
                or str(row["job_status"] or "") not in {"leased", "running"}
            ):
                return {
                    "ok": False,
                    "error": "inactive_lease",
                    "lease": self.get_lease(lease_id),
                    "job": self.get_job(row["job_id"]),
                }
            db.execute(
                """
                UPDATE leases SET heartbeat_at = ?, expires_at = ?,
                    process_id = ?, updated_at = ?
                WHERE lease_id = ?
                """,
                (now, expires_at, int(process_id or 0), now, lease_id),
            )
            db.execute(
                """
                UPDATE jobs SET status = 'running', updated_at = ?
                WHERE job_id = ? AND lease_id = ? AND status IN ('leased', 'running')
                """,
                (now, row["job_id"], lease_id),
            )
        return {"ok": True, "lease": self.get_lease(lease_id), "job": self.get_job(row["job_id"])}

    def complete_job(
        self,
        *,
        job_id: str,
        lease_id: str,
        host_id: str,
        status: str,
        detail: str = "",
        artifacts: list[dict[str, Any]] | None = None,
        changed_files: list[str] | None = None,
        result: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        normalized = str(status or "").strip().lower()
        if normalized not in {"completed", "failed", "blocked", "stopped"}:
            normalized = "failed"
        now = utc_now_iso()
        with self._connect() as db:
            lease = db.execute(
                "SELECT * FROM leases WHERE lease_id = ? AND job_id = ?",
                (lease_id, job_id),
            ).fetchone()
            if lease is None:
                return {"ok": False, "error": "unknown_lease"}
            db.execute(
                """
                UPDATE leases SET status = ?, updated_at = ?
                WHERE lease_id = ?
                """,
                ("completed" if normalized == "completed" else normalized, now, lease_id),
            )
            db.execute(
                """
                UPDATE jobs SET status = ?, status_detail = ?, completed_at = ?,
                    updated_at = ? WHERE job_id = ?
                """,
                (normalized, detail, now, now, job_id),
            )
            payload = {
                "detail": detail,
                "changedFiles": changed_files or [],
                "result": result or {},
            }
            self._append_event_db(
                db,
                job_id=job_id,
                lease_id=lease_id,
                host_id=host_id,
                kind=f"job.{normalized}",
                message=detail or f"Cluster job {normalized}.",
                payload=payload,
            )
            for artifact in artifacts or []:
                artifact_id = str(artifact.get("artifactId") or artifact.get("artifact_id") or f"artifact_{uuid.uuid4().hex[:12]}")
                db.execute(
                    """
                    INSERT OR REPLACE INTO artifacts (
                        artifact_id, job_id, lease_id, host_id, kind, path, url,
                        metadata_json, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        artifact_id,
                        job_id,
                        lease_id,
                        host_id,
                        str(artifact.get("kind") or "artifact"),
                        str(artifact.get("path") or ""),
                        str(artifact.get("url") or ""),
                        _json_dumps(artifact.get("metadata") or {}),
                        now,
                    ),
                )
        return {"ok": True, "job": self.get_job(job_id), "lease": self.get_lease(lease_id)}

    def update_job_status(self, job_id: str, status: str, *, status_detail: str = "") -> dict[str, Any]:
        with self._connect() as db:
            db.execute(
                "UPDATE jobs SET status = ?, status_detail = ?, updated_at = ? WHERE job_id = ?",
                (status, status_detail, utc_now_iso(), job_id),
            )
        return self.get_job(job_id)

    def record_event(
        self,
        *,
        job_id: str,
        lease_id: str = "",
        host_id: str = "",
        kind: str,
        message: str = "",
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._connect() as db:
            self._append_event_db(
                db,
                job_id=job_id,
                lease_id=lease_id,
                host_id=host_id,
                kind=kind,
                message=message,
                payload=payload or {},
            )
        return {"ok": True}

    def register_process(
        self,
        *,
        process_id: int,
        parent_process_id: int = 0,
        host_id: str = "",
        job_id: str = "",
        lease_id: str = "",
        mission_id: str = "",
        kind: str = "process",
        command: str = "",
        cwd: str = "",
        port: int = 0,
        ttl_seconds: int = DEFAULT_PROCESS_TTL_SECONDS,
        metadata: dict[str, Any] | None = None,
        status: str = "running",
    ) -> dict[str, Any]:
        resolved_host = _normalize_host_id(host_id)
        resolved_pid = max(0, int(process_id or 0))
        process_key = _process_key(resolved_host, resolved_pid, job_id, lease_id, kind)
        now = utc_now_iso()
        expires_at = (
            (_utc_now() + timedelta(seconds=max(1, int(ttl_seconds)))).isoformat()
            if ttl_seconds > 0
            else ""
        )
        normalized_status = str(status or "registered").strip().lower() or "registered"
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO managed_processes (
                    process_key, process_id, parent_process_id, host_id, job_id,
                    lease_id, mission_id, kind, command, cwd, port, status,
                    heartbeat_at, started_at, expires_at, metadata_json, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(process_key) DO UPDATE SET
                    parent_process_id=excluded.parent_process_id,
                    host_id=excluded.host_id,
                    job_id=excluded.job_id,
                    lease_id=excluded.lease_id,
                    mission_id=excluded.mission_id,
                    kind=excluded.kind,
                    command=excluded.command,
                    cwd=excluded.cwd,
                    port=excluded.port,
                    status=excluded.status,
                    heartbeat_at=excluded.heartbeat_at,
                    expires_at=excluded.expires_at,
                    metadata_json=excluded.metadata_json,
                    updated_at=excluded.updated_at
                """,
                (
                    process_key,
                    resolved_pid,
                    max(0, int(parent_process_id or 0)),
                    resolved_host,
                    str(job_id or ""),
                    str(lease_id or ""),
                    str(mission_id or ""),
                    str(kind or "process"),
                    str(command or "")[:2000],
                    str(cwd or "")[:1000],
                    max(0, int(port or 0)),
                    normalized_status,
                    now,
                    now,
                    expires_at,
                    _json_dumps(metadata or {}),
                    now,
                ),
            )
            self._append_event_db(
                db,
                job_id=str(job_id or ""),
                lease_id=str(lease_id or ""),
                host_id=resolved_host,
                kind="process.registered",
                message=f"Registered {kind or 'process'} PID {resolved_pid}.",
                payload={
                    "processKey": process_key,
                    "processId": resolved_pid,
                    "kind": kind,
                    "expiresAt": expires_at,
                },
            )
        return self.get_process(process_key)

    def heartbeat_process(
        self,
        *,
        process_key: str = "",
        process_id: int = 0,
        host_id: str = "",
        job_id: str = "",
        lease_id: str = "",
        status: str = "running",
    ) -> dict[str, Any]:
        key = str(process_key or "").strip()
        if not key:
            key = _process_key(_normalize_host_id(host_id), int(process_id or 0), job_id, lease_id, "")
        now = utc_now_iso()
        normalized_status = str(status or "running").strip().lower() or "running"
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM managed_processes WHERE process_key = ?",
                (key,),
            ).fetchone()
            if row is None and process_id:
                row = db.execute(
                    """
                    SELECT * FROM managed_processes
                    WHERE process_id = ? AND host_id = ?
                    ORDER BY updated_at DESC LIMIT 1
                    """,
                    (int(process_id), _normalize_host_id(host_id)),
                ).fetchone()
            if row is None:
                return {"ok": False, "error": "unknown_process"}
            db.execute(
                """
                UPDATE managed_processes SET heartbeat_at = ?, status = ?,
                    updated_at = ? WHERE process_key = ?
                """,
                (now, normalized_status, now, row["process_key"]),
            )
            key = row["process_key"]
        return {"ok": True, "process": self.get_process(key)}

    def complete_process(
        self,
        *,
        process_key: str = "",
        process_id: int = 0,
        host_id: str = "",
        status: str = "completed",
        reason: str = "",
    ) -> dict[str, Any]:
        normalized = str(status or "completed").strip().lower()
        if normalized not in {"completed", "failed", "stopped", "terminated", "missing"}:
            normalized = "completed"
        row = self._find_process_row(process_key=process_key, process_id=process_id, host_id=host_id)
        if row is None:
            return {"ok": False, "error": "unknown_process"}
        now = utc_now_iso()
        with self._connect() as db:
            db.execute(
                """
                UPDATE managed_processes SET status = ?, completed_at = ?,
                    termination_reason = ?, updated_at = ?
                WHERE process_key = ?
                """,
                (normalized, now, str(reason or ""), now, row["process_key"]),
            )
            self._append_event_db(
                db,
                job_id=row["job_id"],
                lease_id=row["lease_id"],
                host_id=row["host_id"],
                kind=f"process.{normalized}",
                message=str(reason or f"Managed process {normalized}."),
                payload={
                    "processKey": row["process_key"],
                    "processId": int(row["process_id"]),
                    "kind": row["kind"],
                },
            )
        return {"ok": True, "process": self.get_process(str(row["process_key"]))}

    def get_process(self, process_key: str) -> dict[str, Any]:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM managed_processes WHERE process_key = ?",
                (process_key,),
            ).fetchone()
        return _process_row_to_payload(row) if row else {}

    def list_processes(self, *, limit: int = 100, active_only: bool = False) -> list[dict[str, Any]]:
        with self._connect() as db:
            if active_only:
                rows = db.execute(
                    """
                    SELECT * FROM managed_processes
                    WHERE status IN ('registered', 'launching', 'running')
                    ORDER BY updated_at DESC LIMIT ?
                    """,
                    (max(1, int(limit)),),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM managed_processes ORDER BY updated_at DESC LIMIT ?",
                    (max(1, int(limit)),),
                ).fetchall()
        return [_process_row_to_payload(row) for row in rows]

    def process_reaper(
        self,
        *,
        dry_run: bool = True,
        stale_seconds: int = DEFAULT_PROCESS_STALE_SECONDS,
        limit: int = 100,
    ) -> dict[str, Any]:
        candidates = self._process_reaper_candidates(
            stale_seconds=stale_seconds,
            limit=limit,
        )
        actions: list[dict[str, Any]] = []
        if not dry_run:
            for candidate in candidates:
                action = self._apply_process_reaper_candidate(candidate)
                actions.append(action)
        return {
            "schema": "fluxio.process_reaper.v1",
            "dryRun": bool(dry_run),
            "generatedAt": utc_now_iso(),
            "candidateCount": len(candidates),
            "candidates": candidates,
            "actions": actions,
            "status": "candidates" if candidates else "clear",
        }

    def architecture_doctor(self) -> dict[str, Any]:
        snapshot = self.snapshot(job_limit=50)
        process_report = self.process_reaper(dry_run=True, limit=100)
        issues: list[dict[str, Any]] = []
        policy = nas_execution_policy()
        hosts = snapshot.get("hosts", [])
        online_workstations = [
            host for host in hosts if host.get("online") and host.get("hostType") == "workstation"
        ]
        asus = next((host for host in hosts if host.get("hostId") == "ASUS-ROG-STRIX"), {})
        nas = next((host for host in hosts if host.get("hostId") == "Sysnology"), {})
        nas_runtime_ready = (
            bool(nas.get("online"))
            and "runtime.launch" in {str(item) for item in nas.get("capabilities", [])}
        )
        if not online_workstations and not nas_runtime_ready:
            issues.append(
                {
                    "severity": "warn",
                    "kind": "no_online_executor",
                    "detail": "No workstation worker or NAS efficient runtime worker is online; runtime jobs should remain queued.",
                }
            )
        if policy in {"control_only", "disabled"} and nas.get("online") and int(nas.get("currentLoad") or 0) > 0:
            issues.append(
                {
                    "severity": "warn",
                    "kind": "nas_has_runtime_load",
                    "detail": "NAS reports load while current policy says it should be controller/storage only.",
                }
            )
        if process_report["candidateCount"]:
            issues.append(
                {
                    "severity": "warn",
                    "kind": "stale_managed_processes",
                    "detail": f"{process_report['candidateCount']} managed process(es) are stale or expired.",
                }
            )
        return {
            "schema": "fluxio.architecture_doctor.v1",
            "status": "blocked" if any(item["severity"] == "bad" for item in issues) else ("warn" if issues else "ready"),
            "generatedAt": utc_now_iso(),
            "policy": {
                "productionHarness": "fluxio_hybrid",
                "defaultLongMissionRuntime": "hermes",
                "secondaryRuntime": "openclaw",
                "primaryHeavyWorker": "ASUS-ROG-STRIX",
                "nasRole": "controller_storage_artifact_index_scheduler_watchdog_efficient_executor",
                "nasExecutionPolicy": policy,
                "nasExecutionDefault": (
                    "runtime_lanes_allowed_browser_build_blocked"
                    if policy == "efficient"
                    else policy
                ),
            },
            "primaryHeavyWorker": asus,
            "nasController": nas,
            "issues": issues,
            "cluster": snapshot,
            "processReaperDryRun": process_report,
        }

    def _find_process_row(
        self,
        *,
        process_key: str = "",
        process_id: int = 0,
        host_id: str = "",
    ) -> sqlite3.Row | None:
        with self._connect() as db:
            if process_key:
                return db.execute(
                    "SELECT * FROM managed_processes WHERE process_key = ?",
                    (process_key,),
                ).fetchone()
            if process_id:
                return db.execute(
                    """
                    SELECT * FROM managed_processes
                    WHERE process_id = ? AND host_id = ?
                    ORDER BY updated_at DESC LIMIT 1
                    """,
                    (int(process_id), _normalize_host_id(host_id)),
                ).fetchone()
        return None

    def _process_reaper_candidates(self, *, stale_seconds: int, limit: int) -> list[dict[str, Any]]:
        now = _utc_now()
        candidates: list[dict[str, Any]] = []
        for process in self.list_processes(limit=limit, active_only=True):
            reason = ""
            expires_at = _parse_time(process.get("expiresAt"))
            heartbeat_at = _parse_time(process.get("heartbeatAt"))
            if expires_at is not None and expires_at < now:
                reason = "process_ttl_expired"
            elif heartbeat_at is None:
                reason = "process_missing_heartbeat"
            elif (now - heartbeat_at).total_seconds() > max(1, int(stale_seconds)):
                reason = "process_heartbeat_stale"
            if not reason:
                continue
            candidate = dict(process)
            candidate["reason"] = reason
            candidate["canApply"] = _same_host_id(process.get("hostId"), current_host_id())
            candidate["applyMode"] = "local_terminate" if candidate["canApply"] else "remote_worker_required"
            candidates.append(candidate)
        return candidates

    def _apply_process_reaper_candidate(self, candidate: dict[str, Any]) -> dict[str, Any]:
        process_key = str(candidate.get("processKey") or "")
        pid = int(candidate.get("processId") or 0)
        host_id = str(candidate.get("hostId") or "")
        reason = str(candidate.get("reason") or "process_reaped")
        if not candidate.get("canApply"):
            self.complete_process(
                process_key=process_key,
                status="missing",
                reason=f"{reason}; remote host reaper required.",
            )
            return {
                "processKey": process_key,
                "processId": pid,
                "status": "remote_reaper_required",
                "reason": reason,
            }
        alive = _pid_alive(pid)
        if alive:
            _terminate_pid(pid)
            status = "terminated"
        else:
            status = "missing"
        self.complete_process(
            process_key=process_key,
            process_id=pid,
            host_id=host_id,
            status=status,
            reason=reason,
        )
        return {
            "processKey": process_key,
            "processId": pid,
            "status": status,
            "reason": reason,
        }

    def get_lease(self, lease_id: str) -> dict[str, Any]:
        with self._connect() as db:
            row = db.execute("SELECT * FROM leases WHERE lease_id = ?", (lease_id,)).fetchone()
        return _lease_row_to_payload(row) if row else {}

    def list_events(self, *, job_id: str = "", limit: int = 100) -> list[dict[str, Any]]:
        with self._connect() as db:
            if job_id:
                rows = db.execute(
                    "SELECT * FROM events WHERE job_id = ? ORDER BY event_id DESC LIMIT ?",
                    (job_id, max(1, int(limit))),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM events ORDER BY event_id DESC LIMIT ?",
                    (max(1, int(limit)),),
                ).fetchall()
        return [_event_row_to_payload(row) for row in reversed(rows)]

    def snapshot(self, *, include_token_path: bool = False, job_limit: int = 100) -> dict[str, Any]:
        stale_hosts = self.mark_stale_hosts()
        expired_leases = self.expire_stale_leases()
        hosts = self.list_hosts()
        jobs = self.list_jobs(limit=job_limit)
        processes = self.list_processes(limit=50)
        status_counts: dict[str, int] = {}
        for job in jobs:
            status = str(job.get("status") or "unknown")
            status_counts[status] = status_counts.get(status, 0) + 1
        process_status_counts: dict[str, int] = {}
        for process in processes:
            status = str(process.get("status") or "unknown")
            process_status_counts[status] = process_status_counts.get(status, 0) + 1
        payload = {
            "schema": CLUSTER_SCHEMA_VERSION,
            "root": str(self.root),
            "dbPath": str(self.db_path),
            "generatedAt": utc_now_iso(),
            "currentHostId": current_host_id(),
            "hosts": hosts,
            "jobs": jobs,
            "processes": processes,
            "recentEvents": self.list_events(limit=30),
            "summary": {
                "hostCount": len(hosts),
                "onlineHostCount": sum(1 for host in hosts if host.get("online")),
                "workerHostCount": sum(1 for host in hosts if host.get("hostType") == "workstation"),
                "queuedJobCount": status_counts.get("queued", 0),
                "runningJobCount": status_counts.get("running", 0) + status_counts.get("leased", 0),
                "terminalJobCount": sum(status_counts.get(key, 0) for key in ("completed", "failed", "blocked", "stopped")),
                "managedProcessCount": len(processes),
                "activeManagedProcessCount": sum(
                    process_status_counts.get(key, 0)
                    for key in PROCESS_ACTIVE_STATUSES
                ),
                "staleHostsMarkedOffline": stale_hosts,
                "expiredLeasesRequeued": expired_leases,
            },
            "statusCounts": status_counts,
            "processStatusCounts": process_status_counts,
        }
        if include_token_path:
            payload["workerTokenPath"] = str(self.control_dir / "cluster_worker_token.txt")
        return payload

    def scheduler_doctor(self) -> dict[str, Any]:
        snapshot = self.snapshot(include_token_path=True)
        hosts = snapshot["hosts"]
        jobs = snapshot["jobs"]
        issues: list[dict[str, Any]] = []
        if not any(host.get("online") and host.get("hostType") == "workstation" for host in hosts):
            issues.append(
                {
                    "severity": "warn",
                    "kind": "no_online_workstation_worker",
                    "detail": "Only NAS/local fallback is available; heavy delegated jobs should wait for a workstation worker.",
                }
            )
        queued = [job for job in jobs if job.get("status") == "queued"]
        if queued and not any(host.get("online") for host in hosts):
            issues.append(
                {
                    "severity": "bad",
                    "kind": "queued_jobs_without_online_hosts",
                    "detail": f"{len(queued)} job(s) are queued and no host is online.",
                }
            )
        return {
            "schema": "fluxio.scheduler_doctor.v1",
            "status": "blocked" if any(item["severity"] == "bad" for item in issues) else ("warn" if issues else "ready"),
            "issues": issues,
            "snapshot": snapshot,
        }

    def _create_lease(
        self,
        job_id: str,
        host_id: str,
        *,
        lease_ttl_seconds: int,
        db: sqlite3.Connection | None = None,
    ) -> dict[str, Any]:
        lease_id = f"lease_{uuid.uuid4().hex[:12]}"
        now = utc_now_iso()
        expires_at = (_utc_now() + timedelta(seconds=max(1, int(lease_ttl_seconds)))).isoformat()
        owns_db = db is None
        connection = db or self._connect()
        try:
            connection.execute(
                """
                INSERT INTO leases (
                    lease_id, job_id, host_id, status, heartbeat_at, expires_at,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, 'active', ?, ?, ?, ?)
                """,
                (lease_id, job_id, host_id, now, expires_at, now, now),
            )
            connection.execute(
                """
                UPDATE jobs SET status = 'leased', assigned_host = ?,
                    lease_id = ?, status_detail = ?, updated_at = ?
                WHERE job_id = ?
                """,
                (host_id, lease_id, f"Assigned to {host_id}.", now, job_id),
            )
            self._append_event_db(
                connection,
                job_id=job_id,
                lease_id=lease_id,
                host_id=host_id,
                kind="lease.created",
                message=f"Cluster job leased to {host_id}.",
                payload={"expiresAt": expires_at},
            )
            if owns_db:
                connection.commit()
            else:
                row = connection.execute(
                    "SELECT * FROM leases WHERE lease_id = ?",
                    (lease_id,),
                ).fetchone()
                return _lease_row_to_payload(row)
        finally:
            if owns_db:
                connection.close()
        return self.get_lease(lease_id)

    def _append_event_db(
        self,
        db: sqlite3.Connection,
        *,
        job_id: str,
        lease_id: str,
        host_id: str,
        kind: str,
        message: str,
        payload: dict[str, Any],
    ) -> None:
        db.execute(
            """
            INSERT INTO events (
                job_id, lease_id, host_id, kind, message, payload_json, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                lease_id,
                host_id,
                kind,
                message,
                _json_dumps(payload),
                utc_now_iso(),
            ),
        )


def build_local_worker_capabilities(
    root: str | Path,
    *,
    host_id: str = "",
    label: str = "",
    current_load: int = 0,
    max_concurrent_jobs: int | None = None,
) -> dict[str, Any]:
    root_path = Path(root).expanduser().resolve()
    runtimes = _detect_runtime_names(root_path)
    resolved_host_id = _normalize_host_id(host_id)
    host_type = "nas_control" if resolved_host_id.lower() == "sysnology" else current_host_type(root_path)
    role = "controller_storage" if host_type == "nas_control" else "worker"
    if resolved_host_id == "ASUS-ROG-STRIX":
        role = "primary_worker"
    if host_type == "nas_control":
        policy = nas_execution_policy()
        capabilities = [
            "artifact.index",
            "artifact.write",
            "control.watchdog",
            "mission.reconcile",
            "reaper.dry_run",
            "scheduler",
        ]
        if policy in {"efficient", "unrestricted"}:
            capabilities.extend(
                ["command.run", "runtime.launch", "app.self_repair", "nas.efficient"]
            )
        if policy == "unrestricted":
            capabilities.extend(["browser.verify", "frontend.build"])
    else:
        capabilities = ["command.run", "runtime.launch", "artifact.write", "app.self_repair"]
        capabilities.extend(["browser.verify", "frontend.build"])
    return {
        "hostId": resolved_host_id,
        "label": label or resolved_host_id,
        "hostType": host_type,
        "role": role,
        "tailscaleIp": str(os.environ.get("TAILSCALE_IP") or ""),
        "osName": platform.system().lower() or os.name,
        "runtimes": runtimes,
        "capabilities": capabilities,
        "workspaceMappings": _workspace_mappings_from_env(),
        "maxConcurrentJobs": max(
            1,
            int(
                max_concurrent_jobs
                if max_concurrent_jobs is not None
                else os.environ.get("FLUXIO_WORKER_MAX_JOBS", "1") or 1
            ),
        ),
        "currentLoad": max(0, int(current_load or 0)),
        "cpuPercent": 0.0,
        "memoryPercent": 0.0,
    }


def _detect_runtime_names(root: Path) -> list[str]:
    cache_key = (str(root.resolve()), str(os.environ.get("PATH") or ""))
    with _RUNTIME_DETECTION_LOCK:
        cached = _RUNTIME_DETECTION_CACHE.get(cache_key)
        now = time.monotonic()
        if cached and now - cached[0] < RUNTIME_DETECTION_CACHE_SECONDS:
            return list(cached[1])

        names: list[str] = []
        try:
            from .runtimes import runtime_adapter_map

            for runtime_id, adapter in runtime_adapter_map().items():
                try:
                    status = adapter.doctor(root)
                except Exception:
                    continue
                if status.detected:
                    names.append(runtime_id)
        except Exception:
            pass
        detected = sorted(set(names))
        _RUNTIME_DETECTION_CACHE[cache_key] = (now, detected)
        return list(detected)


def _workspace_mappings_from_env() -> dict[str, str]:
    mappings: dict[str, str] = {}
    raw = str(os.environ.get("FLUXIO_WORKSPACE_MAPPINGS") or "").strip()
    if not raw:
        return mappings
    for pair in raw.split(";"):
        if "=" not in pair:
            continue
        key, value = pair.split("=", 1)
        key = key.strip()
        value = value.strip()
        if key and value:
            mappings[key] = value
    return mappings


def _normalized_scope(values: object) -> list[str]:
    if not isinstance(values, list):
        return []
    normalized: list[str] = []
    for value in values:
        text = str(value or "").strip().replace("\\", "/")
        if not text:
            continue
        while text.startswith("./"):
            text = text[2:]
        text = text.strip("/")
        normalized.append(text.lower() or ".")
    return sorted(set(normalized))


def _scopes_overlap(left: list[str], right: list[str]) -> bool:
    if not left or not right:
        return False
    for first in left:
        for second in right:
            if first in {".", "*"} or second in {".", "*"}:
                return True
            if first == second:
                return True
            if first.startswith(second.rstrip("/") + "/"):
                return True
            if second.startswith(first.rstrip("/") + "/"):
                return True
    return False


def _same_host_id(left: object, right: object) -> bool:
    return str(left or "").strip().lower() == str(right or "").strip().lower()


def _process_key(host_id: str, process_id: int, job_id: str, lease_id: str, kind: str) -> str:
    material = "|".join(
        [
            str(host_id or ""),
            str(int(process_id or 0)),
            str(job_id or ""),
            str(lease_id or ""),
            str(kind or ""),
        ]
    )
    return f"process_{_sha256(material)[:16]}"


def _pid_alive(pid: int) -> bool:
    pid = int(pid or 0)
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            completed = subprocess.run(  # noqa: S603
                ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
        except Exception:
            return False
        return str(pid) in completed.stdout
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _terminate_pid(pid: int) -> None:
    pid = int(pid or 0)
    if pid <= 0:
        return
    if os.name == "nt":
        try:
            subprocess.run(  # noqa: S603
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
                **hidden_windows_subprocess_kwargs(),
            )
        except Exception:
            return
        return
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return


def _host_has_workspace_locality(host: dict[str, Any], job: dict[str, Any]) -> bool:
    mappings = host.get("workspaceMappings", {})
    if not isinstance(mappings, dict) or not mappings:
        return False
    workspace_id = str(job.get("workspaceId") or "").strip()
    if workspace_id and workspace_id in mappings:
        return True
    payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    roots = [
        payload.get("executionRoot"),
        payload.get("execution_root"),
        payload.get("workspaceRoot"),
        payload.get("workspace_root"),
    ]
    normalized_values = {
        str(value or "").strip().replace("\\", "/").rstrip("/").lower()
        for value in mappings.values()
        if str(value or "").strip()
    }
    for root in roots:
        normalized_root = str(root or "").strip().replace("\\", "/").rstrip("/").lower()
        if normalized_root and normalized_root in normalized_values:
            return True
    return False


def _job_payload(job: dict[str, Any]) -> dict[str, Any]:
    payload = job.get("payload")
    return payload if isinstance(payload, dict) else {}


def _job_is_heavy(job: dict[str, Any]) -> bool:
    required = {
        str(item).strip().lower()
        for item in job.get("requiredCapabilities", [])
        if str(item).strip()
    }
    kind = str(job.get("jobKind") or "").strip().lower()
    runtime_id = str(job.get("runtimeId") or "").strip().lower()
    lane_role = str(job.get("laneRole") or "").strip().lower()
    command = str(_job_payload(job).get("command") or _job_payload(job).get("launchCommand") or "").lower()
    heavy_capabilities = {"runtime.launch", "browser.verify", "frontend.build"}
    if required & heavy_capabilities:
        return True
    if kind in {"runtime_lane", "browser_verify", "frontend_build"}:
        return True
    if runtime_id or lane_role in {"executor", "verifier"}:
        return True
    return any(token in command for token in ("hermes", "openclaw", "opencode", "npm run", "vite", "playwright"))


def _job_requires_workstation_surface(job: dict[str, Any]) -> bool:
    required = {
        str(item).strip().lower()
        for item in job.get("requiredCapabilities", [])
        if str(item).strip()
    }
    kind = str(job.get("jobKind") or "").strip().lower()
    command = str(_job_payload(job).get("command") or _job_payload(job).get("launchCommand") or "").lower()
    if required & {"browser.verify", "frontend.build"}:
        return True
    if kind in {"browser_verify", "frontend_build"}:
        return True
    return any(token in command for token in ("playwright", "vite", "npm run frontend", "tauri build"))


def _job_is_nas_efficient_compatible(job: dict[str, Any]) -> bool:
    if _job_requires_workstation_surface(job):
        return False
    return True


def _job_allows_nas_fallback(job: dict[str, Any]) -> bool:
    payload = _job_payload(job)
    for key in ("allowNasFallback", "allow_nas_fallback"):
        if key in payload:
            return _truthy(payload.get(key))
    metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
    for key in ("allowNasFallback", "allow_nas_fallback"):
        if key in metadata:
            return _truthy(metadata.get(key))
    policy = nas_execution_policy()
    if policy == "disabled":
        return False
    if policy == "control_only":
        return not _job_is_heavy(job)
    if policy == "unrestricted":
        return True
    return _job_is_nas_efficient_compatible(job)


def _truthy(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _capabilities_from_payload(payload: dict[str, Any], root: Path) -> WorkerCapabilities:
    host_id = _normalize_host_id(payload.get("hostId") or payload.get("host_id"))
    return WorkerCapabilities(
        host_id=host_id,
        label=str(payload.get("label") or host_id),
        host_type=str(payload.get("hostType") or payload.get("host_type") or current_host_type(root)),
        role=str(payload.get("role") or "worker"),
        tailscale_ip=str(payload.get("tailscaleIp") or payload.get("tailscale_ip") or ""),
        os_name=str(payload.get("osName") or payload.get("os_name") or platform.system().lower()),
        runtimes=[str(item) for item in payload.get("runtimes", []) if str(item or "").strip()],
        capabilities=[str(item) for item in payload.get("capabilities", []) if str(item or "").strip()],
        workspace_mappings=dict(payload.get("workspaceMappings") or payload.get("workspace_mappings") or {}),
        max_concurrent_jobs=max(1, int(payload.get("maxConcurrentJobs") or payload.get("max_concurrent_jobs") or 1)),
        current_load=max(0, int(payload.get("currentLoad") or payload.get("current_load") or 0)),
        cpu_percent=float(payload.get("cpuPercent") or payload.get("cpu_percent") or 0),
        memory_percent=float(payload.get("memoryPercent") or payload.get("memory_percent") or 0),
    )


def _host_row_to_payload(row: sqlite3.Row | None) -> dict[str, Any]:
    if row is None:
        return {}
    heartbeat = _parse_time(row["last_heartbeat_at"])
    age = int((_utc_now() - heartbeat).total_seconds()) if heartbeat else None
    return {
        "hostId": row["host_id"],
        "label": row["label"],
        "hostType": row["host_type"],
        "role": row["role"],
        "tailscaleIp": row["tailscale_ip"],
        "osName": row["os_name"],
        "online": bool(row["online"]),
        "capabilities": _json_loads(row["capabilities_json"], []),
        "runtimes": _json_loads(row["runtimes_json"], []),
        "workspaceMappings": _json_loads(row["workspace_mappings_json"], {}),
        "maxConcurrentJobs": int(row["max_concurrent_jobs"]),
        "currentLoad": int(row["current_load"]),
        "cpuPercent": float(row["cpu_percent"]),
        "memoryPercent": float(row["memory_percent"]),
        "lastHeartbeatAt": row["last_heartbeat_at"],
        "heartbeatAgeSeconds": age,
        "updatedAt": row["updated_at"],
    }


def _job_row_to_payload(row: sqlite3.Row | None) -> dict[str, Any]:
    if row is None:
        return {}
    return {
        "jobId": row["job_id"],
        "missionId": row["mission_id"],
        "workspaceId": row["workspace_id"],
        "laneRole": row["lane_role"],
        "runtimeId": row["runtime_id"],
        "jobKind": row["job_kind"],
        "status": row["status"],
        "preferredHost": row["preferred_host"],
        "assignedHost": row["assigned_host"],
        "leaseId": row["lease_id"],
        "requiredCapabilities": _json_loads(row["required_capabilities_json"], []),
        "plannedFileScope": _json_loads(row["planned_file_scope_json"], []),
        "requiredArtifacts": _json_loads(row["required_artifacts_json"], []),
        "payload": _json_loads(row["payload_json"], {}),
        "statusDetail": row["status_detail"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "completedAt": row["completed_at"],
    }


def _lease_row_to_payload(row: sqlite3.Row | None) -> dict[str, Any]:
    if row is None:
        return {}
    return {
        "leaseId": row["lease_id"],
        "jobId": row["job_id"],
        "hostId": row["host_id"],
        "status": row["status"],
        "heartbeatAt": row["heartbeat_at"],
        "expiresAt": row["expires_at"],
        "processId": int(row["process_id"]),
        "cancelReason": row["cancel_reason"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def _process_row_to_payload(row: sqlite3.Row | None) -> dict[str, Any]:
    if row is None:
        return {}
    started_at = _parse_time(row["started_at"])
    heartbeat_at = _parse_time(row["heartbeat_at"])
    now = _utc_now()
    age = int((now - started_at).total_seconds()) if started_at else None
    heartbeat_age = int((now - heartbeat_at).total_seconds()) if heartbeat_at else None
    expires_at = _parse_time(row["expires_at"])
    return {
        "processKey": row["process_key"],
        "processId": int(row["process_id"]),
        "parentProcessId": int(row["parent_process_id"]),
        "hostId": row["host_id"],
        "jobId": row["job_id"],
        "leaseId": row["lease_id"],
        "missionId": row["mission_id"],
        "kind": row["kind"],
        "command": row["command"],
        "cwd": row["cwd"],
        "port": int(row["port"]),
        "status": row["status"],
        "heartbeatAt": row["heartbeat_at"],
        "heartbeatAgeSeconds": heartbeat_age,
        "startedAt": row["started_at"],
        "ageSeconds": age,
        "expiresAt": row["expires_at"],
        "expired": bool(expires_at is not None and expires_at < now),
        "completedAt": row["completed_at"],
        "terminationReason": row["termination_reason"],
        "metadata": _json_loads(row["metadata_json"], {}),
        "updatedAt": row["updated_at"],
    }


def _event_row_to_payload(row: sqlite3.Row | None) -> dict[str, Any]:
    if row is None:
        return {}
    return {
        "eventId": int(row["event_id"]),
        "jobId": row["job_id"],
        "leaseId": row["lease_id"],
        "hostId": row["host_id"],
        "kind": row["kind"],
        "message": row["message"],
        "payload": _json_loads(row["payload_json"], {}),
        "createdAt": row["created_at"],
    }


def small_sleep(seconds: float) -> None:
    time.sleep(max(0.0, float(seconds)))
