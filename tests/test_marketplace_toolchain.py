from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from grant_agent.marketplace_toolchain import (
    MarketplaceToolchainUpdateManager,
)


class _Response:
    def __init__(self, payload: dict[str, object]) -> None:
        self.status = 200
        self._body = json.dumps(payload).encode("utf-8")

    def __enter__(self) -> "_Response":
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def read(self, _limit: int) -> bytes:
        return self._body


def _manager(tmp_path: Path) -> MarketplaceToolchainUpdateManager:
    executable = tmp_path / "alpha.exe"
    executable.write_bytes(b"verified-alpha-tool")
    digest = hashlib.sha256(executable.read_bytes()).hexdigest()
    config = {
        "schema": "neyvia.marketplace-toolchain/v1",
        "policy": {
            "stableReleasesOnly": True,
            "updateCheckTtlSeconds": 21_600,
            "candidateActivation": "signed-neyvia-release",
        },
        "tools": {
            "alpha": {
                "version": "1.2.3",
                "path": str(executable),
                "executableSha256": digest,
                "update": {
                    "repository": "example/alpha",
                    "tagPrefix": "v",
                    "assetTemplate": "alpha_{version}_windows_amd64.zip",
                    "maxDownloadBytes": 1000,
                },
            },
            "platform": {
                "version": "platform-current",
                "path": "auto",
                "executableSha256": "dynamic-platform-update",
            },
        },
    }
    config_path = tmp_path / "toolchain.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    return MarketplaceToolchainUpdateManager(
        tmp_path,
        toolchain_path=config_path,
        cache_path=tmp_path / "latest.json",
    )


def test_toolchain_integrity_streams_and_verifies_pinned_binaries(
    tmp_path: Path,
) -> None:
    result = _manager(tmp_path).local_integrity()

    assert result["healthy"] is True
    assert result["invalidTools"] == []
    assert result["tools"]["alpha"]["hashVerified"] is True
    assert result["tools"]["platform"]["state"] == "platform-managed"


def test_update_discovery_binds_exact_official_asset_digest_and_caches(
    tmp_path: Path,
    monkeypatch,
) -> None:
    release = {
        "tag_name": "v1.2.4",
        "draft": False,
        "prerelease": False,
        "html_url": "https://github.com/example/alpha/releases/tag/v1.2.4",
        "published_at": "2026-07-24T00:00:00Z",
        "assets": [
            {
                "name": "alpha_1.2.4_windows_amd64.zip",
                "size": 500,
                "digest": "sha256:" + ("a" * 64),
                "browser_download_url": (
                    "https://github.com/example/alpha/releases/download/"
                    "v1.2.4/alpha_1.2.4_windows_amd64.zip"
                ),
            }
        ],
    }
    calls = 0

    def fake_urlopen(*_args: object, **_kwargs: object) -> _Response:
        nonlocal calls
        calls += 1
        return _Response(release)

    monkeypatch.setattr(
        "grant_agent.marketplace_toolchain.urllib.request.urlopen",
        fake_urlopen,
    )
    manager = _manager(tmp_path)

    first = manager.check_latest(force=True)
    future = time.time() + 2
    os.utime(manager.cache_path, (future, future))
    second = manager.check_latest()

    assert calls == 1
    assert first["summary"] == {
        "checked": 1,
        "current": 0,
        "updatesAvailable": 1,
        "errors": 0,
    }
    assert first["tools"]["alpha"]["candidate"]["assetSha256"] == "a" * 64
    assert first["activationPolicy"] == "signed-neyvia-release"
    assert second["cache"] == "hit"


def test_update_discovery_fails_closed_without_release_asset_digest(
    tmp_path: Path,
    monkeypatch,
) -> None:
    release = {
        "tag_name": "v1.2.4",
        "draft": False,
        "prerelease": False,
        "assets": [
            {
                "name": "alpha_1.2.4_windows_amd64.zip",
                "size": 500,
                "digest": None,
                "browser_download_url": (
                    "https://github.com/example/alpha/releases/download/"
                    "v1.2.4/alpha_1.2.4_windows_amd64.zip"
                ),
            }
        ],
    }
    monkeypatch.setattr(
        "grant_agent.marketplace_toolchain.urllib.request.urlopen",
        lambda *_args, **_kwargs: _Response(release),
    )

    result = _manager(tmp_path).check_latest(force=True)

    assert result["summary"]["errors"] == 1
    assert result["tools"]["alpha"]["state"] == "check-failed"
    assert "no valid SHA-256 digest" in result["tools"]["alpha"]["error"]
