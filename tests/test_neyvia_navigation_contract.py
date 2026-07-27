from __future__ import annotations

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
SHELL = ROOT / "web" / "src" / "fluxio" / "FluxioShell.jsx"
REFERENCE_SHELL = ROOT / "web" / "src" / "fluxio" / "FluxioReferenceShell.jsx"
PRODUCT_MODE_PANELS = ROOT / "web" / "src" / "fluxio" / "NeyviaProductModePanels.jsx"
PRODUCT_MODE_STYLES = ROOT / "web" / "src" / "fluxio" / "neyviaProductMode.css"
STYLE_PATHS = (
    ROOT / "web" / "src" / "fluxio" / "styles.css",
    ROOT / "web" / "src" / "fluxio" / "stylesReference.css",
    ROOT / "web" / "src" / "fluxio" / "stylesReferencePolish.css",
)
PWA = ROOT / "web" / "src" / "pwa.ts"
TAURI = ROOT / "src-tauri" / "src" / "lib.rs"


def read_fluxio_styles() -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in STYLE_PATHS)


class NeyviaNavigationContractTests(unittest.TestCase):
    def test_simplified_sidebar_and_workflow_runtime_binding_are_renderable(self) -> None:
        reference = REFERENCE_SHELL.read_text(encoding="utf-8")
        panels = PRODUCT_MODE_PANELS.read_text(encoding="utf-8")
        styles = PRODUCT_MODE_STYLES.read_text(encoding="utf-8")

        self.assertNotIn('className="fluxos-left-rail"', reference)
        self.assertIn("selectedRuntime,", reference)
        self.assertIn('activeSurface={effectiveSurface}', reference)
        self.assertIn('onSetSurface={onSetSurface}', reference)
        self.assertIn('NeyviaWorkflowsSurface', reference)
        self.assertIn('New Chat', panels)
        self.assertIn('New Orchestration', panels)
        self.assertIn('> Workflows', panels)
        self.assertIn('> Images', panels)
        self.assertIn('> Settings', panels)
        self.assertIn('src="/icons/neyvia-192.png"', panels)
        self.assertIn("inbox.threads.length ?", panels)
        self.assertIn(
            '.fluxos-shell[data-neyvia-shell="true"][data-neyvia-surface][data-neyvia-show-labels]',
            styles,
        )
        self.assertIn("grid-template-columns: 248px minmax(0, 1fr) !important", styles)

    def test_conversation_rail_opens_the_exact_durable_history(self) -> None:
        shell = SHELL.read_text(encoding="utf-8")
        reference_shell = REFERENCE_SHELL.read_text(encoding="utf-8")
        panels = PRODUCT_MODE_PANELS.read_text(encoding="utf-8")
        styles = PRODUCT_MODE_read_fluxio_styles()

        self.assertIn('callNeyvia("get_neyvia_conversation_command"', panels)
        self.assertIn("includeTurns: true", panels)
        self.assertIn("turnLimit: 80", panels)
        self.assertIn("conversationLoading: true", panels)
        self.assertIn('aria-current={selected ? "true" : undefined}', panels)
        self.assertIn("row.conversationId === activeConversationId", panels)
        self.assertIn("orchestrationConversations.find(row => row.conversationId === activeConversationId)", panels)
        self.assertIn("data-active-conversation-id={activeOrchestration?.conversationId", panels)
        self.assertIn("selectedNeyviaConversation?.kind === \"chat\"", reference_shell)
        self.assertIn("selectedConversationMessages", reference_shell)
        self.assertIn("selectedNeyviaChat || isTrustedLiveDialogueSource", reference_shell)
        self.assertIn("const rawThreadMessageEntries = selectedNeyviaChat", reference_shell)
        self.assertIn("data-selected-neyvia-conversation", reference_shell)
        self.assertIn("This history view is read-only", reference_shell)
        self.assertIn("Load earlier messages", reference_shell)
        self.assertIn("neyvia-conversation-skeleton", reference_shell)
        self.assertIn("loadEarlierNeyviaConversation", reference_shell)
        self.assertIn("activeConversationId={props.selectedNeyviaConversation?.conversationId", reference_shell)
        self.assertIn("conversationId: activeSessionId", shell)
        self.assertIn("conversationId: missionSessionId", shell)
        self.assertGreaterEqual(shell.count("userTurnId: userChatTurn?.id"), 2)
        self.assertGreaterEqual(shell.count("assistantTurnId: pendingChatTurn?.id"), 2)
        self.assertIn('new CustomEvent("neyvia:conversation-updated"', shell)
        self.assertIn('window.addEventListener("neyvia:conversation-updated"', panels)
        self.assertIn(".neyvia-conversation-list > button.is-selected", styles)

    def test_project_and_past_session_rail_is_visible(self) -> None:
        source = REFERENCE_SHELL.read_text(encoding="utf-8")

        self.assertIn('data-workspace-session-rail="true"', source)
        self.assertIn('aria-label="Projects and past sessions"', source)
        self.assertIn("Past sessions", source)
        self.assertIn("project.storageLabel", source)
        self.assertIn('project.isNas ? "NAS" : "PC"', source)

    def test_all_configured_role_routes_have_switchable_direct_controls(self) -> None:
        source = REFERENCE_SHELL.read_text(encoding="utf-8")
        shell = SHELL.read_text(encoding="utf-8")

        self.assertIn("function FluxioRoleRouteChooser", source)
        self.assertIn('["planner", "backend", "frontend", "executor", "verifier"]', source)
        self.assertIn("data-agent-role-route={role}", source)
        self.assertIn("onRoleFieldChange", source)
        self.assertIn("Save team route", source)
        self.assertIn('data-orchestration-layout-choice="inline"', source)
        self.assertIn('data-orchestration-layout-choice="drawer"', source)
        self.assertIn('data-orchestration-drawer="true"', source)
        self.assertIn('data-orchestration-tutorial="true"', source)
        self.assertIn("What each role owns", source)
        self.assertIn("Default, High, and Ultra reasoning", source)
        self.assertIn("Three useful starter routes", source)
        self.assertNotIn('data-agent-start-storage-control="true"', source)
        self.assertIn("Configure agents", source)
        self.assertIn("showLayoutSwitch={false}", source)
        self.assertIn("showModeStorageControls={false}", source)
        self.assertNotIn('label: agentStartBackendReady ? "NAS settings" : "Connect NAS"', source)
        self.assertIn("runtimes: runtimeOptions", shell)
        self.assertIn('effort: normalizeRouteEffort(requested.effort || explicit.effort || effective.effort, "default")', shell)
        self.assertIn('const effort = normalizeRouteEffort(item.effort, "default")', shell)
        self.assertIn("model: item.model.trim(),\n        effort,", shell)

    def test_folder_picker_uses_neyvia_browser_and_labels_nas_roots(self) -> None:
        source = SHELL.read_text(encoding="utf-8")

        self.assertIn("Browse Neyvia folders", source)
        self.assertIn("Choose a Neyvia workspace", source)
        self.assertIn("isNasRoot", source)
        self.assertIn('root_path: rootPath', source)
        self.assertNotIn("openWorkspaceDirectoryPicker()", source)

    def test_global_notification_overlay_is_not_rendered(self) -> None:
        source = SHELL.read_text(encoding="utf-8")
        styles = read_fluxio_styles()

        self.assertNotIn("<NotificationStack", source)
        self.assertIn(".notification-stack {", styles)
        self.assertIn("display: none !important", styles)

    def test_mission_launch_feedback_stays_inside_the_launcher(self) -> None:
        source = SHELL.read_text(encoding="utf-8")

        self.assertIn("missionLaunchFeedback", source)
        self.assertIn('data-mission-launch-feedback="true"', source)
        self.assertIn("Dispatching the mission to the live runtime...", source)
        self.assertIn("Saving the selected route without blocking mission dispatch...", source)
        self.assertIn("retryAttempts: 3,\n            refresh: false,", source)
        self.assertIn("Mission launch failed:", source)

    def test_active_launcher_is_one_canonical_mission_surface(self) -> None:
        source = SHELL.read_text(encoding="utf-8")
        styles = read_fluxio_styles()
        active_surface = source.split("  return (\n    <>", 1)[1].split("\n  return (\n    <div", 1)[0]

        self.assertIn('data-mission-command-launcher="true"', active_surface)
        self.assertIn('title="Launch a mission"', active_surface)
        self.assertIn("Turn one outcome into a verified run.", active_surface)
        self.assertIn('aria-label="Select a mission"', active_surface)
        self.assertIn("Select a mission", active_surface)
        self.assertIn('data-mission-template-action="configure"', source)
        self.assertIn("renderCanonicalMissionTemplate", active_surface)
        self.assertLess(
            active_surface.index('aria-label="Select a mission"'),
            active_surface.index('data-mission-launch-objective="primary"'),
        )
        self.assertNotIn('data-agent-live-start="true"', active_surface)
        self.assertNotIn('title="Agent Live start"', active_surface)
        self.assertNotIn('data-mission-route-selector-row="retired"', active_surface)
        self.assertIn('.modal-panel:has([data-mission-command-launcher="true"])', styles)
        self.assertIn('.modal-panel:has([data-mission-command-launcher="true"]) .modal-body', styles)
        self.assertIn("overflow-y: auto", styles)
        self.assertIn("max-height: min(92dvh, calc(100dvh - 24px))", styles)
        self.assertIn('.modal-panel:has([data-mission-command-launcher="true"]) .modal-actions .action-btn.primary', styles)
        self.assertIn("background: #ffffff;", styles)
        self.assertIn("color: #07101f;", styles)
        self.assertIn('data-mission-launch-primary="true"', active_surface)
        self.assertIn("@keyframes neyvia-mission-orbit", styles)
        self.assertIn("@keyframes neyvia-mission-star", styles)

    def test_mobile_conversation_picker_exists_for_narrow_viewports(self) -> None:
        reference = REFERENCE_SHELL.read_text(encoding="utf-8")
        panels = PRODUCT_MODE_PANELS.read_text(encoding="utf-8")
        product_styles = PRODUCT_MODE_read_fluxio_styles()

        self.assertIn("NeyviaMobileConversationPicker", reference)
        self.assertIn('data-mobile-conversation-picker-trigger="true"', panels)
        self.assertIn('data-mobile-conversation-picker="true"', panels)
        self.assertIn('layout="sheet"', panels)
        self.assertIn(".neyvia-mobile-conversation-trigger", product_styles)
        self.assertIn(".neyvia-conversation-sidebar:not(.is-sheet) { display: none; }", product_styles)
        self.assertIn(".neyvia-conversation-picker", product_styles)

    def test_agent_launcher_keeps_the_selected_workspace(self) -> None:
        source = SHELL.read_text(encoding="utf-8")

        self.assertIn("const launchRow = launchedFromAgent", source)
        self.assertIn("if (!launchedFromAgent && launchRow?.workspaceId)", source)
        self.assertIn("resolveAgentLaunchWorkspace({", source)
        self.assertIn("selectedWorkspaceId,\n          formWorkspaceId: missionForm.workspaceId,", source)
        self.assertIn("? agentLaunchWorkspace.workspaceId", source)

    def test_live_refresh_does_not_steal_an_explicit_workspace_selection(self) -> None:
        source = SHELL.read_text(encoding="utf-8")

        self.assertIn("must never steal an", source)
        self.assertGreaterEqual(source.count("reconcileWorkspaceSelection({"), 2)
        self.assertGreaterEqual(source.count('preserveMissing: previewMode === "live"'), 2)
        self.assertNotIn("controlMissionPriority(preferredMission) > controlMissionPriority(currentWorkspaceBest)", source)

    def test_tauri_mission_launch_dispatches_asynchronously(self) -> None:
        tauri = TAURI.read_text(encoding="utf-8")

        mission_start = tauri.split("async fn start_control_room_mission_command", 1)[1].split(
            "async fn quickstart_control_room_mission_command",
            1,
        )[0]
        self.assertIn('"--launch-async".to_string()', mission_start)

    def test_desktop_does_not_register_the_website_offline_worker(self) -> None:
        pwa = PWA.read_text(encoding="utf-8")
        tauri = TAURI.read_text(encoding="utf-8")

        self.assertIn("function isTauriDesktop", pwa)
        self.assertIn("removeDesktopServiceWorkers", pwa)
        self.assertIn("Website caching is disabled inside the Neyvia desktop app", pwa)
        self.assertIn("DESKTOP_SERVICE_WORKER_CLEANUP_SCRIPT", tauri)
        self.assertIn("get_webview_window(MAIN_WINDOW_LABEL)", tauri)


if __name__ == "__main__":
    unittest.main()
