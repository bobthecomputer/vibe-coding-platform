from __future__ import annotations

import json
import hashlib
from pathlib import Path

import blake3
import pytest

from grant_agent.p2p_cache import P2PCacheService, _deployment_storage_path


def _service(
    tmp_path: Path,
    *,
    config_bytes: bytes | None = None,
) -> P2PCacheService:
    config = {
        "schema": "neyvia.p2p-cache-config/v1",
        "transport": {
            "name": "Iroh",
            "version": "1.0.3",
            "blobsVersion": "0.103.0",
            "docsVersion": "0.101.0",
            "gossipVersion": "0.101.0",
            "state": "sidecar-build-pending",
            "sidecarState": "not-installed",
            "executable": "",
            "stateRoot": str(tmp_path / "iroh-state"),
            "storeRoot": str(tmp_path / "iroh-store"),
            "commandTimeoutSeconds": 30,
            "relayPolicy": "private-first",
            "publicIpfsGateway": "optional-not-core",
        },
        "cache": {
            "root": str(tmp_path / "objects"),
            "hash": "blake3",
            "maxImportBytes": 1024 * 1024,
            "maxTextReadBytes": 128,
            "copyBufferBytes": 64,
            "verifyOnChangedMetadata": True,
        },
        "policy": {
            "importsWorkspaceOnly": True,
            "remoteFetchRequiresApprovedPeer": True,
            "remotePublishRequiresApproval": True,
            "publicDiscoveryDefault": False,
            "publicRelayDefault": False,
            "encryptedTransportRequired": True,
            "allowedKinds": ["context-chunk", "artifact", "index"],
            "peers": [],
        },
    }
    config_path = tmp_path / "cache.json"
    config_path.write_bytes(config_bytes or json.dumps(config).encode("utf-8"))
    return P2PCacheService(tmp_path, config_path=config_path)


def test_compatibility_is_honest_about_local_and_remote_state(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)

    snapshot = service.compatibility_snapshot()
    bootstrap = service.bootstrap()

    assert snapshot["transport"]["version"] == "1.0.3"
    assert snapshot["limitations"]["localCasImplemented"] is True
    assert snapshot["limitations"]["irohSidecarImplemented"] is True
    assert snapshot["limitations"]["remoteFetchImplemented"] is True
    assert snapshot["limitations"]["remoteFetchConfigured"] is False
    assert snapshot["transport"]["sidecarConfigured"] is False
    assert snapshot["transport"]["sidecarExecutablePresent"] is False
    assert snapshot["transport"]["sidecarHashMatch"] is False
    assert snapshot["transport"]["sidecarAvailable"] is False
    assert snapshot["policy"]["publicDiscoveryDefault"] is False
    assert bootstrap["objects"] == 0
    assert bootstrap["localLookupReady"] is True
    assert bootstrap["remoteLookupReady"] is False
    assert not service.index_path.exists()


def test_config_accepts_utf8_bom_without_changing_integrity_semantics(
    tmp_path: Path,
) -> None:
    config = {
        "schema": "neyvia.p2p-cache-config/v1",
        "transport": {"executable": "", "executableSha256": ""},
        "cache": {"root": str(tmp_path / "objects")},
        "policy": {},
    }
    service = _service(
        tmp_path,
        config_bytes=b"\xef\xbb\xbf" + json.dumps(config).encode("utf-8"),
    )

    assert service.compatibility_snapshot()["transport"]["sidecarAvailable"] is False


def test_deployment_storage_paths_anchor_relative_state_and_reject_escape(
    tmp_path: Path,
) -> None:
    anchored = _deployment_storage_path(
        tmp_path,
        "runtime/provider",
        ".agent_control/p2p_cache/provider",
    )

    assert anchored == (tmp_path / "runtime" / "provider").resolve()
    foreign = _deployment_storage_path(
        tmp_path,
        r"D:\Neyvia\state\provider-control",
        ".agent_control/p2p_cache/provider",
        _platform_name="posix",
    )
    assert foreign == (
        tmp_path / ".agent_control" / "p2p_cache" / "provider"
    ).resolve()
    with pytest.raises(RuntimeError, match="inside the control root"):
        _deployment_storage_path(
            tmp_path,
            "../outside",
            ".agent_control/p2p_cache/provider",
        )


def test_config_parse_failure_has_redacted_diagnostic(tmp_path: Path) -> None:
    config_path = tmp_path / "config-with-local-details.json"
    config_path.write_text('{"transport": {"secret": "D:\\\\private"}', encoding="utf-8")

    with pytest.raises(ValueError, match="P2P cache configuration is invalid") as exc:
        P2PCacheService(tmp_path, config_path=config_path)

    assert "private" not in str(exc.value)
    assert str(config_path) not in str(exc.value)


def test_sidecar_readiness_distinguishes_missing_hash_mismatch_and_valid_hash(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    sidecar = tmp_path / "neyvia-iroh-cache.exe"
    expected = hashlib.sha256(b"trusted-sidecar").hexdigest()
    service.config["transport"].update(
        {"executable": str(sidecar), "executableSha256": expected}
    )

    missing = service.compatibility_snapshot()
    assert missing["transport"]["sidecarConfigured"] is True
    assert missing["transport"]["sidecarExecutablePresent"] is False
    assert missing["transport"]["sidecarHashMatch"] is False
    assert missing["transport"]["sidecarAvailable"] is False
    assert missing["limitations"]["remoteFetchConfigured"] is False

    sidecar.write_bytes(b"unexpected-sidecar")
    mismatched = service.compatibility_snapshot()
    assert mismatched["transport"]["sidecarExecutablePresent"] is True
    assert mismatched["transport"]["sidecarHashMatch"] is False
    assert mismatched["transport"]["sidecarAvailable"] is False

    sidecar.write_bytes(b"trusted-sidecar")
    valid = service.compatibility_snapshot()
    assert valid["transport"]["sidecarConfigured"] is True
    assert valid["transport"]["sidecarExecutablePresent"] is True
    assert valid["transport"]["sidecarHashMatch"] is True
    assert valid["transport"]["sidecarAvailable"] is True
    assert valid["limitations"]["remoteFetchConfigured"] is False

    service.config["policy"]["peers"] = [{"peerRef": "peer.approved"}]
    configured = service.compatibility_snapshot()
    assert configured["limitations"]["remoteFetchConfigured"] is True
    assert service.bootstrap()["remoteLookupReady"] is True


def test_import_deduplicates_and_reads_bounded_local_context(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    source = tmp_path / "context.txt"
    source.write_text("fast context " * 30, encoding="utf-8")

    plan = service.plan_import(source, kind="context-chunk")
    first = service.import_object(plan, approved=True)
    second_plan = service.plan_import(source, kind="context-chunk")
    second = service.import_object(second_plan, approved=True)
    read = service.read_text(first["objectHash"], length=32)
    stats = service.stats()

    assert plan["algorithm"] == "blake3"
    assert plan["summary"]["networkRequired"] is False
    assert first["copied"] is True
    assert first["integrityVerified"] is True
    assert second["deduplicated"] is True
    assert read["text"].startswith("fast context")
    assert read["bytesRead"] == 32
    assert read["truncated"] is True
    assert read["networkUsed"] is False
    assert stats["summary"]["objects"] == 1
    assert stats["summary"]["pinned"] == 1


def test_import_requires_approval_and_rejects_changed_source(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    source = tmp_path / "artifact.bin"
    source.write_bytes(b"original")
    plan = service.plan_import(source)

    blocked = service.import_object(plan)
    source.write_bytes(b"changed")

    assert blocked["status"] == "approval_required"
    with pytest.raises(ValueError, match="changed"):
        service.import_object(plan, approved=True)
    assert not service.index_path.exists()


def test_plan_is_hash_bound_and_workspace_scoped(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    source = tmp_path / "source.txt"
    source.write_text("source", encoding="utf-8")
    plan = service.plan_import(source)
    changed = dict(plan)
    changed["kind"] = "module"

    with pytest.raises(ValueError, match="hash"):
        service.import_object(changed, approved=True)

    outside = tmp_path.parent / "outside-cache-source.txt"
    outside.write_text("outside", encoding="utf-8")
    try:
        with pytest.raises(ValueError, match="workspace"):
            service.plan_import(outside)
    finally:
        outside.unlink(missing_ok=True)


def test_changed_cache_object_is_reverified_and_fails_closed(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    source = tmp_path / "context.txt"
    source.write_text("trusted", encoding="utf-8")
    receipt = service.import_object(
        service.plan_import(source, kind="context-chunk"),
        approved=True,
    )
    target = service._object_path(receipt["objectHash"])
    target.write_text("tampered", encoding="utf-8")

    with pytest.raises(RuntimeError, match="integrity"):
        service.read_text(receipt["objectHash"])


def test_read_rejects_unbounded_or_invalid_requests(tmp_path: Path) -> None:
    service = _service(tmp_path)
    source = tmp_path / "context.txt"
    source.write_text("bounded", encoding="utf-8")
    receipt = service.import_object(
        service.plan_import(source, kind="context-chunk"),
        approved=True,
    )

    with pytest.raises(ValueError, match="between"):
        service.read_text(receipt["objectHash"], length=129)
    with pytest.raises(ValueError, match="BLAKE3"):
        service.read_text("not-a-hash")


def test_remote_fetch_is_hash_bound_allowlisted_and_admitted_atomically(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(tmp_path)
    payload = b"verified iroh cache object"
    digest = blake3.blake3(payload).hexdigest()
    sidecar = tmp_path / "neyvia-iroh-cache.exe"
    sidecar.write_bytes(b"test-sidecar")
    service.config["transport"]["executable"] = str(sidecar)
    service.config["transport"]["executableSha256"] = hashlib.sha256(
        b"test-sidecar"
    ).hexdigest()
    service.config["transport"]["sidecarState"] = "verified"
    service.config["policy"]["peers"] = [
        {
            "peerRef": "peer.test-provider",
            "endpointId": "a" * 64,
            "enabled": True,
            "offers": {digest: "blob-ticket-not-exposed-to-agent"},
        }
    ]

    captured: dict[str, object] = {}

    def fake_sidecar(request: dict[str, object]) -> dict[str, object]:
        captured.update(request)
        Path(str(request["destination"])).write_bytes(payload)
        return {
            "ok": True,
            "status": "fetched",
            "objectHash": digest,
            "integrityVerified": True,
        }

    monkeypatch.setattr(service, "_run_sidecar", fake_sidecar)
    plan = service.plan_fetch(
        digest,
        peer_ref="peer.test-provider",
        kind="context-chunk",
    )

    blocked = service.fetch_object(plan)
    receipt = service.fetch_object(plan, approved=True)
    text = service.read_text(digest)

    assert blocked["status"] == "approval_required"
    assert receipt["networkUsed"] is True
    assert receipt["integrityVerified"] is True
    assert receipt["providerEndpointIdExposed"] is False
    assert receipt["ticketExposed"] is False
    assert text["text"] == payload.decode()
    assert captured["ticket"] == "blob-ticket-not-exposed-to-agent"
    assert "ticket" not in plan
    assert "endpointId" not in plan


def test_remote_fetch_rejects_changed_offer_and_plan_tampering(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    digest = blake3.blake3(b"remote").hexdigest()
    service.config["policy"]["peers"] = [
        {
            "peerRef": "peer.test-provider",
            "endpointId": "b" * 64,
            "enabled": True,
            "offers": {digest: "original-offer"},
        }
    ]
    plan = service.plan_fetch(digest, peer_ref="peer.test-provider")
    changed_plan = dict(plan)
    changed_plan["pin"] = False

    with pytest.raises(ValueError, match="hash"):
        service.fetch_object(changed_plan, approved=True)

    service.config["policy"]["peers"][0]["offers"][digest] = "new-offer"
    with pytest.raises(ValueError, match="offer changed"):
        service.fetch_object(plan, approved=True)
