from __future__ import annotations

import json
import pathlib
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.sdk import (
    FluxioClient,
    build_app_manifest,
    build_solantir_manifest,
    get_install_profile_catalog,
    plan_install_profile,
)
from grant_agent.app_capability_standard import SCHEMA_VERSION


class _FakeHttpResponse:
    def __init__(self, payload: dict, headers: dict[str, str] | None = None) -> None:
        self.payload = payload
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


class FluxioSdkTests(unittest.TestCase):
    @mock.patch("grant_agent.sdk.urllib.request.urlopen")
    def test_client_logs_in_and_dispatches_runtime_lane_cycle(self, urlopen_mock: mock.Mock) -> None:
        urlopen_mock.side_effect = [
            _FakeHttpResponse(
                {"ok": True, "data": {"user": "admin"}},
                {"Set-Cookie": "fluxio_session=abc123; Path=/"},
            ),
            _FakeHttpResponse(
                {"ok": True, "data": {"status": "passed", "cycleId": "cycle-sdk"}},
            ),
        ]
        client = FluxioClient(
            "http://127.0.0.1:47880",
            username="admin",
            password="pw",
            timeout_seconds=5,
        )

        result = client.runtime_lane_cycle(
            "Plan, execute, verify Solantir inventory enrichment.",
            route_overrides=[
                {"role": "planner", "runtimeId": "hermes", "provider": "openai-codex", "model": "gpt-5.5"},
                {"role": "executor", "runtimeId": "opencode", "provider": "openrouter", "model": "glm-5.2"},
            ],
            app_context={"apps": [{"appId": "solantir"}]},
        )

        self.assertEqual(result["status"], "passed")
        self.assertEqual(urlopen_mock.call_count, 2)
        backend_request = urlopen_mock.call_args.args[0]
        self.assertEqual(backend_request.headers["Cookie"], "fluxio_session=abc123")
        payload = json.loads(backend_request.data.decode("utf-8"))
        self.assertEqual(payload["command"], "run_runtime_lane_cycle_command")
        self.assertEqual(payload["payload"]["routeOverrides"][1]["runtimeId"], "opencode")

    def test_build_app_manifest_creates_standard_capability_manifest(self) -> None:
        manifest = build_app_manifest(
            app_id="solantir-interior",
            name="Solantir Interior",
            description="Interior project workspace",
            endpoint="http://127.0.0.1:9010/",
            tasks=[
                {
                    "task_id": "enrich_room",
                    "label": "Enrich Room",
                    "description": "Generate room metadata from project context.",
                    "requires_approval": True,
                }
            ],
            context_surfaces=[
                {
                    "surface_id": "rooms",
                    "label": "Rooms",
                    "description": "Room catalog and measurements.",
                    "access": "read",
                }
            ],
            action_hooks=[
                {
                    "hook_id": "write_suggestion",
                    "label": "Write Suggestion",
                    "description": "Store an AI suggestion.",
                    "mutability": "write",
                }
            ],
        )

        self.assertEqual(manifest["schema_version"], SCHEMA_VERSION)
        self.assertEqual(manifest["app_id"], "solantir-interior")
        self.assertEqual(manifest["bridge"]["endpoint"], "http://127.0.0.1:9010")
        self.assertEqual(manifest["tasks"][0]["requires_approval"], True)
        self.assertEqual(manifest["action_hooks"][0]["hook_id"], "write_suggestion")

    @mock.patch("grant_agent.sdk.urllib.request.urlopen")
    def test_solantir_intelligence_cycle_sends_routes_and_app_context(self, urlopen_mock: mock.Mock) -> None:
        urlopen_mock.return_value = _FakeHttpResponse(
            {"ok": True, "data": {"status": "ready", "missionId": "mission-solantir"}}
        )
        client = FluxioClient("http://127.0.0.1:47880", timeout_seconds=5)

        result = client.solantir_intelligence_cycle(
            "Verify Solantir feed, camera, preview, and DR behavior.",
            workspace_path="Y:/projects/solantir-mindtower-fusion/Solantir",
        )

        self.assertEqual(result["missionId"], "mission-solantir")
        backend_request = urlopen_mock.call_args.args[0]
        payload = json.loads(backend_request.data.decode("utf-8"))
        self.assertEqual(payload["command"], "run_runtime_lane_cycle_command")
        self.assertEqual(payload["payload"]["workspacePath"], "Y:/projects/solantir-mindtower-fusion/Solantir")
        self.assertEqual(payload["payload"]["routeOverrides"][0]["model"], "gpt-5.5")
        self.assertEqual(payload["payload"]["routeOverrides"][1]["model"], "glm-5.2")
        self.assertEqual(payload["payload"]["routeOverrides"][2]["role"], "verifier")
        self.assertEqual(payload["payload"]["appContext"]["apps"][0]["appId"], "solantir-terminal")
        self.assertTrue(payload["payload"]["appContext"]["deliveryReceipts"]["requested"])
        self.assertIn("Do not store raw social credentials", payload["payload"]["instructions"])

    @mock.patch("grant_agent.sdk.urllib.request.urlopen")
    def test_module_sdk_bindings_dispatch_only_typed_backend_workflows(
        self, urlopen_mock: mock.Mock
    ) -> None:
        urlopen_mock.side_effect = [
            _FakeHttpResponse(
                {"ok": True, "data": {"schema": "neyvia.installed-module-catalog/v1"}}
            ),
            _FakeHttpResponse(
                {"ok": True, "data": {"schema": "neyvia.module-manifest/v1", "valid": True}}
            ),
            _FakeHttpResponse(
                {"ok": True, "data": {"schema": "neyvia.module-package-inspection/v2"}}
            ),
            _FakeHttpResponse(
                {"ok": True, "data": {"schema": "neyvia.module-install-plan/v2"}}
            ),
        ]
        client = FluxioClient("http://127.0.0.1:47880", timeout_seconds=5)
        manifest = {"schema": "neyvia.module-manifest/v1"}

        catalog = client.module_catalog()
        validation = client.validate_module_manifest(manifest)  # type: ignore[arg-type]
        inspection = client.inspect_module_package(  # type: ignore[arg-type]
            manifest,
            "packages/reference.nymod",
        )
        plan = client.plan_module_install(
            manifest,  # type: ignore[arg-type]
            "packages/reference.nymod",
            current_version="1.0.0",
        )

        self.assertEqual(catalog["schema"], "neyvia.installed-module-catalog/v1")
        self.assertTrue(validation["valid"])
        self.assertEqual(inspection["schema"], "neyvia.module-package-inspection/v2")
        self.assertEqual(plan["schema"], "neyvia.module-install-plan/v2")
        payloads = [
            json.loads(call.args[0].data.decode("utf-8"))
            for call in urlopen_mock.call_args_list
        ]
        self.assertEqual(
            [payload["command"] for payload in payloads],
            [
                "get_installed_module_catalog_command",
                "validate_module_manifest_command",
                "inspect_module_package_command",
                "plan_module_install_command",
            ],
        )
        self.assertEqual(
            payloads[-1]["payload"],
            {
                "manifest": manifest,
                "archivePath": "packages/reference.nymod",
                "currentVersion": "1.0.0",
            },
        )

    @mock.patch("grant_agent.sdk.urllib.request.urlopen")
    def test_record_delivery_receipt_dispatches_backend_command(self, urlopen_mock: mock.Mock) -> None:
        urlopen_mock.return_value = _FakeHttpResponse(
            {"ok": True, "data": {"status": "delivered", "receiptId": "receipt-dr"}}
        )
        client = FluxioClient("http://127.0.0.1:47880", timeout_seconds=5)

        result = client.record_delivery_receipt(
            mission_id="mission-solantir",
            event_kind="solantir.verification.completed",
            event_message="Checks completed.",
            origin_runtime="hermes",
            origin_provider="openai-codex",
            origin_model="gpt-5.5",
        )

        self.assertEqual(result["receiptId"], "receipt-dr")
        backend_request = urlopen_mock.call_args.args[0]
        payload = json.loads(backend_request.data.decode("utf-8"))
        self.assertEqual(payload["command"], "record_delivery_receipt_command")
        self.assertEqual(payload["payload"]["missionId"], "mission-solantir")
        self.assertEqual(payload["payload"]["originModel"], "gpt-5.5")

    def test_build_solantir_manifest_exposes_feed_and_dr_surfaces(self) -> None:
        manifest = build_solantir_manifest(
            workspace_root="Y:/projects/solantir-mindtower-fusion/Solantir",
        )

        self.assertEqual(manifest["app_id"], "solantir-terminal")
        self.assertEqual(manifest["bridge"]["transport"], "workspace_bridge")
        self.assertIn("delivery.receipt", manifest["permissions"])
        self.assertIn("intelligence-feeds", {item["surface_id"] for item in manifest["context_surfaces"]})
        self.assertIn("verify-feeds", {item["hook_id"] for item in manifest["action_hooks"]})
        self.assertTrue(manifest["ui_hints"]["verificationLoop"])

    def test_install_profile_helpers_expose_truthful_composition(self) -> None:
        root = pathlib.Path(__file__).resolve().parents[1]
        catalog = get_install_profile_catalog(workspace_root=root)
        plan = plan_install_profile("recommended", workspace_root=root)

        self.assertEqual(catalog["summary"]["corePackages"], 9)
        self.assertEqual(plan["profileId"], "recommended")
        self.assertFalse(plan["executionAllowed"])


if __name__ == "__main__":
    unittest.main()
