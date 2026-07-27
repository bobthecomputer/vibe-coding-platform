import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import {
  Beaker,
  BookOpen,
  CircleHelp,
  Command,
  FileType,
  FlaskConical,
  Grid2x2,
  LayoutTemplate,
  Library,
  MessageSquare,
  Network,
  PackageOpen,
  Palette,
  Scale,
  Search,
  Settings,
  Shield,
  SquareTerminal,
  WandSparkles,
  X,
} from "lucide-react";

import {
  NEYVIA_SHELL_SURFACES,
  NEYVIA_TOOLBAR_CATALOG,
  neyviaIdToShellSurface,
  shellSurfaceToNeyviaId,
} from "./neyviaShellPreferences.js";
import {
  NEYVIA_APP_ICON_PATHS,
  NEYVIA_CHAT_TOOL_CATALOG,
  NEYVIA_LIBRARY_FILE_STUBS,
  NEYVIA_MANAGED_SUITE_CATALOG,
  getNeyviaToolVisual,
  groupNeyviaChatToolsByCategory,
  neyviaPanelEnterClass,
  neyviaToolPhaseLabel,
} from "./neyviaToolVisuals.js";
import { NeyviaFileTypeIcon, NeyviaToolCallChip, NeyviaToolIcon } from "./NeyviaToolVisuals.jsx";
import {
  NEYVIA_AVAILABILITY_FILTERS,
  resolveTileAvailability,
  tileMatchesAvailabilityFilter,
} from "./neyviaToolAvailability.js";
import { isNeyviaSessionToolPane } from "./neyviaEcosystem.js";
import { NEYVIA_INVOCATION_MODES } from "./neyviaRuntimeInvocation.js";
import {
  capabilitiesForZone,
  registeredCapabilities,
  resolveCapabilityPlacement,
  zoneMeta,
} from "./neyviaCapabilityIdentity.js";
import { openNeyviaEmbeddedWorkspace } from "./NeyviaEcosystemHost.jsx";
import { requestNeyviaRuntimeInvocation } from "./NeyviaEcosystemHost.jsx";
import { NeyviaSessionToolPaneHost } from "./NeyviaSessionToolPanes.jsx";
import { NeyviaEcosystemFabricPanel } from "./NeyviaEcosystemFabricPanel.jsx";
import { NeyviaLabEvidencePanel } from "./NeyviaLabEvidencePanel.jsx";
import { NeyviaDomainExperiencePanel } from "./NeyviaDomainExperiencePanel.jsx";
import {
  operationArgumentFields,
  operationFieldLabel,
  operationInitialArguments,
  validateAndCoerceOperationArguments,
} from "./neyviaOperationForm.js";

const NeyviaMarketplacePanel = lazy(() =>
  import("./NeyviaMarketplacePanel.jsx").then(module => ({
    default: module.NeyviaMarketplacePanel,
  })),
);

const NeyviaOfficeSuitePanel = lazy(() =>
  import("./NeyviaOfficeSuitePanel.jsx").then(module => ({
    default: module.NeyviaOfficeSuitePanel,
  })),
);

const NeyviaPersonalMeshPanel = lazy(() =>
  import("./NeyviaPersonalMeshPanel.jsx").then(module => ({
    default: module.NeyviaPersonalMeshPanel,
  })),
);

async function callNeyvia(command, payload = {}) {
  const response = await fetch("/api/backend", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ command, payload }),
  });
  const result = await response.json();
  if (!response.ok || !result?.ok) throw new Error(result?.error || `${command} failed`);
  return result.data;
}

function asList(value) {
  return Array.isArray(value) ? value : [];
}

const TUTORIAL_STEPS = Object.freeze([
  {
    id: "launcher",
    title: "Start from the launcher",
    body: "Open Chat to describe work, or start Orchestration when a goal needs several agents. The left rail switches surfaces without leaving the session.",
  },
  {
    id: "chat",
    title: "Chat is the daily lane",
    body: "Ask, attach files, and watch live tool calls stream beside the thread. Roles and skill packs stay available without turning Chat into a dashboard.",
  },
  {
    id: "orchestration",
    title: "Orchestration makes the graph visible",
    body: "Decompose a goal into dependency waves, pause selected agents, and assemble evidence at the Synthesis Gate before anything is adopted.",
  },
  {
    id: "presets",
    title: "Presets shape the chrome",
    body: "In Settings → Appearance, Minimal / Creator / Researcher / Engineer change density, labels, and the session toolbar. Proof stays compact until you expand it.",
  },
]);

/** CapOS-inspired pack launchers — honest candidates, never claimed live. */
const NEYVIA_PACK_LAUNCHERS = Object.freeze([
  Object.freeze({
    id: "literature.manuscript-revise",
    verb: "Edit",
    title: "Tracked manuscript revise",
    detail: "Literature pack · DOCX/PDF · redline proof",
    capabilityId: "writing.manuscript-authoring",
  }),
  Object.freeze({
    id: "science.statistical-review",
    verb: "Analyze",
    title: "Statistical review",
    detail: "Science pack · spreadsheet · test receipt",
    capabilityId: "science.statistical-analysis",
  }),
  Object.freeze({
    id: "games.unity-playtest",
    verb: "Build",
    title: "Unity play-test pass",
    detail: "Games pack · scene IPC · recording proof",
    capabilityId: "game.unity-project",
  }),
]);

/** Session templates — Library / command palette shells only. */
const NEYVIA_SESSION_TEMPLATES = Object.freeze([
  Object.freeze({
    id: "lesson-from-project",
    kind: "Template",
    title: "Lesson from project",
    detail: "Adaptive apprenticeship from a real artifact — not connected until education pack plans.",
    capabilityId: "learning.adaptive-tutorial",
  }),
  Object.freeze({
    id: "manuscript-revise",
    kind: "Template",
    title: "Manuscript revise session",
    detail: "Writer → critic → editor with shared PDF engine — plan only until adapters report.",
    capabilityId: "writing.editorial-redline",
  }),
  Object.freeze({
    id: "scoped-red-team",
    kind: "Template",
    title: "Scoped red-team pass",
    detail: "Threat model → attack → retest. Stays not_connected without security runtime.",
    capabilityId: "security.ai-red-team",
  }),
  Object.freeze({
    id: "lab-stage-preview",
    kind: "Template",
    title: "Lab stage preview",
    detail: "3D / device / media stage with lineage — no fake mesh or emulator.",
    capabilityId: "three-d.blender-scene",
  }),
]);

/** Judgment A/B/C option shells — shown only as UI; adopt needs backend options. */
const NEYVIA_JUDGMENT_OPTIONS = Object.freeze([
  Object.freeze({
    id: "A",
    label: "Option A",
    title: "Adopt specialist claim",
    detail: "Merge the highest-confidence capsule into the session draft.",
  }),
  Object.freeze({
    id: "B",
    label: "Option B",
    title: "Request another pass",
    detail: "Send the critic back with a tighter brief; keep current draft frozen.",
  }),
  Object.freeze({
    id: "C",
    label: "Option C",
    title: "Hold for proof",
    detail: "Park the decision until lineage and receipts arrive — no silent adopt.",
  }),
]);

/**
 * Primary surface switcher — Chat · Notebook · Lab · Orchestration · Library.
 * Extension hook: data-neyvia-shell-surfaces for motion/a11y specialists.
 */
export function NeyviaShellSurfaceTabs({
  activeSurface = "agent",
  onSetSurface,
  showLabels = true,
}) {
  const activeId = shellSurfaceToNeyviaId(activeSurface) || "chat";
  const tablistRef = useRef(null);

  const focusTabAt = index => {
    const buttons = [...(tablistRef.current?.querySelectorAll('[role="tab"]') || [])];
    const target = buttons[index];
    if (!target) return;
    target.focus();
    const surfaceId = target.getAttribute("data-neyvia-surface");
    const row = NEYVIA_SHELL_SURFACES.find(item => item.id === surfaceId);
    if (row) onSetSurface?.(row.surface);
  };

  const onKeyDown = event => {
    const buttons = [...(tablistRef.current?.querySelectorAll('[role="tab"]') || [])];
    if (!buttons.length) return;
    const currentIndex = Math.max(0, buttons.findIndex(button => button === document.activeElement));
    if (event.key === "ArrowRight" || event.key === "ArrowDown") {
      event.preventDefault();
      focusTabAt((currentIndex + 1) % buttons.length);
    } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
      event.preventDefault();
      focusTabAt((currentIndex - 1 + buttons.length) % buttons.length);
    } else if (event.key === "Home") {
      event.preventDefault();
      focusTabAt(0);
    } else if (event.key === "End") {
      event.preventDefault();
      focusTabAt(buttons.length - 1);
    }
  };

  return (
    <div
      className="neyvia-shell-surfaces"
      data-neyvia-shell-surfaces="true"
      onKeyDown={onKeyDown}
      ref={tablistRef}
      role="tablist"
      aria-label="Neyvia primary surfaces"
    >
      {NEYVIA_SHELL_SURFACES.map(item => {
        const selected = item.id === activeId;
        return (
          <button
            aria-controls={`neyvia-surface-panel-${item.id}`}
            aria-selected={selected}
            className={selected ? "is-selected" : undefined}
            data-neyvia-surface={item.id}
            key={item.id}
            onClick={() => onSetSurface?.(item.surface)}
            role="tab"
            tabIndex={selected ? 0 : -1}
            type="button"
          >
            {showLabels ? item.label : <span className="neyvia-shell-surface-mark">{item.label[0]}</span>}
          </button>
        );
      })}
    </div>
  );
}

/**
 * Chat ↔ Orchestration pivot without leaving session context.
 */
export function NeyviaModePivot({
  activeSurface = "agent",
  onSetSurface,
  onRequestAction,
}) {
  const mode = shellSurfaceToNeyviaId(activeSurface) === "orchestration" ? "orchestration" : "chat";
  const next = mode === "chat" ? "orchestration" : "chat";

  return (
    <button
      aria-label={mode === "chat" ? "Pivot to Orchestration" : "Pivot to Chat"}
      className="neyvia-mode-pivot neyvia-motion-hover"
      data-neyvia-mode-pivot={mode}
      onClick={() => {
        onSetSurface?.(neyviaIdToShellSurface(next));
        onRequestAction?.("neyvia:mode-pivot", { from: mode, to: next });
      }}
      title={mode === "chat" ? "Switch to Orchestration" : "Switch to Chat"}
      type="button"
    >
      {mode === "chat" ? <Network aria-hidden="true" size={14} /> : <MessageSquare aria-hidden="true" size={14} />}
      <span>{mode === "chat" ? "Orchestration" : "Chat"}</span>
    </button>
  );
}

export function NeyviaToolbarStrip({
  toolbar = [],
  showToolNames = true,
  onRequestAction,
  onSetSurface,
  onOpenPanel,
}) {
  const tools = useMemo(() => {
    const catalog = new Map(NEYVIA_TOOLBAR_CATALOG.map(item => [item.id, item]));
    return (Array.isArray(toolbar) ? toolbar : [])
      .map(id => catalog.get(id))
      .filter(Boolean);
  }, [toolbar]);

  if (!tools.length) return null;

  const openTool = toolId => {
    if (toolId === "images") {
      onSetSurface?.("images");
      return;
    }
    if (toolId === "citations") {
      onOpenPanel?.("sources");
      return;
    }
    if (toolId === "search" || toolId === "canvas" || toolId === "diff") {
      onOpenPanel?.("tools");
      return;
    }
    if (toolId === "attach") {
      onRequestAction?.("neyvia:toolbar:attach", { toolId });
      return;
    }
    // Session tool panes (pdf, data, terminal, …) — same host as managed CLI / research / …
    if (isNeyviaSessionToolPane(toolId) || toolId === "pdf" || toolId === "data" || toolId === "terminal") {
      onOpenPanel?.(toolId === "citations" ? "sources" : toolId);
      return;
    }
    onRequestAction?.(`neyvia:toolbar:${toolId}`, { toolId });
  };

  return (
    <div className="neyvia-toolbar-strip" data-neyvia-toolbar="true" role="toolbar" aria-label="Session tools">
      {tools.map(tool => {
        const visual = getNeyviaToolVisual(tool.id);
        return (
          <button
            className={visual.animationClass}
            data-tool-id={tool.id}
            key={tool.id}
            onClick={() => openTool(tool.id)}
            title={tool.hint}
            type="button"
          >
            <NeyviaToolIcon size={13} toolId={tool.id} />
            {showToolNames ? <span>{tool.label}</span> : <span className="sr-only">{tool.label}</span>}
          </button>
        );
      })}
      <button data-tool-id="tools" onClick={() => onOpenPanel?.("tools")} title="Browse all session tools" type="button">
        <WandSparkles aria-hidden="true" size={13} />
        {showToolNames ? <span>Tools</span> : <span className="sr-only">Tools</span>}
      </button>
      <button data-tool-id="plan" onClick={() => onOpenPanel?.("plan")} title="Plan before run" type="button">
        <Shield aria-hidden="true" size={13} />
        {showToolNames ? <span>Plan</span> : <span className="sr-only">Plan</span>}
      </button>
    </div>
  );
}

/**
 * Proof & Performance strip — renders backend truth only; never invents receipts.
 */
export function NeyviaProofPerformanceStrip({
  connectionState = "idle",
  proofLabel = "",
  performance = null,
  budgets = null,
  summary = null,
  sources = [],
  onExpand,
}) {
  const hasPerf = performance && typeof performance === "object";
  const budgetEntries = Object.entries(budgets && typeof budgets === "object" ? budgets : {}).slice(0, 4);
  const sourceCount = asList(sources).length;
  const packCount = summary?.packs;
  const availableCount = summary?.availableCapabilities;
  const statusText = connectionState === "ready"
    ? (proofLabel || "Proof ready")
    : connectionState === "loading"
      ? "Loading proof…"
      : connectionState === "unavailable"
        ? "Proof not connected"
        : (proofLabel || "No artifact selected");

  return (
    <footer
      aria-label="Proof and performance"
      className="neyvia-proof-strip neyvia-motion-enter-soft"
      data-a11y-region="neyvia-proof-strip"
      data-connection-state={connectionState}
      data-neyvia-motion-target="proof-strip"
      data-neyvia-proof-strip="true"
    >
      <span
        className={`neyvia-proof-dot${connectionState === "loading" || connectionState === "ready" ? " neyvia-motion-pulse" : ""}`}
        aria-hidden="true"
        data-tone={connectionState === "ready" ? "good" : connectionState === "unavailable" ? "warn" : "neutral"}
      />
      <strong data-proof-label>{statusText}</strong>
      <span className="neyvia-proof-sep" aria-hidden="true" />
      {Number.isFinite(Number(packCount)) ? <span data-proof-metric="packs">Packs {packCount}</span> : null}
      {Number.isFinite(Number(availableCount)) ? <span data-proof-metric="available">Available {availableCount}</span> : null}
      {budgetEntries.map(([key, value]) => (
        <span data-proof-metric={key} key={key}>
          {key} {typeof value === "object" ? JSON.stringify(value) : String(value)}
        </span>
      ))}
      {hasPerf ? (
        <>
          {performance.timeMs != null ? <span>Time {Number(performance.timeMs).toFixed(1)}ms</span> : null}
          {performance.cost != null ? <span>Cost {String(performance.cost)}</span> : null}
          {performance.tokens != null ? <span>Tokens {String(performance.tokens)}</span> : null}
          {performance.quality != null ? <span>Quality {String(performance.quality)}</span> : null}
        </>
      ) : budgetEntries.length || Number.isFinite(Number(packCount)) ? null : (
        <span>Performance unavailable until a run reports receipts</span>
      )}
      {sourceCount ? (
        <>
          <span className="neyvia-proof-sep" aria-hidden="true" />
          <button onClick={onExpand} type="button">{sourceCount} source{sourceCount === 1 ? "" : "s"}</button>
        </>
      ) : null}
    </footer>
  );
}

export function NeyviaTutorialCoach({
  open = false,
  onDismiss,
  onComplete,
}) {
  const [step, setStep] = useState(0);
  const panelRef = useRef(null);
  const onDismissRef = useRef(onDismiss);
  onDismissRef.current = onDismiss;
  const current = TUTORIAL_STEPS[step] || TUTORIAL_STEPS[0];

  useEffect(() => {
    if (open) setStep(0);
  }, [open]);

  useEffect(() => {
    if (!open) return undefined;
    const returnTarget = document.activeElement;
    const focusableSelector =
      'button:not(:disabled), [href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])';
    const firstFocusable = panelRef.current?.querySelector(focusableSelector);
    firstFocusable?.focus();
    const handleKeyDown = event => {
      if (event.key === "Escape") {
        event.preventDefault();
        onDismissRef.current?.();
        return;
      }
      if (event.key !== "Tab") return;
      const focusable = [...(panelRef.current?.querySelectorAll(focusableSelector) || [])];
      if (!focusable.length) {
        event.preventDefault();
        panelRef.current?.focus();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      if (returnTarget instanceof HTMLElement && document.contains(returnTarget)) {
        returnTarget.focus();
      }
    };
  }, [open, step]);

  if (!open) return null;

  const isLast = step >= TUTORIAL_STEPS.length - 1;

  return (
    <div
      aria-labelledby="neyvia-tutorial-title"
      aria-modal="true"
      className="neyvia-tutorial-overlay"
      data-neyvia-tutorial="true"
      role="dialog"
    >
      <div className="neyvia-tutorial-card" ref={panelRef} tabIndex={-1}>
        <header>
          <span>Neyvia guided tour</span>
          <button aria-label="Dismiss tutorial" onClick={onDismiss} type="button">
            <X aria-hidden="true" size={16} />
          </button>
        </header>
        <h2 id="neyvia-tutorial-title">{current.title}</h2>
        <p>{current.body}</p>
        <div className="neyvia-tutorial-progress" aria-label={`Step ${step + 1} of ${TUTORIAL_STEPS.length}`}>
          {TUTORIAL_STEPS.map((item, index) => (
            <i aria-hidden="true" className={index === step ? "is-active" : undefined} key={item.id} />
          ))}
        </div>
        <div className="neyvia-tutorial-actions">
          <button onClick={onDismiss} type="button">Skip</button>
          <button
            className="primary"
            onClick={() => {
              if (isLast) {
                onComplete?.();
                return;
              }
              setStep(value => value + 1);
            }}
            type="button"
          >
            {isLast ? "Start working" : "Next"}
          </button>
        </div>
      </div>
    </div>
  );
}

export function NeyviaEmptyLauncher({
  onNewChat,
  onNewOrchestration,
  onStartTutorial,
  onOpenPanel,
  onRequestAction,
  showTutorialCue = true,
  showPackLaunchers = true,
}) {
  const openPack = pack => {
    onRequestAction?.("neyvia:pack-launcher:plan", {
      launcherId: pack.id,
      capabilityId: pack.capabilityId,
      status: "not_connected",
    });
    onOpenPanel?.("plan");
  };

  return (
    <section aria-label="Neyvia launcher" className="neyvia-empty-launcher neyvia-motion-enter" data-neyvia-empty-launcher="true">
      <p className="neyvia-empty-mark"><span aria-hidden="true" /> Ready</p>
      <h2>Your workspace is ready</h2>
      <p>Start a conversation, or use Orchestration when the work needs several agents.</p>
      <div className="neyvia-empty-actions">
        <button className="primary neyvia-motion-hover" onClick={onNewChat} type="button">
          <MessageSquare aria-hidden="true" size={16} /> New Chat
        </button>
        <button className="neyvia-motion-hover" onClick={onNewOrchestration} type="button">
          <Network aria-hidden="true" size={16} /> New Orchestration
        </button>
        <button className="neyvia-motion-hover" onClick={() => onOpenPanel?.("templates")} type="button">
          <LayoutTemplate aria-hidden="true" size={16} /> Templates
        </button>
      </div>
      {showPackLaunchers ? (
        <div className="neyvia-capability-row" data-neyvia-pack-launchers="true" role="list">
          {NEYVIA_PACK_LAUNCHERS.map(pack => (
            <button
              className="neyvia-capability-card"
              data-pack-launcher={pack.id}
              key={pack.id}
              onClick={() => openPack(pack)}
              role="listitem"
              type="button"
            >
              <span className="neyvia-capability-verb">{pack.verb}</span>
              <strong>{pack.title}</strong>
              <p>{pack.detail}</p>
              <em>Not connected · opens plan shell</em>
            </button>
          ))}
        </div>
      ) : null}
      {showTutorialCue ? (
        <button className="neyvia-empty-tutorial" onClick={onStartTutorial} type="button">
          <CircleHelp aria-hidden="true" size={14} /> How Neyvia works
        </button>
      ) : null}
    </section>
  );
}

function CapabilityContractBanner({ state, message }) {
  return (
    <div className={`neyvia-contract-banner state-${state}`} data-neyvia-contract-state={state} role="status">
      <Shield aria-hidden="true" size={14} />
      <span>{message}</span>
    </div>
  );
}

/**
 * Notebook surface — mixed artifacts with lineage when backend reports them.
 * Tool drawers (Images / Harnesses / Skills) open existing surfaces — not mini-apps.
 */
export function NeyviaNotebookSurface({ onRequestAction, onSetSurface }) {
  const [state, setState] = useState("loading");
  const [lineage, setLineage] = useState(null);
  const [artifacts, setArtifacts] = useState([]);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const [contract, snapshot] = await Promise.all([
          callNeyvia("get_capability_ui_contract_command", {}),
          callNeyvia("get_capability_os_snapshot_command", {}),
        ]);
        if (!active) return;
        setLineage(contract);
        setArtifacts(asList(snapshot?.artifactGraph?.artifacts || snapshot?.artifactGraph?.nodes));
        setState("ready");
      } catch {
        if (active) setState("unavailable");
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const toolDrawers = [
    { id: "images", label: "Image Playground", detail: "Tool drawer — not a permanent mode", Icon: Palette, surface: "images" },
    { id: "harnesses", label: "Harnesses", detail: "Runtime harness controls", Icon: SquareTerminal, surface: "harnesses" },
    { id: "skills", label: "Skills", detail: "Skill library from the control room", Icon: Grid2x2, surface: "skills" },
  ];

  return (
    <section
      aria-label="Notebook"
      className="neyvia-shell-surface neyvia-notebook-surface"
      data-a11y-region="neyvia-notebook"
      data-neyvia-motion-target="notebook"
      data-neyvia-surface-panel="notebook"
      id="neyvia-surface-panel-notebook"
    >
      <header className="neyvia-surface-head">
        <div>
          <span className="neyvia-surface-eyebrow"><BookOpen aria-hidden="true" size={14} /> Notebook</span>
          <h2>Documents, research, lessons</h2>
          <p>Mixed artifacts with lineage. OCR and extraction only run when the backend reports a real adapter.</p>
        </div>
        <button
          data-neyvia-notebook-action="plan"
          onClick={() => onRequestAction?.("neyvia:notebook:plan")}
          type="button"
        >
          Plan document path
        </button>
      </header>

      {state === "loading" ? <CapabilityContractBanner state="loading" message="Loading capability contract…" /> : null}
      {state === "unavailable" ? (
        <CapabilityContractBanner
          state="unavailable"
          message="Capability backend not connected. Notebook stays empty — no sample documents are shown as real."
        />
      ) : null}
      {state === "ready" ? (
        <CapabilityContractBanner
          state="ready"
          message={`Contract ${lineage?.schema || "unknown"} · ${lineage?.catalogSummary?.capabilities ?? 0} capabilities catalogued · ${artifacts.length} artifacts reported`}
        />
      ) : null}

      <div className="neyvia-notebook-layout">
        <aside aria-label="Notebook tools and sections" data-neyvia-notebook-toc="true">
          {["Sources", "Draft", "Quiz", "Citations"].map((label, index) => (
            <button className={index === 0 ? "is-active" : undefined} key={label} type="button">{label}</button>
          ))}
          <div className="neyvia-notebook-tool-drawers" data-neyvia-tool-drawers="true">
            <span>Tool drawers</span>
            {toolDrawers.map(tool => {
              const Icon = tool.Icon;
              return (
                <button
                  data-neyvia-tool-drawer={tool.id}
                  key={tool.id}
                  onClick={() => {
                    onSetSurface?.(tool.surface);
                    onRequestAction?.("notebook:open-tool", { toolId: tool.id, surface: tool.surface });
                  }}
                  title={tool.detail}
                  type="button"
                >
                  <Icon aria-hidden="true" size={13} />
                  {tool.label}
                </button>
              );
            })}
          </div>
        </aside>
        <article className="neyvia-doc-page" data-neyvia-notebook-canvas="true">
          {artifacts.length ? (
            <>
              <div className="neyvia-page-label">{artifacts.length} artifact{artifacts.length === 1 ? "" : "s"} from backend</div>
              <div className="neyvia-artifact-list" role="list">
                {artifacts.slice(0, 16).map((item, index) => (
                  <article
                    data-artifact-id={item.id || item.artifactId || index}
                    key={item.id || item.artifactId || `artifact-${index}`}
                    role="listitem"
                  >
                    <span>{item.kind || item.type || "artifact"}</span>
                    <strong>{item.title || item.name || item.path || item.id || "Untitled artifact"}</strong>
                    <p>{item.summary || item.detail || item.status || "Reported by capability backend."}</p>
                  </article>
                ))}
              </div>
            </>
          ) : (
            <>
              <div className="neyvia-page-label">No artifact selected</div>
              <h3>Open a source to begin</h3>
              <p>
                Drop a PDF or DOCX, or ask Chat to plan a manuscript revise. The UI will not invent extracted text,
                redlines, or OCR results until the backend returns them.
              </p>
              <p className="neyvia-empty-hint">
                Required empty state: {lineage?.requiredEmptyStates?.noArtifacts || "Allow prompt-only planning; do not invent a selected file."}
              </p>
            </>
          )}
        </article>
      </div>
    </section>
  );
}

/**
 * Lab surface — code, models, devices, 3D, media stage.
 * Shows only backend-reported twins, authored tools, and runs — never invents live adapters.
 */
export function NeyviaLabSurface({ onRequestAction, onSetSurface, onOpenPanel, requestedTab }) {
  const [state, setState] = useState("loading");
  const [snapshot, setSnapshot] = useState(null);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const data = await callNeyvia("get_capability_os_snapshot_command", {});
        if (!active) return;
        setSnapshot(data);
        setState("ready");
      } catch {
        if (active) setState("unavailable");
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const adapters = asList(snapshot?.adapters || snapshot?.adapterSummary?.rows);
  const twins = asList(snapshot?.computerUseTwins?.specs || snapshot?.computerUseTwins);
  const authored = asList(snapshot?.authoredTools?.tools || snapshot?.authoredTools);
  const runs = asList(snapshot?.runs);
  const availableCount = adapters.filter(row => row?.available || row?.state === "available").length;
  const reportedCount = availableCount + twins.length + authored.length + runs.length;

  return (
    <section
      aria-label="Lab"
      className="neyvia-shell-surface neyvia-lab-surface"
      data-a11y-region="neyvia-lab"
      data-neyvia-motion-target="lab"
      data-neyvia-surface-panel="lab"
      id="neyvia-surface-panel-lab"
    >
      <header className="neyvia-surface-head">
        <div>
          <span className="neyvia-surface-eyebrow"><FlaskConical aria-hidden="true" size={14} /> Lab</span>
          <h2>Stage runtime</h2>
          <p>Code, models, devices, 3D, and media share one stage. Adapters must be backend-verified before execution.</p>
        </div>
        <div className="neyvia-surface-head-actions">
          <button
            data-neyvia-lab-action="harnesses"
            onClick={() => onSetSurface?.("harnesses")}
            type="button"
          >
            <SquareTerminal aria-hidden="true" size={14} /> Harnesses
          </button>
          <button
            data-neyvia-lab-action="refresh"
            onClick={() => onRequestAction?.("neyvia:lab:refresh")}
            type="button"
          >
            Refresh adapters
          </button>
        </div>
      </header>

      {state === "unavailable" ? (
        <CapabilityContractBanner
          state="unavailable"
          message="Lab snapshot not connected. Stage stays idle — no fake devices or scenes."
        />
      ) : null}

      <div className="neyvia-lab-stage" data-lab-state={state}>
        <div className="neyvia-lab-viewport">
          <Beaker aria-hidden="true" size={28} />
          <strong>{state === "ready" ? "Stage ready" : state === "loading" ? "Connecting…" : "Not connected"}</strong>
          <p>
            {state === "ready"
              ? `${reportedCount} backend-reported row${reportedCount === 1 ? "" : "s"} · ${availableCount} adapter${availableCount === 1 ? "" : "s"} marked available · ${twins.length} twin${twins.length === 1 ? "" : "s"} · ${authored.length} authored tool${authored.length === 1 ? "" : "s"} · ${runs.length} run${runs.length === 1 ? "" : "s"}`
              : "Open a capability pack or connect an adapter session to populate this viewport."}
          </p>
          <div className="neyvia-lab-actions">
            <button
              onClick={() => {
                onSetSurface?.("images");
                onRequestAction?.("lab:open-images", {});
              }}
              type="button"
            >
              <Palette aria-hidden="true" size={14} /> Image Playground tool
            </button>
            <button
              data-neyvia-lab-action="personal-mesh"
              onClick={() => onOpenPanel?.("personal-mesh")}
              type="button"
            >
              <Network aria-hidden="true" size={14} /> Personal Mesh
            </button>
            <button
              data-neyvia-lab-action="office-suite"
              onClick={() => onOpenPanel?.("office-suite")}
              type="button"
            >
              <FileType aria-hidden="true" size={14} /> Office Suite
            </button>
            <button
              data-neyvia-lab-action="marketplace"
              onClick={() => onOpenPanel?.("marketplace")}
              type="button"
            >
              <PackageOpen aria-hidden="true" size={14} /> Marketplace
            </button>
          </div>
        </div>
        <aside aria-label="Lab lineage">
          <h3>Lineage</h3>
          <p>Source → transform → result receipts appear here after a real run.</p>
          <ul>
            {twins.slice(0, 4).map((item, index) => (
              <li key={item.id || item.specId || `twin-${index}`}>
                <span data-tone="neutral">Twin</span> {item.name || item.title || item.id || "Computer-use twin"}
              </li>
            ))}
            {authored.slice(0, 4).map((item, index) => (
              <li key={item.id || item.toolId || `tool-${index}`}>
                <span data-tone="neutral">Tool</span> {item.name || item.title || item.id || "Authored tool"}
              </li>
            ))}
            {!twins.length && !authored.length ? (
              <>
                <li><span data-tone="neutral">Idle</span> No active stage run</li>
                <li><span data-tone="neutral">Proof</span> Waiting for telemetry</li>
              </>
            ) : null}
          </ul>
        </aside>
      </div>
      <NeyviaLabEvidencePanel onRequestAction={onRequestAction} requestedTab={requestedTab} />
    </section>
  );
}

/**
 * Library surface — capability packs from backend catalog + Settings entry.
 */
export function NeyviaLibrarySurface({
  onRequestAction,
  onSetSurface,
  onOpenPanel,
  toolAvailability = null,
  availabilityFilter = "wave1",
  onAvailabilityFilterChange,
}) {
  const [state, setState] = useState("loading");
  const [query, setQuery] = useState("");
  const [rows, setRows] = useState([]);
  const [contract, setContract] = useState(null);
  const [suiteFilter, setSuiteFilter] = useState(availabilityFilter);

  useEffect(() => {
    setSuiteFilter(availabilityFilter);
  }, [availabilityFilter]);

  const refresh = async (nextQuery = query) => {
    setState("loading");
    try {
      const [uiContract, search] = await Promise.all([
        callNeyvia("get_capability_ui_contract_command", {}),
        callNeyvia("search_capabilities_command", {
          query: nextQuery.trim() || "pack",
          limit: 24,
          includeUnavailable: true,
        }),
      ]);
      setContract(uiContract);
      setRows(asList(search?.results || search?.capabilities || search?.items));
      setState("ready");
    } catch {
      setRows([]);
      setState("unavailable");
    }
  };

  useEffect(() => {
    const timer = window.setTimeout(() => refresh(query), query ? 200 : 0);
    return () => window.clearTimeout(timer);
  }, [query]);

  const entryTiles = [
    {
      id: "settings",
      kind: "Settings",
      title: "Neyvia settings",
      detail: "Appearance, accounts, runtimes, and shell preferences.",
      action: () => onSetSurface?.("settings"),
    },
    {
      id: "templates",
      kind: "Template",
      title: "Session templates",
      detail: "Lesson, manuscript, red-team, and Lab stage starters — plan shells only.",
      action: () => {
        onOpenPanel?.("templates");
        onRequestAction?.("neyvia:library:open-templates", { status: "shell" });
      },
    },
    {
      id: "skills",
      kind: "Tool",
      title: "Skills library",
      detail: "Installed skills from the control room.",
      action: () => onSetSurface?.("skills"),
    },
    {
      id: "workflows",
      kind: "Tool",
      title: "Workflows",
      detail: "Rule sets and routing policies.",
      action: () => onSetSurface?.("rule-sets"),
    },
  ];

  return (
    <section
      aria-label="Library"
      className="neyvia-shell-surface neyvia-library-surface"
      data-a11y-region="neyvia-library"
      data-neyvia-motion-target="library"
      data-neyvia-surface-panel="library"
      id="neyvia-surface-panel-library"
    >
      <header className="neyvia-surface-head">
        <div>
          <span className="neyvia-surface-eyebrow"><Library aria-hidden="true" size={14} /> Library</span>
          <h2>Capability packs</h2>
          <p>Profession and domain packs from the Neyvia capability backend. Availability is backend truth only.</p>
        </div>
        <div className="neyvia-surface-head-actions">
          <button data-neyvia-library-settings="true" onClick={() => onSetSurface?.("settings")} type="button">
            <Settings aria-hidden="true" size={14} /> Settings
          </button>
          <button onClick={() => refresh(query)} type="button">
            <PackageOpen aria-hidden="true" size={14} /> Refresh
          </button>
        </div>
      </header>

      <label className="neyvia-library-search">
        <Search aria-hidden="true" size={14} />
        <input
          aria-label="Search capability packs"
          onChange={event => setQuery(event.target.value)}
          placeholder="Search capabilities and packs"
          type="search"
          value={query}
        />
      </label>

      {state === "unavailable" ? (
        <CapabilityContractBanner
          state="unavailable"
          message="Library not connected. Custom-pack authoring stays available as a next step once the backend is reachable."
        />
      ) : null}

      {state === "ready" && !rows.length ? (
        <CapabilityContractBanner
          state="empty"
          message={contract?.requiredEmptyStates?.noSearchResults || "No capability matched. Offer custom-pack authoring."}
        />
      ) : null}

      <div className="neyvia-library-entry-tiles" data-neyvia-library-entries="true">
        {entryTiles.map(tile => (
          <button
            data-library-kind={tile.kind.toLowerCase()}
            data-library-tile={tile.id}
            key={tile.id}
            onClick={tile.action}
            type="button"
          >
            <span>{tile.kind}</span>
            <strong>{tile.title}</strong>
            <p>{tile.detail}</p>
          </button>
        ))}
      </div>

      <NeyviaEcosystemFabricPanel onRequestAction={onRequestAction} />
      <NeyviaDomainExperiencePanel onRequestAction={onRequestAction} onSetSurface={onSetSurface} />

      {/*
        Shared capability identity: one object per capability, listed with where
        it is discovered and where it is used. A capability discoverable here and
        usable in Office or Orchestration is the same record, not a second tile
        with its own state.
      */}
      <section aria-label="Capability placement" className="neyvia-library-placement-section">
        <header className="neyvia-surface-head" style={{ marginBottom: 8 }}>
          <div>
            <span className="neyvia-surface-eyebrow">Placement</span>
            <h3 style={{ margin: "4px 0" }}>
              {registeredCapabilities().length} shared capabilities · {capabilitiesForZone("library", { role: "discover" }).length} discoverable here
            </h3>
            <p style={{ margin: 0 }}>
              Discovered in one place, used in another — without duplicating state.
            </p>
          </div>
        </header>
        <div className="neyvia-library-placement" data-neyvia-capability-placement="true">
          {registeredCapabilities().map(capability => {
            const placement = resolveCapabilityPlacement(capability.id, "library");
            return (
              <article
                className="neyvia-library-placement-row"
                data-capability-id={capability.id}
                data-capability-kind={capability.kind}
                key={capability.id}
              >
                <div>
                  <strong>{capability.label}</strong>
                  <p>{capability.summary}</p>
                </div>
                <dl>
                  <div>
                    <dt>Discover</dt>
                    <dd>
                      {capability.discoverIn.map(id => zoneMeta(id)?.label || id).join(", ") || "—"}
                    </dd>
                  </div>
                  <div>
                    <dt>Use</dt>
                    <dd>{capability.useIn.map(id => zoneMeta(id)?.label || id).join(", ") || "—"}</dd>
                  </div>
                </dl>
                {placement.allowed && capability.adapterId ? (
                  <button
                    data-capability-open={capability.id}
                    onClick={() =>
                      openNeyviaEmbeddedWorkspace({
                        adapterId: capability.adapterId,
                        title: capability.label,
                        subtitle: "Opened from Library — same capability identity",
                        presentation: placement.presentation,
                        context: { capabilityId: capability.id, zoneId: "library" },
                      })
                    }
                    type="button"
                  >
                    Open here
                  </button>
                ) : (
                  <span className="neyvia-library-placement-note">
                    {placement.allowed ? "No embedded adapter" : placement.reason}
                  </span>
                )}
              </article>
            );
          })}
        </div>
      </section>

      <section aria-label="Library file types" className="neyvia-library-files-section">
        <header className="neyvia-surface-head" style={{ marginBottom: 8 }}>
          <div>
            <span className="neyvia-surface-eyebrow">Files</span>
            <h3 style={{ margin: "4px 0" }}>Typed file icons</h3>
            <p style={{ margin: 0 }}>Presentation shells only — not loaded workspace artifacts.</p>
          </div>
        </header>
        <div className="neyvia-library-files" data-neyvia-library-files="true">
          {NEYVIA_LIBRARY_FILE_STUBS.map(file => (
            <article className="neyvia-library-file" data-file-kind={file.kind} key={file.id}>
              <NeyviaFileTypeIcon file={file} size={18} />
              <div>
                <strong>{file.name}</strong>
                <span>{file.detail}</span>
              </div>
            </article>
          ))}
        </div>
      </section>

      <section aria-label="Managed tool suite" className="neyvia-library-suite-section" data-neyvia-managed-suite="true">
        <header className="neyvia-surface-head" style={{ marginBottom: 8 }}>
          <div>
            <span className="neyvia-surface-eyebrow">Managed suite</span>
            <h3 style={{ margin: "4px 0" }}>
              {NEYVIA_MANAGED_SUITE_CATALOG.length} locked · {toolAvailability?.agentReadyCount ?? "?"} agent-ready
            </h3>
            <p style={{ margin: 0 }}>
              Live `agentReady` from suite lock. Planned/blocked stay under Upcoming — Wave-1 winners are the execute path.
            </p>
          </div>
        </header>
        <div className="neyvia-availability-filters" role="toolbar" aria-label="Suite readiness filter">
          {NEYVIA_AVAILABILITY_FILTERS.map(item => (
            <button
              aria-pressed={suiteFilter === item.id}
              className={suiteFilter === item.id ? "is-selected" : undefined}
              key={item.id}
              onClick={() => {
                setSuiteFilter(item.id);
                onAvailabilityFilterChange?.(item.id);
              }}
              type="button"
            >
              {item.label}
            </button>
          ))}
        </div>
        {groupNeyviaChatToolsByCategory(
          NEYVIA_MANAGED_SUITE_CATALOG.filter(tool =>
            tileMatchesAvailabilityFilter(tool.id, toolAvailability, suiteFilter),
          ),
        ).map(group => (
          <div className="neyvia-tools-category" data-tool-category={group.category} key={`suite-${group.category}`}>
            <header className="neyvia-tools-category-head">
              <strong>{group.label}</strong>
              <span>{group.tools.length}</span>
            </header>
            <div className="neyvia-tools-grid neyvia-library-suite-grid" role="list">
              {group.tools.map(tool => {
                const visual = getNeyviaToolVisual(tool.id);
                const availability = resolveTileAvailability(tool.id, toolAvailability);
                return (
                  <button
                    className={`${visual.animationClass}${availability.agentReady ? " is-agent-ready" : " is-demoted"}`}
                    data-agent-ready={availability.agentReady ? "true" : "false"}
                    data-availability-tier={availability.tier}
                    data-stub={availability.agentReady ? "false" : "true"}
                    data-tool-id={tool.id}
                    key={tool.id}
                    onClick={() =>
                      onRequestAction?.(`neyvia:tool:${tool.id}`, {
                        toolId: tool.id,
                        suiteToolId: tool.id,
                        status: availability.agentReady ? "agent_ready" : "not_connected",
                        agentReady: availability.agentReady,
                        tier: availability.tier,
                      })
                    }
                    role="listitem"
                    type="button"
                  >
                    <span className="neyvia-tools-grid-icon" aria-hidden="true">
                      <NeyviaToolIcon size={14} toolId={tool.id} />
                    </span>
                    <strong>{tool.label}</strong>
                    <em data-tone={availability.agentReady ? "good" : "neutral"}>{availability.badge}</em>
                  </button>
                );
              })}
            </div>
          </div>
        ))}
        <div className="neyvia-app-icon-paths" data-neyvia-app-icons="true">
          <strong>Neyvia app icon paths</strong>
          <code>{NEYVIA_APP_ICON_PATHS.svg}</code>
          <code>{NEYVIA_APP_ICON_PATHS.png}</code>
          <code>{NEYVIA_APP_ICON_PATHS.brandDoc}</code>
          <code>{NEYVIA_APP_ICON_PATHS.brandRefs}</code>
          <code>{NEYVIA_APP_ICON_PATHS.reactMark}</code>
        </div>
      </section>

      <div className="neyvia-library-grid" role="list">        {rows.map(row => {
          const id = row.id || row.capabilityId || row.packId || row.name;
          const available = row.available !== false && row.state !== "unavailable";
          const visual = getNeyviaToolVisual(id);
          return (
            <article
              className={visual.animationClass}
              data-available={available ? "true" : "false"}
              data-tool-id={id}
              key={id}
              role="listitem"
            >
              <span className="neyvia-library-cap-icon" aria-hidden="true">
                <NeyviaToolIcon size={14} toolId={id} />
              </span>
              <span>{row.verb || row.domain || "Capability"}</span>
              <strong>{row.label || row.name || id}</strong>
              <p>{row.summary || row.description || "No description reported."}</p>
              <em aria-label={available ? "Available" : "Unavailable"}>
                {available ? "Available" : row.state || "Unavailable"}
              </em>
              <button
                disabled={!available}
                onClick={() => onRequestAction?.("neyvia:library:describe", { capabilityId: id })}
                type="button"
              >
                Inspect
              </button>
            </article>
          );
        })}
        {state === "loading" ? <p className="neyvia-empty-hint">Searching catalog…</p> : null}
      </div>
    </section>
  );
}

function wrapNeyviaPanelChrome({
  embedded = false,
  title,
  subtitle,
  onClose,
  children,
  wide = false,
  panelId = "default",
}) {
  if (embedded) {
    return (
      <div
        className={`neyvia-embedded-panel ${wide ? "is-wide" : ""}`}
        data-neyvia-embedded-panel={panelId}
      >
        {subtitle ? <p className="neyvia-embedded-panel-sub">{subtitle}</p> : null}
        {children}
      </div>
    );
  }
  return (
    <NeyviaOverlayShell onClose={onClose} panelId={panelId} subtitle={subtitle} title={title} wide={wide}>
      {children}
    </NeyviaOverlayShell>
  );
}

function NeyviaOverlayShell({ title, subtitle, onClose, children, wide = false, panelId = "default" }) {
  const dialogRef = useRef(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;
  const enterClass = neyviaPanelEnterClass(panelId);

  useEffect(() => {
    const returnTarget = document.activeElement;
    const focusableSelector =
      'button:not(:disabled), [href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])';
    const firstFocusable = dialogRef.current?.querySelector(focusableSelector);
    firstFocusable?.focus();
    const handleKeyDown = event => {
      if (event.key === "Escape") {
        event.preventDefault();
        onCloseRef.current?.();
        return;
      }
      if (event.key !== "Tab") return;
      const focusable = [...(dialogRef.current?.querySelectorAll(focusableSelector) || [])].filter(
        node => !(node instanceof HTMLElement && node.classList.contains("neyvia-overlay-backdrop")),
      );
      if (!focusable.length) {
        event.preventDefault();
        dialogRef.current?.focus();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      if (returnTarget instanceof HTMLElement && document.contains(returnTarget)) {
        returnTarget.focus();
      }
    };
  }, []);

  return (
    <div
      aria-labelledby="neyvia-overlay-title"
      aria-modal="true"
      className={`neyvia-overlay ${wide ? "is-wide" : ""}`}
      data-neyvia-overlay="true"
      data-neyvia-panel={panelId}
      role="presentation"
    >
      <button aria-label="Close overlay backdrop" className="neyvia-overlay-backdrop" onClick={onClose} type="button" />
      <div
        aria-modal="true"
        className={`neyvia-overlay-card ${enterClass}`}
        data-neyvia-panel-enter={panelId}
        ref={dialogRef}
        role="dialog"
        tabIndex={-1}
      >
        <header>
          <div>
            <h2 id="neyvia-overlay-title">{title}</h2>
            {subtitle ? <p>{subtitle}</p> : null}
          </div>
          <button aria-label="Close" onClick={onClose} type="button">
            <X aria-hidden="true" size={16} />
          </button>
        </header>
        <div className="neyvia-overlay-body">{children}</div>
      </div>
    </div>
  );
}

/**
 * Chat tools catalog — live agentReady badges; planned/blocked demoted behind Upcoming.
 */
export function NeyviaChatToolsPanel({
  open = false,
  onClose,
  onOpenPanel,
  onSetSurface,
  onRequestAction,
  toolAvailability = null,
  availabilityFilter = "wave1",
  onAvailabilityFilterChange,
  embedded = false,
}) {
  const [filter, setFilter] = useState(availabilityFilter);
  useEffect(() => {
    if (open) setFilter(availabilityFilter);
  }, [open, availabilityFilter]);

  if (!open) return null;

  const setNextFilter = next => {
    setFilter(next);
    onAvailabilityFilterChange?.(next);
  };

  const visible = NEYVIA_CHAT_TOOL_CATALOG.filter(tool =>
    tileMatchesAvailabilityFilter(tool.id, toolAvailability, filter),
  );
  const groups = groupNeyviaChatToolsByCategory(visible);
  const readyCount = toolAvailability?.agentReadyCount;
  const connection = toolAvailability?.connectionState || "idle";

  return wrapNeyviaPanelChrome({
    embedded,
    onClose,
    panelId: "tools",
    subtitle: `${visible.length} shown · ${NEYVIA_CHAT_TOOL_CATALOG.length} catalog · ${Number.isFinite(readyCount) ? readyCount : "?"} agent-ready from suite lock. Planned tools stay in Upcoming — never equal to executors.`,
    title: "Session tools",
    wide: true,
    children: (
      <div className="neyvia-tools-catalog" data-neyvia-chat-tools="true" data-availability={connection}>
        <div className="neyvia-availability-filters" role="toolbar" aria-label="Tool readiness filter">
          {NEYVIA_AVAILABILITY_FILTERS.map(item => (
            <button
              aria-pressed={filter === item.id}
              className={filter === item.id ? "is-selected" : undefined}
              key={item.id}
              onClick={() => setNextFilter(item.id)}
              type="button"
            >
              {item.label}
            </button>
          ))}
        </div>
        {connection === "unavailable" ? (
          <CapabilityContractBanner
            state="unavailable"
            message="Suite readiness not connected. Tiles stay demoted — no fake agent-ready badges."
          />
        ) : null}
        {connection === "ready" && filter === "ready" && !visible.length ? (
          <CapabilityContractBanner
            state="empty"
            message="No agent-ready managed tools reported. Wave-1 winners (Pandoc / LibreOffice) appear when the suite lock marks them verified + healthy."
          />
        ) : null}
        {groups.map(group => (
          <section
            aria-label={group.label}
            className="neyvia-tools-category"
            data-tool-category={group.category}
            key={group.category}
          >
            <header className="neyvia-tools-category-head">
              <strong>{group.label}</strong>
              <span>{group.tools.length}</span>
            </header>
            <div className="neyvia-tools-grid" role="list">
              {group.tools.map(tool => {
                const visual = getNeyviaToolVisual(tool.id);
                const availability = resolveTileAvailability(tool.id, toolAvailability);
                const demoted = !availability.agentReady;
                return (
                  <button
                    className={`${visual.animationClass}${demoted ? " is-demoted" : " is-agent-ready"}`}
                    data-availability-tier={availability.tier}
                    data-agent-ready={availability.agentReady ? "true" : "false"}
                    data-stub={demoted ? "true" : "false"}
                    data-tool-id={tool.id}
                    key={tool.id}
                    onClick={() => {
                      if (tool.surface) {
                        onSetSurface?.(tool.surface);
                        onClose?.();
                        return;
                      }
                      if (tool.panel && tool.panel !== "tools" && demoted) {
                        onOpenPanel?.(tool.panel);
                        return;
                      }
                      onRequestAction?.(`neyvia:tool:${tool.id}`, {
                        toolId: tool.id,
                        suiteToolId: availability.toolId.startsWith("tool.") ? availability.toolId : undefined,
                        status: availability.agentReady ? "agent_ready" : "not_connected",
                        agentReady: availability.agentReady,
                        tier: availability.tier,
                      });
                    }}
                    role="listitem"
                    type="button"
                  >
                    <span className="neyvia-tools-grid-icon" aria-hidden="true">
                      <NeyviaToolIcon size={16} toolId={tool.id} />
                    </span>
                    <strong>{tool.label}</strong>
                    <span>{tool.detail}</span>
                    <em data-tone={availability.agentReady ? "good" : "neutral"}>{availability.badge}</em>
                  </button>
                );
              })}
            </div>
          </section>
        ))}
      </div>
    ),
  });
}

/**
 * Sources / citations panel — empty until backend returns provenance.
 */
export function NeyviaSourcesCitationsPanel({ open = false, onClose, sources = [], embedded = false }) {
  const rows = asList(sources);
  if (!open) return null;

  return wrapNeyviaPanelChrome({
    embedded,
    onClose,
    panelId: "sources",
    subtitle: "Citations and confidence scores render only from backend provenance — never invented here.",
    title: "Sources & citations",
    children: (
      <div className="neyvia-sources-panel" data-neyvia-sources="true">
        {rows.length ? (
          <ul>
            {rows.map((row, index) => (
              <li key={row.id || row.url || row.title || index}>
                <strong>{row.title || row.label || row.url || "Source"}</strong>
                <span>{row.detail || row.publisher || row.kind || "Reported by backend"}</span>
                {row.confidence != null ? <em>Confidence {Math.round(Number(row.confidence) * 100)}%</em> : null}
              </li>
            ))}
          </ul>
        ) : (
          <CapabilityContractBanner
            state="unavailable"
            message="No sources attached. Answers will not show fake citations until the backend returns provenance."
          />
        )}
      </div>
    ),
  });
}

function NeyviaOperationField({ field, value, onChange }) {
  const schema = field?.schema || {};
  const label = operationFieldLabel(field?.key);
  const displayValue =
    value == null
      ? ""
      : typeof value === "object"
        ? JSON.stringify(value)
        : String(value);
  const hint = [
    Number.isFinite(schema.minimum) ? `min ${schema.minimum}` : null,
    Number.isFinite(schema.maximum) ? `max ${schema.maximum}` : null,
  ].filter(Boolean).join(" · ");

  let control;
  if (Array.isArray(schema.enum)) {
    control = (
      <select
        aria-label={label}
        onChange={event => onChange(event.target.value)}
        required={field.required}
        value={displayValue}
      >
        {!field.required ? <option value="">Use default</option> : null}
        {schema.enum.map(option => (
          <option key={String(option)} value={String(option)}>{String(option)}</option>
        ))}
      </select>
    );
  } else if (schema.type === "boolean") {
    control = (
      <select
        aria-label={label}
        onChange={event => onChange(event.target.value)}
        required={field.required}
        value={displayValue}
      >
        <option value="">Use default</option>
        <option value="true">Yes</option>
        <option value="false">No</option>
      </select>
    );
  } else if (schema.type === "array" || schema.type === "object") {
    control = (
      <textarea
        aria-label={label}
        onChange={event => onChange(event.target.value)}
        placeholder={schema.type === "array" ? '["value"]' : '{"key":"value"}'}
        required={field.required}
        rows={3}
        value={displayValue}
      />
    );
  } else {
    const pathLike = /path$/i.test(field.key);
    control = (
      <input
        aria-label={label}
        inputMode={["integer", "number"].includes(schema.type) ? "numeric" : undefined}
        max={schema.maximum}
        min={schema.minimum}
        onChange={event => onChange(event.target.value)}
        placeholder={pathLike ? "Choose or enter a workspace path" : field.required ? "Required" : "Use default"}
        required={field.required}
        step={schema.type === "integer" ? 1 : schema.type === "number" ? "any" : undefined}
        type={["integer", "number"].includes(schema.type) ? "number" : "text"}
        value={displayValue}
      />
    );
  }

  return (
    <label className="neyvia-plan-operation-field">
      <span>
        {label}
        {field.required ? <em>Required</em> : null}
      </span>
      {control}
      {hint ? <small>{hint}</small> : null}
    </label>
  );
}

/**
 * Capability plan sheet — plan → approve → execute for Wave-1 / agent-ready only.
 * Never invents success; surfaces backend status (approval_required, tool_not_ready, etc.).
 */
export function NeyviaCapabilityPlanSheet({
  open = false,
  onClose,
  onRequestAction,
  planContext = null,
}) {
  const [state, setState] = useState("idle");
  const [plan, setPlan] = useState(null);
  const [toolDescribe, setToolDescribe] = useState(null);
  const [lastResult, setLastResult] = useState(null);
  const [selectedOperationId, setSelectedOperationId] = useState("");
  const [operationArguments, setOperationArguments] = useState({});
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return undefined;
    let active = true;
    setState("loading");
    setLastResult(null);
    setToolDescribe(null);
    setSelectedOperationId("");
    setOperationArguments({});
    (async () => {
      try {
        const goal =
          planContext?.goal ||
          (planContext?.capabilityId
            ? `Plan capability ${planContext.capabilityId}`
            : planContext?.suiteToolId || planContext?.toolId
              ? `Plan managed tool ${planContext.suiteToolId || planContext.toolId}`
              : "");
        const [contract, planned, described] = await Promise.all([
          callNeyvia("get_capability_ui_contract_command", {}),
          goal
            ? callNeyvia("plan_capability_run_command", {
                goal,
                maxCapabilities: 4,
                permissionMode: "workspace_safe",
                ...(planContext?.capabilityId ? { domains: [] } : {}),
              }).catch(() => null)
            : Promise.resolve(null),
          planContext?.suiteToolId || (String(planContext?.toolId || "").startsWith("tool.") ? planContext.toolId : "")
            ? callNeyvia("describe_tool_suite_command", {
                toolId: planContext.suiteToolId || planContext.toolId,
              }).catch(() => null)
            : Promise.resolve(null),
        ]);
        if (!active) return;
        setPlan(planned || contract);
        setToolDescribe(described);
        const describedOperations = asList(described?.operations);
        const preferredOperation =
          describedOperations.find(operation => operation?.supportsPreview)
          || describedOperations.find(operation =>
            asList(operation?.inputSchema?.required).length > 0,
          )
          || describedOperations[0]
          || null;
        setSelectedOperationId(preferredOperation?.operationId || "");
        setOperationArguments(operationInitialArguments(preferredOperation));
        setState(planned || described || contract ? "ready" : "unavailable");
      } catch {
        if (active) {
          setPlan(null);
          setToolDescribe(null);
          setState("unavailable");
        }
      }
    })();
    return () => {
      active = false;
    };
  }, [open, planContext]);

  if (!open) return null;

  const agentReady = toolDescribe?.agentReady === true || planContext?.agentReady === true;
  const operations = asList(toolDescribe?.operations);
  const selectedOperation =
    operations.find(operation => operation?.operationId === selectedOperationId)
    || operations[0]
    || null;
  const argumentFields = operationArgumentFields(selectedOperation);
  const capabilities = asList(plan?.capabilities || plan?.candidates);
  const canApprove =
    state === "ready"
    && ((agentReady && Boolean(selectedOperation)) || capabilities.length > 0)
    && !busy;

  return (
    <NeyviaOverlayShell
      onClose={onClose}
      panelId="plan"
      subtitle="Plan → approve → execute. Wave-1 agent-ready tools only; backend status is shown raw — never invent success."
      title="Capability plan"
      wide
    >
      <div className="neyvia-plan-sheet" data-neyvia-plan-sheet="true" data-agent-ready={agentReady ? "true" : "false"}>
        {state === "loading" ? <CapabilityContractBanner state="loading" message="Planning with capability backend…" /> : null}
        {state === "unavailable" ? (
          <CapabilityContractBanner
            state="unavailable"
            message="Plan not connected. Neyvia will not invent tools, costs, or permissions."
          />
        ) : null}
        {state === "ready" ? (
          <>
            <div className="neyvia-plan-grid">
              <article>
                <span>Target</span>
                <strong>
                  {planContext?.suiteToolId ||
                    planContext?.capabilityId ||
                    planContext?.toolId ||
                    plan?.schema ||
                    "capability plan"}
                </strong>
              </article>
              <article>
                <span>Readiness</span>
                <strong>
                  {toolDescribe
                    ? toolDescribe.agentReady
                      ? "agentReady"
                      : `${toolDescribe.state || "unknown"} · not agent-ready`
                    : plan?.planId
                      ? "plan returned"
                      : "contract only"}
                </strong>
              </article>
              <article>
                <span>Operations</span>
                <strong>{operations.length ? operations.map(op => op.operationId || op.name).join(", ") : "none deferred/listed"}</strong>
              </article>
              <article>
                <span>Expected proof</span>
                <strong>Tool receipt · lineage · limitations</strong>
              </article>
            </div>
            {capabilities.length ? (
              <ul className="neyvia-plan-capability-list">
                {capabilities.slice(0, 6).map((row, index) => (
                  <li key={row.capabilityId || row.id || index}>
                    <strong>{row.label || row.name || row.capabilityId || row.id}</strong>
                    <span>{row.summary || row.adapter || row.status || "Candidate from plan"}</span>
                  </li>
                ))}
              </ul>
            ) : null}
            {agentReady && operations.length ? (
              <section
                aria-label="Managed tool operation"
                className="neyvia-plan-operation-form"
                data-neyvia-operation-form="true"
              >
                <header>
                  <div>
                    <span>Operation</span>
                    <strong>{selectedOperation?.name || selectedOperation?.operationId}</strong>
                  </div>
                  <select
                    aria-label="Managed tool operation"
                    onChange={event => {
                      const nextId = event.target.value;
                      const nextOperation = operations.find(operation => operation?.operationId === nextId);
                      setSelectedOperationId(nextId);
                      setOperationArguments(operationInitialArguments(nextOperation));
                      setLastResult(null);
                    }}
                    value={selectedOperation?.operationId || ""}
                  >
                    {operations.map(operation => (
                      <option key={operation.operationId} value={operation.operationId}>
                        {operation.name || operation.operationId}
                      </option>
                    ))}
                  </select>
                </header>
                {selectedOperation?.description ? <p>{selectedOperation.description}</p> : null}
                {argumentFields.required.length ? (
                  <div className="neyvia-plan-operation-fields" data-field-group="required">
                    {argumentFields.required.map(field => (
                      <NeyviaOperationField
                        field={field}
                        key={field.key}
                        onChange={value =>
                          setOperationArguments(current => ({ ...current, [field.key]: value }))
                        }
                        value={operationArguments[field.key]}
                      />
                    ))}
                  </div>
                ) : (
                  <p className="neyvia-plan-operation-empty">
                    This operation needs no required input. Optional limits remain available below.
                  </p>
                )}
                {argumentFields.optional.length ? (
                  <details className="neyvia-plan-operation-optional">
                    <summary>Optional controls</summary>
                    <div className="neyvia-plan-operation-fields" data-field-group="optional">
                      {argumentFields.optional.map(field => (
                        <NeyviaOperationField
                          field={field}
                          key={field.key}
                          onChange={value =>
                            setOperationArguments(current => ({ ...current, [field.key]: value }))
                          }
                          value={operationArguments[field.key]}
                        />
                      ))}
                    </div>
                  </details>
                ) : null}
              </section>
            ) : null}
            <CapabilityContractBanner
              state={agentReady ? "ready" : "unavailable"}
              message={
                agentReady
                  ? "Agent-ready managed tool. Approve requests execute with workspace_safe permissions; missing inputs return backend invalid_arguments — not a fake success."
                  : "Not agent-ready. Approve will still ask the backend and surface tool_not_ready / delegation_required / adapter_required honestly."
              }
            />
            {lastResult ? (
              <CapabilityContractBanner
                state={lastResult.ok ? "ready" : "unavailable"}
                message={`Last backend status: ${lastResult.status || (lastResult.ok ? "ok" : "failed")}${lastResult.summary ? ` — ${lastResult.summary}` : ""}`}
              />
            ) : null}
          </>
        ) : null}
        <div className="neyvia-plan-actions">
          <button onClick={onClose} type="button">Modify</button>
          <button
            className="primary"
            disabled={!canApprove}
            onClick={async () => {
              const checked = selectedOperation
                ? validateAndCoerceOperationArguments(selectedOperation, operationArguments)
                : { ok: true, arguments: {}, errors: {} };
              if (!checked.ok) {
                const summary = Object.values(checked.errors).join(" ");
                setLastResult({ ok: false, status: "invalid_arguments", summary });
                return;
              }
              setBusy(true);
              try {
                const result = await onRequestAction?.("neyvia:plan:approve-requested", {
                  ...planContext,
                  planId: plan?.planId,
                  plan,
                  toolDescribe,
                  agentReady,
                  operationId: selectedOperation?.operationId,
                  arguments: checked.arguments,
                  approvedPermissions: asList(selectedOperation?.permissions),
                  status: agentReady ? "approve_execute" : "approve_probe",
                });
                if (result && typeof result === "object") {
                  setLastResult(result);
                }
              } finally {
                setBusy(false);
              }
            }}
            type="button"
          >
            {busy
              ? "Working…"
              : agentReady
                ? `Approve & run ${selectedOperation?.name || "operation"}`
                : "Probe backend"}
          </button>
        </div>
      </div>
    </NeyviaOverlayShell>
  );
}

/**
 * Specialist roster — orchestration / Agent Live crew shell.
 */
export function NeyviaSpecialistRosterPanel({ open = false, onClose, onSetSurface }) {
  const [query, setQuery] = useState("");
  const [assignments, setAssignments] = useState({});
  const [error, setError] = useState("");
  const specialists = useMemo(
    () => [
      { id: "researcher", label: "Researcher", brief: "Finds and synthesizes sources.", status: "standby" },
      { id: "analyst", label: "Data Analyst", brief: "Interprets tables and builds evidence.", status: "standby" },
      { id: "writer", label: "Writer", brief: "Drafts narrative with citation hooks.", status: "standby" },
      { id: "auditor", label: "Fact Checker", brief: "Verifies claims against proof.", status: "standby" },
      { id: "operator", label: "Operator", brief: "Mission lead — approvals and handoffs.", status: "standby" },
    ].filter(row => !query.trim() || `${row.label} ${row.brief}`.toLowerCase().includes(query.trim().toLowerCase())),
    [query],
  );

  useEffect(() => {
    if (!open) return;
    setError("");
  }, [open]);

  if (!open) return null;

  const requestAssignment = async specialist => {
    setError("");
    setAssignments(current => ({
      ...current,
      [specialist.id]: { status: "working" },
    }));
    try {
      const conversation = await callNeyvia("create_neyvia_conversation_command", {
        kind: "orchestration",
        title: `${specialist.label} assignment`,
        titleMode: "automatic",
      });
      const nodeId = `agent_${conversation.conversationId}_${specialist.id}`;
      const graph = await callNeyvia("create_neyvia_orchestration_plan_command", {
        conversationId: conversation.conversationId,
        maxParallel: 1,
        tasks: [
          {
            id: nodeId,
            title: specialist.label,
            objective: specialist.brief,
            runtime: "hermes",
            capabilities: [`role:${specialist.id}`, "mcp:universal"],
            assignedScope: [`role:${specialist.id}`],
            dependencies: [],
          },
        ],
      });
      const node = asList(graph?.nodes).find(item => item.nodeId === nodeId) || asList(graph?.nodes)[0];
      setAssignments(current => ({
        ...current,
        [specialist.id]: {
          status: node?.status || "queued",
          lifecycleStage: node?.lifecycleStage || "requested",
          conversationId: conversation.conversationId,
          nodeId: node?.nodeId || nodeId,
        },
      }));
    } catch (nextError) {
      setAssignments(current => ({
        ...current,
        [specialist.id]: { status: "failed" },
      }));
      setError(nextError instanceof Error ? nextError.message : "Specialist assignment could not be created");
    }
  };

  return (
    <NeyviaOverlayShell
      onClose={onClose}
      panelId="roster"
      subtitle="Specialists spin up with a join animation. Assignment stays Standby until Orchestration reports agents — no fake live crew."
      title="Specialist roster"
      wide
    >
      <div className="neyvia-roster-panel" data-neyvia-specialist-roster="true">
        <label className="neyvia-library-search">
          <Search aria-hidden="true" size={14} />
          <input
            aria-label="Search specialists"
            onChange={event => setQuery(event.target.value)}
            placeholder="Search roster"
            type="search"
            value={query}
          />
        </label>
        {error ? <CapabilityContractBanner state="unavailable" message={error} /> : null}
        <CapabilityContractBanner
          state={Object.values(assignments).some(item => item?.conversationId) ? "ready" : "idle"}
          message="Assignments create real requested constellation nodes. Execution, approvals, evidence, and completion remain in Orchestration."
        />
        <div className="neyvia-roster-grid" role="list">
          {specialists.map(row => {
            const assignment = assignments[row.id] || null;
            const working = assignment?.status === "working";
            const created = Boolean(assignment?.conversationId);
            return (
            <article data-neyvia-specialist-join="true" key={row.id} role="listitem">
              <div className="neyvia-roster-avatar" aria-hidden="true">
                <NeyviaToolIcon size={14} toolId="specialists" />
              </div>
              <div>
                <strong>{row.label}</strong>
                <p>{row.brief}</p>
              </div>
              <em data-tone={created ? "good" : assignment?.status === "failed" ? "danger" : "neutral"}>
                {working ? "creating" : assignment?.lifecycleStage || assignment?.status || row.status}
              </em>
              <button
                disabled={working}
                onClick={() => {
                  if (created) {
                    onSetSurface?.("builder");
                    onClose?.();
                    return;
                  }
                  requestAssignment(row);
                }}
                type="button"
              >
                {working ? "Creating node…" : created ? "Open Orchestration" : "Create requested node"}
              </button>
            </article>
            );
          })}
        </div>
      </div>
    </NeyviaOverlayShell>
  );
}

/**
 * PDF tool surface stub — document stage without inventing page text.
 */
export function NeyviaPdfToolPanel({ open = false, onClose, onRequestAction, embedded = false }) {
  const [pdfState, setPdfState] = useState("opening");

  useEffect(() => {
    if (!open) {
      setPdfState("idle");
      return undefined;
    }
    setPdfState("opening");
    const timer = window.setTimeout(() => setPdfState("idle"), 420);
    return () => window.clearTimeout(timer);
  }, [open]);

  if (!open) return null;

  return wrapNeyviaPanelChrome({
    embedded,
    onClose,
    panelId: "pdf",
    subtitle: "Maps to document.pdf-analysis / pdf.pdftotext / tool.tesseract. No invented page text.",
    title: "PDF Reader",
    wide: true,
    children: (
      <div className="neyvia-pdf-tool" data-neyvia-pdf-tool="true" data-pdf-state={pdfState}>
        <aside>
          <strong>Outline</strong>
          <p>Empty until a document artifact is selected.</p>
          <NeyviaToolCallChip phase={pdfState === "opening" ? "open" : "idle"} toolId="pdf" />
        </aside>
        <article>
          <div className="neyvia-page-label neyvia-pdf-idle-mark">
            <NeyviaToolIcon size={18} toolId="pdf" /> No PDF selected
          </div>
          <h3>{pdfState === "opening" ? "Opening reader…" : "Document stage idle"}</h3>
          <p>
            Attach a PDF in Chat or open a Notebook source. The UI will not invent page text, OCR, or redlines.
          </p>
          <CapabilityContractBanner
            state="unavailable"
            message="PDF adapter not connected in this panel. Use capability.plan when you are ready to extract."
          />
          <button
            onClick={() => onRequestAction?.("neyvia:pdf:plan", { status: "not_connected", toolId: "document.pdf-analysis" })}
            type="button"
          >
            <NeyviaToolIcon size={14} toolId="document.pdf-analysis" /> Request PDF plan
          </button>
        </article>
      </div>
    ),
  });
}

/**
 * Honest capability stub panel (research / translate / grammar) — unique icon + motion, no fake success.
 */
export function NeyviaCapabilityStubPanel({
  open = false,
  onClose,
  toolId = "research",
  panelId = "research",
  title = "Capability",
  detail = "Not connected.",
  onRequestAction,
  embedded = false,
}) {
  if (!open) return null;
  const visual = getNeyviaToolVisual(toolId);
  return wrapNeyviaPanelChrome({
    embedded,
    onClose,
    panelId,
    subtitle: `${visual.labels?.idle || title} stays a candidate until the capability backend reports a handler.`,
    title,
    children: (
      <div className={`neyvia-capability-stub ${visual.animationClass}`} data-neyvia-capability-stub={toolId}>
        <div className="neyvia-capability-stub-hero">
          <NeyviaToolIcon size={28} toolId={toolId} />
          <strong>{neyviaToolPhaseLabel(toolId, "idle")}</strong>
          <p>{detail}</p>
          <NeyviaToolCallChip phase="idle" toolId={toolId} />
        </div>
        <CapabilityContractBanner
          state="unavailable"
          message="Honest stub — no fake running/success state. Request a plan when the backend is ready."
        />
        <button
          onClick={() => onRequestAction?.(`neyvia:tool:${toolId}`, { toolId, status: "not_connected" })}
          type="button"
        >
          Request plan
        </button>
      </div>
    ),
  });
}

/**
 * 3D / scene tool stub — Lab companion drawer.
 */
export function NeyviaScene3dToolPanel({ open = false, onClose, onSetSurface, onRequestAction }) {
  if (!open) return null;

  return (
    <NeyviaOverlayShell
      onClose={onClose}
      panelId="scene"
      subtitle="Maps to three-d.blender-scene / tool.blender. Lab stays idle rather than show a fake mesh."
      title="3D / Scene tool"
      wide
    >
      <div className="neyvia-scene-tool neyvia-tool-anim-scene" data-neyvia-scene-tool="true">
        <div className="neyvia-lab-viewport">
          <NeyviaToolIcon size={28} toolId="scene" />
          <strong>Not connected</strong>
          <p>No scene adapter session. Object→Design and CAD tiles stay stubs until adapters report.</p>
          <NeyviaToolCallChip phase="idle" toolId="object-to-design" />
        </div>
        <div className="neyvia-plan-actions">
          <button onClick={() => { onSetSurface?.("lab"); onClose?.(); }} type="button">
            <FlaskConical aria-hidden="true" size={14} /> Open Lab
          </button>
          <button
            className="primary"
            onClick={() => onRequestAction?.("neyvia:scene:plan", { status: "not_connected", toolId: "three-d.blender-scene" })}
            type="button"
          >
            <NeyviaToolIcon size={14} toolId="three-d.blender-scene" /> Request stage plan
          </button>
        </div>
      </div>
    </NeyviaOverlayShell>
  );
}

/**
 * Folders / organization stub — mockup session hierarchy without inventing contents.
 */
export function NeyviaFoldersPanel({ open = false, onClose }) {
  if (!open) return null;

  return (
    <NeyviaOverlayShell
      onClose={onClose}
      panelId="folders"
      subtitle="Organize chats, orchestrations, and notebooks. Folder contents appear only when the backend reports them."
      title="Folders"
    >
      <div className="neyvia-folders-panel" data-neyvia-folders="true">
        <CapabilityContractBanner
          state="unavailable"
          message="Folders not connected. No sample Strategy/Research trees are shown as real workspace data."
        />
        <ul className="neyvia-folders-shell">
          {["Strategy", "Research", "Work", "Archive"].map(name => (
            <li key={name}>
              <strong>{name}</strong>
              <span>0 items · not synced</span>
            </li>
          ))}
        </ul>
      </div>
    </NeyviaOverlayShell>
  );
}

/**
 * Cmd+K command palette — surfaces, tools, packs, templates. Local catalog + optional backend search.
 */
export function NeyviaCommandPalette({
  open = false,
  onClose,
  onOpenPanel,
  onSetSurface,
  onRequestAction,
}) {
  const [query, setQuery] = useState("");
  const [backendRows, setBackendRows] = useState([]);
  const [backendState, setBackendState] = useState("idle");
  const inputRef = useRef(null);

  useEffect(() => {
    if (!open) {
      setQuery("");
      setBackendRows([]);
      setBackendState("idle");
      return undefined;
    }
    const timer = window.setTimeout(() => inputRef.current?.focus(), 30);
    return () => window.clearTimeout(timer);
  }, [open]);

  useEffect(() => {
    if (!open || !query.trim()) {
      setBackendRows([]);
      setBackendState(query.trim() ? "idle" : "idle");
      return undefined;
    }
    let active = true;
    setBackendState("loading");
    const timer = window.setTimeout(async () => {
      try {
        const search = await callNeyvia("search_capabilities_command", {
          query: query.trim(),
          limit: 8,
          includeUnavailable: true,
        });
        if (!active) return;
        setBackendRows(asList(search?.results || search?.capabilities || search?.items));
        setBackendState("ready");
      } catch {
        if (!active) return;
        setBackendRows([]);
        setBackendState("unavailable");
      }
    }, 180);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [open, query]);

  const localRows = useMemo(() => {
    const q = query.trim().toLowerCase();
    const surfaces = NEYVIA_SHELL_SURFACES.map(item => ({
      id: `surface:${item.id}`,
      kind: "Surface",
      label: item.label,
      detail: `Switch to ${item.label}`,
      run: () => {
        onSetSurface?.(item.surface);
        onClose?.();
      },
    }));
    const tools = NEYVIA_CHAT_TOOL_CATALOG.slice(0, 24).map(tool => ({
      id: `tool:${tool.id}`,
      kind: "Tool",
      label: tool.label,
      detail: tool.detail,
      run: () => {
        if (tool.surface) {
          onSetSurface?.(tool.surface);
          onClose?.();
          return;
        }
        if (tool.panel && tool.panel !== "tools" && tool.panel !== "command") {
          onOpenPanel?.(tool.panel);
          return;
        }
        onRequestAction?.(`neyvia:tool:${tool.id}`, { toolId: tool.id, status: "not_connected" });
        onClose?.();
      },
    }));
    const templates = NEYVIA_SESSION_TEMPLATES.map(row => ({
      id: `template:${row.id}`,
      kind: "Template",
      label: row.title,
      detail: row.detail,
      run: () => onOpenPanel?.("templates"),
    }));
    const packs = NEYVIA_PACK_LAUNCHERS.map(row => ({
      id: `pack:${row.id}`,
      kind: "Pack",
      label: row.title,
      detail: row.detail,
      run: () => {
        onRequestAction?.("neyvia:pack-launcher:plan", {
          launcherId: row.id,
          capabilityId: row.capabilityId,
          status: "not_connected",
        });
        onOpenPanel?.("plan");
      },
    }));
    const extras = [
      {
        id: "panel:judgment",
        kind: "Judgment",
        label: "Judgment A / B / C",
        detail: "Operator choice shell when Orchestration waits on proof.",
        run: () => onOpenPanel?.("judgment"),
      },
      {
        id: "panel:chart",
        kind: "Tool",
        label: "Chart Builder",
        detail: "Session chart shell — not connected until artifacts report numbers.",
        run: () => onOpenPanel?.("chart"),
      },
      {
        id: "panel:web-capture",
        kind: "Tool",
        label: "Web Capture",
        detail: "URL / screenshot capture dialog — honest not_connected.",
        run: () => onOpenPanel?.("web-capture"),
      },
      {
        id: "panel:personal-mesh",
        kind: "Mesh",
        label: "Personal Mesh",
        detail: "Enrollment gates, peer routes, Nearby Send receipts, and Folder Sync health.",
        run: () => {
          onOpenPanel?.("personal-mesh");
          onClose?.();
        },
      },
      {
        id: "panel:marketplace",
        kind: "Marketplace",
        label: "Marketplace",
        detail: "Installed packages, publisher identity, signature evidence, staging, and security gates.",
        run: () => {
          onOpenPanel?.("marketplace");
          onClose?.();
        },
      },
      // The three external-runtime relationships, each an explicit choice.
      ...NEYVIA_INVOCATION_MODES.map(mode => ({
        id: `runtime:${mode.id}`,
        kind: "Runtime",
        label: mode.label,
        detail: mode.summary,
        run: () => {
          requestNeyviaRuntimeInvocation({ mode: mode.id, pick: true });
          onClose?.();
        },
      })),
    ];
    return [...surfaces, ...packs, ...templates, ...extras, ...tools].filter(row => {
      if (!q) {
        return ["Surface", "Pack", "Template", "Judgment", "Mesh", "Marketplace"].includes(row.kind) || row.id.startsWith("panel:");
      }
      return `${row.label} ${row.detail} ${row.kind}`.toLowerCase().includes(q);
    });
  }, [query, onClose, onOpenPanel, onRequestAction, onSetSurface]);

  if (!open) return null;

  return (
    <NeyviaOverlayShell
      onClose={onClose}
      panelId="command"
      subtitle="Search surfaces, packs, templates, and session tools. Backend hits stay candid — never invent a match."
      title="Command search"
      wide
    >
      <div className="neyvia-command-palette" data-neyvia-command-palette="true">
        <label className="neyvia-library-search">
          <Command aria-hidden="true" size={14} />
          <input
            aria-label="Search Neyvia"
            onChange={event => setQuery(event.target.value)}
            onKeyDown={event => {
              if (event.key === "Enter" && localRows[0]) {
                event.preventDefault();
                localRows[0].run();
              }
            }}
            placeholder="Search capabilities, packs, tools…"
            ref={inputRef}
            type="search"
            value={query}
          />
          <kbd>⌘ K</kbd>
        </label>
        {backendState === "unavailable" && query.trim() ? (
          <CapabilityContractBanner
            state="unavailable"
            message="Capability search not connected. Showing local shell catalog only."
          />
        ) : null}
        {backendState === "ready" && backendRows.length ? (
          <section aria-label="Backend capability matches" className="neyvia-command-section">
            <header>
              <strong>Catalog matches</strong>
              <span>{backendRows.length}</span>
            </header>
            <div className="neyvia-command-results" role="list">
              {backendRows.map((row, index) => {
                const id = row.id || row.capabilityId || row.packId || `cap-${index}`;
                const available = row.available !== false && row.state !== "unavailable";
                return (
                  <button
                    data-available={available ? "true" : "false"}
                    key={id}
                    onClick={() => {
                      onRequestAction?.("neyvia:command:describe", {
                        capabilityId: id,
                        status: available ? "inspect" : "not_connected",
                      });
                      onClose?.();
                    }}
                    role="listitem"
                    type="button"
                  >
                    <span>Capability</span>
                    <strong>{row.label || row.name || id}</strong>
                    <em>{available ? "Reported" : row.state || "Unavailable"}</em>
                  </button>
                );
              })}
            </div>
          </section>
        ) : null}
        <section aria-label="Shell shortcuts" className="neyvia-command-section">
          <header>
            <strong>Shell</strong>
            <span>{localRows.length}</span>
          </header>
          <div className="neyvia-command-results" role="list">
            {localRows.slice(0, 16).map(row => (
              <button key={row.id} onClick={row.run} role="listitem" type="button">
                <span>{row.kind}</span>
                <strong>{row.label}</strong>
                <em>{row.detail}</em>
              </button>
            ))}
            {!localRows.length ? <p className="neyvia-empty-hint">No local shell match.</p> : null}
          </div>
        </section>
      </div>
    </NeyviaOverlayShell>
  );
}

/**
 * Session templates panel — CapOS Library “Template” tiles as honest Neyvia shells.
 */
export function NeyviaSessionTemplatesPanel({ open = false, onClose, onOpenPanel, onRequestAction }) {
  if (!open) return null;

  return (
    <NeyviaOverlayShell
      onClose={onClose}
      panelId="templates"
      subtitle="Reusable session starters. Starting a template only opens a plan request — never invents a live run."
      title="Session templates"
      wide
    >
      <div className="neyvia-templates-panel" data-neyvia-session-templates="true">
        <CapabilityContractBanner
          state="unavailable"
          message="Templates are UI shells. Backend pack + adapter readiness is required before any template can execute."
        />
        <div className="neyvia-templates-grid" role="list">
          {NEYVIA_SESSION_TEMPLATES.map(row => (
            <article data-template-id={row.id} key={row.id} role="listitem">
              <span>{row.kind}</span>
              <strong>{row.title}</strong>
              <p>{row.detail}</p>
              <div className="neyvia-plan-actions">
                <button
                  onClick={() => {
                    onRequestAction?.("neyvia:template:plan", {
                      templateId: row.id,
                      capabilityId: row.capabilityId,
                      status: "not_connected",
                    });
                    onOpenPanel?.("plan");
                  }}
                  type="button"
                >
                  Request plan
                </button>
              </div>
            </article>
          ))}
        </div>
      </div>
    </NeyviaOverlayShell>
  );
}

/**
 * Judgment A/B/C cards — operator choice when Orchestration waits. No invented pending judgment.
 */
export function NeyviaJudgmentCardsPanel({
  open = false,
  onClose,
  onRequestAction,
  pending = false,
  options = NEYVIA_JUDGMENT_OPTIONS,
}) {
  if (!open) return null;
  const rows = asList(options).length ? asList(options) : NEYVIA_JUDGMENT_OPTIONS;

  return (
    <NeyviaOverlayShell
      onClose={onClose}
      panelId="judgment"
      subtitle="A / B / C operator judgment. Cards stay inert until Orchestration reports real options and proof."
      title="Waiting judgment"
      wide
    >
      <div className="neyvia-judgment-panel" data-neyvia-judgment="true" data-pending={pending ? "true" : "false"}>
        <CapabilityContractBanner
          state={pending ? "ready" : "unavailable"}
          message={
            pending
              ? "Judgment options reported by Orchestration — choose carefully; adopt still needs backend confirm."
              : "No judgment pending. These A / B / C cards are the shell only — Neyvia will not invent a waiting decision."
          }
        />
        <div className="neyvia-judgment-grid" role="list">
          {rows.map(row => (
            <article className="neyvia-judgment-card" data-judgment-option={row.id} key={row.id} role="listitem">
              <header>
                <Scale aria-hidden="true" size={14} />
                <span>{row.label}</span>
              </header>
              <strong>{row.title}</strong>
              <p>{row.detail}</p>
              <button
                disabled={!pending}
                onClick={() =>
                  onRequestAction?.("neyvia:judgment:select", {
                    optionId: row.id,
                    status: pending ? "awaiting_backend_confirm" : "not_connected",
                  })
                }
                type="button"
              >
                {pending ? `Choose ${row.id}` : "Not connected"}
              </button>
            </article>
          ))}
        </div>
      </div>
    </NeyviaOverlayShell>
  );
}

/**
 * Chart Builder shell — empty chart stage without inventing series data.
 */
export function NeyviaChartBuilderPanel({ open = false, onClose, onRequestAction, embedded = false }) {
  if (!open) return null;

  return wrapNeyviaPanelChrome({
    embedded,
    onClose,
    panelId: "chart",
    subtitle: "Maps to office.spreadsheet-analysis / science.statistical-analysis. No invented series or axes.",
    title: "Chart Builder",
    wide: true,
    children: (
      <div className={`neyvia-chart-builder ${getNeyviaToolVisual("chart").animationClass}`} data-neyvia-chart-builder="true">
        <div className="neyvia-chart-stage">
          <NeyviaToolIcon size={28} toolId="chart" />
          <strong>{neyviaToolPhaseLabel("chart", "idle")}</strong>
          <p>Select a spreadsheet or stats artifact. The UI will not invent chart series until the backend returns numbers.</p>
          <div className="neyvia-chart-skeleton" aria-hidden="true">
            <i style={{ height: "38%" }} />
            <i style={{ height: "62%" }} />
            <i style={{ height: "48%" }} />
            <i style={{ height: "74%" }} />
            <i style={{ height: "56%" }} />
          </div>
          <NeyviaToolCallChip phase="idle" toolId="chart" />
        </div>
        <CapabilityContractBanner
          state="unavailable"
          message="Chart engine not connected. Request a plan against a real data artifact when ready."
        />
        <div className="neyvia-plan-actions">
          <button
            onClick={() => onRequestAction?.("neyvia:tool:chart", { toolId: "chart", status: "not_connected" })}
            type="button"
          >
            Request chart plan
          </button>
        </div>
      </div>
    ),
  });
}

/**
 * Web Capture dialog — URL + capture mode shell; never invents a screenshot.
 */
export function NeyviaWebCaptureDialog({ open = false, onClose, onRequestAction, embedded = false }) {
  const [url, setUrl] = useState("");
  const [mode, setMode] = useState("screenshot");

  useEffect(() => {
    if (!open) {
      setUrl("");
      setMode("screenshot");
    }
  }, [open]);

  if (!open) return null;

  return wrapNeyviaPanelChrome({
    embedded,
    onClose,
    panelId: "web-capture",
    subtitle: "Maps to preview.screenshot / web.fetch / device.browser-session. Capture stays not_connected here.",
    title: "Web Capture",
    children: (
      <div className={`neyvia-web-capture ${getNeyviaToolVisual("web-capture").animationClass}`} data-neyvia-web-capture="true">
        <div className="neyvia-web-capture-hero">
          <NeyviaToolIcon size={28} toolId="web-capture" />
          <strong>{neyviaToolPhaseLabel("web-capture", "idle")}</strong>
          <p>Enter a URL to plan a fetch or screenshot. No preview image is shown until the browser adapter returns one.</p>
          <NeyviaToolCallChip phase="idle" toolId="web-capture" />
        </div>
        <label className="neyvia-web-capture-field">
          <span>URL</span>
          <input
            aria-label="Capture URL"
            onChange={event => setUrl(event.target.value)}
            placeholder="https://"
            type="url"
            value={url}
          />
        </label>
        <div className="neyvia-web-capture-modes" role="group" aria-label="Capture mode">
          {[
            { id: "screenshot", label: "Screenshot" },
            { id: "fetch", label: "Fetch HTML" },
            { id: "annotate", label: "Annotate" },
          ].map(item => (
            <button
              aria-pressed={mode === item.id}
              className={mode === item.id ? "is-selected" : undefined}
              key={item.id}
              onClick={() => setMode(item.id)}
              type="button"
            >
              {item.label}
            </button>
          ))}
        </div>
        <CapabilityContractBanner
          state="unavailable"
          message="Browser / preview adapter not connected. Capture will not invent a page image or HTML body."
        />
        <div className="neyvia-plan-actions">
          <button
            className="primary"
            onClick={() =>
              onRequestAction?.("neyvia:tool:web-capture", {
                toolId: "web-capture",
                url: url.trim() || null,
                mode,
                status: "not_connected",
              })
            }
            type="button"
          >
            Request capture plan
          </button>
        </div>
      </div>
    ),
  });
}

/**
 * Host for modal overlays + session tool panes (dock/float/fullscreen).
 * Session tools share one host pattern; modals stay decision-blocking.
 */
export function NeyviaShellOverlayHost({
  panel = null,
  onClose,
  onOpenPanel,
  onSetSurface,
  onRequestAction,
  sources = [],
  judgmentPending = false,
  judgmentOptions = null,
  toolAvailability = null,
  availabilityFilter = "wave1",
  onAvailabilityFilterChange,
  planContext = null,
  sessionToolPanes = null,
  sessionPaneLayout = "dock-right",
  sessionPaneLayoutOverrides = null,
  reduceMotion = false,
  onFocusSessionPane,
  onCloseSessionPane,
  onExpandSessionPane,
  onRestoreSessionPane,
  managedCliPane = null,
}) {
  const openPaneIds = Array.isArray(sessionToolPanes?.openPaneIds) ? sessionToolPanes.openPaneIds : [];
  const focusedPaneId = sessionToolPanes?.focusedPaneId || null;

  const renderSessionPane = (paneId) => {
    // Host only mounts warm/focused panes; bodies stay open=true while mounted.
    const closePane = () => onCloseSessionPane?.(paneId);
    if (paneId === "tools") {
      return (
        <NeyviaChatToolsPanel
          availabilityFilter={availabilityFilter}
          embedded
          onAvailabilityFilterChange={onAvailabilityFilterChange}
          onClose={closePane}
          onOpenPanel={onOpenPanel}
          onRequestAction={onRequestAction}
          onSetSurface={onSetSurface}
          open
          toolAvailability={toolAvailability}
        />
      );
    }
    if (paneId === "sources") {
      return <NeyviaSourcesCitationsPanel embedded onClose={closePane} open sources={sources} />;
    }
    if (paneId === "pdf") {
      return <NeyviaPdfToolPanel embedded onClose={closePane} onRequestAction={onRequestAction} open />;
    }
    if (paneId === "chart") {
      return <NeyviaChartBuilderPanel embedded onClose={closePane} onRequestAction={onRequestAction} open />;
    }
    if (paneId === "web-capture") {
      return <NeyviaWebCaptureDialog embedded onClose={closePane} onRequestAction={onRequestAction} open />;
    }
    if (paneId === "research") {
      return (
        <NeyviaCapabilityStubPanel
          detail="Maps to neyvia.research.start and research.literature-review. No invented sources."
          embedded
          onClose={closePane}
          onRequestAction={onRequestAction}
          open
          panelId="research"
          title="Research"
          toolId="research"
        />
      );
    }
    if (paneId === "translate") {
      return (
        <NeyviaCapabilityStubPanel
          detail="Maps to tool.argos-translate / tool.libretranslate / writing.translation-alignment."
          embedded
          onClose={closePane}
          onRequestAction={onRequestAction}
          open
          panelId="translate"
          title="Translate"
          toolId="translate"
        />
      );
    }
    if (paneId === "grammar") {
      return (
        <NeyviaCapabilityStubPanel
          detail="Maps to tool.languagetool and writing.editorial-redline. Highlight path uses incorrect-grammar visual."
          embedded
          onClose={closePane}
          onRequestAction={onRequestAction}
          open
          panelId="grammar"
          title="Grammar"
          toolId="grammar-correct"
        />
      );
    }
    if (paneId === "data" || paneId === "terminal") {
      return (
        <NeyviaCapabilityStubPanel
          detail={
            paneId === "terminal"
              ? "Runtime command surface — waits on harness / native terminal receipts."
              : "Sheets and charts — no invented series until a data artifact is bound."
          }
          embedded
          onClose={closePane}
          onRequestAction={onRequestAction}
          open
          panelId={paneId}
          title={paneId === "terminal" ? "Terminal" : "Data analyst"}
          toolId={paneId}
        />
      );
    }
    if (paneId === "managed-cli") {
      const runtime = managedCliPane?.runtime || "claude-code";
      const label = runtime === "grok-build" ? "Grok Build" : "Claude Code";
      const rewriteOn = managedCliPane?.silentRewrite !== false;
      return (
        <div className="neyvia-managed-cli-embedded" data-neyvia-managed-cli-pane="true" data-runtime={runtime}>
          <strong>{label} · ecosystem session pane</strong>
          <p>
            Supervised managed-CLI lane co-present with Orchestration. Silent ecosystem prompt rewrite is{" "}
            <em>{rewriteOn ? "ON" : "OFF"}</em> (Settings). Neyvia chrome stays Neyvia — coaching is not a thin clone.
          </p>
          <CapabilityContractBanner
            state={managedCliPane?.attached ? "ready" : "unavailable"}
            message={
              managedCliPane?.attached
                ? "Lane attached — messages run through the durable runtime adapter and return real transcript events and receipts."
                : "Attach from Orchestration → Managed CLI lane. This pane does not invent CLI success."
            }
          />
          {Array.isArray(managedCliPane?.benefits) && managedCliPane.benefits.length ? (
            <ul className="neyvia-ecosystem-benefit-list">
              {managedCliPane.benefits.slice(0, 5).map(item => (
                <li key={item.id || item}>{item.copy || item}</li>
              ))}
            </ul>
          ) : null}
          <div className="neyvia-plan-actions">
            <button onClick={() => onSetSurface?.("builder")} type="button">
              Open Orchestration
            </button>
            <button
              onClick={() =>
                onRequestAction?.("orchestration:managed-cli:attach", {
                  runtime,
                  status: "session_shell",
                  fromSessionPane: true,
                })
              }
              type="button"
            >
              Attach {label}
            </button>
          </div>
        </div>
      );
    }
    return (
      <CapabilityContractBanner
        state="unavailable"
        message={`Session pane “${paneId}” has no body yet — open from toolbar when wired.`}
      />
    );
  };

  return (
    <>
      <NeyviaCommandPalette
        onClose={onClose}
        onOpenPanel={onOpenPanel}
        onRequestAction={onRequestAction}
        onSetSurface={onSetSurface}
        open={panel === "command"}
      />
      <NeyviaCapabilityPlanSheet
        onClose={onClose}
        onRequestAction={onRequestAction}
        open={panel === "plan"}
        planContext={planContext}
      />
      <NeyviaSpecialistRosterPanel
        onClose={onClose}
        onSetSurface={onSetSurface}
        open={panel === "roster"}
      />
      <NeyviaScene3dToolPanel
        onClose={onClose}
        onRequestAction={onRequestAction}
        onSetSurface={onSetSurface}
        open={panel === "scene"}
      />
      <NeyviaSessionTemplatesPanel
        onClose={onClose}
        onOpenPanel={onOpenPanel}
        onRequestAction={onRequestAction}
        open={panel === "templates"}
      />
      <NeyviaJudgmentCardsPanel
        onClose={onClose}
        onRequestAction={onRequestAction}
        open={panel === "judgment"}
        options={judgmentOptions}
        pending={judgmentPending}
      />
      <NeyviaFoldersPanel onClose={onClose} open={panel === "folders"} />
      {panel === "personal-mesh" ? (
        <Suspense fallback={null}>
          <NeyviaPersonalMeshPanel onClose={onClose} open />
        </Suspense>
      ) : null}
      {panel === "office-suite" ? (
        <Suspense fallback={null}>
          <NeyviaOfficeSuitePanel onClose={onClose} open />
        </Suspense>
      ) : null}
      {panel === "marketplace" ? (
        <Suspense fallback={null}>
          <NeyviaMarketplacePanel
            onClose={onClose}
            onOpenPanel={onOpenPanel}
            onSetSurface={onSetSurface}
            open
          />
        </Suspense>
      ) : null}

      <NeyviaSessionToolPaneHost
        focusedPaneId={focusedPaneId}
        layout={sessionPaneLayout}
        layoutOverrides={sessionPaneLayoutOverrides}
        onClosePane={onCloseSessionPane}
        onExpandFullscreen={onExpandSessionPane}
        onFocusPane={onFocusSessionPane}
        onRestoreLayout={onRestoreSessionPane}
        openPaneIds={openPaneIds}
        reduceMotion={reduceMotion}
        renderPane={renderSessionPane}
      />
    </>
  );
}
