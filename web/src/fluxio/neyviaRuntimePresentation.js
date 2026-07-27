/**
 * Provider presentation descriptors.
 *
 * A primary-runtime session must be able to look like the runtime it is hosting
 * rather than forcing every provider through one generic pane. Each descriptor
 * states what that runtime's experience is actually made of, so the surface can
 * lay out the panes the runtime supports and omit the ones it does not — without
 * inventing capabilities the backend has not reported.
 *
 * These are presentation facts (what the surface offers), never readiness facts
 * (whether the runtime is available). Readiness stays with the invocation.
 */

export const NEYVIA_RUNTIME_PRESENTATION_SCHEMA = "neyvia.runtime.presentation.v1";

/** Panes a runtime surface can compose from. */
export const NEYVIA_RUNTIME_PANES = Object.freeze({
  transcript: Object.freeze({
    id: "transcript",
    label: "Transcript",
    detail: "Turn-by-turn conversation returned by the runtime.",
  }),
  toolTimeline: Object.freeze({
    id: "toolTimeline",
    label: "Tool timeline",
    detail: "Tool calls the runtime made, in order.",
  }),
  changes: Object.freeze({
    id: "changes",
    label: "Changes",
    detail: "Files the runtime edited in this invocation.",
  }),
  artifacts: Object.freeze({
    id: "artifacts",
    label: "Artifacts",
    detail: "Files and outputs handed back to Neyvia's artifact custody.",
  }),
  receipts: Object.freeze({
    id: "receipts",
    label: "Receipts",
    detail: "Evidence recorded for this invocation.",
  }),
});

const DEFAULT_PANES = ["transcript", "toolTimeline", "changes", "artifacts", "receipts"];

/**
 * Per-runtime descriptors. A runtime that is not listed gets the neutral
 * descriptor — which is honest, not degraded: it simply makes no claim about
 * runtime-specific affordances.
 */
export const NEYVIA_RUNTIME_PRESENTATIONS = Object.freeze({
  "claude-code": Object.freeze({
    id: "claude-code",
    label: "Claude Code",
    kind: "coding-cli",
    accent: "claude",
    panes: Object.freeze(["transcript", "toolTimeline", "changes", "artifacts", "receipts"]),
    summary: "An agentic coding CLI: plans, edits files and runs tools in the approved workspace.",
    primaryPane: "transcript",
  }),
  "grok-build": Object.freeze({
    id: "grok-build",
    label: "Grok Build",
    kind: "coding-cli",
    accent: "grok",
    panes: Object.freeze(["transcript", "toolTimeline", "changes", "artifacts"]),
    summary: "A build-oriented coding session with its own single-shot execution model.",
    primaryPane: "transcript",
  }),
  "kimi-code": Object.freeze({
    id: "kimi-code",
    label: "Kimi Code",
    kind: "coding-cli",
    accent: "kimi",
    panes: Object.freeze(["transcript", "toolTimeline", "changes"]),
    summary: "A coding CLI session streamed back as structured turns.",
    primaryPane: "transcript",
  }),
  "opencode-go": Object.freeze({
    id: "opencode-go",
    label: "OpenCodeGo",
    kind: "model-gateway",
    accent: "opencode",
    panes: Object.freeze(["transcript", "artifacts"]),
    summary: "A model gateway route rather than a local agentic CLI.",
    primaryPane: "transcript",
  }),
});

const NEUTRAL_PRESENTATION = Object.freeze({
  id: "",
  label: "",
  kind: "unknown",
  accent: "neutral",
  panes: Object.freeze([...DEFAULT_PANES]),
  summary: "No runtime-specific presentation is declared for this provider.",
  primaryPane: "transcript",
});

export function runtimePresentation(runtimeId) {
  const id = String(runtimeId || "").trim().toLowerCase();
  const known = NEYVIA_RUNTIME_PRESENTATIONS[id];
  if (known) return known;
  return Object.freeze({ ...NEUTRAL_PRESENTATION, id, label: id || "Runtime" });
}

/**
 * Which panes to render for a live invocation.
 *
 * A pane the runtime declares but that has no content yet is still listed, with
 * `hasContent: false`, so the surface can show an honest empty pane instead of
 * hiding the fact that the runtime supports it.
 */
export function runtimeSurfacePanes(invocation) {
  const presentation = runtimePresentation(invocation?.runtime);
  const returns = invocation?.returns || {};
  const counts = {
    transcript: (returns.messages || []).length,
    toolTimeline: (returns.messages || []).filter(
      item => item && typeof item === "object" && (item.tool || item.kind === "tool"),
    ).length,
    changes: (returns.changes || []).length,
    artifacts: (returns.artifacts || []).length,
    receipts: (returns.receipts || []).length,
  };
  return presentation.panes.map(id => ({
    ...(NEYVIA_RUNTIME_PANES[id] || { id, label: id, detail: "" }),
    count: counts[id] || 0,
    hasContent: (counts[id] || 0) > 0,
    primary: presentation.primaryPane === id,
  }));
}
