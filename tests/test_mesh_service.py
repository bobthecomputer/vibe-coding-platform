from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
)

import grant_agent.sdk as mesh_sdk
from grant_agent.capability_contracts import canonical_hash
from grant_agent.capability_service import CapabilityService
from grant_agent.mesh_service import MeshService
from grant_agent.sdk import (
    advertise_mesh_service,
    evaluate_mesh_acl,
    get_mesh_identity_deployment_readiness,
    get_mesh_identity_snapshot,
    get_mesh_migration_plan,
    get_mesh_service_catalog,
    get_mesh_snapshot,
    plan_mesh_identity_mutation,
    prepare_mesh_device_enrollment,
    probe_mesh_peer,
    request_mesh_key_rotation,
    revoke_mesh_service,
    stage_mesh_device_identity,
)


ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "config" / "capability_packs.json"
_APPROVAL_SIGNERS: dict[str, Ed25519PrivateKey] = {}
_ENROLLMENT_SIGNERS: dict[str, Ed25519PrivateKey] = {}


def _key_id(private_key: Ed25519PrivateKey) -> str:
    raw = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return f"sha256:{hashlib.sha256(raw).hexdigest()}"


@pytest.fixture(autouse=True)
def provision_external_approval_verifier(
    tmp_path: Path,
    monkeypatch,
):
    private_key = Ed25519PrivateKey.generate()
    enrollment_key = Ed25519PrivateKey.generate()
    protected_root = (
        tmp_path.parent / f"{tmp_path.name}-mesh-protected"
    ).resolve()
    protected_root.mkdir(parents=True)
    public_key_path = protected_root / "approval-broker-public.pem"
    public_key_path.write_bytes(
        private_key.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    )
    enrollment_key_path = (
        protected_root / "provider-enrollment-public.pem"
    )
    enrollment_key_path.write_bytes(
        enrollment_key.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    )
    config = json.loads(
        (ROOT / "config" / "neyvia_mesh.json").read_text(
            encoding="utf-8"
        )
    )
    config["approvalVerifier"] = {
        "state": "provisioned-for-test",
        "publicKeyPath": str(public_key_path),
        "protectedStateRoot": str(protected_root),
        "keyId": _key_id(private_key),
    }
    config["providerEnrollmentVerifier"] = {
        "state": "provisioned-for-test",
        "publicKeyPath": str(enrollment_key_path),
        "keyId": _key_id(enrollment_key),
    }
    trusted_config_path = protected_root / "neyvia_mesh.test.json"
    trusted_config_path.write_text(
        json.dumps(config),
        encoding="utf-8",
    )
    monkeypatch.setenv(
        "NEYVIA_MESH_TRUSTED_CONFIG",
        str(trusted_config_path),
    )
    key = str(tmp_path.resolve())
    _APPROVAL_SIGNERS[key] = private_key
    _ENROLLMENT_SIGNERS[key] = enrollment_key
    try:
        yield
    finally:
        _APPROVAL_SIGNERS.pop(key, None)
        _ENROLLMENT_SIGNERS.pop(key, None)


def _approval(
    service: MeshService,
    operation: str,
    *,
    device_ref: str,
    payload: dict[str, object],
) -> dict[str, object]:
    plan_result = service.plan_identity_mutation(
        operation,
        device_ref=device_ref,
        payload=payload,
    )
    receipt: dict[str, object] = {
        "schema": "neyvia.mesh-external-approval/v1",
        "receiptId": f"mesh-approval-{uuid.uuid4().hex[:20]}",
        "decision": "approve",
        "approvedBy": "external-test-broker",
        "approvedAt": datetime.now(UTC).isoformat().replace(
            "+00:00", "Z"
        ),
        "oneTime": True,
        "keyId": service.approval_verifier_key_id,
        "plan": plan_result["plan"],
    }
    signer = _APPROVAL_SIGNERS[str(service.root)]
    signature = signer.sign(service._signed_receipt_bytes(receipt))
    receipt["signature"] = base64.b64encode(signature).decode("ascii")
    return receipt


def _provider_enrollment_receipt(
    service: MeshService,
    *,
    enrollment_ref: str,
    fingerprint: str,
    provider_node_id: str,
) -> dict[str, object]:
    now = datetime.now(UTC)
    receipt: dict[str, object] = {
        "schema": "neyvia.mesh-provider-enrollment-receipt/v1",
        "receiptId": f"mesh-provider-{uuid.uuid4().hex[:20]}",
        "providerId": "tailscale-bridge",
        "providerNodeId": provider_node_id,
        "enrollmentRef": enrollment_ref,
        "keyFingerprintSha256": service._fingerprint_hash(
            fingerprint
        ),
        "enrolledAt": now.isoformat().replace("+00:00", "Z"),
        "expiresAt": (now + timedelta(hours=1)).isoformat().replace(
            "+00:00", "Z"
        ),
        "keyId": service.enrollment_verifier_key_id,
    }
    signer = _ENROLLMENT_SIGNERS[str(service.root)]
    signature = signer.sign(service._signed_receipt_bytes(receipt))
    receipt["signature"] = base64.b64encode(signature).decode("ascii")
    return receipt


def _stage_identity(
    service: MeshService,
    *,
    fingerprint: str = "a" * 64,
    provider_node_id: str = "",
) -> dict[str, object]:
    provider_node_id = (
        provider_node_id or f"nodekey:test-{fingerprint}"
    )
    prepare_payload = {
        "deviceLabel": "Test workstation",
        "platform": "windows",
        "requestedBy": "test-operator",
        "ttlSeconds": 600,
    }
    intent = service.prepare_device_enrollment(
        device_label=str(prepare_payload["deviceLabel"]),
        platform=str(prepare_payload["platform"]),
        requested_by=str(prepare_payload["requestedBy"]),
        ttl_seconds=int(prepare_payload["ttlSeconds"]),
        approval_receipt=_approval(
            service,
            "prepare_enrollment",
            device_ref="",
            payload=prepare_payload,
        ),
    )
    enrollment_ref = str(intent["enrollment"]["enrollmentRef"])
    provider_receipt = _provider_enrollment_receipt(
        service,
        enrollment_ref=enrollment_ref,
        fingerprint=fingerprint,
        provider_node_id=provider_node_id,
    )
    stage_payload = {
        "enrollmentRef": enrollment_ref,
        "publicKeyFingerprint": fingerprint,
        "providerEnrollmentReceiptHash": canonical_hash(
            provider_receipt
        ),
    }
    return service.stage_device_identity(
        str(stage_payload["enrollmentRef"]),
        public_key_fingerprint=fingerprint,
        provider_enrollment_receipt=provider_receipt,
        approval_receipt=_approval(
            service,
            "stage_identity",
            device_ref="",
            payload=stage_payload,
        ),
    )


def test_mesh_snapshot_cache_keeps_provider_polling_off_hot_bootstrap(
    tmp_path: Path,
    monkeypatch,
) -> None:
    service = MeshService(tmp_path)
    calls = 0

    def provider() -> dict[str, object]:
        nonlocal calls
        calls += 1
        return {
            "providerId": "tailscale-bridge",
            "available": True,
            "state": "running",
            "self": None,
            "peers": [],
        }

    monkeypatch.setattr(service, "_tailscale_snapshot", provider)

    first = service.snapshot()
    second = service.snapshot()

    assert calls == 1
    assert first["cache"] == "miss"
    assert second["cache"] == "hit"
    assert service.bootstrap()["detailsDeferred"] is True


def test_tailscale_node_sanitizer_never_returns_transport_keys_or_owner(
    tmp_path: Path,
) -> None:
    service = MeshService(tmp_path)
    row = service._sanitize_tailscale_node(
        {
            "ID": "node-id",
            "PublicKey": "nodekey:must-not-leak",
            "UserID": 123,
            "HostName": "phone",
            "DNSName": "phone.example.ts.net.",
            "OS": "android",
            "TailscaleIPs": ["100.64.0.10"],
            "Online": True,
            "Active": True,
            "CurAddr": "192.168.1.20:41641",
        }
    )

    serialized = json.dumps(row)
    assert row["deviceId"].startswith("mesh-device-")
    assert row["routeState"] == "direct"
    assert "nodekey" not in serialized
    assert "UserID" not in serialized
    assert "PublicKey" not in serialized


def test_mesh_ping_parser_distinguishes_direct_and_relay_paths(
    tmp_path: Path,
) -> None:
    service = MeshService(tmp_path)
    rows = service._parse_ping_output(
        "pong from nas (100.64.0.2) via 192.168.1.2:41641 in 6ms\n"
        "pong from phone (100.64.0.3) via DERP(par) in 38ms"
    )

    assert rows == [
        {
            "peerName": "nas",
            "address": "100.64.0.2",
            "route": "direct",
            "via": "192.168.1.2:41641",
            "latencyMs": 6,
        },
        {
            "peerName": "phone",
            "address": "100.64.0.3",
            "route": "relay",
            "via": "DERP(par)",
            "latencyMs": 38,
        },
    ]


def test_provider_owned_funnel_relays_are_excluded_from_agent_context(
    tmp_path: Path,
) -> None:
    service = MeshService(tmp_path)

    assert service._is_system_tailscale_node(
        {
            "HostName": "funnel-ingress-node",
            "OS": "",
            "DNSName": "",
            "ShareeNode": True,
        }
    ) is True
    assert service._is_system_tailscale_node(
        {
            "HostName": "friend-phone",
            "OS": "android",
            "DNSName": "friend-phone.example.ts.net.",
            "ShareeNode": True,
        }
    ) is False


def test_private_service_advertisement_requires_approval_and_rejects_secrets(
    tmp_path: Path,
    monkeypatch,
) -> None:
    service = MeshService(tmp_path)
    staged = _stage_identity(service)
    device_ref = str(staged["device"]["deviceRef"])
    monkeypatch.setattr(
        service,
        "snapshot",
        lambda **_kwargs: {
            "provider": {
                "self": {
                    "deviceId": device_ref,
                    "online": True,
                    "hostName": "workstation",
                    "dnsName": "workstation.example.ts.net",
                    "addresses": ["100.64.0.1"],
                },
                "peers": [],
            }
        },
    )
    payload = {
        "serviceId": "context.local",
        "deviceId": device_ref,
        "serviceType": "context",
        "endpoint": "https://100.64.0.1:7443",
        "healthPath": "/health",
        "capabilities": ["context.bootstrap", "context.chunk"],
        "advertisedBy": "operator",
    }

    advertise_scope = {
        **payload,
        "authMode": "opaque-handle",
    }
    blocked = service.advertise_service(payload)
    advertised = service.advertise_service(
        payload,
        approval_receipt=_approval(
            service,
            "advertise_service",
            device_ref=device_ref,
            payload=advertise_scope,
        ),
    )
    catalog = service.service_catalog()
    secret_payload = {**payload, "serviceId": "context.secret", "token": "bad"}

    assert blocked["status"] == "approval_required"
    assert advertised["status"] == "advertised"
    assert catalog["summary"]["total"] == 1
    with pytest.raises(ValueError, match="secret-bearing"):
        service.advertise_service(
            secret_payload,
            approval_receipt={},
        )

    revoke_scope = {
        "serviceId": "context.local",
        "revokedBy": "operator",
        "reason": "test complete",
    }
    revoked = service.revoke_service(
        "context.local",
        approval_receipt=_approval(
            service,
            "revoke_service",
            device_ref=device_ref,
            payload=revoke_scope,
        ),
        revoked_by="operator",
        reason="test complete",
    )
    assert revoked["status"] == "revoked"


def test_mesh_sdk_surface_is_complete_and_migration_remains_fail_closed() -> None:
    plan = get_mesh_migration_plan(workspace_root=ROOT)

    assert plan["currentProvider"] == "tailscale-bridge"
    assert plan["targetProvider"] == "netbird"
    assert plan["cutoverAllowed"] is False
    assert plan["action"] == "keep-current-bridge"
    assert callable(get_mesh_snapshot)
    assert callable(probe_mesh_peer)
    assert callable(get_mesh_service_catalog)
    assert callable(advertise_mesh_service)
    assert callable(revoke_mesh_service)
    assert callable(get_mesh_identity_snapshot)
    assert callable(plan_mesh_identity_mutation)
    assert not hasattr(mesh_sdk, "record_mesh_operator_approval")
    assert callable(prepare_mesh_device_enrollment)
    assert callable(stage_mesh_device_identity)
    assert callable(request_mesh_key_rotation)
    assert callable(evaluate_mesh_acl)
    assert callable(get_mesh_identity_deployment_readiness)


def test_mesh_identity_enrollment_and_rotation_are_durable_opaque_and_fail_closed(
    tmp_path: Path,
) -> None:
    service = MeshService(tmp_path)
    blocked = service.prepare_device_enrollment(
        device_label="Test workstation",
        platform="windows",
        requested_by="test-operator",
    )
    staged = _stage_identity(service)
    device_ref = str(staged["device"]["deviceRef"])
    rotation_scope = {
        "deviceRef": device_ref,
        "requestedBy": "test-operator",
        "reason": "routine key hygiene",
        "ttlSeconds": 3600,
    }
    rotation = service.request_key_rotation(
        device_ref,
        requested_by="test-operator",
        reason="routine key hygiene",
        approval_receipt=_approval(
            service,
            "request_key_rotation",
            device_ref=device_ref,
            payload=rotation_scope,
        ),
    )
    rotation_ref = str(rotation["rotation"]["rotationRef"])
    staged_rotation = service.transition_key_rotation(
        rotation_ref,
        transition="stage",
        public_key_fingerprint="b" * 64,
        approval_receipt=_approval(
            service,
            "transition_key_rotation",
            device_ref=device_ref,
            payload={
                "rotationRef": rotation_ref,
                "transition": "stage",
                "publicKeyFingerprint": "b" * 64,
            },
        ),
    )
    activation = service.transition_key_rotation(
        rotation_ref,
        transition="activate",
        approval_receipt=_approval(
            service,
            "transition_key_rotation",
            device_ref=device_ref,
            payload={
                "rotationRef": rotation_ref,
                "transition": "activate",
                "publicKeyFingerprint": "",
            },
        ),
    )
    restored = MeshService(tmp_path).identity_snapshot()
    persisted = service.identity_path.read_text(encoding="utf-8")

    assert blocked["status"] == "approval_required"
    assert staged["ok"] is True
    assert staged["status"] == "verified_identity_staged"
    assert staged["providerActionPerformed"] is False
    assert staged["providerEnrollmentProven"] is True
    assert staged_rotation["status"] == "provider_activation_required"
    assert staged_rotation["providerRotationProven"] is False
    assert activation["status"] == "provider_activation_proof_required"
    assert activation["providerActionPerformed"] is False
    assert restored["summary"]["devices"] == 1
    assert restored["summary"]["pendingRotations"] == 1
    assert "a" * 64 not in persisted
    assert "b" * 64 not in persisted
    assert "routine key hygiene" not in persisted
    assert '"privateKey":' not in persisted
    assert '"privateKeyStored": false' in persisted


def test_rotation_candidate_is_unique_across_current_devices_and_staged_rotations(
    tmp_path: Path,
) -> None:
    service = MeshService(tmp_path)
    first = _stage_identity(service, fingerprint="a" * 64)
    first_ref = str(first["device"]["deviceRef"])
    rotation = service.request_key_rotation(
        first_ref,
        requested_by="test-operator",
        reason="candidate validation",
        approval_receipt=_approval(
            service,
            "request_key_rotation",
            device_ref=first_ref,
            payload={
                "deviceRef": first_ref,
                "requestedBy": "test-operator",
                "reason": "candidate validation",
                "ttlSeconds": 3600,
            },
        ),
    )
    rotation_ref = str(rotation["rotation"]["rotationRef"])

    def stage_candidate(fingerprint: str) -> dict[str, object]:
        return service.transition_key_rotation(
            rotation_ref,
            transition="stage",
            public_key_fingerprint=fingerprint,
            approval_receipt=_approval(
                service,
                "transition_key_rotation",
                device_ref=first_ref,
                payload={
                    "rotationRef": rotation_ref,
                    "transition": "stage",
                    "publicKeyFingerprint": fingerprint,
                },
            ),
        )

    with pytest.raises(ValueError, match="differ from the current"):
        stage_candidate("a" * 64)
    _stage_identity(service, fingerprint="b" * 64)
    with pytest.raises(ValueError, match="another device"):
        stage_candidate("b" * 64)
    assert stage_candidate("d" * 64)["status"] == "provider_activation_required"

    third = _stage_identity(service, fingerprint="c" * 64)
    third_ref = str(third["device"]["deviceRef"])
    third_rotation = service.request_key_rotation(
        third_ref,
        requested_by="test-operator",
        reason="second rotation",
        approval_receipt=_approval(
            service,
            "request_key_rotation",
            device_ref=third_ref,
            payload={
                "deviceRef": third_ref,
                "requestedBy": "test-operator",
                "reason": "second rotation",
                "ttlSeconds": 3600,
            },
        ),
    )
    third_rotation_ref = str(third_rotation["rotation"]["rotationRef"])
    with pytest.raises(ValueError, match="staged elsewhere"):
        service.transition_key_rotation(
            third_rotation_ref,
            transition="stage",
            public_key_fingerprint="d" * 64,
            approval_receipt=_approval(
                service,
                "transition_key_rotation",
                device_ref=third_ref,
                payload={
                    "rotationRef": third_rotation_ref,
                    "transition": "stage",
                    "publicKeyFingerprint": "d" * 64,
                },
            ),
        )


def test_rotation_and_recovery_expire_and_fresh_approved_requests_resume(
    tmp_path: Path,
) -> None:
    service = MeshService(tmp_path)
    rotation_device = _stage_identity(
        service,
        fingerprint="1" * 64,
    )
    recovery_device = _stage_identity(
        service,
        fingerprint="2" * 64,
    )
    rotation_ref_device = str(rotation_device["device"]["deviceRef"])
    recovery_ref_device = str(recovery_device["device"]["deviceRef"])
    rotation = service.request_key_rotation(
        rotation_ref_device,
        requested_by="test-operator",
        reason="bounded rotation",
        ttl_seconds=300,
        approval_receipt=_approval(
            service,
            "request_key_rotation",
            device_ref=rotation_ref_device,
            payload={
                "deviceRef": rotation_ref_device,
                "requestedBy": "test-operator",
                "reason": "bounded rotation",
                "ttlSeconds": 300,
            },
        ),
    )
    recovery = service.request_device_recovery(
        recovery_ref_device,
        requested_by="test-operator",
        reason="bounded recovery",
        ttl_seconds=300,
        approval_receipt=_approval(
            service,
            "request_device_recovery",
            device_ref=recovery_ref_device,
            payload={
                "deviceRef": recovery_ref_device,
                "requestedBy": "test-operator",
                "reason": "bounded recovery",
                "ttlSeconds": 300,
            },
        ),
    )
    state = json.loads(service.identity_path.read_text(encoding="utf-8"))
    state["rotations"][rotation["rotation"]["rotationRef"]][
        "expiresAt"
    ] = "2000-01-01T00:00:00Z"
    state["recoveries"][recovery["recovery"]["recoveryRef"]][
        "expiresAt"
    ] = "2000-01-01T00:00:00Z"
    service.identity_path.write_text(json.dumps(state), encoding="utf-8")

    snapshot = service.identity_snapshot()
    assert snapshot["keyRotations"][0]["state"] == "expired"
    assert snapshot["recoveries"][0]["state"] == "expired"
    recovered_device = next(
        row
        for row in snapshot["devices"]
        if row["deviceRef"] == recovery_ref_device
    )
    assert recovered_device["trustState"] == "quarantined"
    assert recovered_device["localAccessDisabled"] is True

    fresh_rotation = service.request_key_rotation(
        rotation_ref_device,
        requested_by="test-operator",
        reason="fresh rotation",
        ttl_seconds=300,
        approval_receipt=_approval(
            service,
            "request_key_rotation",
            device_ref=rotation_ref_device,
            payload={
                "deviceRef": rotation_ref_device,
                "requestedBy": "test-operator",
                "reason": "fresh rotation",
                "ttlSeconds": 300,
            },
        ),
    )
    fresh_recovery = service.request_device_recovery(
        recovery_ref_device,
        requested_by="test-operator",
        reason="fresh recovery",
        ttl_seconds=300,
        approval_receipt=_approval(
            service,
            "request_device_recovery",
            device_ref=recovery_ref_device,
            payload={
                "deviceRef": recovery_ref_device,
                "requestedBy": "test-operator",
                "reason": "fresh recovery",
                "ttlSeconds": 300,
            },
        ),
    )
    assert fresh_rotation["status"] == "rotation_requested"
    assert fresh_recovery["status"] == "blocked_provider_recovery"


def test_mesh_acl_is_default_deny_and_trust_recovery_revocation_override_allow(
    tmp_path: Path,
) -> None:
    service = MeshService(tmp_path)
    staged = _stage_identity(service)
    device_ref = str(staged["device"]["deviceRef"])

    unmatched = service.evaluate_acl(
        device_ref,
        action="context.read",
        resource="service/context",
    )
    rule = {
        "effect": "allow",
        "subjects": [device_ref],
        "actions": ["context.read"],
        "resources": ["service/context*"],
        "priority": 100,
    }
    service.upsert_acl_rule(
        rule,
        approval_receipt=_approval(
            service,
            "upsert_acl_rule",
            device_ref="*",
            payload={
                "ruleRef": "",
                **rule,
                "enabled": True,
            },
        ),
    )
    untrusted = service.evaluate_acl(
        device_ref,
        action="context.read",
        resource="service/context",
    )
    service.set_device_trust(
        device_ref,
        trust_state="trusted_local",
        changed_by="test-operator",
        approval_receipt=_approval(
            service,
            "set_device_trust",
            device_ref=device_ref,
            payload={
                "deviceRef": device_ref,
                "trustState": "trusted_local",
                "changedBy": "test-operator",
            },
        ),
    )
    trusted = service.evaluate_acl(
        device_ref,
        action="context.read",
        resource="service/context",
    )
    recovery = service.request_device_recovery(
        device_ref,
        requested_by="test-operator",
        reason="suspected loss",
        approval_receipt=_approval(
            service,
            "request_device_recovery",
            device_ref=device_ref,
            payload={
                "deviceRef": device_ref,
                "requestedBy": "test-operator",
                "reason": "suspected loss",
                "ttlSeconds": 3600,
            },
        ),
    )
    quarantined = service.evaluate_acl(
        device_ref,
        action="context.read",
        resource="service/context",
    )
    service.transition_device_recovery(
        recovery["recovery"]["recoveryRef"],
        transition="reset_local_identity",
        approval_receipt=_approval(
            service,
            "transition_device_recovery",
            device_ref=device_ref,
            payload={
                "recoveryRef": recovery["recovery"]["recoveryRef"],
                "transition": "reset_local_identity",
            },
        ),
    )
    reset = service.evaluate_acl(
        device_ref,
        action="context.read",
        resource="service/context",
    )
    reset_device = service.identity_snapshot()["devices"][0]
    blocked_service = {
        "serviceId": "context.reset-blocked",
        "deviceId": device_ref,
        "serviceType": "context",
        "endpoint": "http://127.0.0.1:7443",
        "advertisedBy": "test-operator",
    }
    with pytest.raises(PermissionError, match="disabled"):
        service.advertise_service(
            blocked_service,
            approval_receipt=_approval(
                service,
                "advertise_service",
                device_ref=device_ref,
                payload={
                    **blocked_service,
                    "healthPath": "",
                    "authMode": "opaque-handle",
                    "capabilities": [],
                },
            ),
        )
    revoked = service.revoke_device(
        device_ref,
        revoked_by="test-operator",
        reason="device retired",
        approval_receipt=_approval(
            service,
            "revoke_device",
            device_ref=device_ref,
            payload={
                "deviceRef": device_ref,
                "revokedBy": "test-operator",
                "reason": "device retired",
            },
        ),
    )
    after_revocation = service.evaluate_acl(
        device_ref,
        action="context.read",
        resource="service/context",
    )
    persisted = service.identity_path.read_text(encoding="utf-8")

    assert unmatched["allowed"] is False
    assert unmatched["reason"] == "device_not_locally_trusted"
    assert unmatched["defaultDeny"] is True
    assert untrusted["allowed"] is False
    assert untrusted["reason"] == "device_not_locally_trusted"
    assert trusted["allowed"] is True
    assert trusted["transportPolicyEnforced"] is False
    assert recovery["status"] == "blocked_provider_recovery"
    assert quarantined["allowed"] is False
    assert reset["allowed"] is False
    assert reset_device["recoveryState"] == (
        "provider_reenrollment_required"
    )
    assert reset_device["localAccessDisabled"] is True
    assert revoked["status"] == "provider_revocation_required"
    assert revoked["localAccessDisabled"] is True
    assert after_revocation["allowed"] is False
    assert after_revocation["reason"] == "device_revoked"
    assert "suspected loss" not in persisted
    assert "device retired" not in persisted


def test_two_processes_serialize_and_one_stale_approval_fails(
    tmp_path: Path,
) -> None:
    service = MeshService(tmp_path)
    scopes = [
        {
            "deviceLabel": f"Concurrent device {index}",
            "platform": "windows",
            "requestedBy": "test-operator",
            "ttlSeconds": 600,
        }
        for index in range(2)
    ]
    approvals = [
        _approval(
            service,
            "prepare_enrollment",
            device_ref="",
            payload=scope,
        )
        for scope in scopes
    ]

    start_path = tmp_path / "process-start"
    runner = """
import json
import sys
import time
from pathlib import Path
from grant_agent.mesh_service import MeshService

root = Path(sys.argv[1])
job_path = Path(sys.argv[2])
start_path = Path(sys.argv[3])
output_path = Path(sys.argv[4])
job = json.loads(job_path.read_text(encoding="utf-8"))
deadline = time.monotonic() + 10
while not start_path.exists():
    if time.monotonic() >= deadline:
        raise TimeoutError("process barrier timed out")
    time.sleep(0.01)
try:
    result = MeshService(root).prepare_device_enrollment(
        device_label=job["scope"]["deviceLabel"],
        platform=job["scope"]["platform"],
        requested_by=job["scope"]["requestedBy"],
        ttl_seconds=job["scope"]["ttlSeconds"],
        approval_receipt=job["approval"],
    )
    output = {"status": result["status"], "errorType": ""}
except Exception as exc:
    output = {
        "status": "stale_approval",
        "errorType": type(exc).__name__,
        "message": str(exc),
    }
output_path.write_text(json.dumps(output), encoding="utf-8")
"""
    environment = dict(os.environ)
    environment["PYTHONPATH"] = os.pathsep.join(
        [
            str(ROOT / "src"),
            str(environment.get("PYTHONPATH") or ""),
        ]
    )
    processes: list[subprocess.Popen[str]] = []
    outputs: list[Path] = []
    for index in range(2):
        job_path = tmp_path / f"process-job-{index}.json"
        output_path = tmp_path / f"process-output-{index}.json"
        job_path.write_text(
            json.dumps(
                {
                    "scope": scopes[index],
                    "approval": approvals[index],
                }
            ),
            encoding="utf-8",
        )
        outputs.append(output_path)
        processes.append(
            subprocess.Popen(
                [
                    sys.executable,
                    "-c",
                    runner,
                    str(tmp_path),
                    str(job_path),
                    str(start_path),
                    str(output_path),
                ],
                cwd=str(ROOT),
                env=environment,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                creationflags=int(
                    getattr(subprocess, "CREATE_NO_WINDOW", 0)
                ),
            )
        )
    start_path.write_text("go", encoding="utf-8")
    diagnostics = [
        process.communicate(timeout=20) for process in processes
    ]
    assert all(process.returncode == 0 for process in processes), diagnostics
    results = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in outputs
    ]
    outcomes = sorted(str(row["status"]) for row in results)

    persisted = json.loads(service.identity_path.read_text(encoding="utf-8"))
    assert outcomes == ["intent_prepared", "stale_approval"]
    stale = next(row for row in results if row["status"] == "stale_approval")
    assert stale["errorType"] == "PermissionError"
    assert "baseRevision" in stale["message"]
    assert len(persisted["enrollments"]) == 1
    assert persisted["revision"] == 1
    assert service.approval_ledger_path is not None
    ledger = json.loads(
        service.approval_ledger_path.read_text(encoding="utf-8")
    )
    assert len(ledger["consumed"]) == 1


def test_service_owner_identity_is_canonical_and_revocation_disables_service(
    tmp_path: Path,
    monkeypatch,
) -> None:
    service = MeshService(tmp_path)
    provider_node_id = "nodekey:canonical-owner"
    staged = _stage_identity(
        service,
        provider_node_id=provider_node_id,
    )
    device_ref = str(staged["device"]["deviceRef"])
    assert device_ref == service._canonical_device_ref(
        "tailscale-bridge",
        provider_node_id,
    )
    sanitized = service._sanitize_tailscale_node(
        {
            "ID": provider_node_id,
            "PublicKey": "nodekey:rotating-key-must-not-own-id",
            "HostName": "canonical-owner",
            "Online": True,
        }
    )
    assert sanitized["deviceId"] == device_ref

    service_payload = {
        "serviceId": "context.owner",
        "deviceId": device_ref,
        "serviceType": "context",
        "endpoint": "http://127.0.0.1:7443",
        "advertisedBy": "test-operator",
    }
    advertise_scope = {
        **service_payload,
        "healthPath": "",
        "authMode": "opaque-handle",
        "capabilities": [],
    }
    advertised = service.advertise_service(
        service_payload,
        approval_receipt=_approval(
            service,
            "advertise_service",
            device_ref=device_ref,
            payload=advertise_scope,
        ),
    )
    monkeypatch.setattr(
        service,
        "_tailscale_snapshot",
        lambda: {
            "providerId": "tailscale-bridge",
            "available": True,
            "state": "running",
            "self": None,
            "peers": [sanitized],
            "credentialsExposed": False,
        },
    )
    service._snapshot_cache = None
    assert service.service_catalog()["services"][0]["ownerOnline"] is True
    unknown_ref = "mesh-device-" + ("f" * 20)
    unknown_payload = {**service_payload, "deviceId": unknown_ref}
    with pytest.raises(KeyError, match="Unknown mesh device"):
        service.advertise_service(
            unknown_payload,
            approval_receipt=_approval(
                service,
                "advertise_service",
                device_ref=unknown_ref,
                payload={**advertise_scope, "deviceId": unknown_ref},
            ),
        )
    service.set_device_trust(
        device_ref,
        trust_state="quarantined",
        changed_by="test-operator",
        approval_receipt=_approval(
            service,
            "set_device_trust",
            device_ref=device_ref,
            payload={
                "deviceRef": device_ref,
                "trustState": "quarantined",
                "changedBy": "test-operator",
            },
        ),
    )
    quarantined_payload = {
        **service_payload,
        "serviceId": "context.quarantined",
    }
    with pytest.raises(PermissionError, match="quarantined"):
        service.advertise_service(
            quarantined_payload,
            approval_receipt=_approval(
                service,
                "advertise_service",
                device_ref=device_ref,
                payload={
                    **advertise_scope,
                    "serviceId": "context.quarantined",
                },
            ),
        )

    revoked = service.revoke_device(
        device_ref,
        revoked_by="test-operator",
        reason="owner retired",
        approval_receipt=_approval(
            service,
            "revoke_device",
            device_ref=device_ref,
            payload={
                "deviceRef": device_ref,
                "revokedBy": "test-operator",
                "reason": "owner retired",
            },
        ),
    )
    services = json.loads(service.services_path.read_text(encoding="utf-8"))
    revoked_payload = {
        **service_payload,
        "serviceId": "context.revoked",
    }
    with pytest.raises(PermissionError, match="revoked"):
        service.advertise_service(
            revoked_payload,
            approval_receipt=_approval(
                service,
                "advertise_service",
                device_ref=device_ref,
                payload={
                    **advertise_scope,
                    "serviceId": "context.revoked",
                },
            ),
        )

    assert advertised["status"] == "advertised"
    assert revoked["localAccessDisabled"] is True
    assert services["revision"] == 2
    assert services["services"][0]["enabled"] is False
    assert services["services"][0]["deviceId"] == device_ref


def test_revoked_device_cannot_transition_pending_rotation_or_recovery(
    tmp_path: Path,
) -> None:
    service = MeshService(tmp_path)
    staged = _stage_identity(service)
    device_ref = str(staged["device"]["deviceRef"])
    rotation = service.request_key_rotation(
        device_ref,
        requested_by="test-operator",
        reason="pending rotation",
        approval_receipt=_approval(
            service,
            "request_key_rotation",
            device_ref=device_ref,
            payload={
                "deviceRef": device_ref,
                "requestedBy": "test-operator",
                "reason": "pending rotation",
                "ttlSeconds": 3600,
            },
        ),
    )
    recovery = service.request_device_recovery(
        device_ref,
        requested_by="test-operator",
        reason="pending recovery",
        approval_receipt=_approval(
            service,
            "request_device_recovery",
            device_ref=device_ref,
            payload={
                "deviceRef": device_ref,
                "requestedBy": "test-operator",
                "reason": "pending recovery",
                "ttlSeconds": 3600,
            },
        ),
    )
    with pytest.raises(RuntimeError, match="nonterminal recovery"):
        service.request_device_recovery(
            device_ref,
            requested_by="test-operator",
            reason="duplicate recovery",
            approval_receipt=_approval(
                service,
                "request_device_recovery",
                device_ref=device_ref,
                payload={
                    "deviceRef": device_ref,
                    "requestedBy": "test-operator",
                    "reason": "duplicate recovery",
                    "ttlSeconds": 3600,
                },
            ),
        )
    service.revoke_device(
        device_ref,
        revoked_by="test-operator",
        reason="terminal revocation",
        approval_receipt=_approval(
            service,
            "revoke_device",
            device_ref=device_ref,
            payload={
                "deviceRef": device_ref,
                "revokedBy": "test-operator",
                "reason": "terminal revocation",
            },
        ),
    )
    rotation_ref = str(rotation["rotation"]["rotationRef"])
    recovery_ref = str(recovery["recovery"]["recoveryRef"])

    with pytest.raises(PermissionError, match="Revoked"):
        service.transition_key_rotation(
            rotation_ref,
            transition="cancel",
            approval_receipt=_approval(
                service,
                "transition_key_rotation",
                device_ref=device_ref,
                payload={
                    "rotationRef": rotation_ref,
                    "transition": "cancel",
                    "publicKeyFingerprint": "",
                },
            ),
        )
    with pytest.raises(PermissionError, match="Revoked"):
        service.transition_device_recovery(
            recovery_ref,
            transition="reset_local_identity",
            approval_receipt=_approval(
                service,
                "transition_device_recovery",
                device_ref=device_ref,
                payload={
                    "recoveryRef": recovery_ref,
                    "transition": "reset_local_identity",
                },
            ),
        )

    device = service.identity_snapshot()["devices"][0]
    assert device["state"] == "revoked"
    assert device["trustState"] == "revoked"
    assert device["localAccessDisabled"] is True


def test_forged_stale_and_reused_approval_artifacts_fail_closed(
    tmp_path: Path,
    monkeypatch,
) -> None:
    service = MeshService(tmp_path)
    scope = {
        "deviceLabel": "Bound device",
        "platform": "windows",
        "requestedBy": "test-operator",
        "ttlSeconds": 600,
    }
    approval_receipt = _approval(
        service,
        "prepare_enrollment",
        device_ref="",
        payload=scope,
    )
    disabled_receipt = dict(approval_receipt)
    disabled_receipt["keyId"] = ""
    disabled_receipt["signature"] = base64.b64encode(
        _APPROVAL_SIGNERS[str(service.root)].sign(
            service._signed_receipt_bytes(disabled_receipt)
        )
    ).decode("ascii")
    disabled_root = tmp_path / "default-disabled"
    disabled = MeshService(
        disabled_root,
        config_path=ROOT / "config" / "neyvia_mesh.json",
    )
    with pytest.raises(PermissionError, match="not provisioned"):
        disabled.prepare_device_enrollment(
            device_label="Bound device",
            platform="windows",
            requested_by="test-operator",
            ttl_seconds=600,
            approval_receipt=disabled_receipt,
        )
    attacker_root = tmp_path / "attacker-workspace"
    attacker_config_root = attacker_root / "config"
    attacker_config_root.mkdir(parents=True)
    attacker_config = json.loads(
        (ROOT / "config" / "neyvia_mesh.json").read_text(
            encoding="utf-8"
        )
    )
    attacker_config["approvalVerifier"] = {
        "state": "forged",
        "publicKeyPath": str(service.approval_public_key_path),
        "protectedStateRoot": str(service.protected_state_root),
        "keyId": service.approval_verifier_key_id,
    }
    (attacker_config_root / "neyvia_mesh.json").write_text(
        json.dumps(attacker_config),
        encoding="utf-8",
    )
    monkeypatch.delenv("NEYVIA_MESH_TRUSTED_CONFIG")
    attacker = MeshService(attacker_root)
    assert attacker.verifier_config_authoritative is False
    assert (
        attacker.identity_deployment_readiness()[
            "externalApprovalVerifierProvisioned"
        ]
        is False
    )

    forged_root = service.state_root / "approvals"
    forged_root.mkdir(parents=True)
    (
        forged_root / f"mesh-approval-{'0' * 20}.json"
    ).write_text(
        json.dumps({"decision": "approve"}),
        encoding="utf-8",
    )
    unsigned = dict(approval_receipt)
    unsigned.pop("signature")
    with pytest.raises(PermissionError, match="fields are invalid"):
        service.prepare_device_enrollment(
            device_label="Bound device",
            platform="windows",
            requested_by="test-operator",
            ttl_seconds=600,
            approval_receipt=unsigned,
        )
    tampered = dict(approval_receipt)
    tampered["approvedBy"] = "forged-workspace-operator"
    with pytest.raises(PermissionError, match="verification failed"):
        service.prepare_device_enrollment(
            device_label="Bound device",
            platform="windows",
            requested_by="test-operator",
            ttl_seconds=600,
            approval_receipt=tampered,
        )
    with pytest.raises(PermissionError, match="payloadHash"):
        service.prepare_device_enrollment(
            device_label="Changed device",
            platform="windows",
            requested_by="test-operator",
            ttl_seconds=600,
            approval_receipt=approval_receipt,
        )

    pre_mutation_state = service._read_identity_state()
    result = service.prepare_device_enrollment(
        device_label="Bound device",
        platform="windows",
        requested_by="test-operator",
        ttl_seconds=600,
        approval_receipt=approval_receipt,
    )
    assert result["status"] == "intent_prepared"
    assert service.approval_ledger_path is not None
    assert service.root not in service.approval_ledger_path.parents
    assert service.approval_ledger_path.is_file()
    service.identity_path.write_text(
        json.dumps(pre_mutation_state),
        encoding="utf-8",
    )
    with pytest.raises(PermissionError, match="already consumed"):
        service.prepare_device_enrollment(
            device_label="Bound device",
            platform="windows",
            requested_by="test-operator",
            ttl_seconds=600,
            approval_receipt=approval_receipt,
        )


def test_provider_enrollment_receipt_is_external_signed_and_fail_closed(
    tmp_path: Path,
) -> None:
    service = MeshService(tmp_path)
    prepare_payload = {
        "deviceLabel": "Receipt-bound device",
        "platform": "windows",
        "requestedBy": "test-operator",
        "ttlSeconds": 600,
    }
    intent = service.prepare_device_enrollment(
        device_label="Receipt-bound device",
        platform="windows",
        requested_by="test-operator",
        ttl_seconds=600,
        approval_receipt=_approval(
            service,
            "prepare_enrollment",
            device_ref="",
            payload=prepare_payload,
        ),
    )
    enrollment_ref = str(intent["enrollment"]["enrollmentRef"])
    fingerprint = "d" * 64
    provider_receipt = _provider_enrollment_receipt(
        service,
        enrollment_ref=enrollment_ref,
        fingerprint=fingerprint,
        provider_node_id="nodekey:provider-proof",
    )
    stage_payload = {
        "enrollmentRef": enrollment_ref,
        "publicKeyFingerprint": fingerprint,
        "providerEnrollmentReceiptHash": canonical_hash(
            provider_receipt
        ),
    }
    approval = _approval(
        service,
        "stage_identity",
        device_ref="",
        payload=stage_payload,
    )

    missing = service.stage_device_identity(
        enrollment_ref,
        public_key_fingerprint=fingerprint,
        approval_receipt=approval,
    )
    assert missing["status"] == "provider_enrollment_proof_required"

    unsigned = dict(provider_receipt)
    unsigned.pop("signature")
    with pytest.raises(PermissionError, match="fields are invalid"):
        service.stage_device_identity(
            enrollment_ref,
            public_key_fingerprint=fingerprint,
            provider_enrollment_receipt=unsigned,
            approval_receipt=approval,
        )

    tampered = dict(provider_receipt)
    tampered["providerNodeId"] = "nodekey:forged"
    with pytest.raises(PermissionError, match="verification failed"):
        service.stage_device_identity(
            enrollment_ref,
            public_key_fingerprint=fingerprint,
            provider_enrollment_receipt=tampered,
            approval_receipt=approval,
        )

    staged = service.stage_device_identity(
        enrollment_ref,
        public_key_fingerprint=fingerprint,
        provider_enrollment_receipt=provider_receipt,
        approval_receipt=approval,
    )
    persisted = service.identity_path.read_text(encoding="utf-8")
    assert staged["providerEnrollmentProven"] is True
    assert staged["identityDerivedFromImmutableProviderNodeId"] is True
    assert "nodekey:provider-proof" not in persisted


def test_pending_enrollment_expires_and_acl_deny_wins_at_equal_priority(
    tmp_path: Path,
) -> None:
    service = MeshService(tmp_path)
    staged = _stage_identity(service)
    device_ref = str(staged["device"]["deviceRef"])
    service.set_device_trust(
        device_ref,
        trust_state="trusted_local",
        changed_by="test-operator",
        approval_receipt=_approval(
            service,
            "set_device_trust",
            device_ref=device_ref,
            payload={
                "deviceRef": device_ref,
                "trustState": "trusted_local",
                "changedBy": "test-operator",
            },
        ),
    )
    for effect in ("allow", "deny"):
        rule = {
            "effect": effect,
            "subjects": [device_ref],
            "actions": ["context.read"],
            "resources": ["service/context"],
            "priority": 100,
        }
        service.upsert_acl_rule(
            rule,
            approval_receipt=_approval(
                service,
                "upsert_acl_rule",
                device_ref="*",
                payload={
                    "ruleRef": "",
                    **rule,
                    "enabled": True,
                },
            ),
        )
    decision = service.evaluate_acl(
        device_ref,
        action="context.read",
        resource="service/context",
    )
    assert decision["allowed"] is False
    assert decision["reason"] == "rule_deny"
    assert decision["precedence"] == "highest_priority_then_deny"

    pending_payload = {
        "deviceLabel": "Pending device",
        "platform": "android",
        "requestedBy": "test-operator",
        "ttlSeconds": 600,
    }
    pending = service.prepare_device_enrollment(
        device_label="Pending device",
        platform="android",
        requested_by="test-operator",
        ttl_seconds=600,
        approval_receipt=_approval(
            service,
            "prepare_enrollment",
            device_ref="",
            payload=pending_payload,
        ),
    )
    pending_ref = str(pending["enrollment"]["enrollmentRef"])
    state = json.loads(service.identity_path.read_text(encoding="utf-8"))
    state["enrollments"][pending_ref]["expiresAt"] = (
        "2000-01-01T00:00:00Z"
    )
    service.identity_path.write_text(json.dumps(state), encoding="utf-8")
    snapshot = service.identity_snapshot()
    enrollment_states = {
        row["enrollmentRef"]: row["state"]
        for row in snapshot["enrollments"]
    }
    assert enrollment_states[pending_ref] == "expired"
    assert "provider_enrollment_verified" in enrollment_states.values()
    assert snapshot["devices"][0]["state"] == (
        "provider_enrollment_verified"
    )
    assert snapshot["devices"][0]["localAccessDisabled"] is False


def test_mesh_identity_readiness_lists_real_provider_blockers(
    tmp_path: Path,
) -> None:
    readiness = MeshService(tmp_path).identity_deployment_readiness()

    assert readiness["localLifecycleImplemented"] is True
    assert readiness["localAclEvaluationImplemented"] is True
    assert readiness["externalApprovalVerificationImplemented"] is True
    assert readiness["externalApprovalVerifierProvisioned"] is True
    assert readiness["verifierConfigOutsideWorkspace"] is True
    assert readiness["providerEnrollmentVerifierProvisioned"] is True
    assert readiness["mutationEnabled"] is True
    assert readiness["approvalLedgerOutsideWorkspace"] is True
    assert readiness["crossProcessSerializationImplemented"] is True
    assert readiness["revisionCasImplemented"] is True
    assert readiness["providerIdentityActionsImplemented"] is False
    assert readiness["providerActionsPerformed"] is False
    assert readiness["ready"] is False
    assert {row["gate"] for row in readiness["blockers"]} == {
        "provider-identity-adapter",
        "self-hosted-control-plane",
        "provider-action-receipts",
    }


def test_mesh_identity_tool_contract_is_typed_and_approval_gated(
    tmp_path: Path,
) -> None:
    service = CapabilityService(tmp_path, catalog_path=CATALOG)
    mesh = MeshService(tmp_path)
    scope = {
        "deviceLabel": "Tool device",
        "platform": "windows",
        "requestedBy": "test-operator",
        "ttlSeconds": 900,
    }
    blocked = service.execute_tool_operation(
        {
            "toolId": "tool.neyvia-mesh",
            "operationId": "mesh.prepare-enrollment",
            "arguments": {
                "deviceLabel": "Tool device",
                "platform": "windows",
                "requestedBy": "test-operator",
                "approved": True,
            },
        }
    )
    prepared = service.execute_tool_operation(
        {
            "toolId": "tool.neyvia-mesh",
            "operationId": "mesh.prepare-enrollment",
            "arguments": {
                "deviceLabel": "Tool device",
                "platform": "windows",
                "requestedBy": "test-operator",
                "approvalReceipt": _approval(
                    mesh,
                    "prepare_enrollment",
                    device_ref="",
                    payload=scope,
                ),
            },
        }
    )
    status = service.execute_tool_operation(
        {
            "toolId": "tool.neyvia-mesh",
            "operationId": "mesh.identity-status",
            "arguments": {},
        }
    )

    assert blocked["status"] == "invalid_arguments"
    assert prepared["ok"] is True, prepared
    assert prepared["outputValidation"]["valid"] is True
    assert prepared["result"]["providerActionPerformed"] is False
    assert status["ok"] is True, status
    assert status["result"]["identifiersOpaque"] is True
    assert status["result"]["providerActionsPerformed"] is False


def test_mesh_tool_operations_are_typed_and_write_actions_require_approval(
    tmp_path: Path,
) -> None:
    service = CapabilityService(tmp_path, catalog_path=CATALOG)
    mesh = MeshService(tmp_path)
    staged = _stage_identity(mesh)
    device_ref = str(staged["device"]["deviceRef"])
    service_payload = {
        "serviceId": "context.local",
        "deviceId": device_ref,
        "serviceType": "context",
        "endpoint": "http://127.0.0.1:7443",
        "advertisedBy": "test-operator",
    }

    status = service.execute_tool_operation(
        {
            "toolId": "tool.neyvia-mesh",
            "operationId": "mesh.status",
            "arguments": {},
        }
    )
    blocked = service.execute_tool_operation(
        {
            "toolId": "tool.neyvia-mesh",
            "operationId": "mesh.advertise-service",
            "arguments": {
                "approved": True,
                "service": service_payload,
            },
        }
    )
    advertised = service.execute_tool_operation(
        {
            "toolId": "tool.neyvia-mesh",
            "operationId": "mesh.advertise-service",
            "arguments": {
                "approvalReceipt": _approval(
                    mesh,
                    "advertise_service",
                    device_ref=device_ref,
                    payload={
                        **service_payload,
                        "healthPath": "",
                        "authMode": "opaque-handle",
                        "capabilities": [],
                    },
                ),
                "service": service_payload,
            },
        }
    )

    assert status["ok"] is True, status
    assert status["outputValidation"]["valid"] is True
    assert status["result"]["provider"]["credentialsExposed"] is False
    assert blocked["status"] == "invalid_arguments"
    assert advertised["ok"] is True, advertised
    assert advertised["result"]["status"] == "advertised"


@pytest.mark.skipif(
    shutil.which("tailscale") is None,
    reason="Tailscale bridge is not installed on this worker",
)
def test_live_mesh_snapshot_is_sanitized_and_within_live_budget() -> None:
    result = MeshService(ROOT).snapshot(refresh=True)

    assert result["provider"]["available"] is True
    assert result["durationMs"] < 750
    serialized = json.dumps(result)
    assert "nodekey:" not in serialized
    assert "@gmail.com" not in serialized
