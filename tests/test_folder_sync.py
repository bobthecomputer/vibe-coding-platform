from __future__ import annotations

import copy
import hashlib
import json
import threading
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from grant_agent.capability_adapters import CapabilityAdapterRegistry
from grant_agent.capability_service import CapabilityService
from grant_agent.folder_sync import FolderSyncService
from grant_agent.model_tool_intelligence import strict_schema
from grant_agent.tool_manifest_registry import ToolManifestRegistry


DEVICE_ID = "AAAAAAA-BBBBBBB-CCCCCCC-DDDDDDD-EEEEEEE-FFFFFFF-GGGGGGG-HHHHHHH"
REMOTE_DEVICE_ID = (
    "IIIIIII-JJJJJJJ-KKKKKKK-LLLLLLL-MMMMMMM-NNNNNNN-OOOOOOO-PPPPPPP"
)
OTHER_REMOTE_DEVICE_ID = (
    "QQQQQQQ-RRRRRRR-SSSSSSS-TTTTTTT-UUUUUUU-VVVVVVV-WWWWWWW-XXXXXXX"
)


class SyncthingState:
    def __init__(self) -> None:
        self.folders: dict[str, dict[str, Any]] = {}
        self.ignores: dict[str, list[str]] = {}
        self.requests: list[tuple[str, str]] = []
        self.fail_ignores = False
        self.actions: list[str] = []


def _default_folder() -> dict[str, Any]:
    return {
        "id": "",
        "label": "",
        "path": "",
        "type": "sendreceive",
        "paused": False,
        "group": "",
        "devices": [],
        "versioning": {},
        "rescanIntervalS": 3600,
        "fsWatcherEnabled": True,
    }


class SyncthingHandler(BaseHTTPRequestHandler):
    server: "SyncthingServer"

    def log_message(self, _format: str, *_args: object) -> None:
        return

    def _json_body(self) -> Any:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def _send(self, payload: object, status: int = 200) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _route(self) -> tuple[str, dict[str, list[str]]]:
        parsed = urllib.parse.urlparse(self.path)
        self.server.state.requests.append((self.command, parsed.path))
        if self.headers.get("X-API-Key") != "test-key":
            self._send({"error": "unauthorized"}, 403)
            raise PermissionError
        return parsed.path, urllib.parse.parse_qs(parsed.query)

    def do_GET(self) -> None:
        try:
            path, query = self._route()
        except PermissionError:
            return
        state = self.server.state
        if path == "/rest/system/status":
            self._send(
                {
                    "myID": DEVICE_ID,
                    "uptime": 42,
                    "discoveryEnabled": True,
                    "version": "v2.1.2",
                }
            )
            return
        if path == "/rest/system/connections":
            self._send(
                {
                    "connections": {
                        DEVICE_ID: {
                            "connected": True,
                            "paused": False,
                            "type": "quic-client",
                            "address": "10.0.0.2:22000",
                            "inBytesTotal": 10,
                            "outBytesTotal": 20,
                        }
                    }
                }
            )
            return
        if path == "/rest/config/folders":
            self._send(list(state.folders.values()))
            return
        if path == "/rest/config/defaults/folder":
            self._send(_default_folder())
            return
        if path.startswith("/rest/config/folders/"):
            folder_id = urllib.parse.unquote(path.rsplit("/", 1)[-1])
            folder = state.folders.get(folder_id)
            if folder is None:
                self._send({"error": "not found"}, 404)
            else:
                self._send(folder)
            return
        if path == "/rest/db/ignores":
            folder_id = query.get("folder", [""])[0]
            self._send(
                {
                    "ignore": state.ignores.get(folder_id, []),
                    "expanded": [],
                }
            )
            return
        if path == "/rest/db/status":
            self._send(
                {
                    "state": "idle",
                    "globalBytes": 100,
                    "globalFiles": 2,
                    "inSyncBytes": 100,
                    "inSyncFiles": 2,
                    "needBytes": 0,
                    "needFiles": 0,
                    "needDeletes": 0,
                    "pullErrors": 0,
                }
            )
            return
        if path in {"/rest/events", "/rest/events/disk"}:
            self._send(
                [
                    {
                        "id": 7,
                        "globalID": 9,
                        "time": "2026-07-24T02:00:00Z",
                        "type": "DeviceConnected",
                        "data": {
                            "device": DEVICE_ID,
                            "token": "must-not-escape",
                            "folder": "docs",
                        },
                    }
                ]
            )
            return
        self._send({"error": f"unhandled GET {path}"}, 404)

    def do_POST(self) -> None:
        try:
            path, query = self._route()
        except PermissionError:
            return
        state = self.server.state
        if path == "/rest/config/folders":
            folder = self._json_body()
            state.folders[str(folder["id"])] = copy.deepcopy(folder)
            self._send({})
            return
        if path == "/rest/db/ignores":
            if state.fail_ignores:
                self._send({"error": "synthetic ignore failure"}, 500)
                return
            folder_id = query.get("folder", [""])[0]
            payload = self._json_body()
            state.ignores[folder_id] = list(payload.get("ignore") or [])
            self._send({"ignore": state.ignores[folder_id]})
            return
        if path in {
            "/rest/db/scan",
            "/rest/db/override",
            "/rest/db/revert",
        }:
            state.actions.append(path)
            self._send({})
            return
        self._send({"error": f"unhandled POST {path}"}, 404)

    def do_PATCH(self) -> None:
        try:
            path, _query = self._route()
        except PermissionError:
            return
        if path.startswith("/rest/config/folders/"):
            folder_id = urllib.parse.unquote(path.rsplit("/", 1)[-1])
            payload = self._json_body()
            self.server.state.folders[folder_id].update(payload)
            self._send({})
            return
        self._send({"error": f"unhandled PATCH {path}"}, 404)

    def do_DELETE(self) -> None:
        try:
            path, _query = self._route()
        except PermissionError:
            return
        if path.startswith("/rest/config/folders/"):
            folder_id = urllib.parse.unquote(path.rsplit("/", 1)[-1])
            self.server.state.folders.pop(folder_id, None)
            self.server.state.ignores.pop(folder_id, None)
            self._send({})
            return
        self._send({"error": f"unhandled DELETE {path}"}, 404)


class SyncthingServer(ThreadingHTTPServer):
    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), SyncthingHandler)
        self.state = SyncthingState()


@pytest.fixture
def syncthing_server() -> SyncthingServer:
    server = SyncthingServer()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _service(
    tmp_path: Path,
    server: SyncthingServer,
) -> FolderSyncService:
    executable = tmp_path / "syncthing.exe"
    executable.write_bytes(b"verified-syncthing-test-binary")
    executable_hash = hashlib.sha256(executable.read_bytes()).hexdigest()
    config = {
        "schema": "neyvia.folder-sync-config/v1",
        "transport": {
            "name": "Syncthing REST API",
            "version": "2.1.2",
            "endpoint": f"http://127.0.0.1:{server.server_port}",
            "apiKeyRef": "test:syncthing",
            "timeoutSeconds": 2,
        },
        "binary": {
            "version": "2.1.2",
            "installPath": str(executable),
            "executableSha256": executable_hash,
            "serviceState": "test-running",
        },
        "policy": {
            "allowedRoots": ["${workspace}"],
            "folderTypes": ["sendonly", "receiveonly", "sendreceive"],
            "inboundVersioningRequiredFor": ["receiveonly", "sendreceive"],
            "versioningTypes": ["trashcan", "simple", "staggered"],
            "defaultVersioning": {
                "type": "staggered",
                "params": {"maxAge": "31536000"},
                "cleanupIntervalS": 3600,
                "fsPath": "",
                "fsType": "basic",
            },
            "createPaused": True,
            "requireDeletionPropagationApproval": True,
            "maxFolders": 50,
            "maxDevicesPerFolder": 32,
            "maxIgnorePatterns": 256,
            "maxEvents": 100,
            "healthCacheSeconds": 3,
        },
    }
    config_path = tmp_path / "folder-sync-config.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    return FolderSyncService(
        tmp_path,
        config_path=config_path,
        credential_resolver=lambda reference: (
            "test-key" if reference == "test:syncthing" else ""
        ),
    )


def test_compatibility_is_hash_verified_and_secret_free(
    tmp_path: Path,
    syncthing_server: SyncthingServer,
) -> None:
    service = _service(tmp_path, syncthing_server)
    snapshot = service.compatibility_snapshot()

    assert snapshot["binary"]["hashVerified"] is True
    assert snapshot["transport"]["credentialAvailable"] is True
    assert snapshot["transport"]["credentialsExposed"] is False
    assert "test-key" not in json.dumps(snapshot)
    assert syncthing_server.state.requests == []


def test_plan_apply_and_explicit_activation_are_end_to_end(
    tmp_path: Path,
    syncthing_server: SyncthingServer,
) -> None:
    service = _service(tmp_path, syncthing_server)
    shared = tmp_path / "shared"
    shared.mkdir()

    plan = service.build_folder_plan(
        folder_id="docs",
        path=shared,
        device_ids=[DEVICE_ID],
        label="Documents",
        folder_type="sendreceive",
        ignore_patterns=[".git", "node_modules"],
    )

    assert plan["desiredFolder"]["paused"] is True
    assert plan["summary"]["versioning"] == "staggered"
    assert plan["risk"]["deletionPropagation"] is True
    assert service.apply_folder_plan(plan)["status"] == "approval_required"

    applied = service.apply_folder_plan(plan, approved=True)
    assert applied["status"] == "configured_paused"
    assert syncthing_server.state.folders["docs"]["paused"] is True
    assert syncthing_server.state.ignores["docs"] == [
        ".git",
        "node_modules",
    ]

    blocked = service.resume_folder(
        "docs",
        approved=True,
        approved_deletion_propagation=False,
    )
    assert blocked["status"] == "approval_required"
    assert syncthing_server.state.folders["docs"]["paused"] is True

    active = service.resume_folder(
        "docs",
        approved=True,
        approved_deletion_propagation=True,
    )
    assert active["status"] == "active"
    assert active["details"]["deletionPropagationApproved"] is True
    assert syncthing_server.state.folders["docs"]["paused"] is False
    assert "test-key" not in json.dumps(active)


def test_stale_plan_is_rejected_without_mutation(
    tmp_path: Path,
    syncthing_server: SyncthingServer,
) -> None:
    service = _service(tmp_path, syncthing_server)
    shared = tmp_path / "shared"
    shared.mkdir()
    plan = service.build_folder_plan(
        folder_id="docs",
        path=shared,
        device_ids=[DEVICE_ID],
    )
    syncthing_server.state.folders["docs"] = {
        **_default_folder(),
        "id": "docs",
        "path": str(shared),
        "paused": True,
    }

    result = service.apply_folder_plan(plan, approved=True)

    assert result["status"] == "stale_plan"
    assert syncthing_server.state.folders["docs"]["label"] == ""


def test_partial_apply_restores_previous_state(
    tmp_path: Path,
    syncthing_server: SyncthingServer,
) -> None:
    service = _service(tmp_path, syncthing_server)
    shared = tmp_path / "shared"
    shared.mkdir()
    plan = service.build_folder_plan(
        folder_id="docs",
        path=shared,
        device_ids=[DEVICE_ID],
    )
    syncthing_server.state.fail_ignores = True

    with pytest.raises(RuntimeError, match="synthetic ignore failure"):
        service.apply_folder_plan(plan, approved=True)

    assert "docs" not in syncthing_server.state.folders


def test_health_cache_expensive_status_and_event_sanitization(
    tmp_path: Path,
    syncthing_server: SyncthingServer,
) -> None:
    service = _service(tmp_path, syncthing_server)
    shared = tmp_path / "shared"
    shared.mkdir()
    syncthing_server.state.folders["docs"] = {
        **_default_folder(),
        "id": "docs",
        "label": "Docs",
        "path": str(shared),
        "type": "sendonly",
        "paused": True,
        "devices": [{"deviceID": DEVICE_ID}],
    }

    first = service.health()
    count_after_first = len(syncthing_server.state.requests)
    second = service.health()
    detailed = service.health(include_folder_status=True)
    events = service.events(limit=10, timeout_seconds=0)

    assert first["connections"][0]["deviceRef"].startswith("device-")
    assert DEVICE_ID not in json.dumps(first)
    assert second["cache"]["hit"] is True
    assert len(syncthing_server.state.requests) > count_after_first
    assert detailed["folders"][0]["status"]["state"] == "idle"
    assert events["events"][0]["data"]["device"].startswith("device-")
    assert "token" not in events["events"][0]["data"]
    assert "test-key" not in json.dumps(events)


def test_dangerous_recovery_requires_exact_id_and_matching_mode(
    tmp_path: Path,
    syncthing_server: SyncthingServer,
) -> None:
    service = _service(tmp_path, syncthing_server)
    shared = tmp_path / "shared"
    shared.mkdir()
    syncthing_server.state.folders["docs"] = {
        **_default_folder(),
        "id": "docs",
        "path": str(shared),
        "type": "sendonly",
        "paused": True,
    }

    blocked = service.override_folder(
        "docs",
        confirmation="wrong",
        approved=True,
    )
    assert blocked["status"] == "approval_required"
    assert syncthing_server.state.actions == []

    receipt = service.override_folder(
        "docs",
        confirmation="docs",
        approved=True,
    )
    assert receipt["status"] == "override_requested"
    assert syncthing_server.state.actions == ["/rest/db/override"]

    with pytest.raises(ValueError, match="receiveonly"):
        service.revert_folder(
            "docs",
            confirmation="docs",
            approved=True,
        )


def test_policy_rejects_external_versioner_include_and_outside_path(
    tmp_path: Path,
    syncthing_server: SyncthingServer,
) -> None:
    service = _service(tmp_path, syncthing_server)
    shared = tmp_path / "shared"
    shared.mkdir()

    with pytest.raises(ValueError, match="#include"):
        service.build_folder_plan(
            folder_id="docs",
            path=shared,
            device_ids=[DEVICE_ID],
            ignore_patterns=["#include other.ignore"],
        )
    with pytest.raises(ValueError, match="external versioner"):
        service.build_folder_plan(
            folder_id="docs",
            path=shared,
            device_ids=[DEVICE_ID],
            folder_type="sendreceive",
            versioning={"type": "external", "params": {"command": "x"}},
        )
    with pytest.raises(ValueError, match="outside configured"):
        service.build_folder_plan(
            folder_id="docs",
            path=tmp_path.parent,
            device_ids=[DEVICE_ID],
        )


def _conflict_side(
    marker: str,
    *,
    deleted: bool = False,
    modified_at: str = "2026-07-24T09:00:00Z",
    device_id: str = DEVICE_ID,
) -> dict[str, Any]:
    return {
        "contentHash": "" if deleted else hashlib.sha256(
            marker.encode("utf-8")
        ).hexdigest(),
        "modifiedAt": modified_at,
        "size": 12,
        "deleted": deleted,
        "deviceId": device_id,
    }


def _configure_folder_versioning(
    server: SyncthingServer,
    *,
    path: Path,
    active: bool,
    include_remote: bool = True,
) -> None:
    path.mkdir(parents=True, exist_ok=True)
    server.state.folders["docs"] = {
        **_default_folder(),
        "id": "docs",
        "path": str(path),
        "paused": False,
        "devices": (
            [{"deviceID": REMOTE_DEVICE_ID}]
            if include_remote
            else []
        ),
        "versioning": (
            {
                "type": "staggered",
                "params": {"maxAge": "31536000"},
                "cleanupIntervalS": 3600,
            }
            if active
            else {}
        ),
    }


def test_conflict_identity_is_stable_and_base_state_is_drift_sensitive(
    tmp_path: Path,
    syncthing_server: SyncthingServer,
) -> None:
    service = _service(tmp_path, syncthing_server)
    first = service.observe_conflict(
        folder_id="docs",
        relative_path="reports/summary.txt",
        local=_conflict_side("local"),
        remote=_conflict_side("remote", device_id=REMOTE_DEVICE_ID),
        expected_revision=0,
    )
    second = service.observe_conflict(
        folder_id="docs",
        relative_path=r"reports\summary.txt",
        local=_conflict_side(
            "local-new-content",
            modified_at="2026-07-24T09:00:01Z",
        ),
        remote=_conflict_side("remote", device_id=REMOTE_DEVICE_ID),
        expected_revision=1,
    )

    assert first["conflictId"] == second["conflictId"]
    assert first["baseStateChecksum"] != second["baseStateChecksum"]
    assert first["relativePath"] == "reports/summary.txt"
    assert first["local"]["observationTrust"] == "unverifiedObservation"
    assert first["remote"]["observationTrust"] == "unverifiedObservation"
    assert DEVICE_ID not in json.dumps(first)
    keep_remote = service.build_conflict_resolution_plan(
        second,
        resolution="keep-remote",
    )
    assert keep_remote["actions"][0]["operation"] == "replace-local-from-remote"
    assert keep_remote["actions"][0]["sourceDeviceRef"] == second["remote"][
        "deviceRef"
    ]
    other_peer = service.observe_conflict(
        folder_id="docs",
        relative_path="reports/summary.txt",
        local=_conflict_side("local"),
        remote=_conflict_side(
            "remote",
            device_id=OTHER_REMOTE_DEVICE_ID,
        ),
        expected_revision=0,
    )
    assert other_peer["conflictId"] != second["conflictId"]
    stored = (
        tmp_path
        / ".agent_control"
        / "folder_sync"
        / "conflicts"
        / f"{first['conflictId']}.json"
    )
    assert stored.is_file()
    with pytest.raises(ValueError, match="bounded relative path"):
        service.observe_conflict(
            folder_id="docs",
            relative_path=r"\outside.txt",
            local=_conflict_side("local"),
            remote=_conflict_side("remote", device_id=REMOTE_DEVICE_ID),
            expected_revision=0,
        )
    missing_hash = _conflict_side("local")
    missing_hash["contentHash"] = ""
    with pytest.raises(ValueError, match="requires a SHA-256 contentHash"):
        service.observe_conflict(
            folder_id="docs",
            relative_path="missing-hash.txt",
            local=missing_hash,
            remote=_conflict_side(
                "remote",
                device_id=REMOTE_DEVICE_ID,
            ),
            expected_revision=0,
        )
    caller_versioning_claim = _conflict_side("local")
    caller_versioning_claim["versioningEnabled"] = True
    caller_versioning_claim["version"] = "untrusted-version"
    with pytest.raises(ValueError, match="versioning assertions"):
        service.observe_conflict(
            folder_id="docs",
            relative_path="claim.txt",
            local=caller_versioning_claim,
            remote=_conflict_side(
                "remote",
                device_id=REMOTE_DEVICE_ID,
            ),
            expected_revision=0,
        )


def test_conflict_resolution_rejects_stale_and_unversioned_destructive_plan(
    tmp_path: Path,
    syncthing_server: SyncthingServer,
) -> None:
    service = _service(tmp_path, syncthing_server)
    conflict = service.observe_conflict(
        folder_id="docs",
        relative_path="summary.txt",
        local=_conflict_side("local"),
        remote=_conflict_side("remote", device_id=REMOTE_DEVICE_ID),
        expected_revision=0,
    )
    plan = service.build_conflict_resolution_plan(
        conflict,
        resolution="keep-local",
    )

    assert plan["actions"][0]["operation"] == "replace-remote-from-local"
    assert plan["guards"]["deletionApprovalRequired"] is True
    assert plan["guards"]["providerVersioningRequired"] is True
    assert plan["summary"]["executionPerformed"] is False
    assert (
        service.authorize_conflict_resolution(
            plan,
            current_conflict=conflict,
            approved=False,
            deletion_approved=False,
            expected_revision=1,
        )["status"]
        == "approval_required"
    )
    unverified_provider = service.authorize_conflict_resolution(
        plan,
        current_conflict=conflict,
        approved=True,
        deletion_approved=False,
        expected_revision=1,
    )
    assert unverified_provider["status"] == "provider_evidence_unverified"
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "summary.txt").write_bytes(b"local")
    _configure_folder_versioning(
        syncthing_server,
        path=shared,
        active=True,
    )
    blocked = service.authorize_conflict_resolution(
        plan,
        current_conflict=conflict,
        approved=True,
        deletion_approved=True,
        expected_revision=1,
    )
    assert blocked["status"] == "remote_versioning_unverified"
    assert blocked["providerEvidence"]["providerVerified"] is True
    assert blocked["providerEvidence"]["activeVersioning"] is True
    assert blocked["executionPerformed"] is False
    assert syncthing_server.state.actions == []

    drifted = service.observe_conflict(
        folder_id="docs",
        relative_path="summary.txt",
        local=_conflict_side(
            "local",
            modified_at="2026-07-24T09:00:02Z",
        ),
        remote=_conflict_side("remote", device_id=REMOTE_DEVICE_ID),
        expected_revision=1,
    )
    stale = service.authorize_conflict_resolution(
        plan,
        current_conflict=drifted,
        approved=True,
        deletion_approved=True,
        expected_revision=2,
    )
    assert stale["status"] == "stale_plan"
    assert stale["executionPerformed"] is False
    stale_observation = service.authorize_conflict_resolution(
        plan,
        current_conflict=conflict,
        approved=True,
        deletion_approved=True,
        expected_revision=2,
    )
    assert stale_observation["status"] == "stale_observation"
    assert stale_observation["executionPerformed"] is False


def test_keep_both_authorizes_non_destructive_contract_without_execution(
    tmp_path: Path,
    syncthing_server: SyncthingServer,
) -> None:
    service = _service(tmp_path, syncthing_server)
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "summary.txt").write_bytes(b"local")
    _configure_folder_versioning(
        syncthing_server,
        path=shared,
        active=False,
    )
    conflict = service.observe_conflict(
        folder_id="docs",
        relative_path="summary.txt",
        local=_conflict_side("local"),
        remote=_conflict_side("remote", device_id=REMOTE_DEVICE_ID),
        expected_revision=0,
    )
    plan = service.build_conflict_resolution_plan(
        conflict,
        resolution="keep-both",
    )

    assert plan["risk"]["destructive"] is False
    assert plan["actions"][0]["path"].startswith(
        "summary.neyvia-conflict-"
    )
    assert conflict["conflictId"].removeprefix("syncconflict_") in (
        plan["actions"][0]["path"]
    )
    assert plan["actions"][0]["destinationWriteMode"] == "create-exclusive"
    assert plan["actions"][0]["collisionResistanceBits"] == 96
    assert plan["actions"][0]["sourceVerification"][
        "expectedPersistedRemoteSha256"
    ] == conflict["remote"]["contentHash"]
    receipt = service.authorize_conflict_resolution(
        plan,
        current_conflict=conflict,
        approved=True,
        deletion_approved=False,
        expected_revision=1,
    )

    assert receipt["status"] == "resolution_authorized"
    assert receipt["details"]["executionPerformed"] is False
    assert receipt["details"]["deletionApproved"] is False
    assert receipt["details"]["localDeviceRef"] == conflict["local"][
        "deviceRef"
    ]
    assert receipt["details"]["remoteDeviceRef"] == conflict["remote"][
        "deviceRef"
    ]
    recheck = receipt["details"]["executorRecheck"]
    assert recheck["remoteSourceStaging"][0][
        "expectedPersistedRemoteSha256"
    ] == conflict["remote"]["contentHash"]
    assert recheck["exclusiveDestinations"][0]["absenceVerified"] is True
    assert {
        "stage-remote-bytes-separately",
        "persisted-remote-sha256-before-commit",
        "exclusive-destination-absence",
        "create-exclusive-commit",
    }.issubset(set(recheck["requiredChecks"]))
    assert syncthing_server.state.actions == []
    persisted = (
        tmp_path
        / ".agent_control"
        / "folder_sync"
        / "receipts"
        / f"{receipt['receiptId']}.json"
    )
    assert json.loads(persisted.read_text(encoding="utf-8")) == receipt


def test_remote_deletion_stays_blocked_without_remote_attestation(
    tmp_path: Path,
    syncthing_server: SyncthingServer,
) -> None:
    service = _service(tmp_path, syncthing_server)
    shared = tmp_path / "shared"
    shared.mkdir()
    _configure_folder_versioning(
        syncthing_server,
        path=shared,
        active=True,
    )
    conflict = service.observe_conflict(
        folder_id="docs",
        relative_path="obsolete.txt",
        local=_conflict_side("local", deleted=True),
        remote=_conflict_side("remote", device_id=REMOTE_DEVICE_ID),
        expected_revision=0,
    )
    plan = service.build_conflict_resolution_plan(
        conflict,
        resolution="keep-local",
    )

    assert plan["actions"][0]["operation"] == "delete-remote"
    blocked = service.authorize_conflict_resolution(
        plan,
        current_conflict=conflict,
        approved=True,
        deletion_approved=False,
        expected_revision=1,
    )
    assert blocked["status"] == "remote_versioning_unverified"

    blocked_remote = service.authorize_conflict_resolution(
        plan,
        current_conflict=conflict,
        approved=True,
        deletion_approved=True,
        expected_revision=1,
    )
    assert blocked_remote["status"] == "remote_versioning_unverified"
    assert blocked_remote["remoteAttestationAvailable"] is False
    assert blocked_remote["executionPerformed"] is False


def test_remote_nondestructive_destination_is_blocked_without_attestation(
    tmp_path: Path,
    syncthing_server: SyncthingServer,
) -> None:
    service = _service(tmp_path, syncthing_server)
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "remote-missing.txt").write_bytes(b"local")
    _configure_folder_versioning(
        syncthing_server,
        path=shared,
        active=False,
    )
    conflict = service.observe_conflict(
        folder_id="docs",
        relative_path="remote-missing.txt",
        local=_conflict_side("local"),
        remote=_conflict_side(
            "remote",
            deleted=True,
            device_id=REMOTE_DEVICE_ID,
        ),
        expected_revision=0,
    )
    plan = service.build_conflict_resolution_plan(
        conflict,
        resolution="keep-both",
    )

    assert plan["actions"][0]["destructive"] is False
    assert plan["actions"][0]["destination"] == "remote"
    blocked = service.authorize_conflict_resolution(
        plan,
        current_conflict=conflict,
        approved=True,
        deletion_approved=False,
        expected_revision=1,
    )

    assert blocked["status"] == "remote_versioning_unverified"
    assert blocked["remoteAttestationAvailable"] is False


def test_keep_both_collision_blocks_before_exclusive_create(
    tmp_path: Path,
    syncthing_server: SyncthingServer,
) -> None:
    service = _service(tmp_path, syncthing_server)
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "summary.txt").write_bytes(b"local")
    _configure_folder_versioning(
        syncthing_server,
        path=shared,
        active=False,
    )
    conflict = service.observe_conflict(
        folder_id="docs",
        relative_path="summary.txt",
        local=_conflict_side("local"),
        remote=_conflict_side("remote", device_id=REMOTE_DEVICE_ID),
        expected_revision=0,
    )
    plan = service.build_conflict_resolution_plan(
        conflict,
        resolution="keep-both",
    )
    collision = shared / plan["actions"][0]["path"]
    collision.write_bytes(b"already-present")

    blocked = service.authorize_conflict_resolution(
        plan,
        current_conflict=conflict,
        approved=True,
        deletion_approved=False,
        expected_revision=1,
    )

    assert blocked["status"] == "provider_evidence_unverified"
    evidence = blocked["providerEvidence"]
    assert evidence["exclusiveDestinationAbsenceVerified"] is False
    assert evidence["exclusiveDestinations"][0]["absenceVerified"] is False


def test_peer_membership_requires_full_device_identity_digest(
    tmp_path: Path,
    syncthing_server: SyncthingServer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(tmp_path, syncthing_server)
    original_device_ref = service._device_ref

    def colliding_remote_ref(device_id: str) -> str:
        if device_id in {REMOTE_DEVICE_ID, OTHER_REMOTE_DEVICE_ID}:
            return "device-deadbeefdeadbeef"
        return original_device_ref(device_id)

    monkeypatch.setattr(service, "_device_ref", colliding_remote_ref)
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "identity.txt").write_bytes(b"local")
    _configure_folder_versioning(
        syncthing_server,
        path=shared,
        active=False,
    )
    syncthing_server.state.folders["docs"]["devices"] = [
        {"deviceID": OTHER_REMOTE_DEVICE_ID}
    ]
    conflict = service.observe_conflict(
        folder_id="docs",
        relative_path="identity.txt",
        local=_conflict_side("local"),
        remote=_conflict_side("remote", device_id=REMOTE_DEVICE_ID),
        expected_revision=0,
    )
    plan = service.build_conflict_resolution_plan(
        conflict,
        resolution="keep-both",
    )

    blocked = service.authorize_conflict_resolution(
        plan,
        current_conflict=conflict,
        approved=True,
        deletion_approved=False,
        expected_revision=1,
    )

    assert blocked["status"] == "provider_evidence_unverified"
    assert blocked["providerEvidence"]["folderMembershipVerified"] is False


def test_local_destructive_authorization_requires_live_bytes_and_membership(
    tmp_path: Path,
    syncthing_server: SyncthingServer,
) -> None:
    service = _service(tmp_path, syncthing_server)
    shared = tmp_path / "shared"
    shared.mkdir()
    target = shared / "replace.txt"
    target.write_bytes(b"local")
    _configure_folder_versioning(
        syncthing_server,
        path=shared,
        active=True,
        include_remote=False,
    )
    conflict = service.observe_conflict(
        folder_id="docs",
        relative_path="replace.txt",
        local=_conflict_side("local"),
        remote=_conflict_side("remote", device_id=REMOTE_DEVICE_ID),
        expected_revision=0,
    )
    plan = service.build_conflict_resolution_plan(
        conflict,
        resolution="keep-remote",
    )
    missing_membership = service.authorize_conflict_resolution(
        plan,
        current_conflict=conflict,
        approved=True,
        deletion_approved=True,
        expected_revision=1,
    )
    assert missing_membership["status"] == "provider_evidence_unverified"
    assert missing_membership["providerEvidence"][
        "folderMembershipVerified"
    ] is False

    _configure_folder_versioning(
        syncthing_server,
        path=shared,
        active=True,
    )
    target.write_bytes(b"changed-after-observation")
    changed_bytes = service.authorize_conflict_resolution(
        plan,
        current_conflict=conflict,
        approved=True,
        deletion_approved=True,
        expected_revision=1,
    )
    assert changed_bytes["status"] == "provider_evidence_unverified"
    assert changed_bytes["providerEvidence"]["localBytesVerified"] is False

    target.write_bytes(b"local")
    _configure_folder_versioning(
        syncthing_server,
        path=shared,
        active=False,
    )
    inactive_versioning = service.authorize_conflict_resolution(
        plan,
        current_conflict=conflict,
        approved=True,
        deletion_approved=True,
        expected_revision=1,
    )
    assert inactive_versioning["status"] == "versioning_evidence_unverified"
    assert inactive_versioning["providerEvidence"]["providerVerified"] is True

    _configure_folder_versioning(
        syncthing_server,
        path=shared,
        active=True,
    )
    authorized = service.authorize_conflict_resolution(
        plan,
        current_conflict=conflict,
        approved=True,
        deletion_approved=True,
        expected_revision=1,
    )
    assert authorized["status"] == "resolution_authorized"
    assert authorized["details"]["executionPerformed"] is False
    assert authorized["details"]["revision"] == 2
    evidence = authorized["details"]["providerResolutionEvidence"]
    assert evidence["providerVerified"] is True
    assert evidence["localBytesVerified"] is True
    assert evidence["folderMembershipVerified"] is True
    assert authorized["details"]["remoteObservationTrust"] == (
        "unverifiedObservation"
    )
    assert authorized["details"][
        "executorExpectedProviderEvidenceChecksum"
    ]
    assert authorized["details"]["executorRecheck"]["conflictRevision"] == 2
    assert set(
        authorized["details"]["executorRecheck"]["requiredChecks"]
    ) == {
        "revision",
        "base-state",
        "provider-folder-metadata",
        "local-file-sha256-or-absence",
        "peer-membership",
        "stage-remote-bytes-separately",
        "persisted-remote-sha256-before-commit",
    }
    assert authorized["details"]["executorRecheck"][
        "remoteSourceStaging"
    ][0]["expectedPersistedRemoteSha256"] == conflict["remote"]["contentHash"]


def test_missing_remote_staging_contract_blocks_authorization(
    tmp_path: Path,
    syncthing_server: SyncthingServer,
) -> None:
    service = _service(tmp_path, syncthing_server)
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "replace.txt").write_bytes(b"local")
    _configure_folder_versioning(
        syncthing_server,
        path=shared,
        active=True,
    )
    conflict = service.observe_conflict(
        folder_id="docs",
        relative_path="replace.txt",
        local=_conflict_side("local"),
        remote=_conflict_side("remote", device_id=REMOTE_DEVICE_ID),
        expected_revision=0,
    )
    plan = service.build_conflict_resolution_plan(
        conflict,
        resolution="keep-remote",
    )
    plan["actions"][0].pop("sourceVerification")
    plan["planChecksum"] = service._conflict_plan_checksum(plan)
    (
        service.plan_root / f"{plan['planId']}.json"
    ).write_text(json.dumps(plan), encoding="utf-8")

    blocked = service.authorize_conflict_resolution(
        plan,
        current_conflict=conflict,
        approved=True,
        deletion_approved=True,
        expected_revision=1,
    )

    assert blocked["status"] == "plan_semantics_unverified"
    assert blocked["executionPerformed"] is False


def test_offline_reconnect_receipts_are_durable_redacted_observations(
    tmp_path: Path,
    syncthing_server: SyncthingServer,
) -> None:
    service = _service(tmp_path, syncthing_server)
    offline = service.record_connectivity_observation(
        folder_id="docs",
        online=False,
        device_id=DEVICE_ID,
        reason="token=must-not-escape password=also-private",
        expected_revision=0,
    )
    reconnected = service.record_connectivity_observation(
        folder_id="docs",
        online=True,
        device_id=DEVICE_ID,
        reason="authorization=private-value link restored",
        expected_revision=1,
    )
    still_online = service.record_connectivity_observation(
        folder_id="docs",
        online=True,
        device_id=DEVICE_ID,
        reason="stable",
        expected_revision=2,
    )

    assert offline["status"] == "offline"
    assert reconnected["status"] == "reconnected"
    assert reconnected["details"]["previousStatus"] == "offline"
    assert reconnected["details"]["reconciliationRequired"] is True
    assert reconnected["details"]["serviceRunningClaimed"] is False
    assert reconnected["details"]["revision"] == 2
    assert reconnected["details"]["lastOfflineInterval"]["startedAt"]
    assert reconnected["details"]["lastOfflineInterval"]["endedAt"]
    assert still_online["details"]["lastOfflineInterval"] == reconnected[
        "details"
    ]["lastOfflineInterval"]
    assert still_online["details"]["revision"] == 3
    serialized = json.dumps([offline, reconnected, still_online])
    assert "must-not-escape" not in serialized
    assert "also-private" not in serialized
    assert "private-value" not in serialized
    assert DEVICE_ID not in serialized
    receipt_files = list(
        (
            tmp_path / ".agent_control" / "folder_sync" / "receipts"
        ).glob("*.json")
    )
    assert len(receipt_files) == 3
    state_files = list(
        (
            tmp_path / ".agent_control" / "folder_sync" / "connectivity"
        ).glob("*.json")
    )
    assert len(state_files) == 1
    state = json.loads(state_files[0].read_text(encoding="utf-8"))
    assert state["serviceRunningClaimed"] is False
    assert state["providerProcessInspected"] is False
    assert state["lastOfflineInterval"] == reconnected["details"][
        "lastOfflineInterval"
    ]

    original_state = copy.deepcopy(state)
    state["lastObservedAt"] = "tampered"
    state_files[0].write_text(json.dumps(state), encoding="utf-8")
    with pytest.raises(RuntimeError, match="integrity validation"):
        service.record_connectivity_observation(
            folder_id="docs",
            online=True,
            device_id=DEVICE_ID,
            expected_revision=3,
        )
    rebound = copy.deepcopy(original_state)
    rebound["folderId"] = "other"
    rebound["stateChecksum"] = service._connectivity_state_checksum(rebound)
    state_files[0].write_text(json.dumps(rebound), encoding="utf-8")
    with pytest.raises(RuntimeError, match="does not match its relationship"):
        service.record_connectivity_observation(
            folder_id="docs",
            online=True,
            device_id=DEVICE_ID,
            expected_revision=3,
        )


def test_relationship_locks_and_revisions_serialize_competing_writers(
    tmp_path: Path,
    syncthing_server: SyncthingServer,
) -> None:
    service = _service(tmp_path, syncthing_server)
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "race.txt").write_bytes(b"local")
    _configure_folder_versioning(
        syncthing_server,
        path=shared,
        active=False,
    )
    conflict = service.observe_conflict(
        folder_id="docs",
        relative_path="race.txt",
        local=_conflict_side("local"),
        remote=_conflict_side("remote", device_id=REMOTE_DEVICE_ID),
        expected_revision=0,
    )
    plan = service.build_conflict_resolution_plan(
        conflict,
        resolution="keep-both",
    )

    def authorize_once() -> dict[str, Any]:
        return service.authorize_conflict_resolution(
            plan,
            current_conflict=conflict,
            approved=True,
            deletion_approved=False,
            expected_revision=1,
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        auth_results = list(
            executor.map(lambda _index: authorize_once(), range(2))
        )
    assert sorted(item["status"] for item in auth_results) == [
        "resolution_authorized",
        "stale_revision",
    ]

    def offline_once() -> dict[str, Any]:
        return service.record_connectivity_observation(
            folder_id="docs",
            online=False,
            device_id=DEVICE_ID,
            expected_revision=0,
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        connectivity_results = list(
            executor.map(lambda _index: offline_once(), range(2))
        )
    assert sorted(item["status"] for item in connectivity_results) == [
        "offline",
        "stale_revision",
    ]


def test_orphan_authorization_receipt_is_classified_and_ignored_on_retry(
    tmp_path: Path,
    syncthing_server: SyncthingServer,
) -> None:
    service = _service(tmp_path, syncthing_server)
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "orphan.txt").write_bytes(b"local")
    _configure_folder_versioning(
        syncthing_server,
        path=shared,
        active=False,
    )
    conflict = service.observe_conflict(
        folder_id="docs",
        relative_path="orphan.txt",
        local=_conflict_side("local"),
        remote=_conflict_side("remote", device_id=REMOTE_DEVICE_ID),
        expected_revision=0,
    )
    plan = service.build_conflict_resolution_plan(
        conflict,
        resolution="keep-both",
    )
    transaction_id = "synctxn_" + "a" * 20
    orphan_receipt = service._receipt(
        "authorize-conflict-resolution",
        "docs",
        ok=True,
        status="resolution_authorized",
        details={
            "journalTransactionRef": transaction_id,
            "conflictId": conflict["conflictId"],
            "planId": plan["planId"],
            "planChecksum": plan["planChecksum"],
            "baseStateChecksum": conflict["baseStateChecksum"],
            "revision": 2,
            "executorExpectedRevision": 2,
            "commitRequirement": (
                "matching-committed-journal-and-conflict-binding"
            ),
            "executorExpectedProviderEvidenceChecksum": "",
            "executionPerformed": False,
            "syntheticCrashPoint": "after-receipt-before-revision",
        },
    )
    service._write_authorization_journal(
        conflict["conflictId"],
        {
            "transactionId": transaction_id,
            "status": "receipt_written",
            "createdAt": "2026-07-24T10:00:00Z",
            "receiptId": orphan_receipt["receiptId"],
            "planId": plan["planId"],
            "planChecksum": plan["planChecksum"],
            "baseStateChecksum": conflict["baseStateChecksum"],
            "sourceRevision": 1,
            "targetRevision": 2,
            "providerEvidenceChecksum": "",
        },
    )

    result = service.authorize_conflict_resolution(
        plan,
        current_conflict=conflict,
        approved=True,
        deletion_approved=False,
        expected_revision=1,
    )

    assert result["status"] == "orphan_receipt_detected"
    assert result["classification"] == (
        "receipt-written-before-conflict-binding"
    )
    assert result["authoritative"] is False
    assert result["retryAllowed"] is True
    journal = json.loads(
        (
            service.transaction_root
            / f"{conflict['conflictId']}.json"
        ).read_text(encoding="utf-8")
    )
    assert journal["status"] == "orphan_receipt"
    assert journal["integrityScope"] == "accidental-corruption-only"

    retried = service.authorize_conflict_resolution(
        plan,
        current_conflict=conflict,
        approved=True,
        deletion_approved=False,
        expected_revision=1,
    )
    assert retried["status"] == "resolution_authorized"
    assert retried["receiptId"] != orphan_receipt["receiptId"]
    assert retried["details"]["executionPerformed"] is False
    archived = json.loads(
        (
            service.transaction_archive_root
            / f"{transaction_id}.json"
        ).read_text(encoding="utf-8")
    )
    assert archived["status"] == "orphan_receipt"
    assert archived["receiptId"] == orphan_receipt["receiptId"]
    current = service.conflict_observation(conflict["conflictId"])
    assert current["authorizationReceiptId"] == retried["receiptId"]
    assert current["authorizationReceiptId"] != orphan_receipt["receiptId"]


def test_committed_journal_is_superseded_by_strictly_newer_observation(
    tmp_path: Path,
    syncthing_server: SyncthingServer,
) -> None:
    service = _service(tmp_path, syncthing_server)
    shared = tmp_path / "shared"
    shared.mkdir()
    target = shared / "lifecycle.txt"
    target.write_bytes(b"local")
    _configure_folder_versioning(
        syncthing_server,
        path=shared,
        active=False,
    )
    first = service.observe_conflict(
        folder_id="docs",
        relative_path="lifecycle.txt",
        local=_conflict_side("local"),
        remote=_conflict_side("remote", device_id=REMOTE_DEVICE_ID),
        expected_revision=0,
    )
    first_plan = service.build_conflict_resolution_plan(
        first,
        resolution="keep-both",
    )
    first_receipt = service.authorize_conflict_resolution(
        first_plan,
        current_conflict=first,
        approved=True,
        deletion_approved=False,
        expected_revision=1,
    )
    assert first_receipt["status"] == "resolution_authorized"
    assert first_receipt["details"]["revision"] == 2

    target.write_bytes(b"changed")
    changed = service.observe_conflict(
        folder_id="docs",
        relative_path="lifecycle.txt",
        local=_conflict_side("changed"),
        remote=_conflict_side("remote", device_id=REMOTE_DEVICE_ID),
        expected_revision=2,
    )
    assert changed["revision"] == 3
    active_journal = json.loads(
        (
            service.transaction_root
            / f"{first['conflictId']}.json"
        ).read_text(encoding="utf-8")
    )
    assert active_journal["status"] == "superseded-by-new-observation"
    assert active_journal["supersededFromRevision"] == 2
    assert active_journal["supersededByRevision"] == 3
    assert active_journal["supersededByBaseStateChecksum"] == (
        changed["baseStateChecksum"]
    )
    archived = json.loads(
        (
            service.transaction_archive_root
            / f"{active_journal['transactionId']}.json"
        ).read_text(encoding="utf-8")
    )
    assert archived == active_journal

    second_plan = service.build_conflict_resolution_plan(
        changed,
        resolution="keep-both",
    )
    second_receipt = service.authorize_conflict_resolution(
        second_plan,
        current_conflict=changed,
        approved=True,
        deletion_approved=False,
        expected_revision=3,
    )
    assert second_receipt["status"] == "resolution_authorized"
    assert second_receipt["details"]["revision"] == 4


def test_corrupt_committed_journal_blocks_new_observation(
    tmp_path: Path,
    syncthing_server: SyncthingServer,
) -> None:
    service = _service(tmp_path, syncthing_server)
    shared = tmp_path / "shared"
    shared.mkdir()
    target = shared / "corrupt-journal.txt"
    target.write_bytes(b"local")
    _configure_folder_versioning(
        syncthing_server,
        path=shared,
        active=False,
    )
    first = service.observe_conflict(
        folder_id="docs",
        relative_path="corrupt-journal.txt",
        local=_conflict_side("local"),
        remote=_conflict_side("remote", device_id=REMOTE_DEVICE_ID),
        expected_revision=0,
    )
    plan = service.build_conflict_resolution_plan(
        first,
        resolution="keep-both",
    )
    receipt = service.authorize_conflict_resolution(
        plan,
        current_conflict=first,
        approved=True,
        deletion_approved=False,
        expected_revision=1,
    )
    assert receipt["status"] == "resolution_authorized"
    journal_path = (
        service.transaction_root / f"{first['conflictId']}.json"
    )
    corrupt = json.loads(journal_path.read_text(encoding="utf-8"))
    corrupt["baseStateChecksum"] = "f" * 64
    journal_path.write_text(json.dumps(corrupt), encoding="utf-8")
    target.write_bytes(b"changed")

    with pytest.raises(RuntimeError, match="accidental-corruption"):
        service.observe_conflict(
            folder_id="docs",
            relative_path="corrupt-journal.txt",
            local=_conflict_side("changed"),
            remote=_conflict_side("remote", device_id=REMOTE_DEVICE_ID),
            expected_revision=2,
        )

    persisted = service.conflict_observation(first["conflictId"])
    assert persisted["revision"] == 2
    assert persisted["baseStateChecksum"] == first["baseStateChecksum"]


@pytest.mark.parametrize(
    "journal_status",
    ["prepared", "receipt_written", "inconsistent"],
)
def test_incomplete_authorization_journal_blocks_new_observation(
    tmp_path: Path,
    syncthing_server: SyncthingServer,
    journal_status: str,
) -> None:
    service = _service(tmp_path, syncthing_server)
    first = service.observe_conflict(
        folder_id="docs",
        relative_path="drift.txt",
        local=_conflict_side("local"),
        remote=_conflict_side("remote", device_id=REMOTE_DEVICE_ID),
        expected_revision=0,
    )
    plan = service.build_conflict_resolution_plan(
        first,
        resolution="keep-both",
    )
    service._write_authorization_journal(
        first["conflictId"],
        {
            "transactionId": "synctxn_" + "b" * 20,
            "status": journal_status,
            "createdAt": "2026-07-24T10:00:00Z",
            "receiptId": "syncreceipt_" + "c" * 20,
            "planId": plan["planId"],
            "planChecksum": plan["planChecksum"],
            "baseStateChecksum": first["baseStateChecksum"],
            "sourceRevision": 1,
            "targetRevision": 2,
            "providerEvidenceChecksum": "",
        },
    )
    blocked = service.observe_conflict(
        folder_id="docs",
        relative_path="drift.txt",
        local=_conflict_side("changed"),
        remote=_conflict_side("remote", device_id=REMOTE_DEVICE_ID),
        expected_revision=1,
    )
    assert blocked["status"] == "authorization_journal_blocks_observation"
    assert blocked["journalStatus"] == journal_status
    assert blocked["authoritative"] is False
    persisted = service.conflict_observation(first["conflictId"])
    assert persisted["revision"] == 1
    journal = json.loads(
        (
            service.transaction_root
            / f"{first['conflictId']}.json"
        ).read_text(encoding="utf-8")
    )
    assert journal["status"] == journal_status


def test_adapter_booleans_and_registered_conflict_schemas_are_strict(
    tmp_path: Path,
) -> None:
    adapters = CapabilityAdapterRegistry(tmp_path)
    conflict = adapters._execute_folder_sync(
        {
            "operation": "observe_conflict",
            "folderId": "docs",
            "relativePath": "adapter.txt",
            "local": _conflict_side("local"),
            "remote": _conflict_side(
                "remote",
                device_id=REMOTE_DEVICE_ID,
            ),
            "expectedRevision": 0,
        }
    )
    plan = adapters._execute_folder_sync(
        {
            "operation": "plan_conflict_resolution",
            "conflictId": conflict["conflictId"],
            "resolution": "keep-both",
        }
    )
    with pytest.raises(ValueError, match="online must be a boolean"):
        adapters._execute_folder_sync(
            {
                "operation": "record_connectivity",
                "folderId": "docs",
                "deviceId": DEVICE_ID,
                "online": "false",
                "expectedRevision": 0,
            }
        )
    with pytest.raises(ValueError, match="approved must be a boolean"):
        adapters._execute_folder_sync(
            {
                "operation": "authorize_conflict_resolution",
                "planId": plan["planId"],
                "conflictId": conflict["conflictId"],
                "approved": "false",
                "deletionApproved": False,
                "expectedRevision": 0,
            }
        )
    with pytest.raises(ValueError, match="deletionApproved must be a boolean"):
        adapters._execute_folder_sync(
            {
                "operation": "authorize_conflict_resolution",
                "planId": plan["planId"],
                "conflictId": conflict["conflictId"],
                "approved": True,
                "deletionApproved": "false",
                "expectedRevision": 0,
            }
        )
    blocked = adapters._execute_folder_sync(
        {
            "operation": "authorize_conflict_resolution",
            "planId": plan["planId"],
            "conflictId": conflict["conflictId"],
            "approved": True,
            "deletionApproved": False,
            "expectedRevision": 1,
        }
    )
    assert blocked["status"] == "provider_evidence_unverified"
    assert blocked["executionPerformed"] is False

    registry = ToolManifestRegistry(
        Path(__file__).resolve().parents[1]
        / "config"
        / "tool_suite_lock.json"
    )
    operations = {
        item["operationId"]: item
        for item in registry.describe("tool.neyvia-folder-sync")["operations"]
    }
    expected_ids = {
        "sync.observe-conflict",
        "sync.plan-conflict-resolution",
        "sync.authorize-conflict-resolution",
        "sync.record-connectivity",
    }
    assert expected_ids.issubset(operations)
    for operation_id in expected_ids:
        _schema, strict, warnings = strict_schema(
            operations[operation_id]["inputSchema"]
        )
        assert strict is True, (operation_id, warnings)
    authorize_schema = operations[
        "sync.authorize-conflict-resolution"
    ]["inputSchema"]
    assert authorize_schema["additionalProperties"] is False
    assert set(authorize_schema["required"]) == {
        "planId",
        "conflictId",
        "approved",
        "deletionApproved",
        "expectedRevision",
    }
    assert authorize_schema["properties"]["approved"] == {
        "type": "boolean",
        "const": True,
    }
    assert authorize_schema["properties"]["deletionApproved"]["type"] == (
        "boolean"
    )
    authorize_output = operations[
        "sync.authorize-conflict-resolution"
    ]["outputSchema"]
    assert set(authorize_output["required"]) == {"ok", "status"}
    assert authorize_output["properties"]["executionPerformed"] == {
        "type": "boolean"
    }
    assert operations["sync.record-connectivity"]["inputSchema"][
        "properties"
    ]["online"]["type"] == "boolean"


def test_typed_capability_operation_is_discoverable() -> None:
    service = CapabilityService(Path.cwd())
    result = service.execute_tool_operation(
        {
            "toolId": "tool.neyvia-folder-sync",
            "operationId": "sync.compatibility",
            "arguments": {},
            "permissionMode": "workspace_safe",
        }
    )

    assert result["ok"] is True
    assert result["capabilityId"] == "sync.health"
    binary = result["result"]["binary"]
    assert isinstance(binary["installed"], bool)
    assert isinstance(binary["hashVerified"], bool)
    assert binary["hashVerified"] is bool(
        binary["installed"]
        and binary["expectedSha256"]
        and binary["actualSha256"]
        and binary["expectedSha256"].casefold()
        == binary["actualSha256"].casefold()
    )
    assert result["result"]["transport"]["credentialsExposed"] is False
