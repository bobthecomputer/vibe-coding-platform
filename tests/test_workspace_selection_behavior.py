from __future__ import annotations

import json
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
HELPERS = ROOT / "desktop-ui" / "fluxioHelpers.js"


class WorkspaceSelectionBehaviorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        module_url = json.dumps(HELPERS.as_uri())
        script = f"""
import {{
  reconcileWorkspaceSelection,
  resolveAgentLaunchWorkspace,
  selectedWorkspace,
}} from {module_url};

const workspaces = [
  {{ workspace_id: "ws-selected", name: "Selected", default_runtime: "hermes", user_profile: "builder" }},
  {{ workspace_id: "ws-busy", name: "Busy", default_runtime: "openclaw", user_profile: "advanced" }},
];
const snapshot = {{
  workspaces,
  missions: [
    {{
      mission_id: "mission-busy",
      workspace_id: "ws-busy",
      updated_at: "2026-07-16T12:00:00Z",
      state: {{ status: "running" }},
    }},
  ],
}};

const output = {{
  explicitSelection: selectedWorkspace(snapshot, "ws-selected")?.workspace_id || null,
  missingExplicitSelection: selectedWorkspace(snapshot, "ws-missing")?.workspace_id || null,
  automaticSelection: selectedWorkspace(snapshot, null)?.workspace_id || null,
  refreshKeepsExplicit: reconcileWorkspaceSelection({{
    workspaces,
    currentWorkspaceId: "ws-selected",
    preferredWorkspaceId: "ws-busy",
    preserveMissing: true,
  }}),
  transientEmptyKeepsExplicit: reconcileWorkspaceSelection({{
    workspaces: [],
    currentWorkspaceId: "ws-selected",
    preferredWorkspaceId: "ws-busy",
    preserveMissing: true,
  }}),
  partialRefreshKeepsExplicit: reconcileWorkspaceSelection({{
    workspaces: [workspaces[1]],
    currentWorkspaceId: "ws-selected",
    preferredWorkspaceId: "ws-busy",
    preserveMissing: true,
  }}),
  routeCanOverrideExplicit: reconcileWorkspaceSelection({{
    workspaces,
    currentWorkspaceId: "ws-selected",
    routeWorkspaceId: "ws-busy",
    preferredWorkspaceId: "ws-selected",
    preserveMissing: true,
  }}),
  agentLaunch: resolveAgentLaunchWorkspace({{
    selectedWorkspaceId: "ws-selected",
    formWorkspaceId: "ws-busy",
    workspace: workspaces[1],
    workspaces,
  }}),
  missingAgentLaunch: resolveAgentLaunchWorkspace({{
    selectedWorkspaceId: "ws-missing",
    formWorkspaceId: "ws-busy",
    workspace: workspaces[1],
    workspaces,
  }}),
}};

console.log(JSON.stringify(output));
"""
        completed = subprocess.run(
            ["node", "--input-type=module", "--eval", script],
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
        )
        if completed.returncode != 0:
            raise AssertionError(completed.stderr or completed.stdout)
        cls.result = json.loads(completed.stdout)

    def test_live_refresh_preserves_explicit_selection(self) -> None:
        self.assertEqual(self.result["explicitSelection"], "ws-selected")
        self.assertIsNone(self.result["missingExplicitSelection"])
        self.assertEqual(self.result["automaticSelection"], "ws-busy")
        self.assertEqual(self.result["refreshKeepsExplicit"], "ws-selected")
        self.assertEqual(self.result["transientEmptyKeepsExplicit"], "ws-selected")
        self.assertEqual(self.result["partialRefreshKeepsExplicit"], "ws-selected")
        self.assertEqual(self.result["routeCanOverrideExplicit"], "ws-busy")

    def test_agent_launch_uses_exact_selected_workspace(self) -> None:
        self.assertEqual(self.result["agentLaunch"]["workspaceId"], "ws-selected")
        self.assertEqual(self.result["agentLaunch"]["workspace"]["default_runtime"], "hermes")
        self.assertEqual(self.result["agentLaunch"]["workspace"]["user_profile"], "builder")

    def test_agent_launch_fails_closed_when_selected_workspace_is_missing(self) -> None:
        self.assertEqual(self.result["missingAgentLaunch"]["workspaceId"], "ws-missing")
        self.assertIsNone(self.result["missingAgentLaunch"]["workspace"])


if __name__ == "__main__":
    unittest.main()
