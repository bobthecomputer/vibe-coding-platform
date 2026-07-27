from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from grant_agent.p2p_cache import P2PCacheService
from grant_agent.p2p_provider import P2PProviderService


def _provider(tmp_path: Path) -> P2PProviderService:
    executable = tmp_path / "neyvia-iroh-cache.exe"
    executable.write_bytes(b"test-sidecar")
    config = {
        "schema": "neyvia.p2p-cache-config/v1",
        "transport": {
            "name": "Iroh",
            "version": "1.0.3",
            "blobsVersion": "0.103.0",
            "sidecarState": "verified",
            "executable": str(executable),
            "executableSha256": hashlib.sha256(
                executable.read_bytes()
            ).hexdigest(),
            "stateRoot": str(tmp_path / "transport-state"),
            "storeRoot": str(tmp_path / "transport-store"),
        },
        "cache": {
            "root": str(tmp_path / "objects"),
            "hash": "blake3",
            "maxImportBytes": 1024 * 1024,
            "maxTextReadBytes": 4096,
            "copyBufferBytes": 64,
            "verifyOnChangedMetadata": True,
        },
        "provider": {
            "stateRoot": str(tmp_path / "provider-control"),
            "manifestPath": str(tmp_path / "provider-manifest.json"),
            "offersPath": str(tmp_path / "provider-offers.json"),
            "identityStateRoot": str(tmp_path / "provider-identity"),
            "blobStoreRoot": str(tmp_path / "provider-store"),
            "healthPort": 17875,
            "startupTimeoutSeconds": 2,
            "stopTimeoutSeconds": 2,
        },
        "policy": {
            "importsWorkspaceOnly": True,
            "remoteFetchRequiresApprovedPeer": True,
            "remotePublishRequiresApproval": True,
            "publicDiscoveryDefault": False,
            "publicRelayDefault": False,
            "encryptedTransportRequired": True,
            "allowedKinds": [
                "context-chunk",
                "artifact",
                "module",
                "package",
                "model",
                "index",
            ],
            "peers": [
                {
                    "peerRef": "peer.allowed",
                    "endpointId": "a" * 64,
                    "enabled": True,
                    "offers": {},
                }
            ],
        },
    }
    config_path = tmp_path / "p2p-cache.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    return P2PProviderService(tmp_path, config_path=config_path)


def _import(provider: P2PProviderService, name: str, content: bytes) -> str:
    source = provider.root / name
    source.write_bytes(content)
    cache = P2PCacheService(
        provider.root,
        config_path=provider.cache.config_path,
    )
    receipt = cache.import_object(cache.plan_import(source), approved=True)
    return str(receipt["objectHash"])


class _FakeManagedService:
    states: dict[str, str] = {}
    fail_manifest_hash = ""
    starts: list[str] = []
    stops: list[str] = []

    def __init__(self, spec: Any) -> None:
        self.spec = spec
        self.manifest_hash = str(spec.health_expected["manifestHash"])

    @classmethod
    def reset(cls) -> None:
        cls.states = {}
        cls.fail_manifest_hash = ""
        cls.starts = []
        cls.stops = []

    def status(self) -> dict[str, Any]:
        status = self.states.get(self.manifest_hash, "stopped")
        return {
            "status": status,
            "healthy": status == "running",
        }

    def start(self) -> dict[str, Any]:
        self.starts.append(self.manifest_hash)
        if self.manifest_hash == self.fail_manifest_hash:
            raise RuntimeError("synthetic provider start failure")
        manifest = json.loads(
            Path(self.spec.argv[1]).read_text(encoding="utf-8")
        )
        offers = {
            "schema": "neyvia.iroh-provider-offers/v1",
            "manifestHash": self.manifest_hash,
            "endpointId": "b" * 64,
            "offers": [
                {
                    "objectHash": source["objectHash"],
                    "ticket": f"opaque-{source['objectHash']}",
                }
                for source in manifest["sources"]
            ],
            "active": True,
            "credentialMaterial": True,
        }
        Path(manifest["offersPath"]).write_text(
            json.dumps(offers),
            encoding="utf-8",
        )
        self.states[self.manifest_hash] = "running"
        return {"status": "running", "healthy": True}

    def stop(self) -> dict[str, Any]:
        self.stops.append(self.manifest_hash)
        self.states[self.manifest_hash] = "stopped"
        return {"status": "stopped", "healthy": False}


@pytest.fixture(autouse=True)
def _reset_fake_service() -> None:
    _FakeManagedService.reset()


def test_publication_plan_is_approval_gated_and_opaque(tmp_path: Path) -> None:
    provider = _provider(tmp_path)
    digest = _import(provider, "context.bin", b"private context")

    plan = provider.plan_publication(
        [digest],
        peer_refs=["peer.allowed"],
    )
    blocked = provider.apply_publication(plan)
    serialized = json.dumps(plan)

    assert plan["action"] == "activate"
    assert plan["summary"]["objectCount"] == 1
    assert blocked["status"] == "approval_required"
    assert '"endpointId":' not in serialized
    assert '"ticket":' not in serialized
    assert not provider.manifest_path.exists()


def test_activation_and_stop_are_sanitized_and_receipted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "grant_agent.p2p_provider.ManagedLocalService",
        _FakeManagedService,
    )
    provider = _provider(tmp_path)
    digest = _import(provider, "artifact.bin", b"published bytes")
    plan = provider.plan_publication(
        [digest],
        peer_refs=["peer.allowed"],
    )

    receipt = provider.apply_publication(plan, approved=True)
    status = provider.status()
    offers = provider.read_offers_for_broker()
    stop_plan = provider.plan_publication([], peer_refs=[])
    stopped = provider.apply_publication(stop_plan, approved=True)
    serialized = json.dumps(
        {
            "receipt": receipt,
            "status": status,
            "receipts": provider.receipts(),
        }
    )

    assert receipt["status"] == "active"
    assert status["healthy"] is True
    assert status["summary"]["offersReady"] is True
    assert offers["endpointId"] == "b" * 64
    assert offers["offers"][0]["objectHash"] == digest
    assert stopped["status"] == "stopped"
    assert provider.status()["active"] is False
    assert '"endpointId":' not in serialized
    assert '"ticket":' not in serialized
    manifest = json.loads(provider.manifest_path.read_text(encoding="utf-8"))
    assert manifest["allowedPeers"] == ["a" * 64]
    assert manifest["sources"][0]["objectHash"] == digest


def test_tampered_plan_and_changed_object_fail_closed(tmp_path: Path) -> None:
    provider = _provider(tmp_path)
    digest = _import(provider, "artifact.bin", b"original")
    plan = provider.plan_publication(
        [digest],
        peer_refs=["peer.allowed"],
    )
    tampered = dict(plan)
    tampered["peerRefs"] = []

    with pytest.raises(ValueError, match="hash"):
        provider.apply_publication(tampered, approved=True)

    provider.cache._object_path(digest).write_bytes(b"tampered")
    with pytest.raises(RuntimeError, match="integrity"):
        provider.apply_publication(plan, approved=True)


def test_failed_reload_restores_previous_manifest_and_service(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "grant_agent.p2p_provider.ManagedLocalService",
        _FakeManagedService,
    )
    provider = _provider(tmp_path)
    first = _import(provider, "first.bin", b"first")
    second = _import(provider, "second.bin", b"second")
    provider.apply_publication(
        provider.plan_publication(
            [first],
            peer_refs=["peer.allowed"],
        ),
        approved=True,
    )
    old_state = provider.publication_state_path.read_bytes()
    old_manifest = provider.manifest_path.read_bytes()
    reload_plan = provider.plan_publication(
        [first, second],
        peer_refs=["peer.allowed"],
    )
    next_manifest = provider._build_manifest(
        [dict(item) for item in reload_plan["objects"]],
        [provider.cache._peer("peer.allowed")],
    )
    _FakeManagedService.fail_manifest_hash = str(
        next_manifest["manifestHash"]
    )

    with pytest.raises(RuntimeError, match="synthetic"):
        provider.apply_publication(reload_plan, approved=True)

    restored = provider.status()
    assert provider.publication_state_path.read_bytes() == old_state
    assert provider.manifest_path.read_bytes() == old_manifest
    assert restored["active"] is True
    assert restored["healthy"] is True
    assert restored["objects"] == [first]
