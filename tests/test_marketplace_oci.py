from __future__ import annotations

import base64
import hashlib
import json
import multiprocessing
from datetime import datetime, timezone
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
)
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    PublicFormat,
)

import grant_agent.module_marketplace as marketplace_module
from grant_agent.module_marketplace import (
    MODULE_GATE_RECEIPT_SCHEMA,
    MODULE_INSTALL_RECEIPT_SCHEMA,
    ModuleMarketplace,
    _installed_archive_path,
    _module_file_lock,
    _payload_tree_proof,
    _version_satisfies,
)


ROOT = Path(__file__).resolve().parents[1]
CONTEXT_BYTES = b'{"summary":"oci-proof"}'
SBOM_BYTES = b"""{
  "spdxVersion":"SPDX-2.3",
  "SPDXID":"SPDXRef-DOCUMENT",
  "dataLicense":"CC0-1.0",
  "name":"oci-proof",
  "documentNamespace":"https://example.test/spdx/oci-proof",
  "creationInfo":{
    "created":"2026-07-24T00:00:00Z",
    "creators":["Tool: oci-test"]
  },
  "packages":[]
}"""
TEST_VERIFIER = {
    "identity": "neyvia.test.authenticated-verifier",
    "version": "1.0.0",
    "implementationSha256": "c" * 64,
    "keyId": "test-verifier-key",
}
TEST_VERIFIER_PRIVATE_KEY = Ed25519PrivateKey.from_private_bytes(
    hashlib.sha256(b"neyvia-test-only-oci-verifier").digest()
)
TEST_VERIFIER_PUBLIC_KEY = TEST_VERIFIER_PRIVATE_KEY.public_key().public_bytes(
    Encoding.PEM,
    PublicFormat.SubjectPublicKeyInfo,
)


def _hold_marketplace_lock(path: str, ready, release) -> None:
    with _module_file_lock(Path(path)):
        ready.set()
        release.wait(10)


def _wait_for_marketplace_lock(path: str, acquired) -> None:
    with _module_file_lock(Path(path)):
        acquired.set()


def _marketplace(tmp_path: Path) -> ModuleMarketplace:
    gates = (
        "publisher-trust",
        "cosign-bundle-verification",
        "dependency-resolution",
        "sbom-policy",
        "vulnerability-scan",
        "malware-scan",
        "permission-review",
        "isolated-smoke-test",
    )
    toolchain = tmp_path / "toolchain.json"
    verifier_key = tmp_path / "verifier-public.pem"
    verifier_key.write_bytes(TEST_VERIFIER_PUBLIC_KEY)
    verifier_trust = tmp_path / "verifier-trust.json"
    verifier_trust.write_text(
        json.dumps(
            {
                "schema": "neyvia.oci-verifier-trust/v1",
                "policyVersion": "neyvia.oci-evidence-policy/v1",
                "maxAgeSeconds": 3600,
                "verifiers": {
                    gate: [TEST_VERIFIER] for gate in gates
                },
                "publicKeys": {
                    TEST_VERIFIER["keyId"]: {
                        "path": str(verifier_key),
                        "sha256": hashlib.sha256(
                            TEST_VERIFIER_PUBLIC_KEY
                        ).hexdigest(),
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    toolchain.write_text(
        json.dumps(
            {
                "schema": "neyvia.marketplace-toolchain/v1",
                "policy": {
                },
                "tools": {},
            }
        ),
        encoding="utf-8",
    )
    return ModuleMarketplace(
        ROOT,
        module_root=tmp_path / "modules",
        toolchain_path=toolchain,
        verifier_trust_path=verifier_trust,
    )


def _archive(path: Path) -> Path:
    with ZipFile(path, "w", compression=ZIP_DEFLATED) as package:
        package.writestr(
            "module/index.json",
            b'{"kind":"reference-content","resources":["context/index.json"]}',
        )
        package.writestr("context/index.json", CONTEXT_BYTES)
        package.writestr("sbom.spdx.json", SBOM_BYTES)
    path.with_name(f"{path.name}.sigstore.json").write_text(
        "{}",
        encoding="utf-8",
    )
    return path


def _manifest(archive: Path, version: str = "1.0.0") -> dict:
    identity = (
        "https://github.com/example/oci-proof/"
        ".github/workflows/release.yml@refs/heads/main"
    )
    return {
        "schema": "neyvia.module-manifest/v1",
        "moduleId": "community.reference.oci-proof",
        "version": version,
        "name": "OCI proof",
        "summary": "A content-addressed marketplace proof.",
        "publisher": {
            "id": "community.reference",
            "name": "Reference Publisher",
            "identity": identity,
        },
        "compatibility": {
            "moduleApi": "neyvia.module-api/v1",
            "neyvia": ">=0.1.0 <0.2.0",
            "platforms": ["windows-x86_64", "linux-x86_64"],
        },
        "runtime": {
            "kind": "content-pack",
            "isolation": "bridge-only",
            "entrypoint": "module/index.json",
        },
        "package": {
            "archiveSha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
            "archiveBytes": archive.stat().st_size,
            "mediaType": "application/vnd.neyvia.module+zip",
            "sbomPath": "sbom.spdx.json",
            "license": "Apache-2.0",
            "sourceUrl": "https://github.com/example/oci-proof",
        },
        "signature": {
            "scheme": "sigstore-cosign-bundle",
            "bundlePath": f"{archive.name}.sigstore.json",
            "bundleLocation": "detached",
            "payload": "canonical-manifest",
            "identity": identity,
            "issuer": "https://token.actions.githubusercontent.com",
        },
        "permissions": [],
        "capabilities": [],
        "surfaces": [],
        "dependencies": [],
        "distribution": {
            "registryRef": f"registry.example/oci-proof:{version}",
            "p2pEligible": False,
            "pinPolicy": "publisher-only",
        },
        "update": {"channel": "stable", "rollback": True, "migrations": []},
        "context": {
            "summaryIndex": "context/index.json",
            "lazyResources": True,
            "maxBootstrapBytes": 8192,
        },
    }


def _gate(
    manifest: dict,
    gate: str,
    evidence: dict,
    subject: dict,
) -> dict:
    recorded_at = datetime.now(timezone.utc).isoformat()
    attestation = {
        "schema": "neyvia.oci-gate-attestation/v1",
        "subject": subject,
        "verifier": TEST_VERIFIER,
        "policyVersion": "neyvia.oci-evidence-policy/v1",
        "verifiedAt": recorded_at,
    }
    attestation["authentication"] = {
        "scheme": "ed25519",
        "keyId": TEST_VERIFIER["keyId"],
        "signature": base64.b64encode(
            TEST_VERIFIER_PRIVATE_KEY.sign(
                ModuleMarketplace._oci_attestation_signature_input(
                    gate,
                    evidence,
                    attestation,
                )
            )
        ).decode("ascii"),
    }
    return {
        "schema": MODULE_GATE_RECEIPT_SCHEMA,
        "receiptId": f"receipt-{gate}",
        "gate": gate,
        "status": "passed",
        "passed": True,
        "moduleId": manifest["moduleId"],
        "version": manifest["version"],
        "recordedAt": recorded_at,
        "errors": [],
        "evidence": evidence,
        "attestation": attestation,
    }


def _install_receipt(
    marketplace: ModuleMarketplace,
    manifest: dict,
    subject: dict,
    payload_proof: dict,
) -> dict:
    manifest_sha = marketplace.validate_manifest(manifest)["manifestSha256"]
    bundle_sha = hashlib.sha256(b"{}").hexdigest()
    dependency_evidence = marketplace.dependency_compatibility(
        manifest
    )["dependencies"]
    receipts = [
        _gate(
            manifest,
            "publisher-trust",
            {
                "bindingId": "binding-oci-proof",
                "publisherId": manifest["publisher"]["id"],
                "publisherIdentity": manifest["publisher"]["identity"],
            },
            subject,
        ),
        _gate(
            manifest,
            "cosign-bundle-verification",
            {
                "bundleSha256": bundle_sha,
                "manifestSha256": manifest_sha,
                "identity": manifest["signature"]["identity"],
                "issuer": manifest["signature"]["issuer"],
                "keyId": "",
            },
            subject,
        ),
        _gate(
            manifest,
            "dependency-resolution",
            {"dependencies": dependency_evidence},
            subject,
        ),
        _gate(
            manifest,
            "sbom-policy",
            {
                "declaredSha256": hashlib.sha256(SBOM_BYTES).hexdigest(),
                "generatedSha256": "b" * 64,
            },
            subject,
        ),
        _gate(
            manifest,
            "vulnerability-scan",
            {
                "tool": {"name": "test-vulnerability-scanner"},
                "threshold": "high",
                "blockingFindingCount": 0,
                "blockingFindings": [],
                "commandResult": {"returnCode": 0},
                "inputSbom": {
                    "sha256": "b" * 64,
                    "bytes": 100,
                },
                "observedAt": datetime.now(timezone.utc).isoformat(),
                "database": {
                    "identitySha256": "d" * 64,
                    "builtAt": datetime.now(timezone.utc).isoformat(),
                    "observedAt": datetime.now(timezone.utc).isoformat(),
                    "ageSeconds": 0,
                    "maxAgeSeconds": 3600,
                },
            },
            subject,
        ),
        _gate(
            manifest,
            "malware-scan",
            {
                "tool": {"name": "test-scanner", "version": "1.0.0"},
                "scans": [
                    {
                        "target": "immutable-package",
                        "targetRole": "archive-snapshot",
                        "binding": {
                            "kind": "file",
                            "sha256": subject["archiveSha256"],
                            "bytes": manifest["package"]["archiveBytes"],
                        },
                        "postScanBinding": {
                            "kind": "file",
                            "sha256": subject["archiveSha256"],
                            "bytes": manifest["package"]["archiveBytes"],
                        },
                        "observedAt": datetime.now(timezone.utc).isoformat(),
                        "result": {"returnCode": 0},
                    },
                    {
                        "target": "extracted-payload",
                        "targetRole": "extracted-payload",
                        "binding": {
                            "kind": "payload-tree",
                            "treeSha256": subject["payloadTreeSha256"],
                            "entrypointSha256": (
                                subject["entrypointSha256"]
                            ),
                        },
                        "postScanBinding": {
                            "kind": "payload-tree",
                            "treeSha256": subject["payloadTreeSha256"],
                            "entrypointSha256": (
                                subject["entrypointSha256"]
                            ),
                        },
                        "observedAt": datetime.now(timezone.utc).isoformat(),
                        "result": {"returnCode": 0},
                    }
                ],
            },
            subject,
        ),
        _gate(
            manifest,
            "permission-review",
            {
                "reviewId": "review-oci-proof",
                "approvedBy": "operator@example.test",
                "acceptedPermissions": [],
            },
            subject,
        ),
        _gate(
            manifest,
            "isolated-smoke-test",
            {
                "runtimeKind": "content-pack",
                "isolation": "non-executable content validation",
                "contextSha256": hashlib.sha256(CONTEXT_BYTES).hexdigest(),
            },
            subject,
        ),
    ]
    return {
        "schema": MODULE_INSTALL_RECEIPT_SCHEMA,
        "receiptId": f"install-{manifest['version']}",
        "status": "installed",
        "activated": False,
        "moduleId": manifest["moduleId"],
        "version": manifest["version"],
        "archiveSha256": manifest["package"]["archiveSha256"],
        "manifestSha256": manifest_sha,
        "payloadProof": payload_proof,
        "ociSubject": subject,
        "blockedBy": [],
        "gateReceipts": receipts,
        "completedAt": "2026-07-24T00:00:00+00:00",
    }


def _write_installed_target(
    marketplace: ModuleMarketplace,
    archive: Path,
    manifest: dict,
) -> dict:
    target = (
        marketplace.module_root
        / manifest["moduleId"]
        / "versions"
        / manifest["version"]
    )
    target.mkdir(parents=True)
    with ZipFile(archive) as package:
        package.extractall(target)
    metadata = target / ".neyvia"
    metadata.mkdir()
    installed_archive = _installed_archive_path(
        target,
        manifest["package"]["archiveSha256"],
    )
    installed_archive.parent.mkdir(parents=True)
    installed_archive.write_bytes(archive.read_bytes())
    signature_source = archive.parent / manifest["signature"]["bundlePath"]
    signature_bytes = signature_source.read_bytes()
    (metadata / "signature.sigstore.json").write_bytes(signature_bytes)
    (installed_archive.parent / manifest["signature"]["bundlePath"]).write_bytes(
        signature_bytes
    )
    (metadata / "manifest.json").write_text(
        json.dumps(manifest, sort_keys=True),
        encoding="utf-8",
    )
    payload_proof = _payload_tree_proof(
        target,
        manifest["runtime"]["entrypoint"],
    )
    subject, _subject_manifest, _registry = marketplace._oci_subject(
        manifest,
        manifest["package"]["archiveSha256"],
        manifest["package"]["archiveBytes"],
        payload_proof,
    )
    receipt = _install_receipt(
        marketplace,
        manifest,
        subject,
        payload_proof,
    )
    receipt["targetPath"] = str(target)
    receipt["archiveSnapshotPath"] = str(installed_archive)
    (metadata / "install-receipt.json").write_text(
        json.dumps(receipt, sort_keys=True),
        encoding="utf-8",
    )
    return receipt


def test_oci_manifest_is_deterministic_and_security_evidence_is_fail_closed(
    tmp_path: Path,
) -> None:
    archive = _archive(tmp_path / "proof.nymod")
    manifest = _manifest(archive)
    marketplace = _marketplace(tmp_path)
    receipt = _write_installed_target(marketplace, archive, manifest)

    first = marketplace.build_oci_artifact_plan(
        manifest,
        archive,
        install_receipt=receipt,
    )
    second = marketplace.build_oci_artifact_plan(
        manifest,
        archive,
        install_receipt=receipt,
    )
    inspection = marketplace.inspect_oci_artifact(
        manifest,
        archive,
        first["ociManifest"],
        security_evidence=first["securityEvidence"],
    )

    assert first["ociManifest"] == second["ociManifest"]
    assert (
        first["ociManifestDescriptor"]
        == second["ociManifestDescriptor"]
    )
    assert first["activationReady"] is True
    assert inspection["activationReady"] is True
    assert inspection["registryContacted"] is False
    assert first["distribution"]["resolvedRef"] == (
        "registry.example/oci-proof@"
        f"{first['ociManifestDescriptor']['digest']}"
    )
    assert (
        first["distribution"]["manifestDigest"]
        == first["ociManifestDescriptor"]["digest"]
    )
    assert first["distribution"]["resolvedRef"] == (
        "registry.example/oci-proof@"
        + first["ociManifestDescriptor"]["digest"]
    )

    for missing_gate in (
        "malware-scan",
        "vulnerability-scan",
        "permission-review",
    ):
        incomplete = json.loads(json.dumps(receipt))
        incomplete["gateReceipts"] = [
            item
            for item in incomplete["gateReceipts"]
            if item["gate"] != missing_gate
        ]
        blocked = marketplace.build_oci_artifact_plan(
            manifest,
            archive,
            install_receipt=incomplete,
        )

        assert blocked["activationReady"] is False
        assert missing_gate in blocked["blockedBy"]
        assert any(
            f"missing gate {missing_gate}" in error
            for error in blocked["securityEvidenceErrors"]
        )


def test_oci_activation_is_unproven_without_external_verifier_trust(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.delenv("NEYVIA_OCI_VERIFIER_TRUST_PATH", raising=False)
    archive = _archive(tmp_path / "no-external-trust.nymod")
    manifest = _manifest(archive)
    trusted_marketplace = _marketplace(tmp_path)
    receipt = _write_installed_target(
        trusted_marketplace,
        archive,
        manifest,
    )
    untrusted_marketplace = ModuleMarketplace(
        ROOT,
        module_root=trusted_marketplace.module_root,
    )

    plan = untrusted_marketplace.build_oci_artifact_plan(
        manifest,
        archive,
        install_receipt=receipt,
    )

    assert plan["activationReady"] is False
    assert any(
        "no externally provisioned verifier trust" in error
        for error in plan["securityEvidenceErrors"]
    )
    production_config = json.loads(
        (
            ROOT / "config" / "neyvia_marketplace_toolchain.json"
        ).read_text(encoding="utf-8")
    )
    assert production_config["policy"]["ociVerifierTrust"] == {
        "state": "unprovisioned",
        "configurationSource": "external-runtime-only",
        "privateKeysAllowedInNeyviaProcess": False,
    }


def test_oci_inspection_rejects_tampering_and_fresh_dependency_mismatch(
    tmp_path: Path,
) -> None:
    archive = _archive(tmp_path / "dependent.nymod")
    manifest = _manifest(archive)
    manifest["dependencies"] = [
        {
            "moduleId": "community.required-runtime",
            "version": ">=2.0.0 <3.0.0",
            "required": True,
        }
    ]
    marketplace = _marketplace(tmp_path)
    receipt = _write_installed_target(marketplace, archive, manifest)
    plan = marketplace.build_oci_artifact_plan(
        manifest,
        archive,
        install_receipt=receipt,
    )
    tampered = json.loads(json.dumps(plan["ociManifest"]))
    tampered["layers"][0]["digest"] = "sha256:" + ("0" * 64)

    inspection = marketplace.inspect_oci_artifact(
        manifest,
        archive,
        tampered,
        security_evidence=plan["securityEvidence"],
    )

    assert inspection["activationReady"] is False
    assert "oci-artifact-integrity" in inspection["blockedBy"]
    assert "dependency-resolution" in inspection["blockedBy"]
    assert any(
        "Required dependency community.required-runtime" in error
        for error in inspection["errors"]
    )


def test_staged_oci_activation_and_rollback_preserve_oci_provenance(
    tmp_path: Path,
) -> None:
    marketplace = _marketplace(tmp_path)
    activated: list[tuple[dict, str]] = []

    for version in ("1.0.0", "1.1.0"):
        archive = _archive(tmp_path / f"proof-{version}.nymod")
        manifest = _manifest(archive, version)
        receipt = _write_installed_target(marketplace, archive, manifest)
        marketplace.trust_publisher(
            manifest,
            approved_by="operator@example.test",
        )
        plan = marketplace.build_oci_artifact_plan(
            manifest,
            archive,
            install_receipt=receipt,
        )
        staged = marketplace.stage_oci_activation(
            manifest,
            archive,
            plan["ociManifest"],
            security_evidence=plan["securityEvidence"],
            requested_by="operator@example.test",
        )
        assert staged["activated"] is False
        if version == "1.1.0":
            staged_path = Path(staged["stagedPointerPath"])
            modified = json.loads(staged_path.read_text(encoding="utf-8"))
            modified["securityEvidence"]["gateReceipts"][0]["receiptId"] = (
                "tampered-receipt"
            )
            staged_path.write_text(json.dumps(modified), encoding="utf-8")
            with pytest.raises(
                ValueError,
                match="no longer matches the installed gate receipts",
            ):
                marketplace.activate_staged_oci(
                    manifest["moduleId"],
                    expected_oci_manifest_digest=staged["ociManifestDigest"],
                    requested_by="operator@example.test",
                )
            staged = marketplace.stage_oci_activation(
                manifest,
                archive,
                plan["ociManifest"],
                security_evidence=plan["securityEvidence"],
                requested_by="operator@example.test",
            )
        promoted = marketplace.activate_staged_oci(
            manifest["moduleId"],
            expected_oci_manifest_digest=staged["ociManifestDigest"],
            requested_by="operator@example.test",
        )
        assert promoted["activated"] is True
        activated.append((manifest, staged["ociManifestDigest"]))

    rollback = marketplace.rollback_module(
        activated[1][0]["moduleId"],
        requested_by="operator@example.test",
        reason="Restore the previously proven OCI artifact.",
    )
    rollback_retry = marketplace.rollback_module(
        activated[1][0]["moduleId"],
        requested_by="operator@example.test",
        reason="Restore the previously proven OCI artifact.",
    )
    pointer = marketplace._read_json(
        marketplace.module_root
        / activated[1][0]["moduleId"]
        / "current.json"
    )

    assert rollback["passed"] is True
    assert rollback_retry["evidence"]["idempotentRetry"] is True
    assert rollback["evidence"]["restoredOciProvenance"] is True
    assert pointer["currentVersion"] == "1.0.0"
    assert pointer["ociManifestDigest"] == activated[0][1]

    marketplace.revoke_publisher_trust(
        activated[1][0]["moduleId"],
        requested_by="security-operator@example.test",
        reason="Verify runtime revocation enforcement.",
    )
    revoked_catalog = marketplace.installed_catalog()
    assert revoked_catalog["modules"][0]["state"] == "security-blocked"
    assert any(
        "publisher identity is no longer trusted" in error
        for error in revoked_catalog["modules"][0]["securityErrors"]
    )
    assert marketplace.active_context_snapshot()["moduleCount"] == 0


def test_activation_blocks_publisher_namespace_collisions_atomically(
    tmp_path: Path,
) -> None:
    marketplace = _marketplace(tmp_path)
    manifests: list[dict] = []

    for suffix in ("one", "two"):
        archive = _archive(tmp_path / f"namespace-{suffix}.nymod")
        manifest = _manifest(archive)
        manifest["moduleId"] = f"community.reference.oci-proof-{suffix}"
        manifest["distribution"]["registryRef"] = (
            f"registry.example/oci-proof-{suffix}:1.0.0"
        )
        manifest["capabilities"] = [
            {
                "operationId": "community.reference.shared.inspect",
                "name": "Inspect shared proof",
                "description": "A deliberately colliding test operation.",
                "inputSchema": {"type": "object"},
                "outputSchema": {"type": "object"},
            }
        ]
        manifest["surfaces"] = [
            {
                "surfaceId": "community.reference.shared.panel",
                "kind": "embedded",
                "title": "Shared proof",
                "route": "app://community.reference/shared-proof",
            }
        ]
        receipt = _write_installed_target(marketplace, archive, manifest)
        marketplace.trust_publisher(
            manifest,
            approved_by="operator@example.test",
        )
        plan = marketplace.build_oci_artifact_plan(
            manifest,
            archive,
            install_receipt=receipt,
        )
        staged = marketplace.stage_oci_activation(
            manifest,
            archive,
            plan["ociManifest"],
            security_evidence=plan["securityEvidence"],
            requested_by="operator@example.test",
        )
        if suffix == "one":
            promoted = marketplace.activate_staged_oci(
                manifest["moduleId"],
                expected_oci_manifest_digest=staged["ociManifestDigest"],
                requested_by="operator@example.test",
            )
            assert promoted["activationPointer"]["namespaceClaims"]
            manifests.append(manifest)
            continue

        with pytest.raises(
            ValueError,
            match="already active in community.reference.oci-proof-one",
        ):
            marketplace.activate_staged_oci(
                manifest["moduleId"],
                expected_oci_manifest_digest=staged["ociManifestDigest"],
                requested_by="operator@example.test",
            )
        assert not (
            marketplace.module_root / manifest["moduleId"] / "current.json"
        ).exists()
        assert (
            marketplace.module_root / manifest["moduleId"] / "staged.json"
        ).is_file()

    catalog = marketplace.installed_catalog()
    assert catalog["activeCount"] == 1
    assert next(
        item for item in catalog["modules"]
        if item["moduleId"] == manifests[0]["moduleId"]
    )["namespaceClaims"]
    ledger = marketplace.ledger_path.read_text(encoding="utf-8")
    assert '"gate":"module-namespace-collision"' in ledger
    assert '"status":"blocked"' in ledger


def test_identifiers_registry_refs_and_semver_ranges_fail_closed(
    tmp_path: Path,
) -> None:
    archive = _archive(tmp_path / "invalid.nymod")
    marketplace = _marketplace(tmp_path)
    manifest = _manifest(archive)
    manifest["distribution"]["registryRef"] = (
        "https://registry.example/oci-proof:1.0.0"
    )
    validation = marketplace.validate_manifest(manifest)
    malformed_prerelease = _manifest(archive)
    malformed_prerelease["version"] = "2.0.0-alpha.01"
    malformed_prerelease["distribution"]["registryRef"] = (
        "registry.example/oci-proof:2.0.0-alpha.01"
    )
    malformed_validation = marketplace.validate_manifest(malformed_prerelease)
    unqualified = _manifest(archive)
    unqualified["capabilities"] = [
        {
            "operationId": "security.ai-red-team",
            "name": "Ambiguous operation",
            "description": "Must not replace a core-looking operation.",
            "inputSchema": {"type": "object"},
            "outputSchema": {"type": "object"},
        }
    ]
    unqualified["surfaces"] = [
        {
            "surfaceId": "shared.panel",
            "kind": "embedded",
            "title": "Ambiguous panel",
            "route": "app://shared/panel",
        }
    ]
    unqualified_validation = marketplace.validate_manifest(unqualified)

    assert validation["valid"] is False
    assert malformed_validation["valid"] is False
    assert unqualified_validation["valid"] is False
    assert any(
        "must start with community.reference." in item
        for item in unqualified_validation["errors"]
    )
    assert any(
        "invalid semantic version prerelease" in item
        for item in malformed_validation["errors"]
    )
    assert any("canonical registry/repository:tag" in item for item in validation["errors"])
    with pytest.raises(ValueError, match="Invalid module identifier"):
        marketplace.disable_module(
            "../escape",
            requested_by="operator",
            reason="adversarial path",
        )
    assert _version_satisfies("2.0.0-alpha", ">=2.0.0") is False
    assert _version_satisfies("2.0.0-alpha.2", ">2.0.0-alpha.1") is True
    assert _version_satisfies("2.0.0-alpha.01", ">=2.0.0-alpha") is False
    assert _version_satisfies("2.0.0", ">=not-semver") is False


def test_stale_or_modified_authenticated_evidence_remains_unproven(
    tmp_path: Path,
) -> None:
    archive = _archive(tmp_path / "stale.nymod")
    marketplace = _marketplace(tmp_path)
    manifest = _manifest(archive)
    receipt = _write_installed_target(marketplace, archive, manifest)
    target_receipt = (
        marketplace.module_root
        / manifest["moduleId"]
        / "versions"
        / manifest["version"]
        / ".neyvia"
        / "install-receipt.json"
    )
    forged = json.loads(json.dumps(receipt))
    next(
        item
        for item in forged["gateReceipts"]
        if item["gate"] == "malware-scan"
    )["evidence"]["tool"]["name"] = "forged-structural-assertion"
    target_receipt.write_text(json.dumps(forged), encoding="utf-8")
    forged_plan = marketplace.build_oci_artifact_plan(
        manifest,
        archive,
        install_receipt=forged,
    )
    assert forged_plan["activationReady"] is False
    assert any(
        "authentication failed" in error
        for error in forged_plan["securityEvidenceErrors"]
    )

    for gate_receipt in receipt["gateReceipts"]:
        attestation = gate_receipt["attestation"]
        attestation["verifiedAt"] = "2020-01-01T00:00:00+00:00"
        attestation["authentication"]["signature"] = base64.b64encode(
            TEST_VERIFIER_PRIVATE_KEY.sign(
                ModuleMarketplace._oci_attestation_signature_input(
                    gate_receipt["gate"],
                    gate_receipt["evidence"],
                    attestation,
                )
            )
        ).decode("ascii")
    target_receipt.write_text(json.dumps(receipt), encoding="utf-8")

    plan = marketplace.build_oci_artifact_plan(
        manifest,
        archive,
        install_receipt=receipt,
    )

    assert plan["activationReady"] is False
    assert any("not fresh" in error for error in plan["securityEvidenceErrors"])


def test_payload_tampering_blocks_activation_runtime_loading_and_rollback(
    tmp_path: Path,
) -> None:
    marketplace = _marketplace(tmp_path)
    activated: list[tuple[dict, Path, dict]] = []
    for version in ("1.0.0", "1.1.0"):
        archive = _archive(tmp_path / f"tamper-{version}.nymod")
        manifest = _manifest(archive, version)
        receipt = _write_installed_target(marketplace, archive, manifest)
        marketplace.trust_publisher(manifest, approved_by="operator")
        plan = marketplace.build_oci_artifact_plan(
            manifest,
            archive,
            install_receipt=receipt,
        )
        staged = marketplace.stage_oci_activation(
            manifest,
            archive,
            plan["ociManifest"],
            security_evidence=plan["securityEvidence"],
            requested_by="operator",
        )
        if version == "1.0.0":
            entrypoint = (
                marketplace.module_root
                / manifest["moduleId"]
                / "versions"
                / version
                / "module"
                / "index.json"
            )
            original = entrypoint.read_bytes()
            entrypoint.write_bytes(b'{"tampered":true}')
            with pytest.raises(ValueError, match="payload tree or entrypoint"):
                marketplace.activate_staged_oci(
                    manifest["moduleId"],
                    expected_oci_manifest_digest=staged["ociManifestDigest"],
                    requested_by="operator",
                )
            entrypoint.write_bytes(original)
            staged = marketplace.stage_oci_activation(
                manifest,
                archive,
                plan["ociManifest"],
                security_evidence=plan["securityEvidence"],
                requested_by="operator",
            )
        marketplace.activate_staged_oci(
            manifest["moduleId"],
            expected_oci_manifest_digest=staged["ociManifestDigest"],
            requested_by="operator",
        )
        activated.append((manifest, archive, receipt))

    first_entrypoint = (
        marketplace.module_root
        / activated[0][0]["moduleId"]
        / "versions"
        / "1.0.0"
        / "module"
        / "index.json"
    )
    first_original = first_entrypoint.read_bytes()
    first_entrypoint.write_bytes(b'{"rollbackTamper":true}')
    with pytest.raises(ValueError, match="payload tree or entrypoint"):
        marketplace.rollback_module(
            activated[0][0]["moduleId"],
            requested_by="operator",
            reason="must reject changed prior tree",
        )
    first_entrypoint.write_bytes(first_original)

    active_entrypoint = (
        marketplace.module_root
        / activated[1][0]["moduleId"]
        / "versions"
        / "1.1.0"
        / "module"
        / "index.json"
    )
    active_entrypoint.write_bytes(b'{"runtimeTamper":true}')
    catalog = marketplace.installed_catalog()
    context = marketplace.active_context_snapshot()
    assert catalog["modules"][0]["state"] == "integrity-blocked"
    assert context["moduleCount"] == 0


def test_activation_transaction_recovers_after_current_pointer_commit(
    tmp_path: Path,
    monkeypatch,
) -> None:
    archive = _archive(tmp_path / "transaction.nymod")
    marketplace = _marketplace(tmp_path)
    manifest = _manifest(archive)
    receipt = _write_installed_target(marketplace, archive, manifest)
    marketplace.trust_publisher(manifest, approved_by="operator")
    plan = marketplace.build_oci_artifact_plan(
        manifest,
        archive,
        install_receipt=receipt,
    )
    staged = marketplace.stage_oci_activation(
        manifest,
        archive,
        plan["ociManifest"],
        security_evidence=plan["securityEvidence"],
        requested_by="operator",
    )
    real_atomic_write = marketplace_module.atomic_write_json
    interrupted = False

    def interrupt_after_current(path, payload, **kwargs):
        nonlocal interrupted
        if (
            Path(path).name == "staged.json"
            and payload.get("state") == "promoted"
            and not interrupted
        ):
            interrupted = True
            raise OSError("simulated interruption after current commit")
        return real_atomic_write(path, payload, **kwargs)

    monkeypatch.setattr(
        marketplace_module,
        "atomic_write_json",
        interrupt_after_current,
    )
    with pytest.raises(OSError, match="simulated interruption"):
        marketplace.activate_staged_oci(
            manifest["moduleId"],
            expected_oci_manifest_digest=staged["ociManifestDigest"],
            requested_by="operator",
        )
    monkeypatch.setattr(
        marketplace_module,
        "atomic_write_json",
        real_atomic_write,
    )

    recovered = marketplace.activate_staged_oci(
        manifest["moduleId"],
        expected_oci_manifest_digest=staged["ociManifestDigest"],
        requested_by="operator",
    )
    transaction = marketplace._read_json(
        marketplace.module_root
        / manifest["moduleId"]
        / "activation-transaction.json"
    )

    assert recovered["activated"] is True
    assert recovered["idempotent"] is True
    assert transaction["phase"] == "completed"
