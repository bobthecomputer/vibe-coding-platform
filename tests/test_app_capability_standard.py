from __future__ import annotations

import json
import os
import pathlib
import sys
import tempfile
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.app_capability_standard import build_connected_apps_snapshot, load_mock_manifests
from grant_agent.models import utc_now_iso


class AppCapabilityStandardTests(unittest.TestCase):
    def test_repository_manifest_uses_canonical_signal_briefs_identity(self) -> None:
        repository_root = pathlib.Path(__file__).resolve().parents[1]
        manifests = load_mock_manifests(repository_root)
        signal_briefs = next(
            item for item in manifests if item.app_id == "neyvia.app.signal-briefs"
        )

        self.assertEqual(
            signal_briefs.manifest_id,
            "manifest_neyvia_app_signal_briefs",
        )
        self.assertEqual(
            signal_briefs.bridge["source_repository"],
            "https://github.com/bobthecomputer/neyvia-app-signal-briefs",
        )
        self.assertEqual(
            signal_briefs.bridge["source_commit"],
            "f4011b8f4829f33fa17ce39e3a3e8abf3ceceb8b",
        )

    def test_build_connected_apps_snapshot_does_not_rewrite_state_when_nothing_changed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace_root = pathlib.Path(temp_dir) / "vibe-coding-platform"
            workspace_root.mkdir(parents=True)
            (workspace_root / "config").mkdir()
            (workspace_root / ".agent_control").mkdir()
            (workspace_root / "config" / "connected_apps.json").write_text(
                json.dumps(
                    [
                        {
                            "manifest_id": "manifest_oratio_viva",
                            "schema_version": "fluxio.app-capability/v0-draft",
                            "app_id": "oratio-viva",
                            "name": "Oratio Viva",
                            "description": "Speech bridge",
                            "bridge": {
                                "transport": "http",
                                "endpoint": "http://127.0.0.1:47830/fluxio",
                                "healthcheck": "/health",
                                "event_stream": "/events",
                            },
                            "auth": {"mode": "local_token", "scopes": ["voice.render"]},
                            "permissions": ["task.run", "context.read", "action.invoke"],
                            "tasks": [
                                {
                                    "task_id": "render-voice-preview",
                                    "label": "Render voice preview",
                                    "description": "Preview",
                                }
                            ],
                            "context_surfaces": [
                                {
                                    "surface_id": "voice-catalog",
                                    "label": "Voice Catalog",
                                    "description": "Catalog",
                                    "access": "read",
                                }
                            ],
                            "action_hooks": [
                                {
                                    "hook_id": "queue-render",
                                    "label": "Queue Render",
                                    "description": "Queue",
                                    "mutability": "write",
                                }
                            ],
                        }
                    ],
                    indent=2,
                ),
                encoding="utf-8",
            )

            state_path = workspace_root / ".agent_control" / "connected_apps_state.json"
            build_connected_apps_snapshot(workspace_root)
            original_text = state_path.read_text(encoding="utf-8")
            original_mtime = state_path.stat().st_mtime_ns

            time.sleep(0.05)
            build_connected_apps_snapshot(workspace_root)

            self.assertEqual(state_path.read_text(encoding="utf-8"), original_text)
            self.assertEqual(state_path.stat().st_mtime_ns, original_mtime)
            persisted_state = json.loads(original_text)
            self.assertNotIn("last_seen_at", persisted_state["oratio-viva"])

    def test_build_connected_apps_snapshot_uses_live_reference_app_and_follow_on_solantir(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace_root = pathlib.Path(temp_dir) / "vibe-coding-platform"
            workspace_root.mkdir(parents=True)
            (workspace_root / "config").mkdir()
            (workspace_root / ".agent_control").mkdir()
            (workspace_root / "config" / "connected_apps.json").write_text(
                json.dumps(
                    [
                        {
                            "manifest_id": "manifest_oratio_viva",
                            "schema_version": "fluxio.app-capability/v0-draft",
                            "app_id": "oratio-viva",
                            "name": "Oratio Viva",
                            "description": "Speech bridge",
                            "bridge": {
                                "transport": "http",
                                "endpoint": "http://127.0.0.1:47830/fluxio",
                                "healthcheck": "/health",
                                "event_stream": "/events",
                            },
                            "auth": {"mode": "local_token", "scopes": ["voice.render"]},
                            "permissions": ["task.run", "context.read", "action.invoke"],
                            "tasks": [
                                {
                                    "task_id": "render-voice-preview",
                                    "label": "Render voice preview",
                                    "description": "Preview",
                                }
                            ],
                            "context_surfaces": [
                                {
                                    "surface_id": "voice-catalog",
                                    "label": "Voice Catalog",
                                    "description": "Catalog",
                                    "access": "read",
                                }
                            ],
                            "action_hooks": [
                                {
                                    "hook_id": "queue-render",
                                    "label": "Queue Render",
                                    "description": "Queue",
                                    "mutability": "write",
                                }
                            ],
                        },
                        {
                            "manifest_id": "manifest_solantir_terminal",
                            "schema_version": "fluxio.app-capability/v0-draft",
                            "app_id": "solantir-terminal",
                            "name": "Solantir Terminal",
                            "description": "Follow-on bridge",
                            "bridge": {
                                "transport": "workspace_bridge",
                                "endpoint": "local://solantir-terminal",
                                "healthcheck": "npm run typecheck",
                                "event_stream": "local-events",
                                "workspace_root": str(workspace_root.parent / "Solantir"),
                                "app_subdir": "apps/terminal",
                                "verification_commands": ["npm run typecheck", "npm run test:data"],
                            },
                            "auth": {"mode": "local_session", "scopes": ["watchlist.write"]},
                            "permissions": ["task.run", "context.read", "approval.request", "feed.read", "delivery.receipt"],
                            "tasks": [
                                {
                                    "task_id": "verify-intelligence-feeds",
                                    "label": "Verify intelligence feeds",
                                    "description": "Verify feeds",
                                }
                            ],
                            "context_surfaces": [
                                {
                                    "surface_id": "intelligence-feeds",
                                    "label": "Intelligence Feeds",
                                    "description": "Feed readiness",
                                    "access": "read",
                                }
                            ],
                            "action_hooks": [
                                {
                                    "hook_id": "ack-alert",
                                    "label": "Acknowledge alert",
                                    "description": "Ack",
                                    "mutability": "write",
                                }
                            ],
                        },
                    ],
                    indent=2,
                ),
                encoding="utf-8",
            )

            oratio_root = workspace_root.parent / "OratioViva"
            (oratio_root / "backend").mkdir(parents=True)
            (oratio_root / "frontend").mkdir(parents=True)
            (oratio_root / "backend" / "dia2_worker.py").write_text("print('ok')\n", encoding="utf-8")
            (oratio_root / "backend" / "qwen_tts_worker.py").write_text("print('ok')\n", encoding="utf-8")
            (oratio_root / "frontend" / "package.json").write_text(
                json.dumps({"name": "oratio-viva-ui", "version": "0.1.0"}),
                encoding="utf-8",
            )
            solantir_root = workspace_root.parent / "Solantir"
            solantir_terminal_root = solantir_root / "apps" / "terminal"
            (solantir_terminal_root / "src" / "config").mkdir(parents=True)
            (solantir_terminal_root / "src" / "services").mkdir(parents=True)
            (solantir_terminal_root / "src" / "components").mkdir(parents=True)
            (solantir_terminal_root / "tests").mkdir(parents=True)
            (solantir_terminal_root / "dist").mkdir(parents=True)
            (solantir_root / "packages" / "contracts" / "src").mkdir(parents=True)
            (solantir_root / "package.json").write_text(
                json.dumps({"name": "solantir-terminal", "version": "1.0.0"}),
                encoding="utf-8",
            )
            (solantir_terminal_root / "package.json").write_text(
                json.dumps(
                    {
                        "name": "solantir-terminal-app",
                        "version": "2.5.6",
                        "scripts": {
                            "typecheck": "tsc --noEmit",
                            "test:data": "node --test tests/*.test.mjs",
                            "test:sidecar": "node --test tests/desktop-runtime-contract.test.mjs",
                            "build": "node scripts/build-variant.mjs",
                            "preview": "node scripts/vite-variant.mjs preview",
                        },
                    }
                ),
                encoding="utf-8",
            )
            (solantir_terminal_root / "vite.config.ts").write_text(
                (
                    "const path='/api/rss-proxy'; function rssProxyPlugin(){return {name:'rss-proxy-local'}};\n"
                    "const handleYoutubeLive = async () => {}; function youtubeLivePlugin(){return {configurePreviewServer(server){server.middlewares.use(handleYoutubeLive);}}}\n"
                ),
                encoding="utf-8",
            )
            (solantir_terminal_root / "settings.html").write_text("<main>settings</main>\n", encoding="utf-8")
            (solantir_terminal_root / "tests" / "feed-camera-contract.test.mjs").write_text(
                "import test from 'node:test'; test('feed camera', () => {});\n",
                encoding="utf-8",
            )
            (solantir_terminal_root / "tests" / "desktop-runtime-contract.test.mjs").write_text(
                "import test from 'node:test'; test('desktop runtime', () => {});\n",
                encoding="utf-8",
            )
            (solantir_terminal_root / "dist" / "index.html").write_text("<main>app</main>\n", encoding="utf-8")
            (solantir_terminal_root / "dist" / "settings.html").write_text("<main>settings</main>\n", encoding="utf-8")
            (solantir_terminal_root / "dist" / "sw.js").write_text("self.addEventListener('install', () => {});\n", encoding="utf-8")
            (solantir_root / "packages" / "contracts" / "src" / "solantir.ts").write_text(
                "export interface NormalizedFeedItem { id: string }\n",
                encoding="utf-8",
            )
            (solantir_terminal_root / "src" / "config" / "feeds.ts").write_text(
                "export const feeds = [{ name: 'Reuters', url: 'https://example.com/rss' }]\n",
                encoding="utf-8",
            )
            (solantir_terminal_root / "src" / "services" / "rss.ts").write_text(
                "export async function fetchFeed() { return [] }\n",
                encoding="utf-8",
            )
            (solantir_terminal_root / "src" / "components" / "LiveNewsPanel.ts").write_text(
                "const src = '/api/youtube/embed?videoId=abc'; export class LiveNewsPanel {}\n",
                encoding="utf-8",
            )
            (solantir_terminal_root / "src" / "components" / "LiveWebcamsPanel.ts").write_text(
                "import { fetchLiveVideoId } from '@/services/live-news'; const src = 'youtube-nocookie.com/embed/abc'; fetchLiveVideoId(feed.channelHandle); const copy = 'webcam-feed-status Live lookup unavailable - Open camera feed'; export class LiveWebcamsPanel {}\n",
                encoding="utf-8",
            )
            (solantir_terminal_root / "src" / "services" / "briefing-studio.ts").write_text(
                "export function getBriefingStudioState() { return {} }\n",
                encoding="utf-8",
            )
            proof_dir = workspace_root / ".agent_control" / "solantir_preview_proofs"
            proof_dir.mkdir(parents=True)
            proof_dir.joinpath("latest.json").write_text(
                json.dumps(
                    {
                        "schema": "fluxio.solantir.preview_verification.v1",
                        "status": "passed",
                        "checkedAt": utc_now_iso(),
                        "terminalRoot": str(solantir_terminal_root),
                        "summary": "7/7 Solantir preview checks passed.",
                        "checks": [{"id": "rss-proxy-live-fetch", "passed": True}],
                    }
                ),
                encoding="utf-8",
            )

            snapshot = build_connected_apps_snapshot(workspace_root)

            sessions = {item["app_id"]: item for item in snapshot["connectedSessions"]}
            self.assertEqual(sessions["oratio-viva"]["status"], "connected")
            self.assertNotIn("mind-tower", sessions)
            self.assertEqual(sessions["solantir-terminal"]["status"], "available")
            self.assertEqual(sessions["solantir-terminal"]["bridge_health"], "workspace_ready")
            self.assertEqual(
                sessions["solantir-terminal"]["latest_task_result"]["payload"]["deliveryReceipt"]["command"],
                "record_delivery_receipt_command",
            )
            solantir_payload = sessions["solantir-terminal"]["latest_task_result"]["payload"]
            self.assertEqual(solantir_payload["verificationProof"]["status"], "verified")
            self.assertTrue(solantir_payload["rssProxyReady"])
            self.assertTrue(solantir_payload["feedCameraContractReady"])
            self.assertTrue(solantir_payload["livePreviewVerified"])
            self.assertTrue(solantir_payload["livePreviewProof"]["ready"])
            self.assertTrue(solantir_payload["desktopRuntimeContractReady"])
            self.assertTrue(solantir_payload["buildArtifactsReady"])
            self.assertEqual(solantir_payload["browserPreview"]["url"], "http://127.0.0.1:4173/")
            self.assertIn("Intelligence Feeds", {item["label"] for item in sessions["solantir-terminal"]["context_preview"]})
            self.assertIn("Solantir Terminal workspace bridge is ready", snapshot["recommendation"])
            self.assertNotIn("manifest-only", snapshot["recommendation"])
            self.assertEqual(
                sessions["oratio-viva"]["task_history"][0]["sourceKind"],
                "connected_app",
            )
            self.assertNotIn("Mind Tower", {item["name"] for item in snapshot["discoveredApps"]})

    def test_synology_fast_sync_bridge_uses_http_status_when_available(self) -> None:
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                if self.path == "/api/status":
                    payload = {
                        "message": "Fast Sync ready on LAN.",
                        "selectedMode": "tailscale",
                        "selectedHost": "synology.local",
                        "targetReady": True,
                        "targetRoot": "/volume1/Cowork",
                        "sourceRoot": "C:/Users/paul/projects/Cowork",
                    }
                elif self.path == "/api/job":
                    payload = {
                        "state": "running",
                        "direction": "upload",
                        "completedFiles": 3,
                        "remainingFiles": 2,
                        "currentPath": "web/index.html",
                    }
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                body = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                workspace_root = pathlib.Path(temp_dir) / "vibe-coding-platform"
                workspace_root.mkdir(parents=True)
                (workspace_root / "config").mkdir()
                (workspace_root / ".agent_control").mkdir()
                cowork_root = workspace_root.parent / "Cowork"
                (cowork_root / "synology_fast_ui").mkdir(parents=True)
                (cowork_root / "synology-fast-ui.py").write_text("print('ok')\n", encoding="utf-8")
                (workspace_root / "config" / "connected_apps.json").write_text(
                    json.dumps(
                        [
                            {
                                "manifest_id": "manifest_synology_fast_sync",
                                "schema_version": "fluxio.app-capability/v0-draft",
                                "app_id": "synology-fast-sync",
                                "name": "Synology Fast Sync",
                                "description": "Fast sync bridge",
                                "bridge": {
                                    "transport": "http",
                                    "endpoint": f"http://127.0.0.1:{server.server_port}",
                                    "healthcheck": "/api/status",
                                    "event_stream": "/api/job",
                                },
                                "auth": {"mode": "local_session", "scopes": ["sync.status"]},
                                "permissions": ["task.run", "context.read"],
                                "tasks": [
                                    {
                                        "task_id": "monitor-fast-sync",
                                        "label": "Monitor Fast Sync output",
                                        "description": "Monitor",
                                    }
                                ],
                                "context_surfaces": [
                                    {
                                        "surface_id": "sync-status",
                                        "label": "Sync Status",
                                        "description": "Status",
                                        "access": "read",
                                    }
                                ],
                                "action_hooks": [
                                    {
                                        "hook_id": "start-sync-selection",
                                        "label": "Start Sync Selection",
                                        "description": "Queue selected transfer",
                                        "mutability": "write",
                                    }
                                ],
                            }
                        ],
                        indent=2,
                    ),
                    encoding="utf-8",
                )

                thread = __import__("threading").Thread(target=server.serve_forever, daemon=True)
                thread.start()
                snapshot = build_connected_apps_snapshot(workspace_root)
                session = snapshot["connectedSessions"][0]
                self.assertEqual(session["app_id"], "synology-fast-sync")
                self.assertEqual(session["status"], "connected")
                self.assertEqual(session["approval_callback"]["channel"], "mobile_web")
                self.assertIn("Upload output", session["latest_task_result"]["resultSummary"])
                self.assertIn("Fast Sync ready", session["context_preview"][0]["summary"])
                self.assertEqual(session["ui_hints"]["bridgeRole"], "nas_storage")
                self.assertEqual(session["ui_hints"]["sourceRoot"], "C:/Users/paul/projects/Cowork")
                self.assertEqual(session["ui_hints"]["targetRoot"], "/volume1/Cowork")
                self.assertEqual(
                    session["latest_task_result"]["payload"]["safeDirections"],
                    ["upload", "download"],
                )
                self.assertTrue(
                    session["latest_task_result"]["payload"]["requiresApprovalForWrite"]
                )
                self.assertEqual(
                    session["latest_task_result"]["payload"]["bridgePlan"]["writePolicy"],
                    "preview_then_approve",
                )
        finally:
            server.shutdown()

    def test_synology_fast_sync_reports_activation_required_when_mapping_is_inactive(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace_root = pathlib.Path(temp_dir) / "vibe-coding-platform"
            workspace_root.mkdir(parents=True)
            (workspace_root / "config").mkdir()
            (workspace_root / ".agent_control").mkdir()
            cowork_root = workspace_root.parent / "Cowork"
            cowork_root.mkdir(parents=True)
            target_root = workspace_root.parent / "missing-nas" / "projects"
            (workspace_root / "config" / "connected_apps.json").write_text(
                json.dumps(
                    [
                        {
                            "manifest_id": "manifest_synology_fast_sync",
                            "schema_version": "fluxio.app-capability/v0-draft",
                            "app_id": "synology-fast-sync",
                            "name": "Synology Fast Sync",
                            "description": "Fast sync bridge",
                            "bridge": {
                                "transport": "http",
                                "endpoint": "http://127.0.0.1:9",
                                "healthcheck": "/api/status",
                                "event_stream": "/api/job",
                                "workspace_root": str(cowork_root),
                                "source_root": str(workspace_root.parent),
                                "target_root": str(target_root),
                                "nas_host": "100.125.54.118",
                                "control_protocol": "ssh",
                                "ssh_user": "Codex2",
                                "ssh_port": 22,
                                "requested_ssh_port": 22,
                                "ssh_port_status": "verified TCP reachability on SSH/SFTP port 22",
                                "remote_project_root": "/volume1/Saclay/projects",
                                "connection_mode": "tailscale",
                                "activation_project": "Core",
                                "activation_command": str(cowork_root / "map-synology-fast-path.cmd"),
                            },
                            "auth": {"mode": "local_session", "scopes": ["sync.status"]},
                            "permissions": ["task.run", "context.read"],
                            "tasks": [
                                {
                                    "task_id": "monitor-fast-sync",
                                    "label": "Monitor Fast Sync output",
                                    "description": "Monitor",
                                }
                            ],
                            "context_surfaces": [
                                {
                                    "surface_id": "sync-status",
                                    "label": "Sync Status",
                                    "description": "Status",
                                    "access": "read",
                                }
                            ],
                            "action_hooks": [
                                {
                                    "hook_id": "start-sync-selection",
                                    "label": "Start Sync Selection",
                                    "description": "Queue selected transfer",
                                    "mutability": "write",
                                }
                            ],
                        }
                    ],
                    indent=2,
                ),
                encoding="utf-8",
            )

            snapshot = build_connected_apps_snapshot(workspace_root)
            session = snapshot["connectedSessions"][0]
            payload = session["latest_task_result"]["payload"]
            self.assertEqual(session["status"], "available")
            self.assertFalse(payload["targetReady"])
            self.assertTrue(payload["activationRequired"])
            self.assertEqual(payload["activationProject"], "Core")
            self.assertIn("Activate the Core project", payload["activationHint"])
            self.assertEqual(payload["controlProtocol"], "ssh")
            self.assertEqual(payload["controlPort"], 22)
            self.assertEqual(payload["requestedSshPort"], 22)
            self.assertEqual(payload["sshPortStatus"], "verified TCP reachability on SSH/SFTP port 22")
            self.assertEqual(payload["sshUser"], "Codex2")
            self.assertEqual(payload["remoteProjectRoot"], "/volume1/Saclay/projects")

    def test_synology_fast_sync_can_enable_automatic_bidirectional_policy(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace_root = pathlib.Path(temp_dir) / "vibe-coding-platform"
            workspace_root.mkdir(parents=True)
            (workspace_root / "config").mkdir()
            (workspace_root / ".agent_control").mkdir()
            cowork_root = workspace_root.parent / "Cowork"
            cowork_root.mkdir(parents=True)
            target_root = workspace_root.parent / "nas-projects"
            target_root.mkdir(parents=True)
            (workspace_root / "config" / "connected_apps.json").write_text(
                json.dumps(
                    [
                        {
                            "manifest_id": "manifest_synology_fast_sync",
                            "schema_version": "fluxio.app-capability/v0-draft",
                            "app_id": "synology-fast-sync",
                            "name": "Synology Fast Sync",
                            "description": "Fast sync bridge",
                            "bridge": {
                                "transport": "http",
                                "endpoint": "http://127.0.0.1:9",
                                "healthcheck": "/api/status",
                                "event_stream": "/api/job",
                                "workspace_root": str(cowork_root),
                                "source_root": str(workspace_root.parent),
                                "target_root": str(target_root),
                                "nas_host": "100.125.54.118",
                                "control_protocol": "ssh",
                                "ssh_user": "Codex2",
                                "ssh_port": 22,
                                "requested_ssh_port": 22,
                                "remote_project_root": "/volume1/Saclay/projects",
                                "requires_approval_for_write": False,
                                "auto_sync": True,
                                "write_policy": "automatic_bidirectional",
                            },
                            "auth": {"mode": "local_session", "scopes": ["sync.status"]},
                            "permissions": ["task.run", "context.read"],
                            "tasks": [
                                {
                                    "task_id": "monitor-fast-sync",
                                    "label": "Monitor Fast Sync output",
                                    "description": "Monitor",
                                }
                            ],
                            "context_surfaces": [
                                {
                                    "surface_id": "sync-status",
                                    "label": "Sync Status",
                                    "description": "Status",
                                    "access": "read",
                                }
                            ],
                            "action_hooks": [
                                {
                                    "hook_id": "start-sync-selection",
                                    "label": "Start Sync Selection",
                                    "description": "Queue selected transfer",
                                    "mutability": "write",
                                }
                            ],
                        }
                    ],
                    indent=2,
                ),
                encoding="utf-8",
            )

            snapshot = build_connected_apps_snapshot(workspace_root)
            payload = snapshot["connectedSessions"][0]["latest_task_result"]["payload"]
            bridge_plan = payload["bridgePlan"]
            self.assertFalse(payload["requiresApprovalForWrite"])
            self.assertTrue(bridge_plan["autoSyncEnabled"])
            self.assertEqual(bridge_plan["writePolicy"], "automatic_bidirectional")
            self.assertEqual(payload["safeDirections"], ["upload", "download"])

    def test_synology_fast_sync_still_builds_session_when_cowork_root_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace_root = pathlib.Path(temp_dir) / "vibe-coding-platform"
            workspace_root.mkdir(parents=True)
            (workspace_root / "config").mkdir()
            (workspace_root / ".agent_control").mkdir()
            remote_root = workspace_root.parent / "nas-projects"
            remote_root.mkdir(parents=True)
            (workspace_root / "config" / "connected_apps.json").write_text(
                json.dumps(
                    [
                        {
                            "manifest_id": "manifest_synology_fast_sync",
                            "schema_version": "fluxio.app-capability/v0-draft",
                            "app_id": "synology-fast-sync",
                            "name": "Synology Fast Sync",
                            "description": "Fast sync bridge",
                            "bridge": {
                                "transport": "http",
                                "endpoint": "http://127.0.0.1:9",
                                "healthcheck": "/api/status",
                                "event_stream": "/api/job",
                                "workspace_root": "C:/Users/paul/Projects/Cowork",
                                "source_root": "C:/Users/paul/Projects",
                                "target_root": "Q:/fluxio-missing-nas-projects",
                                "remote_project_root": str(remote_root),
                            },
                            "auth": {"mode": "local_session", "scopes": ["sync.status"]},
                            "permissions": ["task.run", "context.read"],
                            "tasks": [
                                {
                                    "task_id": "monitor-fast-sync",
                                    "label": "Monitor Fast Sync output",
                                    "description": "Monitor",
                                }
                            ],
                            "context_surfaces": [
                                {
                                    "surface_id": "sync-status",
                                    "label": "Sync Status",
                                    "description": "Status",
                                    "access": "read",
                                }
                            ],
                            "action_hooks": [
                                {
                                    "hook_id": "start-sync-selection",
                                    "label": "Start Sync Selection",
                                    "description": "Queue selected transfer",
                                    "mutability": "write",
                                }
                            ],
                        }
                    ],
                    indent=2,
                ),
                encoding="utf-8",
            )

            snapshot = build_connected_apps_snapshot(workspace_root)
            session = snapshot["connectedSessions"][0]
            payload = session["latest_task_result"]["payload"]
            self.assertEqual(session["app_id"], "synology-fast-sync")
            self.assertNotEqual(session["status"], "missing")
            self.assertEqual(payload["targetRoot"], str(remote_root))
            self.assertTrue(payload["targetReady"])

    def test_cloud_drive_bridge_reports_google_login_and_requires_approval(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace_root = pathlib.Path(temp_dir) / "vibe-coding-platform"
            workspace_root.mkdir(parents=True)
            (workspace_root / "config").mkdir()
            (workspace_root / ".agent_control").mkdir()
            cloud_root = pathlib.Path(temp_dir) / "GoogleDrive" / "My Drive"
            cloud_root.mkdir(parents=True)
            (workspace_root / "config" / "connected_apps.json").write_text(
                json.dumps(
                    [
                        {
                            "manifest_id": "manifest_cloud_drive_sync",
                            "schema_version": "fluxio.app-capability/v0-draft",
                            "app_id": "cloud-drive-sync",
                            "name": "Cloud Drive Bridge",
                            "description": "Cloud storage bridge",
                            "bridge": {
                                "transport": "local_mount_oauth",
                                "endpoint": "local://cloud-drive",
                                "healthcheck": "provider-presence",
                                "event_stream": "local-events",
                                "source_root": str(workspace_root.parent),
                            },
                            "auth": {
                                "mode": "google_oauth_or_local_mount",
                                "scopes": ["drive.status"],
                            },
                            "permissions": ["task.run", "context.read", "cloud.plan"],
                            "tasks": [
                                {
                                    "task_id": "monitor-cloud-drive",
                                    "label": "Monitor Cloud Drive bridge",
                                    "description": "Monitor",
                                }
                            ],
                            "context_surfaces": [
                                {
                                    "surface_id": "cloud-drive-status",
                                    "label": "Cloud Drive Status",
                                    "description": "Status",
                                    "access": "read",
                                }
                            ],
                            "action_hooks": [
                                {
                                    "hook_id": "queue-cloud-drive-transfer",
                                    "label": "Queue Cloud Drive Transfer",
                                    "description": "Queue",
                                    "mutability": "write",
                                }
                            ],
                            "ui_hints": {
                                "category": "storage",
                                "bridgeRole": "cloud_storage",
                                "providers": ["google-drive"],
                                "primaryProvider": "google-drive",
                            },
                        }
                    ],
                    indent=2,
                ),
                encoding="utf-8",
            )

            original_root = os.environ.get("FLUXIO_GOOGLE_DRIVE_ROOT")
            original_oauth = os.environ.get("FLUXIO_GOOGLE_DRIVE_OAUTH_PRESENT")
            os.environ["FLUXIO_GOOGLE_DRIVE_ROOT"] = str(cloud_root)
            os.environ["FLUXIO_GOOGLE_DRIVE_OAUTH_PRESENT"] = "1"
            try:
                snapshot = build_connected_apps_snapshot(workspace_root)
            finally:
                if original_root is None:
                    os.environ.pop("FLUXIO_GOOGLE_DRIVE_ROOT", None)
                else:
                    os.environ["FLUXIO_GOOGLE_DRIVE_ROOT"] = original_root
                if original_oauth is None:
                    os.environ.pop("FLUXIO_GOOGLE_DRIVE_OAUTH_PRESENT", None)
                else:
                    os.environ["FLUXIO_GOOGLE_DRIVE_OAUTH_PRESENT"] = original_oauth

            session = snapshot["connectedSessions"][0]
            payload = session["latest_task_result"]["payload"]
            self.assertEqual(session["app_id"], "cloud-drive-sync")
            self.assertEqual(session["status"], "connected")
            self.assertEqual(session["ui_hints"]["bridgeRole"], "cloud_storage")
            self.assertTrue(payload["googleLoginReady"])
            self.assertEqual(payload["safeDirections"], ["upload", "download"])
            self.assertTrue(payload["requiresApprovalForWrite"])
            self.assertEqual(payload["mountedRoots"][0]["provider"], "google-drive")


if __name__ == "__main__":
    unittest.main()
