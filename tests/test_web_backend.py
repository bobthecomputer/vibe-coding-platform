from __future__ import annotations

from dataclasses import dataclass
import hashlib
import pathlib
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent import web_backend
from grant_agent.web_backend import (
    FluxioWebBackend,
    MISSION_ACTION_TIMEOUT_SECONDS,
    MISSION_START_TIMEOUT_SECONDS,
    OpenAICodexOAuthSession,
    MiniMaxOAuthSession,
    _browser_click_probe_page,
    _clean_terminal_text,
    _platform_path_for_windows_drive,
    _provider_delegation_readiness,
    _run_process_capture,
    add_or_reset_admin_user,
    make_handler,
)
from grant_agent.real_agent_proof import build_real_agent_proof_status, proof_receipt_cache_path, proof_report_index_path


class FluxioWebBackendTests(unittest.TestCase):
    def test_openclaw_codex_route_uses_native_app_server_model_id(self) -> None:
        self.assertEqual(
            web_backend._chat_model_id("openai-codex", "gpt-5.6-sol"),
            "codex/gpt-5.6-sol",
        )
        self.assertEqual(
            web_backend._chat_model_id("codex", "openai/gpt-5.6-sol"),
            "codex/gpt-5.6-sol",
        )

    def test_openclaw_plain_text_image_receipt_proves_codex_oauth_route(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            backend = FluxioWebBackend(
                pathlib.Path(temp_dir),
                pathlib.Path(temp_dir),
            )
            payload = {
                "output": (
                    "[image-generation/openai] image auth selected: "
                    "provider=openai mode=oauth transport=codex-responses\n"
                    "image.generate via local\n"
                    "provider: openai\n"
                    "model: gpt-image-2\n"
                    "outputs: 1\n"
                    "C:\\Users\\tester\\.openclaw\\media\\generated\\image.png"
                )
            }

            self.assertEqual(
                backend._extract_openclaw_image_route(payload),
                ("openai", "gpt-image-2"),
            )
            evidence = backend._openclaw_codex_image_oauth_evidence(payload, "")
            self.assertTrue(evidence["proven"])
            self.assertEqual(evidence["provider"], "openai")
            self.assertEqual(evidence["mode"], "oauth")
            self.assertEqual(evidence["transport"], "codex-responses")

    def test_cli_mutation_uses_bound_single_use_backend_approval(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            def action_result(
                _root,
                runtime_id,
                action,
                *,
                version,
                approved,
                approval_id,
            ):
                return {
                    "ok": approved,
                    "runtimeId": runtime_id,
                    "action": action,
                    "version": version,
                    "approvalId": approval_id,
                }

            with mock.patch(
                "grant_agent.cli_installer.perform_cli_action",
                side_effect=action_result,
            ):
                forged = backend.dispatch(
                    "cli_install_command",
                    {
                        "runtimeId": "claude-code",
                        "version": "2.1.220",
                        "approved": True,
                        "approvalId": "forged",
                    },
                )
                approval = backend.dispatch(
                    "cli_prepare_action_command",
                    {
                        "runtimeId": "claude-code",
                        "action": "install",
                        "version": "2.1.220",
                    },
                )
                accepted = backend.dispatch(
                    "cli_install_command",
                    {
                        "runtimeId": "claude-code",
                        "version": "2.1.220",
                        "approved": True,
                        "approvalId": approval["approvalId"],
                    },
                )
                replayed = backend.dispatch(
                    "cli_install_command",
                    {
                        "runtimeId": "claude-code",
                        "version": "2.1.220",
                        "approved": True,
                        "approvalId": approval["approvalId"],
                    },
                )

            self.assertFalse(forged["ok"])
            self.assertTrue(accepted["ok"])
            self.assertTrue(approval["singleUse"])
            self.assertFalse(replayed["ok"])

    def test_web_handler_uses_http_11_keep_alive(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            handler = make_handler(FluxioWebBackend(root, root))

            self.assertEqual(handler.protocol_version, "HTTP/1.1")

    def test_browser_click_probe_page_is_real_click_target(self) -> None:
        markup = _browser_click_probe_page()

        self.assertIn("Fluxio Click Probe", markup)
        self.assertIn('data-fluxio-click-probe="true"', markup)
        self.assertIn('data-bridge-click-button="true"', markup)
        self.assertIn("Clicks received by program", markup)
        self.assertIn("fluxio.browserClickProbe", markup)

    def test_runtime_lane_cycle_command_dispatches_to_cycle_runner(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            with mock.patch(
                "grant_agent.app_capability_standard.build_connected_apps_snapshot",
                return_value={"apps": [{"appId": "solantir", "status": "ready"}]},
            ), mock.patch(
                "grant_agent.web_backend.run_runtime_lane_cycle",
                return_value={"status": "passed", "cycleId": "cycle-web"},
            ) as cycle_mock:
                result = backend.dispatch(
                    "run_runtime_lane_cycle_command",
                    {
                        "objective": "Run split planner executor verifier loop.",
                        "cycleId": "cycle-web",
                        "routeOverrides": [
                            {"role": "executor", "runtimeId": "opencode", "provider": "openrouter", "model": "glm-5.2"}
                        ],
                        "includeConnectedApps": True,
                    },
                )

            self.assertEqual(result["status"], "passed")
            kwargs = cycle_mock.call_args.kwargs
            self.assertEqual(kwargs["root"], root.resolve())
            self.assertEqual(kwargs["cycle_id"], "cycle-web")
            self.assertEqual(kwargs["route_overrides"][0]["runtimeId"], "opencode")
            self.assertIn("connectedApps", kwargs["app_context"])
            self.assertIs(kwargs["runner"].__self__, backend)

    def test_runtime_auto_update_command_dispatches_with_runtime_ids(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            with mock.patch(
                "grant_agent.web_backend.ensure_runtime_auto_update",
                return_value={"status": "planned", "runtimeIds": ["hermes"]},
            ) as update_mock:
                result = backend.dispatch(
                    "run_runtime_auto_update_command",
                    {
                        "runtimeIds": "hermes",
                        "dryRun": True,
                        "ttlSeconds": 0,
                        "timeoutSeconds": 120,
                    },
                )

            self.assertEqual(result["status"], "planned")
            kwargs = update_mock.call_args.kwargs
            self.assertEqual(kwargs["runtime_ids"], ["hermes"])
            self.assertTrue(kwargs["dry_run"])
            self.assertEqual(kwargs["timeout_seconds"], 120)


    def test_preview_bridge_proof_command_writes_artifact_and_receipt(self) -> None:
        @dataclass
        class Receipt:
            status: str
            evidencePath: str
            screenshotPath: str

        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            screenshots = {"agentPreviewAfterClick": str(root / "agent.png")}
            with mock.patch(
                "grant_agent.web_backend.record_delivery_receipt",
                return_value=Receipt(status="delivered", evidencePath="", screenshotPath=screenshots["agentPreviewAfterClick"]),
            ) as record_receipt:
                result = backend.dispatch(
                    "record_preview_bridge_proof_command",
                    {
                        "missionId": "bridge-smoke",
                        "programUrl": "http://127.0.0.1:49152/",
                        "baseUrl": "http://127.0.0.1:49153",
                        "screenshots": screenshots,
                        "checks": [
                            {"checkId": "agent-preview-button-opens-local-program", "passed": True},
                            {"checkId": "mouse-click-reaches-local-program", "passed": True},
                        ],
                        "clicks": 2,
                        "folderBrowser": {"rootCount": 1, "entryCount": 0},
                    },
                )

            proof_path = pathlib.Path(result["proofPath"])
            proof = json.loads(proof_path.read_text(encoding="utf-8"))
            self.assertTrue(result["attached"])
            self.assertEqual(result["schema"], "fluxio.preview_bridge_attachment.v1")
            self.assertEqual(proof["schema"], "fluxio.preview_bridge_proof.v1")
            self.assertEqual(proof["status"], "passed")
            self.assertEqual(proof["clickProof"]["clicks"], 2)
            self.assertIn("/api/artifact?id=", result["proofUrl"])
            self.assertEqual(result["proofArtifacts"][0]["kind"], "preview_bridge_proof")
            record_receipt.assert_called_once()
            self.assertEqual(record_receipt.call_args.kwargs["event_kind"], "preview.bridge.proof_attached")
            self.assertEqual(record_receipt.call_args.kwargs["evidence_path"], str(proof_path))

    def test_turn_receipts_keep_runtime_preview_proof_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            backend = FluxioWebBackend(pathlib.Path(temp_dir), pathlib.Path(temp_dir))
            receipt = backend._turn_receipt_from_chat_result(
                {"missionId": "mission-proof", "requestStartedAt": "2026-06-12T00:00:00+00:00"},
                {
                    "reply": "OpenRuntime returned a real result for this mission.",
                    "previewUrl": "/api/artifact?id=abc123",
                    "proofArtifacts": [{"kind": "screenshot", "path": "agent-preview-after-click.png"}],
                },
                session_id="session-proof",
                route={"provider": "openai-codex", "model": "gpt-5.5", "effort": "high"},
                changed_files=[],
                timeline=[],
                ended_at="2026-06-12T00:00:01+00:00",
                elapsed_ms=1000,
            )

            self.assertEqual(receipt["missionId"], "mission-proof")
            self.assertEqual(receipt["proofArtifacts"][0]["kind"], "screenshot")
            self.assertIn({"kind": "preview", "url": "/api/artifact?id=abc123"}, receipt["proofArtifacts"])

    def test_image_playground_operation_writes_served_artifact_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            control = root / ".agent_control"
            control.mkdir()
            (control / "workspaces.json").write_text("{}", encoding="utf-8")
            image_skill = root / ".codex" / "skills" / "imagegen" / "SKILL.md"
            image_skill.parent.mkdir(parents=True)
            image_skill.write_text(
                "---\nname: imagegen\ndescription: Generate real image artifacts.\n---\n\n# Image generation\n",
                encoding="utf-8",
            )
            backend = FluxioWebBackend(root, root)
            png_bytes = (
                b"\x89PNG\r\n\x1a\n"
                b"\x00\x00\x00\rIHDR"
                b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
                b"\x1f\x15\xc4\x89"
                b"\x00\x00\x00\x0cIDATx\x9cc``\xf8\xff\xff?\x00\x05\xfe\x02\xfeA\xd9\x8b\x8d"
                b"\x00\x00\x00\x00IEND\xaeB`\x82"
            )

            def fake_run_process_capture(args, *, cwd, timeout=180, extra_env=None):
                self.assertIn("openclaw", args[0])
                self.assertIn("image", args)
                self.assertIn("generate", args)
                self.assertIn("openai/gpt-image-2", args)
                output_path = pathlib.Path(args[args.index("--output") + 1])
                output_path.parent.mkdir(parents=True, exist_ok=True)
                output_path.write_bytes(png_bytes)
                payload = {
                    "ok": True,
                    "provider": "openai-codex",
                    "model": "gpt-image-2",
                    "attempts": [{"provider": "openai-codex", "model": "gpt-image-2"}],
                    "outputs": [{"path": str(output_path), "mimeType": "image/png", "size": len(png_bytes)}],
                }
                return payload, json.dumps(payload), "", 120

            with mock.patch(
                "grant_agent.web_backend._openai_codex_oauth_status",
                return_value={"authenticated": True, "source": "openclaw-auth-profile"},
            ):
                with mock.patch("grant_agent.web_backend.shutil.which", return_value="openclaw"):
                    with mock.patch("grant_agent.web_backend._run_process_capture", side_effect=fake_run_process_capture):
                        result = backend.dispatch(
                            "image_playground_operation_command",
                            {
                                "requestId": "imgreq-test",
                                "operation": "generate",
                                "providerId": "codex_subscription_gpt_image2",
                                "canvas": {"width": 320, "height": 240},
                                "prompt": {"text": "served artifact"},
                                "skillInvocation": {
                                    "skillId": "imagegen",
                                    "mode": "installed-skill",
                                    "requireReceipt": True,
                                },
                            },
                        )

            image_path = pathlib.Path(result["outputArtifactPath"])
            manifest_path = pathlib.Path(result["manifestPath"])
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertTrue(image_path.exists())
            self.assertTrue(manifest_path.exists())
            self.assertIn("/api/artifact?id=", result["previewUrl"])
            self.assertEqual(result["layer"]["src"], result["previewUrl"])
            self.assertEqual(result["provider"], "openai-codex")
            self.assertEqual(result["model"], "gpt-image-2")
            self.assertEqual(result["billingNote"], "codex subscription")
            self.assertEqual(manifest["provider"], "openai-codex")
            self.assertEqual(manifest["model"], "gpt-image-2")
            self.assertEqual(manifest["billingNote"], "codex subscription")
            self.assertEqual(manifest["route"], "codex_subscription")
            self.assertEqual(manifest["skillInvocation"]["status"], "executed")
            self.assertNotIn("manifestSha256", manifest)
            self.assertEqual(
                result["receipt"]["manifestSha256"],
                hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
            )
            self.assertEqual(result["receipt"]["skillInvocation"]["skillId"], "imagegen")
            self.assertEqual(result["receipt"]["skillInvocation"]["sourcePath"], str(image_skill))
            self.assertEqual(len(result["receipt"]["skillInvocation"]["skillSha256"]), 64)
            self.assertEqual(result["receipt"]["dimensionCheck"]["actual"], {"width": 1, "height": 1})
            self.assertEqual(result["receipt"]["dimensionCheck"]["requested"], {"width": 320, "height": 240})
            self.assertFalse(result["receipt"]["dimensionCheck"]["matches"])
            self.assertEqual(result["receipt"]["semanticReview"], "required")
            self.assertEqual(result["layer"]["width"], 1)
            self.assertEqual(result["layer"]["height"], 1)
            artifact_id = result["previewUrl"].split("id=", 1)[1]
            self.assertEqual(backend._resolve_artifact_id(artifact_id), image_path)
            self.assertEqual(backend._resolve_artifact_path(str(image_path)), image_path)

    def test_image_playground_skill_invocation_blocks_when_installed_skill_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            (root / ".agent_control").mkdir()
            (root / ".agent_control" / "workspaces.json").write_text("{}", encoding="utf-8")
            backend = FluxioWebBackend(root, root)
            result = backend.dispatch(
                "image_playground_operation_command",
                {
                    "requestId": "imgreq-missing-skill",
                    "operation": "generate",
                    "providerId": "codex_subscription_gpt_image2",
                    "prompt": {"text": "real artifact"},
                    "skillInvocation": {"skillId": "imagegen", "requireReceipt": True},
                },
            )

            self.assertEqual(result["status"], "unavailable")
            self.assertEqual(result["blockedReason"], "installed_skill_missing")
            self.assertEqual(result["details"]["skillInvocation"]["skillId"], "imagegen")

    def test_backend_serves_mission_artifacts_from_sibling_project_roots(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            projects = pathlib.Path(temp_dir) / "projects"
            active_release = projects / "syntelos" / "releases" / "current"
            mission_artifacts = projects / "overnight-discovery-lab" / ".agent_control" / "mission_artifacts"
            active_release.mkdir(parents=True)
            mission_artifacts.mkdir(parents=True)
            report = mission_artifacts / "f1-telemetry-report.md"
            report.write_text("# F1 telemetry report\n\nRuntime output body.\n", encoding="utf-8")
            backend = FluxioWebBackend(active_release, active_release)

            self.assertEqual(backend._resolve_artifact_path(str(report)), report.resolve())
            artifact_id = backend._artifact_id(report)
            self.assertEqual(backend._resolve_artifact_id(artifact_id), report.resolve())

    def test_backend_serves_html_mission_dashboard_from_active_release_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            active_release = pathlib.Path(temp_dir) / "syntelos" / "releases" / "current"
            mission_artifacts = active_release / ".agent_control" / "mission_artifacts" / "mission_f1"
            mission_artifacts.mkdir(parents=True)
            dashboard = mission_artifacts / "index.html"
            dashboard.write_text(
                "<!doctype html><main>F1 telemetry analytics dashboard</main>\n",
                encoding="utf-8",
            )
            backend = FluxioWebBackend(active_release, active_release)

            self.assertEqual(backend._resolve_artifact_path(str(dashboard)), dashboard.resolve())
            artifact_id = backend._artifact_id(dashboard)
            self.assertEqual(backend._resolve_artifact_id(artifact_id), dashboard.resolve())
            self.assertIn(".html", web_backend.ARTIFACT_CONTENT_TYPES)

    def test_image_playground_accepts_openai_json_when_stderr_proves_codex_oauth(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            png_bytes = (
                b"\x89PNG\r\n\x1a\n"
                b"\x00\x00\x00\rIHDR"
                b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
                b"\x1f\x15\xc4\x89"
                b"\x00\x00\x00\x0cIDATx\x9cc``\xf8\xff\xff?\x00\x05\xfe\x02\xfeA\xd9\x8b\x8d"
                b"\x00\x00\x00\x00IEND\xaeB`\x82"
            )

            def fake_run_process_capture(args, *, cwd, timeout=180, extra_env=None):
                output_path = pathlib.Path(args[args.index("--output") + 1])
                output_path.parent.mkdir(parents=True, exist_ok=True)
                output_path.write_bytes(png_bytes)
                payload = {
                    "ok": True,
                    "provider": "openai",
                    "model": "gpt-image-2",
                    "outputs": [{"path": str(output_path), "mimeType": "image/png", "size": len(png_bytes)}],
                }
                stderr = (
                    "[image-generation/openai] image auth selected: "
                    "provider=openai-codex mode=oauth transport=codex-responses "
                    "requestedModel=gpt-image-2 responsesModel=gpt-5.5 timeoutMs=300000"
                )
                return payload, json.dumps(payload), stderr, 120

            with mock.patch(
                "grant_agent.web_backend._openai_codex_oauth_status",
                return_value={"authenticated": True, "source": "openclaw-auth-profile"},
            ):
                with mock.patch("grant_agent.web_backend.shutil.which", return_value="openclaw"):
                    with mock.patch("grant_agent.web_backend._run_process_capture", side_effect=fake_run_process_capture):
                        result = backend.dispatch(
                            "image_playground_operation_command",
                            {
                                "requestId": "imgreq-openai-json-codex-oauth",
                                "operation": "generate",
                                "providerId": "codex_subscription_gpt_image2",
                                "canvas": {"width": 320, "height": 240},
                                "prompt": {"text": "served artifact"},
                            },
                        )

            manifest = json.loads(pathlib.Path(result["manifestPath"]).read_text(encoding="utf-8"))
            self.assertEqual(result["providerStatus"], "available")
            self.assertEqual(result["provider"], "openai-codex")
            self.assertEqual(manifest["provenance"]["routeEvidence"]["rawProvider"], "openai")
            self.assertEqual(manifest["provenance"]["routeEvidence"]["authProvider"], "openai-codex")
            self.assertEqual(manifest["provenance"]["routeEvidence"]["authMode"], "oauth")
            self.assertEqual(manifest["provenance"]["routeEvidence"]["transport"], "codex-responses")

    def test_image_playground_codex_subscription_reports_blocked_when_openclaw_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            with mock.patch(
                "grant_agent.web_backend._openai_codex_oauth_status",
                return_value={"authenticated": True, "source": "openclaw-auth-profile"},
            ):
                with mock.patch("grant_agent.web_backend.shutil.which", return_value=None):
                    result = backend.dispatch(
                        "image_playground_operation_command",
                        {
                            "requestId": "imgreq-blocked",
                            "providerId": "codex_subscription_gpt_image2",
                            "operation": "generate",
                            "canvas": {"width": 640, "height": 512},
                            "prompt": {"text": "coastal retreat at sunset, cinematic architecture"},
                        },
                    )

            self.assertEqual(result["status"], "unavailable")
            self.assertEqual(result["providerStatus"], "blocked")
            self.assertEqual(result["blockedReason"], "openclaw_missing")
            self.assertEqual(result["billingNote"], "codex subscription")

    def test_artifact_resolver_maps_nas_absolute_path_to_local_volume_mirror(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            mirrored = root / ".agent_control" / "design_references" / "codex_image_artifacts"
            mirrored.mkdir(parents=True)
            artifact = mirrored / "nas-reference.png"
            artifact.write_bytes(b"png")
            backend = FluxioWebBackend(root, root)

            resolved = backend._resolve_artifact_path(
                "/volume1/Saclay/projects/vibe-coding-platform/.agent_control/design_references/codex_image_artifacts/nas-reference.png"
            )

            self.assertEqual(resolved, artifact)

    def test_artifact_resolver_maps_configured_nas_project_path_to_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            mirrored = root / ".agent_control" / "runtime_sessions"
            mirrored.mkdir(parents=True)
            artifact = mirrored / "delegate_configured.events.jsonl"
            artifact.write_text('{"kind":"runtime.output"}\n', encoding="utf-8")
            with mock.patch.dict(
                os.environ,
                {
                    "FLUXIO_NAS_VOLUME_ROOT": "/srv/nas",
                    "FLUXIO_NAS_PROJECT_NAME": "custom-app",
                    "FLUXIO_WINDOWS_NAS_VOLUME_MIRROR": "D:/nas",
                },
            ):
                backend = FluxioWebBackend(root, root)
                resolved = backend._resolve_artifact_path(
                    "/srv/nas/projects/custom-app/.agent_control/runtime_sessions/delegate_configured.events.jsonl"
                )

            self.assertEqual(resolved, artifact)

    def test_artifact_resolver_rejects_general_workspace_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            readme = root / "README.md"
            readme.write_text("# private workspace note\n", encoding="utf-8")
            backend = FluxioWebBackend(root, root)

            with self.assertRaises(RuntimeError):
                backend._resolve_artifact_path(str(readme))

    def test_artifact_resolver_serves_runtime_evidence_files_only_from_control_roots(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            events_dir = root / ".agent_control" / "runtime_sessions"
            events_dir.mkdir(parents=True)
            events = events_dir / "delegate.events.jsonl"
            events.write_text('{"kind":"runtime.output"}\n', encoding="utf-8")
            backend = FluxioWebBackend(root, root)

            self.assertEqual(backend._resolve_artifact_path(str(events)), events)
            self.assertEqual(backend._resolve_artifact_id(backend._artifact_id(events)), events)

    def test_artifact_resolver_recovers_embedded_windows_runtime_evidence_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            events_dir = root / ".agent_control" / "runtime_sessions"
            events_dir.mkdir(parents=True)
            events = events_dir / "delegate.events.jsonl"
            events.write_text('{"kind":"runtime.output"}\n', encoding="utf-8")
            backend = FluxioWebBackend(root, root)
            if not events.drive:
                self.skipTest("Embedded Windows-path recovery is Windows-specific.")
            malformed_path = f"/mnt/c/Users/paul/Projects/demo/{events}"

            self.assertEqual(backend._resolve_artifact_path(malformed_path), events)

    def test_windows_drive_path_translates_for_wsl_artifact_serving(self) -> None:
        with mock.patch("grant_agent.web_backend.os.name", "posix"):
            self.assertEqual(
                str(_platform_path_for_windows_drive(r"C:\volume1\Saclay\artifact.jsonl")),
                "/mnt/c/volume1/Saclay/artifact.jsonl",
            )

    def test_conversation_state_commands_persist_cross_device_chat_state(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            saved = backend.dispatch(
                "save_conversation_state_command",
                {
                    "storageMode": "nas",
                    "activeChatSessionId": "chat-main",
                    "chatSessions": [
                        {
                            "id": "chat-main",
                            "workspaceId": "workspace_primary",
                            "title": "Continue the app build",
                            "createdAt": "2026-06-12T10:00:00+00:00",
                            "updatedAt": "2026-06-12T10:05:00+00:00",
                            "lastPreview": "Backend sync",
                        }
                    ],
                    "chatSessionTranscripts": {
                        "chat-main": [
                            {
                                "id": "turn-1",
                                "role": "user",
                                "title": "Keep this conversation available on phone.",
                                "createdAt": "2026-06-12T10:01:00+00:00",
                            },
                            {
                                "id": "turn-2",
                                "role": "assistant",
                                "title": "Saved to shared conversation state.",
                                "source": "backend-model-message",
                                "conversationTurn": True,
                                "createdAt": "2026-06-12T10:02:00+00:00",
                            },
                        ]
                    },
                },
            )

            state_path = root / ".agent_control" / "conversation_state.json"
            self.assertTrue(state_path.exists())
            self.assertEqual(saved["storageMode"], "nas")
            self.assertEqual(saved["activeChatSessionId"], "chat-main")
            self.assertEqual(saved["chatSessions"][0]["workspaceId"], "workspace_primary")
            self.assertEqual(saved["chatSessionTranscripts"]["chat-main"][1]["role"], "assistant")

            loaded = backend.dispatch("get_conversation_state_command", {})
            self.assertTrue(loaded["exists"])
            self.assertEqual(loaded["path"], str(state_path))
            self.assertEqual(loaded["storageMode"], "nas")
            self.assertEqual(loaded["chatSessions"][0]["title"], "Continue the app build")

    def test_conversation_bootstrap_is_index_first_and_session_detail_is_lazy(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            sessions = []
            transcripts = {}
            for session_index in range(3):
                session_id = f"chat-{session_index}"
                sessions.append(
                    {
                        "id": session_id,
                        "workspaceId": "workspace_primary",
                        "title": f"Conversation {session_index}",
                        "createdAt": "2026-07-24T10:00:00+00:00",
                        "updatedAt": f"2026-07-24T10:0{session_index}:00+00:00",
                    }
                )
                transcripts[session_id] = [
                    {
                        "id": f"{session_id}-turn-{turn_index}",
                        "role": "assistant" if turn_index % 2 else "user",
                        "title": f"Turn {turn_index}",
                        "createdAt": f"2026-07-24T10:{turn_index:02d}:00+00:00",
                    }
                    for turn_index in range(40)
                ]
            backend.dispatch(
                "save_conversation_state_command",
                {
                    "storageMode": "nas",
                    "activeChatSessionId": "chat-1",
                    "chatSessions": sessions,
                    "chatSessionTranscripts": transcripts,
                },
            )

            bootstrap = backend.dispatch(
                "get_conversation_state_command",
                {
                    "summaryMode": "bootstrap",
                    "activeChatSessionId": "chat-1",
                    "turnLimit": 12,
                },
            )

            self.assertEqual(bootstrap["summaryMode"], "bootstrap")
            self.assertEqual(len(bootstrap["chatSessions"]), 3)
            self.assertEqual(list(bootstrap["chatSessionTranscripts"]), ["chat-1"])
            self.assertEqual(len(bootstrap["chatSessionTranscripts"]["chat-1"]), 12)
            self.assertEqual(bootstrap["transcriptIndex"]["chat-0"]["turnCount"], 40)
            self.assertEqual(
                bootstrap["performance"]["detailCommand"],
                "get_conversation_session_state_command",
            )

            detail = backend.dispatch(
                "get_conversation_session_state_command",
                {"sessionId": "chat-0", "turnLimit": 160},
            )
            self.assertEqual(detail["sessionId"], "chat-0")
            self.assertEqual(detail["totalTurns"], 40)
            self.assertEqual(detail["returnedTurns"], 40)
            self.assertFalse(detail["hasEarlierTurns"])

            backend.dispatch(
                "save_conversation_state_command",
                {
                    "storageMode": "nas",
                    "activeChatSessionId": "chat-1",
                    "chatSessions": sessions,
                    "chatSessionTranscripts": {
                        "chat-1": [
                            {
                                "id": "chat-1-new",
                                "role": "assistant",
                                "title": "Newest turn",
                                "createdAt": "2026-07-24T11:00:00+00:00",
                            }
                        ]
                    },
                    "mergeExistingTranscripts": True,
                },
            )
            merged = backend.dispatch("get_conversation_state_command", {})
            self.assertEqual(len(merged["chatSessionTranscripts"]["chat-0"]), 40)
            self.assertEqual(merged["chatSessionTranscripts"]["chat-1"][0]["id"], "chat-1-new")

    def test_neyvia_conversation_commands_use_durable_unified_store(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            chat = backend.dispatch(
                "create_neyvia_conversation_command",
                {"kind": "chat", "titleMode": "automatic"},
            )
            backend.dispatch(
                "append_neyvia_conversation_turn_command",
                {
                    "conversationId": chat["conversationId"],
                    "role": "user",
                    "content": "Design a crash-proof Context Atlas.",
                    "expectedRevision": chat["revision"],
                },
            )
            orchestration = backend.dispatch(
                "create_neyvia_conversation_command",
                {"kind": "orchestration", "title": "Build the Constellation"},
            )
            graph = backend.dispatch(
                "create_neyvia_orchestration_plan_command",
                {
                    "conversationId": orchestration["conversationId"],
                    "tasks": [
                        {"id": "research", "title": "Research", "assignedScope": ["docs"]},
                        {"id": "build", "title": "Build", "dependencies": ["research"], "assignedScope": ["src"]},
                    ],
                },
            )
            branch = backend.dispatch(
                "create_neyvia_question_branch_command",
                {"parentConversationId": chat["conversationId"], "question": "Which context is relevant?"},
            )
            search = backend.dispatch("get_neyvia_conversations_command", {"query": "Context Atlas"})

            self.assertEqual(graph["nodes"][1]["wave"], 1)
            self.assertTrue(branch["capabilityPolicy"]["readOnly"])
            self.assertEqual(search["results"][0]["conversationId"], chat["conversationId"])
            restarted = FluxioWebBackend(root, root)
            snapshot = restarted.dispatch("get_neyvia_conversations_command", {})
            self.assertEqual(len(snapshot["conversations"]), 3)

    def test_attention_inbox_commands_are_durable_through_backend(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            conversation = backend.dispatch(
                "create_neyvia_conversation_command",
                {"kind": "chat", "title": "Review provider output"},
            )
            backend.dispatch(
                "set_neyvia_conversation_project_command",
                {
                    "conversationId": conversation["conversationId"],
                    "projectId": "project_neyvia",
                },
            )
            settled = backend.dispatch(
                "settle_neyvia_conversation_command",
                {
                    "conversationId": conversation["conversationId"],
                    "settlementReason": "accepted",
                },
            )
            inbox = backend.dispatch(
                "get_neyvia_attention_inbox_command",
                {"projectId": "project_neyvia"},
            )

            self.assertEqual(inbox["schema"], "neyvia.attention.inbox.v1")
            self.assertEqual(inbox["counts"]["settled"], 1)
            self.assertEqual(settled["projectId"], "project_neyvia")

    def test_neyvia_conversation_command_pages_large_history(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            conversation = backend.dispatch(
                "create_neyvia_conversation_command",
                {"kind": "chat", "title": "Paged history"},
            )
            for index in range(7):
                backend.neyvia_mcp.conversations.append_turn(
                    conversation["conversationId"],
                    role="user",
                    content=f"Message {index}",
                    turn_id=f"paged-turn-{index}",
                    now=f"2026-07-24T05:00:0{index}Z",
                )

            newest = backend.dispatch(
                "get_neyvia_conversation_command",
                {
                    "conversationId": conversation["conversationId"],
                    "turnLimit": 3,
                },
            )
            older = backend.dispatch(
                "get_neyvia_conversation_command",
                {
                    "conversationId": conversation["conversationId"],
                    "turnLimit": 3,
                    "beforeTurnId": newest["turnPage"]["beforeTurnId"],
                },
            )

            self.assertEqual(
                [turn["content"] for turn in newest["turns"]],
                ["Message 4", "Message 5", "Message 6"],
            )
            self.assertEqual(
                [turn["content"] for turn in older["turns"]],
                ["Message 1", "Message 2", "Message 3"],
            )
            self.assertEqual(newest["turnPage"]["totalTurns"], 7)
            self.assertTrue(newest["turnPage"]["hasEarlierTurns"])

    def test_agent_chat_persists_exact_legacy_turn_ids_and_replays_runtime_result(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            payload = {
                "runtime": "codex",
                "message": "Connect this live exchange to SQLite.",
                "workspaceId": "workspace_primary",
                "sessionId": "chat-live-sqlite",
                "conversationId": "chat-live-sqlite",
                "userTurnId": "chat-turn-live-user",
                "assistantTurnId": "chat-turn-live-assistant",
                "requestStartedAt": "2026-07-21T10:30:00Z",
                "route": {
                    "role": "executor",
                    "provider": "openai-codex",
                    "model": "gpt-5.6-sol",
                    "effort": "high",
                },
            }
            runtime_result = {
                "reply": "The live exchange is now durable.",
                "runtime": "codex",
                "sessionId": "chat-live-sqlite",
                "route": payload["route"],
                "status": "completed",
                "elapsedMs": 42,
                "toolTimeline": [],
                "filesChanged": [],
            }
            compartment = {
                "sessionId": "chat-live-sqlite",
                "state": "completed",
                "runtime": "codex",
                "route": payload["route"],
            }

            with mock.patch.object(backend, "_run_codex_chat", return_value=runtime_result) as runtime_mock:
                with mock.patch.object(backend, "_save_chat_compartment", return_value=compartment):
                    first = backend._run_agent_chat(payload)
                    replay = backend._run_agent_chat(payload)

            conversation = backend.neyvia_mcp.conversations.get_conversation(
                "chat-live-sqlite",
                include_turns=True,
            )
            self.assertEqual(runtime_mock.call_count, 1)
            self.assertEqual(first["conversationPersistence"]["status"], "persisted")
            self.assertEqual(replay["conversationPersistence"]["status"], "replayed")
            self.assertEqual(replay["reply"], "The live exchange is now durable.")
            self.assertEqual(
                [turn["turnId"] for turn in conversation["turns"]],
                ["chat-turn-live-user", "chat-turn-live-assistant"],
            )
            self.assertEqual(
                [turn["source"] for turn in conversation["turns"]],
                ["operator-submitted", "backend-runtime-reply"],
            )
            imported = backend.neyvia_mcp.conversations.import_legacy_state(
                {
                    "chatSessions": [
                        {
                            "id": "chat-live-sqlite",
                            "workspaceId": "workspace_primary",
                            "title": "Connect this live exchange to SQLite",
                        }
                    ],
                    "chatSessionTranscripts": {
                        "chat-live-sqlite": [
                            {
                                "id": "chat-turn-live-user",
                                "role": "user",
                                "title": "Connect this live exchange to SQLite.",
                                "source": "operator-submitted",
                            },
                            {
                                "id": "chat-turn-live-assistant",
                                "role": "assistant",
                                "title": "The live exchange is now durable.",
                                "source": "backend-runtime-reply",
                            },
                        ]
                    },
                }
            )
            self.assertEqual(imported["importedConversations"], 0)
            self.assertEqual(imported["importedTurns"], 0)
            self.assertEqual(imported["skippedTurns"], 2)

    def test_duplicate_agent_chat_requests_share_one_runtime_execution(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            payload = {
                "runtime": "codex",
                "message": "Return one durable reply.",
                "workspaceId": "workspace_primary",
                "sessionId": "chat-concurrent",
                "conversationId": "chat-concurrent",
                "userTurnId": "chat-concurrent-user",
                "assistantTurnId": "chat-concurrent-assistant",
            }
            runtime_result = {
                "reply": "One execution.",
                "runtime": "codex",
                "sessionId": "chat-concurrent",
                "status": "completed",
                "elapsedMs": 50,
                "toolTimeline": [],
                "filesChanged": [],
            }
            barrier = threading.Barrier(3)
            results: list[dict[str, object]] = []
            failures: list[BaseException] = []

            def run_request() -> None:
                try:
                    barrier.wait(timeout=2)
                    results.append(backend._run_agent_chat(dict(payload)))
                except BaseException as exc:
                    failures.append(exc)

            def run_runtime(_: dict[str, object]) -> dict[str, object]:
                time.sleep(0.1)
                return dict(runtime_result)

            with mock.patch.object(
                backend,
                "_run_codex_chat",
                side_effect=run_runtime,
            ) as runtime_mock:
                with mock.patch.object(
                    backend,
                    "_save_chat_compartment",
                    return_value={"state": "completed"},
                ):
                    workers = [
                        threading.Thread(target=run_request)
                        for _ in range(2)
                    ]
                    for worker in workers:
                        worker.start()
                    barrier.wait(timeout=2)
                    for worker in workers:
                        worker.join(timeout=3)

            self.assertEqual(failures, [])
            self.assertEqual(runtime_mock.call_count, 1)
            self.assertEqual(len(results), 2)
            self.assertEqual(
                {
                    result["conversationPersistence"]["status"]
                    for result in results
                },
                {"persisted", "replayed"},
            )

    def test_chat_compartment_records_messages_and_runtime_lanes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            workspace = root / "workspace"
            workspace.mkdir()
            backend = FluxioWebBackend(root, root)

            compartment = backend._save_chat_compartment(
                {
                    "sessionId": "chat-live",
                    "message": "What changed?",
                    "runtime": "codex",
                    "missionId": "mission_live",
                    "workspacePath": str(workspace),
                    "route": {
                        "role": "executor",
                        "provider": "openai-codex",
                        "model": "gpt-5.5",
                        "effort": "medium",
                    },
                },
                {
                    "sessionId": "chat-live",
                    "reply": "The runtime wrote a proof receipt.",
                    "runtime": "codex",
                    "elapsedMs": 842,
                    "filesChanged": ["web/src/fluxio/FluxioShell.jsx"],
                    "toolTimeline": [
                        {
                            "kind": "command.execution",
                            "at": "2026-05-13T10:00:00Z",
                            "summary": "npm run frontend:build",
                            "status": "completed",
                        }
                    ],
                    "route": {
                        "role": "executor",
                        "provider": "openai-codex",
                        "model": "gpt-5.5",
                        "effort": "medium",
                    },
                },
            )

            self.assertEqual(compartment["cwd"], str(workspace))
            self.assertEqual(compartment["missionId"], "mission_live")
            self.assertGreaterEqual(len(compartment["messages"]), 2)
            self.assertEqual(compartment["messages"][-2]["source"], "operator-submitted")
            self.assertEqual(compartment["messages"][-1]["source"], "backend-model-message")
            self.assertEqual([lane["role"] for lane in compartment["lanes"]], ["planner", "executor", "verifier"])
            self.assertTrue(next(lane for lane in compartment["lanes"] if lane["role"] == "executor")["active"])
            self.assertIn("resume-chat", compartment["actions"])
            self.assertEqual(compartment["lastRoundtripMs"], 842)
            self.assertIn("web/src/fluxio/FluxioShell.jsx", compartment["filesChanged"])
            self.assertEqual(compartment["turnReceipt"]["schema"], "fluxio.turn_receipt.v1")
            self.assertEqual(compartment["turnReceipt"]["runtime"], "codex")
            self.assertEqual(compartment["turnReceipt"]["provider"], "openai-codex")
            self.assertEqual(compartment["turnReceipt"]["model"], "gpt-5.5")
            self.assertEqual(compartment["turnReceipt"]["effort"], "medium")
            self.assertEqual(compartment["turnReceipt"]["assistantMessage"], "The runtime wrote a proof receipt.")
            self.assertEqual(compartment["turnReceipt"]["finalMessage"], "The runtime wrote a proof receipt.")
            self.assertIn("web/src/fluxio/FluxioShell.jsx", compartment["turnReceipt"]["changedFiles"])
            self.assertIn("turnReceipts", compartment)
            timeline_kinds = [event.get("kind") for event in compartment["toolTimeline"] if isinstance(event, dict)]
            self.assertIn("runtime.roundtrip", timeline_kinds)
            self.assertIn("runtime.model_message", timeline_kinds)

    def test_chat_compartment_attaches_runtime_artifact_paths_from_reply_text(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            artifact = root / ".agent_control" / "mission_artifacts" / "agent_live" / "result.txt"
            artifact.parent.mkdir(parents=True)
            artifact.write_text("FLUXIO_RUNTIME_ARTIFACT_OK\n", encoding="utf-8")
            backend = FluxioWebBackend(root, root)
            reply = (
                "review diff\n"
                "a/.agent_control/mission_artifacts/agent_live/result.txt -> "
                "b/.agent_control/mission_artifacts/agent_live/result.txt\n"
                "@@ -0,0 +1 @@\n"
                "+FLUXIO_RUNTIME_ARTIFACT_OK\n"
                f"Path: {artifact}\n"
                "Line: FLUXIO_RUNTIME_ARTIFACT_OK"
            )

            compartment = backend._save_chat_compartment(
                {
                    "sessionId": "artifact-chat",
                    "message": "Write the artifact.",
                    "runtime": "hermes",
                    "workspacePath": str(root),
                    "route": {"provider": "opencode-go", "model": "glm-5.2", "effort": "low"},
                },
                {
                    "sessionId": "artifact-chat",
                    "reply": reply,
                    "runtime": "hermes",
                    "elapsedMs": 100,
                    "filesChanged": [],
                    "toolTimeline": [],
                    "route": {"provider": "opencode-go", "model": "glm-5.2", "effort": "low"},
                },
            )

            expected_changed = ".agent_control/mission_artifacts/agent_live/result.txt"
            self.assertIn(expected_changed, compartment["filesChanged"])
            self.assertIn(expected_changed, compartment["turnReceipt"]["changedFiles"])
            self.assertEqual(compartment["proofArtifacts"][0]["kind"], "runtime_output_artifact")
            self.assertEqual(compartment["proofArtifacts"][0]["path"], str(artifact.resolve()))
            self.assertTrue(compartment["proofArtifacts"][0]["previewUrl"].startswith("/api/artifact?id="))
            self.assertEqual(compartment["turnReceipt"]["proofArtifacts"][0]["path"], str(artifact.resolve()))

    def test_process_capture_timeout_returns_readable_runtime_error(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)

            with self.assertRaisesRegex(RuntimeError, "timed out after 1 seconds"):
                _run_process_capture(
                    [
                        sys.executable,
                        "-c",
                        "import time; time.sleep(30)",
                    ],
                    cwd=root,
                    timeout=1,
                )

    def test_terminal_cleaner_accepts_timeout_bytes(self) -> None:
        self.assertEqual(_clean_terminal_text(b"\x1b[31mtimeout\r\n"), "timeout\n")

    def test_explicit_openclaw_chat_uses_openclaw_for_openai_codex_route(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            openclaw_result = {
                "sessionId": "openclaw-chat",
                "reply": "OpenClaw routed the model reply.",
                "runtime": "openclaw",
                "route": {"provider": "openai-codex", "model": "gpt-5.5", "effort": "high"},
            }

            with mock.patch.object(backend, "_run_openclaw_chat", return_value=openclaw_result) as openclaw_mock:
                with mock.patch.object(backend, "_run_codex_chat") as codex_mock:
                    with mock.patch.object(backend, "_save_chat_compartment", return_value={"sessionId": "openclaw-chat"}):
                        result = backend._run_agent_chat(
                            {
                                "runtime": "openclaw",
                                "message": "Use OpenClaw.",
                                "route": {
                                    "provider": "openai-codex",
                                    "model": "gpt-5.5",
                                    "effort": "high",
                                },
                            }
                        )

            openclaw_mock.assert_called_once()
            codex_mock.assert_not_called()
            self.assertEqual(result["runtime"], "openclaw")

    def test_explicit_neyvia_agent_chat_uses_own_runtime(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            own_result = {
                "sessionId": "neyvia-own-chat",
                "reply": "NEYVIA_UI_QUEUE_OK",
                "runtime": "neyvia-agent",
                "route": {
                    "provider": "codex-cli-supervised-subscription",
                    "model": "gpt-5.6-sol",
                    "effort": "high",
                },
                "toolTimeline": [],
                "filesChanged": [],
            }

            with mock.patch.object(
                backend,
                "_run_neyvia_chat",
                return_value=own_result,
            ) as own_mock:
                with mock.patch.object(
                    backend,
                    "_run_codex_chat",
                ) as codex_mock:
                    with mock.patch.object(
                        backend,
                        "_save_chat_compartment",
                        return_value={"sessionId": "neyvia-own-chat"},
                    ):
                        result = backend._run_agent_chat(
                            {
                                "runtime": "neyvia-agent",
                                "message": "Use OWN.",
                                "route": {
                                    "provider": "openai-codex",
                                    "model": "gpt-5.6-sol",
                                    "effort": "high",
                                },
                            }
                        )

            own_mock.assert_called_once()
            codex_mock.assert_not_called()
            self.assertEqual(result["runtime"], "neyvia-agent")

    def test_neyvia_agent_chat_resolves_cli_from_source_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            source = root / "source"
            mirror = root / "read-only-mirror"
            source.mkdir()
            mirror.mkdir()
            backend = FluxioWebBackend(root, root)
            receipt = {
                "output": "NEYVIA_UI_QUEUE_OK",
                "provider": {
                    "kind": "codex-cli-supervised-subscription",
                    "transport": "codex-cli",
                },
                "externalRuntimeSessionId": "external-own-session",
                "receiptPath": str(root / "receipt.json"),
            }

            with (
                mock.patch(
                    "grant_agent.web_backend.runtime_which",
                    return_value="C:/source/.venv/Scripts/neyvia-agent.exe",
                ) as runtime_which_mock,
                mock.patch(
                    "grant_agent.web_backend.runtime_subprocess_env",
                    return_value={},
                ) as runtime_env_mock,
                mock.patch(
                    "grant_agent.web_backend._run_process_capture",
                    return_value=(receipt, json.dumps(receipt), "", 12),
                ),
                mock.patch.object(backend, "_provider_env", return_value={}),
            ):
                result = backend._run_neyvia_chat(
                    {
                        "workspacePath": str(mirror),
                        "_profileWorkspacePath": str(source),
                        "message": "Reply exactly.",
                        "route": {
                            "provider": "openai-codex",
                            "model": "gpt-5.6-sol",
                            "effort": "high",
                        },
                    }
                )

            runtime_which_mock.assert_called_once_with("neyvia-agent", source)
            runtime_env_mock.assert_called_once_with(source)
            self.assertEqual(result["reply"], "NEYVIA_UI_QUEUE_OK")
            self.assertEqual(result["route"]["transport"], "codex-cli")

    def test_explicit_openclaw_chat_uses_openclaw_for_minimax_route(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            openclaw_result = {
                "sessionId": "openclaw-minimax-chat",
                "reply": "OpenClaw routed the MiniMax reply.",
                "runtime": "openclaw",
                "route": {"provider": "minimax", "model": "MiniMax-M3", "effort": "high"},
            }

            with mock.patch.object(backend, "_run_openclaw_chat", return_value=openclaw_result) as openclaw_mock:
                with mock.patch.object(backend, "_save_chat_compartment", return_value={"sessionId": "openclaw-minimax-chat"}):
                    result = backend._run_agent_chat(
                        {
                            "runtime": "openclaw",
                            "message": "Use OpenClaw with MiniMax.",
                            "route": {
                                "provider": "minimax",
                                "model": "MiniMax-M3",
                                "effort": "high",
                            },
                        }
                    )

            openclaw_mock.assert_called_once()
            self.assertEqual(result["runtime"], "openclaw")

    def test_openai_codex_route_continues_through_codex_when_delegated_runtime_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            codex_result = {
                "sessionId": "fallback-chat",
                "reply": "NEYVIA_DESKTOP_ROUTE_OK",
                "runtime": "codex",
                "route": {
                    "provider": "openai-codex",
                    "model": "gpt-5.6-sol",
                    "effort": "high",
                },
                "toolTimeline": [],
                "filesChanged": [],
            }

            with mock.patch.object(
                backend,
                "_run_hermes_chat",
                side_effect=RuntimeError("Hermes refresh token is stale."),
            ) as hermes_mock:
                with mock.patch(
                    "grant_agent.web_backend._codex_cli_login_status",
                    return_value={"authenticated": True, "source": "codex-cli"},
                ):
                    with mock.patch.object(
                        backend,
                        "_run_codex_chat",
                        return_value=codex_result,
                    ) as codex_mock:
                        with mock.patch.object(
                            backend,
                            "_save_chat_compartment",
                            return_value={"sessionId": "fallback-chat"},
                        ):
                            result = backend._run_agent_chat(
                                {
                                    "runtime": "hermes",
                                    "message": "Continue even if Hermes auth is stale.",
                                    "route": {
                                        "provider": "openai-codex",
                                        "model": "gpt-5.6-sol",
                                        "effort": "high",
                                    },
                                }
                            )

            hermes_mock.assert_called_once()
            codex_mock.assert_called_once()
            self.assertEqual(result["runtime"], "codex")
            self.assertEqual(result["requestedRuntime"], "hermes")
            self.assertEqual(result["runtimeFallback"]["from"], "hermes")
            self.assertEqual(result["runtimeFallback"]["to"], "codex")
            self.assertEqual(result["toolTimeline"][0]["kind"], "runtime.fallback")

    def test_codex_cli_resolver_prefers_latest_desktop_app_binary(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            local_app_data = pathlib.Path(temp_dir)
            codex_bin = local_app_data / "OpenAI" / "Codex" / "bin"
            older = codex_bin / "older" / "codex.exe"
            newer = codex_bin / "newer" / "codex.exe"
            stable = codex_bin / "codex.exe"
            older.parent.mkdir(parents=True)
            newer.parent.mkdir(parents=True)
            older.write_bytes(b"older")
            newer.write_bytes(b"newer")
            stable.write_bytes(b"stable")
            os.utime(older, (1, 1))
            os.utime(newer, (2, 2))

            with mock.patch.dict(
                "os.environ",
                {
                    "LOCALAPPDATA": str(local_app_data),
                    "APPDATA": "",
                    "NEYVIA_CODEX_CLI": "",
                },
            ):
                with mock.patch(
                    "grant_agent.web_backend.shutil.which",
                    return_value=None,
                ):
                    resolved = web_backend._resolve_codex_cli()

            self.assertEqual(resolved, str(newer))

    def test_windows_read_only_chat_state_uses_short_local_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            local_app_data = pathlib.Path(temp_dir) / "local"
            long_workspace = pathlib.Path(temp_dir) / ("workspace-" + ("x" * 180))
            with mock.patch.dict(
                "os.environ",
                {"LOCALAPPDATA": str(local_app_data)},
            ):
                with mock.patch("grant_agent.web_backend.os.name", "nt"):
                    state_root = web_backend._read_only_chat_state_root(
                        long_workspace
                    )

            self.assertTrue(state_root.is_relative_to(local_app_data))
            self.assertLess(len(str(state_root)), len(str(long_workspace)))

    def test_chat_compartment_records_executable_comment_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            compartment = backend._save_chat_compartment(
                {
                    "sessionId": "comment-run",
                    "message": "Please apply this fix.",
                    "runtime": "hermes",
                    "sourceType": "comment",
                    "sourceMessageId": "turn-123",
                    "sourceZone": "thread",
                    "commentText": "Please apply this fix.",
                    "route": {"provider": "minimax-oauth", "model": "MiniMax-M3", "effort": "high"},
                },
                {
                    "sessionId": "comment-run",
                    "reply": "Done.",
                    "runtime": "hermes",
                    "command": "hermes chat -q <prompt> -Q --model MiniMax-M3",
                    "filesChanged": [],
                    "toolTimeline": [],
                    "elapsedMs": 120,
                    "route": {"provider": "minimax-oauth", "model": "MiniMax-M3", "effort": "high"},
                },
            )

            receipt = compartment["turnReceipt"]
            self.assertEqual(receipt["sourceType"], "comment")
            self.assertEqual(receipt["sourceMessageId"], "turn-123")
            self.assertEqual(receipt["sourceZone"], "thread")
            self.assertEqual(receipt["commentText"], "Please apply this fix.")
            self.assertEqual(receipt["command"], "hermes chat -q <prompt> -Q --model MiniMax-M3")
            self.assertEqual(receipt["changedFiles"], [])
            self.assertEqual(receipt["assistantMessage"], "Done.")

    def test_chat_turn_receipt_does_not_treat_command_message_as_agent_reply(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            compartment = backend._save_chat_compartment(
                {
                    "sessionId": "command-only",
                    "message": "Run this.",
                    "runtime": "hermes",
                    "route": {"provider": "minimax-oauth", "model": "MiniMax-M3", "effort": "high"},
                },
                {
                    "sessionId": "command-only",
                    "message": "/volume1/Saclay/projects/system-loss/bin/ms-one-shot execute model mission",
                    "runtime": "hermes",
                    "command": "/volume1/Saclay/projects/system-loss/bin/ms-one-shot execute model mission",
                    "result_summary": "Delegated runtime lane launched.",
                    "filesChanged": [],
                    "toolTimeline": [],
                    "elapsedMs": 80,
                    "route": {"provider": "minimax-oauth", "model": "MiniMax-M3", "effort": "high"},
                },
            )

            receipt = compartment["turnReceipt"]
            self.assertEqual(receipt["assistantMessage"], "")
            self.assertEqual(receipt["finalMessage"], "")
            self.assertEqual(receipt["runSummary"], "Delegated runtime lane launched.")
            self.assertIn("ms-one-shot", receipt["command"])
            self.assertEqual([item["role"] for item in compartment["messages"]], ["operator"])
            timeline_kinds = [event.get("kind") for event in compartment["toolTimeline"] if isinstance(event, dict)]
            self.assertIn("runtime.trace_only_reply", timeline_kinds)

    def test_chat_turn_receipt_does_not_treat_command_prefixed_reply_as_agent_reply(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            compartment = backend._save_chat_compartment(
                {
                    "sessionId": "command-prefix-only",
                    "message": "Run this.",
                    "runtime": "hermes",
                    "route": {"provider": "minimax-oauth", "model": "MiniMax-M3", "effort": "high"},
                },
                {
                    "sessionId": "command-prefix-only",
                    "reply": "Command: /volume1/Saclay/projects/system-loss/bin/ms-one-shot execute model mission",
                    "runtime": "hermes",
                    "command": "/volume1/Saclay/projects/system-loss/bin/ms-one-shot execute model mission",
                    "result_summary": "Delegated runtime lane launched.",
                    "filesChanged": [],
                    "toolTimeline": [],
                    "elapsedMs": 80,
                    "route": {"provider": "minimax-oauth", "model": "MiniMax-M3", "effort": "high"},
                },
            )

            receipt = compartment["turnReceipt"]
            self.assertEqual(receipt["assistantMessage"], "")
            self.assertEqual(receipt["finalMessage"], "")
            self.assertEqual(receipt["runSummary"], "Delegated runtime lane launched.")
            self.assertEqual([item["role"] for item in compartment["messages"]], ["operator"])
            timeline_kinds = [event.get("kind") for event in compartment["toolTimeline"] if isinstance(event, dict)]
            self.assertIn("runtime.trace_only_reply", timeline_kinds)

    def test_chat_turn_receipt_does_not_treat_command_word_without_colon_as_agent_reply(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            compartment = backend._save_chat_compartment(
                {
                    "sessionId": "command-word-only",
                    "message": "Run this.",
                    "runtime": "hermes",
                    "route": {"provider": "minimax-oauth", "model": "MiniMax-M3", "effort": "high"},
                },
                {
                    "sessionId": "command-word-only",
                    "reply": "Command /volume1/Saclay/projects/system-loss/bin/ms-one-shot execute model mission",
                    "runtime": "hermes",
                    "command": "/volume1/Saclay/projects/system-loss/bin/ms-one-shot execute model mission",
                    "result_summary": "Delegated runtime lane launched.",
                    "filesChanged": [],
                    "toolTimeline": [],
                    "elapsedMs": 80,
                    "route": {"provider": "minimax-oauth", "model": "MiniMax-M3", "effort": "high"},
                },
            )

            receipt = compartment["turnReceipt"]
            self.assertEqual(receipt["assistantMessage"], "")
            self.assertEqual(receipt["finalMessage"], "")
            self.assertEqual([item["role"] for item in compartment["messages"]], ["operator"])
            timeline_kinds = [event.get("kind") for event in compartment["toolTimeline"] if isinstance(event, dict)]
            self.assertIn("runtime.trace_only_reply", timeline_kinds)

    def test_chat_turn_receipt_prefers_open_runtime_model_message(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            compartment = backend._save_chat_compartment(
                {
                    "sessionId": "open-runtime-message",
                    "message": "Show the real runtime answer.",
                    "runtime": "hermes",
                    "route": {"provider": "minimax-oauth", "model": "MiniMax-M3", "effort": "high"},
                },
                {
                    "sessionId": "open-runtime-message",
                    "openRuntimeMessage": "I changed the receipt so the model answer is visible first.",
                    "reply": "/volume1/Saclay/projects/system-loss/bin/ms-one-shot execute model mission",
                    "runtime": "hermes",
                    "command": "/volume1/Saclay/projects/system-loss/bin/ms-one-shot execute model mission",
                    "modelMessageSource": "runtime_transcript",
                    "modelMessageSourceLabel": "Runtime output artifact",
                    "modelMessageSourceTitle": "What changed in this resume",
                    "transcriptSessionId": "runtime_artifact",
                    "filesChanged": [],
                    "toolTimeline": [],
                    "elapsedMs": 80,
                    "route": {"provider": "minimax-oauth", "model": "MiniMax-M3", "effort": "high"},
                },
            )

            receipt = compartment["turnReceipt"]
            self.assertEqual(receipt["assistantMessage"], "I changed the receipt so the model answer is visible first.")
            self.assertEqual(receipt["finalMessage"], "I changed the receipt so the model answer is visible first.")
            self.assertEqual(compartment["messages"][-1]["source"], "backend-model-message")
            self.assertEqual(compartment["messages"][-1]["text"], "I changed the receipt so the model answer is visible first.")
            self.assertEqual(receipt["modelMessageSource"], "runtime_transcript")
            self.assertEqual(receipt["modelMessageSourceLabel"], "Runtime output artifact")
            self.assertEqual(receipt["modelMessageSourceTitle"], "What changed in this resume")
            self.assertEqual(receipt["transcriptSessionId"], "runtime_artifact")

    def test_chat_turn_receipt_humanizes_runtime_artifact_message(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            compartment = backend._save_chat_compartment(
                {
                    "sessionId": "artifact-shaped-message",
                    "message": "Show the real runtime answer.",
                    "runtime": "hermes",
                    "route": {"provider": "minimax-oauth", "model": "MiniMax-M3", "effort": "high"},
                },
                {
                    "sessionId": "artifact-shaped-message",
                    "openRuntimeMessage": (
                        "Ringway F1 compact telemetry board - mission_123\n"
                        "Artifact: /volume1/Saclay/projects/syntelos/current/.agent_control/artifacts/index.html\n"
                        "Preview URL: /api/artifact?path=/volume1/Saclay/projects/syntelos/current/.agent_control/artifacts/index.html\n"
                        "Route: Hermes harness; executor route preserved as minimax/MiniMax-M3.\n"
                        "Fastest lap: ARO L3 83.140s.\n"
                        "Sector comparison: S1 ARO 28.36s; S2 ARO 32.88s; S3 ARO 21.90s."
                    ),
                    "runtime": "hermes",
                    "command": "/volume1/Saclay/projects/syntelos/runtime/bin/hermes chat -q <prompt>",
                    "filesChanged": [],
                    "toolTimeline": [],
                    "elapsedMs": 80,
                    "route": {"provider": "minimax-oauth", "model": "MiniMax-M3", "effort": "high"},
                },
            )

            receipt = compartment["turnReceipt"]
            self.assertIn("OpenRuntime returned a real result", receipt["assistantMessage"])
            self.assertIn("Fastest lap", receipt["assistantMessage"])
            self.assertNotIn("/volume1/Saclay", receipt["assistantMessage"])
            self.assertNotIn("/api/artifact", receipt["assistantMessage"])
            self.assertEqual(compartment["messages"][-1]["text"], receipt["assistantMessage"])

    def test_chat_turn_receipt_skips_command_before_open_runtime_message(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            compartment = backend._save_chat_compartment(
                {
                    "sessionId": "command-then-open-runtime",
                    "message": "Show the real runtime answer.",
                    "runtime": "hermes",
                    "route": {"provider": "minimax-oauth", "model": "MiniMax-M3", "effort": "high"},
                },
                {
                    "sessionId": "command-then-open-runtime",
                    "turnReceipt": {
                        "assistantMessage": "/volume1/Saclay/projects/system-loss/bin/ms-one-shot execute model mission",
                    },
                    "openRuntimeMessage": "Implemented and verified the receipt fix. The model answer is now first.",
                    "reply": "/volume1/Saclay/projects/system-loss/bin/ms-one-shot execute model mission",
                    "runtime": "hermes",
                    "command": "/volume1/Saclay/projects/system-loss/bin/ms-one-shot execute model mission",
                    "filesChanged": [],
                    "toolTimeline": [],
                    "elapsedMs": 80,
                    "route": {"provider": "minimax-oauth", "model": "MiniMax-M3", "effort": "high"},
                },
            )

            receipt = compartment["turnReceipt"]
            self.assertEqual(
                receipt["assistantMessage"],
                "Implemented and verified the receipt fix. The model answer is now first.",
            )
            self.assertEqual(
                receipt["finalMessage"],
                "Implemented and verified the receipt fix. The model answer is now first.",
            )
            self.assertEqual(compartment["messages"][-1]["source"], "backend-model-message")
            self.assertEqual(
                compartment["messages"][-1]["text"],
                "Implemented and verified the receipt fix. The model answer is now first.",
            )

    def test_nas_deploy_readiness_command_returns_offline_safe_checks(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            readiness = backend.dispatch("get_nas_deploy_readiness_command", {})

            self.assertIn("ready", readiness)
            self.assertIn("checks", readiness)
            check_ids = {item["checkId"] for item in readiness["checks"]}
            self.assertIn("web_backend_script", check_ids)
            self.assertIn("nas_setup_script", check_ids)
            self.assertIn("doctor_script", check_ids)
            self.assertIn("setupHealth", readiness)
            self.assertIn("source", readiness)

    def test_integration_readiness_command_returns_evidence_contract(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            readiness = backend.dispatch("get_integration_readiness_command", {})

            self.assertEqual(readiness["schema"], "fluxio.integration_readiness.v1")
            self.assertIn("score", readiness)
            self.assertIn("maxScore", readiness)
            self.assertIn("percent", readiness)
            self.assertIn("categories", readiness)
            self.assertIn("blockers", readiness)
            self.assertLess(readiness["percent"], 100)
            category_ids = {item["id"] for item in readiness["categories"]}
            self.assertIn("provider_routes", category_ids)
            self.assertIn("authenticated_phone_agent", category_ids)

    def test_security_delegation_requires_provider_and_executable_runtime(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            credential_only = {
                "schema": "neyvia.cli_catalog/1",
                "entries": [
                    {
                        "runtimeId": "claude-code",
                        "state": "available_to_install",
                    }
                ],
            }
            runnable = {
                "schema": "neyvia.cli_catalog/1",
                "entries": [
                    {
                        "runtimeId": "openclaw",
                        "state": "detected_ready",
                    }
                ],
            }

            with (
                mock.patch(
                    "grant_agent.web_backend._provider_presence",
                    return_value={"openai-codex": True},
                ),
                mock.patch(
                    "grant_agent.cli_catalog.build_catalog",
                    return_value=credential_only,
                ),
            ):
                blocked = _provider_delegation_readiness(root)

            with (
                mock.patch(
                    "grant_agent.web_backend._provider_presence",
                    return_value={"openai-codex": True},
                ),
                mock.patch(
                    "grant_agent.cli_catalog.build_catalog",
                    return_value=runnable,
                ),
            ):
                ready = _provider_delegation_readiness(root)

            self.assertFalse(blocked["ready"])
            self.assertIn("no execution-ready runtime", blocked["detail"])
            self.assertTrue(ready["ready"])
            self.assertEqual(ready["readyRuntimes"], ["openclaw"])

    def test_provider_secret_presence_uses_session_memory(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            with mock.patch.dict(
                "os.environ",
                {
                    "OPENAI_API_KEY": "",
                    "ANTHROPIC_API_KEY": "",
                    "OPENROUTER_API_KEY": "",
                    "MINIMAX_API_KEY": "",
                    "MINIMAX_OAUTH_TOKEN": "",
                    "OPENCODE_API_KEY": "",
                    "FLUXIO_OPENAI_CODEX_OAUTH_PRESENT": "",
                    "FLUXIO_MINIMAX_OPENCLAW_OAUTH_PRESENT": "",
                    "HOME": str(root / "home"),
                    "OPENCLAW_STATE_DIR": str(root / "home" / ".openclaw"),
                },
            ):
                before = backend.dispatch(
                    "get_provider_secret_presence_command",
                    {"providerIds": ["openai", "openai-codex", "minimax"]},
                )
                self.assertFalse(before["openai"])

                self.assertTrue(
                    backend.dispatch(
                        "save_provider_secret_command",
                        {"providerId": "openai", "secret": "test-key"},
                    )
                )
                after = backend.dispatch(
                    "get_provider_secret_presence_command",
                    {"providerIds": ["openai", "openai-codex", "minimax", "opencode-go"]},
                )
                self.assertTrue(after["openai"])
                self.assertTrue(after["openai-codex"])
                self.assertFalse(after["minimax"])
                self.assertFalse(after["opencode-go"])

                self.assertTrue(
                    backend.dispatch(
                        "save_provider_secret_command",
                        {"providerId": "minimax", "secret": "test-minimax-key"},
                    )
                )
                runtime_env = root / "home" / ".fluxio_provider_env"
                self.assertTrue(runtime_env.is_file())
                self.assertIn("MINIMAX_API_KEY=", runtime_env.read_text(encoding="utf-8"))

                self.assertTrue(
                    backend.dispatch(
                        "save_provider_secret_command",
                        {"providerId": "opencode-go", "secret": "test-opencodego-key"},
                    )
                )
                runtime_text = runtime_env.read_text(encoding="utf-8")
                self.assertIn("OPENCODE_API_KEY=", runtime_text)

                restarted_backend = FluxioWebBackend(root, root)
                persisted = restarted_backend.dispatch(
                    "get_provider_secret_presence_command",
                    {"providerIds": ["openai", "openai-codex", "minimax", "opencode-go"]},
                )
                self.assertTrue(persisted["openai"])
                self.assertTrue(persisted["openai-codex"])
                self.assertTrue(persisted["minimax"])
                self.assertTrue(persisted["opencode-go"])

                self.assertTrue(
                    backend.dispatch("clear_provider_secret_command", {"providerId": "openai"})
                )
                cleared = backend.dispatch(
                    "get_provider_secret_presence_command",
                    {"providerIds": ["openai"]},
                )
                self.assertFalse(cleared["openai"])

    def test_provider_presence_reads_native_opencode_go_auth_store(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            home = root / "home"
            auth_store = home / ".local" / "share" / "opencode" / "auth.json"
            auth_store.parent.mkdir(parents=True)
            auth_store.write_text(
                json.dumps({"opencode-go": {"type": "api"}}),
                encoding="utf-8",
            )
            backend = FluxioWebBackend(root, root)
            with mock.patch.dict(
                "os.environ",
                {
                    "HOME": str(home),
                    "OPENCODE_API_KEY": "",
                    "OPENCLAW_STATE_DIR": str(home / ".openclaw"),
                },
                clear=False,
            ):
                presence = backend.dispatch(
                    "get_provider_secret_presence_command",
                    {"providerIds": ["opencode-go"]},
                )

            self.assertTrue(presence["opencode-go"])

    def test_openrouter_oauth_pkce_connects_through_one_time_callback(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            with mock.patch.dict(
                "grant_agent.web_backend._OPENROUTER_OAUTH_SESSIONS",
                {},
                clear=True,
            ):
                started = backend.dispatch(
                    "start_openrouter_oauth_command",
                    {"callbackBaseUrl": "http://127.0.0.1:47880"},
                )
                parsed_auth = web_backend.urlparse(started["authUrl"])
                auth_query = web_backend.parse_qs(parsed_auth.query)

                self.assertEqual(started["method"], "oauth-pkce")
                self.assertEqual(parsed_auth.netloc, "openrouter.ai")
                self.assertEqual(auth_query["code_challenge_method"], ["S256"])
                self.assertNotIn("code_verifier", started["authUrl"])
                self.assertIn(started["sessionId"], auth_query["callback_url"][0])

                with mock.patch(
                    "grant_agent.web_backend._exchange_openrouter_authorization_code",
                    return_value="test-openrouter-key",
                ) as exchange_mock:
                    completed = backend.complete_openrouter_oauth_callback(
                        session_id=started["sessionId"],
                        code="authorization-code",
                    )

                self.assertTrue(completed["authenticated"])
                exchange_mock.assert_called_once()
                status = backend.dispatch("get_openrouter_oauth_status_command", {})
                self.assertTrue(status["authenticated"])
                self.assertFalse(status["active"])

    def test_openrouter_oauth_rejects_non_https_remote_callback(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            with self.assertRaisesRegex(RuntimeError, "HTTPS or a localhost callback"):
                backend.dispatch(
                    "start_openrouter_oauth_command",
                    {"callbackBaseUrl": "http://example.test"},
                )

    def test_web_backend_prepends_packaged_runtime_bin_to_cli_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            runtime_bin = root / ".agent_control" / "runtime" / "bin"
            runtime_bin.mkdir(parents=True)
            backend = FluxioWebBackend(root, root)

            env = backend._provider_env()

            self.assertIn("PATH", env)
            self.assertEqual(env["PATH"].split(__import__("os").pathsep)[0], str(runtime_bin))
            self.assertIn("PYTHONPATH", env)
            self.assertEqual(env["PYTHONPATH"].split(__import__("os").pathsep)[0], str(root / "src"))

    def test_web_backend_reports_minimax_openclaw_manual_auth_command(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            with mock.patch.dict(
                "os.environ",
                {"HOME": str(root / "home"), "OPENCLAW_STATE_DIR": str(root / "home" / ".openclaw")},
            ):
                status = backend.dispatch("get_minimax_openclaw_auth_status_command", {})
            self.assertFalse(status["authenticated"])
            self.assertIn("credentialsPath", status)

            with mock.patch.dict(
                "os.environ",
                {"HOME": str(root / "home"), "OPENCLAW_STATE_DIR": str(root / "home" / ".openclaw")},
            ):
                with mock.patch(
                    "grant_agent.web_backend._request_minimax_oauth_code",
                    side_effect=RuntimeError("network unavailable"),
                ):
                    start = backend.dispatch(
                        "start_minimax_openclaw_auth_command",
                        {"payload": {"region": "global"}},
                    )
            self.assertTrue(start["manualRequired"])
            self.assertIn("openclaw models auth login", start["command"])
            self.assertEqual(start["method"], "oauth")

    def test_web_backend_starts_minimax_oauth_user_code_session(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            with mock.patch.dict(
                "os.environ",
                {"HOME": str(root / "home"), "OPENCLAW_STATE_DIR": str(root / "home" / ".openclaw")},
            ):
                with mock.patch(
                    "grant_agent.web_backend._minimax_openclaw_auth_status",
                    return_value={"authenticated": False},
                ):
                    with mock.patch(
                        "grant_agent.web_backend._request_minimax_oauth_code",
                        return_value={
                            "user_code": "MM-1234",
                            "verification_uri": "https://api.minimax.io/oauth/verify",
                            "state": "",
                            "interval": 2000,
                            "expired_in": 1990000000000,
                        },
                    ):
                        result = backend.dispatch(
                            "start_minimax_openclaw_auth_command",
                            {"payload": {"region": "global"}},
                        )

            self.assertTrue(result["manualRequired"])
            self.assertEqual(result["providerId"], "minimax-portal")
            self.assertEqual(result["userCode"], "MM-1234")
            self.assertEqual(result["verificationUrl"], "https://api.minimax.io/oauth/verify")
            self.assertTrue(result["sessionId"])

    def test_web_backend_completes_minimax_oauth_user_code_session(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            session = MiniMaxOAuthSession(
                verifier="verifier",
                state="state",
                region="global",
                user_code="MM-1234",
                verification_url="https://api.minimax.io/oauth/verify",
                interval_ms=2000,
                expires_at_ms=1990000000000,
            )

            with mock.patch.dict(
                "os.environ",
                {"HOME": str(root), "OPENCLAW_STATE_DIR": str(root / ".openclaw")},
            ):
                with mock.patch.dict(
                    "grant_agent.web_backend._MINIMAX_OAUTH_SESSIONS",
                    {"minimax": session},
                    clear=True,
                ):
                    with mock.patch(
                        "grant_agent.web_backend._poll_minimax_oauth_token",
                        return_value={
                            "pending": False,
                            "access": "access",
                            "refresh": "refresh",
                            "expires": 1990000000000,
                        },
                    ):
                        with mock.patch(
                            "grant_agent.web_backend._minimax_openclaw_auth_status",
                            return_value={"authenticated": True},
                        ):
                            result = backend.dispatch(
                                "complete_minimax_openclaw_auth_command",
                                {"payload": {"sessionId": "minimax"}},
                            )

            self.assertTrue(result["authenticated"])
            auth_store = root / ".openclaw" / "agents" / "main" / "agent" / "auth-profiles.json"
            payload = json.loads(auth_store.read_text(encoding="utf-8"))
            credential = payload["profiles"]["minimax-portal:default"]
            self.assertEqual(credential["provider"], "minimax-portal")
            self.assertEqual(credential["access"], "access")

    def test_minimax_status_does_not_claim_auth_store_source_without_profile(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            home = root / "home"
            auth_store = home / ".openclaw" / "agents" / "main" / "agent" / "auth-profiles.json"
            auth_store.parent.mkdir(parents=True)
            auth_store.write_text(
                json.dumps({"version": 1, "profiles": {"openai-codex:test": {"provider": "openai-codex"}}}),
                encoding="utf-8",
            )
            backend = FluxioWebBackend(root, root)

            with mock.patch.dict(
                "os.environ",
                {"HOME": str(home), "OPENCLAW_STATE_DIR": str(home / ".openclaw")},
            ):
                status = backend.dispatch("get_minimax_openclaw_auth_status_command", {})

            self.assertFalse(status["authenticated"])
            self.assertIsNone(status["source"])

    def test_openai_api_key_does_not_impersonate_codex_oauth(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            with mock.patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
                with mock.patch(
                    "grant_agent.web_backend._codex_cli_login_status",
                    return_value={"authenticated": False, "source": None},
                ):
                    with mock.patch(
                        "grant_agent.web_backend._provider_presence",
                        return_value={"openai-codex": False},
                    ):
                        status = backend.dispatch("get_openai_codex_oauth_status_command", {})

            self.assertFalse(status["authenticated"])
            self.assertEqual(status["refreshTokenCopies"], "none")

    def test_copied_openclaw_profile_does_not_own_codex_oauth(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            home = root / "home"
            auth_store = home / ".openclaw" / "agents" / "main" / "agent" / "auth-profiles.json"
            auth_store.parent.mkdir(parents=True)
            auth_store.write_text(
                '{"profiles":{"openai-codex:test@example.com":{"provider":"openai-codex","access":"token","refresh":"refresh"}}}',
                encoding="utf-8",
            )
            backend = FluxioWebBackend(root, root)

            with mock.patch.dict("os.environ", {"HOME": str(home), "OPENCLAW_STATE_DIR": str(home / ".openclaw")}):
                status = backend.dispatch("get_openai_codex_oauth_status_command", {})

            self.assertFalse(status["authenticated"])
            self.assertIsNone(status["source"])
            self.assertEqual(status["consumerBindings"]["openclaw"], "loopback-openai-broker")
            self.assertEqual(status["refreshTokenCopies"], "none")

    def test_web_backend_prefers_authenticated_codex_cli_over_stale_runtime_profiles(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            with mock.patch(
                "grant_agent.web_backend._codex_cli_login_status",
                return_value={
                    "authenticated": True,
                    "source": "codex-cli-chatgpt",
                    "message": "Logged in using ChatGPT",
                },
            ):
                with mock.patch(
                    "grant_agent.web_backend._provider_presence",
                    return_value={"openai-codex": True},
                ):
                    status = backend.dispatch(
                        "get_openai_codex_oauth_status_command",
                        {},
                    )

            self.assertTrue(status["authenticated"])
            self.assertEqual(status["source"], "codex-cli-chatgpt")
            self.assertTrue(status["codexStatus"]["authenticated"])
            self.assertEqual(status["credentialOwner"], "codex-cli")
            self.assertEqual(status["refreshTokenCopies"], "none")

    def test_hermes_auth_store_does_not_own_codex_oauth(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            home = root / "home"
            backend = FluxioWebBackend(root, root)

            with mock.patch.dict(
                "os.environ",
                {
                    "HOME": str(home),
                    "OPENCLAW_STATE_DIR": str(home / ".openclaw"),
                    "OPENAI_API_KEY": "",
                    "FLUXIO_OPENAI_CODEX_OAUTH_PRESENT": "",
                },
            ):
                with mock.patch("grant_agent.web_backend.shutil.which", return_value="wsl"):
                    with mock.patch(
                        "grant_agent.web_backend.subprocess.run",
                        return_value=mock.Mock(
                            returncode=0,
                            stdout="openai-codex: logged in\n",
                            stderr="",
                        ),
                    ):
                        status = backend.dispatch("get_openai_codex_oauth_status_command", {})

            self.assertFalse(status["authenticated"])
            self.assertIsNone(status["source"])
            self.assertEqual(status["consumerBindings"]["hermes"], "loopback-openai-broker")

    def test_agent_chat_command_runs_openclaw_agent_with_selected_non_codex_route(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            workspace = root / "workspace"
            workspace.mkdir()
            backend = FluxioWebBackend(root, root)
            setup_calls: list[list[str]] = []
            run_calls: list[list[str]] = []

            def fake_setup(args, **kwargs):
                setup_calls.append(list(args))
                return {}

            def fake_capture(args, **kwargs):
                run_calls.append(list(args))
                payload = {"reply": "Hello from the selected model."}
                return payload, json.dumps(payload), "", 42

            with mock.patch("grant_agent.web_backend.shutil.which", return_value="openclaw"):
                with mock.patch("grant_agent.web_backend._run_process", side_effect=fake_setup):
                    with mock.patch("grant_agent.web_backend._run_process_capture", side_effect=fake_capture):
                        result = backend.dispatch(
                            "send_agent_chat_command",
                            {
                                "payload": {
                                    "runtime": "openclaw",
                                    "message": "hello",
                                    "workspaceId": "workspace_primary",
                                    "workspacePath": str(workspace),
                                    "route": {
                                        "role": "executor",
                                        "provider": "openrouter",
                                        "model": "openai/gpt-5.3-codex",
                                        "effort": "medium",
                                    },
                                }
                            },
                        )

            self.assertEqual(result["reply"], "Hello from the selected model.")
            self.assertEqual(run_calls[-1][1], "agent")
            self.assertIn("--agent", run_calls[-1])
            self.assertIn("--message", run_calls[-1])
            self.assertNotIn("--local", run_calls[-1])
            self.assertEqual(setup_calls[-1][1:3], ["agents", "add"])
            self.assertIn("openai/gpt-5.3-codex", setup_calls[-1])

    def test_agent_chat_command_uses_codex_cli_when_runtime_is_codex(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            workspace = root / "workspace"
            workspace.mkdir()
            backend = FluxioWebBackend(root, root)
            calls: list[list[str]] = []
            call_kwargs: list[dict[str, object]] = []

            def fake_capture(args, **kwargs):
                calls.append(list(args))
                call_kwargs.append(dict(kwargs))
                output_path = pathlib.Path(args[args.index("--output-last-message") + 1])
                output_path.write_text("pong", encoding="utf-8")
                return {"type": "turn.completed"}, '{"type":"turn.completed"}', "", 35

            with mock.patch("grant_agent.web_backend._resolve_codex_cli", return_value="codex"):
                with mock.patch("grant_agent.web_backend._run_process_capture", side_effect=fake_capture):
                    result = backend.dispatch(
                        "send_agent_chat_command",
                        {
                            "payload": {
                                "runtime": "codex",
                                "message": "hello",
                                "workspaceId": "workspace_primary",
                                "workspacePath": str(workspace),
                                "route": {
                                    "role": "executor",
                                    "provider": "openai",
                                    "model": "gpt-5.3-codex",
                                    "effort": "medium",
                                },
                            }
                        },
                    )

            self.assertEqual(result["reply"], "pong")
            self.assertEqual(calls[-1][1], "exec")
            self.assertIn("gpt-5.3-codex", calls[-1])
            self.assertEqual(calls[-1][-1], "-")
            self.assertIn("Latest user message:", str(call_kwargs[-1]["stdin_text"]))
            self.assertIn("User: hello", str(call_kwargs[-1]["stdin_text"]))
            self.assertIn("--config", calls[-1])
            self.assertEqual(
                calls[-1][calls[-1].index("--config") + 1],
                'model_reasoning_effort="medium"',
            )

    def test_agent_chat_prefers_minimax_portal_when_oauth_profile_is_connected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            home = root / "home"
            auth_store = home / ".openclaw" / "agents" / "main" / "agent" / "auth-profiles.json"
            auth_store.parent.mkdir(parents=True)
            auth_store.write_text(
                '{"profiles":{"minimax-portal:default":{"provider":"minimax-portal","access":"token","refresh":"refresh"}}}',
                encoding="utf-8",
            )
            backend = FluxioWebBackend(root, root)

            with mock.patch.dict(
                "os.environ",
                {
                    "HOME": str(home),
                    "OPENCLAW_STATE_DIR": str(home / ".openclaw"),
                    "MINIMAX_API_KEY": "",
                    "MINIMAX_OAUTH_TOKEN": "",
                },
            ):
                route = backend._chat_route(
                    {"route": {"provider": "minimax", "model": "MiniMax-M2.7", "effort": "low"}}
                )

            self.assertEqual(route["provider"], "minimax-portal")
            self.assertEqual(route["model_id"], "minimax-portal/MiniMax-M3")

    def test_hermes_chat_sends_normalized_minimax_m3_route(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            home = root / "home"
            workspace = root / "workspace"
            workspace.mkdir()
            auth_store = home / ".openclaw" / "agents" / "main" / "agent" / "auth-profiles.json"
            auth_store.parent.mkdir(parents=True)
            auth_store.write_text(
                '{"profiles":{"minimax-portal:default":{"provider":"minimax-portal","access":"token","refresh":"refresh"}}}',
                encoding="utf-8",
            )
            backend = FluxioWebBackend(root, root)
            calls: list[list[str]] = []

            def fake_capture(args, **kwargs):
                calls.append(list(args))
                payload = {"reply": "M3 frontend route ready."}
                return payload, json.dumps(payload), "", 44

            with mock.patch.dict(
                "os.environ",
                {
                    "HOME": str(home),
                    "OPENCLAW_STATE_DIR": str(home / ".openclaw"),
                    "MINIMAX_API_KEY": "",
                    "MINIMAX_OAUTH_TOKEN": "",
                },
            ):
                with mock.patch("grant_agent.web_backend.shutil.which", return_value="hermes"):
                    with mock.patch("grant_agent.web_backend._run_process_capture", side_effect=fake_capture):
                        result = backend.dispatch(
                            "send_agent_chat_command",
                            {
                                "payload": {
                                    "runtime": "hermes",
                                    "message": "tighten the frontend",
                                    "workspaceId": "workspace_primary",
                                    "workspacePath": str(workspace),
                                    "route": {
                                        "role": "executor",
                                        "provider": "minimax",
                                        "model": "MiniMax-M2.7",
                                        "effort": "high",
                                    },
                                }
                            },
                        )

            self.assertEqual(result["runtime"], "hermes")
            self.assertEqual(result["route"]["provider"], "minimax-oauth")
            self.assertEqual(result["route"]["model"], "MiniMax-M3")
            self.assertIn("--model", calls[-1])
            self.assertEqual(calls[-1][calls[-1].index("--model") + 1], "MiniMax-M3")
            self.assertIn("--provider", calls[-1])
            self.assertEqual(calls[-1][calls[-1].index("--provider") + 1], "minimax-oauth")
            proof = json.loads((root / ".agent_control" / "runtime_route_proof.json").read_text(encoding="utf-8"))
            self.assertEqual(proof["runtime"], "hermes")
            self.assertEqual(proof["provider"], "minimax-oauth")
            self.assertEqual(proof["model"], "MiniMax-M3")

    def test_hermes_chat_maps_runtime_provider_alias_to_codex_route(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            workspace = root / "workspace"
            workspace.mkdir()
            backend = FluxioWebBackend(root, root)
            calls: list[list[str]] = []

            def fake_capture(args, **kwargs):
                calls.append(list(args))
                payload = {"reply": "# Vibe Coding Platform"}
                return payload, json.dumps(payload), "", 25

            with mock.patch("grant_agent.web_backend.shutil.which", return_value="hermes"):
                with mock.patch(
                    "grant_agent.web_backend._run_process_capture",
                    side_effect=fake_capture,
                ):
                    result = backend.dispatch(
                        "send_agent_chat_command",
                        {
                            "payload": {
                                "runtime": "hermes",
                                "harnessId": "fluxio-hybrid",
                                "message": "Inspect README.md only.",
                                "workspacePath": str(workspace),
                                "route": {
                                    "role": "executor",
                                    "provider": "hermes",
                                },
                            }
                        },
                    )

            self.assertEqual(result["runtime"], "hermes")
            self.assertEqual(result["route"]["provider"], "openai-codex")
            self.assertEqual(result["route"]["model"], "gpt-5.6-sol")
            self.assertEqual(
                calls[-1][calls[-1].index("--provider") + 1],
                "openai-codex",
            )
            self.assertEqual(
                calls[-1][calls[-1].index("--model") + 1],
                "gpt-5.6-sol",
            )

    def test_agent_chat_extracts_runtime_model_message_from_json_string_reply(self) -> None:
        from grant_agent.web_backend import _extract_model_reply

        reply = _extract_model_reply(
            {
                "reply": json.dumps(
                    {
                        "sessionId": "mission-chat-example",
                        "runtime": "hermes",
                        "toolTimeline": [
                            {
                                "kind": "operator.message",
                                "summary": "Can you answer this mission?",
                            },
                            {
                                "kind": "runtime.model_message",
                                "summary": "This is the visible Hermes answer.",
                            },
                        ],
                    }
                )
            }
        )

        self.assertEqual(reply, "This is the visible Hermes answer.")

    def test_agent_chat_extracts_model_message_from_fluxio_event_output(self) -> None:
        from grant_agent.web_backend import _extract_model_reply

        reply = _extract_model_reply(
            {
                "output": "FLUXIO_EVENT:"
                + json.dumps(
                    {
                        "kind": "runtime.model_message",
                        "message": "OpenCode produced a real visible answer.",
                        "status": "running",
                    }
                )
            }
        )

        self.assertEqual(reply, "OpenCode produced a real visible answer.")

    def test_agent_chat_prompt_quotes_history_so_old_exact_reply_cannot_override_latest(self) -> None:
        prompt = web_backend._chat_prompt(
            {
                "message": "Reply exactly: FRESH_OPENCODE_GO_TOKEN",
                "history": [
                    {
                        "role": "user",
                        "text": "Reply exactly: STALE_OPENCODE_GO_TOKEN",
                    },
                    {
                        "role": "assistant",
                        "text": "STALE_OPENCODE_GO_TOKEN",
                    },
                ],
            }
        )

        self.assertIn("Treat prior conversation entries as quoted history only", prompt)
        self.assertIn("Recent conversation (quoted JSON history", prompt)
        self.assertIn('"text": "Reply exactly: STALE_OPENCODE_GO_TOKEN"', prompt)
        self.assertNotIn("User: Reply exactly: STALE_OPENCODE_GO_TOKEN", prompt)
        self.assertIn("Latest user message:\nUser: Reply exactly: FRESH_OPENCODE_GO_TOKEN", prompt)

    def test_chat_route_opencon_glm52_normalizes_to_openrouter_model_id(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            route = backend._chat_route({"route": {"provider": "opencon-pro", "model": "glm-5.2"}})

            self.assertEqual(route["provider"], "openrouter")
            self.assertEqual(route["model"], "z-ai/glm-5.2")
            self.assertEqual(route["model_id"], "openrouter/z-ai/glm-5.2")

    def test_chat_route_opencode_go_strips_provider_and_openrouter_model_prefixes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            direct_route = backend._chat_route(
                {"route": {"provider": "opencode-go", "model": "opencode-go/glm-5.2"}}
            )
            openrouter_route = backend._chat_route(
                {"route": {"provider": "opencode-go", "model": "openrouter/z-ai/glm-5.2"}}
            )

            self.assertEqual(direct_route["provider"], "opencode-go")
            self.assertEqual(direct_route["model"], "glm-5.2")
            self.assertEqual(direct_route["model_id"], "opencode-go/glm-5.2")
            self.assertEqual(openrouter_route["provider"], "opencode-go")
            self.assertEqual(openrouter_route["model"], "glm-5.2")
            self.assertEqual(openrouter_route["model_id"], "opencode-go/glm-5.2")

    def test_chat_route_opencode_go_supports_current_plan_models(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            m3_route = backend._chat_route(
                {"route": {"provider": "opencode-go", "model": "opencode-go/minimax-m3"}}
            )
            qwen_route = backend._chat_route(
                {"route": {"provider": "opencode-go", "model": "opencode-go/qwen3.7-max"}}
            )

            self.assertEqual(m3_route["provider"], "opencode-go")
            self.assertEqual(m3_route["model"], "minimax-m3")
            self.assertEqual(m3_route["model_id"], "opencode-go/minimax-m3")
            self.assertEqual(qwen_route["model"], "qwen3.7-max")
            self.assertEqual(qwen_route["model_id"], "opencode-go/qwen3.7-max")

    def test_agent_chat_command_runs_native_opencode_runtime(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            workspace = root / "workspace"
            workspace.mkdir()
            backend = FluxioWebBackend(root, root)
            calls: list[list[str]] = []

            def fake_capture(args, **kwargs):
                calls.append(list(args))
                stdout = "FLUXIO_EVENT:" + json.dumps(
                    {
                        "kind": "runtime.model_message",
                        "message": "OpenCode chat works.",
                        "status": "running",
                    }
                )
                return {"output": stdout}, stdout, "", 55

            with mock.patch("grant_agent.web_backend.shutil.which", return_value="opencode"):
                with mock.patch("grant_agent.web_backend._run_process_capture", side_effect=fake_capture):
                    result = backend.dispatch(
                        "send_agent_chat_command",
                        {
                            "payload": {
                                "runtime": "opencode",
                                "message": "hello",
                                "workspaceId": "workspace_primary",
                                "workspacePath": str(workspace),
                                "route": {
                                    "role": "executor",
                                    "provider": "openrouter",
                                    "model": "deepseek/deepseek-v4-flash",
                                    "effort": "medium",
                                },
                            }
                        },
                    )

            self.assertEqual(result["runtime"], "opencode")
            self.assertEqual(result["reply"], "OpenCode chat works.")
            self.assertEqual(calls[-1][1:3], ["-m", "grant_agent.opencode_bridge"])
            self.assertIn("openrouter/deepseek/deepseek-v4-flash", calls[-1])

    def test_agent_chat_uses_wsl_hermes_when_native_cli_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            workspace = root / "workspace"
            workspace.mkdir()
            backend = FluxioWebBackend(root, root)
            calls: list[list[str]] = []

            def fake_which(name, *args, **kwargs):  # noqa: ANN001
                if name == "wsl":
                    return "wsl"
                return None

            def fake_capture(args, **kwargs):
                calls.append(list(args))
                payload = {"reply": "Hermes via WSL."}
                return payload, json.dumps(payload), "", 40

            with mock.patch("grant_agent.web_backend.shutil.which", side_effect=fake_which):
                with mock.patch("grant_agent.web_backend._wsl_has_command", return_value=True):
                    with mock.patch("grant_agent.web_backend._run_process_capture", side_effect=fake_capture):
                        result = backend.dispatch(
                            "send_agent_chat_command",
                            {
                                "payload": {
                                    "runtime": "hermes",
                                    "message": "hello",
                                    "workspaceId": "workspace_primary",
                                    "workspacePath": str(workspace),
                                    "route": {
                                        "role": "executor",
                                        "provider": "anthropic",
                                        "model": "claude-sonnet-4.5",
                                        "effort": "medium",
                                    },
                                }
                            },
                        )

            self.assertEqual(result["runtime"], "hermes")
            self.assertEqual(result["reply"], "Hermes via WSL.")
            self.assertEqual(calls[-1][0], "wsl")
            self.assertEqual(calls[-1][1:3], ["bash", "-lc"])
            self.assertIn("hermes chat -q", calls[-1][3])

    def test_runtime_route_proof_reports_wsl_hermes_command(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            proof_path = root / ".agent_control" / "runtime_route_proof.json"
            proof_path.parent.mkdir(parents=True, exist_ok=True)
            proof_path.write_text(
                json.dumps(
                    {
                        "runtime": "hermes",
                        "provider": "minimax-oauth",
                        "model": "MiniMax-M3",
                        "replyPreview": "MiniMax-M3 answered through Hermes.",
                    }
                ),
                encoding="utf-8",
            )

            def fake_which(name, *args, **kwargs):  # noqa: ANN001
                if name == "wsl":
                    return "wsl"
                return None

            def fake_run(args, **kwargs):  # noqa: ANN001
                script = str(args[-1])
                if "command -v hermes" in script:
                    return mock.Mock(
                        returncode=0,
                        stdout="/home/kali/.local/bin/hermes\n",
                        stderr="",
                    )
                if "hermes --version" in script:
                    return mock.Mock(
                        returncode=0,
                        stdout="Hermes Agent v0.14.0\n",
                        stderr="",
                    )
                return mock.Mock(returncode=1, stdout="", stderr="")

            with mock.patch("grant_agent.web_backend.os.name", "nt"):
                with mock.patch("grant_agent.web_backend.shutil.which", side_effect=fake_which):
                    with mock.patch("grant_agent.web_backend.subprocess.run", side_effect=fake_run):
                        status = backend._runtime_route_proof_status(root)

            self.assertTrue(status["hermesCommandVisible"])
            self.assertEqual(status["hermesCommand"], "wsl:/home/kali/.local/bin/hermes")
            self.assertEqual(status["hermesCommandSource"], "wsl")
            self.assertEqual(status["hermesVersion"], "Hermes Agent v0.14.0")
            self.assertTrue(status["minimaxM3Verified"])

    def test_web_backend_starts_direct_openai_codex_oauth(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            with mock.patch(
                "grant_agent.web_backend._openai_codex_oauth_status",
                return_value={"authenticated": False},
            ):
                result = backend.dispatch("start_openai_codex_oauth_command", {})

            self.assertEqual(result["status"], "manual_required")
            self.assertEqual(result["method"], "oauth")
            self.assertIn("https://auth.openai.com/oauth/authorize", result["authUrl"])
            self.assertIn("code_challenge=", result["authUrl"])
            self.assertNotIn("codex/device", result["authUrl"])
            self.assertEqual(result["callbackPort"], 1455)
            self.assertIn("/api/codex/login/browser-relay/complete/", result["relayUrl"])
            self.assertIn("--relay-token", result["helperCommand"])

    def test_openai_codex_oauth_completion_uses_only_active_session(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            session = OpenAICodexOAuthSession(
                verifier="verifier",
                state="state",
                auth_url="https://auth.openai.com/oauth/authorize",
            )

            with mock.patch.dict(
                "grant_agent.web_backend._OPENAI_CODEX_OAUTH_SESSIONS",
                {"only": session},
                clear=True,
            ):
                with mock.patch(
                    "grant_agent.web_backend._exchange_openai_codex_authorization_code",
                    return_value={"access": "token", "refresh": "refresh", "expires": 1770000000000},
                ) as exchange_mock:
                    with mock.patch(
                        "grant_agent.web_backend._write_openai_codex_auth_profile",
                        return_value={"profileId": "openai-codex:default"},
                    ) as write_profile_mock:
                        with mock.patch(
                            "grant_agent.web_backend._openai_codex_oauth_status",
                            return_value={"authenticated": True},
                        ):
                            result = backend.dispatch(
                                "complete_openai_codex_oauth_command",
                                {"callback": "http://localhost:1455/auth/callback?code=abc&state=state"},
                            )

            self.assertTrue(result["authenticated"])
            exchange_mock.assert_called_once_with(
                "abc",
                "verifier",
                redirect_uri=web_backend.OPENAI_CODEX_REDIRECT_URI,
            )
            write_profile_mock.assert_called_once()

    def test_openai_codex_oauth_relay_completes_relative_callback_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            session = OpenAICodexOAuthSession(
                verifier="verifier",
                state="state",
                auth_url="https://auth.openai.com/oauth/authorize",
                relay_token_hash=web_backend._sha256_hex("relay-token"),
            )

            with mock.patch.dict(
                "grant_agent.web_backend._OPENAI_CODEX_OAUTH_SESSIONS",
                {"only": session},
                clear=True,
            ):
                with mock.patch(
                    "grant_agent.web_backend._exchange_openai_codex_authorization_code",
                    return_value={"access": "token", "refresh": "refresh", "expires": 1770000000000},
                ) as exchange_mock:
                    with mock.patch(
                        "grant_agent.web_backend._write_openai_codex_auth_profile",
                        return_value={"profileId": "openai-codex:default"},
                    ):
                        with mock.patch(
                            "grant_agent.web_backend._openai_codex_oauth_status",
                            return_value={"authenticated": True},
                        ):
                            result = backend.complete_openai_codex_oauth_relay(
                                session_id="only",
                                payload={"callbackPath": "/auth/callback?code=abc&state=state"},
                                authorization="Bearer relay-token",
                            )

            self.assertTrue(result["authenticated"])
            exchange_mock.assert_called_once_with(
                "abc",
                "verifier",
                redirect_uri=web_backend.OPENAI_CODEX_REDIRECT_URI,
            )

    def test_openai_codex_oauth_session_status_reports_single_active_session(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            session = OpenAICodexOAuthSession(
                verifier="verifier",
                state="state",
                auth_url="https://auth.openai.com/oauth/authorize",
            )

            with mock.patch.dict(
                "grant_agent.web_backend._OPENAI_CODEX_OAUTH_SESSIONS",
                {"active": session},
                clear=True,
            ):
                result = backend.dispatch("get_openai_codex_oauth_session_command", {})

            self.assertTrue(result["active"])
            self.assertEqual(result["count"], 1)
            self.assertEqual(result["sessionId"], "active")

    def test_account_config_is_local_and_password_is_required(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            self.assertEqual(backend.username, "admin")
            self.assertTrue((root / ".agent_control" / "neyvia_web_admin.json").exists())
            self.assertTrue((root / ".agent_control" / "neyvia_admin_password.txt").exists())
            self.assertIsNone(backend.login({"username": "admin", "password": "wrong"}))
            password_text = (root / ".agent_control" / "neyvia_admin_password.txt").read_text(
                encoding="utf-8"
            )
            password_line = next(line for line in password_text.splitlines() if line.startswith("Password: "))
            token = backend.login(
                {
                    "username": " Admin ",
                    "password": password_line.replace("Password: ", "", 1),
                }
            )
            self.assertIsInstance(token, str)
            self.assertEqual(backend.sessions[str(token)]["role"], "account")

    def test_additional_local_user_can_login(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            _, password, password_path = add_or_reset_admin_user(
                root,
                username="paul",
                display_name="Paul",
            )
            backend = FluxioWebBackend(root, root)

            self.assertTrue(password_path.exists())
            self.assertIsNone(backend.login({"username": "paul", "password": "wrong"}))
            token = backend.login({"username": "paul", "password": password})
            self.assertIsInstance(token, str)
            self.assertEqual(backend.sessions[str(token)]["displayName"], "Paul")

    def test_auth_status_exposes_local_account_hints_without_session(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            add_or_reset_admin_user(root, username="theo", display_name="Theo")
            backend = FluxioWebBackend(root, root)

            class DummyHeaders:
                def get(self, _key: str) -> str:
                    return ""

            class DummyHandler:
                def __init__(self) -> None:
                    self.headers = DummyHeaders()

            status = backend.session_status(DummyHandler())
            self.assertFalse(status["authenticated"])
            self.assertIsNone(status["user"])
            hints = status.get("accountHints")
            self.assertIsInstance(hints, list)
            usernames = [item.get("username") for item in hints if isinstance(item, dict)]
            self.assertIn("admin", usernames)
            self.assertIn("theo", usernames)

    def test_environment_account_aliases_can_login_without_writing_password_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            with mock.patch.dict(
                "os.environ",
                {
                    "SYNTELOS_ACCOUNT_USER": "theo",
                    "SYNTELOS_ACCOUNT_DISPLAY_NAME": "Theo",
                    "SYNTELOS_ACCOUNT_PASSWORD": "local-password",
                },
            ):
                backend = FluxioWebBackend(root, root)

            self.assertFalse((root / ".agent_control" / "neyvia_admin_password.txt").exists())
            token = backend.login({"username": "theo", "password": "local-password"})
            self.assertIsInstance(token, str)
            self.assertEqual(backend.sessions[str(token)]["displayName"], "Theo")

    def test_public_https_url_is_written_to_password_note(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            FluxioWebBackend(root, root, public_url="https://syntelos.example.test")

            password_text = (root / ".agent_control" / "neyvia_admin_password.txt").read_text(
                encoding="utf-8"
            )
            self.assertIn("URL: https://syntelos.example.test", password_text)

    def test_list_workspace_directory_command_returns_directory_entries(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            workspace = root / "workspace"
            docs = workspace / "docs"
            workspace.mkdir()
            docs.mkdir()
            (workspace / "README.md").write_text("# test\n", encoding="utf-8")
            backend = FluxioWebBackend(root, root)

            result = backend.dispatch(
                "list_workspace_directory_command",
                {"path": str(workspace)},
            )

            self.assertEqual(result["currentPath"], str(workspace.resolve()))
            self.assertEqual(result["parentPath"], str(workspace.parent.resolve()))
            names = {(entry["name"], entry["isDirectory"]) for entry in result["entries"]}
            self.assertIn(("docs", True), names)
            self.assertIn(("README.md", False), names)
            self.assertIn(str(root.resolve()), result["roots"])

    def test_search_workspace_directories_command_returns_matching_folders(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            workspace = root / "workspace"
            docs = workspace / "mission-docs"
            nested = workspace / "src" / "agent-docs"
            nested.mkdir(parents=True)
            docs.mkdir(parents=True)
            backend = FluxioWebBackend(root, root)

            result = backend.dispatch(
                "search_workspace_directories_command",
                {
                    "query": "docs",
                    "path": str(workspace),
                    "root": "local",
                    "maxDepth": 3,
                },
            )

            paths = {entry["path"] for entry in result["entries"]}
            self.assertIn(str(docs.resolve()), paths)
            self.assertIn(str(nested.resolve()), paths)
            self.assertEqual(result["root"], "local")
            self.assertIn(str(root.resolve()), result["roots"])

    def test_real_agent_runtime_proof_status_reads_verifier_reports(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            out_dir = root / "tmp-ui-checks" / "real-agent-conversation-proof" / "20260616-180638"
            out_dir.mkdir(parents=True)
            report_path = out_dir / "real-agent-conversation-check.json"
            agent_screenshot = out_dir / "agent-real-conversation-proof.png"
            preview_screenshot = out_dir / "agent-produced-output-preview.png"
            agent_screenshot.write_bytes(b"agent screenshot proof")
            preview_screenshot.write_bytes(b"preview screenshot proof")
            report = {
                "schema": "fluxio.real_agent_conversation_proof.v1",
                "createdAt": "2026-06-16T18:06:38+00:00",
                "root": str(root),
                "status": "partial",
                "passed": True,
                "corePassed": True,
                "runtimeSessionId": "hermes-session",
                "reportPath": str(report_path),
                "proofBags": {
                    "fresh_hermes_round": {
                        "status": "collected",
                        "detail": "Fresh hermes round produced a substantive real assistant reply.",
                        "model": "openai-codex/gpt-5.5 via WSL",
                    },
                    "fresh_openclaw_round": {"status": "skipped"},
                    "recovered_openclaw_session": {"status": "skipped"},
                    "agent_ui_screenshot": {
                        "label": "Agent UI screenshot",
                        "status": "collected",
                        "screenshot": str(agent_screenshot),
                    },
                    "produced_output_preview": {
                        "label": "Produced output Preview screenshot",
                        "status": "collected",
                        "screenshot": str(preview_screenshot),
                    },
                },
                "missionDetailSummary": {
                    "dialogueCount": 1,
                    "dialogueCaptureModes": ["fresh-runtime-command"],
                    "artifactGatePassed": True,
                },
                "screenshots": {
                    "agentConversation": str(agent_screenshot),
                    "producedOutputPreview": str(preview_screenshot),
                },
            }
            report_path.write_text(json.dumps(report), encoding="utf-8")
            backend = FluxioWebBackend(root, root)

            result = backend.dispatch("get_real_agent_runtime_proof_status_command", {})

            self.assertEqual(result["schema"], "fluxio.real_agent_runtime_proof_status.v1")
            hermes = result["runtimes"]["hermes"]
            self.assertEqual(hermes["runtime"], "hermes")
            self.assertTrue(hermes["freshRuntimeOutput"])
            self.assertEqual(hermes["runtimeSessionId"], "hermes-session")
            transcript = hermes["proofTranscriptReceipt"]
            self.assertEqual(transcript["schema"], "fluxio.real_agent_transcript_receipt.v1")
            self.assertEqual(transcript["status"], "fresh")
            self.assertEqual(transcript["source"], "fresh-runtime-command")
            self.assertTrue(transcript["hasRealTranscript"])
            self.assertEqual(transcript["dialogueCount"], 1)
            self.assertIn("1 dialogue turn", transcript["summaryLine"])
            self.assertEqual(hermes["transcriptSource"], "fresh-runtime-command")
            self.assertEqual(hermes["proofBagSummary"]["total"], 5)
            self.assertEqual(hermes["proofBagSummary"]["collectedCount"], 3)
            self.assertEqual(hermes["proofBagSummary"]["skippedCount"], 2)
            self.assertEqual(hermes["proofBagRows"][0]["bagId"], "fresh_hermes_round")
            expected_sha = hashlib.sha256(report_path.read_bytes()).hexdigest()
            self.assertEqual(hermes["proofEvidenceReceipt"]["schema"], "fluxio.real_agent_proof_evidence_receipt.v1")
            self.assertEqual(hermes["proofEvidenceReceipt"]["status"], "attached")
            self.assertEqual(hermes["proofEvidenceReceipt"]["reportPath"], str(report_path))
            self.assertEqual(hermes["proofEvidenceReceipt"]["sha256"], expected_sha)
            self.assertEqual(hermes["reportSha256"], expected_sha)
            self.assertEqual(hermes["reportSizeBytes"], report_path.stat().st_size)
            expected_agent_screenshot_sha = hashlib.sha256(agent_screenshot.read_bytes()).hexdigest()
            expected_preview_screenshot_sha = hashlib.sha256(preview_screenshot.read_bytes()).hexdigest()
            self.assertEqual(hermes["proofScreenshotReceiptCount"], 2)
            self.assertEqual(hermes["missingProofScreenshotReceiptCount"], 0)
            self.assertEqual(hermes["proofScreenshotReceipts"][0]["schema"], "fluxio.real_agent_proof_screenshot_receipt.v1")
            self.assertEqual(hermes["proofScreenshotReceipts"][0]["screenshotPath"], str(agent_screenshot))
            self.assertEqual(hermes["proofScreenshotReceipts"][0]["sha256"], expected_agent_screenshot_sha)
            self.assertEqual(hermes["proofScreenshotReceipts"][1]["sha256"], expected_preview_screenshot_sha)
            self.assertEqual(hermes["proofEvidenceHealth"]["schema"], "fluxio.real_agent_proof_evidence_health.v1")
            self.assertEqual(hermes["proofEvidenceHealth"]["status"], "complete")
            self.assertEqual(hermes["proofEvidenceHealth"]["reportAttachedCount"], 1)
            self.assertEqual(hermes["proofEvidenceHealth"]["screenshotAttachedCount"], 2)
            self.assertTrue(hermes["proofEvidenceHealth"]["allEvidenceAttached"])
            checklist = hermes["proofEvidenceChecklist"]
            self.assertEqual(checklist["schema"], "fluxio.real_agent_proof_evidence_checklist.v1")
            self.assertEqual(checklist["status"], "complete")
            self.assertEqual(checklist["attachedCount"], 3)
            self.assertEqual(checklist["missingCount"], 0)
            self.assertTrue(checklist["allRequiredAttached"])
            self.assertEqual(
                [item["id"] for item in checklist["items"]],
                ["verifier_report", "agent_ui_screenshot", "produced_output_preview"],
            )
            self.assertEqual(result["proofEvidenceChecklist"]["attachedCount"], 3)
            self.assertEqual(result["latestProofEvidenceReceipt"]["sha256"], expected_sha)
            self.assertEqual(result["proofEvidenceReceipts"][0]["sha256"], expected_sha)
            self.assertEqual(result["missingProofEvidenceReceiptCount"], 0)
            self.assertEqual(result["latestScreenshotProof"]["runtime"], "hermes")
            self.assertEqual(result["latestScreenshotProof"]["proofScreenshotReceiptCount"], 2)
            self.assertEqual(result["proofScreenshotReceiptCount"], 2)
            self.assertEqual(result["missingProofScreenshotReceiptCount"], 0)
            self.assertEqual(result["proofEvidenceHealth"]["status"], "complete")
            self.assertEqual(result["evidenceStatus"], "complete")
            self.assertEqual(result["proofBundleStatus"]["status"], "complete")
            self.assertEqual(result["proofBundleStatus"]["label"], "Complete evidence bundle")
            self.assertTrue(result["proofBundleStatus"]["latestReportComplete"])
            self.assertEqual(result["runtimes"]["openclaw"]["status"], "missing")
            timeline = result["proofRunTimeline"]
            self.assertEqual(timeline["schema"], "fluxio.real_agent_proof_run_timeline.v1")
            self.assertEqual(timeline["total"], 1)
            self.assertEqual(timeline["completeCount"], 1)
            self.assertEqual(timeline["rows"][0]["runtime"], "hermes")
            self.assertEqual(timeline["rows"][0]["evidenceStatus"], "complete")
            self.assertEqual(timeline["rows"][0]["evidenceChecklistMissingCount"], 0)
            self.assertEqual(timeline["rows"][0]["transcriptSource"], "fresh-runtime-command")
            self.assertEqual(
                timeline["rows"][0]["proofTranscriptReceipt"]["status"],
                "fresh",
            )
            self.assertEqual(timeline["rows"][0]["reportPath"], str(report_path))
            self.assertEqual(timeline["rows"][0]["reportSha256"], expected_sha)
            self.assertEqual(result["latestProofTranscriptReceipt"]["source"], "fresh-runtime-command")
            self.assertEqual(result["latestTranscriptProof"]["runtime"], "hermes")
            self.assertEqual(result["proofTranscriptReceiptCount"], 1)
            transcript_health = result["proofTranscriptHealth"]
            self.assertEqual(transcript_health["schema"], "fluxio.real_agent_transcript_health.v1")
            self.assertEqual(transcript_health["status"], "fresh")
            self.assertEqual(transcript_health["freshCount"], 1)
            self.assertEqual(transcript_health["realTranscriptCount"], 1)
            self.assertTrue(transcript_health["hasFreshTranscript"])
            self.assertTrue(result["hasFreshTranscriptProof"])
            self.assertFalse(transcript_health["needsFreshTranscript"])
            self.assertEqual(result["transcriptHealthStatus"], "fresh")
            self.assertEqual(result["nextTranscriptAction"], "Fresh real runtime transcript proof is attached.")

    def test_real_agent_runtime_proof_status_uses_short_cache(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            proof_status = {
                "schema": "fluxio.real_agent_runtime_proof_status.v1",
                "checkedAt": "2026-06-18T00:00:00+00:00",
                "latestCompleteProof": {
                    "runtime": "hermes",
                    "missionId": "mission_cached_complete",
                    "reportPath": str(root / "proof.json"),
                },
                "hasCompleteEvidenceBundle": True,
            }

            with mock.patch(
                "grant_agent.web_backend.build_real_agent_proof_status",
                return_value=proof_status,
            ) as build_status:
                first = backend.dispatch("get_real_agent_runtime_proof_status_command", {})
                second = backend.dispatch("get_real_agent_runtime_proof_status_command", {})

            self.assertEqual(build_status.call_count, 1)
            self.assertEqual(first["runtimeProofStatusCache"]["status"], "miss")
            self.assertEqual(second["runtimeProofStatusCache"]["status"], "hit")
            self.assertEqual(
                second["runtimeProofStatusCache"]["schema"],
                "fluxio.real_agent_runtime_proof_status_cache.v1",
            )
            self.assertEqual(second["latestCompleteProof"]["missionId"], "mission_cached_complete")
            cache_path = root / ".agent_control" / "real_agent_runtime_proof_status_cache.json"
            self.assertTrue(cache_path.exists())

            restarted_backend = FluxioWebBackend(root, root)
            with mock.patch(
                "grant_agent.web_backend.build_real_agent_proof_status",
                side_effect=AssertionError("persisted proof-status cache should avoid an immediate rescan"),
            ):
                restarted = restarted_backend.dispatch("get_real_agent_runtime_proof_status_command", {})

            self.assertEqual(restarted["runtimeProofStatusCache"]["status"], "disk-hit")
            self.assertEqual(restarted["runtimeProofStatusCache"]["freshness"], "persisted-cache")
            self.assertEqual(restarted["latestCompleteProof"]["missionId"], "mission_cached_complete")

    def test_real_agent_runtime_proof_status_reports_missing_transcript_health_without_reports(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            result = backend.dispatch("get_real_agent_runtime_proof_status_command", {})

            transcript_health = result["proofTranscriptHealth"]
            self.assertEqual(transcript_health["schema"], "fluxio.real_agent_transcript_health.v1")
            self.assertEqual(transcript_health["status"], "missing")
            self.assertEqual(transcript_health["receiptCount"], 0)
            self.assertEqual(transcript_health["realTranscriptCount"], 0)
            self.assertFalse(transcript_health["hasRealTranscript"])
            self.assertFalse(result["hasRealTranscriptProof"])
            self.assertEqual(result["transcriptHealthStatus"], "missing")
            self.assertIn("Run the real-agent verifier", result["nextTranscriptAction"])

    def test_real_agent_runtime_proof_status_flags_missing_screenshot_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            out_dir = root / "tmp-ui-checks" / "real-agent-conversation-proof" / "missing-screenshot"
            out_dir.mkdir(parents=True)
            report_path = out_dir / "real-agent-conversation-check.json"
            missing_screenshot = out_dir / "missing-agent-proof.png"
            report = {
                "schema": "fluxio.real_agent_conversation_proof.v1",
                "createdAt": "2026-06-16T18:06:38+00:00",
                "root": str(root),
                "runtime": "hermes",
                "status": "partial",
                "passed": True,
                "corePassed": True,
                "reportPath": str(report_path),
                "proofBags": {
                    "fresh_hermes_round": {
                        "status": "collected",
                        "detail": "Fresh hermes round produced a substantive real assistant reply.",
                    },
                    "agent_ui_screenshot": {
                        "label": "Agent UI screenshot",
                        "status": "collected",
                        "screenshot": str(missing_screenshot),
                    },
                },
                "missionDetailSummary": {
                    "dialogueCount": 1,
                    "dialogueCaptureModes": ["fresh-runtime-command"],
                    "artifactGatePassed": True,
                },
            }
            report_path.write_text(json.dumps(report), encoding="utf-8")
            backend = FluxioWebBackend(root, root)

            result = backend.dispatch("get_real_agent_runtime_proof_status_command", {})

            hermes = result["runtimes"]["hermes"]
            self.assertEqual(hermes["proofEvidenceHealth"]["status"], "missing_screenshot")
            self.assertEqual(hermes["proofEvidenceHealth"]["reportAttachedCount"], 1)
            self.assertEqual(hermes["proofEvidenceHealth"]["screenshotReceiptCount"], 1)
            self.assertEqual(hermes["proofEvidenceHealth"]["missingScreenshotReceiptCount"], 1)
            self.assertFalse(hermes["proofEvidenceHealth"]["allEvidenceAttached"])
            self.assertIn("browser capture", hermes["nextEvidenceAction"])
            self.assertEqual(hermes["nextProofCommand"]["schema"], "fluxio.real_agent_proof_action_command.v1")
            self.assertTrue(hermes["nextProofCommand"]["available"])
            self.assertEqual(hermes["nextProofCommand"]["runtime"], "hermes")
            self.assertTrue(hermes["nextProofCommand"]["withBrowser"])
            self.assertEqual(hermes["nextProofCommand"]["backendPayload"]["runtime"], "hermes")
            self.assertIn("real-agent-proof-run", hermes["nextProofCommand"]["argv"])
            self.assertIn("--with-browser", hermes["nextProofCommand"]["argv"])
            self.assertEqual(result["proofEvidenceHealth"]["status"], "missing_screenshot")
            self.assertEqual(result["missingProofScreenshotReceiptCount"], 1)

    def test_real_agent_runtime_proof_status_emits_authenticated_agent_ui_capture_command(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            mission_id = "real-agent-mission-command"
            out_dir = root / "tmp-ui-checks" / "real-agent-conversation-proof" / "agent-ui-command"
            out_dir.mkdir(parents=True)
            report_path = out_dir / "real-agent-conversation-check.json"
            report = {
                "schema": "fluxio.real_agent_conversation_proof.v1",
                "createdAt": "2026-06-17T03:20:00+00:00",
                "root": str(root),
                "runtime": "hermes",
                "status": "partial",
                "passed": True,
                "corePassed": True,
                "reportPath": str(report_path),
                "mission": {"missionId": mission_id},
                "proofBags": {
                    "fresh_hermes_round": {
                        "status": "collected",
                        "detail": "Fresh hermes round produced a substantive real assistant reply.",
                    },
                    "agent_ui_screenshot": {
                        "label": "Agent UI screenshot",
                        "status": "skipped",
                        "detail": "Authenticated Agent UI capture has not run yet.",
                    },
                    "produced_output_preview": {
                        "label": "Produced output Preview screenshot",
                        "status": "skipped",
                        "detail": "Preview capture has not run yet.",
                    },
                },
                "missionDetailSummary": {
                    "dialogueCount": 1,
                    "dialogueCaptureModes": ["fresh-runtime-command"],
                    "artifactGatePassed": True,
                },
            }
            report_path.write_text(json.dumps(report), encoding="utf-8")
            backend = FluxioWebBackend(root, root)

            result = backend.dispatch("get_real_agent_runtime_proof_status_command", {})

            command = result["nextProofCommand"]
            self.assertEqual(result["proofEvidenceChecklist"]["nextMissing"]["id"], "agent_ui_screenshot")
            self.assertEqual(command["schema"], "fluxio.real_agent_proof_action_command.v1")
            self.assertTrue(command["available"])
            self.assertEqual(command["runtime"], "agent-ui")
            self.assertEqual(command["backendCommand"], "run_authenticated_live_agent_proof_command")
            self.assertEqual(command["backendPayload"]["backendCommand"], "run_authenticated_live_agent_proof_command")
            self.assertEqual(command["backendPayload"]["missionId"], mission_id)
            self.assertIn("verify_authenticated_live_agent.py", command["commandLine"])
            self.assertIn("--mission-id", command["argv"])
            self.assertIn(mission_id, command["argv"])
            self.assertEqual(
                result["proofRunTimelineRows"][0]["nextProofCommand"]["backendCommand"],
                "run_authenticated_live_agent_proof_command",
            )

    def test_real_agent_runtime_proof_status_promotes_row_agent_ui_capture_command(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            proof_root = root / "tmp-ui-checks" / "real-agent-conversation-proof"
            hermes_dir = proof_root / "hermes"
            mixed_dir = proof_root / "mixed"
            hermes_dir.mkdir(parents=True)
            mixed_dir.mkdir(parents=True)
            mission_id = "real-agent-mission-row-command"
            hermes_path = hermes_dir / "real-agent-conversation-check.json"
            mixed_path = mixed_dir / "mixed-real-agent-runtime-proof.json"
            hermes_report = {
                "schema": "fluxio.real_agent_conversation_proof.v1",
                "createdAt": "2026-06-17T03:20:00+00:00",
                "root": str(root),
                "runtime": "hermes",
                "status": "partial",
                "passed": True,
                "corePassed": True,
                "reportPath": str(hermes_path),
                "mission": {"missionId": mission_id},
                "proofBags": {
                    "fresh_hermes_round": {"status": "collected"},
                    "agent_ui_screenshot": {"status": "skipped", "label": "Agent UI screenshot"},
                },
                "missionDetailSummary": {
                    "dialogueCount": 1,
                    "dialogueCaptureModes": ["fresh-runtime-command"],
                    "artifactGatePassed": True,
                },
            }
            mixed_report = {
                "schema": "fluxio.real_agent_mixed_runtime_proof.v1",
                "createdAt": "2026-06-17T03:25:00+00:00",
                "root": str(root),
                "runtime": "mixed",
                "status": "partial",
                "passed": True,
                "reportPath": str(mixed_path),
                "runs": [hermes_report],
            }
            hermes_path.write_text(json.dumps(hermes_report), encoding="utf-8")
            mixed_path.write_text(json.dumps(mixed_report), encoding="utf-8")
            backend = FluxioWebBackend(root, root)

            result = backend.dispatch("get_real_agent_runtime_proof_status_command", {})

            self.assertEqual(result["latest"]["runtime"], "mixed")
            self.assertEqual(result["nextProofCommand"]["backendCommand"], "run_authenticated_live_agent_proof_command")
            self.assertEqual(result["nextProofCommand"]["missionId"], mission_id)
            self.assertEqual(result["nextProofCommand"]["runtime"], "agent-ui")
            self.assertEqual(
                result["runtimes"]["hermes"]["nextProofCommand"]["backendCommand"],
                "run_authenticated_live_agent_proof_command",
            )

    def test_real_agent_runtime_proof_status_flags_partial_screenshot_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            out_dir = root / "tmp-ui-checks" / "real-agent-conversation-proof" / "partial-screenshot"
            out_dir.mkdir(parents=True)
            report_path = out_dir / "real-agent-conversation-check.json"
            agent_screenshot = out_dir / "agent-real-conversation-proof.png"
            agent_screenshot.write_bytes(b"agent screenshot proof")
            report = {
                "schema": "fluxio.real_agent_conversation_proof.v1",
                "createdAt": "2026-06-16T18:06:38+00:00",
                "root": str(root),
                "runtime": "hermes",
                "status": "partial",
                "passed": True,
                "corePassed": True,
                "reportPath": str(report_path),
                "proofBags": {
                    "fresh_hermes_round": {
                        "status": "collected",
                        "detail": "Fresh hermes round produced a substantive real assistant reply.",
                    },
                    "agent_ui_screenshot": {
                        "label": "Agent UI screenshot",
                        "status": "collected",
                        "screenshot": str(agent_screenshot),
                    },
                },
                "missionDetailSummary": {
                    "dialogueCount": 1,
                    "dialogueCaptureModes": ["fresh-runtime-command"],
                    "artifactGatePassed": True,
                },
            }
            report_path.write_text(json.dumps(report), encoding="utf-8")
            backend = FluxioWebBackend(root, root)

            result = backend.dispatch("get_real_agent_runtime_proof_status_command", {})

            hermes = result["runtimes"]["hermes"]
            self.assertEqual(hermes["proofEvidenceHealth"]["status"], "partial_screenshot")
            self.assertEqual(hermes["proofEvidenceHealth"]["reportAttachedCount"], 1)
            self.assertEqual(hermes["proofEvidenceHealth"]["screenshotReceiptCount"], 1)
            self.assertEqual(hermes["proofEvidenceHealth"]["screenshotAttachedCount"], 1)
            self.assertEqual(hermes["proofEvidenceHealth"]["missingScreenshotReceiptCount"], 0)
            self.assertEqual(hermes["proofEvidenceHealth"]["missingRequiredScreenshotCount"], 1)
            self.assertIn(
                "produced_output_preview",
                hermes["proofEvidenceHealth"]["missingRequiredScreenshotKeys"],
            )
            checklist = hermes["proofEvidenceChecklist"]
            self.assertEqual(checklist["status"], "partial_screenshot")
            self.assertEqual(checklist["attachedCount"], 2)
            self.assertEqual(checklist["missingCount"], 1)
            self.assertFalse(checklist["allRequiredAttached"])
            self.assertEqual(checklist["nextMissing"]["id"], "produced_output_preview")
            self.assertEqual(checklist["items"][2]["status"], "missing_required_screenshot")
            self.assertEqual(result["proofEvidenceChecklist"]["nextMissing"]["id"], "produced_output_preview")
            self.assertIn("Produced output Preview screenshot", hermes["nextEvidenceAction"])
            self.assertEqual(hermes["nextProofTarget"]["schema"], "fluxio.real_agent_proof_next_target.v1")
            self.assertEqual(hermes["nextProofTarget"]["kind"], "evidence")
            self.assertEqual(hermes["nextProofTarget"]["status"], "partial_screenshot")
            self.assertEqual(hermes["nextProofTarget"]["label"], "Produced output Preview screenshot")
            self.assertEqual(result["nextProofTarget"]["label"], "Produced output Preview screenshot")
            self.assertEqual(hermes["nextProofCommand"]["runtime"], "hermes")
            self.assertTrue(hermes["nextProofCommand"]["withBrowser"])
            self.assertIn("--runtime hermes", hermes["nextProofCommand"]["commandLine"])
            self.assertIn("--with-browser", hermes["nextProofCommand"]["commandLine"])
            self.assertEqual(result["nextProofCommand"]["runtime"], "hermes")
            self.assertTrue(result["nextProofCommand"]["withBrowser"])
            self.assertTrue(result["proofRunTimelineRows"][0]["nextProofCommand"]["withBrowser"])
            self.assertEqual(
                result["proofRunTimelineRows"][0]["evidenceChecklistNextMissingId"],
                "produced_output_preview",
            )
            self.assertFalse(hermes["proofEvidenceHealth"]["allEvidenceAttached"])
            self.assertEqual(result["proofEvidenceHealth"]["status"], "partial_screenshot")
            self.assertEqual(result["missingProofScreenshotReceiptCount"], 0)

    def test_real_agent_runtime_proof_status_reconciles_preview_bridge_screenshot_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            mission_id = "real-agent-mission-bridge"
            out_dir = root / "tmp-ui-checks" / "real-agent-conversation-proof" / "bridge-screenshot"
            out_dir.mkdir(parents=True)
            report_path = out_dir / "real-agent-conversation-check.json"
            bridge_dir = root / ".agent_control" / "mission_artifacts" / mission_id / "preview_bridge_proof"
            bridge_dir.mkdir(parents=True)
            preview_screenshot = bridge_dir / "agent-preview-after-click.png"
            preview_screenshot.write_bytes(b"preview bridge screenshot proof")
            bridge_proof_path = bridge_dir / "20260617030000_preview_bridge_proof.json"
            bridge_proof = {
                "schema": "fluxio.preview_bridge_proof.v1",
                "missionId": mission_id,
                "checkedAt": "2026-06-17T03:00:00+00:00",
                "status": "passed",
                "reportPath": str(report_path),
                "screenshots": {
                    "agentPreviewAfterClick": str(preview_screenshot),
                    "folderBrowser": str(bridge_dir / "folder-browser.png"),
                },
            }
            bridge_proof_path.write_text(json.dumps(bridge_proof), encoding="utf-8")
            report = {
                "schema": "fluxio.real_agent_conversation_proof.v1",
                "createdAt": "2026-06-17T03:00:00+00:00",
                "root": str(root),
                "runtime": "hermes",
                "status": "partial",
                "passed": True,
                "corePassed": True,
                "reportPath": str(report_path),
                "mission": {"missionId": mission_id},
                "proofBags": {
                    "fresh_hermes_round": {
                        "status": "collected",
                        "detail": "Fresh hermes round produced a substantive real assistant reply.",
                    },
                    "agent_ui_screenshot": {
                        "label": "Agent UI screenshot",
                        "status": "skipped",
                        "detail": "Browser conversation capture was not requested.",
                    },
                },
                "missionDetailSummary": {
                    "dialogueCount": 1,
                    "dialogueCaptureModes": ["fresh-runtime-command"],
                    "artifactGatePassed": True,
                },
            }
            report_path.write_text(json.dumps(report), encoding="utf-8")
            backend = FluxioWebBackend(root, root)

            result = backend.dispatch("get_real_agent_runtime_proof_status_command", {})

            hermes = result["runtimes"]["hermes"]
            self.assertEqual(hermes["proofEvidenceHealth"]["status"], "partial_screenshot")
            self.assertEqual(hermes["proofEvidenceHealth"]["screenshotAttachedCount"], 1)
            self.assertEqual(hermes["proofEvidenceHealth"]["missingRequiredScreenshotKeys"], ["agent_ui_screenshot"])
            self.assertIn(
                "produced_output_preview",
                hermes["proofEvidenceHealth"]["attachedRequiredScreenshotKeys"],
            )
            preview_item = next(
                item
                for item in hermes["proofEvidenceChecklist"]["items"]
                if item["id"] == "produced_output_preview"
            )
            self.assertTrue(preview_item["passed"])
            self.assertEqual(preview_item["source"], "preview-bridge-proof")
            self.assertEqual(preview_item["originalScreenshotKey"], "agentPreviewAfterClick")
            self.assertEqual(preview_item["bridgeProofPath"], str(bridge_proof_path))
            self.assertEqual(hermes["proofEvidenceChecklist"]["nextMissing"]["id"], "agent_ui_screenshot")
            self.assertEqual(result["proofEvidenceChecklist"]["nextMissing"]["id"], "agent_ui_screenshot")
            self.assertEqual(result["latestScreenshotProof"]["reportPath"], str(report_path))
            self.assertEqual(result["proofScreenshotReceipts"][0]["source"], "preview-bridge-proof")

    def test_real_agent_runtime_proof_status_reconciles_authenticated_agent_ui_screenshot_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            mission_id = "real-agent-mission-authenticated-ui"
            out_dir = root / "tmp-ui-checks" / "real-agent-conversation-proof" / "agent-ui-screenshot"
            out_dir.mkdir(parents=True)
            report_path = out_dir / "real-agent-conversation-check.json"
            agent_report_dir = root / "tmp-ui-checks" / "authenticated-live-agent"
            agent_report_dir.mkdir(parents=True)
            agent_screenshot = agent_report_dir / "authenticated-live-agent.png"
            agent_screenshot.write_bytes(b"authenticated live agent screenshot proof")
            relative_agent_screenshot = str(agent_screenshot.relative_to(root))
            agent_report_path = agent_report_dir / "authenticated-live-agent-check.json"
            agent_report = {
                "schema": "fluxio.authenticated_live_agent.v1",
                "checkedAt": "2026-06-17T03:10:00+00:00",
                "url": "https://fluxio.example/control?mode=agent",
                "ok": True,
                "checks": [
                    {"checkId": "not-login-screen", "passed": True},
                    {
                        "checkId": "selected-live-mission",
                        "passed": True,
                        "missionId": mission_id,
                    },
                    {
                        "checkId": "selected-mission-visible-in-agent",
                        "passed": True,
                        "missionId": mission_id,
                    },
                    {
                        "checkId": "screenshot-nonblank",
                        "passed": True,
                        "screenshotPath": relative_agent_screenshot,
                    },
                ],
                "summary": {
                    "selectedMission": {
                        "mission_id": mission_id,
                        "title": "Real Agent proof mission",
                    },
                },
                "artifacts": {
                    "screenshotPath": relative_agent_screenshot,
                    "reportPath": str(agent_report_path),
                },
            }
            agent_report_path.write_text(json.dumps(agent_report), encoding="utf-8")
            report = {
                "schema": "fluxio.real_agent_conversation_proof.v1",
                "createdAt": "2026-06-17T03:10:00+00:00",
                "root": str(root),
                "runtime": "hermes",
                "status": "partial",
                "passed": True,
                "corePassed": True,
                "reportPath": str(report_path),
                "mission": {"missionId": mission_id},
                "proofBags": {
                    "fresh_hermes_round": {
                        "status": "collected",
                        "detail": "Fresh hermes round produced a substantive real assistant reply.",
                    },
                    "agent_ui_screenshot": {
                        "label": "Agent UI screenshot",
                        "status": "skipped",
                        "detail": "Authenticated Agent UI verifier ran separately.",
                    },
                },
                "missionDetailSummary": {
                    "dialogueCount": 1,
                    "dialogueCaptureModes": ["fresh-runtime-command"],
                    "artifactGatePassed": True,
                },
            }
            report_path.write_text(json.dumps(report), encoding="utf-8")
            backend = FluxioWebBackend(root, root)

            result = backend.dispatch("get_real_agent_runtime_proof_status_command", {})

            hermes = result["runtimes"]["hermes"]
            self.assertEqual(hermes["proofEvidenceHealth"]["status"], "partial_screenshot")
            self.assertEqual(hermes["proofEvidenceHealth"]["screenshotAttachedCount"], 1)
            self.assertEqual(hermes["proofEvidenceHealth"]["missingRequiredScreenshotKeys"], ["produced_output_preview"])
            self.assertIn(
                "agent_ui_screenshot",
                hermes["proofEvidenceHealth"]["attachedRequiredScreenshotKeys"],
            )
            agent_item = next(
                item
                for item in hermes["proofEvidenceChecklist"]["items"]
                if item["id"] == "agent_ui_screenshot"
            )
            self.assertTrue(agent_item["passed"])
            self.assertEqual(agent_item["source"], "authenticated-live-agent")
            self.assertEqual(agent_item["authenticatedAgentReportPath"], str(agent_report_path))
            self.assertEqual(agent_item["screenshotPath"], str(agent_screenshot))
            self.assertEqual(agent_item["missionId"], mission_id)
            self.assertEqual(hermes["proofEvidenceChecklist"]["nextMissing"]["id"], "produced_output_preview")
            self.assertEqual(result["proofEvidenceChecklist"]["nextMissing"]["id"], "produced_output_preview")
            self.assertEqual(result["latestScreenshotProof"]["reportPath"], str(report_path))
            self.assertEqual(result["proofScreenshotReceipts"][0]["source"], "authenticated-live-agent")

    def test_real_agent_runtime_proof_status_keeps_complete_evidence_bundles_together(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            proof_root = root / "tmp-ui-checks" / "real-agent-conversation-proof"
            old_dir = proof_root / "20260616-180638"
            new_dir = proof_root / "20260617-020000"
            old_dir.mkdir(parents=True)
            new_dir.mkdir(parents=True)
            old_report_path = old_dir / "real-agent-conversation-check.json"
            new_report_path = new_dir / "real-agent-conversation-check.json"
            agent_screenshot = old_dir / "agent-real-conversation-proof.png"
            preview_screenshot = old_dir / "agent-produced-output-preview.png"
            agent_screenshot.write_bytes(b"older complete agent screenshot")
            preview_screenshot.write_bytes(b"older complete preview screenshot")
            old_report = {
                "schema": "fluxio.real_agent_conversation_proof.v1",
                "createdAt": "2026-06-16T18:06:38+00:00",
                "root": str(root),
                "runtime": "hermes",
                "status": "passed",
                "passed": True,
                "corePassed": True,
                "reportPath": str(old_report_path),
                "proofBags": {
                    "fresh_hermes_round": {"status": "collected"},
                    "agent_ui_screenshot": {
                        "label": "Agent UI screenshot",
                        "status": "collected",
                        "screenshot": str(agent_screenshot),
                    },
                    "produced_output_preview": {
                        "label": "Produced output Preview screenshot",
                        "status": "collected",
                        "screenshot": str(preview_screenshot),
                    },
                },
                "screenshots": {
                    "agentConversation": str(agent_screenshot),
                    "producedOutputPreview": str(preview_screenshot),
                },
            }
            new_report = {
                "schema": "fluxio.real_agent_conversation_proof.v1",
                "createdAt": "2026-06-17T02:00:00+00:00",
                "root": str(root),
                "runtime": "hermes",
                "status": "partial",
                "passed": True,
                "corePassed": True,
                "reportPath": str(new_report_path),
                "proofBags": {
                    "fresh_hermes_round": {"status": "collected"},
                    "agent_ui_screenshot": {
                        "label": "Agent UI screenshot",
                        "status": "skipped",
                        "detail": "Browser capture was not requested.",
                    },
                },
            }
            old_report_path.write_text(json.dumps(old_report), encoding="utf-8")
            new_report_path.write_text(json.dumps(new_report), encoding="utf-8")
            backend = FluxioWebBackend(root, root)

            result = backend.dispatch("get_real_agent_runtime_proof_status_command", {})

            hermes = result["runtimes"]["hermes"]
            self.assertEqual(hermes["reportPath"], str(new_report_path))
            self.assertEqual(hermes["proofEvidenceHealth"]["status"], "report_only")
            self.assertEqual(result["proofEvidenceHealth"]["status"], "report_only")
            self.assertEqual(result["proofScreenshotReceiptCount"], 0)
            self.assertEqual(result["latestScreenshotProof"]["reportPath"], str(old_report_path))
            self.assertTrue(result["hasCompleteEvidenceBundle"])
            self.assertEqual(result["proofBundleStatus"]["status"], "complete_available")
            self.assertEqual(result["proofBundleStatus"]["latestCompleteReportPath"], str(old_report_path))
            self.assertFalse(result["proofBundleStatus"]["latestReportComplete"])
            self.assertEqual(result["latestCompleteProof"]["reportPath"], str(old_report_path))
            timeline = result["proofRunTimeline"]
            self.assertEqual(timeline["total"], 2)
            self.assertEqual(timeline["completeCount"], 1)
            self.assertEqual(timeline["latestCompleteReportPath"], str(old_report_path))
            self.assertEqual(timeline["rows"][0]["reportPath"], str(new_report_path))
            self.assertEqual(timeline["rows"][0]["evidenceStatus"], "report_only")
            self.assertTrue(timeline["rows"][0]["nextProofCommand"]["withBrowser"])
            self.assertEqual(timeline["rows"][1]["reportPath"], str(old_report_path))
            self.assertTrue(timeline["rows"][1]["allEvidenceAttached"])

    def test_real_agent_runtime_proof_status_dedupes_latest_report_cache(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            proof_root = root / "tmp-ui-checks" / "real-agent-conversation-proof"
            out_dir = proof_root / "20260617-020000"
            out_dir.mkdir(parents=True)
            report_path = out_dir / "real-agent-conversation-check.json"
            latest_path = proof_root / "latest.json"
            report = {
                "schema": "fluxio.real_agent_conversation_proof.v1",
                "createdAt": "2026-06-17T02:00:00+00:00",
                "root": str(root),
                "runtime": "hermes",
                "status": "partial",
                "passed": True,
                "corePassed": True,
                "reportPath": str(report_path),
                "proofBags": {
                    "fresh_hermes_round": {"status": "collected"},
                },
                "missionDetailSummary": {
                    "dialogueCount": 1,
                    "dialogueCaptureModes": ["fresh-runtime-command"],
                    "artifactGatePassed": True,
                },
            }
            report_path.write_text(json.dumps(report), encoding="utf-8")
            latest_path.write_text(json.dumps(report), encoding="utf-8")
            backend = FluxioWebBackend(root, root)

            result = backend.dispatch("get_real_agent_runtime_proof_status_command", {})

            self.assertEqual(result["reportCount"], 1)
            self.assertEqual(result["latest"]["reportPath"], str(report_path))
            self.assertEqual(result["latestProofEvidenceReceipt"]["reportPath"], str(report_path))
            self.assertEqual(result["proofRunTimeline"]["total"], 1)
            self.assertEqual(len(result["proofRunTimelineRows"]), 1)
            self.assertEqual(result["proofRunTimelineRows"][0]["reportPath"], str(report_path))

    def test_real_agent_runtime_proof_status_uses_report_index_after_full_scan(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            proof_root = root / "tmp-ui-checks" / "real-agent-conversation-proof"
            old_dir = proof_root / "20260617-010000"
            new_dir = proof_root / "20260617-020000"
            ignored_dir = proof_root / "20260617-030000"
            old_dir.mkdir(parents=True)
            new_dir.mkdir(parents=True)
            ignored_dir.mkdir(parents=True)
            old_report_path = old_dir / "real-agent-conversation-check.json"
            new_report_path = new_dir / "real-agent-conversation-check.json"
            ignored_report_path = ignored_dir / "real-agent-conversation-check.json"
            old_agent_screenshot = old_dir / "agent.png"
            old_preview_screenshot = old_dir / "preview.png"
            old_agent_screenshot.write_bytes(b"agent screenshot")
            old_preview_screenshot.write_bytes(b"preview screenshot")
            old_report = {
                "schema": "fluxio.real_agent_conversation_proof.v1",
                "createdAt": "2026-06-17T01:00:00+00:00",
                "root": str(root),
                "runtime": "hermes",
                "status": "passed",
                "passed": True,
                "corePassed": True,
                "reportPath": str(old_report_path),
                "proofBags": {
                    "fresh_hermes_round": {"status": "collected"},
                    "agent_ui_screenshot": {"status": "collected", "screenshot": str(old_agent_screenshot)},
                    "produced_output_preview": {"status": "collected", "screenshot": str(old_preview_screenshot)},
                },
                "screenshots": {
                    "agentConversation": str(old_agent_screenshot),
                    "producedOutputPreview": str(old_preview_screenshot),
                },
            }
            new_report = {
                "schema": "fluxio.real_agent_conversation_proof.v1",
                "createdAt": "2026-06-17T02:00:00+00:00",
                "root": str(root),
                "runtime": "hermes",
                "status": "partial",
                "passed": True,
                "corePassed": True,
                "reportPath": str(new_report_path),
                "proofBags": {"fresh_hermes_round": {"status": "collected"}},
            }
            ignored_report = {
                **new_report,
                "createdAt": "2026-06-17T03:00:00+00:00",
                "reportPath": str(ignored_report_path),
            }
            old_report_path.write_text(json.dumps(old_report), encoding="utf-8")
            new_report_path.write_text(json.dumps(new_report), encoding="utf-8")

            first = build_real_agent_proof_status(root)

            self.assertEqual(first["proofReportIndex"]["scanMode"], "full")
            self.assertEqual(first["proofReportIndex"]["status"], "miss")
            self.assertEqual(first["reportCount"], 2)
            self.assertTrue(proof_report_index_path(root).exists())

            ignored_report_path.write_text(json.dumps(ignored_report), encoding="utf-8")
            second = build_real_agent_proof_status(root)

            self.assertEqual(second["proofReportIndex"]["scanMode"], "indexed")
            self.assertEqual(second["proofReportIndex"]["status"], "hit")
            self.assertEqual(second["reportCount"], 2)
            self.assertEqual(second["latest"]["reportPath"], str(new_report_path))
            self.assertEqual(second["latestCompleteProof"]["reportPath"], str(old_report_path))

    def test_real_agent_runtime_proof_status_reads_workspace_proof_roots(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            base = pathlib.Path(temp_dir)
            release_root = base / "syntelos" / "releases" / "20260618-010000"
            project_root = base / "vibe-coding-platform"
            release_control = release_root / ".agent_control"
            proof_dir = project_root / "tmp-ui-checks" / "real-agent-conversation-proof" / "complete"
            release_control.mkdir(parents=True)
            proof_dir.mkdir(parents=True)
            (release_control / "workspaces.json").write_text(
                json.dumps(
                    [
                        {
                            "workspace_id": "workspace_project",
                            "name": "vibe-coding-platform",
                            "nas_project_path": str(project_root),
                            "enabled": True,
                        }
                    ]
                ),
                encoding="utf-8",
            )
            report_path = proof_dir / "real-agent-conversation-check.json"
            agent_screenshot = proof_dir / "agent.png"
            preview_screenshot = proof_dir / "preview.png"
            agent_screenshot.write_bytes(b"agent screenshot")
            preview_screenshot.write_bytes(b"preview screenshot")
            report = {
                "schema": "fluxio.real_agent_conversation_proof.v1",
                "createdAt": "2026-06-17T01:00:00+00:00",
                "root": str(project_root),
                "runtime": "hermes",
                "status": "passed",
                "passed": True,
                "corePassed": True,
                "reportPath": str(report_path),
                "mission": {"missionId": "mission_cross_root_complete"},
                "proofBags": {
                    "fresh_hermes_round": {"status": "collected"},
                    "agent_ui_screenshot": {"status": "collected", "screenshot": str(agent_screenshot)},
                    "produced_output_preview": {"status": "collected", "screenshot": str(preview_screenshot)},
                },
                "screenshots": {
                    "agentConversation": str(agent_screenshot),
                    "producedOutputPreview": str(preview_screenshot),
                },
                "missionDetailSummary": {
                    "dialogueCount": 1,
                    "dialogueCaptureModes": ["fresh-runtime-command"],
                    "artifactGatePassed": True,
                },
            }
            report_path.write_text(json.dumps(report), encoding="utf-8")

            first = build_real_agent_proof_status(release_root)
            second = build_real_agent_proof_status(release_root)

            self.assertEqual(first["root"], str(release_root.resolve()))
            self.assertEqual(first["proofSourceRootCount"], 2)
            self.assertIn(str(project_root.resolve()), [item["root"] for item in first["proofSourceRoots"]])
            self.assertEqual(first["reportCount"], 1)
            self.assertTrue(first["hasCompleteEvidenceBundle"])
            self.assertEqual(first["latestCompleteProof"]["missionId"], "mission_cross_root_complete")
            self.assertEqual(first["latestCompleteProof"]["reportPath"], str(report_path))
            self.assertTrue(proof_report_index_path(release_root).exists())
            self.assertEqual(second["proofReportIndex"]["scanMode"], "indexed")
            self.assertEqual(second["reportCount"], 1)
            self.assertEqual(second["latestCompleteProof"]["reportPath"], str(report_path))

    def test_real_agent_runtime_proof_status_reuses_receipt_hash_cache(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            out_dir = root / "tmp-ui-checks" / "real-agent-conversation-proof" / "20260617-010000"
            out_dir.mkdir(parents=True)
            report_path = out_dir / "real-agent-conversation-check.json"
            agent_screenshot = out_dir / "agent.png"
            preview_screenshot = out_dir / "preview.png"
            agent_screenshot.write_bytes(b"agent screenshot")
            preview_screenshot.write_bytes(b"preview screenshot")
            report = {
                "schema": "fluxio.real_agent_conversation_proof.v1",
                "createdAt": "2026-06-17T01:00:00+00:00",
                "root": str(root),
                "runtime": "hermes",
                "status": "passed",
                "passed": True,
                "corePassed": True,
                "reportPath": str(report_path),
                "proofBags": {
                    "fresh_hermes_round": {"status": "collected"},
                    "agent_ui_screenshot": {"status": "collected", "screenshot": str(agent_screenshot)},
                    "produced_output_preview": {"status": "collected", "screenshot": str(preview_screenshot)},
                },
                "screenshots": {
                    "agentConversation": str(agent_screenshot),
                    "producedOutputPreview": str(preview_screenshot),
                },
            }
            report_path.write_text(json.dumps(report), encoding="utf-8")

            first = build_real_agent_proof_status(root)

            self.assertEqual(first["proofReceiptCache"]["status"], "miss")
            self.assertGreater(first["proofReceiptCache"]["missCount"], 0)
            self.assertGreater(first["proofReceiptCache"]["writeCount"], 0)
            self.assertTrue(proof_receipt_cache_path(root).exists())
            first_sha = first["latestProofEvidenceReceipt"]["sha256"]

            second = build_real_agent_proof_status(root)

            self.assertEqual(second["proofReceiptCache"]["status"], "hit")
            self.assertGreater(second["proofReceiptCache"]["hitCount"], 0)
            self.assertEqual(second["proofReceiptCache"]["missCount"], 0)
            self.assertEqual(second["proofReceiptCache"]["writeCount"], 0)
            self.assertEqual(second["latestProofEvidenceReceipt"]["sha256"], first_sha)
            self.assertEqual(second["latestCompleteProof"]["reportPath"], str(report_path))

    def test_real_agent_runtime_proof_status_indexes_authenticated_reports_once(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            proof_root = root / "tmp-ui-checks" / "real-agent-conversation-proof"
            first_dir = proof_root / "20260617-010000"
            second_dir = proof_root / "20260617-020000"
            first_dir.mkdir(parents=True)
            second_dir.mkdir(parents=True)
            first_report_path = first_dir / "real-agent-conversation-check.json"
            second_report_path = second_dir / "real-agent-conversation-check.json"
            base_report = {
                "schema": "fluxio.real_agent_conversation_proof.v1",
                "root": str(root),
                "runtime": "hermes",
                "status": "partial",
                "passed": True,
                "corePassed": True,
                "proofBags": {"fresh_hermes_round": {"status": "collected"}},
            }
            first_report_path.write_text(
                json.dumps(
                    {
                        **base_report,
                        "createdAt": "2026-06-17T01:00:00+00:00",
                        "reportPath": str(first_report_path),
                    }
                ),
                encoding="utf-8",
            )
            second_report_path.write_text(
                json.dumps(
                    {
                        **base_report,
                        "createdAt": "2026-06-17T02:00:00+00:00",
                        "reportPath": str(second_report_path),
                    }
                ),
                encoding="utf-8",
            )

            with mock.patch(
                "grant_agent.real_agent_proof._authenticated_live_agent_report_candidates",
                return_value=[],
            ) as authenticated_candidates:
                result = build_real_agent_proof_status(root)

            self.assertEqual(authenticated_candidates.call_count, 1)
            self.assertEqual(result["reportCount"], 2)
            self.assertEqual(result["latest"]["reportPath"], str(second_report_path))

    def test_real_agent_runtime_proof_status_accepts_explicit_runtime_reports(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            out_dir = root / "tmp-ui-checks" / "real-agent-conversation-proof" / "legacy-runtime"
            out_dir.mkdir(parents=True)
            report_path = out_dir / "real-agent-conversation-check.json"
            report = {
                "schema": "fluxio.real_agent_conversation_proof.v1",
                "createdAt": "2026-06-17T02:15:00+00:00",
                "root": str(root),
                "runtime": "hermes",
                "status": "partial",
                "passed": True,
                "corePassed": True,
                "reportPath": str(report_path),
                "missionDetailSummary": {
                    "dialogueCount": 1,
                    "dialogueCaptureModes": ["fresh-runtime-command"],
                    "artifactGatePassed": True,
                },
            }
            report_path.write_text(json.dumps(report), encoding="utf-8")
            backend = FluxioWebBackend(root, root)

            result = backend.dispatch("get_real_agent_runtime_proof_status_command", {})

            hermes = result["runtimes"]["hermes"]
            self.assertEqual(hermes["reportPath"], str(report_path))
            self.assertEqual(hermes["status"], "partial")
            self.assertTrue(hermes["realRuntimeOutput"])
            self.assertEqual(result["proofEvidenceHealth"]["reportReceiptCount"], 1)
            self.assertEqual(len(result["proofEvidenceReceipts"]), 1)
            self.assertEqual(result["proofEvidenceReceipts"][0]["reportPath"], str(report_path))
            self.assertEqual(result["proofRunTimelineRows"][0]["runtime"], "hermes")

    def test_real_agent_runtime_proof_status_marks_old_reports_stale(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            out_dir = root / "tmp-ui-checks" / "real-agent-conversation-proof" / "old-hermes"
            out_dir.mkdir(parents=True)
            report_path = out_dir / "real-agent-conversation-check.json"
            report = {
                "schema": "fluxio.real_agent_conversation_proof.v1",
                "createdAt": "2000-01-01T00:00:00+00:00",
                "root": str(root),
                "runtime": "hermes",
                "status": "partial",
                "passed": True,
                "corePassed": True,
                "runtimeSessionId": "old-hermes-session",
                "reportPath": str(report_path),
                "proofBags": {
                    "fresh_hermes_round": {
                        "status": "collected",
                        "detail": "Fresh hermes round produced a substantive real assistant reply.",
                    },
                    "fresh_openclaw_round": {"status": "skipped"},
                    "recovered_openclaw_session": {"status": "skipped"},
                },
                "missionDetailSummary": {
                    "dialogueCount": 1,
                    "dialogueCaptureModes": ["fresh-runtime-command"],
                    "artifactGatePassed": True,
                },
            }
            report_path.write_text(json.dumps(report), encoding="utf-8")
            backend = FluxioWebBackend(root, root)

            result = backend.dispatch("get_real_agent_runtime_proof_status_command", {})

            hermes = result["runtimes"]["hermes"]
            self.assertEqual(hermes["proofFreshness"], "stale")
            self.assertTrue(hermes["stale"])
            self.assertGreater(hermes["proofAgeSeconds"], hermes["staleAfterSeconds"])
            self.assertTrue(result["hasStaleProof"])
            self.assertEqual(result["staleRuntimeCount"], 1)
            self.assertEqual(result["runtimes"]["openclaw"]["proofFreshness"], "missing")

    def test_real_agent_runtime_proof_status_surfaces_openclaw_diagnostics(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            out_dir = root / "tmp-ui-checks" / "real-agent-conversation-proof" / "20260617-003500"
            out_dir.mkdir(parents=True)
            report_path = out_dir / "real-agent-conversation-check.json"
            report = {
                "schema": "fluxio.real_agent_conversation_proof.v1",
                "createdAt": "2026-06-17T00:35:00+00:00",
                "root": str(root),
                "runtime": "openclaw",
                "status": "blocked",
                "passed": False,
                "corePassed": False,
                "reportPath": str(report_path),
                "proofBags": {
                    "fresh_hermes_round": {"status": "skipped"},
                    "fresh_openclaw_round": {
                        "status": "blocked",
                        "detail": "Runtime command timed out and did not produce an assistant reply.",
                    },
                    "recovered_openclaw_session": {"status": "skipped"},
                },
                "openclawRuntimeDiagnostics": {
                    "schema": "fluxio.openclaw_runtime_diagnostics.v1",
                    "status": "blocked",
                    "summary": (
                        "OpenClaw gateway probe failed: connect ECONNREFUSED 127.0.0.1:18789.; "
                        "MiniMax Portal OAuth token is rejected by the MiniMax API with HTTP 401."
                    ),
                    "problems": [
                        "OpenClaw gateway probe failed: connect ECONNREFUSED 127.0.0.1:18789.",
                        "MiniMax Portal OAuth token is rejected by the MiniMax API with HTTP 401.",
                    ],
                },
            }
            report_path.write_text(json.dumps(report), encoding="utf-8")
            backend = FluxioWebBackend(root, root)

            result = backend.dispatch("get_real_agent_runtime_proof_status_command", {})

            openclaw = result["runtimes"]["openclaw"]
            self.assertEqual(openclaw["status"], "blocked")
            self.assertIn("MiniMax Portal OAuth token is rejected", openclaw["headline"])
            self.assertIn("connect ECONNREFUSED", openclaw["diagnosticSummary"])
            self.assertEqual(openclaw["runtimeDiagnostics"]["status"], "blocked")
            self.assertEqual(openclaw["proofBagSummary"]["blockedCount"], 1)
            self.assertEqual(openclaw["proofBagSummary"]["nextBag"]["bagId"], "fresh_openclaw_round")

    def test_real_agent_runtime_proof_status_marks_recovered_transcript_source(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            out_dir = root / "tmp-ui-checks" / "real-agent-conversation-proof" / "recovered-openclaw"
            out_dir.mkdir(parents=True)
            report_path = out_dir / "real-agent-conversation-check.json"
            session_path = root / ".openclaw" / "agents" / "main" / "sessions" / "fluxio-night-school-proof.jsonl"
            report = {
                "schema": "fluxio.real_agent_conversation_proof.v1",
                "createdAt": "2026-06-17T02:35:00+00:00",
                "root": str(root),
                "runtime": "openclaw",
                "status": "partial",
                "passed": False,
                "corePassed": True,
                "reportPath": str(report_path),
                "proofBags": {
                    "fresh_openclaw_round": {
                        "status": "blocked",
                        "detail": "Fresh OpenClaw command timed out before returning output.",
                    },
                    "recovered_openclaw_session": {
                        "status": "collected",
                        "sourcePath": str(session_path),
                    },
                },
                "recoveredRuntimeReply": {
                    "sessionId": "fluxio-night-school-proof",
                    "sourcePath": str(session_path),
                },
                "missionDetailSummary": {
                    "dialogueCount": 1,
                    "dialogueCaptureModes": ["recovered-persisted-session"],
                    "dialogueCaptureLabels": ["recovered persisted session"],
                    "artifactGatePassed": False,
                },
            }
            report_path.write_text(json.dumps(report), encoding="utf-8")
            backend = FluxioWebBackend(root, root)

            result = backend.dispatch("get_real_agent_runtime_proof_status_command", {})

            openclaw = result["runtimes"]["openclaw"]
            receipt = openclaw["proofTranscriptReceipt"]
            self.assertEqual(receipt["status"], "recovered")
            self.assertEqual(receipt["source"], "recovered-persisted-session")
            self.assertEqual(receipt["sourceLabel"], "recovered persisted session")
            self.assertEqual(receipt["sourcePath"], str(session_path))
            self.assertEqual(receipt["recoveredSessionId"], "fluxio-night-school-proof")
            self.assertTrue(openclaw["recoveredRuntimeOutput"])
            self.assertEqual(result["latestProofTranscriptReceipt"]["source"], "recovered-persisted-session")
            self.assertEqual(result["proofRunTimelineRows"][0]["transcriptStatus"], "recovered")
            transcript_health = result["proofTranscriptHealth"]
            self.assertEqual(transcript_health["status"], "recovered")
            self.assertEqual(transcript_health["recoveredCount"], 1)
            self.assertEqual(transcript_health["latestSource"], "recovered-persisted-session")
            self.assertTrue(transcript_health["hasRealTranscript"])
            self.assertFalse(transcript_health["hasFreshTranscript"])
            self.assertTrue(transcript_health["needsFreshTranscript"])
            self.assertEqual(result["transcriptHealthStatus"], "recovered")
            self.assertIn("replace recovered transcript proof", result["nextTranscriptAction"])

    def test_real_agent_runtime_proof_status_marks_mixed_transcript_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            out_dir = root / "tmp-ui-checks" / "real-agent-conversation-proof" / "mixed-20260617-031500"
            out_dir.mkdir(parents=True)
            report_path = out_dir / "mixed-real-agent-runtime-proof.json"
            report = {
                "schema": "fluxio.real_agent_mixed_runtime_proof.v1",
                "createdAt": "2026-06-17T03:15:00+00:00",
                "root": str(root),
                "runtime": "mixed",
                "status": "partial",
                "passed": False,
                "headline": "Hermes produced fresh output; OpenClaw is blocked.",
                "nextAction": "Fix OpenClaw fresh runtime output.",
                "reportPath": str(report_path),
                "runs": [
                    {
                        "runtime": "hermes",
                        "status": "partial",
                        "freshRuntimeOutput": True,
                        "realRuntimeOutput": True,
                        "proofTranscriptReceipt": {
                            "schema": "fluxio.real_agent_transcript_receipt.v1",
                            "runtime": "hermes",
                            "status": "fresh",
                            "source": "fresh-runtime-command",
                            "freshRuntimeOutput": True,
                            "realRuntimeOutput": True,
                            "hasRealTranscript": True,
                            "summaryLine": "fresh runtime command; 1 dialogue turn",
                        },
                    },
                    {
                        "runtime": "openclaw",
                        "status": "blocked",
                        "freshRuntimeOutput": False,
                        "realRuntimeOutput": False,
                        "blocker": "OpenClaw gateway probe failed.",
                        "proofTranscriptReceipt": {
                            "schema": "fluxio.real_agent_transcript_receipt.v1",
                            "runtime": "openclaw",
                            "status": "blocked",
                            "source": "stored-runtime-blocker",
                            "freshRuntimeOutput": False,
                            "realRuntimeOutput": False,
                            "hasRealTranscript": False,
                            "hasStoredBlocker": True,
                            "summaryLine": "OpenClaw gateway probe failed.",
                            "blocker": "OpenClaw gateway probe failed.",
                        },
                    },
                ],
            }
            report_path.write_text(json.dumps(report), encoding="utf-8")
            backend = FluxioWebBackend(root, root)

            result = backend.dispatch("get_real_agent_runtime_proof_status_command", {})

            mixed = result["runtimes"]["mixed"]
            coverage = mixed["transcriptRuntimeCoverage"]
            self.assertTrue(mixed["anyRuntimeTranscriptOutput"])
            self.assertFalse(mixed["allRuntimeTranscriptOutput"])
            self.assertFalse(mixed["realRuntimeOutput"])
            self.assertEqual(coverage["requiredRuntimeCount"], 2)
            self.assertEqual(coverage["realRuntimeCount"], 1)
            self.assertEqual(coverage["freshRuntimeCount"], 1)
            self.assertEqual(coverage["realRuntimeIds"], ["hermes"])
            self.assertEqual(coverage["blockedRuntimeIds"], ["openclaw"])
            self.assertFalse(coverage["allRuntimeTranscriptsReal"])
            self.assertFalse(coverage["allRuntimeTranscriptsFresh"])
            receipt = mixed["proofTranscriptReceipt"]
            self.assertEqual(receipt["status"], "partial")
            self.assertTrue(receipt["hasRealTranscript"])
            self.assertFalse(receipt["allRuntimeTranscriptsReal"])
            self.assertIn("1/2 runtime transcripts real", receipt["summaryLine"])
            self.assertIn("blocked: OpenClaw", receipt["summaryLine"])
            self.assertEqual(receipt["runtimeCoverage"]["blockedRuntimeIds"], ["openclaw"])
            self.assertEqual(result["proofTranscriptHealth"]["status"], "partial")
            self.assertTrue(result["hasRealTranscriptProof"])
            self.assertFalse(result["hasFreshTranscriptProof"])
            self.assertEqual(result["proofRunTimelineRows"][0]["transcriptRuntimeCoverage"]["realRuntimeCount"], 1)

    def test_real_agent_runtime_proof_status_summarizes_proof_bag_gaps(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            out_dir = root / "tmp-ui-checks" / "real-agent-conversation-proof" / "20260617-011500"
            out_dir.mkdir(parents=True)
            report_path = out_dir / "real-agent-conversation-check.json"
            report = {
                "schema": "fluxio.real_agent_conversation_proof.v1",
                "createdAt": "2026-06-17T01:15:00+00:00",
                "root": str(root),
                "runtime": "openclaw",
                "status": "blocked",
                "passed": False,
                "corePassed": False,
                "reportPath": str(report_path),
                "nextAction": "Fix OpenClaw gateway, then rerun with browser capture.",
                "proofBags": {
                    "fresh_hermes_round": {
                        "label": "Fresh Hermes runtime round",
                        "status": "collected",
                        "detail": "Hermes produced a substantive real assistant reply.",
                    },
                    "fresh_openclaw_round": {
                        "label": "Fresh OpenClaw runtime round",
                        "status": "blocked",
                        "detail": "OpenClaw gateway probe failed before an assistant reply was produced.",
                    },
                    "agent_ui_screenshot": {
                        "label": "Agent UI screenshot",
                        "status": "missing",
                        "detail": "Run with --with-browser to capture the Agent UI thread.",
                    },
                    "produced_output_preview": {
                        "label": "Produced output Preview screenshot",
                        "status": "skipped",
                        "detail": "Browser capture was not requested.",
                    },
                },
                "proofBagSummary": {
                    "missingOrSkipped": ["Agent UI screenshot", "Produced output Preview screenshot"],
                    "blocked": ["Fresh OpenClaw runtime round"],
                    "allBagsCollected": False,
                    "allBagsClosed": False,
                },
            }
            report_path.write_text(json.dumps(report), encoding="utf-8")
            backend = FluxioWebBackend(root, root)

            result = backend.dispatch("get_real_agent_runtime_proof_status_command", {})

            openclaw = result["runtimes"]["openclaw"]
            summary = openclaw["proofBagSummary"]
            self.assertEqual(summary["schema"], "fluxio.real_agent_proof_bag_status.v1")
            self.assertEqual(summary["total"], 4)
            self.assertEqual(summary["counts"]["collected"], 1)
            self.assertEqual(summary["collectedCount"], 1)
            self.assertEqual(summary["blockedCount"], 1)
            self.assertEqual(summary["missingCount"], 1)
            self.assertEqual(summary["skippedCount"], 1)
            self.assertEqual(summary["incompleteCount"], 3)
            self.assertEqual(summary["openCount"], 2)
            self.assertFalse(summary["allCollected"])
            self.assertFalse(summary["allClosed"])
            self.assertEqual(summary["nextBag"]["bagId"], "fresh_openclaw_round")
            self.assertIn("Fresh OpenClaw runtime round", summary["blocked"])
            self.assertIn("Agent UI screenshot", summary["missingOrSkipped"])
            self.assertEqual(openclaw["nextProofAction"], "Fix OpenClaw gateway, then rerun with browser capture.")
            self.assertEqual(openclaw["nextProofTarget"]["schema"], "fluxio.real_agent_proof_next_target.v1")
            self.assertEqual(openclaw["nextProofTarget"]["kind"], "proof_bag")
            self.assertEqual(openclaw["nextProofTarget"]["bagId"], "fresh_openclaw_round")
            self.assertEqual(openclaw["nextProofTarget"]["label"], "Fresh OpenClaw runtime round")
            self.assertEqual(openclaw["nextProofTarget"]["status"], "blocked")
            self.assertEqual(
                openclaw["nextProofTarget"]["action"],
                "Fix OpenClaw gateway, then rerun with browser capture.",
            )
            self.assertEqual(result["nextProofTarget"]["bagId"], "fresh_openclaw_round")
            self.assertEqual(result["proofRunTimelineRows"][0]["nextProofTarget"]["bagId"], "fresh_openclaw_round")
            self.assertEqual(result["proofBagSummary"]["total"], 4)
            self.assertEqual(result["proofEvidenceHealth"]["reportReceiptCount"], 1)
            self.assertEqual(len(result["proofEvidenceReceipts"]), 1)

    def test_run_real_agent_runtime_proof_command_invokes_verifier_without_faking_success(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            script = root / "scripts" / "verify_real_agent_conversation_proof.py"
            script.parent.mkdir(parents=True)
            script.write_text("# verifier placeholder\n", encoding="utf-8")
            report_path = root / "tmp-ui-checks" / "real-agent-conversation-proof" / "run" / "real-agent-conversation-check.json"
            report = {
                "schema": "fluxio.real_agent_conversation_proof.v1",
                "createdAt": "2026-06-16T18:06:38+00:00",
                "root": str(root),
                "status": "partial",
                "passed": True,
                "corePassed": True,
                "runtimeSessionId": "hermes-session",
                "reportPath": str(report_path),
                "proofBags": {
                    "fresh_hermes_round": {"status": "collected", "detail": "Fresh hermes round produced output."},
                    "fresh_openclaw_round": {"status": "skipped"},
                    "recovered_openclaw_session": {"status": "skipped"},
                },
                "missionDetailSummary": {
                    "dialogueCount": 1,
                    "dialogueCaptureModes": ["fresh-runtime-command"],
                    "artifactGatePassed": True,
                },
            }
            completed = mock.Mock(returncode=0, stdout=json.dumps(report), stderr="")
            backend = FluxioWebBackend(root, root)

            with mock.patch("grant_agent.real_agent_proof.subprocess.run", return_value=completed) as run_mock:
                result = backend.dispatch(
                    "run_real_agent_runtime_proof_command",
                    {"runtime": "hermes", "runtimeTimeout": 30},
                )

            self.assertEqual(result["schema"], "fluxio.real_agent_runtime_proof_run.v1")
            self.assertEqual(result["runtime"], "hermes")
            self.assertTrue(result["summary"]["freshRuntimeOutput"])
            called_args = run_mock.call_args.args[0]
            self.assertIn("--runtime", called_args)
            self.assertIn("hermes", called_args)
            self.assertIn("--fresh-runtime", called_args)

    def test_run_real_agent_runtime_proof_command_blocks_overlapping_run(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            lock_path = root / "tmp-ui-checks" / "real-agent-conversation-proof" / "real-agent-proof-run.lock.json"
            lock_path.parent.mkdir(parents=True)
            lock_path.write_text(
                json.dumps(
                    {
                        "schema": "fluxio.real_agent_proof_run_lock.v1",
                        "status": "running",
                        "runtime": "mixed",
                        "pid": 12345,
                        "createdAt": "2999-01-01T00:00:00+00:00",
                        "staleAfterSeconds": 1800,
                        "token": "active-lock",
                    }
                ),
                encoding="utf-8",
            )
            backend = FluxioWebBackend(root, root)

            with mock.patch("grant_agent.real_agent_proof.subprocess.run") as run_mock:
                result = backend.dispatch(
                    "run_real_agent_runtime_proof_command",
                    {"runtime": "hermes", "runtimeTimeout": 30},
                )

            self.assertEqual(result["schema"], "fluxio.real_agent_runtime_proof_run.v1")
            self.assertEqual(result["status"], "running")
            self.assertTrue(result["alreadyRunning"])
            self.assertEqual(result["lock"]["runtime"], "mixed")
            self.assertTrue(result["proofStatus"]["proofRunInProgress"])
            run_mock.assert_not_called()

    def test_run_real_agent_runtime_proof_command_clears_stale_lock(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            script = root / "scripts" / "verify_real_agent_conversation_proof.py"
            script.parent.mkdir(parents=True)
            script.write_text("# verifier placeholder\n", encoding="utf-8")
            lock_path = root / "tmp-ui-checks" / "real-agent-conversation-proof" / "real-agent-proof-run.lock.json"
            lock_path.parent.mkdir(parents=True)
            lock_path.write_text(
                json.dumps(
                    {
                        "schema": "fluxio.real_agent_proof_run_lock.v1",
                        "status": "running",
                        "runtime": "mixed",
                        "pid": 12345,
                        "createdAt": "2000-01-01T00:00:00+00:00",
                        "staleAfterSeconds": 60,
                        "token": "stale-lock",
                    }
                ),
                encoding="utf-8",
            )
            report = {
                "schema": "fluxio.real_agent_conversation_proof.v1",
                "createdAt": "2026-06-17T04:00:00+00:00",
                "root": str(root),
                "runtime": "hermes",
                "status": "partial",
                "passed": True,
                "corePassed": True,
                "proofBags": {
                    "fresh_hermes_round": {"status": "collected", "detail": "Fresh hermes round produced output."},
                },
                "missionDetailSummary": {
                    "dialogueCount": 1,
                    "dialogueCaptureModes": ["fresh-runtime-command"],
                    "artifactGatePassed": True,
                },
            }
            completed = mock.Mock(returncode=0, stdout=json.dumps(report), stderr="")
            backend = FluxioWebBackend(root, root)

            with mock.patch("grant_agent.real_agent_proof.subprocess.run", return_value=completed) as run_mock:
                result = backend.dispatch(
                    "run_real_agent_runtime_proof_command",
                    {"runtime": "hermes", "runtimeTimeout": 30},
                )

            self.assertFalse(result["alreadyRunning"])
            self.assertEqual(result["runtime"], "hermes")
            self.assertFalse(lock_path.exists())
            run_mock.assert_called_once()

    def test_run_authenticated_live_agent_proof_command_invokes_verifier_and_refreshes_status(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            script = root / "scripts" / "verify_authenticated_live_agent.py"
            script.parent.mkdir(parents=True)
            script.write_text("# authenticated verifier placeholder\n", encoding="utf-8")
            report = {
                "schema": "fluxio.authenticated_live_agent.v1",
                "checkedAt": "2026-06-17T03:25:00+00:00",
                "ok": True,
                "summary": {"selectedMission": {"mission_id": "mission_agent_ui"}},
                "artifacts": {
                    "screenshotPath": str(root / "tmp-ui-checks" / "authenticated-live-agent" / "agent-ui.png"),
                },
                "checks": [
                    {"checkId": "not-login-screen", "passed": True},
                    {"checkId": "selected-mission-visible-in-agent", "passed": True},
                    {"checkId": "screenshot-nonblank", "passed": True},
                ],
            }
            completed = mock.Mock(returncode=0, stdout=json.dumps(report), stderr="")
            backend = FluxioWebBackend(root, root)

            with mock.patch("grant_agent.web_backend.subprocess.run", return_value=completed) as run_mock:
                result = backend.dispatch(
                    "run_authenticated_live_agent_proof_command",
                    {"missionId": "mission_agent_ui", "name": "agent-ui-proof", "timeoutMs": 45000},
                )

            self.assertEqual(result["schema"], "fluxio.authenticated_live_agent_proof_run.v1")
            self.assertTrue(result["ok"])
            self.assertEqual(result["missionId"], "mission_agent_ui")
            self.assertEqual(result["report"]["schema"], "fluxio.authenticated_live_agent.v1")
            self.assertEqual(result["proofStatus"]["schema"], "fluxio.real_agent_runtime_proof_status.v1")
            called_args = run_mock.call_args.args[0]
            self.assertIn(str(script), called_args)
            self.assertIn("--mission-id", called_args)
            self.assertIn("mission_agent_ui", called_args)
            self.assertIn("--global-timeout-ms", called_args)
            self.assertIn("45000", called_args)

    def test_run_cli_sets_pythonpath_to_workspace_src(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            (root / "src").mkdir(parents=True)

            completed = mock.Mock()
            completed.returncode = 0
            completed.stdout = "{}"
            completed.stderr = ""
            with mock.patch("grant_agent.web_backend.subprocess.run", return_value=completed) as run_mock:
                from grant_agent import web_backend

                web_backend._run_cli(root, "control-room", [], timeout=1)

            called_env = run_mock.call_args.kwargs["env"]
            self.assertIn("PYTHONPATH", called_env)
            self.assertTrue(str(root / "src") in called_env["PYTHONPATH"])

    def test_runtime_route_status_decodes_hermes_version_as_utf8(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            completed = mock.Mock(returncode=0, stdout="Hermès 1.0\n", stderr="")

            with mock.patch("grant_agent.web_backend.shutil.which", return_value="C:/bin/hermes.exe"):
                with mock.patch("grant_agent.web_backend.subprocess.run", return_value=completed) as run_mock:
                    status = backend._runtime_route_proof_status(root)

            self.assertEqual(status["hermesVersion"], "Hermès 1.0")
            self.assertEqual(run_mock.call_args.kwargs["encoding"], "utf-8")
            self.assertEqual(run_mock.call_args.kwargs["errors"], "replace")

    def test_control_room_summary_command_uses_in_process_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            with mock.patch.object(
                backend,
                "_build_control_room_summary",
                return_value={"schema": "fluxio.control_room.summary.v1"},
            ) as build_summary:
                result = backend.dispatch(
                    "get_control_room_summary_command",
                    {"root": str(root)},
                )

            self.assertEqual(result["schema"], "fluxio.control_room.summary.v1")
            self.assertEqual(result["webBackend"]["commandSurface"], "http")
            self.assertEqual(result["summaryCache"]["mode"], "full")
            self.assertEqual(result["summaryCache"]["status"], "miss")
            self.assertEqual(build_summary.call_args.args[0], root.resolve())

    def test_control_room_summary_command_caches_full_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            with (
                mock.patch("grant_agent.web_backend.FULL_SUMMARY_CACHE_TTL_SECONDS", 60.0),
                mock.patch.object(
                    backend,
                    "_build_control_room_summary",
                    return_value={
                        "schema": "fluxio.control_room.summary.v1",
                        "missions": [{"mission_id": "mission_live", "status": "running"}],
                    },
                ) as build_summary,
                mock.patch.object(backend, "_start_mission_detail_prewarm_timer"),
            ):
                result = backend.dispatch(
                    "get_control_room_summary_command",
                    {"root": str(root)},
                )
                cached_result = backend.dispatch(
                    "get_control_room_summary_command",
                    {"root": str(root)},
                )

            self.assertEqual(result["summaryCache"]["status"], "miss")
            self.assertEqual(cached_result["summaryCache"]["status"], "hit")
            self.assertEqual(cached_result["summaryCache"]["mode"], "full")
            self.assertEqual(build_summary.call_count, 1)

    def test_skills_surface_full_summary_bypasses_stale_full_snapshot_cache(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            with mock.patch.object(
                backend,
                "_build_control_room_summary",
                side_effect=[
                    {
                        "schema": "fluxio.control_room.summary.v1",
                        "skillLibrary": {"userInstalledSkills": []},
                    },
                    {
                        "schema": "fluxio.control_room.summary.v1",
                        "skillLibrary": {
                            "userInstalledSkills": [
                                {
                                    "skillId": "operator-skill",
                                    "source": {"kind": "codex_home_skill", "path": "C:/Users/paul/.codex/skills/operator-skill/SKILL.md"},
                                }
                            ]
                        },
                    },
                ],
            ) as build_summary:
                cached = backend.dispatch(
                    "get_control_room_summary_command",
                    {"root": str(root)},
                )
                refreshed = backend.dispatch(
                    "get_control_room_summary_command",
                    {"root": str(root), "reason": "skills_surface_full_summary"},
                )

            self.assertEqual(cached["summaryCache"]["status"], "miss")
            self.assertEqual(refreshed["summaryCache"]["status"], "forced-refresh")
            self.assertEqual(refreshed["summaryCache"]["freshness"], "skills-surface-request")
            self.assertEqual(refreshed["skillLibrary"]["userInstalledSkills"][0]["skillId"], "operator-skill")
            self.assertEqual(build_summary.call_count, 2)

    def test_builder_surface_full_summary_bypasses_stale_full_snapshot_cache(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            with mock.patch.object(
                backend,
                "_build_control_room_summary",
                side_effect=[
                    {"schema": "fluxio.control_room.summary.v1", "missions": []},
                    {"schema": "fluxio.control_room.summary.v1", "missions": [{"mission_id": "mission_live"}]},
                ],
            ) as build_summary:
                backend.dispatch("get_control_room_summary_command", {"root": str(root)})
                refreshed = backend.dispatch(
                    "get_control_room_summary_command",
                    {"root": str(root), "reason": "builder_surface_full_summary"},
                )

            self.assertEqual(refreshed["summaryCache"]["status"], "forced-refresh")
            self.assertEqual(refreshed["summaryCache"]["freshness"], "builder-surface-request")
            self.assertEqual(refreshed["missions"][0]["mission_id"], "mission_live")
            self.assertEqual(build_summary.call_count, 2)

    def test_control_room_summary_command_loads_matching_persisted_full_snapshot_after_restart(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            with mock.patch.object(
                backend,
                "_build_control_room_summary",
                return_value={
                    "schema": "fluxio.control_room.summary.v1",
                    "missions": [{"mission_id": "mission_live", "status": "running"}],
                },
            ):
                first = backend.dispatch(
                    "get_control_room_summary_command",
                    {"root": str(root)},
                )

            restarted_backend = FluxioWebBackend(root, root)
            with mock.patch.object(
                restarted_backend,
                "_build_control_room_summary",
                side_effect=AssertionError("persisted matching summary should avoid rebuild"),
            ):
                persisted = restarted_backend.dispatch(
                    "get_control_room_summary_command",
                    {"root": str(root)},
                )

            self.assertEqual(first["summaryCache"]["status"], "miss")
            self.assertEqual(persisted["summaryCache"]["status"], "disk-hit")
            self.assertEqual(persisted["summaryCache"]["freshness"], "control-files-matched")
            self.assertEqual(persisted["missions"][0]["mission_id"], "mission_live")

    def test_control_room_summary_cache_signature_includes_watchdog_reports(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            control_dir = root / ".agent_control"
            control_dir.mkdir(parents=True)
            backend = FluxioWebBackend(root, root)
            before = backend._control_room_freshness_signature(root)
            (control_dir / "mission_watchdog.json").write_text(
                '{"schema":"fluxio.mission_watchdog.v1"}',
                encoding="utf-8",
            )
            after = backend._control_room_freshness_signature(root)

            self.assertNotEqual(before, after)
            self.assertTrue(any("mission_watchdog.json" in row[0] and row[2] > 0 for row in after))

    def test_control_room_summary_cache_signature_includes_runtime_compartments(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            compartment_dir = root / ".agent_control" / "runtime_compartments"
            compartment_dir.mkdir(parents=True)
            backend = FluxioWebBackend(root, root)
            before = backend._control_room_freshness_signature(root)
            (compartment_dir / "mission-chat-mission_live.json").write_text(
                json.dumps(
                    {
                        "sessionId": "mission-chat-mission_live",
                        "runtime": "hermes",
                        "messages": [{"role": "operator", "text": "Continue the mission."}],
                    }
                ),
                encoding="utf-8",
            )
            after = backend._control_room_freshness_signature(root)

            self.assertNotEqual(before, after)
            self.assertTrue(any("mission-chat-mission_live.json" in row[0] and row[2] > 0 for row in after))

    def test_control_room_summary_cache_signature_includes_connected_app_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            config_dir = root / "config"
            config_dir.mkdir(parents=True)
            backend = FluxioWebBackend(root, root)
            before = backend._control_room_freshness_signature(root)
            (config_dir / "connected_apps.json").write_text(
                json.dumps(
                    [
                        {
                            "manifest_id": "manifest_mind_tower",
                            "schema_version": "fluxio.app-capability/v0-draft",
                            "app_id": "mind-tower",
                            "name": "Mind Tower",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            after = backend._control_room_freshness_signature(root)

            self.assertNotEqual(before, after)
            self.assertTrue(any("connected_apps.json" in row[0] and row[2] > 0 for row in after))

    def test_bootstrap_summary_cache_uses_live_signature_instead_of_short_ttl(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            control_dir = root / ".agent_control"
            control_dir.mkdir(parents=True)
            backend = FluxioWebBackend(root, root)
            build_count = 0

            def build_summary(active: int = 1) -> dict[str, object]:
                nonlocal build_count
                build_count += 1
                return {
                    "schema": "fluxio.control_room.summary.v1",
                    "summaryMode": "bootstrap",
                    "counts": {"activeMissions": active},
                    "missions": [{"mission_id": f"mission_{build_count}", "status": "running"}],
                    "performance": {
                        "durationMs": 300,
                        "payloadBytes": 64,
                        "budget": {"itemLimits": {"missions": active}},
                    },
                }

            with (
                mock.patch("grant_agent.web_backend.BOOTSTRAP_SUMMARY_CACHE_TTL_SECONDS", 0.0),
                mock.patch.object(backend, "_build_control_room_bootstrap_summary", side_effect=build_summary),
            ):
                first = backend.dispatch(
                    "get_control_room_summary_command",
                    {"root": str(root), "summaryMode": "bootstrap"},
                )
                second = backend.dispatch(
                    "get_control_room_summary_command",
                    {"root": str(root), "summaryMode": "bootstrap"},
                )
                (control_dir / "mission_events.jsonl").write_text(
                    '{"kind":"mission.updated"}\n',
                    encoding="utf-8",
                )
                third = backend.dispatch(
                    "get_control_room_summary_command",
                    {"root": str(root), "summaryMode": "bootstrap"},
                )

            self.assertEqual(first["summaryCache"]["status"], "miss")
            self.assertEqual(second["summaryCache"]["status"], "hit")
            self.assertEqual(second["summaryCache"]["freshness"], "control-files-matched")
            self.assertEqual(second["missions"][0]["mission_id"], "mission_1")
            self.assertEqual(third["summaryCache"]["status"], "miss")
            self.assertEqual(third["missions"][0]["mission_id"], "mission_2")
            self.assertEqual(build_count, 2)

    def test_bootstrap_summary_cache_persists_across_backend_restart_when_signature_matches(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            (root / ".agent_control").mkdir(parents=True)
            backend = FluxioWebBackend(root, root)
            with mock.patch.object(
                backend,
                "_build_control_room_bootstrap_summary",
                return_value={
                    "schema": "fluxio.control_room.summary.v1",
                    "summaryMode": "bootstrap",
                    "missions": [{"mission_id": "mission_live", "status": "running"}],
                    "performance": {
                        "durationMs": 300,
                        "payloadBytes": 64,
                        "budget": {"itemLimits": {"missions": 1}},
                    },
                },
            ):
                first = backend.dispatch(
                    "get_control_room_summary_command",
                    {"root": str(root), "summaryMode": "bootstrap"},
                )

            restarted_backend = FluxioWebBackend(root, root)
            with mock.patch.object(
                restarted_backend,
                "_build_control_room_bootstrap_summary",
                side_effect=AssertionError("matching persisted bootstrap summary should avoid rebuild"),
            ):
                persisted = restarted_backend.dispatch(
                    "get_control_room_summary_command",
                    {"root": str(root), "summaryMode": "bootstrap"},
                )

            self.assertEqual(first["summaryCache"]["status"], "miss")
            self.assertEqual(persisted["summaryCache"]["status"], "disk-hit")
            self.assertEqual(persisted["summaryCache"]["freshness"], "control-files-matched")
            self.assertEqual(persisted["missions"][0]["mission_id"], "mission_live")
            self.assertLess(float(persisted["performance"]["durationMs"]), 50)

    def test_control_room_summary_command_serves_stale_full_snapshot_while_revalidating(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            with mock.patch.object(
                backend,
                "_build_control_room_summary",
                return_value={"schema": "fluxio.control_room.summary.v1", "missions": []},
            ):
                result = backend.dispatch(
                    "get_control_room_summary_command",
                    {"root": str(root)},
                )
            with (
                mock.patch("grant_agent.web_backend.FULL_SUMMARY_CACHE_TTL_SECONDS", 0.0),
                mock.patch("grant_agent.web_backend.FULL_SUMMARY_STALE_WHILE_REVALIDATE_SECONDS", 30.0),
                mock.patch.object(backend, "_start_control_room_summary_revalidate") as start_revalidate,
            ):
                stale_result = backend.dispatch(
                    "get_control_room_summary_command",
                    {"root": str(root)},
                )

            self.assertEqual(result["summaryCache"]["status"], "miss")
            self.assertEqual(stale_result["summaryCache"]["status"], "stale-while-revalidate")
            self.assertEqual(stale_result["summaryCache"]["mode"], "full")
            self.assertIn(stale_result["summaryCache"]["freshness"], {"control-files-matched", "control-files-changed"})
            start_revalidate.assert_called_once()

    def test_control_room_summary_command_supports_bootstrap_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            with mock.patch.object(
                backend,
                "_build_control_room_bootstrap_summary",
                return_value={
                    "schema": "fluxio.control_room.summary.v1",
                    "summaryMode": "bootstrap",
                    "missions": [{"mission_id": "mission_live", "title": "Live mission", "status": "running"}],
                    "notifications": [{"kind": "mission_slice_completed", "title": "Slice completed"}],
                },
            ) as build_bootstrap:
                with (
                    mock.patch("grant_agent.web_backend.MISSION_DETAIL_PREWARM_ENABLED", True),
                    mock.patch.object(backend, "_start_mission_detail_prewarm_timer") as start_prewarm,
                ):
                    result = backend.dispatch(
                        "get_control_room_summary_command",
                        {"root": str(root), "summaryMode": "bootstrap"},
                    )
                    cached_result = backend.dispatch(
                        "get_control_room_summary_command",
                        {"root": str(root), "summaryMode": "bootstrap"},
                    )

            self.assertEqual(result["schema"], "fluxio.control_room.summary.v1")
            self.assertEqual(result["summaryMode"], "bootstrap")
            self.assertEqual(result["missions"][0]["title"], "Live mission")
            self.assertEqual(result["summaryCache"]["status"], "miss")
            self.assertEqual(cached_result["summaryCache"]["status"], "hit")
            self.assertEqual(cached_result["missions"][0]["title"], "Live mission")
            self.assertEqual(result["webBackend"]["commandSurface"], "http")
            self.assertEqual(build_bootstrap.call_args.args[0], root.resolve())
            self.assertEqual(build_bootstrap.call_count, 1)
            self.assertEqual(start_prewarm.call_count, 1)
            self.assertEqual(start_prewarm.call_args.args[1], "mission_live")

    def test_control_room_summary_prewarm_is_delayed_not_inline(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            with mock.patch.object(backend, "_cached_control_room_mission_detail") as build_detail:
                with mock.patch("grant_agent.web_backend.threading.Timer") as timer:
                    with mock.patch("grant_agent.web_backend.MISSION_DETAIL_PREWARM_ENABLED", True):
                        timer.return_value = mock.Mock()
                        backend._prewarm_control_room_mission_details(
                            root,
                            {
                                "missions": [
                                    {"mission_id": "mission_a", "status": "running"},
                                    {"mission_id": "mission_b", "status": "completed"},
                                ]
                            },
                        )

            build_detail.assert_not_called()
            timer.assert_called_once()
            self.assertGreater(timer.call_args.args[0], 0)
            self.assertEqual(timer.call_args.kwargs["args"][1], "mission_a")
            timer.return_value.start.assert_called_once()

    def test_control_room_summary_prewarm_is_enabled_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            with mock.patch.object(backend, "_cached_control_room_mission_detail") as build_detail:
                with mock.patch("grant_agent.web_backend.threading.Timer") as timer:
                    timer.return_value = mock.Mock()
                    backend._prewarm_control_room_mission_details(
                        root,
                        {"missions": [{"mission_id": "mission_a", "status": "running"}]},
                    )

            build_detail.assert_not_called()
            timer.assert_called_once()
            timer.return_value.start.assert_called_once()

    def test_control_room_summary_prewarm_can_be_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            with mock.patch.object(backend, "_cached_control_room_mission_detail") as build_detail:
                with mock.patch("grant_agent.web_backend.threading.Timer") as timer:
                    with mock.patch("grant_agent.web_backend.MISSION_DETAIL_PREWARM_ENABLED", False):
                        backend._prewarm_control_room_mission_details(
                            root,
                            {"missions": [{"mission_id": "mission_a", "status": "running"}]},
                        )

            build_detail.assert_not_called()
            timer.assert_not_called()

    def test_control_room_snapshot_command_uses_full_live_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            with mock.patch.object(
                backend,
                "_run_cli",
                return_value={"schema": "fluxio.control_room.snapshot.v1", "skillLibrary": {"items": ["live"]}},
            ) as run_cli:
                result = backend.dispatch(
                    "get_control_room_snapshot_command",
                    {"root": str(root)},
                )

            self.assertEqual(result["skillLibrary"]["items"], ["live"])
            self.assertEqual(result["webBackend"]["commandSurface"], "http")
            self.assertEqual(run_cli.call_args.args[1], "control-room")
            self.assertEqual(run_cli.call_args.kwargs["timeout"], 180)
            self.assertFalse(run_cli.call_args.kwargs["fast_control_room"])

    def test_control_room_mission_detail_command_uses_in_process_live_store(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            with mock.patch.object(
                backend,
                "_cached_control_room_mission_detail",
                return_value={"schema": "fluxio.control_room.mission_detail.v1"},
            ) as build_detail:
                with mock.patch.object(backend, "_run_cli") as run_cli:
                    result = backend.dispatch(
                        "get_control_room_mission_detail_command",
                        {"root": str(root), "missionId": "mission_123", "eventLimit": 12},
                    )

            self.assertEqual(result["schema"], "fluxio.control_room.mission_detail.v1")
            self.assertEqual(result["webBackend"]["commandSurface"], "http")
            self.assertEqual(build_detail.call_args.args[0], root.resolve())
            self.assertEqual(build_detail.call_args.kwargs["mission_id"], "mission_123")
            self.assertEqual(build_detail.call_args.kwargs["event_limit"], 12)
            run_cli.assert_not_called()

    def test_control_room_mission_detail_command_rejects_missing_mission_id_before_store_load(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            with mock.patch.object(backend, "_cached_control_room_mission_detail") as build_detail:
                with self.assertRaises(RuntimeError):
                    backend.dispatch(
                        "get_control_room_mission_detail_command",
                        {"root": str(root), "eventLimit": 12},
                    )

            build_detail.assert_not_called()

    def test_control_room_mission_detail_command_normalizes_event_limit(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            with mock.patch.object(
                backend,
                "_cached_control_room_mission_detail",
                return_value={"schema": "fluxio.control_room.mission_detail.v1"},
            ) as build_detail:
                result = backend.dispatch(
                    "get_control_room_mission_detail_command",
                    {"root": str(root), "missionId": "mission_123", "eventLimit": 0},
                )

            self.assertEqual(result["schema"], "fluxio.control_room.mission_detail.v1")
            self.assertEqual(build_detail.call_args.kwargs["event_limit"], 80)

    def test_control_room_mission_detail_cache_reuses_matching_live_signature(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            payload = {
                "schema": "fluxio.control_room.mission_detail.v1",
                "performance": {
                    "source": "control_room_mission_detail",
                    "durationMs": 310.0,
                    "payloadBytes": 64,
                },
            }
            with mock.patch.object(
                backend,
                "_control_room_freshness_signature",
                return_value=(("missions.json", 1, 10),),
            ):
                with mock.patch.object(
                    backend,
                    "_build_control_room_mission_detail",
                    return_value=payload,
                ) as build_detail:
                    first = backend._cached_control_room_mission_detail(
                        root,
                        mission_id="mission_123",
                        event_limit=12,
                    )
                    second = backend._cached_control_room_mission_detail(
                        root,
                        mission_id="mission_123",
                        event_limit=12,
                    )

            self.assertEqual(build_detail.call_count, 1)
            self.assertEqual(first["performance"]["missionDetailCache"]["status"], "miss")
            self.assertEqual(second["performance"]["missionDetailCache"]["status"], "hit")
            self.assertEqual(second["performance"]["budget"]["status"], "pass")
            self.assertEqual(second["performance"]["budget"]["itemLimits"]["events"], 12)

    def test_control_room_mission_detail_cache_invalidates_when_live_signature_changes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            signatures = [
                (("missions.json", 1, 10),),
                (("missions.json", 2, 10),),
            ]
            with mock.patch.object(
                backend,
                "_control_room_freshness_signature",
                side_effect=signatures,
            ):
                with mock.patch("grant_agent.web_backend.MISSION_DETAIL_STALE_WHILE_REVALIDATE_SECONDS", 0):
                    with mock.patch.object(
                        backend,
                        "_build_control_room_mission_detail",
                        return_value={"schema": "fluxio.control_room.mission_detail.v1"},
                    ) as build_detail:
                        backend._cached_control_room_mission_detail(
                            root,
                            mission_id="mission_123",
                            event_limit=12,
                        )
                        backend._cached_control_room_mission_detail(
                            root,
                            mission_id="mission_123",
                            event_limit=12,
                        )

            self.assertEqual(build_detail.call_count, 2)

    def test_control_room_mission_detail_cache_serves_short_stale_hit(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            signatures = [
                (("events.jsonl", 1, 10),),
                (("events.jsonl", 2, 11),),
            ]
            with mock.patch.object(
                backend,
                "_control_room_freshness_signature",
                side_effect=signatures,
            ):
                with mock.patch.object(
                    backend,
                    "_build_control_room_mission_detail",
                    return_value={"schema": "fluxio.control_room.mission_detail.v1"},
                ) as build_detail:
                    first = backend._cached_control_room_mission_detail(
                        root,
                        mission_id="mission_123",
                        event_limit=12,
                    )
                    with mock.patch.object(
                        backend,
                        "_queue_mission_detail_cache_refresh",
                    ) as refresh_detail:
                        second = backend._cached_control_room_mission_detail(
                            root,
                            mission_id="mission_123",
                            event_limit=12,
                        )

            self.assertEqual(build_detail.call_count, 1)
            self.assertEqual(first["performance"]["missionDetailCache"]["status"], "miss")
            self.assertEqual(second["performance"]["missionDetailCache"]["status"], "hit")
            self.assertEqual(
                second["performance"]["missionDetailCache"]["freshness"],
                "stale-while-revalidate",
            )
            refresh_detail.assert_called_once()

    def test_control_room_mission_detail_waits_for_active_prewarm(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            signature = (("missions.json", 1, 10),)
            prewarm_key = backend._mission_detail_cache_key(root, "mission_123", 80)
            payload = {
                "schema": "fluxio.control_room.mission_detail.v1",
                "missionId": "mission_123",
                "performance": {
                    "source": "control_room_mission_detail",
                    "durationMs": 42.0,
                    "payloadBytes": 64,
                },
            }
            backend._mission_detail_prewarm_keys.add(prewarm_key)

            def store_prewarmed_payload() -> None:
                backend._store_mission_detail_cache(prewarm_key, signature, payload)
                with backend._mission_detail_cache_lock:
                    backend._mission_detail_prewarm_keys.discard(prewarm_key)

            timer = threading.Timer(0.03, store_prewarmed_payload)
            timer.daemon = True
            timer.start()
            try:
                with mock.patch.object(
                    backend,
                    "_control_room_freshness_signature",
                    return_value=signature,
                ):
                    with mock.patch.object(
                        backend,
                        "_build_control_room_mission_detail",
                    ) as build_detail:
                        with mock.patch("grant_agent.web_backend.MISSION_DETAIL_PREWARM_WAIT_SECONDS", 0.2):
                            detail = backend._cached_control_room_mission_detail(
                                root,
                                mission_id="mission_123",
                                event_limit=80,
                            )
            finally:
                timer.join(0.2)

            build_detail.assert_not_called()
            self.assertEqual(detail["missionId"], "mission_123")
            self.assertEqual(detail["performance"]["missionDetailCache"]["status"], "hit")

    def test_control_room_mission_detail_request_cancels_pending_prewarm(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            prewarm_key = backend._mission_detail_cache_key(root, "mission_123", 80)
            backend._mission_detail_prewarm_keys.add(prewarm_key)
            with mock.patch.object(
                backend,
                "_control_room_freshness_signature",
                return_value=(("missions.json", 1, 10),),
            ):
                with mock.patch.object(
                    backend,
                    "_build_control_room_mission_detail",
                    return_value={"schema": "fluxio.control_room.mission_detail.v1"},
                ) as build_detail:
                    with mock.patch("grant_agent.web_backend.MISSION_DETAIL_PREWARM_WAIT_SECONDS", 0):
                        backend._cached_control_room_mission_detail(
                            root,
                            mission_id="mission_123",
                            event_limit=80,
                        )
                        backend._run_mission_detail_prewarm(root, "mission_123", prewarm_key)

            self.assertEqual(build_detail.call_count, 1)
            self.assertNotIn(prewarm_key, backend._mission_detail_prewarm_keys)

    def test_export_mission_proof_digest_command_writes_reviewable_report(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            with mock.patch.object(
                backend,
                "_run_cli",
                return_value={"ok": True, "missionId": "mission_123", "reportPath": "digest.md"},
            ) as run_cli:
                result = backend.dispatch(
                    "export_mission_proof_digest_command",
                    {"root": str(root), "missionId": "mission_123"},
                )

            self.assertTrue(result["ok"])
            self.assertEqual(result["reportPath"], "digest.md")
            self.assertEqual(run_cli.call_args.args[1], "mission-proof-digest")
            self.assertEqual(run_cli.call_args.args[2], ["--mission-id", "mission_123"])
            self.assertEqual(run_cli.call_args.kwargs["timeout"], 120)

    def test_export_control_room_data_command_is_available_on_web_backend(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            with mock.patch.object(
                backend,
                "_run_cli",
                return_value={"ok": True, "exportPath": "control-room.json"},
            ) as run_cli:
                result = backend.dispatch("export_control_room_data_command", {"root": str(root)})

            self.assertTrue(result["ok"])
            self.assertEqual(result["exportPath"], "control-room.json")
            self.assertEqual(run_cli.call_args.args[1], "control-room-export")
            self.assertEqual(run_cli.call_args.kwargs["timeout"], 180)

    def test_apply_skill_repair_command_is_available_on_web_backend(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            with mock.patch.object(
                backend,
                "_run_cli",
                return_value={"ok": True, "receipt": {"status": "applied"}},
            ) as run_cli:
                result = backend.dispatch(
                    "apply_skill_repair_command",
                    {
                        "proposalId": "skill_repair:learned_risky_runner",
                        "skillId": "learned_risky_runner",
                        "reviewer": "operator",
                    },
                )

            self.assertTrue(result["ok"])
            self.assertEqual(run_cli.call_args.args[1], "skill-repair-apply")
            self.assertIn("--proposal-id", run_cli.call_args.args[2])
            self.assertIn("--skill-id", run_cli.call_args.args[2])
            self.assertEqual(run_cli.call_args.kwargs["timeout"], 120)

    def test_record_delivery_receipt_command_persists_browser_notification_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            result = backend.dispatch(
                "record_delivery_receipt_command",
                {
                    "missionId": "mission_123",
                    "channel": "browser_notification",
                    "destination": "current_browser",
                    "eventKind": "overnight_progress_digest",
                    "eventMessage": "One mission can continue hands-free.",
                    "status": "delivered",
                },
            )

            self.assertEqual(result["mission_id"], "mission_123")
            self.assertEqual(result["channel"], "browser_notification")
            self.assertEqual(result["status"], "delivered")
            receipt_path = root / ".agent_control" / "delivery_receipts.jsonl"
            self.assertTrue(receipt_path.exists())
            self.assertIn("overnight_progress_digest", receipt_path.read_text(encoding="utf-8"))

    def test_record_delivery_receipt_command_persists_runtime_provenance(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            result = backend.dispatch(
                "record_delivery_receipt_command",
                {
                    "missionId": "mission_hermes",
                    "channel": "telegram",
                    "destination": "operator",
                    "eventKind": "watchdog.problem_report",
                    "eventMessage": "No problem found.",
                    "status": "delivered",
                    "originRuntime": "hermes",
                    "originProvider": "minimax",
                    "originModel": "MiniMax-M3",
                    "transportProvider": "telegram_via_openclaw_token",
                    "producer": "watchdog",
                    "sourceSessionId": "session_123",
                },
            )

            self.assertEqual(result["origin_runtime"], "hermes")
            self.assertEqual(result["origin_provider"], "minimax")
            self.assertEqual(result["origin_model"], "MiniMax-M3")
            self.assertEqual(result["transport_provider"], "telegram_via_openclaw_token")
            self.assertEqual(result["producer"], "watchdog")
            receipt_text = (root / ".agent_control" / "delivery_receipts.jsonl").read_text(encoding="utf-8")
            self.assertIn("telegram_via_openclaw_token", receipt_text)

    def test_web_push_status_and_subscription_are_exposed_for_browser_registration(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            subscription = {
                "endpoint": "https://push.example.test/subscription/123",
                "keys": {"p256dh": "client-public-key", "auth": "client-auth-secret"},
            }

            with mock.patch.dict(
                "os.environ",
                {"FLUXIO_WEB_PUSH_PUBLIC_KEY": "BFluxioPublicKey"},
                clear=False,
            ):
                status = backend.dispatch("get_web_push_status_command", {})

            self.assertTrue(status["configured"])
            self.assertFalse(status["senderConfigured"])
            self.assertEqual(status["publicKey"], "BFluxioPublicKey")

            receipt = backend.dispatch(
                "record_web_push_subscription_command",
                {
                    "subscription": subscription,
                    "userAgent": "Fluxio test browser",
                },
            )

            self.assertEqual(receipt["schema"], "fluxio.web_push_subscription.v1")
            self.assertEqual(receipt["endpoint"], subscription["endpoint"])
            self.assertTrue(receipt["subscription"]["keysPresent"])
            subscription_path = root / ".agent_control" / "web_push_subscriptions.jsonl"
            self.assertTrue(subscription_path.exists())
            self.assertIn("Fluxio test browser", subscription_path.read_text(encoding="utf-8"))

    def test_generate_web_push_vapid_config_command_provisions_local_sender_keys(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            result = backend.dispatch(
                "generate_web_push_vapid_config_command",
                {"subject": "mailto:operator@example.test"},
            )
            status = backend.dispatch("get_web_push_status_command", {})

            self.assertEqual(result["schema"], "fluxio.web_push_vapid_provisioning.v1")
            self.assertTrue(result["ok"])
            self.assertTrue(result["privateKeyConfigured"])
            self.assertTrue(status["configured"])
            self.assertTrue(status["privateKeyConfigured"])
            self.assertTrue(status["localKeyConfigured"])
            self.assertEqual(status["configuredSource"], "local_agent_control")
            self.assertEqual(status["publicKey"], result["publicKey"])
            self.assertIn("web_push_vapid.json", status["setupPath"])
            vapid_path = root / ".agent_control" / "web_push_vapid.json"
            self.assertTrue(vapid_path.exists())
            self.assertIn("BEGIN PRIVATE KEY", vapid_path.read_text(encoding="utf-8"))

    def test_send_web_push_notification_command_records_real_sender_gap(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            backend.dispatch(
                "record_web_push_subscription_command",
                {
                    "subscription": {
                        "endpoint": "https://push.example.test/subscription/123",
                        "keys": {"p256dh": "client-public-key", "auth": "client-auth-secret"},
                    },
                    "userAgent": "Fluxio test browser",
                },
            )

            result = backend.dispatch(
                "send_web_push_notification_command",
                {
                    "missionId": "mission_123",
                    "title": "Slice complete",
                    "body": "Mission slice completed.",
                    "eventKind": "mission_slice_completed",
                },
            )

            self.assertEqual(result["schema"], "fluxio.web_push_delivery.v1")
            self.assertFalse(result["ok"])
            self.assertEqual(result["skippedCount"], 1)
            self.assertEqual(result["receipts"][0]["channel"], "web_push")
            self.assertIn(
                result["receipts"][0]["error_message"],
                {"web_push_vapid_keys_not_configured", "web_push_sender_dependency_missing"},
            )

    def test_ntfy_status_and_send_command_expose_open_source_phone_channel(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            status = backend.dispatch("get_ntfy_status_command", {})
            self.assertEqual(status["schema"], "fluxio.ntfy_status.v1")
            self.assertFalse(status["configured"])
            self.assertEqual(status["channel"], "ntfy")

            skipped = backend.dispatch(
                "send_ntfy_notification_command",
                {
                    "missionId": "mission_123",
                    "title": "Slice complete",
                    "body": "Mission slice completed.",
                    "eventKind": "mission.slice.completed",
                    "dryRun": True,
                },
            )
            self.assertEqual(skipped["schema"], "fluxio.ntfy_delivery.v1")
            self.assertFalse(skipped["ok"])
            self.assertEqual(skipped["receipt"]["status"], "skipped")
            self.assertEqual(skipped["receipt"]["error_message"], "ntfy_topic_not_configured")

    def test_ntfy_send_command_records_dry_run_receipt_when_topic_is_configured(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            (root / ".agent_control").mkdir()
            (root / ".agent_control" / "ntfy_settings.json").write_text(
                json.dumps(
                    {
                        "serverUrl": "https://ntfy.example.test",
                        "topic": "fluxio-test",
                        "token": "secret-token",
                    }
                ),
                encoding="utf-8",
            )
            backend = FluxioWebBackend(root, root)

            status = backend.dispatch("get_ntfy_status_command", {})
            self.assertTrue(status["configured"])
            self.assertTrue(status["senderConfigured"])
            self.assertTrue(status["tokenConfigured"])
            self.assertEqual(status["topic"], "fluxio-test")

            result = backend.dispatch(
                "send_ntfy_notification_command",
                {
                    "missionId": "mission_123",
                    "title": "Slice complete",
                    "body": "Mission slice completed.",
                    "eventKind": "mission.slice.completed",
                    "targetUrl": "/control?mode=agent&surface=agent&missionId=mission_123",
                    "dryRun": True,
                },
            )

            self.assertTrue(result["ok"])
            self.assertEqual(result["receipt"]["channel"], "ntfy")
            self.assertEqual(result["receipt"]["status"], "delivered")
            self.assertEqual(result["receipt"]["delivery_url"], "dry_run://ntfy/fluxio-test")
            receipts_path = root / ".agent_control" / "delivery_receipts.jsonl"
            self.assertIn("mission.slice.completed", receipts_path.read_text(encoding="utf-8"))

    def test_send_web_push_notification_command_supports_dry_run_delivery_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            backend.dispatch(
                "record_web_push_subscription_command",
                {
                    "subscription": {
                        "endpoint": "https://push.example.test/subscription/123",
                        "keys": {"p256dh": "client-public-key", "auth": "client-auth-secret"},
                    },
                    "userAgent": "Fluxio test browser",
                },
            )

            with mock.patch.dict(
                "os.environ",
                {
                    "FLUXIO_WEB_PUSH_PUBLIC_KEY": "BFluxioPublicKey",
                    "FLUXIO_WEB_PUSH_PRIVATE_KEY": "FluxioPrivateKey",
                },
                clear=False,
            ):
                with mock.patch("grant_agent.delivery_receipt._web_push_dependency_available", return_value=True):
                    result = backend.dispatch(
                        "send_web_push_notification_command",
                        {
                            "missionId": "mission_123",
                            "title": "Slice complete",
                            "body": "Mission slice completed.",
                            "eventKind": "mission_slice_completed",
                            "dryRun": True,
                        },
                    )

            self.assertTrue(result["ok"])
            self.assertEqual(result["deliveredCount"], 1)
            self.assertEqual(result["receipts"][0]["status"], "delivered")
            self.assertEqual(result["receipts"][0]["delivery_url"].split("/", 1)[0], "dry_run:")

    def test_start_control_room_mission_command_uses_async_dispatch(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            with mock.patch.object(backend, "_run_cli", return_value={"ok": True}) as run_cli:
                result = backend.dispatch(
                    "start_control_room_mission_command",
                    {
                        "workspaceId": "workspace_123",
                        "runtime": "hermes",
                        "objective": "Run Golf 40 for 2 days.",
                        "mode": "Autopilot",
                        "budgetHours": 48,
                    },
                )

            self.assertEqual(result, {"ok": True})
            self.assertEqual(run_cli.call_args.args[1], "mission-start")
            command_args = run_cli.call_args.args[2]
            self.assertIn("--launch-async", command_args)
            self.assertEqual(
                run_cli.call_args.kwargs["timeout"],
                MISSION_START_TIMEOUT_SECONDS,
            )

    def test_save_workspace_profile_command_skips_full_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            saved = {"workspace": {"workspace_id": "workspace_123"}}
            with mock.patch.object(backend, "_run_cli", return_value=saved) as run_cli:
                result = backend.dispatch(
                    "save_workspace_profile_command",
                    {
                        "name": "Fluxio project",
                        "path": str(root),
                        "defaultRuntime": "hermes",
                    },
                )

            self.assertEqual(result, saved)
            self.assertEqual(run_cli.call_args.args[1], "workspace-save")
            self.assertIn("--skip-snapshot", run_cli.call_args.args[2])
            self.assertEqual(run_cli.call_args.kwargs["timeout"], 180)

    def test_start_control_room_mission_command_omits_unconfigured_budget(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            with mock.patch.object(backend, "_run_cli", return_value={"ok": True}) as run_cli:
                backend.dispatch(
                    "start_control_room_mission_command",
                    {
                        "workspaceId": "workspace_123",
                        "runtime": "openclaw",
                        "objective": "Run the mission without a timer.",
                        "mode": "Autopilot",
                    },
                )

            command_args = run_cli.call_args.args[2]
            self.assertIn("--launch-async", command_args)
            self.assertNotIn("--budget-hours", command_args)

    def test_serve_artifact_requires_login_session(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            artifact_dir = root / ".agent_control" / "mission_artifacts" / "mission_proof"
            artifact_dir.mkdir(parents=True)
            artifact = artifact_dir / "index.html"
            artifact.write_text("<!doctype html><title>artifact proof</title>", encoding="utf-8")
            backend = FluxioWebBackend(root, root)

            class FakeHandler:
                def __init__(self, path: str, cookie: str = "") -> None:
                    self.path = path
                    self.headers = {"Cookie": cookie} if cookie else {}
                    self.wfile = io.BytesIO()
                    self.status: int | None = None
                    self.response_headers: dict[str, str] = {}

                def send_response(self, code: int) -> None:
                    self.status = code

                def send_header(self, key: str, value: str) -> None:
                    self.response_headers[key] = value

                def end_headers(self) -> None:
                    pass

            from urllib.parse import quote

            url = f"/api/artifact?path={quote(str(artifact), safe='')}"

            anonymous = FakeHandler(url)
            self.assertTrue(backend.serve_artifact(anonymous))
            self.assertEqual(anonymous.status, 401)
            payload = json.loads(anonymous.wfile.getvalue())
            self.assertFalse(payload["ok"])
            self.assertTrue(payload["loginRequired"])

            backend.sessions["session-token"] = {
                "username": "admin",
                "displayName": "Admin",
                "role": "admin",
                "createdAt": "2026-06-12T00:00:00+00:00",
            }
            authed = FakeHandler(
                url, cookie=f"{web_backend.SESSION_COOKIE_NAME}=session-token"
            )
            self.assertTrue(backend.serve_artifact(authed))
            self.assertEqual(authed.status, 200)
            self.assertIn(b"artifact proof", authed.wfile.getvalue())
            # SAMEORIGIN so the in-app Preview window can iframe artifacts.
            self.assertEqual(authed.response_headers.get("X-Frame-Options"), "SAMEORIGIN")

            stale = FakeHandler(
                url, cookie=f"{web_backend.SESSION_COOKIE_NAME}=expired-token"
            )
            self.assertTrue(backend.serve_artifact(stale))
            self.assertEqual(stale.status, 401)

    def test_local_session_bootstrap_is_loopback_only(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            class FakeHandler:
                def __init__(
                    self,
                    *,
                    client_host: str = "127.0.0.1",
                    host: str = "127.0.0.1:47880",
                    origin: str = "http://127.0.0.1:5174",
                ) -> None:
                    self.client_address = (client_host, 43120)
                    self.headers = {"Host": host}
                    if origin:
                        self.headers["Origin"] = origin

            token = backend.create_local_session(FakeHandler())
            self.assertIsInstance(token, str)
            self.assertIn(str(token), backend.sessions)

            self.assertIsNone(
                backend.create_local_session(
                    FakeHandler(client_host="100.125.54.118", host="sysnology.tail602108.ts.net:47880")
                )
            )
            self.assertIsNone(
                backend.create_local_session(
                    FakeHandler(origin="https://example.invalid")
                )
            )

            public_backend = FluxioWebBackend(
                root,
                root,
                public_url="https://sysnology.tail602108.ts.net:47880",
            )
            self.assertIsNone(public_backend.create_local_session(FakeHandler()))

    def test_quickstart_mission_command_forwards_turn_mode(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            with mock.patch.object(backend, "_run_cli", return_value={"ok": True}) as run_cli:
                backend.dispatch(
                    "quickstart_control_room_mission_command",
                    {"objective": "Build a landing page.", "turnMode": "plan"},
                )
            command_args = run_cli.call_args.args[2]
            self.assertEqual(run_cli.call_args.args[1], "mission-quickstart")
            self.assertIn("--turn-mode", command_args)
            self.assertEqual(command_args[command_args.index("--turn-mode") + 1], "plan")
            self.assertEqual(
                run_cli.call_args.kwargs["extra_env"],
                {"FLUXIO_MISSION_DISPATCH_MODE": "cluster_worker"},
            )

            with mock.patch.object(backend, "_run_cli", return_value={"ok": True}) as run_cli:
                backend.dispatch(
                    "quickstart_control_room_mission_command",
                    {"objective": "Build a landing page.", "turnMode": "1m"},
                )
            command_args = run_cli.call_args.args[2]
            self.assertEqual(command_args[command_args.index("--turn-mode") + 1], "max-context")

            with mock.patch.object(backend, "_run_cli", return_value={"ok": True}) as run_cli:
                backend.dispatch(
                    "quickstart_control_room_mission_command",
                    {"objective": "Build a landing page."},
                )
            command_args = run_cli.call_args.args[2]
            self.assertNotIn("--turn-mode", command_args)
            self.assertNotIn("--budget-hours", command_args)

            with mock.patch.object(backend, "_run_cli", return_value={"ok": True}) as run_cli:
                backend.dispatch(
                    "quickstart_control_room_mission_command",
                    {"objective": "Build a landing page.", "budgetHours": 2},
                )
            command_args = run_cli.call_args.args[2]
            self.assertEqual(command_args[command_args.index("--budget-hours") + 1], "2.0")

    def test_quickstart_mission_command_dedupes_retried_client_launch_token(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)
            first_started = threading.Event()
            release_first = threading.Event()
            results: dict[str, dict] = {}
            errors: list[BaseException] = []

            def run_cli_once(*_args, **_kwargs):
                first_started.set()
                self.assertTrue(release_first.wait(2.0))
                return {
                    "mission": {
                        "mission_id": "mission_once",
                        "missionId": "mission_once",
                    },
                    "launchedAsync": True,
                    "dispatch": {
                        "jobId": "job_mission_once",
                        "queue": "cluster_registry",
                        "worker": "grant_agent.worker",
                    },
                }

            def dispatch_quickstart(name: str) -> None:
                try:
                    results[name] = backend.dispatch(
                        "quickstart_control_room_mission_command",
                        {
                            "objective": "Build the HAPS AUV simulator.",
                            "turnMode": "standard",
                            "clientLaunchToken": "quickstart-token-123",
                        },
                    )
                except BaseException as exc:  # pragma: no cover - test failure path
                    errors.append(exc)

            with mock.patch.object(backend, "_run_cli", side_effect=run_cli_once) as run_cli:
                first = threading.Thread(target=dispatch_quickstart, args=("first",))
                first.start()
                self.assertTrue(first_started.wait(2.0))

                second = threading.Thread(target=dispatch_quickstart, args=("second",))
                second.start()
                time.sleep(0.05)
                release_first.set()
                first.join(2.0)
                second.join(2.0)

            self.assertFalse(first.is_alive())
            self.assertFalse(second.is_alive())
            self.assertEqual(errors, [])
            self.assertEqual(run_cli.call_count, 1)
            self.assertEqual(results["first"]["idempotency"]["status"], "created")
            self.assertEqual(results["second"]["idempotency"]["status"], "duplicate")
            self.assertEqual(results["first"]["mission"]["mission_id"], "mission_once")
            self.assertEqual(results["second"]["mission_id"], "mission_once")
            self.assertEqual(results["second"]["dispatch"]["jobId"], "job_mission_once")

    def test_apply_control_room_mission_action_resume_uses_async_dispatch(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            with mock.patch.object(backend, "_run_cli", return_value={"ok": True}) as run_cli:
                result = backend.dispatch(
                    "apply_control_room_mission_action_command",
                    {
                        "missionId": "mission_abc",
                        "action": "resume",
                    },
                )

            self.assertEqual(result, {"ok": True})
            self.assertEqual(run_cli.call_args.args[1], "mission-action")
            command_args = run_cli.call_args.args[2]
            self.assertIn("--launch-async", command_args)
            self.assertEqual(
                run_cli.call_args.kwargs["timeout"],
                MISSION_ACTION_TIMEOUT_SECONDS,
            )

    def test_apply_control_room_mission_action_extend_budget_can_resume_async(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            with mock.patch.object(backend, "_run_cli", return_value={"ok": True}) as run_cli:
                result = backend.dispatch(
                    "apply_control_room_mission_action_command",
                    {
                        "missionId": "mission_budget",
                        "action": "extend-budget",
                        "budgetHours": 18,
                        "launchAsync": True,
                    },
                )

            self.assertEqual(result, {"ok": True})
            self.assertEqual(run_cli.call_args.args[1], "mission-action")
            command_args = run_cli.call_args.args[2]
            self.assertIn("extend-budget", command_args)
            self.assertIn("--budget-hours", command_args)
            self.assertIn("18", command_args)
            self.assertIn("--launch-async", command_args)
            self.assertEqual(
                run_cli.call_args.kwargs["timeout"],
                MISSION_ACTION_TIMEOUT_SECONDS,
            )

    def test_apply_control_room_mission_action_parallelize_worktree_can_launch_async(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            with mock.patch.object(backend, "_run_cli", return_value={"ok": True}) as run_cli:
                result = backend.dispatch(
                    "apply_control_room_mission_action_command",
                    {
                        "missionId": "mission_queue",
                        "action": "parallelize-worktree",
                        "launchAsync": True,
                    },
                )

            self.assertEqual(result, {"ok": True})
            self.assertEqual(run_cli.call_args.args[1], "mission-action")
            command_args = run_cli.call_args.args[2]
            self.assertIn("parallelize-worktree", command_args)
            self.assertIn("--launch-async", command_args)
            self.assertEqual(
                run_cli.call_args.kwargs["timeout"],
                MISSION_ACTION_TIMEOUT_SECONDS,
            )

    def test_apply_control_room_mission_action_complete_forwards_operator_closeout(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            with mock.patch.object(backend, "_run_cli", return_value={"ok": True}) as run_cli:
                result = backend.dispatch(
                    "apply_control_room_mission_action_command",
                    {
                        "missionId": "mission_done",
                        "action": "complete",
                        "operatorValueScore": 91,
                        "operatorOutcome": "useful",
                        "operatorCloseoutNote": "The artifact is ready to reuse.",
                    },
                )

            self.assertEqual(result, {"ok": True})
            self.assertEqual(run_cli.call_args.args[1], "mission-action")
            command_args = run_cli.call_args.args[2]
            self.assertIn("--operator-value-score", command_args)
            self.assertIn("91", command_args)
            self.assertIn("--operator-outcome", command_args)
            self.assertIn("useful", command_args)
            self.assertIn("--operator-closeout-note", command_args)
            self.assertIn("The artifact is ready to reuse.", command_args)

    def test_record_control_room_lane_control_uses_cli_receipt_command(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            with mock.patch.object(backend, "_run_cli", return_value={"ok": True}) as run_cli:
                result = backend.dispatch(
                    "record_control_room_lane_control_command",
                    {
                        "missionId": "mission_lane",
                        "role": "executor",
                        "action": "open-proof",
                        "reason": "Operator opened proof.",
                    },
                )

            self.assertEqual(result, {"ok": True})
            self.assertEqual(run_cli.call_args.args[1], "mission-lane-control")
            command_args = run_cli.call_args.args[2]
            self.assertIn("--mission-id", command_args)
            self.assertIn("mission_lane", command_args)
            self.assertIn("--role", command_args)
            self.assertIn("executor", command_args)
            self.assertIn("--action", command_args)
            self.assertIn("open-proof", command_args)
            self.assertIn("--reason", command_args)
            self.assertIn("Operator opened proof.", command_args)

    def test_health_response_includes_security_headers(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            FluxioWebBackend(root, root)

            class DummyHeaders:
                def get(self, key: str) -> str:
                    return ""

            class DummyHandler:
                def __init__(self) -> None:
                    self.headers = DummyHeaders()
                    self.headers_out: dict[str, str] = {}
                    self.wfile = io.BytesIO()

                def send_response(self, _status: int) -> None:
                    return

                def send_header(self, key: str, value: str) -> None:
                    self.headers_out[key] = value

                def end_headers(self) -> None:
                    return

            from grant_agent.web_backend import _json_response

            handler = DummyHandler()
            _json_response(handler, 200, {"ok": True})
            self.assertEqual(handler.headers_out.get("X-Content-Type-Options"), "nosniff")
            self.assertEqual(handler.headers_out.get("X-Frame-Options"), "DENY")
            self.assertEqual(handler.headers_out.get("Referrer-Policy"), "no-referrer")
            self.assertEqual(handler.headers_out.get("Cache-Control"), "no-store")

    def test_static_manifest_uses_installable_pwa_content_type(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            (root / "manifest.webmanifest").write_text(
                '{"display":"standalone"}',
                encoding="utf-8",
            )
            backend = FluxioWebBackend(root, root)

            class DummyHandler:
                path = "/manifest.webmanifest"

                def __init__(self) -> None:
                    self.headers_out: dict[str, str] = {}
                    self.wfile = io.BytesIO()

                def send_response(self, status: int) -> None:
                    self.headers_out["Status"] = str(status)

                def send_header(self, key: str, value: str) -> None:
                    self.headers_out[key] = value

                def end_headers(self) -> None:
                    return

            handler = DummyHandler()
            self.assertTrue(backend.serve_file(handler))
            self.assertEqual(handler.headers_out.get("Status"), "200")
            self.assertEqual(
                handler.headers_out.get("Content-Type"),
                "application/manifest+json; charset=utf-8",
            )
            self.assertIn(b"standalone", handler.wfile.getvalue())

    def test_static_shell_and_service_worker_are_not_browser_cached(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            (root / "index.html").write_text("<html></html>", encoding="utf-8")
            (root / "service-worker.js").write_text("self.skipWaiting();", encoding="utf-8")
            (root / "assets").mkdir()
            (root / "assets" / "app.js").write_text("console.log('ok');", encoding="utf-8")
            backend = FluxioWebBackend(root, root)

            class DummyHandler:
                def __init__(self, path: str) -> None:
                    self.path = path
                    self.headers_out: dict[str, str] = {}
                    self.wfile = io.BytesIO()

                def send_response(self, status: int) -> None:
                    self.headers_out["Status"] = str(status)

                def send_header(self, key: str, value: str) -> None:
                    self.headers_out[key] = value

                def end_headers(self) -> None:
                    return

            index_handler = DummyHandler("/control")
            self.assertTrue(backend.serve_file(index_handler))
            self.assertEqual(index_handler.headers_out.get("Cache-Control"), "no-store")

            worker_handler = DummyHandler("/service-worker.js")
            self.assertTrue(backend.serve_file(worker_handler))
            self.assertEqual(worker_handler.headers_out.get("Cache-Control"), "no-store")

            asset_handler = DummyHandler("/assets/app.js")
            self.assertTrue(backend.serve_file(asset_handler))
            self.assertEqual(asset_handler.headers_out.get("Cache-Control"), "no-store")

            nested_asset_handler = DummyHandler("/control/assets/app.js")
            self.assertTrue(backend.serve_file(nested_asset_handler))
            self.assertEqual(nested_asset_handler.headers_out.get("Content-Type"), "text/javascript; charset=utf-8")
            self.assertNotIn(b"<html", nested_asset_handler.wfile.getvalue().lower())
            self.assertIn(b"console.log('ok');", nested_asset_handler.wfile.getvalue())

    def test_main_refuses_duplicate_backend_port(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            with mock.patch(
                "grant_agent.web_backend.tcp_port_accepts_connection",
                return_value=True,
            ):
                result = web_backend.main(
                    [
                        "--host",
                        "127.0.0.1",
                        "--port",
                        "47880",
                        "--root",
                        str(root),
                        "--static-root",
                        str(root),
                    ]
                )

            self.assertEqual(result, 98)

    def test_backend_refreshes_live_storage_pressure_and_writes_latest(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            backend = FluxioWebBackend(root, root)

            report = backend.dispatch(
                "get_nas_storage_pressure_command",
                {"path": str(root), "writeLatest": True},
            )

            self.assertEqual(report["schema"], "fluxio.nas_storage_pressure.v1")
            self.assertTrue(report["measuredUsageAvailable"])
            self.assertTrue((root / ".agent_control" / "nas_storage_pressure_latest.json").exists())

    def test_backend_attaches_verifier_proof_with_preview_urls(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            run_dir = root / "tmp-ui-checks" / "bridge"
            run_dir.mkdir(parents=True)
            screenshot = run_dir / "agent-preview.png"
            screenshot.write_bytes(b"png-by-extension")
            report_path = run_dir / "workbench-program-bridge-check.json"
            report_path.write_text(json.dumps({"passed": True}), encoding="utf-8")
            backend = FluxioWebBackend(root, root)

            manifest = backend.dispatch(
                "attach_verifier_proof_command",
                {
                    "missionId": "mission_ui",
                    "flowId": "bridge-flow",
                    "reportPath": str(report_path),
                    "artifacts": [{"kind": "screenshot", "label": "Agent Preview", "path": str(screenshot)}],
                    "checks": [{"checkId": "agent-preview", "passed": True}],
                },
            )

            self.assertEqual(manifest["schema"], "fluxio.ui_verifier_proof_attachment.v1")
            self.assertEqual(manifest["artifactCount"], 2)
            self.assertTrue(manifest["manifestPreviewUrl"].startswith("/api/artifact?id="))
            self.assertTrue(all(item["previewUrl"].startswith("/api/artifact?id=") for item in manifest["artifacts"]))


if __name__ == "__main__":
    unittest.main()
