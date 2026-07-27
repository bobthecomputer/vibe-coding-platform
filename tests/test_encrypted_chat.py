from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from grant_agent.encrypted_chat import EncryptedChatService


ROOM_ID = "!private-self-room:mesh.example"
USER_ID = "@owner:mesh.example"
DEVICE_ID = "NEYVIADEVICE"


class FakeMatrixRunner:
    def __init__(
        self,
        *,
        encrypted: bool = True,
        encryption_value: Any | None = None,
    ) -> None:
        self.encrypted = encrypted
        self.encryption_value = encryption_value
        self.calls: list[dict[str, Any]] = []

    def __call__(
        self,
        arguments: list[str],
        stdin: bytes | None,
        timeout: float,
    ) -> subprocess.CompletedProcess[bytes]:
        self.calls.append(
            {
                "arguments": list(arguments),
                "stdin": stdin,
                "timeout": timeout,
            }
        )
        if "--rooms" in arguments:
            state = (
                self.encryption_value
                if self.encryption_value is not None
                else "Encrypted"
                if self.encrypted
                else "NotEncrypted"
            )
            payload: object = [
                {
                    "room_id": ROOM_ID,
                    "room_info": {"encryption_state": state},
                }
            ]
        elif "--listen" in arguments:
            payload = [
                {
                    "event_id": "$history",
                    "room_id": ROOM_ID,
                    "user_id": USER_ID,
                    "device_id": DEVICE_ID,
                    "content": {
                        "body": "A permitted history message",
                        "access_token": "must-not-escape",
                    },
                }
            ]
        else:
            payload = {
                "event_id": "$sent",
                "room_id": ROOM_ID,
                "access_token": "must-not-escape",
                "echoed_body": (
                    stdin.decode("utf-8", errors="replace") if stdin is not None else ""
                ),
            }
        return subprocess.CompletedProcess(
            arguments,
            0,
            json.dumps(payload).encode("utf-8"),
            b"",
        )


def _service(
    tmp_path: Path,
    runner: FakeMatrixRunner,
    *,
    readable: bool = True,
    writable: bool = True,
    attachments: bool = True,
    homeserver_state: str = "active",
) -> EncryptedChatService:
    binary = tmp_path / "matrix-commander-rs.exe"
    binary.write_bytes(b"verified-matrix-commander")
    binary_hash = hashlib.sha256(binary.read_bytes()).hexdigest()
    desktop = tmp_path / "Element.exe"
    desktop.write_bytes(b"verified-element")
    desktop_hash = hashlib.sha256(desktop.read_bytes()).hexdigest()
    secret_root = tmp_path / "matrix-secrets"
    store = secret_root / "store"
    store.mkdir(parents=True, exist_ok=True)
    credentials = secret_root / "credentials.json"
    credentials.write_text(
        json.dumps(
            {
                "homeserver": "https://mesh.example",
                "user_id": USER_ID,
                "access_token": "secret-access-token",
                "device_id": DEVICE_ID,
                "room_id": ROOM_ID,
            }
        ),
        encoding="utf-8",
    )
    config = {
        "schema": "neyvia.encrypted-chat-config/v1",
        "stack": {
            "homeserver": {
                "name": "Synapse",
                "version": "1.157.1",
                "state": homeserver_state,
                "federationDefault": False,
            },
            "sdk": {"name": "Matrix Rust SDK", "version": "0.18.0"},
            "agentTransport": {
                "name": "matrix-commander-rs",
                "version": "0.11.0",
                "installPath": str(binary),
                "executableSha256": binary_hash,
                "state": "verified",
            },
            "desktopClient": {
                "name": "Element Desktop",
                "version": "1.12.24",
                "installPath": str(desktop),
                "executableSha256": desktop_hash,
                "state": "installed-not-started",
            },
            "androidClient": {
                "name": "Element X Android",
                "version": "26.07.0",
                "state": "test",
            },
        },
        "policy": {
            "secretRoot": str(secret_root),
            "accounts": [
                {
                    "accountId": "personal",
                    "label": "Personal mesh",
                    "userId": USER_ID,
                    "deviceId": DEVICE_ID,
                    "homeserver": "https://mesh.example",
                    "credentialsPath": str(credentials),
                    "storePath": str(store),
                    "rooms": [
                        {
                            "roomId": ROOM_ID,
                            "label": "Notes to self",
                            "kind": "self",
                            "agentReadable": readable,
                            "agentWritable": writable,
                            "agentAttachments": attachments,
                        }
                    ],
                }
            ],
            "maxMessageBytes": 65536,
            "maxAttachments": 8,
            "maxAttachmentBytes": 20971520,
            "maxTotalAttachmentBytes": 67108864,
            "maxHistoryEvents": 100,
            "maxSelfChatPayloads": 16,
            "maxSelfChatMetadataBytes": 65536,
            "sessionTtlSeconds": 2592000,
            "minSessionTtlSeconds": 300,
            "maxSessionTtlSeconds": 7776000,
            "commandTimeoutSeconds": 30,
            "requireEncryptedRooms": True,
            "agentAttributionTemplate": "Neyvia · {actor}\n{message}",
            "blockLikelySecrets": True,
            "roomMetadataInCompatibilityProcessArgs": True,
            "federationDefault": False,
        },
    }
    config_path = tmp_path / "chat.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    return EncryptedChatService(
        tmp_path,
        config_path=config_path,
        runner=runner,
    )


def _room_ref(service: EncryptedChatService) -> str:
    return service.account_catalog()["accounts"][0]["rooms"][0]["roomRef"]


def test_catalog_and_compatibility_never_expose_private_identity_or_paths(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path, FakeMatrixRunner())

    snapshot = service.compatibility_snapshot()
    serialized = json.dumps(snapshot)

    assert snapshot["agentTransport"]["hashVerified"] is True
    assert snapshot["desktopClient"]["hashVerified"] is True
    assert snapshot["accounts"]["summary"]["rooms"] == 1
    assert snapshot["accounts"]["accounts"][0]["rooms"][0]["roomRef"].startswith(
        "room-"
    )
    assert ROOM_ID not in serialized
    assert USER_ID not in serialized
    assert DEVICE_ID not in serialized
    assert "secret-access-token" not in serialized
    assert "credentials.json" not in serialized


def test_message_plan_is_hash_bound_attributed_and_secret_aware(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path, FakeMatrixRunner())
    room_ref = _room_ref(service)
    attachment = tmp_path / "link.txt"
    attachment.write_text("https://example.test/resource", encoding="utf-8")

    plan = service.build_message_plan(
        account_id="personal",
        room_ref=room_ref,
        actor="Research agent",
        message="A useful link",
        attachments=[attachment],
        format="markdown",
    )

    assert plan["message"].startswith("Neyvia · Research agent\n")
    assert plan["summary"]["attachments"] == 1
    assert (
        plan["attachments"][0]["sha256"]
        == hashlib.sha256(attachment.read_bytes()).hexdigest()
    )
    assert len(plan["planHash"]) == 64

    with pytest.raises(ValueError, match="vault secret handle"):
        service.build_message_plan(
            account_id="personal",
            room_ref=room_ref,
            actor="Agent",
            message="password = definitely-not-for-chat",
        )


def test_send_uses_stdin_and_persists_no_message_or_token(
    tmp_path: Path,
) -> None:
    runner = FakeMatrixRunner()
    service = _service(tmp_path, runner)
    room_ref = _room_ref(service)
    plan = service.build_message_plan(
        account_id="personal",
        room_ref=room_ref,
        actor="Agent",
        message="Private hello",
    )

    blocked = service.send(plan)
    receipt = service.send(plan, approved=True)

    assert blocked["status"] == "approval_required"
    assert receipt["status"] == "sent"
    assert receipt["encryptedRoomVerified"] is True
    assert len(runner.calls) == 2
    send_call = runner.calls[1]
    assert "--message" in send_call["arguments"]
    assert "Private hello" not in " ".join(send_call["arguments"])
    assert b"Private hello" in send_call["stdin"]
    serialized = json.dumps(receipt)
    assert "Private hello" not in serialized
    assert "must-not-escape" not in serialized
    assert "secret-access-token" not in serialized
    persisted = json.loads(
        next(service.receipt_root.glob("*.json")).read_text(encoding="utf-8")
    )
    assert "Private hello" not in json.dumps(persisted)
    assert persisted["messagePersisted"] is False


def test_changed_attachment_fails_before_transport_send(
    tmp_path: Path,
) -> None:
    runner = FakeMatrixRunner()
    service = _service(tmp_path, runner)
    attachment = tmp_path / "artifact.txt"
    attachment.write_text("first", encoding="utf-8")
    plan = service.build_message_plan(
        account_id="personal",
        room_ref=_room_ref(service),
        actor="Agent",
        attachments=[attachment],
    )
    attachment.write_text("changed", encoding="utf-8")

    with pytest.raises(ValueError, match="changed after preview"):
        service.send(plan, approved=True)

    assert len(runner.calls) == 1
    assert "--rooms" in runner.calls[0]["arguments"]


def test_history_is_room_scoped_and_sanitized(
    tmp_path: Path,
) -> None:
    runner = FakeMatrixRunner()
    service = _service(tmp_path, runner)

    history = service.history(
        account_id="personal",
        room_ref=_room_ref(service),
        limit=500,
    )
    serialized = json.dumps(history)

    assert history["summary"]["limit"] == 100
    assert history["encryptedRoomVerified"] is True
    assert history["events"][0]["content"]["body"] == ("A permitted history message")
    assert ROOM_ID not in serialized
    assert USER_ID not in serialized
    assert DEVICE_ID not in serialized
    assert "must-not-escape" not in serialized
    assert "--listen" in runner.calls[1]["arguments"]


def test_unencrypted_room_fails_closed(
    tmp_path: Path,
) -> None:
    runner = FakeMatrixRunner(encrypted=False)
    service = _service(tmp_path, runner)
    plan = service.build_message_plan(
        account_id="personal",
        room_ref=_room_ref(service),
        actor="Agent",
        message="Must remain encrypted",
    )

    with pytest.raises(RuntimeError, match="encrypted room state"):
        service.send(plan, approved=True)

    assert len(runner.calls) == 1


@pytest.mark.parametrize(
    "encryption_value",
    [False, "Unencrypted", "not_encrypted", "unknown"],
)
def test_ambiguous_or_negative_encryption_values_fail_closed(
    tmp_path: Path,
    encryption_value: object,
) -> None:
    runner = FakeMatrixRunner(encryption_value=encryption_value)
    service = _service(tmp_path, runner)
    plan = service.build_message_plan(
        account_id="personal",
        room_ref=_room_ref(service),
        actor="Agent",
        message="Must remain encrypted",
    )

    with pytest.raises(RuntimeError, match="encrypted room state"):
        service.send(plan, approved=True)


def test_room_permissions_and_workspace_boundary_are_enforced(
    tmp_path: Path,
) -> None:
    service = _service(
        tmp_path,
        FakeMatrixRunner(),
        writable=False,
    )
    room_ref = _room_ref(service)

    with pytest.raises(PermissionError, match="write access"):
        service.build_message_plan(
            account_id="personal",
            room_ref=room_ref,
            actor="Agent",
            message="blocked",
        )

    readable_service = _service(tmp_path, FakeMatrixRunner())
    outside = tmp_path.parent / "outside-chat-test.txt"
    outside.write_text("outside", encoding="utf-8")
    try:
        with pytest.raises(ValueError, match="inside the workspace"):
            readable_service.build_message_plan(
                account_id="personal",
                room_ref=_room_ref(readable_service),
                actor="Agent",
                attachments=[outside],
            )
    finally:
        outside.unlink(missing_ok=True)


def test_enrollment_records_are_durable_opaque_and_honest_when_offline(
    tmp_path: Path,
) -> None:
    service = _service(
        tmp_path,
        FakeMatrixRunner(),
        homeserver_state="nas-deployment-pending",
    )

    result = service.prepare_device_enrollment(
        account_id="personal",
        homeserver="https://mesh.example",
        user_id=USER_ID,
        device_id=DEVICE_ID,
        device_label="Paul's Windows workstation",
        platform="windows",
    )
    serialized = json.dumps(result)

    assert result["ok"] is False
    assert result["status"] == "homeserver_unavailable"
    assert result["serverActionPerformed"] is False
    assert result["enrollment"]["serverEnrollmentProven"] is False
    assert result["session"]["tokenStored"] is False
    assert USER_ID not in serialized
    assert DEVICE_ID not in serialized
    assert "https://mesh.example" not in serialized
    assert "secret-access-token" not in serialized

    restored = EncryptedChatService(
        tmp_path,
        config_path=service.config_path,
        runner=FakeMatrixRunner(),
    ).lifecycle_snapshot(account_id="personal")
    assert restored["summary"] == {
        "enrollments": 1,
        "devices": 1,
        "sessions": 1,
        "activeSessions": 0,
        "expiredSessions": 0,
        "pendingRemovals": 0,
    }
    lifecycle_text = "".join(
        path.read_text(encoding="utf-8")
        for path in service.lifecycle_root.rglob("*")
        if path.is_file()
    )
    assert USER_ID not in lifecycle_text
    assert DEVICE_ID not in lifecycle_text
    assert "https://mesh.example" not in lifecycle_text
    assert "secret-access-token" not in lifecycle_text


def test_active_configuration_still_requires_real_server_enrollment_proof(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path, FakeMatrixRunner())

    result = service.prepare_device_enrollment(
        account_id="personal",
        homeserver="https://mesh.example",
        user_id=USER_ID,
        device_id=DEVICE_ID,
        device_label="Test device",
        platform="windows",
    )

    assert result["ok"] is False
    assert result["status"] == "server_verification_required"
    assert result["serverActionPerformed"] is False
    assert result["enrollment"]["serverEnrollmentProven"] is False


def test_device_removal_is_approval_gated_and_disables_local_use(
    tmp_path: Path,
) -> None:
    runner = FakeMatrixRunner()
    service = _service(tmp_path, runner)
    enrollment = service.prepare_device_enrollment(
        account_id="personal",
        homeserver="https://mesh.example",
        user_id=USER_ID,
        device_id=DEVICE_ID,
        device_label="Disposable test device",
        platform="windows",
    )
    device_ref = enrollment["device"]["deviceRef"]

    blocked = service.request_device_removal(device_ref)
    result = service.request_device_removal(device_ref, approved=True)

    assert blocked["status"] == "approval_required"
    assert result["ok"] is False
    assert result["status"] == "remote_removal_required"
    assert result["localDeviceDisabled"] is True
    assert result["serverRemovalProven"] is False
    with pytest.raises(RuntimeError, match="locally disabled"):
        service.build_message_plan(
            account_id="personal",
            room_ref=_room_ref(service),
            actor="Agent",
            message="must remain disabled",
        )
    assert runner.calls == []
    with pytest.raises(PermissionError, match="approved recovery"):
        service.prepare_device_enrollment(
            account_id="personal",
            homeserver="https://mesh.example",
            user_id=USER_ID,
            device_id=DEVICE_ID,
            device_label="Disposable test device",
            platform="windows",
        )


def test_session_expiration_is_local_and_never_claims_remote_revocation(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path, FakeMatrixRunner())
    enrollment = service.prepare_device_enrollment(
        account_id="personal",
        homeserver="https://mesh.example",
        user_id=USER_ID,
        device_id=DEVICE_ID,
        device_label="Expiring test device",
        platform="windows",
        session_ttl_seconds=300,
    )
    session_ref = enrollment["session"]["sessionRef"]
    session_path = service.session_root / f"{session_ref}.json"
    session = json.loads(session_path.read_text(encoding="utf-8"))
    session["expiresAt"] = "2000-01-01T00:00:00Z"
    session_path.write_text(json.dumps(session), encoding="utf-8")

    result = service.expire_sessions()
    snapshot = service.lifecycle_snapshot(account_id="personal")

    assert result["ok"] is True
    assert result["status"] == "local_sessions_expired"
    assert result["expiredSessionRefs"] == [session_ref]
    assert result["serverActionPerformed"] is False
    assert result["remoteInvalidationProven"] is False
    assert snapshot["summary"]["expiredSessions"] == 1
    assert snapshot["devices"][0]["localDisabled"] is True


def test_recovery_records_only_hash_the_reason_and_never_claim_success(
    tmp_path: Path,
) -> None:
    service = _service(
        tmp_path,
        FakeMatrixRunner(),
        homeserver_state="nas-deployment-pending",
    )

    blocked = service.request_account_recovery(
        account_id="personal",
        reason="Lost the old phone",
    )
    result = service.request_account_recovery(
        account_id="personal",
        reason="Lost the old phone",
        approved=True,
    )
    serialized = json.dumps(result)

    assert blocked["status"] == "approval_required"
    assert result["ok"] is False
    assert result["status"] == "blocked_homeserver_unavailable"
    assert result["serverRecoveryProven"] is False
    assert "Lost the old phone" not in serialized
    persisted = next(service.recovery_root.glob("*.json")).read_text(encoding="utf-8")
    assert "Lost the old phone" not in persisted


def test_typed_self_chat_sends_all_kinds_but_persists_only_opaque_metadata(
    tmp_path: Path,
) -> None:
    runner = FakeMatrixRunner()
    service = _service(tmp_path, runner)
    attachment = tmp_path / "artifact.txt"
    attachment.write_text("attachment body", encoding="utf-8")

    plan = service.build_self_chat_plan(
        account_id="personal",
        actor="Personal assistant",
        payloads=[
            {
                "kind": "link",
                "url": "https://example.test/resource",
                "title": "Reference",
            },
            {"kind": "file", "path": str(attachment), "caption": "Result"},
            {"kind": "clipboard", "text": "copied text"},
            {"kind": "note", "text": "remember this"},
        ],
    )
    receipt = service.send(plan, approved=True)
    metadata_text = json.dumps(plan["selfChat"])
    receipt_text = json.dumps(receipt)

    assert plan["selfChat"]["summary"]["kinds"] == [
        "clipboard",
        "file",
        "link",
        "note",
    ]
    assert plan["summary"]["attachments"] == 1
    assert "https://example.test/resource" not in metadata_text
    assert "copied text" not in metadata_text
    assert "remember this" not in metadata_text
    assert receipt["status"] == "sent"
    assert "https://example.test/resource" not in receipt_text
    assert "copied text" not in receipt_text
    assert "remember this" not in receipt_text
    assert b"https://example.test/resource" in runner.calls[-1]["stdin"]
    persisted = next(service.receipt_root.glob("*.json")).read_text(encoding="utf-8")
    assert "https://example.test/resource" not in persisted
    assert "copied text" not in persisted
    assert "remember this" not in persisted


def test_self_chat_rejects_links_with_likely_credentials(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path, FakeMatrixRunner())

    with pytest.raises(ValueError, match="credential material"):
        service.build_self_chat_plan(
            account_id="personal",
            actor="Agent",
            payloads=[
                {
                    "kind": "link",
                    "url": "https://example.test/file?access_token=private",
                }
            ],
        )
