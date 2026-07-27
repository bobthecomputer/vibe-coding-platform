from __future__ import annotations

import copy
import hashlib
import json
import subprocess
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from grant_agent.secret_broker import (
    SECRET_APPROVAL_SCHEMA,
    SecretBrokerService,
)


SECRET_VALUE = "vault-secret-value-that-must-not-escape"
SESSION_VALUE = "session-key-that-must-not-escape"
ITEM_ID = "internal-vault-item-id"


class FakeBrokerRunner:
    def __init__(
        self,
        *,
        leak: bool = False,
        fail_with_secret: bool = False,
    ) -> None:
        self.leak = leak
        self.fail_with_secret = fail_with_secret
        self.calls: list[dict[str, Any]] = []

    def __call__(
        self,
        arguments: list[str],
        stdin: bytes | None,
        environment: dict[str, str],
        timeout: float,
        working_directory: Path | None,
    ) -> subprocess.CompletedProcess[bytes]:
        call = {
            "arguments": list(arguments),
            "stdin": stdin,
            "environment": dict(environment),
            "timeout": timeout,
            "workingDirectory": working_directory,
        }
        self.calls.append(call)
        if self.fail_with_secret:
            raise RuntimeError(f"provider failed with {SECRET_VALUE}")
        if Path(arguments[0]).name.casefold() == "bw.exe":
            assert environment["BW_SESSION"] == SESSION_VALUE
            assert SESSION_VALUE not in "\0".join(arguments)
            assert ITEM_ID in arguments
            return subprocess.CompletedProcess(
                arguments,
                0,
                (SECRET_VALUE + "\n").encode(),
                b"",
            )
        assert environment["NEYVIA_TEST_SECRET"] == SECRET_VALUE
        assert SECRET_VALUE not in "\0".join(arguments)
        stdout = (
            f"accidental token={SECRET_VALUE}"
            if self.leak
            else "destination authenticated"
        )
        return subprocess.CompletedProcess(
            arguments,
            0,
            stdout.encode(),
            b"",
        )


def _service(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    runner: FakeBrokerRunner,
    *,
    app_data_outside_state: bool = False,
) -> SecretBrokerService:
    client = tmp_path / "bw.exe"
    client.write_bytes(b"verified-bitwarden-cli")
    client_hash = hashlib.sha256(client.read_bytes()).hexdigest()
    target = tmp_path / "destination.exe"
    target.write_bytes(b"verified-destination")
    target_hash = hashlib.sha256(target.read_bytes()).hexdigest()
    state_root = tmp_path / "vault-state"
    app_data = (
        tmp_path.parent / "outside-vault-state"
        if app_data_outside_state
        else state_root / "personal"
    )
    config = {
        "schema": "neyvia.secret-broker-config/v1",
        "stack": {
            "server": {
                "name": "Vaultwarden",
                "version": "1.36.0",
                "state": "active",
            },
            "client": {
                "name": "Bitwarden CLI OSS",
                "version": "2026.7.0",
                "installPath": str(client),
                "executableSha256": client_hash,
                "state": "verified",
                "signature": "valid",
                "malwareScan": "clean",
            },
        },
        "policy": {
            "stateRoot": str(state_root),
            "accounts": [
                {
                    "accountId": "personal",
                    "label": "Personal vault",
                    "serverUrl": "https://vault.mesh.example",
                    "appDataDir": str(app_data),
                    "sessionEnvRef": "env:NEYVIA_BW_SESSION_PERSONAL",
                }
            ],
            "handles": [
                {
                    "accountId": "personal",
                    "itemId": ITEM_ID,
                    "field": "password",
                    "label": "Build registry",
                    "kind": "credential",
                    "allowedDestinations": ["registry-client"],
                    "allowedOperations": ["publish"],
                }
            ],
            "destinations": [
                {
                    "destinationId": "registry-client",
                    "label": "Registry client",
                    "worker": "windows",
                    "operations": ["publish"],
                    "executable": str(target),
                    "executableSha256": target_hash,
                    "argv": ["publish", "--noninteractive"],
                    "injectionMode": "env",
                    "envName": "NEYVIA_TEST_SECRET",
                    "workingDirectory": str(tmp_path),
                    "timeoutSeconds": 20,
                }
            ],
            "defaultTtlSeconds": 60,
            "maxTtlSeconds": 300,
            "commandTimeoutSeconds": 30,
            "allowClipboard": False,
            "allowSecretInArguments": False,
            "oneTimeLeases": True,
        },
    }
    config_path = tmp_path / "broker.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.setenv("NEYVIA_BW_SESSION_PERSONAL", SESSION_VALUE)
    return SecretBrokerService(
        tmp_path,
        config_path=config_path,
        runner=runner,
    )


def _handle_ref(service: SecretBrokerService) -> str:
    return service.catalog()["handles"][0]["handleRef"]


def _plan(service: SecretBrokerService) -> dict[str, Any]:
    return service.plan_use(
        handle_ref=_handle_ref(service),
        destination_id="registry-client",
        operation="publish",
        worker="windows",
        actor="Release agent",
        purpose="Publish the approved signed package",
        device_id="device-workstation-01",
        session_id="session-release-01",
        ttl_seconds=120,
    )


def _approval(scope_hash: str) -> dict[str, Any]:
    return {
        "schema": SECRET_APPROVAL_SCHEMA,
        "approvalId": f"approval_{uuid.uuid4().hex[:20]}",
        "approved": True,
        "approvedBy": "Workspace owner",
        "approvedAt": datetime.now(timezone.utc).isoformat().replace(
            "+00:00",
            "Z",
        ),
        "scopeHash": scope_hash,
    }


def _use(
    service: SecretBrokerService,
    plan: dict[str, Any],
) -> dict[str, Any]:
    return service.use(
        plan,
        approved=True,
        approval=_approval(str(plan["planHash"])),
    )


def test_catalog_and_compatibility_hide_item_session_and_storage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(tmp_path, monkeypatch, FakeBrokerRunner())

    snapshot = service.compatibility_snapshot()
    serialized = json.dumps(snapshot)

    assert snapshot["client"]["hashVerified"] is True
    assert snapshot["catalog"]["summary"] == {
        "accounts": 1,
        "handles": 1,
        "destinations": 1,
        "sessionsAvailable": 1,
    }
    assert snapshot["catalog"]["handles"][0]["handleRef"].startswith(
        "secret-"
    )
    assert ITEM_ID not in serialized
    assert SESSION_VALUE not in serialized
    assert "sessionEnvRef" not in serialized
    assert "appDataDir" not in serialized
    assert "itemIdsExposed" in serialized


def test_unconfigured_vaultwarden_state_is_reported_unavailable(
    tmp_path: Path,
) -> None:
    service = SecretBrokerService(tmp_path)

    snapshot = service.compatibility_snapshot()

    assert snapshot["server"]["state"] == "nas-deployment-pending"
    assert snapshot["deliveryReady"] is False
    assert snapshot["status"] == "unavailable"
    assert snapshot["unavailableReason"]


def test_plan_is_destination_bound_hash_bound_and_secretless(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(tmp_path, monkeypatch, FakeBrokerRunner())

    plan = _plan(service)
    serialized = json.dumps(plan)

    assert plan["oneTime"] is True
    assert plan["deliveryHandle"].startswith("delivery-")
    assert plan["deviceId"] == "device-workstation-01"
    assert plan["sessionId"] == "session-release-01"
    assert plan["summary"]["secretValueVisible"] is False
    assert plan["summary"]["argumentsContainSecret"] is False
    assert SECRET_VALUE not in serialized
    assert ITEM_ID not in serialized
    changed = dict(plan)
    changed["operation"] = "delete"
    with pytest.raises(ValueError, match="hash"):
        _use(service, changed)


def test_plan_rejects_destination_outside_handle_allowlist(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(tmp_path, monkeypatch, FakeBrokerRunner())
    other = copy.deepcopy(service.config["policy"]["destinations"][0])
    other["destinationId"] = "unapproved-client"
    service.config["policy"]["destinations"].append(other)

    with pytest.raises(PermissionError, match="handle allowlist"):
        service.plan_use(
            handle_ref=_handle_ref(service),
            destination_id="unapproved-client",
            operation="publish",
            worker="windows",
            actor="Release agent",
            purpose="Publish the approved signed package",
            device_id="device-workstation-01",
            session_id="session-release-01",
        )


def test_use_requires_approval_injects_only_at_destination_and_prevents_replay(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = FakeBrokerRunner()
    service = _service(tmp_path, monkeypatch, runner)
    plan = _plan(service)

    blocked = service.use(plan)
    boolean_only = service.use(plan, approved=True)
    receipt = _use(service, plan)

    assert blocked["status"] == "approval_required"
    assert boolean_only["status"] == "approval_required"
    assert receipt["ok"] is True
    assert receipt["status"] == "completed"
    assert receipt["secretValuesExposed"] is False
    assert receipt["secretInArguments"] is False
    assert receipt["clipboardUsed"] is False
    assert len(runner.calls) == 2
    assert "BW_SESSION" not in runner.calls[1]["environment"]
    assert runner.calls[1]["environment"]["NEYVIA_TEST_SECRET"] == SECRET_VALUE
    with pytest.raises(PermissionError, match="already consumed"):
        _use(service, plan)


def test_destination_output_containing_secret_fails_closed_and_is_redacted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(
        tmp_path,
        monkeypatch,
        FakeBrokerRunner(leak=True),
    )

    receipt = _use(service, _plan(service))
    persisted = next(service.receipt_root.glob("*.json")).read_text(
        encoding="utf-8"
    )

    assert receipt["ok"] is False
    assert receipt["status"] == "secret_output_policy_violation"
    assert receipt["secretOutputDetected"] is True
    assert receipt["outputReturned"] is False
    assert "stdout" not in receipt
    assert "stderr" not in receipt
    assert SECRET_VALUE not in persisted
    assert SESSION_VALUE not in persisted
    assert ITEM_ID not in persisted


def test_expired_lease_never_calls_vault(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = FakeBrokerRunner()
    service = _service(tmp_path, monkeypatch, runner)
    plan = _plan(service)
    plan["expiresAt"] = (
        datetime.now(timezone.utc) - timedelta(seconds=1)
    ).isoformat().replace("+00:00", "Z")
    plan["planHash"] = service._plan_hash(plan)

    with pytest.raises(TimeoutError, match="expired"):
        _use(service, plan)

    assert runner.calls == []


def test_vault_state_outside_dedicated_root_is_rejected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = FakeBrokerRunner()
    service = _service(
        tmp_path,
        monkeypatch,
        runner,
        app_data_outside_state=True,
    )

    receipt = _use(service, _plan(service))

    assert receipt["status"] == "broker_failed"
    assert receipt["reason"] == "ValueError"
    assert runner.calls == []


def test_audit_is_bounded_and_contains_no_secret_material(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(tmp_path, monkeypatch, FakeBrokerRunner())
    _use(service, _plan(service))

    audit = service.audit(limit=1)
    serialized = json.dumps(audit)

    assert audit["summary"]["events"] == 1
    assert audit["events"][0]["status"] == "completed"
    assert SECRET_VALUE not in serialized
    assert SESSION_VALUE not in serialized
    assert ITEM_ID not in serialized
    assert audit["secretValuesExposed"] is False


def test_approval_is_hash_bound_and_cannot_be_reused_for_another_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = FakeBrokerRunner()
    service = _service(tmp_path, monkeypatch, runner)
    first = _plan(service)
    second = _plan(service)
    wrong_approval = _approval(str(first["planHash"]))

    with pytest.raises(PermissionError, match="scope"):
        service.use(
            second,
            approved=True,
            approval=wrong_approval,
        )

    assert runner.calls == []


def test_concurrent_consume_allows_exactly_one_delivery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = FakeBrokerRunner()
    service = _service(tmp_path, monkeypatch, runner)
    plan = _plan(service)

    def consume() -> dict[str, Any] | BaseException:
        try:
            return _use(service, plan)
        except BaseException as exc:
            return exc

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: consume(), range(8)))

    receipts = [item for item in results if isinstance(item, dict)]
    failures = [item for item in results if isinstance(item, BaseException)]
    assert len(receipts) == 1
    assert receipts[0]["status"] == "completed"
    assert len(failures) == 7
    assert all(isinstance(item, PermissionError) for item in failures)
    assert len(runner.calls) == 2


@pytest.mark.parametrize(
    ("subject_type", "subject_id"),
    [
        ("device", "device-workstation-01"),
        ("session", "session-release-01"),
    ],
)
def test_device_or_session_revocation_blocks_vault_resolution_and_is_audited(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    subject_type: str,
    subject_id: str,
) -> None:
    runner = FakeBrokerRunner()
    service = _service(tmp_path, monkeypatch, runner)
    scope_hash = service.subject_revocation_scope_hash(
        subject_type=subject_type,
        subject_id=subject_id,
        reason_code="device-removed",
    )

    blocked = service.revoke_subject(
        subject_type=subject_type,
        subject_id=subject_id,
        actor="Workspace owner",
        reason_code="device-removed",
    )
    revoked = service.revoke_subject(
        subject_type=subject_type,
        subject_id=subject_id,
        actor="Workspace owner",
        reason_code="device-removed",
        approved=True,
        approval=_approval(scope_hash),
    )

    assert blocked["status"] == "approval_required"
    assert revoked["status"] == "revoked"
    with pytest.raises(PermissionError, match="revoked"):
        _use(service, _plan(service))
    assert runner.calls == []
    status = service.revocation_status(
        device_id="device-workstation-01",
        session_id="session-release-01",
    )
    assert status[f"{subject_type}Revoked"] is True
    serialized = json.dumps(service.audit())
    assert revoked["revocationId"] in serialized
    assert SECRET_VALUE not in serialized
    assert SESSION_VALUE not in serialized
    assert ITEM_ID not in serialized


def test_provider_exception_text_is_not_returned_or_persisted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(
        tmp_path,
        monkeypatch,
        FakeBrokerRunner(fail_with_secret=True),
    )

    receipt = _use(service, _plan(service))
    persisted = next(service.receipt_root.glob("*.json")).read_text(
        encoding="utf-8"
    )

    assert receipt["status"] == "broker_failed"
    assert receipt["reason"] == "RuntimeError"
    assert SECRET_VALUE not in json.dumps(receipt)
    assert SECRET_VALUE not in persisted


def test_model_facing_schema_requires_bound_subject_and_approval_artifact(
    tmp_path: Path,
) -> None:
    lock = json.loads(
        (
            Path(__file__).resolve().parents[1]
            / "config"
            / "tool_suite_lock.json"
        ).read_text(encoding="utf-8")
    )
    tool = next(
        item
        for item in lock["tools"]
        if item["toolId"] == "tool.neyvia-secret-broker"
    )
    operations = {
        item["operationId"]: item for item in tool["operations"]
    }

    plan_input = operations["secret.plan-use"]["inputSchema"]
    assert {"deviceId", "sessionId"} <= set(plan_input["required"])
    use_input = operations["secret.use"]["inputSchema"]
    assert "approval" in use_input["required"]
    assert (
        use_input["properties"]["approval"]["properties"]["schema"]["const"]
        == SECRET_APPROVAL_SCHEMA
    )
    revoke_input = operations["secret.revoke-subject"]["inputSchema"]
    assert {
        "subjectType",
        "subjectId",
        "actor",
        "reasonCode",
        "approved",
        "approval",
    } <= set(revoke_input["required"])
