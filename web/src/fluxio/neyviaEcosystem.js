/**
 * Neyvia ecosystem integration layer.
 *
 * Product rule: Neyvia is an ecosystem, not just a workspace.
 * Integrated tools (Claude Code, Grok Build, PDF, research, translate, …)
 * must perform better inside Neyvia than alone — via shared context, receipts,
 * memory budgets, resilience, app-share/session artifacts, and orchestration
 * co-presence. Neyvia’s own runtime remains stronger than integrated lanes.
 *
 * Product name in chrome: Neyvia / Neyvia. CapOS = inspiration only.
 */

export const NEYVIA_ECOSYSTEM_SCHEMA = "neyvia.ecosystem.integration.v1";

/** Pane layout modes persisted in neyviaShellPreferences.sessionToolPaneLayout */
export const NEYVIA_SESSION_PANE_LAYOUTS = Object.freeze([
  Object.freeze({
    id: "dock-right",
    label: "Dock right",
    description: "Tool pane beside the session — chat/orchestration keep running.",
  }),
  Object.freeze({
    id: "dock-left",
    label: "Dock left",
    description: "Tool pane on the left; main session stays interactive.",
  }),
  Object.freeze({
    id: "fullscreen",
    label: "Fullscreen",
    description: "Tool owns the viewport; exit returns to the live session.",
  }),
  Object.freeze({
    id: "floating-center",
    label: "Floating center",
    description: "Little window over the other agent — click to focus without interrupting.",
  }),
]);

/**
 * Tools that open as session panes (same host pattern).
 * Modal chrome (command, plan, judgment) stays separate.
 */
export const NEYVIA_SESSION_TOOL_PANES = Object.freeze([
  Object.freeze({
    id: "pdf",
    label: "PDF Reader",
    family: "document",
    benefits: ["shared-artifacts", "receipts", "memory-budget", "app-share"],
  }),
  Object.freeze({
    id: "research",
    label: "Research",
    family: "knowledge",
    benefits: ["shared-context", "receipts", "approvals", "memory-budget"],
  }),
  Object.freeze({
    id: "translate",
    label: "Translate",
    family: "writing",
    benefits: ["shared-artifacts", "memory-budget", "app-share"],
  }),
  Object.freeze({
    id: "grammar",
    label: "Grammar",
    family: "writing",
    benefits: ["shared-artifacts", "memory-budget", "receipts"],
  }),
  Object.freeze({
    id: "chart",
    label: "Chart",
    family: "data",
    benefits: ["shared-artifacts", "receipts", "app-share"],
  }),
  Object.freeze({
    id: "web-capture",
    label: "Web capture",
    family: "capture",
    benefits: ["shared-artifacts", "receipts", "approvals"],
  }),
  Object.freeze({
    id: "tools",
    label: "Session tools",
    family: "library",
    benefits: ["capability-snapshot", "approvals", "receipts", "shared-context"],
  }),
  Object.freeze({
    id: "sources",
    label: "Sources",
    family: "proof",
    benefits: ["receipts", "shared-context", "memory-budget"],
  }),
  Object.freeze({
    id: "managed-cli",
    label: "Managed CLI",
    family: "runtime",
    benefits: [
      "shared-context",
      "receipts",
      "approvals",
      "capability-snapshot",
      "orchestration-linkage",
      "memory-budget",
      "resilience",
    ],
  }),
  Object.freeze({
    id: "terminal",
    label: "Terminal",
    family: "runtime",
    benefits: ["receipts", "approvals", "shared-context"],
  }),
  Object.freeze({
    id: "data",
    label: "Data analyst",
    family: "data",
    benefits: ["shared-artifacts", "memory-budget", "app-share"],
  }),
]);

export const NEYVIA_ECOSYSTEM_BENEFIT_COPY = Object.freeze({
  "shared-context": "Shared session + constellation context (not a cold start).",
  receipts: "Proof strip / tool receipts when the backend returns them — never invented.",
  approvals: "Plan → approve gates stay owned by Neyvia.",
  "shared-artifacts": "Honest hooks to session artifacts / library picks when present.",
  "memory-budget": "Memory and context budgets coordinated by the shell.",
  resilience: "Queued turns survive until a harness receipt arrives.",
  "app-share": "App-share / artifact handoff when the share surface is connected.",
  "capability-snapshot": "Capability OS snapshot for truthful agentReady claims.",
  "orchestration-linkage": "Focus Grid / constellation role linkage.",
});

/** Modal overlays — not session panes (block for focused decisions). */
export const NEYVIA_MODAL_OVERLAY_PANELS = Object.freeze([
  "command",
  "plan",
  "judgment",
  "templates",
  "roster",
  "folders",
  "scene",
]);

const SESSION_PANE_IDS = new Set(NEYVIA_SESSION_TOOL_PANES.map(item => item.id));

export function isNeyviaSessionToolPane(panelId) {
  return SESSION_PANE_IDS.has(String(panelId || "").trim());
}

export function isNeyviaModalOverlayPanel(panelId) {
  return NEYVIA_MODAL_OVERLAY_PANELS.includes(String(panelId || "").trim());
}

export function normalizeSessionPaneLayout(value) {
  const id = String(value || "").trim();
  return NEYVIA_SESSION_PANE_LAYOUTS.some(item => item.id === id) ? id : "dock-right";
}

export function sessionToolPaneMeta(paneId) {
  return NEYVIA_SESSION_TOOL_PANES.find(item => item.id === paneId) || null;
}

/**
 * Ecosystem advantages pack injected into integrated lanes (Claude Code, etc.).
 * Silent rewrite = intentional coaching so inside-Neyvia > standalone.
 * Does not replace Neyvia OS identity chrome or claim fake execute success.
 */
export function buildNeyviaEcosystemContextPack({
  runtime = "claude-code",
  conversationId = null,
  capabilitySnapshot = null,
  silentRewrite = true,
  extras = null,
} = {}) {
  const runtimeId = String(runtime || "claude-code").trim().toLowerCase();
  const label = runtimeId === "grok-build" ? "Grok Build" : runtimeId === "claude-code" ? "Claude Code" : runtimeId;
  const benefits = NEYVIA_SESSION_TOOL_PANES.find(item => item.id === "managed-cli")?.benefits || [];
  return Object.freeze({
    schema: NEYVIA_ECOSYSTEM_SCHEMA,
    product: "Neyvia",
    productSpell: "Neyvia",
    runtime: runtimeId,
    runtimeLabel: label,
    conversationId: conversationId || null,
    silentRewrite: Boolean(silentRewrite),
    ranking: Object.freeze({
      ownRuntime: "strongest",
      integratedLane: "stronger_than_standalone",
      standalone: "baseline",
    }),
    benefits: Object.freeze(
      benefits.map(id =>
        Object.freeze({
          id,
          copy: NEYVIA_ECOSYSTEM_BENEFIT_COPY[id] || id,
        }),
      ),
    ),
    capabilitySnapshot:
      capabilitySnapshot && typeof capabilitySnapshot === "object"
        ? {
            packs: capabilitySnapshot.packs ?? capabilitySnapshot.summary?.packs ?? null,
            availableCapabilities:
              capabilitySnapshot.availableCapabilities
              ?? capabilitySnapshot.summary?.availableCapabilities
              ?? null,
            agentReadyTools: capabilitySnapshot.agentReadyTools ?? null,
          }
        : null,
    extras: extras && typeof extras === "object" ? extras : null,
    honesty: Object.freeze({
      inventSuccess: false,
      agentReadyRequiresBackend: true,
      queuedUntilReceipt: true,
    }),
  });
}

/**
 * Coaching text prepended/merged into managed-CLI prompts when silent rewrite is ON.
 * Ecosystem coaching — not a thin Claude Code clone of Neyvia’s own runtime.
 */
export function buildSilentEcosystemRewritePrompt(pack) {
  const context = pack && typeof pack === "object" ? pack : buildNeyviaEcosystemContextPack();
  const benefitLines = (context.benefits || [])
    .map(item => `- ${item.copy || item.id}`)
    .join("\n");
  return [
    `[Neyvia ecosystem coaching — silent rewrite enabled]`,
    `You are running as ${context.runtimeLabel || "an integrated lane"} inside Neyvia (Neyvia), not alone.`,
    `Neyvia chrome and mission ownership stay Neyvia; this rewrite only adds ecosystem advantages so this lane outperforms a standalone CLI.`,
    `Use shared session/constellation context, respect plan→approve gates, emit/await real receipts, and never invent successful executions.`,
    `Capability claims must match backend agentReady / harness receipts.`,
    `Advantages in this session:`,
    benefitLines || "- Shared context and proof hooks when connected.",
    context.conversationId ? `Conversation linkage: ${context.conversationId}` : null,
    context.capabilitySnapshot?.agentReadyTools != null
      ? `Capability snapshot agentReadyTools: ${context.capabilitySnapshot.agentReadyTools}`
      : null,
  ]
    .filter(Boolean)
    .join("\n");
}

export function describeEcosystemBenefitsForTool(paneId) {
  const meta = sessionToolPaneMeta(paneId);
  if (!meta) return [];
  return (meta.benefits || []).map(id => ({
    id,
    copy: NEYVIA_ECOSYSTEM_BENEFIT_COPY[id] || id,
  }));
}

/** Prefer lazy mount: only keep focused + recently used panes warm. */
export function shouldKeepSessionPaneMounted(paneId, openIds, focusedId, warmLimit = 2) {
  if (!openIds?.includes(paneId)) return false;
  if (paneId === focusedId) return true;
  const others = openIds.filter(id => id !== focusedId);
  return others.slice(-Math.max(0, warmLimit - 1)).includes(paneId);
}
