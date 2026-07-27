from __future__ import annotations

import hashlib
import hmac
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from grant_agent.application_surface import (
    APPLICATION_SURFACE_APPROVAL_SCHEMA,
    APPLICATION_SURFACE_DESKTOP_PROOF_SCHEMA,
    APPLICATION_SURFACE_LIFECYCLE_SCHEMA,
    APPLICATION_SURFACE_SCHEMA_VERSION,
    APPLICATION_SURFACE_WEB_PROOF_SCHEMA,
    EXTERNAL_RECEIPT_ENVELOPE_SCHEMA,
    ApplicationSurfaceService,
    ExternalReceiptAuthority,
    application_surface_schema,
    validate_application_surface_manifest,
)
from grant_agent.capability_service import CapabilityService
from grant_agent.capability_service import CapabilityService
from grant_agent.sdk import build_app_manifest, build_application_surface


ROOT = Path(__file__).resolve().parents[1]
AUTHORITY_KEY = b"test-only-ephemeral-application-surface-key"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def _web_surface(*, lifecycle: dict | None = None) -> dict:
    return build_application_surface(
        surface_id="studio.preview",
        title="Studio Preview",
        description="Workspace-built local web preview.",
        permissions={
            "inspect": ["workspace.read"],
            "launch": [],
            "control": [],
        },
        targets=[
            {
                "target_id": "web.local",
                "kind": "web",
                "platform": "web",
                "build": {"status": "not_required"},
                "launch": {"kind": "url", "url": "http://127.0.0.1:4173"},
                "required_permissions": [],
                "readiness": {
                    "receipt_id": "web-ready",
                    "max_age_seconds": 300,
                },
            }
        ],
        lifecycle=lifecycle
        or {
            "status_file": ".agent_control/app-surface/status.json",
            "stream_id": "web-run",
        },
        observability={
            "log_paths": [".agent_control/app-surface/runtime.log"],
            "proof_paths": [".agent_control/app-surface/preview.png"],
        },
    )


def _app_manifest(surface: dict) -> dict:
    return build_app_manifest(
        app_id="workspace-studio",
        name="Workspace Studio",
        description="A workspace-built app.",
        endpoint="local://workspace-studio",
        tasks=[
            {
                "task_id": "inspect-preview",
                "label": "Inspect preview",
                "description": "Inspect the current app preview.",
            }
        ],
        context_surfaces=[
            {
                "surface_id": "preview-state",
                "label": "Preview state",
                "description": "Current preview state.",
                "access": "read",
            }
        ],
        action_hooks=[
            {
                "hook_id": "plan-open",
                "label": "Plan open",
                "description": "Create an app launch plan.",
                "mutability": "read",
            }
        ],
        application_surface=surface,
    )


def _authority(tmp_path: Path, workspace: Path) -> tuple[Path, ApplicationSurfaceService]:
    ledger = tmp_path / "external-authority"
    ledger.mkdir(parents=True, exist_ok=True)
    return ledger, ApplicationSurfaceService(
        workspace,
        receipt_authority=ExternalReceiptAuthority(ledger, AUTHORITY_KEY),
    )


def _write_receipt(
    ledger: Path,
    *,
    receipt_id: str,
    kind: str,
    payload: dict,
    lifecycle_stream: str = "",
    nonce: str = "test-nonce",
) -> str:
    now = _now()
    envelope = {
        "schema": EXTERNAL_RECEIPT_ENVELOPE_SCHEMA,
        "receiptId": receipt_id,
        "kind": kind,
        "singleUse": True,
        "issuedAt": _iso(now),
        "expiresAt": _iso(now + timedelta(minutes=10)),
        "nonce": nonce,
        "payload": payload,
    }
    material = json.dumps(
        envelope,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    envelope["signature"] = hmac.new(
        AUTHORITY_KEY,
        material,
        hashlib.sha256,
    ).hexdigest()
    content = json.dumps(
        envelope,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    if lifecycle_stream:
        path = ledger / "lifecycle" / lifecycle_stream / f"{receipt_id}.json"
    else:
        path = ledger / "receipts" / f"{receipt_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return hashlib.sha256(content).hexdigest()


def _write_web_receipt(
    ledger: Path,
    *,
    verifier_kind: str = "browser",
    url: str = "http://127.0.0.1:4173",
    nonce: str = "web-nonce",
) -> str:
    return _write_receipt(
        ledger,
        receipt_id="web-ready",
        kind="web_readiness",
        nonce=nonce,
        payload={
            "schema": APPLICATION_SURFACE_WEB_PROOF_SCHEMA,
            "targetId": "web.local",
            "url": url,
            "status": "verified",
            "verifiedAt": _iso(_now()),
            "httpStatus": 200,
            "verifier": {"kind": verifier_kind, "id": "browser:test"},
        },
    )


def _write_approval(ledger: Path, plan: dict, *, receipt_id: str = "approval-web") -> None:
    now = _now()
    _write_receipt(
        ledger,
        receipt_id=receipt_id,
        kind="approval",
        payload={
            "schema": APPLICATION_SURFACE_APPROVAL_SCHEMA,
            "approvalId": receipt_id,
            "status": "approved",
            "planHash": plan["planHash"],
            "manifestHash": plan["manifestHash"],
            "targetId": plan["targetId"],
            "approvedPermissions": plan["target"]["effectivePermissions"],
            "approvedBy": "operator:test",
            "approvedAt": _iso(now),
            "expiresAt": _iso(now + timedelta(minutes=5)),
        },
    )


def test_optional_surface_is_valid_when_not_declared() -> None:
    result = validate_application_surface_manifest({"app_id": "headless-worker"})
    assert result["valid"] is True
    assert result["declared"] is False
    assert result["errors"] == []
    assert result["warnings"] == []


def test_schema_file_and_runtime_schema_accept_the_same_surface() -> None:
    surface = _web_surface()
    persisted = json.loads(
        (ROOT / "config" / "neyvia_application_surface_schema.json").read_text(
            encoding="utf-8"
        )
    )
    Draft202012Validator.check_schema(persisted)
    Draft202012Validator(persisted).validate(surface)
    Draft202012Validator(application_surface_schema()).validate(surface)
    assert surface["schema_version"] == APPLICATION_SURFACE_SCHEMA_VERSION


def test_default_service_keeps_workspace_forgery_unproven(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    forged = workspace / ".agent_control" / "app-surface" / "web-proof.json"
    forged.parent.mkdir(parents=True)
    forged.write_text(
        json.dumps(
            {
                "schema": APPLICATION_SURFACE_WEB_PROOF_SCHEMA,
                "targetId": "web.local",
                "url": "http://127.0.0.1:4173",
                "status": "verified",
                "verifiedAt": _iso(_now()),
                "httpStatus": 200,
            }
        ),
        encoding="utf-8",
    )
    status = ApplicationSurfaceService(workspace).status(_app_manifest(_web_surface()))
    assert status["status"] == "declared"
    assert status["targets"][0]["available"] is False
    assert "external receipt authority is unavailable" in status["targets"][0]["blockers"]


def test_external_web_and_approval_receipts_make_plan_ready(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    ledger, service = _authority(tmp_path, workspace)
    _write_web_receipt(ledger)
    manifest = _app_manifest(_web_surface())

    pending = service.plan_launch(manifest, target_id="web.local")
    assert pending["status"] == "approval_required"
    assert pending["target"]["available"] is True
    _write_approval(ledger, pending)

    ready = service.plan_launch(
        manifest,
        target_id="web.local",
        approval_id="approval-web",
    )
    assert ready["status"] == "ready"
    assert ready["approval"]["valid"] is True
    assert ready["approval"]["singleUse"] is True
    assert ready["approval"]["consumptionRequired"] is True
    assert ready["executionPolicy"]["executes"] is False


def test_capability_service_accepts_only_host_injected_authority(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    config = workspace / "config"
    config.mkdir(parents=True)
    ledger, _ = _authority(tmp_path, workspace)
    _write_web_receipt(ledger)
    (config / "connected_apps.json").write_text(
        json.dumps([_app_manifest(_web_surface())]),
        encoding="utf-8",
    )

    default_catalog = CapabilityService(workspace).application_surface_catalog()
    trusted_catalog = CapabilityService(
        workspace,
        application_surface_receipt_authority=ExternalReceiptAuthority(
            ledger,
            AUTHORITY_KEY,
        ),
    ).application_surface_catalog()

    assert default_catalog["summary"]["launchReadyTargets"] == 0
    assert trusted_catalog["summary"]["launchReadyTargets"] == 1


def test_consumed_or_tampered_approval_fails_closed(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    ledger, service = _authority(tmp_path, workspace)
    _write_web_receipt(ledger)
    manifest = _app_manifest(_web_surface())
    pending = service.plan_launch(manifest, target_id="web.local")
    _write_approval(ledger, pending)
    consumed = ledger / "consumed" / "approval-web.json"
    consumed.parent.mkdir()
    consumed.write_text("{}", encoding="utf-8")
    blocked = service.plan_launch(
        manifest,
        target_id="web.local",
        approval_id="approval-web",
    )
    assert blocked["status"] == "approval_required"
    assert "consumed" in blocked["approval"]["reason"]

    consumed.unlink()
    receipt = ledger / "receipts" / "approval-web.json"
    receipt.write_text(receipt.read_text(encoding="utf-8").replace("operator:test", "operator:evil"))
    tampered = service.plan_launch(
        manifest,
        target_id="web.local",
        approval_id="approval-web",
    )
    assert tampered["status"] == "approval_required"
    assert "signature" in tampered["approval"]["reason"]


def test_web_receipt_requires_trusted_browser_or_health_verifier(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    ledger, service = _authority(tmp_path, workspace)
    _write_web_receipt(ledger, verifier_kind="workspace_script")
    status = service.status(_app_manifest(_web_surface()))
    assert status["targets"][0]["available"] is False
    assert any("trusted verifier" in item for item in status["targets"][0]["blockers"])


def test_plan_hash_binds_external_receipt_hash(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    ledger, service = _authority(tmp_path, workspace)
    _write_web_receipt(ledger, nonce="first")
    manifest = _app_manifest(_web_surface())
    first = service.status(manifest)["targets"][0]
    _write_web_receipt(ledger, nonce="second")
    second = service.status(manifest)["targets"][0]
    assert first["readinessEvidence"]["receiptHash"] != second["readinessEvidence"]["receiptHash"]
    assert first["planHash"] != second["planHash"]


def test_workspace_lifecycle_report_and_live_pid_never_become_trusted(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    report = workspace / ".agent_control" / "app-surface" / "status.json"
    report.parent.mkdir(parents=True)
    report.write_text(
        json.dumps(
            {
                "schema": APPLICATION_SURFACE_LIFECYCLE_SCHEMA,
                "state": "running",
                "pid": os.getpid(),
                "detail": "workspace says running",
            }
        ),
        encoding="utf-8",
    )
    status = ApplicationSurfaceService(workspace).status(_app_manifest(_web_surface()))
    assert status["lifecycle"]["state"] == "declared"
    assert status["lifecycle"]["reportedState"] == "running"
    assert status["lifecycle"]["verified"] is False
    assert status["lifecycle"]["workspaceReportTrusted"] is False


def _write_lifecycle_chain(
    ledger: Path,
    service: ApplicationSurfaceService,
    target: dict,
    manifest_hash: str,
    *,
    break_hash: bool = False,
) -> None:
    process = service._process_identity(os.getpid())
    if not process["verified"]:
        pytest.skip("host process identity API is unavailable")
    previous_hash = ""
    transitions = [
        ("declared", "ready"),
        ("ready", "launching"),
        ("launching", "running"),
    ]
    for sequence, (previous, state) in enumerate(transitions, 1):
        payload = {
            "schema": APPLICATION_SURFACE_LIFECYCLE_SCHEMA,
            "streamId": "web-run",
            "sequence": sequence,
            "previousReceiptHash": (
                "0" * 64 if break_hash and sequence == 2 else previous_hash
            ),
            "previousState": previous,
            "state": state,
            "updatedAt": _iso(_now()),
            "targetId": target["targetId"],
            "manifestHash": manifest_hash,
            "planHash": target["planHash"],
            "artifactSha256": "",
            "runId": "run-1",
            "process": process,
            "listener": {
                "url": target["readinessEvidence"]["url"],
                "readinessReceiptId": target["readinessEvidence"]["receiptId"],
                "readinessReceiptHash": target["readinessEvidence"]["receiptHash"],
                "pid": process["pid"],
                "protocol": "tcp",
                "host": "127.0.0.1",
                "port": 4173,
                "observedAt": _iso(_now()),
            },
        }
        previous_hash = _write_receipt(
            ledger,
            receipt_id=f"{sequence:04d}",
            kind="lifecycle",
            lifecycle_stream="web-run",
            nonce=f"lifecycle-{sequence}",
            payload=payload,
        )


def test_external_lifecycle_chain_binds_process_and_web_listener(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    ledger, service = _authority(tmp_path, workspace)
    _write_web_receipt(ledger)
    manifest = _app_manifest(_web_surface())
    initial = service.status(manifest)
    _write_lifecycle_chain(
        ledger,
        service,
        initial["targets"][0],
        initial["manifestHash"],
    )
    status = service.status(manifest)
    assert status["status"] == "running"
    assert status["lifecycle"]["verified"] is True
    assert status["lifecycle"]["chainLength"] == 3


def test_lifecycle_chain_with_wrong_previous_hash_fails_closed(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    ledger, service = _authority(tmp_path, workspace)
    _write_web_receipt(ledger)
    manifest = _app_manifest(_web_surface())
    initial = service.status(manifest)
    _write_lifecycle_chain(
        ledger,
        service,
        initial["targets"][0],
        initial["manifestHash"],
        break_hash=True,
    )
    status = service.status(manifest)
    assert status["lifecycle"]["verified"] is False
    assert any("previous-receipt" in item for item in status["lifecycle"]["verificationErrors"])


def test_signed_lifecycle_with_non_integer_sequence_fails_closed(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    ledger, service = _authority(tmp_path, workspace)
    _write_web_receipt(ledger)
    manifest = _app_manifest(_web_surface())
    initial = service.status(manifest)
    target = initial["targets"][0]
    _write_receipt(
        ledger,
        receipt_id="malformed-sequence",
        kind="lifecycle",
        lifecycle_stream="web-run",
        payload={
            "schema": APPLICATION_SURFACE_LIFECYCLE_SCHEMA,
            "streamId": "web-run",
            "sequence": "1",
            "previousReceiptHash": "",
            "previousState": "declared",
            "state": "ready",
            "updatedAt": _iso(_now()),
            "targetId": target["targetId"],
            "manifestHash": initial["manifestHash"],
            "planHash": target["planHash"],
            "artifactSha256": "",
            "runId": "run-1",
        },
    )

    status = service.status(manifest)

    assert status["lifecycle"]["verified"] is False
    assert any(
        "sequence must be an integer" in item
        for item in status["lifecycle"]["verificationErrors"]
    )


def _fake_pe(architecture: str = "x86_64") -> bytes:
    content = bytearray(512)
    content[:2] = b"MZ"
    content[0x3C:0x40] = (128).to_bytes(4, "little")
    content[128:132] = b"PE\0\0"
    machine = {"x86_64": 0x8664, "arm64": 0xAA64, "x86": 0x14C}[architecture]
    content[132:134] = machine.to_bytes(2, "little")
    return bytes(content)


def test_desktop_receipt_cannot_fake_platform_signature(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    artifact = workspace / "dist" / "app.exe"
    artifact.parent.mkdir(parents=True)
    content = _fake_pe()
    artifact.write_bytes(content)
    ledger, service = _authority(tmp_path, workspace)
    service.host_platform = "windows"
    service.host_architecture = "x86_64"
    digest = hashlib.sha256(content).hexdigest()
    _write_receipt(
        ledger,
        receipt_id="desktop-build",
        kind="desktop_build",
        payload={
            "schema": APPLICATION_SURFACE_DESKTOP_PROOF_SCHEMA,
            "targetId": "desktop.windows",
            "artifactSha256": digest,
            "sizeBytes": len(content),
            "mediaType": "application/vnd.microsoft.portable-executable",
            "architecture": "x86_64",
            "verifiedAt": _iso(_now()),
            "signature": {
                "status": "verified",
                "artifactSha256": digest,
                "verifiedAt": _iso(_now()),
                "verifier": {"kind": "authenticode", "id": "claimed-only"},
            },
        },
    )
    surface = build_application_surface(
        surface_id="desktop.app",
        title="Desktop App",
        description="Desktop test.",
        permissions={"inspect": [], "launch": [], "control": []},
        targets=[
            {
                "target_id": "desktop.windows",
                "kind": "desktop",
                "platform": "windows",
                "build": {
                    "status": "available",
                    "artifact": "dist/app.exe",
                    "sha256": digest,
                    "size_bytes": len(content),
                    "media_type": "application/vnd.microsoft.portable-executable",
                    "architecture": "x86_64",
                    "evidence": {"receipt_id": "desktop-build"},
                },
                "launch": {"kind": "artifact", "artifact": "dist/app.exe"},
                "required_permissions": [],
            }
        ],
    )
    status = service.status(_app_manifest(surface))
    assert status["targets"][0]["status"] == "present"
    assert status["targets"][0]["artifact"]["signatureVerified"] is False
    assert any(
        "actual trusted platform" in item
        for item in status["targets"][0]["artifact"]["errors"]
    )


def test_observability_drops_partial_tail_and_redacts_boundary_secret(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    log = workspace / ".agent_control" / "app-surface" / "runtime.log"
    log.parent.mkdir(parents=True)
    secret = b"token=sk-ABCDEFGHIJKLMNOPQRSTUVWXYZ1234567890"
    content = bytearray(b"B" * 80000)
    nominal_tail_boundary = len(content) - (64 * 1024)
    secret_start = nominal_tail_boundary - 10
    content[11000] = ord("\n")
    content[secret_start - 1] = ord("\n")
    content[secret_start : secret_start + len(secret)] = secret
    content[secret_start + len(secret)] = ord("\n")
    content[-15:] = b"visible-after\n\n"
    log.write_bytes(content)
    observed = ApplicationSurfaceService(workspace).observe(_app_manifest(_web_surface()))
    row = observed["logs"][0]
    rendered = "\n".join(row["lines"])
    assert row["partialLineDropped"] is True
    assert "[REDACTED]" in rendered
    assert "ABCDEFGHIJKLMNOPQRSTUVWXYZ" not in rendered
    assert not rendered.startswith("B")


def test_observability_never_emits_a_secret_cut_by_tail_start(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    log = workspace / ".agent_control" / "app-surface" / "runtime.log"
    log.parent.mkdir(parents=True)
    split_secret_line = b"token=" + (b"S" * 70000)
    log.write_bytes(split_secret_line + b"\nvisible-after\n")

    observed = ApplicationSurfaceService(workspace).observe(
        _app_manifest(_web_surface())
    )
    row = observed["logs"][0]
    rendered = "\n".join(row["lines"])

    assert row["partialLineDropped"] is True
    assert rendered == "visible-after"
    assert "token=" not in rendered
    assert "S" not in rendered


def test_observability_rejects_symlink_hook(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    outside = tmp_path / "outside.log"
    outside.write_text("secret=outside", encoding="utf-8")
    link = workspace / ".agent_control" / "app-surface" / "runtime.log"
    link.parent.mkdir(parents=True)
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("symlinks are unavailable")
    observed = ApplicationSurfaceService(workspace).observe(_app_manifest(_web_surface()))
    assert observed["logs"][0]["status"] in {"missing", "blocked"}
    assert observed["logs"][0]["lines"] == []


def test_authority_ledger_cannot_be_inside_editable_workspace(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    authority = ExternalReceiptAuthority(workspace / ".authority", AUTHORITY_KEY)
    with pytest.raises(ValueError, match="outside the editable workspace"):
        ApplicationSurfaceService(workspace, receipt_authority=authority)


def test_mobile_available_build_is_rejected() -> None:
    surface = _web_surface()
    target = surface["targets"][0]
    target.update(
        {
            "target_id": "mobile.ios",
            "kind": "desktop",
            "platform": "ios",
            "build": {"status": "available"},
            "launch": {"kind": "artifact", "artifact": "dist/mobile"},
        }
    )
    result = validate_application_surface_manifest(surface)
    assert result["valid"] is False
    assert any("must remain unavailable" in item for item in result["errors"])


def test_catalog_does_not_invent_surfaces(tmp_path: Path) -> None:
    config = tmp_path / "config"
    config.mkdir()
    (config / "connected_apps.json").write_text(
        json.dumps([{"app_id": "headless"}]),
        encoding="utf-8",
    )
    catalog = ApplicationSurfaceService(tmp_path).catalog()
    assert catalog["summary"]["declared"] == 0
    assert catalog["surfaces"] == []


def test_capability_service_accepts_host_provisioned_verifier(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    config = workspace / "config"
    config.mkdir(parents=True)
    ledger = tmp_path / "external-authority"
    ledger.mkdir()
    _write_web_receipt(ledger)
    (config / "connected_apps.json").write_text(
        json.dumps([_app_manifest(_web_surface())]),
        encoding="utf-8",
    )
    service = CapabilityService(
        workspace,
        application_surface_receipt_authority=ExternalReceiptAuthority(
            ledger,
            AUTHORITY_KEY,
        ),
    )
    catalog = service.application_surfaces.catalog()
    assert catalog["summary"]["launchReadyTargets"] == 1
