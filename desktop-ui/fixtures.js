const now = '2026-04-14T10:30:00Z';

function clone(value) {
  return JSON.parse(JSON.stringify(value));
}

const profiles = {
  defaultProfile: 'builder',
  availableProfiles: ['beginner', 'builder', 'advanced', 'experimental', 'deep_research', 'experiment_lab'],
  details: {
    beginner: {
      description: 'Safer approvals, stronger explanations, and slower autonomy.',
      ui: { motion: 'reduced' },
      parameters: { profileName: 'beginner', autonomyLevel: 'guided', approvalStrictness: 'strict', verificationCadence: 'each_cycle', explanationLevel: 'high', explorationBreadth: 'bounded', autoContinueBehavior: 'pause_on_failure', gitActionPolicy: 'approval_gated', setupAutomationPolicy: 'installer_guided', learningAggressiveness: 'guarded', uiDensity: 'comfortable', visibilityLevel: 'guided' },
    },
    builder: {
      description: 'Balanced profile for autonomous delivery with guided control.',
      ui: { motion: 'standard' },
      parameters: { profileName: 'builder', autonomyLevel: 'balanced', approvalStrictness: 'tiered', verificationCadence: 'each_cycle', explanationLevel: 'medium', explorationBreadth: 'bounded', autoContinueBehavior: 'pause_on_failure', gitActionPolicy: 'approval_gated', setupAutomationPolicy: 'repair_and_verify', learningAggressiveness: 'bounded', uiDensity: 'comfortable', visibilityLevel: 'balanced' },
    },
    advanced: {
      description: 'Concise, higher-autonomy profile for experienced builders.',
      ui: { motion: 'standard' },
      parameters: { profileName: 'advanced', autonomyLevel: 'high', approvalStrictness: 'tiered', verificationCadence: 'continuous_until_blocked', explanationLevel: 'low', explorationBreadth: 'wide', autoContinueBehavior: 'continue_until_blocked', gitActionPolicy: 'approval_gated', setupAutomationPolicy: 'repair_and_verify', learningAggressiveness: 'bounded', uiDensity: 'comfortable', visibilityLevel: 'detailed' },
    },
    experimental: {
      description: 'Broad autonomy, wider experimentation, and faster iteration.',
      ui: { motion: 'standard' },
      parameters: { profileName: 'experimental', autonomyLevel: 'maximum', approvalStrictness: 'hands_free', verificationCadence: 'continuous_until_blocked', explanationLevel: 'low', explorationBreadth: 'wide', autoContinueBehavior: 'continue_until_blocked', gitActionPolicy: 'profile_resolved', setupAutomationPolicy: 'repair_and_verify', learningAggressiveness: 'aggressive', uiDensity: 'comfortable', visibilityLevel: 'expert' },
    },
    deep_research: {
      description: 'Scientific research with source triangulation, competing explanations, and proof-gated synthesis.',
      ui: { motion: 'standard' },
      parameters: { profileName: 'deep_research', autonomyLevel: 'high', approvalStrictness: 'tiered', verificationCadence: 'each_cycle', explanationLevel: 'high', explorationBreadth: 'bounded', autoContinueBehavior: 'pause_on_failure', gitActionPolicy: 'approval_gated', setupAutomationPolicy: 'repair_and_verify', learningAggressiveness: 'bounded', uiDensity: 'comfortable', visibilityLevel: 'detailed', workflowKind: 'deep_research', recommendedReasoningEffort: 'high', modelLanePolicy: 'independent_evidence_lanes', maxModelLanes: 3, evidencePolicy: 'triangulated_sources_and_verifier', storagePolicy: 'artifact_manifest', retainFailedAttempts: true, requireBaseline: false },
    },
    experiment_lab: {
      description: 'Measured model and architecture comparisons with a bounded NVMe/offload matrix.',
      ui: { motion: 'standard' },
      parameters: { profileName: 'experiment_lab', autonomyLevel: 'maximum', approvalStrictness: 'tiered', verificationCadence: 'each_cycle', explanationLevel: 'high', explorationBreadth: 'wide', autoContinueBehavior: 'pause_on_failure', gitActionPolicy: 'approval_gated', setupAutomationPolicy: 'repair_and_verify', learningAggressiveness: 'aggressive', uiDensity: 'comfortable', visibilityLevel: 'expert', workflowKind: 'experiment_lab', recommendedReasoningEffort: 'high', modelLanePolicy: 'bounded_subject_matrix', maxModelLanes: 6, evidencePolicy: 'reproducible_metrics_and_verifier', storagePolicy: 'nvme_offload_measured', retainFailedAttempts: true, requireBaseline: true },
    },
  },
};

const baseSnapshot = {
  workspaceRoot: 'C:/Users/paul/Projects/vibe-coding-platform',
  ui: {
    uiMode: 'agent',
    defaultMode: 'agent',
    availableModes: ['agent', 'builder'],
    layout: 't3_workbench',
    sharedMissionState: true,
  },
  workspaces: [
    {
      workspace_id: 'workspace_primary',
      name: 'Neyvia Workspace',
      root_path: 'C:/Users/paul/Projects/vibe-coding-platform',
      default_runtime: 'hermes',
      workspace_type: 'tauri-python',
      user_profile: 'builder',
      runtimeStatus: { detected: true },
      gitSnapshot: {
        repoDetected: true,
        branch: 'main',
        trackingBranch: 'origin/main',
        dirty: true,
        stagedCount: 2,
        unstagedCount: 1,
        untrackedCount: 0,
        ahead: 1,
        behind: 0,
        remotes: [{ name: 'origin', url: 'git@github.com:paul/vibe-coding-platform.git' }],
        deployTarget: {
          provider: 'github_pages',
          available: true,
          configured: false,
          requiresApproval: true,
          detail: 'GitHub remote detected. Pages can be scaffolded after explicit approval.',
        },
        detail: 'main · dirty · 1 remote(s)',
      },
      gitActions: [
        { actionId: 'inspect_repo_state', label: 'Inspect repository state', command: 'git status --short --branch', commandSurface: 'git.inspect', requiresApproval: false, detail: 'Review branch, changes, and ahead/behind before mutating actions.' },
        { actionId: 'push_branch', label: 'Push current branch', command: 'git push', commandSurface: 'git.push', requiresApproval: true, detail: 'Policy-resolved push action. Approval stays on by default.' },
        { actionId: 'deploy_pages', label: 'Publish deploy target', command: 'git push origin HEAD', commandSurface: 'deploy.pages', requiresApproval: true, detail: 'GitHub remote detected. Pages can be scaffolded after explicit approval.' },
      ],
      workspaceActionHistory: [],
      profileParameters: {
        profileName: 'builder',
        autonomyLevel: 'balanced',
        approvalStrictness: 'tiered',
        verificationCadence: 'each_cycle',
        explanationLevel: 'medium',
        explorationBreadth: 'bounded',
        autoContinueBehavior: 'pause_on_failure',
        gitActionPolicy: 'approval_gated',
        setupAutomationPolicy: 'repair_and_verify',
        learningAggressiveness: 'bounded',
        uiDensity: 'comfortable',
        visibilityLevel: 'balanced',
      },
      skillRecommendations: [
        { label: 'Repo Scan', reason: 'Ground planning in the actual repo.' },
        { label: 'Frontend Proof', reason: 'Track UI regressions and screenshots.' },
      ],
      integrationRecommendations: [
        { label: 'Filesystem MCP', reason: 'Safe workspace inspection.', command: 'npx @modelcontextprotocol/server-filesystem .' },
        { label: 'Playwright MCP', reason: 'Visual proof and smoke tests.', command: 'npx @playwright/mcp@latest' },
      ],
    },
  ],
  missions: [],
  runtimes: [
    {
      runtime_id: 'hermes',
      label: 'Hermes',
      detected: true,
      doctor_summary: 'Ready for long-horizon delegated work.',
      install_hint: '',
      capabilities: [{ label: 'Delegation' }, { label: 'Skills and memory' }],
    },
    {
      runtime_id: 'openclaw',
      label: 'OpenClaw',
      detected: true,
      doctor_summary: 'Ready for delegated execution.',
      install_hint: '',
      capabilities: [{ label: 'Remote approvals' }, { label: 'Skills' }],
    },
  ],
  activity: [
    { kind: 'mission.runtime_cycle', message: 'Hermes control cycle finished with status running.', timestamp: now },
    { kind: 'approval.request', message: 'Delegated runtime requested approval for deploy simulation.', timestamp: now },
  ],
  inbox: [],
  onboarding: {
    tutorial: {
      selectedProfile: 'builder',
      completedSteps: ['detect_environment', 'choose_profile', 'add_workspace'],
      currentStepId: 'launch_mission',
      isComplete: false,
      steps: [
        { step_id: 'detect_environment', title: 'Check local setup', description: 'Verify runtimes and tooling.', status: 'pending', panel: 'Setup' },
        { step_id: 'choose_profile', title: 'Choose a guided profile', description: 'Set safe defaults.', status: 'completed', panel: 'Guidance' },
        { step_id: 'add_workspace', title: 'Add a workspace', description: 'Register a project.', status: 'completed', panel: 'Projects' },
        { step_id: 'launch_mission', title: 'Launch a mission', description: 'Start a real loop.', status: 'pending', panel: 'Missions' },
      ],
    },
    profileChoices: [],
    checks: {
      node: { installed: true, version: 'v24.2.0' },
      python: { installed: true, version: '3.13.2' },
      uv: { installed: true, version: '0.7.20' },
      openclaw: { installed: true, version: '2026.4.14' },
      hermes: { installed: true, version: 'v0.9.0' },
    },
    wsl: { installed: true, details: 'WSL2 detected and ready.' },
    nextActions: ['Launch a first mission to unlock the planner timeline and proof surfaces.', 'Configure Telegram escalation before long unattended runs.', 'Review runtime lanes and connected app bridges in Builder after launch.'],
  },
  guidance: {
    profileChoices: [
      { name: 'beginner', description: 'Safer approvals and richer teaching.', executionScope: 'isolated', approvalMode: 'strict', motion: 'reduced' },
      { name: 'builder', description: 'Balanced autonomy and clarity.', executionScope: 'isolated', approvalMode: 'tiered', motion: 'standard' },
      { name: 'advanced', description: 'Faster autonomy with less guidance.', executionScope: 'isolated', approvalMode: 'tiered', motion: 'standard' },
      { name: 'experimental', description: 'Broader experimentation and autonomy.', executionScope: 'isolated', approvalMode: 'hands_free', motion: 'standard' },
      { name: 'deep_research', description: 'Scientific synthesis with evidence and uncertainty.', executionScope: 'isolated', approvalMode: 'tiered', motion: 'standard' },
      { name: 'experiment_lab', description: 'Bounded multi-model and storage experiments.', executionScope: 'isolated', approvalMode: 'tiered', motion: 'standard' },
    ],
    guidanceCards: [
      { card_id: 'guide_launch', title: 'Run a first mission', body: 'The planner and proof feed become much clearer after one real mission cycle.', kind: 'mission', panel: 'Missions' },
      { card_id: 'guide_phone', title: 'Enable phone escalation', body: 'Configure Telegram before long unattended runs.', kind: 'integration', panel: 'Integrations' },
    ],
    productImprovements: [
      { item_id: 'pi_1', title: 'Improve approval handoff language', reason: 'Operators still hesitate on delegated approvals.', priority: 'high', category: 'ux' },
      { item_id: 'pi_2', title: 'Add screenshot proof lane', reason: 'UI review still lacks a native visual check surface.', priority: 'medium', category: 'proof' },
    ],
  },
  profiles,
  setupHealth: {
    installState: 'missing',
    environmentReady: true,
    installerReady: true,
    firstMissionLaunched: false,
    telegramReady: false,
    missingDependencies: ['First guided mission'],
    dependencies: [
      { dependencyId: 'wsl2', label: 'WSL2', category: 'platform', required: true, installed: true, version: 'WSL2', details: 'WSL2 detected and ready.', repairActions: [], latestAction: {}, stage: 'healthy', blocked: false },
      { dependencyId: 'node', label: 'Node', category: 'runtime', required: true, installed: true, version: 'v24.2.0', details: 'Installed and reachable.', repairActions: [], latestAction: {}, stage: 'healthy', blocked: false },
      { dependencyId: 'python', label: 'Python', category: 'runtime', required: true, installed: true, version: '3.13.2', details: 'Installed and reachable.', repairActions: [], latestAction: {}, stage: 'healthy', blocked: false },
      { dependencyId: 'uv', label: 'uv', category: 'tooling', required: true, installed: true, version: '0.7.20', details: 'Installed and reachable.', repairActions: [], latestAction: {}, stage: 'healthy', blocked: false },
      { dependencyId: 'opencv', label: 'Image tools', category: 'tooling', required: false, installed: true, version: '4.10.0', details: 'Ready for screenshot comparison, visual checks, and image features.', repairActions: [], latestAction: {}, stage: 'healthy', blocked: false },
      { dependencyId: 'openclaw', label: 'OpenClaw', category: 'agent_runtime', required: true, installed: true, version: '2026.4.14', details: 'Installed and verified against the latest npm release.', repairActions: [], latestAction: {}, stage: 'healthy', blocked: false },
      { dependencyId: 'hermes', label: 'Hermes', category: 'agent_runtime', required: true, installed: true, version: 'v0.9.0', details: 'Installed in WSL2 and verified against the latest upstream release.', repairActions: [], latestAction: {}, stage: 'healthy', blocked: false },
      { dependencyId: 'tauri_prereqs', label: 'Tauri prerequisites', category: 'desktop', required: false, installed: true, version: 'stable', details: 'Rust and Cargo are available for Tauri builds.', repairActions: [], latestAction: {}, stage: 'healthy', blocked: false },
      { dependencyId: 'telegram_ready', label: 'Telegram escalation', category: 'readiness', required: false, installed: false, version: '', details: 'Add a Telegram destination so long unattended runs can escalate approvals.', repairActions: [], latestAction: {}, stage: 'missing', blocked: false },
      { dependencyId: 'guided_mission', label: 'First guided mission', category: 'readiness', required: true, installed: false, version: '', details: 'Finish setup by launching one real guided mission from Neyvia.', repairActions: [], latestAction: {}, stage: 'missing', blocked: true },
    ],
    repairActions: [],
    globalActions: [
      {
        actionId: 'verify_setup_health',
        label: 'Verify setup health',
        description: 'Re-check local dependencies, runtimes, and blockers after a repair.',
        commandSurface: 'setup.verify',
      },
    ],
    actionHistory: [],
    actionHistoryByDependency: {},
    blockerExplanations: ['Launch one real guided mission from Neyvia.'],
  },
  skillLibrary: {
    recommendedPacks: [{ label: 'Repo Scan', execution_capable: true }],
    curatedPacks: [{ label: 'Verification Suite', execution_capable: false }],
    userInstalledSkills: [],
    learnedSkills: [{ label: 'Approval Recovery Pattern', execution_capable: false }],
  },
  workflowStudio: {
    recommendedMode: 'agent',
    recipes: [
      { workflowId: 'agent_long_run', label: 'Long-Run Agent Session', description: 'Leave Neyvia to plan, execute, verify, and replan over many hours with approvals and proof kept visible.', status: 'ready', audience: 'all', surface: 'agent_view' },
      { workflowId: 'ui_review_loop', label: 'Live UI Review Loop', description: 'Use HMR, fixtures, proof, and replay-ready states while refining the desktop workbench.', status: 'ready', audience: 'builder', surface: 'builder_view' },
      { workflowId: 'safe_git_push', label: 'Safe Push Or Deploy', description: 'Inspect repo truth first, then offer profile-resolved push and GitHub Pages actions with approvals.', status: 'ready', audience: 'advanced', surface: 'builder_view' },
      { workflowId: 'skill_authoring', label: 'Skill And Workflow Authoring', description: 'Create a new skill or workflow recipe, test it locally, and keep it reviewable inside Neyvia.', status: 'ready', audience: 'builder', surface: 'skill_studio' },
    ],
    learningQueue: [{ title: 'Promote approval recovery pattern', priority: 'medium' }],
  },
  harnessLab: {
    productionHarness: 'fluxio_hybrid',
    shadowCandidates: ['legacy_autonomous_engine'],
    recentRuns: [
      { sessionId: 'session_aa12', harnessId: 'fluxio_hybrid', runtimeId: 'openclaw', autopilotStatus: 'running', pauseReason: '' },
      { sessionId: 'session_bb34', harnessId: 'legacy_autonomous_engine', runtimeId: 'openclaw', autopilotStatus: 'completed', pauseReason: '' },
    ],
    recommendation: 'Neyvia native harness is active; keep shadow comparisons visible.',
  },
  bridgeLab: {
    schemaVersion: 'fluxio.app-capability/v0-draft',
    recommendation: 'OratioViva, Synology Fast Sync, Cloud Drive, and Solantir are visible as supervised app integrations. Solantir is read-only until feed health and DR checks pass.',
    phases: [
      'Phase A: manifest and policy contract',
      'Phase B: active integrations for OratioViva plus storage and cloud bridges',
      'Phase C: Solantir feed, camera, briefing, and DR verification from the NAS fusion workspace',
    ],
    discoveredApps: [
      {
        name: 'Oratio Viva',
        description: 'Speech workflows exposed through a local bridge.',
        bridge: { transport: 'http' },
        permissions: ['task.run', 'context.read', 'action.invoke'],
        tasks: [{ label: 'Render voice preview' }],
      },
      {
        name: 'Synology Fast Sync',
        description: 'Computer-to-NAS project bridge for upload, download, and continuous NAS runtime.',
        bridge: { transport: 'http' },
        permissions: ['task.run', 'context.read', 'approval.callback', 'sync.plan'],
        tasks: [{ label: 'Monitor Fast Sync output' }],
      },
      {
        name: 'Cloud Drive Bridge',
        description: 'Google Drive and mounted cloud-folder bridge for project files.',
        bridge: { transport: 'local_mount_oauth' },
        permissions: ['task.run', 'context.read', 'approval.callback', 'cloud.plan'],
        tasks: [{ label: 'Monitor Cloud Drive bridge' }],
      },
      {
        name: 'Solantir Terminal',
        description: 'Intelligence terminal surfaces exposed through a NAS workspace bridge.',
        bridge: { transport: 'workspace_bridge' },
        permissions: ['task.run', 'context.read', 'approval.request', 'feed.read', 'delivery.receipt'],
        tasks: [{ label: 'Verify intelligence feeds' }, { label: 'Refresh watchlist' }],
      },
    ],
    connectedSessions: [
      {
        session_id: 'bridge_oratio_viva',
        app_id: 'oratio-viva',
        app_name: 'Oratio Viva',
        status: 'connected',
        bridge_health: 'healthy',
        handshake_status: 'connected',
        bridge_transport: 'http',
        active_tasks: [],
        context_preview: [{ summary: '3 voice engines detected in oratio-viva-ui 0.1.0' }],
        latest_task_result: {
          label: 'Render voice preview',
          resultSummary: 'Queued and completed a local preview bridge task for the dia2 voice engine.',
        },
        granted_capabilities: [
          { capability_key: 'task.run', status: 'granted' },
          { capability_key: 'context.read', status: 'granted' },
        ],
        notes: ['Bridge session is live and available for follow-on orchestration.'],
        last_seen_at: now,
      },
      {
        session_id: 'bridge_synology_fast_sync',
        app_id: 'synology-fast-sync',
        app_name: 'Synology Fast Sync',
        status: 'available',
        bridge_health: 'offline',
        handshake_status: 'endpoint_offline',
        bridge_transport: 'http',
        bridge_endpoint: 'http://127.0.0.1:8765',
        active_tasks: [],
        context_preview: [{
          summary: 'Cowork Fast Sync backend is installed but the local web bridge is offline.',
          items: [
            'Mode: tailscale',
            'Host: 100.125.54.118',
            'Control: ssh:22',
            'Computer: C:/Users/paul/Projects',
            'NAS: Y:/projects',
          ],
        }],
        latest_task_result: {
          label: 'Monitor Fast Sync output',
          resultSummary: 'Fast Sync job is offline.',
          payload: {
            sourceRoot: 'C:/Users/paul/Projects',
            targetRoot: 'Y:/projects',
            selectedMode: 'tailscale',
            selectedHost: '100.125.54.118',
            publicEndpoint: 'https://100.125.54.118/fast-sync',
            preferredTransport: 'https',
            httpsReady: true,
            controlProtocol: 'ssh',
            controlPort: 22,
            requestedSshPort: 22,
            observedSshPort: 24,
            sshPortStatus: 'verified TCP reachability on SSH/SFTP port 22',
            sshUser: 'Codex2',
            remoteProjectRoot: '/volume1/Saclay/projects',
            safeDirections: ['upload', 'download'],
            requiresApprovalForWrite: true,
            bridgePlan: {
              writePolicy: 'preview_then_approve',
              conflictPolicy: 'keep_newer_and_log',
            },
          },
        },
        notes: ['NAS file bridge is registered and waits for the Fast Sync HTTP surface.'],
        last_seen_at: now,
        ui_hints: { bridgeRole: 'nas_storage', mobileSurface: true },
      },
      {
        session_id: 'bridge_cloud_drive_sync',
        app_id: 'cloud-drive-sync',
        app_name: 'Cloud Drive Bridge',
        status: 'available',
        bridge_health: 'configure',
        handshake_status: 'configuration_pending',
        bridge_transport: 'local_mount_oauth',
        bridge_endpoint: 'local://cloud-drive',
        active_tasks: [],
        context_preview: [{
          summary: 'Cloud Drive bridge is waiting for Google login or a mounted cloud folder.',
          items: ['Provider: google-drive', 'Computer: C:/Users/paul/Projects', 'Google login: not configured'],
        }],
        latest_task_result: {
          label: 'Monitor Cloud Drive bridge',
          resultSummary: 'Cloud Drive bridge is waiting for Google login or a mounted cloud folder.',
          payload: {
            sourceRoot: 'C:/Users/paul/Projects',
            targetRoot: '',
            selectedMode: 'configure',
            selectedHost: 'google-drive',
            safeDirections: [],
            requiresApprovalForWrite: true,
            mountedRoots: [],
            googleLoginReady: false,
            cloudProviders: ['google-drive', 'onedrive', 'dropbox', 'local-mounted-drive'],
            bridgePlan: {
              writePolicy: 'preview_then_approve',
              conflictPolicy: 'keep_newer_and_log',
              loginUrl: 'https://drive.google.com/drive/my-drive',
              desktopClientUrl: 'https://www.google.com/drive/download/',
            },
          },
        },
        notes: ['Google OAuth and mounted cloud folders stay local to the machine.'],
        last_seen_at: now,
        ui_hints: { bridgeRole: 'cloud_storage', mobileSurface: true },
      },
      {
        session_id: 'bridge_solantir_terminal',
        app_id: 'solantir-terminal',
        app_name: 'Solantir Terminal',
        status: 'available',
        bridge_health: 'workspace_ready',
        handshake_status: 'workspace_registered',
        bridge_transport: 'workspace_bridge',
        bridge_endpoint: 'local://solantir-terminal',
        app_root: 'Y:/projects/solantir-mindtower-fusion/Solantir',
        active_tasks: [],
        context_preview: [
          {
            label: 'Runtime Readiness',
            summary: 'solantir-terminal-app 2.5.6 is available from the NAS fusion workspace.',
            items: [
              'Workspace: Y:/projects/solantir-mindtower-fusion/Solantir',
              'Contracts: ready',
              'Scripts: typecheck, test:data, test:sidecar, build',
            ],
          },
          {
            label: 'Intelligence Feeds',
            summary: 'RSS, live news, camera, briefing, and generated service domains are ready for supervised checks.',
            items: ['RSS service with cache and cooldown', 'Live news and webcam panels', 'Briefing studio schedules', 'Delivery receipt command'],
          },
        ],
        latest_task_result: {
          label: 'Verify intelligence feeds',
          status: 'ready',
          resultSummary: 'Solantir NAS fusion workspace is ready for RSS, camera, briefing, route, and DR verification.',
          payload: {
            workspaceRoot: 'Y:/projects/solantir-mindtower-fusion/Solantir',
            terminalRoot: 'Y:/projects/solantir-mindtower-fusion/Solantir/apps/terminal',
            verificationCommands: ['npm run typecheck', 'npm run test:data', 'npm run test:sidecar', 'npm run build'],
            deliveryReceipt: { enabled: true, command: 'record_delivery_receipt_command' },
            livePreviewProof: {
              status: 'passed',
              ready: true,
              fresh: true,
              checkedAt: now,
              summary: '7/7 Solantir preview checks passed.',
              proofPath: '.agent_control/solantir_preview_proofs/latest.json',
            },
            verificationProof: {
              status: 'verified',
              checks: [
                { label: 'RSS proxy', ready: true, detail: '/api/rss-proxy is available in Vite dev and preview.' },
                { label: 'Feed/camera contracts', ready: true, detail: 'Contract tests cover RSS config plus live-news and webcam embeds.' },
                { label: 'Live preview receipt', ready: true, detail: '7/7 Solantir preview checks passed.' },
              ],
            },
            routeDefaults: [
              { role: 'planner', runtimeId: 'hermes', provider: 'openai-codex', model: 'gpt-5.6-sol', effort: 'xhigh' },
              { role: 'executor', runtimeId: 'opencode', provider: 'openrouter', model: 'glm-5.2', effort: 'high' },
              { role: 'verifier', runtimeId: 'hermes', provider: 'openai-codex', model: 'gpt-5.6-sol', effort: 'high' },
            ],
          },
        },
        granted_capabilities: [
          { capability_key: 'task.run', status: 'granted' },
          { capability_key: 'context.read', status: 'granted' },
          { capability_key: 'approval.request', status: 'review' },
          { capability_key: 'feed.read', status: 'review' },
          { capability_key: 'delivery.receipt', status: 'review' },
        ],
        action_hooks: [
          { hook_id: 'verify-feeds', label: 'Verify feeds', mutability: 'read', risk_level: 'low', requires_approval: false },
          { hook_id: 'ack-alert', label: 'Acknowledge alert', mutability: 'write', risk_level: 'medium', requires_approval: true },
        ],
        approval_callback: {
          available: true,
          channel: 'terminal_workbench',
          detail: 'Watchlist and alert actions require approval; feed and DR checks are read-only.',
        },
        ui_hints: {
          bridgeRole: 'intelligence_terminal',
          runtimeManager: 'solantir-feed-and-briefing-manager',
          verificationLoop: true,
        },
        notes: ['Solantir is registered from the newest NAS fusion workspace.'],
        last_seen_at: now,
      },
    ],
  },
};

baseSnapshot.storageBridge = {
  available: true,
  connected: false,
  sessionCount: 2,
  primaryAppId: 'synology-fast-sync',
  primaryAppName: 'Synology Fast Sync',
  health: 'offline',
  endpoint: 'http://127.0.0.1:8765',
  publicEndpoint: 'https://100.125.54.118/fast-sync',
  preferredTransport: 'https',
  httpsReady: true,
  sourceRoot: 'C:/Users/paul/Projects',
  targetRoot: 'Y:/projects',
  selectedMode: 'tailscale',
  selectedHost: '100.125.54.118',
  controlProtocol: 'ssh',
  controlPort: 22,
  requestedSshPort: 22,
  observedSshPort: 24,
  sshPortStatus: 'verified TCP reachability on SSH/SFTP port 22',
  sshUser: 'Codex2',
  remoteProjectRoot: '/volume1/Saclay/projects',
  activeDirection: '',
  safeDirections: ['upload', 'download'],
  requiresApprovalForWrite: true,
  activationRequired: false,
  activationProject: 'Core',
  activationHint: '',
  activationCommand: 'C:/Users/paul/Projects/Cowork/map-synology-fast-path.cmd',
  writePolicy: 'preview_then_approve',
  conflictPolicy: 'keep_newer_and_log',
  summary: 'Fast Sync job is offline.',
  nas: {
    available: true,
    connected: false,
    sessionCount: 1,
    appId: 'synology-fast-sync',
    appName: 'Synology Fast Sync',
    health: 'offline',
    endpoint: 'http://127.0.0.1:8765',
    publicEndpoint: 'https://100.125.54.118/fast-sync',
    preferredTransport: 'https',
    httpsReady: true,
    sourceRoot: 'C:/Users/paul/Projects',
    targetRoot: 'Y:/projects',
    selectedMode: 'tailscale',
    selectedHost: '100.125.54.118',
    controlProtocol: 'ssh',
    controlPort: 22,
    requestedSshPort: 22,
    observedSshPort: 24,
    sshPortStatus: 'verified TCP reachability on SSH/SFTP port 22',
    sshUser: 'Codex2',
    remoteProjectRoot: '/volume1/Saclay/projects',
    safeDirections: ['upload', 'download'],
    activationRequired: false,
    activationProject: 'Core',
    activationHint: '',
    activationCommand: 'C:/Users/paul/Projects/Cowork/map-synology-fast-path.cmd',
    summary: 'Fast Sync job is offline.',
  },
  cloud: {
    available: true,
    connected: false,
    sessionCount: 1,
    appId: 'cloud-drive-sync',
    appName: 'Cloud Drive Bridge',
    health: 'configure',
    endpoint: 'local://cloud-drive',
    sourceRoot: 'C:/Users/paul/Projects',
    targetRoot: '',
    selectedMode: 'configure',
    selectedHost: 'google-drive',
    safeDirections: [],
    mountedRoots: [],
    googleLoginReady: false,
    providers: ['google-drive', 'onedrive', 'dropbox', 'local-mounted-drive'],
    loginUrl: 'https://drive.google.com/drive/my-drive',
    desktopClientUrl: 'https://www.google.com/drive/download/',
    writePolicy: 'preview_then_approve',
    conflictPolicy: 'keep_newer_and_log',
    summary: 'Cloud Drive bridge is waiting for Google login or a mounted cloud folder.',
  },
};

baseSnapshot.workspaces[0].serviceManagement = [
  {
    serviceId: 'wsl2',
    label: 'WSL2',
    serviceCategory: 'runtime_substrate',
    installSource: 'windows_feature',
    currentHealthStatus: 'healthy',
    lastVerificationResult: 'passed',
    lastRepairAction: {},
    managementMode: 'fluxio_managed',
    version: 'WSL2',
    details: 'WSL2 detected and ready.',
  },
  {
    serviceId: 'openclaw',
    label: 'OpenClaw',
    serviceCategory: 'runtime',
    installSource: 'npm',
    currentHealthStatus: 'healthy',
    lastVerificationResult: 'passed',
    lastRepairAction: {},
    managementMode: 'fluxio_managed',
    version: '2026.4.14',
    details: 'Installed and aligned with the latest npm release.',
  },
  {
    serviceId: 'opencv',
    label: 'Image tools',
    serviceCategory: 'tooling',
    installSource: 'pip',
    currentHealthStatus: 'healthy',
    lastVerificationResult: 'passed',
    lastRepairAction: {},
    managementMode: 'fluxio_managed',
    version: '4.10.0',
    details: 'Ready for screenshot comparison, visual checks, and image features.',
  },
  {
    serviceId: 'hermes',
    label: 'Hermes',
    serviceCategory: 'runtime',
    installSource: 'wsl_script',
    currentHealthStatus: 'healthy',
    lastVerificationResult: 'passed',
    lastRepairAction: {},
    managementMode: 'fluxio_managed',
    version: 'v0.9.0',
    details: 'Installed in WSL2 and aligned with the latest upstream release.',
  },
  {
    serviceId: 'filesystem_mcp',
    label: 'Filesystem MCP',
    serviceCategory: 'mcp_tool_server',
    installSource: 'npx @modelcontextprotocol/server-filesystem .',
    currentHealthStatus: 'recommended',
    lastVerificationResult: 'not_run',
    lastRepairAction: {},
    managementMode: 'fluxio_managed',
    version: '',
    details: 'Safe workspace inspection.',
  },
  {
    serviceId: 'synology-fast-sync',
    label: 'Synology Fast Sync',
    serviceCategory: 'connected_app_bridge',
    serviceRole: 'nas_storage',
    installSource: 'http',
    currentHealthStatus: 'offline',
    lastVerificationResult: 'available',
    lastRepairAction: {},
    managementMode: 'externally_managed',
    version: '',
    details: 'Computer/NAS bridge is configured for ssh:22 and approval-gated transfers.',
    sourceRoot: 'C:/Users/paul/Projects',
    targetRoot: 'Y:/projects',
    bridgeEndpoint: 'http://127.0.0.1:8765',
    serviceActions: [
      { actionId: 'verify-nas-ssh', label: 'Verify NAS SSH', commandSurface: 'bridge.verify', requiresApproval: false },
      { actionId: 'monitor-fast-sync', label: 'Monitor bridge', commandSurface: 'bridge.status', requiresApproval: false },
      { actionId: 'start-sync-selection', label: 'Queue transfer', commandSurface: 'bridge.sync', requiresApproval: true },
    ],
  },
  {
    serviceId: 'cloud-drive-sync',
    label: 'Cloud Drive Bridge',
    serviceCategory: 'connected_app_bridge',
    serviceRole: 'cloud_storage',
    installSource: 'local_mount_oauth',
    currentHealthStatus: 'configure',
    lastVerificationResult: 'configuration_pending',
    lastRepairAction: {},
    managementMode: 'externally_managed',
    version: '',
    details: 'Google Drive or another mounted folder can become a second project route.',
    sourceRoot: 'C:/Users/paul/Projects',
    targetRoot: '',
    bridgeEndpoint: 'local://cloud-drive',
    serviceActions: [
      { actionId: 'monitor-cloud-drive', label: 'Monitor bridge', commandSurface: 'bridge.status', requiresApproval: false },
      { actionId: 'queue-cloud-drive-transfer', label: 'Queue transfer', commandSurface: 'bridge.sync', requiresApproval: true },
    ],
  },
];
baseSnapshot.workspaces[0].serviceManagementSummary = {
  totalItems: 8,
  healthyCount: 5,
  needsAttentionCount: 3,
  runtimeCount: 2,
  toolServerCount: 2,
  bridgeCount: 3,
};
baseSnapshot.setupHealth.serviceManagement = [
  {
    serviceId: 'wsl2',
    label: 'WSL2',
    serviceCategory: 'runtime_substrate',
    installSource: 'windows_feature',
    currentHealthStatus: 'healthy',
    lastVerificationResult: 'passed',
    lastRepairAction: {},
    managementMode: 'fluxio_managed',
    version: 'WSL2',
    details: 'WSL2 detected and ready.',
    required: true,
  },
  {
    serviceId: 'uv',
    label: 'uv',
    serviceCategory: 'tooling',
    installSource: 'winget',
    currentHealthStatus: 'healthy',
    lastVerificationResult: 'passed',
    lastRepairAction: {},
    managementMode: 'fluxio_managed',
    version: '0.7.20',
    details: 'Installed and reachable.',
    required: true,
  },
  {
    serviceId: 'openclaw',
    label: 'OpenClaw',
    serviceCategory: 'runtime',
    installSource: 'npm',
    currentHealthStatus: 'healthy',
    lastVerificationResult: 'passed',
    lastRepairAction: {},
    managementMode: 'fluxio_managed',
    version: '2026.4.14',
    details: 'Installed and aligned with the latest npm release.',
    required: true,
  },
  {
    serviceId: 'opencv',
    label: 'Image tools',
    serviceCategory: 'tooling',
    installSource: 'pip',
    currentHealthStatus: 'healthy',
    lastVerificationResult: 'passed',
    lastRepairAction: {},
    managementMode: 'fluxio_managed',
    version: '4.10.0',
    details: 'Ready for screenshot comparison, visual checks, and image features.',
    required: false,
  },
  {
    serviceId: 'hermes',
    label: 'Hermes',
    serviceCategory: 'runtime',
    installSource: 'wsl_script',
    currentHealthStatus: 'healthy',
    lastVerificationResult: 'passed',
    lastRepairAction: {},
    managementMode: 'fluxio_managed',
    version: 'v0.9.0',
    details: 'Installed in WSL2 and aligned with the latest upstream release.',
    required: true,
  },
  {
    serviceId: 'telegram_ready',
    label: 'Telegram escalation',
    serviceCategory: 'connected_app_bridge',
    installSource: 'telegram_destination',
    currentHealthStatus: 'missing',
    lastVerificationResult: 'blocked',
    lastRepairAction: {},
    managementMode: 'fluxio_managed',
    version: '',
    details: 'Add a Telegram destination so long unattended runs can escalate approvals.',
    required: false,
  },
];
baseSnapshot.setupHealth.serviceManagementSummary = {
  totalItems: 5,
  healthyCount: 4,
  needsAttentionCount: 1,
  fluxioManagedCount: 5,
  externalCount: 0,
};
baseSnapshot.skillLibrary.managementSummary = {
  totalSkills: 4,
  needsTestCount: 2,
  reviewedReusableCount: 1,
  learnedCount: 1,
  disabledCount: 0,
};
baseSnapshot.skillLibrary.recommendedPacks = [
  {
    label: 'Repo Scan',
    execution_capable: true,
    originType: 'curated',
    editableStatus: 'available',
    testStatus: 'recommended',
    promotionState: 'recommended',
    lastUsedAt: null,
    lastHelpedAt: null,
  },
];
baseSnapshot.skillLibrary.curatedPacks = [
  {
    label: 'Verification Suite',
    execution_capable: false,
    originType: 'curated',
    editableStatus: 'active',
    testStatus: 'reviewed',
    promotionState: 'reviewed',
    lastUsedAt: '2026-04-01T12:00:00Z',
    lastHelpedAt: '2026-04-01T12:00:00Z',
    description: 'Reusable verification defaults for Python and frontend missions.',
  },
];
baseSnapshot.skillLibrary.userInstalledSkills = [
  {
    label: 'Local Builder Notes',
    executionCapable: true,
    originType: 'user_authored',
    editableStatus: 'active',
    testStatus: 'sample_ready',
    promotionState: 'reviewed',
    lastUsedAt: '2026-04-02T18:00:00Z',
    lastHelpedAt: '2026-04-02T18:00:00Z',
    description: 'A locally authored builder helper under review inside Skill Studio.',
  },
];
baseSnapshot.skillLibrary.learnedSkills = [
  {
    label: 'Approval Recovery Pattern',
    execution_capable: false,
    originType: 'learned',
    editableStatus: 'active',
    testStatus: 'untested',
    promotionState: 'learning',
    lastUsedAt: '2026-04-02T21:15:00Z',
    lastHelpedAt: '2026-04-02T21:15:00Z',
    description: 'Promote approval recovery into a reusable reviewed skill after a successful test run.',
  },
];
baseSnapshot.workflowStudio.managementSummary = {
  recipeCount: 4,
  reviewedCount: 4,
  blockedCount: 0,
};
baseSnapshot.workflowStudio.recipes = baseSnapshot.workflowStudio.recipes.map(item => ({
  ...item,
  reviewStatus: 'reviewed',
  runtimeChoice: item.workflowId === 'agent_long_run' ? 'openclaw_or_hermes' : 'openclaw',
  skillIds: item.workflowId === 'skill_authoring' ? ['Local Builder Notes', 'Approval Recovery Pattern'] : ['Repo Scan'],
  serviceIds: item.workflowId === 'skill_authoring' ? ['uv', 'hermes'] : ['wsl2', 'filesystem_mcp'],
  verificationDefaults: ['python -m pytest tests -q', 'npm run frontend:build'],
}));

const liveReviewFixture = (() => {
  const snapshot = clone(baseSnapshot);
  snapshot.missions = [
    {
      mission_id: 'mission_skill_studio',
      workspace_id: 'workspace_primary',
      runtime_id: 'hermes',
      selected_profile: 'builder',
      title: 'Stabilize skill studio management',
      objective: 'Make installed, reusable, and needs-test skill lanes easier to supervise and improve.',
      run_budget: { mode: 'Autopilot' },
      state: {
        status: 'running',
        current_cycle_phase: 'execute',
        cycle_count: 3,
        last_verification_result: 'passed',
        remaining_steps: ['Review weak skills', 'Route fixes into skill studio'],
        verification_failures: [],
        active_step_id: 'skill_audit',
        last_plan_summary: 'Hermes is indexing skills, identifying weak packs, and preparing quality actions.',
      },
      proof: {
        summary: 'Installed skills and learned packs are now being compared against execution readiness.',
        pending_approvals: [],
        failed_checks: [],
      },
      missionLoop: {
        continuityState: 'running',
        continuityDetail: 'Skill studio audit is still in progress.',
        timeBudget: {
          budgetHours: 6,
          elapsedSeconds: 9420,
          remainingSeconds: 12180,
          status: 'running',
          runUntilBehavior: 'pause_on_failure',
        },
      },
      execution_scope: {
        strategy: 'workspace_root',
        execution_root: 'C:/Users/paul/Projects/vibe-coding-platform/web',
      },
      plan_revisions: [
        {
          revision_id: 'rev_skill_1',
          trigger: 'skill_audit',
          summary: 'Inspect installed skills, sort by quality, and queue improvements.',
          created_at: now,
          steps: [
            { title: 'Index reusable skills', status: 'completed' },
            { title: 'Review low-confidence skills', status: 'in_progress' },
            { title: 'Open skill studio with filtered queue', status: 'pending' },
          ],
        },
      ],
      action_history: [
        {
          action_id: 'action_skill_1',
          executed_at: now,
          proposal: {
            kind: 'runtime_delegate',
            title: 'Delegate skill coverage audit to Hermes',
            sourceKind: 'delegated',
          },
          gate: { status: 'not_required' },
          result: {
            result_summary: 'Hermes is indexing installed skills and identifying packs that still need tests.',
            sourceKind: 'delegated',
          },
        },
      ],
      delegated_runtime_sessions: [
        {
          delegated_id: 'delegated_skill_studio',
          runtime_id: 'hermes',
          status: 'running',
          last_event: 'Indexing installed skills and test coverage.',
          detail: 'Hermes is auditing the skill library and prioritizing weak packs.',
          heartbeat_status: 'healthy',
          heartbeat_age_seconds: 12,
          execution_target: 'workspace_root',
          execution_root: 'C:/Users/paul/Projects/vibe-coding-platform/web',
          execution_target_detail: 'Workspace-root review lane for skill packages and management metadata.',
          updated_at: now,
          pending_approval: {},
          approval_history: [],
          latest_events: [
            { event_id: 'evt_skill_1', kind: 'runtime.output', message: 'Indexing installed skills and test coverage.', status: 'running' },
          ],
        },
      ],
    },
    {
      mission_id: 'mission_bridge_context',
      workspace_id: 'workspace_primary',
      runtime_id: 'hermes',
      selected_profile: 'builder',
      title: 'Map bridge context and app follow-up surfaces',
      objective: 'Compare bridge sessions, context previews, and callback readiness without blocking the main UI mission.',
      run_budget: { mode: 'Autopilot' },
      state: {
        status: 'queued',
        current_cycle_phase: 'plan',
        cycle_count: 1,
        last_verification_result: 'pending',
        remaining_steps: ['Wait for the main UI review mission to clear workspace contention', 'Inspect bridge context rows'],
        verification_failures: [],
        active_step_id: 'bridge_queue',
        last_plan_summary: 'This thread is queued behind the main workbench mission and is waiting for workspace access.',
      },
      proof: {
        summary: 'Bridge context inspection is staged and ready once the current workspace lock clears.',
        pending_approvals: [],
        failed_checks: [],
      },
      missionLoop: {
        continuityState: 'resume_available',
        continuityDetail: 'Queued behind the active review mission.',
        timeBudget: {
          budgetHours: 3,
          elapsedSeconds: 900,
          remainingSeconds: 9900,
          status: 'queued',
          runUntilBehavior: 'pause_on_failure',
        },
      },
      execution_scope: {
        strategy: 'workspace_root',
        execution_root: 'C:/Users/paul/Projects/vibe-coding-platform/desktop-ui',
      },
      plan_revisions: [
        {
          revision_id: 'rev_bridge_1',
          trigger: 'workspace_collision',
          summary: 'Queue this bridge-context review until the active UI mission releases the workspace.',
          created_at: now,
          steps: [
            { title: 'Queue behind current workspace lock', status: 'in_progress' },
            { title: 'Inspect bridge session summaries', status: 'pending' },
          ],
        },
      ],
      action_history: [],
      delegated_runtime_sessions: [],
    },
    {
      mission_id: 'mission_live_review',
      workspace_id: 'workspace_primary',
      runtime_id: 'hermes',
      selected_profile: 'builder',
      title: 'Redesign delegated approval workbench',
      objective: 'Tighten the mission control UI, add fixture preview mode, and keep delegated approvals obvious.',
      run_budget: { mode: 'Autopilot' },
      state: {
        status: 'needs_approval',
        current_cycle_phase: 'execute',
        cycle_count: 2,
        last_verification_result: 'pending',
        last_replan_reason: 'delegated_approval',
        remaining_steps: ['Review new approval surface', 'Patch delegated-lane stack', 'Run fixture-backed UI check'],
        verification_failures: [],
        active_step_id: 'step_review',
        pending_mutating_actions: 1,
        execution_scope: { execution_root: 'C:/Users/paul/Projects/vibe-coding-platform' },
        planner_loop_status: 'paused',
        last_plan_summary: 'Planner paused after a delegated lane asked for approval on a high-risk action.',
      },
      proof: {
        summary: 'Approve delegated deploy simulation before Neyvia continues.',
        pending_approvals: ['Approve delegated deploy simulation?'],
        failed_checks: [],
      },
      missionLoop: {
        currentCyclePhase: 'execute',
        cycleCount: 2,
        lastVerificationResult: 'pending',
        lastVerificationSummary: 'Verification is still pending.',
        lastReplanReason: 'delegated_approval',
        lastReplanTrigger: 'delegated_approval',
        improvementQueue: [{ title: 'Split planner panel into approval rail and execution rail', priority: 'high' }],
        resumeReady: true,
        continuityState: 'approval_waiting',
        continuityDetail: 'Approve delegated deploy simulation?',
        currentRuntimeLane: 'openclaw delegated approval lane',
        timeBudget: {
          budgetHours: 12,
          elapsedSeconds: 18720,
          remainingSeconds: 24480,
          status: 'approval_waiting',
          runUntilBehavior: 'pause_on_failure',
          lastPauseReason: 'Approve delegated deploy simulation?',
        },
      },
      changed_files: ['desktop-ui/FluxioDesktop.jsx', 'desktop-ui/styles.css', 'tests/test_desktop_ui_contract.py'],
      proof_artifacts: ['Approval screenshot pending', 'Mission diff review queued', 'Desktop verification pass required'],
      execution_scope: { strategy: 'git_worktree', execution_root: 'C:/Users/paul/Projects/.fluxio-worktrees-vibe/live-review' },
      execution_policy: { approval_mode: 'tiered' },
      plan_revisions: [
        {
          revision_id: 'rev_live_2',
          trigger: 'delegated_approval',
          summary: 'Planner paused to request approval for a delegated deploy simulation.',
          created_at: now,
          steps: [
            { title: 'Review current delegated lane output', status: 'completed' },
            { title: 'Approve delegated deploy simulation', status: 'in_progress' },
            { title: 'Continue UI refinement after approval', status: 'pending' },
          ],
        },
      ],
      route_configs: [
        { role: 'planner', provider: 'openai', model: 'gpt-5.6-sol', budget_class: 'premium', explanation: 'Better planning quality.' },
        { role: 'executor', provider: 'openai', model: 'gpt-5.6-luna', budget_class: 'efficient', explanation: 'Cheaper execution.' },
      ],
      effectiveRouteContract: {
        roles: [
          { role: 'planner', provider: 'openai', model: 'gpt-5.6-sol', budgetClass: 'premium', effort: 'high', source: 'workspace_override', reason: 'Keep approval planning explicit.' },
          { role: 'executor', provider: 'openai', model: 'gpt-5.6-luna', budgetClass: 'efficient', effort: 'medium', source: 'workspace_override', reason: 'Execution stays cheaper during UI iteration.' },
          { role: 'verifier', provider: 'openai', model: 'gpt-5.6-sol', budgetClass: 'premium', effort: 'high', source: 'profile_default', reason: 'Verification still uses the stronger route.' },
        ],
      },
      action_history: [
        {
          action_id: 'action_live_1',
          executed_at: now,
          proposal: {
            kind: 'runtime_delegate',
            title: 'Delegate deploy simulation to OpenClaw',
            policy_decision: 'auto_run',
            target_scope: 'worktree',
            sourceKind: 'delegated',
          },
          gate: { status: 'not_required' },
          result: { result_summary: 'Delegated runtime lane launched under Neyvia supervision.', sourceKind: 'delegated' },
        },
        {
          action_id: 'action_live_2',
          executed_at: now,
          proposal: {
            kind: 'file_patch',
            title: 'Patch mission review surface',
            policy_decision: 'requires_approval',
            target_scope: 'worktree',
            sourceKind: 'local',
          },
          gate: { status: 'pending' },
          result: { result_summary: 'Waiting for operator approval.', sourceKind: 'local' },
        },
      ],
      delegated_runtime_sessions: [
        {
          delegated_id: 'delegated_live_review',
          runtime_id: 'hermes',
          status: 'waiting_for_approval',
          last_event: 'Approve delegated deploy simulation?',
          detail: 'Delegated runtime is waiting for approval.',
          heartbeat_status: 'healthy',
          heartbeat_age_seconds: 18,
          execution_target: 'isolated_worktree',
          execution_root: 'C:/Users/paul/Projects/.fluxio-worktrees-vibe/live-review',
          execution_target_detail: 'Isolated worktree review lane for desktop UI changes.',
          updated_at: now,
          pending_approval: { prompt: 'Approve delegated deploy simulation?' },
          approval_history: [],
          latest_events: [
            { event_id: 'evt_live_review_1', kind: 'runtime.phase', message: 'Deploy simulation reached approval gate.', status: 'running' },
            { event_id: 'evt_live_review_2', kind: 'approval.request', message: 'Approve delegated deploy simulation?', status: 'waiting' },
          ],
        },
      ],
      improvement_queue: [
        { title: 'Split planner panel into approval rail and execution rail', reason: 'The current planner stack is too dense.', priority: 'high' },
      ],
      derived_tasks: [
        { title: 'Add fixture-backed review mode', reason: 'UI work needs fast scenario switching.', status: 'pending' },
      ],
    },
  ];
  snapshot.runtimeCompartments = {
    items: [
      {
        id: 'mission-chat-mission_live_review',
        sessionId: 'mission-chat-mission_live_review',
        missionId: 'mission_live_review',
        runtime: 'hermes',
        state: 'waiting_for_approval',
        updatedAt: now,
        route: { provider: 'openai-codex', model_id: 'gpt-5.6-sol', effort: 'high' },
        messages: [
          { role: 'assistant', text: 'The interface patch is ready for proof review.', at: now },
        ],
        turnReceipt: {
          schema: 'fluxio.turn_receipt.v1',
          command: 'Review the live mission supervision interface.',
          runtime: 'hermes',
          provider: 'openai-codex',
          model: 'gpt-5.6-sol',
          effort: 'high',
          status: 'needs_approval',
          changedFiles: [
            { path: 'src/grant_agent/mission_control.py', additions: 28, deletions: 7, verification: 'passed' },
            { path: 'tests/test_desktop_ui_contract.py', additions: 19, deletions: 0, proof: 'contract-test' },
            { path: 'web/src/fluxio/FluxioReferenceShell.jsx', additions: 74, deletions: 12 },
          ],
          proofArtifacts: [
            { kind: 'test', label: 'test_desktop_ui_contract.py contract-test', path: 'tests/test_desktop_ui_contract.py' },
          ],
        },
      },
    ],
  };
  snapshot.inbox = [
    {
      missionId: 'mission_live_review',
      channel: 'telegram',
      destination: '123456789',
      ready: true,
      pendingCount: 1,
      previewMessage: 'Approve delegated deploy simulation before Neyvia continues.',
    },
  ];
  snapshot.activity = [
    { kind: 'mission.queued', mission_id: 'mission_bridge_context', message: 'Bridge context thread queued behind the active UI mission.', timestamp: now, metadata: { queuePosition: 2, blockingMissionId: 'mission_live_review' } },
    { kind: 'runtime.output', mission_id: 'mission_skill_studio', message: 'Hermes indexed installed skills and flagged two packs for follow-up.', timestamp: now, metadata: { runtimeId: 'hermes' } },
    ...snapshot.activity,
  ];
  return {
    name: 'Live Review',
    description: 'Shows the delegated approval state while refining the operator workbench.',
    snapshot,
  };
})();

const emptyStartFixture = (() => {
  const snapshot = clone(baseSnapshot);
  snapshot.workspaces = [];
  snapshot.missions = [];
  snapshot.activity = [];
  snapshot.inbox = [];
  snapshot.guidance.guidanceCards = [
    { card_id: 'guide_add_workspace', title: 'Add your first workspace', body: 'Register a project to unlock missions and recommendations.', kind: 'setup', panel: 'Projects' },
  ];
  snapshot.guidance.productImprovements = [
    { item_id: 'pi_empty', title: 'Improve first-run empty states', reason: 'The shell should feel guided even before the first mission exists.', priority: 'high', category: 'tutorial' },
  ];
  snapshot.onboarding.tutorial.currentStepId = 'add_workspace';
  snapshot.onboarding.tutorial.isComplete = false;
  snapshot.onboarding.tutorial.completedSteps = ['detect_environment', 'choose_profile'];
  return {
    name: 'First Run',
    description: 'Shows the no-workspace, no-mission onboarding state.',
    snapshot,
  };
})();

const verificationFailureFixture = (() => {
  const snapshot = clone(baseSnapshot);
  snapshot.missions = [
    {
      mission_id: 'mission_verification_failure',
      workspace_id: 'workspace_primary',
      runtime_id: 'hermes',
      selected_profile: 'advanced',
      title: 'Repair verification failure and broaden diagnosis',
      objective: 'Hermes widened the search after repeated failures.',
      run_budget: { mode: 'Deep Run' },
      state: {
        status: 'verification_failed',
        current_cycle_phase: 'replan',
        cycle_count: 3,
        last_verification_result: 'failed',
        last_replan_reason: 'verification_failed',
        remaining_steps: ['Inspect failing environment assumptions', 'Retry focused fix'],
        verification_failures: ['python -m pytest tests -q'],
        active_step_id: 'step_diag',
        pending_mutating_actions: 0,
        execution_scope: { execution_root: 'C:/Users/paul/Projects/vibe-coding-platform' },
        planner_loop_status: 'paused',
        last_plan_summary: 'Verification failed twice, so Neyvia broadened diagnosis into environment and tooling.',
      },
      proof: {
        summary: 'Verification failed after execution. Review the widened diagnosis lane.',
        pending_approvals: [],
        failed_checks: ['python -m pytest tests -q'],
      },
      missionLoop: {
        currentCyclePhase: 'replan',
        cycleCount: 3,
        lastVerificationResult: 'failed',
        lastVerificationSummary: 'Failed: python -m pytest tests -q',
        lastReplanReason: 'verification_failed',
        lastReplanTrigger: 'verification_failed',
        improvementQueue: [{ title: 'Add automatic screenshot proof for failing UIs', priority: 'medium' }],
        resumeReady: true,
        continuityState: 'resume_available',
        continuityDetail: 'Mission can resume safely from the last recorded session.',
        currentRuntimeLane: 'hermes verification lane',
        timeBudget: {
          budgetHours: 10,
          elapsedSeconds: 13200,
          remainingSeconds: 22800,
          status: 'paused_after_failure',
          runUntilBehavior: 'pause_on_failure',
          lastPauseReason: 'Verification failed: python -m pytest tests -q',
        },
      },
      changed_files: ['src/grant_agent/runtime_worker.py', 'desktop-ui/FluxioDesktop.jsx'],
      proof_artifacts: ['pytest failure log captured', 'Environment diagnosis note drafted', 'Retry plan waiting for review'],
      execution_scope: { strategy: 'direct', execution_root: 'C:/Users/paul/Projects/vibe-coding-platform' },
      execution_policy: { approval_mode: 'tiered' },
      plan_revisions: [
        {
          revision_id: 'rev_fail_3',
          trigger: 'verification_failed',
          summary: 'Planner broadened root-cause search after repeated failure.',
          created_at: now,
          steps: [
            { title: 'Inspect dependency graph', status: 'completed' },
            { title: 'Check environment assumptions', status: 'in_progress' },
            { title: 'Retry focused fix', status: 'pending' },
          ],
        },
      ],
      route_configs: [
        { role: 'planner', provider: 'openai', model: 'gpt-5.6-sol', budget_class: 'premium', explanation: 'Broader diagnosis benefits from stronger planning.' },
        { role: 'verifier', provider: 'openai', model: 'gpt-5.6-sol', budget_class: 'premium', explanation: 'Verification quality matters here.' },
      ],
      effectiveRouteContract: {
        roles: [
          { role: 'planner', provider: 'openai', model: 'gpt-5.6-sol', budgetClass: 'premium', effort: 'high', source: 'profile_default', reason: 'Broader diagnosis benefits from stronger planning.' },
          { role: 'executor', provider: 'openai', model: 'gpt-5.6-luna', budgetClass: 'efficient', effort: 'medium', source: 'profile_default', reason: 'Execution stays efficient during diagnosis.' },
          { role: 'verifier', provider: 'openai', model: 'gpt-5.6-sol', budgetClass: 'premium', effort: 'high', source: 'workspace_override', reason: 'Verification quality matters here.' },
        ],
      },
      action_history: [
        {
          action_id: 'action_fail_1',
          executed_at: now,
          proposal: {
            kind: 'test_run',
            title: 'Run verification for environment diagnosis',
            policy_decision: 'auto_run',
            target_scope: 'workspace',
          },
          gate: { status: 'not_required' },
          result: { result_summary: 'test_run completed with exit code 1.' },
        },
      ],
      delegated_runtime_sessions: [],
      improvement_queue: [
        { title: 'Add automatic screenshot proof for failing UIs', reason: 'Verification failures need faster visual evidence.', priority: 'medium' },
      ],
      derived_tasks: [
        { title: 'Inspect environment assumptions', reason: 'Repeated failure triggered broader diagnosis.', status: 'in_progress' },
      ],
    },
  ];
  snapshot.inbox = [
    {
      missionId: 'mission_verification_failure',
      channel: 'telegram',
      destination: '123456789',
      ready: true,
      pendingCount: 1,
      previewMessage: 'Verification failed after execution. Review the widened diagnosis lane.',
    },
  ];
  return {
    name: 'Verification Failure',
    description: 'Shows a widened-diagnosis state after repeated verification failures.',
    snapshot,
  };
})();

const approvalResumedFixture = (() => {
  const snapshot = clone(baseSnapshot);
  snapshot.missions = [
    {
      mission_id: 'mission_approval_resumed',
      workspace_id: 'workspace_primary',
      runtime_id: 'hermes',
      selected_profile: 'builder',
      title: 'Resume after delegated approval',
      objective: 'Hermes resumed after operator approval and is finishing the remaining lane.',
      run_budget: { mode: 'Autopilot' },
      state: {
        status: 'queued',
        current_cycle_phase: 'execute',
        cycle_count: 4,
        last_verification_result: 'pending',
        last_verification_summary: 'Verification is still pending.',
        last_replan_reason: 'delegated_approval',
        last_replan_trigger: 'delegated_approval',
        continuity_state: 'resume_available',
        continuity_detail: 'Mission can resume safely from the last recorded session.',
        remaining_steps: ['Resume delegated lane', 'Collect proof', 'Run verification'],
        verification_failures: [],
        active_step_id: 'step_resume',
        pending_mutating_actions: 0,
        execution_scope: { execution_root: 'C:/Users/paul/Projects/vibe-coding-platform' },
        planner_loop_status: 'paused',
        last_plan_summary: 'Approval was granted while the operator was away. Neyvia is ready to resume from the same mission state.',
      },
      proof: {
        summary: 'Latest approval requirement approved. Resume mission to continue.',
        pending_approvals: [],
        failed_checks: [],
      },
      missionLoop: {
        currentCyclePhase: 'execute',
        cycleCount: 4,
        lastVerificationResult: 'pending',
        lastVerificationSummary: 'Verification is still pending.',
        lastReplanReason: 'delegated_approval',
        lastReplanTrigger: 'delegated_approval',
        improvementQueue: [{ title: 'Persist clearer resume banners after approval', priority: 'medium' }],
        resumeReady: true,
        continuityState: 'resume_available',
        continuityDetail: 'Mission can resume safely from the last recorded session.',
        currentRuntimeLane: 'hermes resumed verification lane',
        timeBudget: {
          budgetHours: 12,
          elapsedSeconds: 21540,
          remainingSeconds: 21660,
          status: 'resume_available',
          runUntilBehavior: 'continue_until_blocked',
          lastPauseReason: 'Waiting for operator to resume from the last recorded checkpoint.',
        },
      },
      changed_files: ['src/grant_agent/mission_control.py', 'docs/FLUXIO_1_0_RELEASE.md'],
      proof_artifacts: ['Approval resolution recorded', 'Delegated lane completion report ready'],
      execution_scope: { strategy: 'direct', execution_root: 'C:/Users/paul/Projects/vibe-coding-platform' },
      route_configs: [
        { role: 'planner', provider: 'openai', model: 'gpt-5.6-sol', budget_class: 'premium', explanation: 'Planner keeps the resumed mission coherent.' },
      ],
      effectiveRouteContract: {
        roles: [
          { role: 'planner', provider: 'openai', model: 'gpt-5.6-sol', budgetClass: 'premium', effort: 'high', source: 'profile_default', reason: 'Planner keeps the resumed mission coherent.' },
          { role: 'executor', provider: 'openai', model: 'gpt-5.6-luna', budgetClass: 'efficient', effort: 'medium', source: 'workspace_override', reason: 'Execution stays lighter for resumed follow-through.' },
          { role: 'verifier', provider: 'openai', model: 'gpt-5.6-sol', budgetClass: 'premium', effort: 'high', source: 'profile_default', reason: 'Verification still uses the premium route.' },
        ],
      },
      action_history: [
        {
          action_id: 'action_resume_1',
          executed_at: now,
          proposal: { kind: 'runtime_delegate', title: 'Delegate verification follow-up to Hermes', policy_decision: 'auto_run', target_scope: 'workspace', sourceKind: 'delegated' },
          gate: { status: 'not_required' },
          result: { result_summary: 'Delegated runtime lane resumed under Neyvia supervision.', sourceKind: 'delegated' },
        },
      ],
      delegated_runtime_sessions: [
        {
          delegated_id: 'delegated_approval_resumed',
          runtime_id: 'hermes',
          status: 'completed',
          last_event: 'Delegated lane resumed after approval and finished cleanly.',
          detail: 'Delegated lane completed while the desktop was away.',
          heartbeat_status: 'healthy',
          heartbeat_age_seconds: 7,
          execution_target: 'workspace_root',
          execution_root: 'C:/Users/paul/Projects/vibe-coding-platform',
          execution_target_detail: 'Workspace-root resume lane under Hermes supervision.',
          updated_at: now,
          pending_approval: {},
          approval_history: [
            { status: 'approved', resolved_by: 'operator', resolved_at: now },
          ],
          latest_events: [
            { event_id: 'evt_resume_1', kind: 'approval.resolved', message: 'Delegated approval approved by operator.', status: 'approved' },
            { event_id: 'evt_resume_2', kind: 'session.completed', message: 'Delegated lane resumed after approval and finished cleanly.', status: 'completed' },
          ],
        },
      ],
      improvement_queue: [
        { title: 'Persist clearer resume banners after approval', reason: 'Operators need immediate clarity after returning to the app.', priority: 'medium' },
      ],
      derived_tasks: [],
    },
  ];
  return {
    name: 'Approval Resumed',
    description: 'Shows the restart-safe state after approval was granted and the mission can resume.',
    snapshot,
  };
})();

const longRunResumedFixture = (() => {
  const snapshot = clone(baseSnapshot);
  snapshot.missions = [
    {
      mission_id: 'mission_long_run',
      workspace_id: 'workspace_primary',
      runtime_id: 'openclaw',
      selected_profile: 'advanced',
      title: 'Long-run mission resumed after several hours',
      objective: 'OpenClaw planned, executed, verified, and left a clear continuity trail.',
      run_budget: { mode: 'Deep Run' },
      state: {
        status: 'running',
        current_cycle_phase: 'verify',
        cycle_count: 7,
        last_verification_result: 'passed',
        last_verification_summary: 'Passed 2 verification check(s).',
        last_replan_reason: 'action_completed',
        last_replan_trigger: 'action_completed',
        continuity_state: 'delegated_active',
        continuity_detail: 'openclaw lane is still active and restart-safe.',
        remaining_steps: ['Summarize proof bundle', 'Prepare final review'],
        verification_failures: [],
        active_step_id: 'step_summary',
        pending_mutating_actions: 0,
        execution_scope: { execution_root: 'C:/Users/paul/Projects/vibe-coding-platform' },
        planner_loop_status: 'running',
        last_plan_summary: 'Neyvia completed the main execution and is waiting for the final proof summary before closing the mission.',
      },
      proof: {
        summary: 'Delegated runtime lane is active. Neyvia will continue when it finishes.',
        passed_checks: ['python -m pytest tests -q', 'npm run frontend:build'],
        pending_approvals: [],
        failed_checks: [],
      },
      missionLoop: {
        currentCyclePhase: 'verify',
        cycleCount: 7,
        lastVerificationResult: 'passed',
        lastVerificationSummary: 'Passed 2 verification check(s).',
        lastReplanReason: 'action_completed',
        lastReplanTrigger: 'action_completed',
        improvementQueue: [{ title: 'Add a calmer post-run state for long unattended missions', priority: 'medium' }],
        resumeReady: true,
        continuityState: 'delegated_active',
        continuityDetail: 'openclaw lane is still active and restart-safe.',
        currentRuntimeLane: 'openclaw long-run summary lane',
        timeBudget: {
          budgetHours: 16,
          elapsedSeconds: 36120,
          remainingSeconds: 21480,
          status: 'delegated_active',
          runUntilBehavior: 'continue_until_blocked',
          lastPauseReason: 'Delegated runtime lane is still active and restart-safe.',
        },
      },
      changed_files: ['desktop-ui/FluxioDesktop.jsx', 'desktop-ui/styles.css'],
      proof_artifacts: ['Completion report draft', 'Verification proof bundle assembled', 'Return summary pending operator review'],
      route_configs: [
        { role: 'planner', provider: 'openai', model: 'gpt-5.6-sol', budget_class: 'premium', explanation: 'Stronger planner for long unattended loops.' },
      ],
      effectiveRouteContract: {
        roles: [
          { role: 'planner', provider: 'openai', model: 'gpt-5.6-sol', budgetClass: 'premium', effort: 'high', source: 'profile_default', reason: 'Long unattended loops benefit from stronger planning.' },
          { role: 'executor', provider: 'openai', model: 'gpt-5.6-luna', budgetClass: 'efficient', effort: 'medium', source: 'workspace_override', reason: 'Execution can stay efficient over long runs.' },
          { role: 'verifier', provider: 'openai', model: 'gpt-5.6-sol', budgetClass: 'premium', effort: 'high', source: 'profile_default', reason: 'Verification remains premium for unattended completion.' },
        ],
      },
      action_history: [
        {
          action_id: 'action_long_1',
          executed_at: now,
          proposal: { kind: 'runtime_delegate', title: 'Delegate long-run verification sweep', policy_decision: 'auto_run', target_scope: 'workspace', sourceKind: 'delegated' },
          gate: { status: 'not_required' },
          result: { result_summary: 'Delegated long-run verification sweep is still active.', sourceKind: 'delegated' },
        },
      ],
      delegated_runtime_sessions: [
        {
          delegated_id: 'delegated_long_run',
          runtime_id: 'openclaw',
          status: 'running',
          last_event: 'Preparing the final proof summary and completion report.',
          detail: 'Delegated lane is still running.',
          heartbeat_status: 'healthy',
          heartbeat_age_seconds: 23,
          execution_target: 'isolated_worktree',
          execution_root: 'C:/Users/paul/Projects/vibe-coding-platform',
          execution_target_detail: 'Long-run summary lane in an isolated worktree.',
          updated_at: now,
          pending_approval: {},
          approval_history: [],
          latest_events: [
            { event_id: 'evt_long_run_1', kind: 'runtime.phase', message: 'Verification passed and the lane moved into summary mode.', status: 'running' },
            { event_id: 'evt_long_run_2', kind: 'runtime.output', message: 'Preparing the final proof summary and completion report.', status: 'running' },
          ],
        },
      ],
      improvement_queue: [
        { title: 'Add a calmer post-run state for long unattended missions', reason: 'Returning operators need faster long-run orientation.', priority: 'medium' },
      ],
      derived_tasks: [],
    },
  ];
  return {
    name: 'Long-Run Resumed',
    description: 'Shows a long unattended mission with clear continuity, proof, and active delegated state.',
    snapshot,
  };
})();

const longHistoryFixture = (() => {
  const snapshot = clone(longRunResumedFixture.snapshot);
  const mission = snapshot.missions[0];
  mission.title = 'Long-History Proof Load';
  mission.action_history = Array.from({ length: 180 }, (_, index) => ({
    action_id: `action_long_history_${index + 1}`,
    executed_at: now,
    proposal: {
      kind: index % 3 === 0 ? 'test_run' : 'runtime_delegate',
      title: `Historical action ${index + 1}`,
      policy_decision: 'auto_run',
      target_scope: 'workspace',
      sourceKind: index % 3 === 0 ? 'local' : 'delegated',
    },
    gate: { status: 'not_required' },
    result: {
      result_summary: `Historical proof row ${index + 1} completed.`,
      sourceKind: index % 3 === 0 ? 'local' : 'delegated',
    },
  }));
  mission.proof_artifacts = Array.from(
    { length: 120 },
    (_, index) => `Checksummed proof artifact ${index + 1}`,
  );
  return {
    name: 'Long-History Proof Load',
    description: 'Exercises bounded rendering and proof navigation with a deliberately large history.',
    snapshot,
  };
})();

const fixtures = {
  live_review: liveReviewFixture,
  first_run: emptyStartFixture,
  verification_failure: verificationFailureFixture,
  approval_resumed: approvalResumedFixture,
  long_run_resumed: longRunResumedFixture,
  long_history: longHistoryFixture,
};

export function listFixtureOptions() {
  return Object.entries(fixtures).map(([id, item]) => ({
    id,
    name: item.name,
    description: item.description,
  }));
}

export function buildFixtureSnapshot(id) {
  const fixture = fixtures[id];
  if (!fixture) {
    return null;
  }
  return {
    snapshot: clone(fixture.snapshot),
    onboarding: clone(fixture.snapshot.onboarding),
    pendingApprovals: [],
    pendingQuestions: [],
    telegramReady: true,
    meta: {
      id,
      name: fixture.name,
      description: fixture.description,
    },
  };
}
