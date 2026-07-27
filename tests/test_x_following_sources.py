from __future__ import annotations

import hashlib
import json
import pathlib
import sys
import tempfile
import unittest
import urllib.parse

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.x_following_sources import (
    collect_following_digest_sources,
    fetch_following_accounts,
    normalize_x_handle,
    write_following_source_bundle,
)


def _profile(handle: str, *, protected: bool = False) -> dict:
    return {
        "type": "profile",
        "id": f"id-{handle}",
        "screen_name": handle,
        "name": handle.title(),
        "description": f"Profile for {handle}",
        "url": f"https://x.com/{handle}",
        "protected": protected,
        "followers": 10,
        "following": 20,
        "statuses": 30,
        "verification": {"verified": False},
    }


class XFollowingSourceTests(unittest.TestCase):
    def test_normalize_handle_rejects_non_x_username(self) -> None:
        self.assertEqual(normalize_x_handle("@PoleSoude"), "PoleSoude")
        with self.assertRaises(ValueError):
            normalize_x_handle("not/a/handle")

    def test_following_pagination_deduplicates_accounts_and_preserves_proof(self) -> None:
        calls: list[str] = []

        def fake_request(url: str, **_kwargs) -> dict:
            calls.append(url)
            query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            if query.get("cursor") == ["next-page"]:
                return {
                    "code": 200,
                    "results": [_profile("alice"), _profile("carol", protected=True)],
                    "cursor": {"bottom": None},
                }
            return {
                "code": 200,
                "results": [_profile("alice"), _profile("bob")],
                "cursor": {"bottom": "next-page"},
            }

        snapshot = fetch_following_accounts(
            "PoleSoude",
            max_accounts=10,
            request_json=fake_request,
        )

        self.assertEqual(snapshot["accountCount"], 3)
        self.assertEqual([item["screenName"] for item in snapshot["accounts"]], ["alice", "bob", "carol"])
        self.assertFalse(snapshot["truncated"])
        self.assertFalse(snapshot["nextCursorAvailable"])
        self.assertEqual(snapshot["paginationStopReason"], "exhausted")
        self.assertEqual(snapshot["authentication"], "none")
        self.assertEqual(snapshot["cost"], "free_no_key")
        self.assertEqual(len(calls), 2)

    def test_collects_public_folo_timelines_and_writes_hashed_artifacts(self) -> None:
        def fake_request(url: str, **_kwargs) -> dict:
            parsed = urllib.parse.urlparse(url)
            if parsed.netloc == "api.fxtwitter.com":
                return {
                    "code": 200,
                    "results": [_profile("alice"), _profile("private_user", protected=True)],
                    "cursor": {"bottom": None},
                }
            query = urllib.parse.parse_qs(parsed.query)
            feed_url = query["url"][0]
            handle = feed_url.rsplit("/", 1)[-1]
            return {
                "code": 0,
                "data": {
                    "feed": {
                        "title": f"Twitter @{handle}",
                        "siteUrl": f"https://x.com/{handle}",
                        "checkedAt": "2026-07-11T20:00:00Z",
                        "errorMessage": None,
                    },
                    "entries": [
                        {
                            "title": "Useful post",
                            "url": f"https://x.com/{handle}/status/1",
                            "publishedAt": "2026-07-11T19:00:00Z",
                            "author": handle,
                        }
                    ],
                },
            }

        bundle = collect_following_digest_sources(
            "PoleSoude",
            max_accounts=10,
            posts_per_account=2,
            workers=2,
            request_json=fake_request,
        )

        self.assertEqual(bundle["summary"]["followingAccounts"], 2)
        self.assertEqual(bundle["summary"]["protectedAccounts"], 1)
        self.assertEqual(bundle["summary"]["timelinesSucceeded"], 1)
        self.assertEqual(bundle["summary"]["postsCollected"], 1)

        with tempfile.TemporaryDirectory() as temp_dir:
            receipt = write_following_source_bundle(bundle, pathlib.Path(temp_dir))
            manifest_path = pathlib.Path(receipt["manifestPath"])
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["status"], "collected")
            for artifact in manifest["artifacts"]:
                artifact_path = pathlib.Path(temp_dir) / artifact["path"]
                self.assertEqual(
                    hashlib.sha256(artifact_path.read_bytes()).hexdigest(),
                    artifact["sha256"],
                )


if __name__ == "__main__":
    unittest.main()
