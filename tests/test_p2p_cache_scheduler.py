from __future__ import annotations

import base64
import hashlib
import json
import os
import sqlite3
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import blake3
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import grant_agent.p2p_cache as p2p_cache_module
from grant_agent.p2p_cache import P2PCacheService


_APPROVAL_KEY_ID = "test-ed25519-key"
_APPROVAL_SIGNER = Ed25519PrivateKey.from_private_bytes(b"\x19" * 32)


def _make_directory_reparse(link: Path, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    link.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        completed = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(target)],
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode != 0:
            pytest.skip("Windows junction creation is unavailable")
    else:
        link.symlink_to(target, target_is_directory=True)


def _remove_directory_reparse(link: Path) -> None:
    if not os.path.lexists(link):
        return
    if os.name == "nt":
        os.rmdir(link)
    else:
        link.unlink()


def _service(tmp_path: Path, *, verified_sidecar: bool = False) -> P2PCacheService:
    workspace = tmp_path / "workspace"
    workspace.mkdir(exist_ok=True)
    protected_root = tmp_path / "protected-gc-authority"
    protected_root.mkdir(exist_ok=True)
    public_key_path = protected_root / "approval-public-key.pem"
    public_key_path.write_bytes(
        _APPROVAL_SIGNER.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    )
    sidecar = tmp_path / "neyvia-iroh-cache.exe"
    executable = ""
    executable_hash = ""
    if verified_sidecar:
        sidecar.write_bytes(b"verified-test-sidecar")
        executable = str(sidecar)
        executable_hash = hashlib.sha256(sidecar.read_bytes()).hexdigest()
    config = {
        "schema": "neyvia.p2p-cache-config/v1",
        "transport": {
            "name": "Iroh",
            "executable": executable,
            "executableSha256": executable_hash,
            "stateRoot": str(tmp_path / "iroh-state"),
            "storeRoot": str(tmp_path / "iroh-store"),
            "persistentSession": False,
        },
        "cache": {
            "root": str(tmp_path / "objects"),
            "maxImportBytes": 1024 * 1024,
            "maxTextReadBytes": 128,
            "copyBufferBytes": 64,
            "garbageCollection": {
                "maxDeletesPerRun": 10,
                "maxDeleteBytesPerRun": 1024,
            },
        },
        "policy": {
            "allowedKinds": ["artifact", "context-chunk"],
            "maxScheduleCandidates": 16,
            "maxFetchAttempts": 3,
            "replication": {
                "targetCopies": 4,
                "maxTargetsPerPlan": 2,
            },
            "garbageCollectionApproval": {
                "issuer": "test-capability-approval",
                "algorithm": "Ed25519",
                "keyId": _APPROVAL_KEY_ID,
                "protectedRoot": str(protected_root),
                "publicKeyPath": str(public_key_path),
                "ledgerPath": str(protected_root / "consumption.sqlite3"),
                "maxTtlSeconds": 300,
            },
            "peers": [],
        },
    }
    config_path = tmp_path / "cache.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    return P2PCacheService(workspace, config_path=config_path)


def _peer(
    peer_ref: str,
    digest: str,
    *,
    health: str = "healthy",
    latency_ms: float = 20,
    endpoint_character: str = "a",
) -> dict[str, object]:
    return {
        "peerRef": peer_ref,
        "endpointId": endpoint_character * 64,
        "enabled": True,
        "health": {
            "status": health,
            "latencyMs": latency_ms,
        },
        "offers": {digest: f"opaque-ticket-{peer_ref}"},
    }


def _import(
    service: P2PCacheService,
    name: str,
    content: bytes,
    *,
    pin: bool,
) -> str:
    source = service.root / name
    source.write_bytes(content)
    receipt = service.import_object(
        service.plan_import(source, pin=pin),
        approved=True,
    )
    return str(receipt["objectHash"])


def _canonical_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _gc_approval(
    plan: dict[str, object],
    *,
    approval_id: str = "gcauth_" + "a" * 20,
    principal: str = "operator.test",
    issued_at: datetime | None = None,
    expires_at: datetime | None = None,
    signer: Ed25519PrivateKey = _APPROVAL_SIGNER,
) -> dict[str, object]:
    issued = issued_at or datetime.now(timezone.utc)
    expires = expires_at or issued + timedelta(minutes=2)
    scope = {
        "permission": "destructive",
        "action": "p2p-cache.garbage-collection",
        "planId": str(plan["planId"]),
        "planHash": str(plan["planHash"]),
    }
    approval: dict[str, object] = {
        "schema": "neyvia.p2p-cache-gc-approval/v3",
        "approvalId": approval_id,
        "issuer": "test-capability-approval",
        "algorithm": "Ed25519",
        "keyId": _APPROVAL_KEY_ID,
        "principal": principal,
        **scope,
        "scopeHash": blake3.blake3(
            _canonical_bytes(scope)
        ).hexdigest(),
        "issuedAt": issued.isoformat().replace("+00:00", "Z"),
        "expiresAt": expires.isoformat().replace("+00:00", "Z"),
    }
    approval["signature"] = base64.b64encode(
        signer.sign(_canonical_bytes(approval))
    ).decode("ascii")
    return approval


def test_candidates_are_approved_scored_and_deterministic(tmp_path: Path) -> None:
    service = _service(tmp_path)
    digest = blake3.blake3(b"scheduled").hexdigest()
    service.config["policy"]["peers"] = [
        _peer("peer.z", digest, latency_ms=5, endpoint_character="z"),
        _peer("peer.b", digest, latency_ms=20, endpoint_character="b"),
        _peer("peer.a", digest, latency_ms=20, endpoint_character="a"),
        _peer(
            "peer.degraded",
            digest,
            health="degraded",
            latency_ms=1,
            endpoint_character="d",
        ),
        _peer(
            "peer.offline",
            digest,
            health="offline",
            latency_ms=1,
            endpoint_character="o",
        ),
        {
            "peerRef": "peer.disabled",
            "endpointId": "x" * 64,
            "enabled": False,
            "offers": {digest: "not-eligible"},
        },
    ]

    candidates = service.approved_peer_candidates(digest)
    plan = service.plan_scheduled_fetch(digest)

    assert [item["peerRef"] for item in candidates["candidates"]] == [
        "peer.z",
        "peer.a",
        "peer.b",
        "peer.degraded",
        "peer.offline",
    ]
    assert [item["peerRef"] for item in plan["attemptOrder"]] == [
        "peer.z",
        "peer.a",
        "peer.b",
    ]
    assert candidates["networkProbed"] is False
    assert "endpointId" not in json.dumps(candidates)
    assert "opaque-ticket" not in json.dumps(candidates)


def test_schedule_rejects_reordered_rehashed_score_and_health_drift(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path, verified_sidecar=True)
    digest = blake3.blake3(b"fully-bound-schedule").hexdigest()
    first = _peer(
        "peer.first",
        digest,
        latency_ms=1,
        endpoint_character="f",
    )
    second = _peer(
        "peer.second",
        digest,
        latency_ms=2,
        endpoint_character="s",
    )
    service.config["policy"]["peers"] = [first, second]

    reordered = service.plan_scheduled_fetch(digest)
    reordered["attemptOrder"] = list(reversed(reordered["attemptOrder"]))
    reordered["planHash"] = service._plan_hash(reordered)
    with pytest.raises(ValueError, match="attempt order or health"):
        service.fetch_scheduled(reordered, approved=True)

    rescored = service.plan_scheduled_fetch(digest)
    rescored["attemptOrder"][0]["score"] += 1
    rescored["planHash"] = service._plan_hash(rescored)
    with pytest.raises(ValueError, match="health or score"):
        service.fetch_scheduled(rescored, approved=True)

    drifted = service.plan_scheduled_fetch(digest)
    first["health"]["latencyMs"] = 30
    with pytest.raises(ValueError, match="health or score"):
        service.fetch_scheduled(drifted, approved=True)


def test_missing_sidecar_blocks_before_any_network_attempt(tmp_path: Path) -> None:
    service = _service(tmp_path)
    digest = blake3.blake3(b"missing-sidecar").hexdigest()
    service.config["policy"]["peers"] = [_peer("peer.one", digest)]
    plan = service.plan_scheduled_fetch(digest)

    assert plan["state"] == "transport_unavailable"
    receipt = service.fetch_scheduled(plan, approved=True)

    assert receipt["status"] == "transport_unavailable"
    assert receipt["attempts"] == []
    assert receipt["networkUsed"] is False
    assert not service.index_path.exists()

    unverified = tmp_path / "unverified-sidecar.exe"
    unverified.write_bytes(b"not-the-pinned-binary")
    service.config["transport"]["executable"] = str(unverified)
    service.config["transport"]["executableSha256"] = "0" * 64
    unverified_plan = service.plan_scheduled_fetch(digest)
    unverified_receipt = service.fetch_scheduled(
        unverified_plan,
        approved=True,
    )

    assert unverified_plan["state"] == "transport_unavailable"
    assert unverified_receipt["status"] == "transport_unavailable"
    assert unverified_receipt["networkAttempted"] is False


def test_scheduled_fetch_fails_over_once_and_records_real_success(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(tmp_path, verified_sidecar=True)
    payload = b"multi-peer payload"
    digest = blake3.blake3(payload).hexdigest()
    service.config["policy"]["peers"] = [
        _peer("peer.first", digest, latency_ms=5, endpoint_character="f"),
        _peer("peer.second", digest, latency_ms=10, endpoint_character="s"),
    ]
    calls: list[str] = []

    def fake_sidecar(request: dict[str, object]) -> dict[str, object]:
        ticket = str(request["ticket"])
        calls.append(ticket)
        if ticket.endswith("peer.first"):
            raise RuntimeError("synthetic peer failure")
        Path(str(request["destination"])).write_bytes(payload)
        return {"ok": True, "status": "fetched"}

    monkeypatch.setattr(service, "_run_sidecar", fake_sidecar)
    receipt = service.fetch_scheduled(
        service.plan_scheduled_fetch(digest),
        approved=True,
    )

    assert receipt["ok"] is True
    assert receipt["selectedPeerRef"] == "peer.second"
    assert [attempt["status"] for attempt in receipt["attempts"]] == [
        "failed",
        "succeeded",
    ]
    assert len(calls) == 2
    assert service.read_text(digest)["text"] == payload.decode()


def test_retry_budget_exhaustion_is_bounded_and_does_not_claim_transfer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(tmp_path, verified_sidecar=True)
    digest = blake3.blake3(b"never-arrives").hexdigest()
    service.config["policy"]["peers"] = [
        _peer(
            f"peer.{index}",
            digest,
            latency_ms=index,
            endpoint_character=str(index),
        )
        for index in range(1, 6)
    ]

    def failed_sidecar(request: dict[str, object]) -> dict[str, object]:
        raise RuntimeError("synthetic transport failure")

    monkeypatch.setattr(service, "_run_sidecar", failed_sidecar)
    plan = service.plan_scheduled_fetch(digest)
    receipt = service.fetch_scheduled(plan, approved=True)

    assert len(plan["attemptOrder"]) == 3
    assert receipt["status"] == "attempts_exhausted"
    assert len(receipt["attempts"]) == 3
    assert receipt["networkAttempted"] is True
    assert receipt["networkUsed"] is False
    assert receipt["integrityVerified"] is False
    assert not service._object_path(digest).exists()


def test_scheduled_fetch_rejects_endpoint_transport_and_quota_drift(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(tmp_path, verified_sidecar=True)
    digest = blake3.blake3(b"bound-schedule").hexdigest()
    peer = _peer("peer.bound", digest, endpoint_character="b")
    service.config["policy"]["peers"] = [peer]
    monkeypatch.setattr(
        service,
        "_run_sidecar",
        lambda request: pytest.fail("drifted plan reached the sidecar"),
    )

    endpoint_plan = service.plan_scheduled_fetch(digest)
    peer["endpointId"] = "c" * 64
    with pytest.raises(ValueError, match="endpoint identity"):
        service.fetch_scheduled(endpoint_plan, approved=True)

    peer["endpointId"] = "b" * 64
    policy_plan = service.plan_scheduled_fetch(digest)
    service.config["policy"]["maxFetchAttempts"] = 2
    with pytest.raises(ValueError, match="scheduling policy"):
        service.fetch_scheduled(policy_plan, approved=True)

    service.config["policy"]["maxFetchAttempts"] = 3
    quota_plan = service.plan_scheduled_fetch(digest)
    service.config["cache"]["maxImportBytes"] = 512
    with pytest.raises(ValueError, match="transport policy"):
        service.fetch_scheduled(quota_plan, approved=True)

    service.config["cache"]["maxImportBytes"] = 1024 * 1024
    sidecar_plan = service.plan_scheduled_fetch(digest)
    Path(str(service.config["transport"]["executable"])).write_bytes(
        b"sidecar-drift"
    )
    with pytest.raises(ValueError, match="transport policy"):
        service.fetch_scheduled(sidecar_plan, approved=True)


def test_subprocess_timeout_is_normalized_and_fails_over(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(tmp_path, verified_sidecar=True)
    payload = b"after-timeout"
    digest = blake3.blake3(payload).hexdigest()
    service.config["policy"]["peers"] = [
        _peer("peer.timeout", digest, latency_ms=1, endpoint_character="t"),
        _peer("peer.next", digest, latency_ms=2, endpoint_character="n"),
    ]

    def timeout_then_fetch(request: dict[str, object]) -> dict[str, object]:
        if str(request["ticket"]).endswith("peer.timeout"):
            raise subprocess.TimeoutExpired("iroh", timeout=1)
        Path(str(request["destination"])).write_bytes(payload)
        return {"ok": True, "status": "fetched"}

    monkeypatch.setattr(service, "_run_sidecar", timeout_then_fetch)
    receipt = service.fetch_scheduled(
        service.plan_scheduled_fetch(digest),
        approved=True,
    )

    assert receipt["selectedPeerRef"] == "peer.next"
    assert receipt["attempts"][0]["status"] == "timeout"
    assert receipt["attempts"][0]["errorClass"] == "transport_timeout"
    assert receipt["attempts"][1]["status"] == "succeeded"


def test_persistent_session_timeout_evicts_before_delayed_response(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(tmp_path, verified_sidecar=True)
    service.config["transport"]["persistentSession"] = True
    delayed_response = threading.Event()

    class FakeProcess:
        def __init__(self) -> None:
            self.stopped = False

        def poll(self) -> int | None:
            return 0 if self.stopped else None

    class FakeSession:
        instances: list["FakeSession"] = []

        def __init__(self, **_: object) -> None:
            self.index = len(self.instances)
            self.process = FakeProcess()
            self.broken = False
            self.aborted = False
            self.instances.append(self)

        def request(self, request: dict[str, object]) -> dict[str, object]:
            if self.index == 0:
                threading.Timer(0.02, delayed_response.set).start()
                self.broken = True
                raise RuntimeError("The Iroh cache session timed out")
            return {
                "ok": True,
                "status": "fetched",
                "objectHash": request["objectHash"],
            }

        def abort(self) -> None:
            self.aborted = True
            self.broken = True
            self.process.stopped = True

        def close(self) -> None:
            self.process.stopped = True

    p2p_cache_module.shutdown_p2p_sessions()
    monkeypatch.setattr(p2p_cache_module, "_IrohSession", FakeSession)
    request = {
        "operation": "fetch",
        "stateRoot": str(tmp_path / "iroh-state"),
        "storeRoot": str(tmp_path / "iroh-store"),
        "ticket": "opaque-ticket",
        "objectHash": "a" * 64,
        "destination": str(tmp_path / "destination"),
        "allowedPeers": ["p" * 64],
        "maxBytes": 1024,
    }

    with pytest.raises(RuntimeError, match="timed out"):
        service._run_sidecar(request)
    assert FakeSession.instances[0].aborted is True
    assert p2p_cache_module._IROH_SESSIONS == {}
    assert delayed_response.wait(timeout=1)

    response = service._run_sidecar(request)
    assert response["objectHash"] == "a" * 64
    assert len(FakeSession.instances) == 2
    assert p2p_cache_module._IROH_SESSIONS
    p2p_cache_module.shutdown_p2p_sessions()


def test_peer_eligibility_is_rechecked_before_each_attempt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(tmp_path, verified_sidecar=True)
    digest = blake3.blake3(b"eligibility-drift").hexdigest()
    first = _peer(
        "peer.first",
        digest,
        latency_ms=1,
        endpoint_character="f",
    )
    second = _peer(
        "peer.second",
        digest,
        latency_ms=2,
        endpoint_character="s",
    )
    service.config["policy"]["peers"] = [first, second]
    calls = 0

    def fail_then_degrade(request: dict[str, object]) -> dict[str, object]:
        nonlocal calls
        calls += 1
        second["health"]["status"] = "offline"
        raise RuntimeError("first peer failed")

    monkeypatch.setattr(service, "_run_sidecar", fail_then_degrade)
    with pytest.raises(ValueError, match="attempt order or health"):
        service.fetch_scheduled(
            service.plan_scheduled_fetch(digest),
            approved=True,
        )
    assert calls == 1


def test_attempt_budget_is_rechecked_between_network_attempts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(tmp_path, verified_sidecar=True)
    digest = blake3.blake3(b"budget-drift").hexdigest()
    service.config["policy"]["peers"] = [
        _peer("peer.first", digest, latency_ms=1, endpoint_character="f"),
        _peer("peer.second", digest, latency_ms=2, endpoint_character="s"),
    ]
    calls = 0

    def fail_and_reduce_budget(
        request: dict[str, object],
    ) -> dict[str, object]:
        nonlocal calls
        calls += 1
        service.config["policy"]["maxFetchAttempts"] = 1
        raise RuntimeError("first peer failed")

    monkeypatch.setattr(service, "_run_sidecar", fail_and_reduce_budget)
    plan = service.plan_scheduled_fetch(digest)

    with pytest.raises(ValueError, match="attempt order or health"):
        service.fetch_scheduled(plan, approved=True)
    assert calls == 1


def test_replication_is_bounded_policy_intent_not_fake_execution(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    digest = _import(service, "local.bin", b"local", pin=True)
    service.config["policy"]["peers"] = [
        _peer("peer.c", digest, latency_ms=30, endpoint_character="c"),
        _peer("peer.a", digest, latency_ms=10, endpoint_character="a"),
        _peer("peer.b", digest, latency_ms=20, endpoint_character="b"),
    ]

    plan = service.plan_replication(
        digest,
        replica_peer_refs=["peer.a", "not-approved"],
    )

    assert plan["reportedPeerRefs"] == ["peer.a"]
    assert plan["targetPeerRefs"] == ["peer.a", "peer.b"]
    assert plan["copyAccounting"] == {
        "verifiedCopies": 1,
        "verifiedLocalCopies": 1,
        "verifiedRemoteCopies": 0,
        "plannedCopies": 2,
        "unverifiedReportedCopies": 1,
    }
    assert plan["summary"]["targetSatisfiedByVerifiedCopies"] is False
    assert plan["summary"]["targetCouldBeSatisfiedAfterVerification"] is False
    assert plan["execution"]["implemented"] is False
    assert plan["execution"]["status"] == "planning_only"
    assert plan["summary"]["networkUsed"] is False


def test_gc_is_bounded_approval_gated_and_never_evicts_pinned(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    oldest = _import(service, "old.bin", b"old", pin=False)
    pinned = _import(service, "pinned.bin", b"keep", pin=True)
    newest = _import(service, "new.bin", b"new", pin=False)
    with service._connect(create=True) as database:
        database.execute(
            "UPDATE objects SET accessed_at=? WHERE hash=?",
            ("2026-01-01T00:00:00Z", oldest),
        )
        database.execute(
            "UPDATE objects SET accessed_at=? WHERE hash=?",
            ("2026-01-02T00:00:00Z", pinned),
        )
        database.execute(
            "UPDATE objects SET accessed_at=? WHERE hash=?",
            ("2026-01-03T00:00:00Z", newest),
        )
        database.commit()

    plan = service.plan_garbage_collection(max_objects=1)
    blocked = service.apply_garbage_collection(plan)
    approval = _gc_approval(plan)
    receipt = service.apply_garbage_collection(
        plan,
        approval=approval,
    )

    assert [item["objectHash"] for item in plan["evictions"]] == [
        oldest,
        newest,
    ]
    assert plan["summary"]["pinnedProtected"] == 1
    assert blocked["status"] == "approval_required"
    assert receipt["summary"]["deletedCount"] == 2
    assert service._object_path(pinned).is_file()
    assert service.stats()["summary"] == {
        "objects": 1,
        "bytes": 4,
        "pinned": 1,
    }


def test_gc_rejects_object_drift_before_deletion(tmp_path: Path) -> None:
    service = _service(tmp_path)
    digest = _import(service, "object.bin", b"original", pin=False)
    plan = service.plan_garbage_collection(max_objects=0)
    approval = _gc_approval(plan)
    service._object_path(digest).write_bytes(b"tampered")

    with pytest.raises(RuntimeError, match="changed"):
        service.apply_garbage_collection(
            plan,
            approval=approval,
        )

    assert service._object_path(digest).is_file()


def test_gc_rejects_forged_expired_and_replayed_approval(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    digest = _import(service, "approval.bin", b"approval", pin=False)
    plan = service.plan_garbage_collection(max_objects=0)

    forged = _gc_approval(plan)
    forged["principal"] = "forged-principal"
    with pytest.raises(PermissionError, match="signature"):
        service.apply_garbage_collection(plan, approval=forged)

    issued = datetime.now(timezone.utc) - timedelta(minutes=3)
    expired = _gc_approval(
        plan,
        approval_id="gcauth_" + "b" * 20,
        issued_at=issued,
        expires_at=issued + timedelta(minutes=1),
    )
    with pytest.raises(PermissionError, match="expired"):
        service.apply_garbage_collection(plan, approval=expired)

    valid = _gc_approval(
        plan,
        approval_id="gcauth_" + "c" * 20,
    )
    receipt = service.apply_garbage_collection(plan, approval=valid)
    assert receipt["approvalPrincipal"] == "operator.test"
    with pytest.raises(PermissionError, match="already used"):
        service.apply_garbage_collection(plan, approval=valid)
    assert not service._object_path(digest).exists()


def test_gc_requires_external_approval_authority_key(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    _import(service, "authority.bin", b"authority", pin=False)
    plan = service.plan_garbage_collection(max_objects=0)
    approval = _gc_approval(plan)
    Path(
        str(
            service.config["policy"]["garbageCollectionApproval"][
                "publicKeyPath"
            ]
        )
    ).unlink()

    with pytest.raises(PermissionError, match="authority is unavailable"):
        service.apply_garbage_collection(plan, approval=approval)
    assert not hasattr(service, "approve_garbage_collection")


def test_gc_default_unprovisioned_authority_is_disabled(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    digest = _import(service, "disabled-authority.bin", b"data", pin=False)
    authority = service.config["policy"]["garbageCollectionApproval"]
    authority["keyId"] = ""
    authority["protectedRoot"] = ""
    authority["publicKeyPath"] = ""
    authority["ledgerPath"] = ""

    plan = service.plan_garbage_collection(max_objects=0)

    assert plan["evictions"] == []
    assert plan["summary"]["disabled"] is True
    assert plan["summary"]["approvalAuthorityReady"] is False
    assert service._object_path(digest).is_file()
    with pytest.raises(PermissionError, match="authority is unavailable"):
        service.apply_garbage_collection(
            plan,
            approval=_gc_approval(plan),
        )


def test_gc_ed25519_ledger_is_external_and_index_has_no_mint_or_ledger(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    digest = _import(service, "external-ledger.bin", b"ledger", pin=False)
    plan = service.plan_garbage_collection(max_objects=0)
    approval = _gc_approval(plan)

    receipt = service.apply_garbage_collection(
        plan,
        approval=approval,
    )

    authority = service.config["policy"]["garbageCollectionApproval"]
    ledger_path = Path(str(authority["ledgerPath"]))
    with pytest.raises(ValueError):
        ledger_path.relative_to(service.root)
    with pytest.raises(ValueError):
        ledger_path.relative_to(service.object_root)
    with sqlite3.connect(ledger_path) as ledger:
        state = ledger.execute(
            "SELECT state FROM gc_approvals WHERE approval_id=?",
            (approval["approvalId"],),
        ).fetchone()
    with service._connect(create=False) as index:
        internal = index.execute(
            "SELECT 1 FROM sqlite_master "
            "WHERE type='table' AND name='gc_approvals'"
        ).fetchone()
    assert receipt["approvalConsumed"] is True
    assert state == ("consumed",)
    assert internal is None
    assert not service._object_path(digest).exists()
    assert not hasattr(service, "approve_garbage_collection")


@pytest.mark.parametrize(
    "malformed_evictions",
    [
        {"not": "a-list"},
        [
            {"objectHash": f"{index:064x}"}
            for index in range(
                p2p_cache_module._MAX_GC_DELETES + 1
            )
        ],
    ],
)
def test_gc_rejects_malformed_or_huge_plan_before_lock_or_ledger(
    tmp_path: Path,
    malformed_evictions: object,
) -> None:
    service = _service(tmp_path)
    plan = service.plan_garbage_collection()
    plan["evictions"] = malformed_evictions
    plan["planHash"] = "0" * 64
    ledger_path = Path(
        str(
            service.config["policy"]["garbageCollectionApproval"][
                "ledgerPath"
            ]
        )
    )
    assert p2p_cache_module._OBJECT_MUTATION_LOCKS == {}
    assert not ledger_path.exists()

    with pytest.raises(ValueError, match="exceeds safe limits"):
        service.apply_garbage_collection(plan, approval={})

    assert p2p_cache_module._OBJECT_MUTATION_LOCKS == {}
    assert not ledger_path.exists()


def test_object_lock_registry_cleans_up_after_exception(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    digest = blake3.blake3(b"lock-cleanup").hexdigest()

    with pytest.raises(RuntimeError, match="synthetic"):
        with service._object_mutation_locks([digest]):
            entries = list(
                p2p_cache_module._OBJECT_MUTATION_LOCKS.values()
            )
            assert len(entries) == 1
            assert entries[0].references == 1
            raise RuntimeError("synthetic lock holder failure")

    assert p2p_cache_module._OBJECT_MUTATION_LOCKS == {}


@pytest.mark.parametrize(
    ("limit_name", "limit_value"),
    [
        ("maxDeletesPerRun", -1),
        ("maxDeleteBytesPerRun", -1),
        ("maxDeletesPerRun", True),
        ("maxDeleteBytesPerRun", "100"),
    ],
)
def test_gc_rejects_invalid_configured_limits(
    tmp_path: Path,
    limit_name: str,
    limit_value: object,
) -> None:
    service = _service(tmp_path)
    _import(service, "invalid-limit.bin", b"data", pin=False)
    service.config["cache"]["garbageCollection"][limit_name] = limit_value

    with pytest.raises(ValueError, match="non-negative integer"):
        service.plan_garbage_collection(max_objects=0)


@pytest.mark.parametrize(
    "limit_name",
    ["maxDeletesPerRun", "maxDeleteBytesPerRun"],
)
def test_zero_gc_limit_disables_planning_and_stale_execution(
    tmp_path: Path,
    limit_name: str,
) -> None:
    service = _service(tmp_path)
    digest = _import(service, "disabled.bin", b"data", pin=False)
    executable_plan = service.plan_garbage_collection(max_objects=0)
    approval = _gc_approval(executable_plan)
    service.config["cache"]["garbageCollection"][limit_name] = 0

    disabled_plan = service.plan_garbage_collection(max_objects=0)
    assert disabled_plan["evictions"] == []
    assert disabled_plan["limits"][limit_name] == 0
    assert disabled_plan["summary"]["disabled"] is True
    with pytest.raises(PermissionError, match="configured limits"):
        service.apply_garbage_collection(
            executable_plan,
            approval=approval,
        )
    assert service._object_path(digest).is_file()


def test_gc_approval_is_plan_bound_and_limits_are_rechecked(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    first = _import(service, "first.bin", b"first", pin=False)
    second = _import(service, "second.bin", b"second", pin=False)
    first_plan = service.plan_garbage_collection(max_objects=0)
    second_plan = service.plan_garbage_collection(max_objects=1)
    approval = _gc_approval(first_plan)

    with pytest.raises(PermissionError, match="scope"):
        service.apply_garbage_collection(
            second_plan,
            approval=approval,
        )

    service.config["cache"]["garbageCollection"]["maxDeletesPerRun"] = 1
    with pytest.raises(PermissionError, match="configured limits"):
        service.apply_garbage_collection(
            first_plan,
            approval=approval,
        )

    assert service._object_path(first).is_file()
    assert service._object_path(second).is_file()


def test_gc_rechecks_access_and_pin_state_inside_transaction(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    digest = _import(service, "race.bin", b"race", pin=False)
    plan = service.plan_garbage_collection(max_objects=0)
    approval = _gc_approval(plan)
    with service._connect(create=True) as database:
        database.execute(
            "UPDATE objects SET accessed_at=? WHERE hash=?",
            ("2026-07-24T12:00:00Z", digest),
        )
        database.commit()

    with pytest.raises(RuntimeError, match="access state"):
        service.apply_garbage_collection(
            plan,
            approval=approval,
        )

    with service._connect(create=True) as database:
        database.execute(
            "UPDATE objects SET accessed_at=?, pinned=1 WHERE hash=?",
            (plan["evictions"][0]["lastAccessedAt"], digest),
        )
        database.commit()
    second_approval = _gc_approval(
        plan,
        approval_id="gcauth_" + "b" * 20,
    )
    with pytest.raises(RuntimeError, match="pinned"):
        service.apply_garbage_collection(
            plan,
            approval=second_approval,
        )
    assert service._object_path(digest).is_file()


def test_import_and_gc_share_object_serialization_and_atomic_recheck(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(tmp_path)
    payload = b"same-object-import-versus-gc"
    digest = _import(service, "seed.bin", payload, pin=False)
    gc_plan = service.plan_garbage_collection(max_objects=0)
    approval = _gc_approval(gc_plan)

    second_source = service.root / "second.bin"
    second_source.write_bytes(payload)
    import_plan = service.plan_import(second_source, pin=True)
    reached_record = threading.Event()
    release_record = threading.Event()
    gc_started = threading.Event()
    original_record = service._record_object

    def paused_record(**kwargs: object) -> None:
        reached_record.set()
        assert release_record.wait(timeout=5)
        original_record(**kwargs)

    monkeypatch.setattr(service, "_record_object", paused_record)

    def run_gc() -> dict[str, object]:
        gc_started.set()
        return service.apply_garbage_collection(
            gc_plan,
            approval=approval,
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        imported = executor.submit(
            service.import_object,
            import_plan,
            approved=True,
        )
        assert reached_record.wait(timeout=5)
        collected = executor.submit(run_gc)
        assert gc_started.wait(timeout=5)
        time.sleep(0.1)
        assert collected.done() is False
        deadline = time.monotonic() + 2
        references = 0
        while time.monotonic() < deadline:
            with p2p_cache_module._OBJECT_MUTATION_LOCKS_GUARD:
                references = sum(
                    entry.references
                    for entry in p2p_cache_module._OBJECT_MUTATION_LOCKS.values()
                )
            if references == 2:
                break
            time.sleep(0.01)
        assert references == 2
        release_record.set()
        receipt = imported.result(timeout=5)
        with pytest.raises(RuntimeError, match="pinned|access state"):
            collected.result(timeout=5)

    assert receipt["objectHash"] == digest
    assert service._object_path(digest).is_file()
    with service._connect(create=False) as database:
        row = database.execute(
            "SELECT pinned FROM objects WHERE hash=?",
            (digest,),
        ).fetchone()
    assert row is not None
    assert bool(row["pinned"]) is True
    assert service._hash_file(service._object_path(digest)) == digest
    assert p2p_cache_module._OBJECT_MUTATION_LOCKS == {}


def test_gc_quarantine_failure_restores_files_and_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(tmp_path)
    first = _import(service, "first.bin", b"first", pin=False)
    second = _import(service, "second.bin", b"second", pin=False)
    plan = service.plan_garbage_collection(max_objects=0)
    approval = _gc_approval(plan)
    real_replace = os.replace
    quarantines = 0

    def fail_second_quarantine(source: object, destination: object) -> None:
        nonlocal quarantines
        if ".gc-quarantine" in Path(destination).parts:
            quarantines += 1
            if quarantines == 2:
                raise OSError("synthetic quarantine failure")
        real_replace(source, destination)

    monkeypatch.setattr(
        "grant_agent.p2p_cache.os.replace",
        fail_second_quarantine,
    )
    with pytest.raises(OSError, match="synthetic"):
        service.apply_garbage_collection(
            plan,
            approval=approval,
        )

    assert service._object_path(first).is_file()
    assert service._object_path(second).is_file()
    assert service.stats()["summary"]["objects"] == 2


def test_gc_rejects_journal_root_reparse_without_traversal(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    digest = _import(service, "journal-root.bin", b"journal-root", pin=False)
    plan = service.plan_garbage_collection(max_objects=0)
    outside = tmp_path / "outside-journals"
    _make_directory_reparse(service.gc_journal_root, outside)
    try:
        with pytest.raises(RuntimeError, match="symlink or reparse"):
            service.apply_garbage_collection(
                plan,
                approval=_gc_approval(plan),
            )
        assert list(outside.iterdir()) == []
        assert service._object_path(digest).is_file()
    finally:
        _remove_directory_reparse(service.gc_journal_root)


def test_gc_rejects_quarantine_ancestor_reparse_before_traversal(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    digest = _import(
        service,
        "quarantine-root.bin",
        b"quarantine-root",
        pin=False,
    )
    plan = service.plan_garbage_collection(max_objects=0)
    outside = tmp_path / "outside-quarantine"
    quarantine_root = service.object_root / ".gc-quarantine"
    _make_directory_reparse(quarantine_root, outside)
    try:
        with pytest.raises(RuntimeError, match="symlink or reparse"):
            service.apply_garbage_collection(
                plan,
                approval=_gc_approval(plan),
            )
        assert list(outside.iterdir()) == []
        assert service._object_path(digest).is_file()
    finally:
        _remove_directory_reparse(quarantine_root)


def test_gc_rejects_quarantine_final_reparse_without_unlinking_target(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    digest = _import(
        service,
        "quarantine-final.bin",
        b"quarantine-final",
        pin=False,
    )
    plan = service.plan_garbage_collection(max_objects=0)
    quarantine_dir = (
        service.object_root
        / ".gc-quarantine"
        / str(plan["planId"])
    )
    outside = tmp_path / "outside-final"
    sentinel = outside / "sentinel.txt"
    outside.mkdir()
    sentinel.write_text("do-not-touch", encoding="utf-8")
    final_path = quarantine_dir / digest
    _make_directory_reparse(final_path, outside)
    try:
        with pytest.raises(RuntimeError, match="symlink or reparse"):
            service.apply_garbage_collection(
                plan,
                approval=_gc_approval(plan),
            )
        assert sentinel.read_text(encoding="utf-8") == "do-not-touch"
        assert service._object_path(digest).is_file()
    finally:
        _remove_directory_reparse(final_path)


def test_gc_recovery_rejects_journal_final_reparse(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    service.gc_journal_root.mkdir(parents=True)
    outside = tmp_path / "outside-journal-final"
    sentinel = outside / "sentinel.txt"
    outside.mkdir()
    sentinel.write_text("do-not-touch", encoding="utf-8")
    journal_link = (
        service.gc_journal_root
        / ("gctxn_" + "a" * 20 + ".json")
    )
    _make_directory_reparse(journal_link, outside)
    try:
        service._recover_gc_transactions()
        assert sentinel.read_text(encoding="utf-8") == "do-not-touch"
        assert os.path.lexists(journal_link)
    finally:
        _remove_directory_reparse(journal_link)


def test_startup_recovery_restores_precommit_quarantine(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(tmp_path)
    digest = _import(service, "precommit.bin", b"precommit", pin=False)
    plan = service.plan_garbage_collection(max_objects=0)
    approval = _gc_approval(
        plan,
        approval_id="gcauth_" + "d" * 20,
    )

    def crash_before_commit(
        *,
        approval: dict[str, object],
        approval_id: str,
    ) -> None:
        raise SystemExit("synthetic precommit crash")

    monkeypatch.setattr(
        P2PCacheService,
        "_consume_gc_approval",
        staticmethod(crash_before_commit),
    )
    with pytest.raises(SystemExit, match="precommit"):
        service.apply_garbage_collection(plan, approval=approval)

    original = service._object_path(digest)
    quarantine = (
        service.object_root
        / ".gc-quarantine"
        / str(plan["planId"])
        / digest
    )
    assert not original.exists()
    assert quarantine.is_file()
    journal_path = next(service.gc_journal_root.glob("gctxn_*.json"))
    journal = json.loads(journal_path.read_text(encoding="utf-8"))
    journal["leaseExpiresAt"] = "2000-01-01T00:00:00Z"
    journal_path.write_text(json.dumps(journal), encoding="utf-8")

    recovered = _service(tmp_path)
    recovered_journal = json.loads(
        journal_path.read_text(encoding="utf-8")
    )

    assert recovered._object_path(digest).is_file()
    assert not quarantine.exists()
    assert recovered_journal["state"] == "recovered_precommit"
    with pytest.raises(PermissionError, match="already used"):
        recovered.apply_garbage_collection(plan, approval=approval)


def test_startup_recovery_cleans_postcommit_quarantine(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(tmp_path)
    digest = _import(service, "postcommit.bin", b"postcommit", pin=False)
    plan = service.plan_garbage_collection(max_objects=0)
    approval = _gc_approval(
        plan,
        approval_id="gcauth_" + "e" * 20,
    )
    real_atomic_write = p2p_cache_module.atomic_write_json

    def crash_after_commit(path: object, payload: object, **kwargs: object) -> Path:
        if (
            isinstance(payload, dict)
            and payload.get("state") == "database_committed"
        ):
            raise SystemExit("synthetic postcommit crash")
        return real_atomic_write(path, payload, **kwargs)

    monkeypatch.setattr(
        p2p_cache_module,
        "atomic_write_json",
        crash_after_commit,
    )
    with pytest.raises(SystemExit, match="postcommit"):
        service.apply_garbage_collection(plan, approval=approval)

    quarantine = (
        service.object_root
        / ".gc-quarantine"
        / str(plan["planId"])
        / digest
    )
    assert quarantine.is_file()
    assert service.stats()["summary"]["objects"] == 0
    journal_path = next(service.gc_journal_root.glob("gctxn_*.json"))
    journal = json.loads(journal_path.read_text(encoding="utf-8"))
    journal["leaseExpiresAt"] = "2000-01-01T00:00:00Z"
    journal_path.write_text(json.dumps(journal), encoding="utf-8")

    recovered = _service(tmp_path)
    recovered_journal = json.loads(
        journal_path.read_text(encoding="utf-8")
    )

    assert recovered.stats()["summary"]["objects"] == 0
    assert not quarantine.exists()
    assert recovered_journal["state"] == "recovered_postcommit"


def test_concurrent_gc_execution_has_only_one_committed_winner(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    digest = _import(service, "single.bin", b"single", pin=False)
    plan = service.plan_garbage_collection(max_objects=0)
    approval = _gc_approval(plan)
    barrier = threading.Barrier(2)

    def execute() -> object:
        barrier.wait()
        try:
            return service.apply_garbage_collection(
                plan,
                approval=approval,
            )
        except (PermissionError, RuntimeError) as exc:
            return exc

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(lambda _: execute(), range(2)))

    receipts = [
        outcome for outcome in outcomes if isinstance(outcome, dict)
    ]
    failures = [
        outcome for outcome in outcomes if isinstance(outcome, Exception)
    ]
    assert len(receipts) == 1
    assert len(failures) == 1
    assert receipts[0]["summary"]["removedFromCacheCount"] == 1
    assert not service._object_path(digest).exists()
    assert service.stats()["summary"]["objects"] == 0


def test_first_use_index_migration_is_serialized(tmp_path: Path) -> None:
    service = _service(tmp_path)
    service.index_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(service.index_path) as database:
        database.execute(
            "CREATE TABLE objects ("
            "hash TEXT PRIMARY KEY, size INTEGER NOT NULL, "
            "mtime_ns INTEGER NOT NULL, kind TEXT NOT NULL, "
            "pinned INTEGER NOT NULL, workspace_path TEXT NOT NULL, "
            "created_at TEXT NOT NULL)"
        )
        database.execute(
            "INSERT INTO objects VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                "a" * 64,
                1,
                1,
                "artifact",
                0,
                "legacy",
                "2026-01-01T00:00:00Z",
            ),
        )
        database.commit()
    workers = 4
    barrier = threading.Barrier(workers)

    def migrate() -> dict[str, object]:
        barrier.wait()
        return service.stats()

    with ThreadPoolExecutor(max_workers=workers) as executor:
        results = list(executor.map(lambda _: migrate(), range(workers)))

    assert all(result["summary"]["objects"] == 1 for result in results)
    with sqlite3.connect(service.index_path) as database:
        columns = {
            row[1] for row in database.execute("PRAGMA table_info(objects)")
        }
        accessed_at = database.execute(
            "SELECT accessed_at FROM objects"
        ).fetchone()[0]
    assert "accessed_at" in columns
    assert accessed_at == "2026-01-01T00:00:00Z"
