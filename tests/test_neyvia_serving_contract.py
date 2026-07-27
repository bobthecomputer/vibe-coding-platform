from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.neyvia_application_contract import build_application_registry
from grant_agent.web_backend import FluxioWebBackend


class FakeMarketplace:
    def __init__(self, modules: list[dict]) -> None:
        self.modules = modules

    def installed_catalog(self) -> dict:
        return {"modules": self.modules}


def ecosystem_module(*, state: str, served_url: str) -> dict:
    return {
        "moduleId": "reader",
        "name": "Reader",
        "summary": "Read documents",
        "version": "1.0.0",
        "state": state,
        "runtime": {"servedUrl": served_url},
        "_manifest": {
            "moduleId": "reader",
            "name": "Reader",
            "surfaces": ["library"],
            "capabilities": [{"id": "document-reader", "name": "Document reader"}],
            "runtime": {"servedUrl": served_url},
        },
    }


class NeyviaServingContractTests(unittest.TestCase):
    def test_only_active_hosted_application_gets_safe_entry_point(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            active = build_application_registry(
                root,
                FakeMarketplace(
                    [ecosystem_module(state="active", served_url="https://apps.example/reader")]
                ),
            )
            inactive = build_application_registry(
                root,
                FakeMarketplace(
                    [ecosystem_module(state="installed", served_url="https://apps.example/reader")]
                ),
            )
            unsafe = build_application_registry(
                root,
                FakeMarketplace(
                    [ecosystem_module(state="active", served_url="file:///tmp/reader.html")]
                ),
            )

            self.assertEqual(
                active["ecosystemApplications"][0]["entryPointUrl"],
                "https://apps.example/reader",
            )
            self.assertIsNone(inactive["ecosystemApplications"][0]["entryPointUrl"])
            self.assertIsNone(unsafe["ecosystemApplications"][0]["entryPointUrl"])

    def test_registered_mission_artifact_gets_safe_url_and_media_type(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            artifact = root / ".agent_control" / "mission_artifacts" / "mission-1" / "report.pdf"
            artifact.parent.mkdir(parents=True)
            artifact.write_bytes(b"%PDF-1.4\n")
            backend = FluxioWebBackend(root, root)

            detail = backend._decorate_mission_artifacts(
                {"artifacts": [{"path": str(artifact), "label": "Report"}]}
            )
            row = detail["artifacts"][0]

            self.assertEqual(row["safeEndpoint"], "/api/artifact")
            self.assertEqual(row["mediaType"], "application/pdf")
            self.assertRegex(row["servedUrl"], r"^/api/artifact\?id=[a-f0-9]{24}$")

    def test_outside_file_never_receives_or_keeps_artifact_endpoint(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir) / "workspace"
            root.mkdir()
            outside = pathlib.Path(temp_dir) / "private.pdf"
            outside.write_bytes(b"%PDF-1.4\n")
            backend = FluxioWebBackend(root, root)

            detail = backend._decorate_mission_artifacts(
                {
                    "artifacts": [
                        {
                            "path": str(outside),
                            "servedUrl": "/api/artifact?id=000000000000000000000000",
                        }
                    ]
                }
            )

            self.assertEqual(detail["artifacts"][0]["servedUrl"], "")
            self.assertNotIn("safeEndpoint", detail["artifacts"][0])
            self.assertEqual(detail["artifacts"][0]["path"], str(outside))


if __name__ == "__main__":
    unittest.main()
