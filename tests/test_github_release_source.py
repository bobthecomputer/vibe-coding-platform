"""Tests for resolving marketplace applications from GitHub releases.

Runs entirely against local fixtures — no network — by injecting the fetcher.
The properties under test are mostly refusals: what the module declines to
claim when it cannot see clearly.
"""

from __future__ import annotations

import hashlib
import json
import urllib.error

import pytest

from grant_agent import github_release_source as ghr


def fixture_fetch(payload, *, calls=None):
    """A fetcher that returns canned metadata and records that it was called."""

    def _fetch(url, *, token=None, timeout=0, max_bytes=0):
        if calls is not None:
            calls.append(url)
        return json.dumps(payload).encode("utf-8")

    return _fetch


RELEASES = [
    {
        "tag_name": "v2.1.0",
        "name": "Video Workspace 2.1.0",
        "draft": False,
        "prerelease": False,
        "published_at": "2026-07-20T10:00:00Z",
        "body": "Adds proxy generation.",
        "assets": [
            {
                "name": "video-workspace-2.1.0-windows-x64.zip",
                "size": 4096,
                "browser_download_url": "https://example.invalid/windows.zip",
            },
            {
                "name": "video-workspace-2.1.0-windows-x64.zip.sha256",
                "size": 64,
                "browser_download_url": "https://example.invalid/windows.zip.sha256",
            },
        ],
    },
    {
        "tag_name": "v2.2.0-rc1",
        "draft": False,
        "prerelease": True,
        "assets": [],
    },
    {
        "tag_name": "v3.0.0",
        "draft": True,  # unpublished work
        "prerelease": False,
        "assets": [],
    },
]


# --- reference parsing ------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [
        "bobthecomputer/neyvia",
        "https://github.com/bobthecomputer/neyvia",
        "https://github.com/bobthecomputer/neyvia.git",
        "git@github.com:bobthecomputer/neyvia.git",
    ],
)
def test_github_references_are_recognised_in_every_common_form(value):
    source = ghr.parse_github_ref(value)
    assert source is not None
    assert source.slug == "bobthecomputer/neyvia"


@pytest.mark.parametrize("value", ["", None, "not-a-ref", "https://example.com/thing"])
def test_non_github_references_are_declined_rather_than_guessed(value):
    # A non-GitHub manifest must flow through the ordinary registry path.
    assert ghr.parse_github_ref(value) is None


# --- release selection ------------------------------------------------------


def test_draft_releases_are_never_offered():
    chosen = ghr.select_release(RELEASES, channel=ghr.CHANNEL_STABLE)
    assert chosen["tag_name"] == "v2.1.0"
    assert all(
        ghr.select_release([release], channel=ghr.CHANNEL_STABLE) is None
        for release in RELEASES
        if release.get("draft")
    )


def test_stable_channel_excludes_prereleases():
    stable_only = [release for release in RELEASES if not release.get("draft")]
    chosen = ghr.select_release(stable_only, channel=ghr.CHANNEL_STABLE)
    assert chosen["tag_name"] == "v2.1.0"


def test_versions_compare_regardless_of_v_prefix():
    assert ghr.normalize_version("v2.1.0") == ghr.normalize_version("2.1.0") == "2.1.0"


def test_platform_asset_selection_and_checksum_pairing():
    release = RELEASES[0]
    asset = ghr.select_platform_asset(release, platform_tag="windows-x64")
    assert asset["name"].endswith(".zip")

    checksum = ghr.find_checksum_for(release, asset)
    assert checksum is not None and checksum["name"].endswith(".sha256")

    assert ghr.select_platform_asset(release, platform_tag="linux-arm64") is None


# --- update checking --------------------------------------------------------


def test_update_check_downloads_metadata_only():
    calls = []
    result = ghr.check_for_update(
        "2.0.0",
        ghr.GitHubSource("acme", "video"),
        platform_tag="windows-x64",
        fetch=fixture_fetch(RELEASES, calls=calls),
    )

    assert result["state"] == "update_available"
    assert result["latestVersion"] == "2.1.0"
    # The promise that matters: checking never pulls the package.
    assert result["downloadedBytes"] == 0
    assert len(calls) == 1
    assert calls[0].endswith("/releases")


def test_matching_version_reports_current():
    result = ghr.check_for_update(
        "v2.1.0",
        ghr.GitHubSource("acme", "video"),
        platform_tag="windows-x64",
        fetch=fixture_fetch(RELEASES),
    )
    assert result["state"] == "current"


def test_newer_installed_version_is_current_and_never_offered_a_downgrade():
    result = ghr.check_for_update(
        "2.2.0",
        ghr.GitHubSource("acme", "video"),
        platform_tag="windows-x64",
        fetch=fixture_fetch(RELEASES),
    )

    assert result["state"] == "current"
    assert "no downgrade" in result["detail"]


def test_versions_with_unknown_order_are_not_guessed_as_updates():
    releases = [{**RELEASES[0], "tag_name": "nightly-main"}]
    result = ghr.check_for_update(
        "local-build",
        ghr.GitHubSource("acme", "video"),
        platform_tag="windows-x64",
        fetch=fixture_fetch(releases),
    )

    assert result["state"] == "unknown"
    assert "could not safely order" in result["detail"]


def test_a_failed_check_is_unknown_and_never_up_to_date():
    # The critical distinction: an unreachable registry has not established
    # that the user is current. Reporting "current" here is how a fix never lands.
    def failing_fetch(url, *, token=None, timeout=0, max_bytes=0):
        raise urllib.error.URLError("offline")

    result = ghr.check_for_update(
        "2.0.0", ghr.GitHubSource("acme", "video"), fetch=failing_fetch
    )
    assert result["state"] == "unknown"
    assert result["state"] != "current"
    assert "not the same as there being no update" in result["detail"]


def test_rate_limiting_is_reported_as_unknown_with_its_cause():
    def limited_fetch(url, *, token=None, timeout=0, max_bytes=0):
        raise urllib.error.HTTPError(url, 403, "rate limited", {}, None)

    result = ghr.check_for_update(
        "2.0.0", ghr.GitHubSource("acme", "video"), fetch=limited_fetch
    )
    assert result["state"] == "unknown"
    assert "rate limit" in result["detail"]


def test_a_release_without_an_artifact_for_this_platform_is_not_offered():
    # Offering it would produce an install that cannot succeed.
    result = ghr.check_for_update(
        "2.0.0",
        ghr.GitHubSource("acme", "video"),
        platform_tag="linux-arm64",
        fetch=fixture_fetch(RELEASES),
    )
    assert result["state"] == "unknown"
    assert "no artifact for linux-arm64" in result["detail"]


# --- download and verification ---------------------------------------------


class FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload
        self._offset = 0

    def read(self, size: int = -1) -> bytes:
        chunk = self._payload[self._offset : self._offset + size]
        self._offset += len(chunk)
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class FailingResponse(FakeResponse):
    def read(self, size: int = -1) -> bytes:
        if self._offset:
            raise OSError("simulated interrupted download")
        return super().read(min(size, 4))


def test_download_verifies_the_publisher_checksum(tmp_path):
    body = b"a plausible module archive"
    expected = hashlib.sha256(body).hexdigest()
    asset = {"name": "mod.zip", "size": len(body), "browser_download_url": "https://x.invalid/mod.zip"}

    result = ghr.download_asset(
        asset,
        tmp_path / "mod.zip",
        expected_sha256=expected,
        opener=lambda: FakeResponse(body),
    )

    assert result["verified"] is True
    assert result["sha256"] == expected
    assert (tmp_path / "mod.zip").read_bytes() == body


def test_a_corrupted_download_is_discarded_not_staged(tmp_path):
    asset = {"name": "mod.zip", "browser_download_url": "https://x.invalid/mod.zip"}

    with pytest.raises(ghr.GitHubReleaseError, match="Checksum mismatch"):
        ghr.download_asset(
            asset,
            tmp_path / "mod.zip",
            expected_sha256="0" * 64,
            opener=lambda: FakeResponse(b"tampered"),
        )

    # The bad file must not be left behind for a later step to pick up.
    assert not (tmp_path / "mod.zip").exists()


def test_an_unverifiable_download_is_labelled_rather_than_assumed_good(tmp_path):
    asset = {"name": "mod.zip", "browser_download_url": "https://x.invalid/mod.zip"}
    result = ghr.download_asset(
        asset, tmp_path / "mod.zip", opener=lambda: FakeResponse(b"unchecked")
    )

    assert result["verified"] is False
    assert "could not be verified" in result["detail"]


def test_a_size_mismatch_is_surfaced_as_a_warning(tmp_path):
    asset = {"name": "mod.zip", "size": 999, "browser_download_url": "https://x.invalid/mod.zip"}
    result = ghr.download_asset(
        asset, tmp_path / "mod.zip", opener=lambda: FakeResponse(b"short")
    )
    assert "declared 999 bytes" in result["warning"]


def test_interrupted_download_preserves_previous_valid_target(tmp_path):
    target = tmp_path / "mod.zip"
    target.write_bytes(b"previous-valid-package")
    asset = {
        "name": "mod.zip",
        "browser_download_url": "https://x.invalid/mod.zip",
    }

    with pytest.raises(ghr.GitHubReleaseError, match="simulated interrupted"):
        ghr.download_asset(
            asset,
            target,
            opener=lambda: FailingResponse(b"replacement-package"),
        )

    assert target.read_bytes() == b"previous-valid-package"
    assert not list(tmp_path.glob("*.partial"))
