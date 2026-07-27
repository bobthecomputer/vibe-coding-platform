from __future__ import annotations

import base64
import hashlib
import inspect
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from grant_agent.dependency_inventory import (
    DependencyInventory,
    DependencyInventoryError,
)
from grant_agent.updater_contract import (
    PROGRESS_STATES,
    STATE_TRANSITIONS,
    UpdateProgress,
    UpdaterContract,
    UpdaterContractError,
    artifact_signature_payload,
    delta_signature_payload,
    hash_signed_manifest_payload,
    local_receipt_payload,
    manifest_signature_payload,
)


ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 7, 24, 12, 0, 0, tzinfo=timezone.utc)
RELEASE_KEY_ID = "test-release"
VERIFIER_KEY_ID = "test-local-verifier"
DEVICE_REF = "device:test-workstation"
UPDATE_REQUEST_ID = "update-request-0001"
REQUEST_NONCE = "abcdefghijklmnopqrstuvwxyzABCDEF"
PEER_IDENTITY = "peer:test-cache-01"
PEER_SESSION_ID = "peer-session-0001"
PEER_POLICY_SHA256 = (
    "2a9794b3143745d72086aab63df6c3ae5579d039c944ada5bc83138d8ddf1ceb"
)
TEST_INVENTORY_SHA256 = ""


def _write_resolved_dependency_checkout(root: Path) -> str:
    def write(relative: str, value: str) -> None:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding="utf-8")

    policy = json.loads(
        (ROOT / "config" / "neyvia_dependency_inventory_policy.json").read_text(
            encoding="utf-8"
        )
    )
    write(
        "config/neyvia_dependency_inventory_policy.json",
        json.dumps(policy, sort_keys=True),
    )
    write(
        "config/neyvia_install_profiles.json",
        json.dumps(
            {
                "schema": "neyvia.install-profiles/v1",
                "packages": [
                    {
                        "packageId": "core.test",
                        "name": "Test core",
                        "tier": "core",
                        "license": "MIT",
                        "dependsOn": [],
                    }
                ],
                "profiles": [],
            },
            sort_keys=True,
        ),
    )
    write("config/tool_suite_lock.json", '{"schema":"test","tools":[]}')
    write(
        "package.json",
        '{"name":"test-web","version":"1.0.0","license":"MIT"}',
    )
    write(
        "package-lock.json",
        '{"name":"test-web","version":"1.0.0","lockfileVersion":3,'
        '"packages":{"":{"name":"test-web","version":"1.0.0"}}}',
    )
    write(
        "pyproject.toml",
        '[project]\nname="test-agent"\nversion="1.0.0"\n'
        'license={text="MIT"}\ndependencies=[]\n',
    )
    write(
        "uv.lock",
        'version=1\nrevision=1\nrequires-python=">=3.11"\n'
        '[[package]]\nname="test-agent"\nversion="1.0.0"\n'
        'source={editable="."}\n',
    )
    write(
        "src-tauri/Cargo.toml",
        '[package]\nname="test-desktop"\nversion="1.0.0"\n'
        'license="MIT"\nedition="2021"\n',
    )
    write(
        "src-tauri/Cargo.lock",
        'version = 3\n\n[[package]]\nname = "test-desktop"\n'
        'version = "1.0.0"\n',
    )
    write(
        "tools/neyvia-iroh-cache/Cargo.toml",
        '[package]\nname="test-cache"\nversion="1.0.0"\n'
        'license="MIT OR Apache-2.0"\nedition="2021"\n',
    )
    write(
        "tools/neyvia-iroh-cache/Cargo.lock",
        'version = 4\n\n[[package]]\nname = "test-cache"\n'
        'version = "1.0.0"\n',
    )
    write(
        "config/neyvia_dependency_license_evidence.json",
        json.dumps(
            {
                "schema": "neyvia.dependency-license-evidence/v1",
                "offlineInventoryInput": True,
                "target": "windows-x86_64-msvc-python312",
                "workspaceOverrides": [
                    {
                        "id": "npm:workspace",
                        "license": "MIT",
                        "evidence": ["test fixture"],
                    }
                ],
                "cargo": [
                    {
                        "component": "desktop-rust",
                        "target": "x86_64-pc-windows-msvc",
                        "lockSha256": hashlib.sha256(
                            (root / "src-tauri/Cargo.lock").read_bytes()
                        ).hexdigest(),
                        "metadataCaptureSha256": "1" * 64,
                        "packages": [
                            {
                                "name": "test-desktop",
                                "version": "1.0.0",
                                "source": "",
                                "checksum": None,
                                "license": "MIT",
                            }
                        ],
                    },
                    {
                        "component": "iroh-cache-rust",
                        "target": "x86_64-pc-windows-msvc",
                        "lockSha256": hashlib.sha256(
                            (
                                root
                                / "tools/neyvia-iroh-cache/Cargo.lock"
                            ).read_bytes()
                        ).hexdigest(),
                        "metadataCaptureSha256": "2" * 64,
                        "packages": [
                            {
                                "name": "test-cache",
                                "version": "1.0.0",
                                "source": "",
                                "checksum": None,
                                "license": "MIT OR Apache-2.0",
                            }
                        ],
                    },
                ],
                "python": {
                    "target": "cpython-3.12-windows-x86_64",
                    "uvLockSha256": hashlib.sha256(
                        (root / "uv.lock").read_bytes()
                    ).hexdigest(),
                    "requirementsCaptureSha256": "3" * 64,
                    "packages": [],
                },
            },
            sort_keys=True,
        ),
    )
    inventory = DependencyInventory(root)
    output = inventory.write(".agent_control/dependency_inventory.json")
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["summary"]["updaterPreflightEligible"] is True
    return str(payload["inventorySha256"])


def _public_record(
    private_key: Ed25519PrivateKey,
    *,
    key_id: str,
    identity: str,
    allowed_kinds: list[str] | None = None,
) -> tuple[dict, str]:
    raw = private_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    fingerprint = hashlib.sha256(raw).hexdigest()
    record = {
        "keyId": key_id,
        "identity": identity,
        "provisioned": True,
        "publicKeyBase64": base64.b64encode(raw).decode("ascii"),
        "fingerprintSha256": fingerprint,
    }
    if allowed_kinds is not None:
        record["allowedKinds"] = allowed_kinds
    return record, fingerprint


@pytest.fixture
def signed_contract(tmp_path: Path):
    global TEST_INVENTORY_SHA256
    TEST_INVENTORY_SHA256 = _write_resolved_dependency_checkout(tmp_path)
    release_private = Ed25519PrivateKey.generate()
    verifier_private = Ed25519PrivateKey.generate()
    release_record, release_fingerprint = _public_record(
        release_private,
        key_id=RELEASE_KEY_ID,
        identity="Test offline release authority",
    )
    verifier_record, verifier_fingerprint = _public_record(
        verifier_private,
        key_id=VERIFIER_KEY_ID,
        identity="Test supervised local verifier",
        allowed_kinds=[
            "artifact-content",
            "channel-opt-in",
            "gate:compatibility",
            "gate:license",
            "gate:malware",
            "gate:performance",
            "delta-content",
            "peer-content",
        ],
    )
    config = json.loads(
        (ROOT / "config" / "neyvia_updater.json").read_text(encoding="utf-8")
    )
    config["signing"]["trustedKeys"] = {RELEASE_KEY_ID: release_record}
    config["localEvidence"]["trustedVerifiers"] = {
        VERIFIER_KEY_ID: verifier_record
    }
    config_path = tmp_path / "updater.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    return (
        UpdaterContract(
            tmp_path,
            config_path=config_path,
            _clock=lambda: NOW,
        ),
        release_private,
        release_fingerprint,
        verifier_private,
        verifier_fingerprint,
    )


def _detached_signature(
    private_key: Ed25519PrivateKey,
    payload: dict,
    *,
    key_id: str,
    fingerprint: str,
) -> dict:
    canonical = (
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        + "\n"
    ).encode()
    return {
        "scheme": "ed25519-detached",
        "keyId": key_id,
        "keyFingerprintSha256": fingerprint,
        "value": base64.b64encode(private_key.sign(canonical)).decode("ascii"),
    }


def _resign_manifest(
    manifest: dict,
    release_private: Ed25519PrivateKey,
    release_fingerprint: str,
) -> dict:
    manifest["artifact"]["signature"] = _detached_signature(
        release_private,
        artifact_signature_payload(manifest),
        key_id=RELEASE_KEY_ID,
        fingerprint=release_fingerprint,
    )
    if isinstance(manifest.get("delta"), dict):
        manifest["delta"]["signature"] = _detached_signature(
            release_private,
            delta_signature_payload(manifest),
            key_id=RELEASE_KEY_ID,
            fingerprint=release_fingerprint,
        )
    manifest["signature"] = _detached_signature(
        release_private,
        manifest_signature_payload(manifest),
        key_id=RELEASE_KEY_ID,
        fingerprint=release_fingerprint,
    )
    return manifest


def _manifest(
    release_private: Ed25519PrivateKey,
    release_fingerprint: str,
) -> dict:
    manifest = {
        "schema": "neyvia.update-manifest/v1",
        "channel": "stable",
        "version": "1.2.0",
        "dependencyInventorySha256": TEST_INVENTORY_SHA256,
        "compatibility": {
            "platforms": ["windows"],
            "architectures": ["x86_64"],
            "fromVersions": ">=1.0.0 <1.2.0",
        },
        "artifact": {
            "name": "neyvia-1.2.0-x86_64.exe",
            "bytes": 1000,
            "sha256": "a" * 64,
            "reproducibleBuildId": "neyvia-v1.2.0-windows-x86_64-build-7",
        },
        "delta": {
            "name": "neyvia-1.1.0-1.2.0.patch",
            "fromVersion": "1.1.0",
            "fromArtifactSha256": "1" * 64,
            "bytes": 400,
            "sha256": "b" * 64,
        },
    }
    return _resign_manifest(manifest, release_private, release_fingerprint)


def _signed_receipt(
    verifier_private: Ed25519PrivateKey,
    verifier_fingerprint: str,
    *,
    kind: str,
    subject: dict,
    issued_at: datetime = NOW,
) -> dict:
    receipt = {
        "schema": "neyvia.local-verification-receipt/v1",
        "kind": kind,
        "verifier": {
            "identity": "Test supervised local verifier",
            "keyId": VERIFIER_KEY_ID,
            "keyFingerprintSha256": verifier_fingerprint,
        },
        "issuedAt": issued_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "expiresAt": (issued_at + timedelta(minutes=5)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
        "subject": subject,
        "result": "passed",
    }
    payload = local_receipt_payload(receipt)
    canonical = (
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        + "\n"
    ).encode()
    receipt["receiptSha256"] = hashlib.sha256(canonical).hexdigest()
    receipt["proof"] = {
        "scheme": "ed25519-detached",
        "keyId": VERIFIER_KEY_ID,
        "value": base64.b64encode(verifier_private.sign(canonical)).decode("ascii"),
    }
    return receipt


def _evidence(
    manifest: dict,
    verifier_private: Ed25519PrivateKey,
    verifier_fingerprint: str,
    *,
    current_version: str = "1.1.0",
    platform: str = "windows",
    architecture: str = "x86_64",
    channel: str = "stable",
    include_delta: bool = True,
    include_peer: bool = True,
    issued_at: datetime = NOW,
    device_ref: str = DEVICE_REF,
    update_request_id: str = UPDATE_REQUEST_ID,
    request_nonce: str = REQUEST_NONCE,
) -> dict:
    common = {
        "manifestSha256": hash_signed_manifest_payload(manifest),
        "dependencyInventorySha256": manifest["dependencyInventorySha256"],
        "artifactSha256": manifest["artifact"]["sha256"],
        "platform": platform,
        "architecture": architecture,
        "currentVersion": current_version,
        "targetVersion": manifest["version"],
        "channel": channel,
        "channelOptIn": channel != "stable",
        "deviceRef": device_ref,
        "updateRequestId": update_request_id,
        "requestNonce": request_nonce,
    }
    artifact = manifest["artifact"]
    evidence = {
        "artifactReceipt": _signed_receipt(
            verifier_private,
            verifier_fingerprint,
            kind="artifact-content",
            subject={
                **common,
                "name": artifact["name"],
                "bytes": artifact["bytes"],
                "reproducibleBuildId": artifact["reproducibleBuildId"],
            },
            issued_at=issued_at,
        ),
        "gates": {
            gate: _signed_receipt(
                verifier_private,
                verifier_fingerprint,
                kind=f"gate:{gate}",
                subject={**common, "gate": gate},
                issued_at=issued_at,
            )
            for gate in ("compatibility", "license", "malware", "performance")
        },
    }
    if channel != "stable":
        evidence["optInReceipt"] = _signed_receipt(
            verifier_private,
            verifier_fingerprint,
            kind="channel-opt-in",
            subject=common,
            issued_at=issued_at,
        )
    delta_eligible = (
        include_delta
        and isinstance(manifest.get("delta"), dict)
        and manifest["delta"]["fromVersion"] == current_version
    )
    if delta_eligible:
        delta = manifest["delta"]
        evidence["deltaReceipt"] = _signed_receipt(
            verifier_private,
            verifier_fingerprint,
            kind="delta-content",
            subject={
                **common,
                "baseArtifactSha256": delta["fromArtifactSha256"],
                "deltaSha256": delta["sha256"],
                "finalArtifactSha256": artifact["sha256"],
            },
            issued_at=issued_at,
        )
    if include_peer:
        selected_hash = manifest["delta"]["sha256"] if delta_eligible else artifact["sha256"]
        evidence["peerReceipt"] = _signed_receipt(
            verifier_private,
            verifier_fingerprint,
            kind="peer-content",
            subject={
                **common,
                "contentSha256": selected_hash,
                "peerIdentity": PEER_IDENTITY,
                "allowlistPolicySha256": PEER_POLICY_SHA256,
                "sessionIdentity": PEER_SESSION_ID,
                "transportIdentity": "neyvia-private-peer-v1",
            },
            issued_at=issued_at,
        )
    return evidence


def _assess(updater: UpdaterContract, manifest: dict, evidence: dict, **overrides):
    arguments = {
        "current_version": "1.1.0",
        "platform": "windows",
        "architecture": "x86_64",
        "requested_channel": "stable",
        "device_ref": DEVICE_REF,
        "update_request_id": UPDATE_REQUEST_ID,
        "request_nonce": REQUEST_NONCE,
        "peer_identity": PEER_IDENTITY,
        "peer_session_id": PEER_SESSION_ID,
    }
    arguments.update(overrides)
    return updater.assess_candidate(manifest, evidence, **arguments)


def test_tauri_updater_is_signed_and_points_to_github_releases() -> None:
    config = json.loads(
        (ROOT / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8")
    )
    updater = config["plugins"]["updater"]
    assert config["bundle"]["createUpdaterArtifacts"] is True
    assert updater["pubkey"].startswith("dW50cnVzdGVkIGNvbW1lbnQ6")
    assert updater["endpoints"] == [
        "https://github.com/bobthecomputer/neyvia/"
        "releases/latest/download/latest.json"
    ]
    serialized = json.dumps(config)
    assert "PRIVATE_KEY" not in serialized
    assert "SIGNING_PRIVATE" not in serialized


def test_desktop_capability_grants_only_required_update_operations() -> None:
    capability = json.loads(
        (ROOT / "src-tauri" / "capabilities" / "desktop.json").read_text(
            encoding="utf-8"
        )
    )
    assert capability["platforms"] == ["macOS", "windows", "linux"]
    assert set(capability["permissions"]) == {
        "updater:default",
        "process:default",
    }


def test_release_workflow_requires_signing_secrets_and_updater_json() -> None:
    workflow = (
        ROOT / ".github" / "workflows" / "publish-desktop-release.yml"
    ).read_text(encoding="utf-8")
    assert "TAURI_SIGNING_PRIVATE_KEY" in workflow
    assert "TAURI_SIGNING_PRIVATE_KEY_PASSWORD" in workflow
    assert "uploadUpdaterJson: true" in workflow
    assert "releaseDraft: true" in workflow
    assert "--require-updater-eligible" in workflow
    assert "scripts/generate_dependency_inventory.py" in workflow
    assert "dependency-inventory-proof.json" in workflow
    assert "actions/upload-artifact@v4" in workflow
    assert workflow.index("--require-updater-eligible") < workflow.index(
        "tauri-apps/tauri-action@v1"
    )


def test_settings_surface_has_large_real_update_action() -> None:
    panel = (
        ROOT / "web" / "src" / "fluxio" / "NeyviaUpdatePanel.jsx"
    ).read_text(encoding="utf-8")
    settings = (
        ROOT / "web" / "src" / "fluxio" / "FluxioReferenceShell.jsx"
    ).read_text(encoding="utf-8")
    assert "downloadAndInstall" in panel
    assert "Download and install Neyvia" in panel
    assert 'phase: "restart-required"' in panel
    assert "Restart Neyvia when ready" in panel
    install_handler = panel[
        panel.index("const downloadAndInstall") : panel.index("const restartApp")
    ]
    restart_handler = panel[
        panel.index("const restartApp") : panel.index("const busy")
    ]
    assert "relaunch()" not in install_handler
    assert "await relaunch()" in restart_handler
    assert 'aria-label="Signed update download progress"' in panel
    assert "embedded signing" in panel
    assert "Signed desktop" in settings
    assert "!nativeDesktop" in settings


def test_policy_declares_bounded_channels_and_offline_discovery_contract() -> None:
    updater = UpdaterContract(ROOT)
    assert tuple(updater.config["channels"]) == ("stable", "beta", "development")
    assert updater.channel("stable")["prereleaseAllowed"] is False
    assert updater.channel("beta")["operatorOptIn"] is True
    plan = updater.discovery_plan("stable")
    assert plan["networkExecution"] == "external-supervised-adapter"
    assert plan["limits"]["maxCandidates"] == 1
    assert "detached-signature-before-candidate-use" in plan["requirements"]
    assert "canonical-dependency-inventory-digest" in plan["requirements"]
    assert updater.config["dependencyInventory"] == {
        "path": ".agent_control/dependency_inventory.json",
        "required": True,
        "rebuildAndCompare": True,
        "failOnCriticalUnresolved": True,
    }
    assert not hasattr(updater, "download")
    assert not hasattr(updater, "fetch")
    assert updater.config["signing"]["acceptanceState"].startswith(
        "unproven-until"
    )
    assert all(
        key["provisioned"] is False
        for key in updater.config["signing"]["trustedKeys"].values()
    )
    assert all(
        key["provisioned"] is False
        for key in updater.config["localEvidence"]["trustedVerifiers"].values()
    )


def test_real_signatures_and_bound_receipts_admit_candidate(signed_contract) -> None:
    updater, release_key, release_fp, verifier_key, verifier_fp = signed_contract
    manifest = _manifest(release_key, release_fp)
    evidence = _evidence(manifest, verifier_key, verifier_fp)
    plan = _assess(updater, manifest, evidence)
    assert plan["accepted"] is True
    assert plan["cryptographicAcceptance"] == "proven-locally"
    assert (
        plan["dependencyInventorySha256"]
        == manifest["dependencyInventorySha256"]
    )
    assert plan["delivery"]["mode"] == "delta"
    assert plan["delivery"]["transport"] == "private-peer-cache"
    assert plan["delivery"]["verifyFinalArtifactSha256"] == "a" * 64
    assert set(plan["gates"]) == {
        "compatibility",
        "license",
        "malware",
        "performance",
    }
    assert plan["requestNonceSha256"] == hashlib.sha256(
        REQUEST_NONCE.encode()
    ).hexdigest()
    assert plan["createdAt"] == "2026-07-24T12:00:00Z"
    assert plan["validUntil"] == "2026-07-24T12:05:00Z"
    assert len(plan["receiptSetSha256"]) == 64
    assert plan["execution"] == {
        "executable": False,
        "state": "preflight-only",
        "requiresFreshInventoryRecheck": True,
        "requiresFreshArtifactVerification": True,
        "reason": (
            "Execution must rerun preflight against the request nonce, "
            "receipt set, artifact, and current dependency inputs."
        ),
    }
    assert REQUEST_NONCE not in json.dumps(plan)


def test_manifest_must_bind_exact_canonical_dependency_inventory(
    signed_contract,
) -> None:
    updater, release_key, release_fp, verifier_key, verifier_fp = signed_contract
    manifest = _manifest(release_key, release_fp)
    manifest["dependencyInventorySha256"] = "0" * 64
    _resign_manifest(manifest, release_key, release_fp)
    evidence = _evidence(manifest, verifier_key, verifier_fp)
    with pytest.raises(UpdaterContractError, match="inventory digest does not match"):
        _assess(updater, manifest, evidence)


def test_changed_dependency_input_fails_closed_before_acceptance(
    signed_contract,
) -> None:
    updater, release_key, release_fp, verifier_key, verifier_fp = signed_contract
    manifest = _manifest(release_key, release_fp)
    evidence = _evidence(manifest, verifier_key, verifier_fp)
    with (updater.root / "package-lock.json").open("a", encoding="utf-8") as handle:
        handle.write("\n")
    with pytest.raises(
        UpdaterContractError,
        match="dependency inventory preflight failed.*stale|canonical",
    ):
        _assess(updater, manifest, evidence)


def test_final_inventory_recheck_precedes_receipt_consumption(
    signed_contract, monkeypatch: pytest.MonkeyPatch
) -> None:
    updater, release_key, release_fp, verifier_key, verifier_fp = signed_contract
    manifest = _manifest(release_key, release_fp)
    evidence = _evidence(manifest, verifier_key, verifier_fp)
    original = DependencyInventory.recheck_sources

    def reject_recheck(self, inventory):
        raise DependencyInventoryError("simulated post-validation drift")

    with monkeypatch.context() as context:
        context.setattr(DependencyInventory, "recheck_sources", reject_recheck)
        with pytest.raises(
            UpdaterContractError, match="pre-consumption recheck failed"
        ):
            _assess(updater, manifest, evidence)

    assert DependencyInventory.recheck_sources is original
    plan = _assess(updater, manifest, evidence)
    assert plan["accepted"] is True


def test_inventory_is_rechecked_immediately_before_plan_return(
    signed_contract, monkeypatch: pytest.MonkeyPatch
) -> None:
    updater, release_key, release_fp, verifier_key, verifier_fp = signed_contract
    manifest = _manifest(release_key, release_fp)
    evidence = _evidence(manifest, verifier_key, verifier_fp)
    original = DependencyInventory.recheck_sources
    calls = 0

    def fail_second(self, inventory):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise DependencyInventoryError("simulated pre-return drift")
        return original(self, inventory)

    monkeypatch.setattr(DependencyInventory, "recheck_sources", fail_second)
    with pytest.raises(UpdaterContractError, match="pre-return recheck failed"):
        _assess(updater, manifest, evidence)
    assert calls == 2


def test_unresolved_critical_license_fails_closed_before_acceptance(
    signed_contract,
) -> None:
    updater, release_key, release_fp, verifier_key, verifier_fp = signed_contract
    project_path = updater.root / "pyproject.toml"
    project_path.write_text(
        project_path.read_text(encoding="utf-8").replace(
            'license={text="MIT"}\n', ""
        ),
        encoding="utf-8",
    )
    DependencyInventory(updater.root).write(
        ".agent_control/dependency_inventory.json"
    )
    manifest = _manifest(release_key, release_fp)
    evidence = _evidence(manifest, verifier_key, verifier_fp)
    with pytest.raises(
        UpdaterContractError,
        match="critical dependency ownership/license policy is unresolved",
    ):
        _assess(updater, manifest, evidence)


def test_assessment_clock_is_internal_and_only_constructor_injectable() -> None:
    assessment_parameters = inspect.signature(
        UpdaterContract.assess_candidate
    ).parameters
    constructor_parameters = inspect.signature(UpdaterContract).parameters
    assert "now" not in assessment_parameters
    assert "_clock" in constructor_parameters


def test_signed_receipts_are_single_use_across_contract_instances(
    signed_contract,
) -> None:
    updater, release_key, release_fp, verifier_key, verifier_fp = signed_contract
    manifest = _manifest(release_key, release_fp)
    evidence = _evidence(manifest, verifier_key, verifier_fp)
    _assess(updater, manifest, evidence)

    restarted = UpdaterContract(
        updater.root,
        config_path=updater.config_path,
        _clock=lambda: NOW,
    )
    with pytest.raises(UpdaterContractError, match="already consumed"):
        _assess(restarted, manifest, evidence)


@pytest.mark.parametrize(
    ("override", "value"),
    [
        ("device_ref", "device:other-workstation"),
        ("update_request_id", "update-request-9999"),
        ("request_nonce", "0123456789abcdefghijklmnopqrstuv"),
    ],
)
def test_signed_receipts_bind_device_request_and_nonce(
    signed_contract,
    override: str,
    value: str,
) -> None:
    updater, release_key, release_fp, verifier_key, verifier_fp = signed_contract
    manifest = _manifest(release_key, release_fp)
    evidence = _evidence(manifest, verifier_key, verifier_fp)
    with pytest.raises(UpdaterContractError, match="subject binding"):
        _assess(updater, manifest, evidence, **{override: value})


def test_caller_booleans_and_arbitrary_receipt_ids_are_not_proof(
    signed_contract,
) -> None:
    updater, release_key, release_fp, _, _ = signed_contract
    manifest = _manifest(release_key, release_fp)
    fake = {
        "signatureVerification": {"verified": True},
        "artifactReceipt": {"passed": True, "receiptSha256": "a" * 64},
        "gates": {
            gate: {"passed": True, "receiptSha256": character * 64}
            for gate, character in zip(
                ("compatibility", "license", "malware", "performance"),
                "cdef",
            )
        },
    }
    with pytest.raises(UpdaterContractError, match="unsupported caller evidence"):
        _assess(updater, manifest, fake)


def test_manifest_tamper_after_signing_fails_cryptographic_verification(
    signed_contract,
) -> None:
    updater, release_key, release_fp, verifier_key, verifier_fp = signed_contract
    manifest = _manifest(release_key, release_fp)
    evidence = _evidence(manifest, verifier_key, verifier_fp)
    manifest["artifact"]["bytes"] += 1
    with pytest.raises(UpdaterContractError, match="signature verification failed"):
        _assess(updater, manifest, evidence)


@pytest.mark.parametrize(
    "attack",
    ["subject-replay", "wrong-fingerprint", "stale"],
)
def test_adversarial_local_receipts_fail_closed(signed_contract, attack: str) -> None:
    updater, release_key, release_fp, verifier_key, verifier_fp = signed_contract
    manifest = _manifest(release_key, release_fp)
    issued_at = NOW - timedelta(hours=1) if attack == "stale" else NOW
    evidence = _evidence(
        manifest,
        verifier_key,
        verifier_fp,
        issued_at=issued_at,
    )
    if attack == "subject-replay":
        evidence["gates"]["malware"]["subject"]["platform"] = "linux"
        expected = "subject binding|digest|signature"
    elif attack == "wrong-fingerprint":
        evidence["artifactReceipt"]["verifier"]["keyFingerprintSha256"] = "0" * 64
        expected = "fingerprint"
    else:
        expected = "stale|expired"
    with pytest.raises(UpdaterContractError, match=expected):
        _assess(updater, manifest, evidence)


def test_missing_optimization_receipts_use_complete_signed_full_fallback(
    signed_contract,
) -> None:
    updater, release_key, release_fp, verifier_key, verifier_fp = signed_contract
    manifest = _manifest(release_key, release_fp)
    evidence = _evidence(
        manifest,
        verifier_key,
        verifier_fp,
        include_delta=False,
        include_peer=False,
    )
    plan = _assess(updater, manifest, evidence)
    delivery = plan["delivery"]
    assert delivery["mode"] == "full"
    assert delivery["transport"] == "supervised-upstream"
    assert delivery["reproducibleBuildId"].endswith("build-7")
    assert delivery["signature"] == manifest["artifact"]["signature"]
    assert delivery["verifyFinalArtifactSha256"] == manifest["artifact"]["sha256"]
    assert delivery["fallback"] == {
        "mode": "full",
        "name": manifest["artifact"]["name"],
        "bytes": manifest["artifact"]["bytes"],
        "sha256": manifest["artifact"]["sha256"],
        "reproducibleBuildId": manifest["artifact"]["reproducibleBuildId"],
        "signature": manifest["artifact"]["signature"],
        "verifyFinalArtifactSha256": manifest["artifact"]["sha256"],
    }


@pytest.mark.parametrize(
    "invalid_optional",
    [
        "delta",
        "peer",
        "peer-policy",
        "peer-session",
        "peer-transport",
        "peer-context-missing",
    ],
)
def test_invalid_optional_evidence_falls_back_without_integrity_loss(
    signed_contract,
    invalid_optional: str,
) -> None:
    updater, release_key, release_fp, verifier_key, verifier_fp = signed_contract
    manifest = _manifest(release_key, release_fp)
    evidence = _evidence(manifest, verifier_key, verifier_fp)
    if invalid_optional == "delta":
        evidence["deltaReceipt"]["subject"]["deltaSha256"] = "0" * 64
    elif invalid_optional == "peer":
        evidence["peerReceipt"]["subject"]["peerIdentity"] = "peer:replayed-cache"
    elif invalid_optional == "peer-policy":
        evidence["peerReceipt"]["subject"]["allowlistPolicySha256"] = "0" * 64
    elif invalid_optional == "peer-session":
        evidence["peerReceipt"]["subject"]["sessionIdentity"] = "peer-session-replayed"
    elif invalid_optional == "peer-transport":
        evidence["peerReceipt"]["subject"]["transportIdentity"] = "public-http"

    overrides = (
        {"peer_identity": "", "peer_session_id": ""}
        if invalid_optional == "peer-context-missing"
        else {}
    )
    plan = _assess(updater, manifest, evidence, **overrides)
    delivery = plan["delivery"]
    if invalid_optional == "delta":
        assert delivery["mode"] == "full"
        assert delivery["transport"] == "supervised-upstream"
        assert "delta-ineligible-use-full-artifact" in delivery["fallbackReasons"]
    else:
        assert delivery["mode"] == "delta"
        assert delivery["transport"] == "supervised-upstream"
        assert "peer-ineligible-use-supervised-upstream" in delivery["fallbackReasons"]
    assert delivery["verifyFinalArtifactSha256"] == manifest["artifact"]["sha256"]
    assert delivery["fallback"]["signature"] == manifest["artifact"]["signature"]
    assert (
        delivery["fallback"]["reproducibleBuildId"]
        == manifest["artifact"]["reproducibleBuildId"]
    )


@pytest.mark.parametrize(
    ("target", "field"),
    [
        ("../evil.exe", "artifact"),
        ("C:evil.exe", "artifact"),
        ("/evil.exe", "artifact"),
        ("folder\\evil.exe", "artifact"),
        ("../evil.patch", "delta"),
    ],
)
def test_artifact_and_delta_names_reject_path_injection(
    signed_contract,
    target: str,
    field: str,
) -> None:
    updater, release_key, release_fp, verifier_key, verifier_fp = signed_contract
    manifest = _manifest(release_key, release_fp)
    manifest[field]["name"] = target
    _resign_manifest(manifest, release_key, release_fp)
    evidence = _evidence(manifest, verifier_key, verifier_fp)
    with pytest.raises(UpdaterContractError, match="safe leaf filename"):
        _assess(updater, manifest, evidence)


def test_boolean_byte_count_is_not_accepted_as_integer(signed_contract) -> None:
    updater, release_key, release_fp, verifier_key, verifier_fp = signed_contract
    manifest = _manifest(release_key, release_fp)
    manifest["artifact"]["bytes"] = True
    _resign_manifest(manifest, release_key, release_fp)
    evidence = _evidence(manifest, verifier_key, verifier_fp)
    with pytest.raises(UpdaterContractError, match="positive integer"):
        _assess(updater, manifest, evidence)


@pytest.mark.parametrize(
    ("field", "reserved_name"),
    [
        ("artifact", "CON"),
        ("artifact", "con.exe"),
        ("artifact", "NUL.tar.gz"),
        ("delta", "LPT1.patch"),
        ("delta", "aux.txt"),
    ],
)
def test_windows_reserved_leaf_names_are_rejected(
    signed_contract,
    field: str,
    reserved_name: str,
) -> None:
    updater, release_key, release_fp, verifier_key, verifier_fp = signed_contract
    manifest = _manifest(release_key, release_fp)
    manifest[field]["name"] = reserved_name
    _resign_manifest(manifest, release_key, release_fp)
    evidence = _evidence(manifest, verifier_key, verifier_fp)
    with pytest.raises(UpdaterContractError, match="safe leaf filename"):
        _assess(updater, manifest, evidence)


@pytest.mark.parametrize("trust_root", ["release", "local"])
def test_valid_signatures_fail_when_trust_root_is_not_provisioned(
    signed_contract,
    trust_root: str,
) -> None:
    updater, release_key, release_fp, verifier_key, verifier_fp = signed_contract
    config = json.loads(updater.config_path.read_text(encoding="utf-8"))
    if trust_root == "release":
        config["signing"]["trustedKeys"][RELEASE_KEY_ID]["provisioned"] = False
    else:
        config["localEvidence"]["trustedVerifiers"][VERIFIER_KEY_ID][
            "provisioned"
        ] = False
    config_path = updater.root / f"{trust_root}-unprovisioned.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    blocked = UpdaterContract(
        updater.root,
        config_path=config_path,
        _clock=lambda: NOW,
    )
    manifest = _manifest(release_key, release_fp)
    evidence = _evidence(manifest, verifier_key, verifier_fp)
    with pytest.raises(
        UpdaterContractError,
        match=f"{trust_root}.*not provisioned|not provisioned",
    ):
        _assess(blocked, manifest, evidence)


@pytest.mark.parametrize(
    "origin",
    [
        "http://github.com",
        "https://github.com/",
        "https://github.com/path",
        "https://github.com?next=evil",
        "https://github.com@evil.example",
        "https://[invalid",
    ],
)
def test_policy_rejects_non_origin_or_non_https_allowlist_entries(
    tmp_path: Path,
    origin: str,
) -> None:
    config = json.loads(
        (ROOT / "config" / "neyvia_updater.json").read_text(encoding="utf-8")
    )
    config["upstreamDiscovery"]["allowedOrigins"] = [origin]
    path = tmp_path / "invalid-origin.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    with pytest.raises(UpdaterContractError, match="explicit HTTPS origins"):
        UpdaterContract(ROOT, config_path=path)


@pytest.mark.parametrize(
    "template",
    [
        "/neyvia/../{channel}/latest.json",
        "//evil/{channel}",
        "/neyvia/{channel}/latest.json?redirect=x",
        "/neyvia\\{channel}\\latest.json",
        "/neyvia/latest.json",
        "/neyvia/{channel}/{other}.json",
    ],
)
def test_policy_rejects_unsafe_manifest_templates(
    tmp_path: Path,
    template: str,
) -> None:
    config = json.loads(
        (ROOT / "config" / "neyvia_updater.json").read_text(encoding="utf-8")
    )
    config["upstreamDiscovery"]["manifestPathTemplate"] = template
    path = tmp_path / "invalid-template.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    with pytest.raises(UpdaterContractError, match="template is unsafe"):
        UpdaterContract(ROOT, config_path=path)


def test_progress_validates_construction_redacts_and_separates_recovery() -> None:
    with pytest.raises(UpdaterContractError, match="unknown update state"):
        UpdateProgress(state="forged", percent=0)
    with pytest.raises(UpdaterContractError, match="invalid percent"):
        UpdateProgress(state="ready", percent=100)

    progress = UpdateProgress().transition(
        "discovering",
        detail="token=super-secret\nBearer abc.def Authorization:Basic-Zm9v",
    )
    assert "super-secret" not in progress.detail
    assert "abc.def" not in progress.detail
    assert "Basic-Zm9v" not in progress.detail
    assert "[REDACTED]" in progress.detail

    target = UpdateProgress(state="health_check", percent=95).transition("completed")
    assert target.as_receipt()["outcome"] == "target-installed"
    restored = (
        UpdateProgress(state="health_check", percent=95)
        .transition("rollback")
        .transition("recovery")
        .transition("restored_previous")
    )
    assert restored.as_receipt()["outcome"] == "previous-version-restored"
    with pytest.raises(UpdaterContractError, match="invalid update transition"):
        UpdateProgress(state="recovery", percent=70).transition("completed")


def test_terminal_receipt_agrees_with_outgoing_transition_table() -> None:
    for state, outgoing in STATE_TRANSITIONS.items():
        progress = UpdateProgress(state=state, percent=PROGRESS_STATES[state])
        assert progress.as_receipt()["terminal"] is (not outgoing)


def test_nonstable_channel_requires_signed_opt_in_receipt(signed_contract) -> None:
    updater, release_key, release_fp, verifier_key, verifier_fp = signed_contract
    manifest = _manifest(release_key, release_fp)
    manifest["channel"] = "beta"
    manifest["version"] = "1.2.0-beta.1"
    _resign_manifest(manifest, release_key, release_fp)
    evidence = _evidence(
        manifest,
        verifier_key,
        verifier_fp,
        channel="beta",
    )
    evidence.pop("optInReceipt")
    with pytest.raises(UpdaterContractError, match="channel-opt-in signed"):
        _assess(
            updater,
            manifest,
            evidence,
            requested_channel="beta",
        )


@pytest.mark.parametrize(
    ("current_version", "candidate_version", "accepted"),
    [
        ("1.2.0-beta.2", "1.2.0", True),
        ("1.2.0-beta.2", "1.2.0-beta.10", True),
        ("1.2.0-beta.10", "1.2.0-beta.2", False),
        ("1.2.0+build.1", "1.2.0+build.2", False),
        ("1.2.0-beta.2", "1.2.0-beta.02", False),
    ],
)
def test_beta_version_admission_uses_strict_semver_precedence(
    signed_contract,
    current_version: str,
    candidate_version: str,
    accepted: bool,
) -> None:
    updater, release_key, release_fp, verifier_key, verifier_fp = signed_contract
    manifest = _manifest(release_key, release_fp)
    manifest["channel"] = "beta"
    manifest["version"] = candidate_version
    manifest["compatibility"]["fromVersions"] = ">=1.2.0-beta.2 <2.0.0"
    _resign_manifest(manifest, release_key, release_fp)
    evidence = _evidence(
        manifest,
        verifier_key,
        verifier_fp,
        current_version=current_version,
        channel="beta",
    )
    if accepted:
        plan = _assess(
            updater,
            manifest,
            evidence,
            current_version=current_version,
            requested_channel="beta",
        )
        assert plan["targetVersion"] == candidate_version
    else:
        with pytest.raises(UpdaterContractError, match="newer|invalid semantic version"):
            _assess(
                updater,
                manifest,
                evidence,
                current_version=current_version,
                requested_channel="beta",
            )
