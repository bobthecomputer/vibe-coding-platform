from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.connected_device_bridge import (
    BridgeActionRequest,
    CommandCapability,
    ConnectedHostManifest,
    FileRootScope,
    AppSurfaceCapability,
    GitHubAuthCapability,
    PermissionGrant,
    build_connected_host_manifests,
    build_dual_path_bridge_snapshot,
    evaluate_bridge_action,
    manual_github_bridge_actions,
    load_bridge_permission_grants,
    record_bridge_audit_event,
    upsert_bridge_permission_grant,
    build_bridge_operation_receipt,
    build_live_review_structured_feedback_receipt,
)
from grant_agent.models import WorkspaceProfile


class ConnectedDeviceBridgeTests(unittest.TestCase):
    def test_capability_snapshot_models_local_and_nas_hosts_with_sync_status(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            local_root = root / "local"
            nas_root = root / "nas"
            local_root.mkdir()
            nas_root.mkdir()
            workspace = WorkspaceProfile(
                workspace_id="workspace_bridge",
                name="Bridge Workspace",
                root_path=str(nas_root),
                default_runtime="hermes",
                workspace_type="python",
                local_project_path=str(local_root),
                nas_project_path=str(nas_root),
                sync_mode="manual",
                sync_direction="bidirectional",
                openai_codex_auth_mode="oauth",
            )

            snapshot = build_dual_path_bridge_snapshot(
                root,
                workspaces=[workspace],
                provider_auth_presence={"openai-codex": True},
                command_presence={"local": {"git": True, "gh": True}, "nas": {"git": False, "gh": False}},
            )

            self.assertEqual(snapshot["schemaVersion"], "connected-device-bridge/v1")
            self.assertEqual(snapshot["status"], "ready")
            self.assertEqual({host["hostId"] for host in snapshot["hosts"]}, {"local", "nas"})
            local = next(host for host in snapshot["hosts"] if host["hostId"] == "local")
            nas = next(host for host in snapshot["hosts"] if host["hostId"] == "nas")
            self.assertTrue(local["githubAuth"]["authenticated"])
            self.assertIn("gh", [item["command"] for item in local["commandCapabilities"]])
            self.assertFalse(next(item for item in nas["commandCapabilities"] if item["command"] == "gh")["available"])
            self.assertEqual(snapshot["sync"][0]["direction"], "bidirectional")
            self.assertIn("Local gh/git can perform authenticated GitHub work", snapshot["manualGitHubBridge"]["summary"])

    def test_permission_gate_denies_unapproved_local_file_scope_and_records_denial(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            allowed = root / "allowed"
            outside = root / "outside"
            allowed.mkdir()
            outside.mkdir()
            manifest = ConnectedHostManifest(
                host_id="local",
                label="Local computer",
                host_type="local_computer",
                trust_level="user_approved",
                permissions=[PermissionGrant(capability="file.read", state="approved", scope=str(allowed))],
                file_roots=[FileRootScope(root_id="workspace", path=str(allowed), access="read", permission_state="approved")],
            )
            request = BridgeActionRequest(
                action_id="read_outside",
                action_type="read_file",
                direction="nas_to_local",
                source_host="nas",
                target_host="local",
                path=str(outside / "secret.txt"),
            )

            nas = ConnectedHostManifest(host_id="nas", label="NAS runtime", host_type="nas_runtime")
            decision = evaluate_bridge_action([nas, manifest], request, audit_root=root)

            self.assertEqual(decision.status, "denied")
            self.assertIn("outside approved file roots", decision.reason)
            audit_rows = [json.loads(line) for line in (root / ".agent_control" / "connected_device_bridge_audit.jsonl").read_text().splitlines()]
            self.assertEqual(audit_rows[-1]["status"], "denied")
            self.assertEqual(audit_rows[-1]["performedByHost"], "local")

    def test_manual_github_bridge_scenario_requires_local_gh_git_and_approval(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            nas_root = root / "nas"
            local_root = root / "local"
            nas_root.mkdir()
            local_root.mkdir()
            hosts = [
                ConnectedHostManifest(
                    host_id="nas",
                    label="NAS runtime",
                    host_type="nas_runtime",
                    file_roots=[FileRootScope(root_id="nas-workspace", path=str(nas_root), access="read_write", permission_state="approved")],
                    command_capabilities=[CommandCapability(command="git", available=False), CommandCapability(command="gh", available=False)],
                ),
                ConnectedHostManifest(
                    host_id="local",
                    label="Local Codex computer",
                    host_type="local_computer",
                    trust_level="user_approved",
                    permissions=[
                        PermissionGrant(capability="file.write", state="approved", scope=str(local_root)),
                        PermissionGrant(capability="command.run", state="approved", scope="gh"),
                        PermissionGrant(capability="github.auth", state="approved", scope="gh"),
                    ],
                    file_roots=[FileRootScope(root_id="local-workspace", path=str(local_root), access="read_write", permission_state="approved")],
                    command_capabilities=[
                        CommandCapability(command="git", available=True, approval_required=True, permission_state="approved"),
                        CommandCapability(command="gh", available=True, approval_required=True, permission_state="approved"),
                    ],
                    github_auth=GitHubAuthCapability(authenticated=True, source="gh-cli", permission_state="approved"),
                ),
            ]

            actions = manual_github_bridge_actions(str(nas_root), str(local_root))
            decisions = [evaluate_bridge_action(hosts, action, audit_root=root) for action in actions]

            self.assertTrue(all(decision.status == "approved" for decision in decisions))
            self.assertEqual(decisions[-1].performed_by_host, "nas")
            audit_path = record_bridge_audit_event(root, decisions[-1])
            self.assertTrue(audit_path.exists())
            rows = [json.loads(line) for line in audit_path.read_text().splitlines()]
            self.assertIn("sync_result_to_nas", [row["actionId"] for row in rows])

    def test_command_gate_marks_missing_permission_as_pending_approval(self) -> None:
        manifest = ConnectedHostManifest(
            host_id="local",
            label="Local Codex computer",
            host_type="local_computer",
            command_capabilities=[CommandCapability(command="gh", available=True, approval_required=True, permission_state="pending")],
            github_auth=GitHubAuthCapability(authenticated=True, source="gh-cli", permission_state="approved"),
        )
        request = BridgeActionRequest(
            action_id="merge_pr",
            action_type="use_github_auth",
            direction="nas_to_local",
            source_host="nas",
            target_host="local",
            command="gh pr merge 123 --merge",
        )

        decision = evaluate_bridge_action(
            [manifest, ConnectedHostManifest(host_id="nas", label="NAS runtime", host_type="nas_runtime")],
            request,
        )

        self.assertEqual(decision.status, "pending_approval")
        self.assertEqual(decision.approval_required, True)
        self.assertIn("requires approval", decision.reason)

    def test_command_gate_denies_unsafe_shell_operator_even_if_prefix_matches(self) -> None:
        host = ConnectedHostManifest(
            host_id="local",
            label="Local Codex computer",
            host_type="local_computer",
            permissions=[PermissionGrant("command.run", "approved", "gh")],
            command_capabilities=[
                CommandCapability(command="gh", available=True, approval_required=True, permission_state="approved", allowed_prefixes=["gh pr"])
            ],
        )
        nas = ConnectedHostManifest(host_id="nas", label="NAS", host_type="nas_runtime")
        request = BridgeActionRequest(
            action_id="unsafe_merge",
            action_type="run_command",
            direction="nas_to_local",
            source_host="nas",
            target_host="local",
            command="gh pr merge 123 --merge; rm -rf /",
        )
        decision = evaluate_bridge_action([nas, host], request)
        self.assertEqual(decision.status, "denied")
        self.assertIn("unsafe shell operators", decision.reason)

    def test_surface_inspection_requires_surface_permission_grant(self) -> None:
        host = ConnectedHostManifest(
            host_id="local",
            label="Local Codex computer",
            host_type="local_computer",
            app_surfaces=[
                AppSurfaceCapability(
                    surface_id="browser",
                    label="Local browser",
                    surface_type="browser",
                    available=True,
                    permission_state="approved",
                )
            ],
        )
        nas = ConnectedHostManifest(host_id="nas", label="NAS", host_type="nas_runtime")
        request = BridgeActionRequest(
            action_id="inspect_browser",
            action_type="inspect_browser",
            direction="nas_to_local",
            source_host="nas",
            target_host="local",
            surface_id="browser",
        )
        pending = evaluate_bridge_action([nas, host], request)
        self.assertEqual(pending.status, "pending_approval")
        host.permissions.append(PermissionGrant("surface.inspect", "approved", "browser"))
        approved = evaluate_bridge_action([nas, host], request)
        self.assertEqual(approved.status, "approved")

    def test_direction_and_source_host_must_match_bridge_lane(self) -> None:
        host = ConnectedHostManifest(host_id="local", label="Local", host_type="local_computer")
        request = BridgeActionRequest(
            action_id="bad_lane",
            action_type="read_file",
            direction="nas_to_local",
            source_host="local",
            target_host="local",
            path="/tmp/x",
        )
        decision = evaluate_bridge_action([host], request)
        self.assertEqual(decision.status, "denied")
        self.assertIn("direction nas_to_local requires source=nas and target=local", decision.reason)

    def test_operation_receipt_links_manual_github_bridge_steps_with_host_status_and_audit(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            nas_root = root / "nas"
            local_root = root / "local"
            nas_root.mkdir()
            local_root.mkdir()
            hosts = [
                ConnectedHostManifest(
                    host_id="nas",
                    label="NAS runtime",
                    host_type="nas_runtime",
                    file_roots=[FileRootScope(root_id="nas-workspace", path=str(nas_root), access="read_write", permission_state="approved")],
                    permissions=[PermissionGrant("file.write", "approved", str(nas_root))],
                ),
                ConnectedHostManifest(
                    host_id="local",
                    label="Local Codex computer",
                    host_type="local_computer",
                    file_roots=[FileRootScope(root_id="local-workspace", path=str(local_root), access="read_write", permission_state="approved")],
                    permissions=[
                        PermissionGrant("file.write", "approved", str(local_root)),
                        PermissionGrant("command.run", "approved", "gh"),
                        PermissionGrant("github.auth", "approved", "gh"),
                    ],
                    command_capabilities=[CommandCapability("gh", True, True, "approved", ["gh pr"]), CommandCapability("git", True, True, "approved")],
                    github_auth=GitHubAuthCapability(authenticated=True, source="gh-cli", permission_state="approved"),
                ),
            ]

            receipt = build_bridge_operation_receipt(
                hosts,
                manual_github_bridge_actions(str(nas_root), str(local_root)),
                operation_id="manual-gh-reference",
                audit_root=root,
            )

            self.assertEqual(receipt["operationId"], "manual-gh-reference")
            self.assertEqual(receipt["status"], "approved")
            self.assertEqual(receipt["steps"][1]["performedByHost"], "local")
            self.assertEqual(receipt["steps"][-1]["performedByHost"], "nas")
            self.assertEqual(receipt["steps"][0]["syncStatus"], "queued")
            self.assertEqual(receipt["hostStatus"], {"local": "approved", "nas": "approved"})
            self.assertEqual(receipt["pendingApprovals"], [])
            self.assertEqual(receipt["denials"], [])
            receipt_path = root / ".agent_control" / "connected_device_bridge_receipts.jsonl"
            self.assertTrue(receipt_path.exists())
            self.assertIn("manual-gh-reference", receipt_path.read_text(encoding="utf-8"))

    def test_operation_receipt_surfaces_pending_and_denied_steps_without_executing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            local_root = root / "local"
            local_root.mkdir()
            manifest = ConnectedHostManifest(
                host_id="local",
                label="Local Codex computer",
                host_type="local_computer",
                command_capabilities=[CommandCapability("gh", True, True, "pending")],
                github_auth=GitHubAuthCapability(authenticated=True, source="gh-cli", permission_state="pending"),
            )
            nas = ConnectedHostManifest(host_id="nas", label="NAS runtime", host_type="nas_runtime")
            receipt = build_bridge_operation_receipt(
                [nas, manifest],
                [
                    BridgeActionRequest("needs_gh", "use_github_auth", "nas_to_local", "nas", "local", command="gh pr merge 1 --merge"),
                    BridgeActionRequest("bad_path", "read_file", "nas_to_local", "nas", "local", path=str(root / "outside.txt")),
                ],
                operation_id="blocked-bridge",
                audit_root=root,
            )

            self.assertEqual(receipt["status"], "denied")
            self.assertEqual(receipt["hostStatus"]["local"], "denied")
            self.assertEqual(receipt["pendingApprovals"][0]["actionId"], "needs_gh")
            self.assertEqual(receipt["denials"][0]["actionId"], "bad_path")
            self.assertTrue(all(step["resultStatus"] == "not_executed" for step in receipt["steps"]))

    def test_persisted_permission_grants_turn_manual_github_bridge_from_pending_to_approved(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            nas_root = root / "nas"
            local_root = root / "local"
            nas_root.mkdir()
            local_root.mkdir()
            workspace = WorkspaceProfile(
                workspace_id="workspace_bridge",
                name="Bridge Workspace",
                root_path=str(nas_root),
                default_runtime="hermes",
                workspace_type="python",
                local_project_path=str(local_root),
                nas_project_path=str(nas_root),
            )

            pending_snapshot = build_dual_path_bridge_snapshot(
                root,
                workspaces=[workspace],
                provider_auth_presence={"github": True},
                command_presence={"local": {"git": True, "gh": True}, "nas": {"git": False, "gh": False}},
            )
            self.assertIn("gh", {row["scope"] for row in pending_snapshot["pendingApprovals"]})

            upsert_bridge_permission_grant(root, "local", PermissionGrant("command.run", "approved", "gh", "User approved PR merge bridge", "owner"))
            upsert_bridge_permission_grant(root, "local", PermissionGrant("github.auth", "approved", "gh", "User approved GitHub identity bridge", "owner"))
            self.assertEqual(load_bridge_permission_grants(root)["local"][0].capability, "command.run")

            approved_snapshot = build_dual_path_bridge_snapshot(
                root,
                workspaces=[workspace],
                provider_auth_presence={"github": True},
                command_presence={"local": {"git": True, "gh": True}, "nas": {"git": False, "gh": False}},
            )
            self.assertNotIn(("local", "command.run", "gh"), {(row["hostId"], row["capability"], row["scope"]) for row in approved_snapshot["pendingApprovals"]})
            local = next(host for host in approved_snapshot["hosts"] if host["hostId"] == "local")
            self.assertEqual(next(item for item in local["commandCapabilities"] if item["command"] == "gh")["permissionState"], "approved")
            hosts = build_connected_host_manifests(
                root,
                workspaces=[workspace],
                provider_auth_presence={"github": True},
                command_presence={"local": {"git": True, "gh": True}, "nas": {"git": False, "gh": False}},
            )
            action = BridgeActionRequest("local_gh_merge", "use_github_auth", "nas_to_local", "nas", "local", command="gh pr merge --merge")
            decision = evaluate_bridge_action(hosts, action)
            self.assertEqual(decision.status, "approved")

    def test_live_review_structured_feedback_receipt_preserves_handoff_context(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)

            receipt = build_live_review_structured_feedback_receipt(
                event_id="evt-live-review-42",
                route_context={"route": "live-review", "plannerModel": "gpt-5.5", "executorModel": "gpt-5.3-codex"},
                task_context={"objective": "polish Live Review backend receipt", "surface": "Live Review"},
                verifier_feedback={"verdict": "focused", "summary": "Close only the structured-feedback gap"},
                planner_executor_handoff_id="handoff-plan-exec-42",
                next_idea="Expose the receipt ID beside the Live Review feedback button.",
                audit_root=root,
            )

            self.assertEqual(receipt["receiptKind"], "live_review_structured_feedback")
            self.assertEqual(receipt["eventName"], "agent:structured-feedback")
            self.assertEqual(receipt["eventId"], "evt-live-review-42")
            self.assertEqual(receipt["plannerExecutorHandoffId"], "handoff-plan-exec-42")
            self.assertEqual(receipt["routeContext"]["route"], "live-review")
            self.assertEqual(receipt["taskContext"]["objective"], "polish Live Review backend receipt")
            self.assertEqual(receipt["verifierFeedback"]["summary"], "Close only the structured-feedback gap")
            self.assertTrue(receipt["timestamp"])
            self.assertIn("receipt ID", receipt["nextIdea"])
            receipt_path = root / ".agent_control" / "connected_device_bridge_receipts.jsonl"
            rows = [json.loads(line) for line in receipt_path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(rows[-1]["eventId"], "evt-live-review-42")
            self.assertEqual(rows[-1]["status"], "received")


if __name__ == "__main__":
    unittest.main()
