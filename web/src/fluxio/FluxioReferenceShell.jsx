import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { invoke, isTauri } from "@tauri-apps/api/core";
import "./neyviaMotion.css";
import "./neyviaShell.css";
import "./stylesReference.css";

void import("./stylesReferencePolish.css");
import {
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  BookOpen,
  Bot,
  Boxes,
  Check,
  CheckCircle2,
  ChevronDown,
  CircleCheckBig,
  CircleHelp,
  CircleDashed,
  Clock3,
  Code2,
  CreditCard,
  Database,
  Edit3,
  Expand,
  Eye,
  FileText,
  Filter,
  FlaskConical,
  FolderOpen,
  Globe2,
  Grid2x2,
  Hammer,
  History,
  LayoutGrid,
  LayoutTemplate,
  Library,
  Mic,
  Moon,
  Monitor,
  MoreHorizontal,
  NotebookPen,
  Palette,
  Paperclip,
  Play,
  Plus,
  RefreshCw,
  Scale,
  Search,
  Settings,
  Shield,
  Smartphone,
  Sparkles,
  Star,
  SquareTerminal,
  SunMedium,
  Users,
  WandSparkles,
} from "lucide-react";

import { RuntimeOperationsPanel } from "./RuntimeOperationsPanel.jsx";
import { HarnessesSurface } from "./HarnessesSurface.jsx";
import { NeyviaEcosystemHost, openNeyviaEmbeddedWorkspace } from "./NeyviaEcosystemHost.jsx";
import { NeyviaPrimaryRuntimeSurface } from "./NeyviaPrimaryRuntimeSurface.jsx";
import {
  NEYVIA_MISSION_HANDOFF_EVENT,
  NeyviaMissionTimelinePanel,
} from "./NeyviaMissionTimelinePanel.jsx";
import { NeyviaAgentLivePanel } from "./NeyviaAgentLivePanel.jsx";
import { clearActiveMissionHandoff } from "./neyviaMissionStore.js";
import { adapterForArtifact as embeddedAdapterForArtifact } from "./neyviaEmbeddedWorkspace.js";
import { NeyviaShellSettingsPanel } from "./NeyviaShellSettings.jsx";
import { NeyviaUpdatePanel } from "./NeyviaUpdatePanel.jsx";
import {
  NeyviaMessageChipList,
  NeyviaToolCallChip,
  NeyviaToolIcon,
} from "./NeyviaToolVisuals.jsx";
import { recommendPreview } from "./neyviaChangePreview.js";
import { suggestReusableApp } from "./neyviaReusableAppSuggestions.js";
import { summarizeFileChanges } from "./neyviaWorkSurfaces.js";
import {
  densityForUiPreset,
  loadNeyviaShellPreferences,
  neyviaShellCssVariables,
  resolveEffectiveColorScheme,
  saveNeyviaShellPreferences,
  shellSurfaceToNeyviaId,
} from "./neyviaShellPreferences.js";
import {
  buildNeyviaEcosystemContextPack,
  isNeyviaSessionToolPane,
} from "./neyviaEcosystem.js";
import {
  closeSessionToolPaneState,
  openSessionToolPaneState,
} from "./NeyviaSessionToolPanes.jsx";
import {
  MANAGED_CLI_RUNTIME_DEFAULT_ROUTES,
  mergeRuntimePickerOptions,
} from "./neyviaProductMode.js";
import { applyNeyviaReduceMotion, neyviaMotionCssVariables } from "./neyviaMotion.js";
import {
  emptyNeyviaToolSuiteAvailability,
  loadNeyviaToolSuiteAvailability,
} from "./neyviaToolAvailability.js";

const ImagePlaygroundSurface = lazy(() =>
  import("./ImagePlayground.jsx").then(module => ({
    default: module.ImagePlaygroundSurface,
  })),
);
const IosStudioSurface = lazy(() =>
  import("./IosStudioSurface.jsx").then(module => ({
    default: module.IosStudioSurface,
  })),
);

function lazyNamed(importer, exportName) {
  return lazy(() =>
    importer().then(module => ({
      default: module[exportName],
    })),
  );
}

function routeIdentity(value, label = "") {
  const text = `${value || ""} ${label || ""}`.toLowerCase();
  if (/(claude|anthropic|opus|sonnet|haiku|fable)/.test(text)) {
    return { family: "anthropic", mark: "A", label: "Anthropic" };
  }
  if (/(z\\.ai|zhipu|glm)/.test(text)) {
    return { family: "zai", mark: "Z", label: "Z.ai" };
  }
  if (/(openai|gpt|codex)/.test(text)) {
    return { family: "openai", mark: "◎", label: "OpenAI" };
  }
  if (/(kimi|moonshot)/.test(text)) {
    return { family: "kimi", mark: "K", label: "Kimi" };
  }
  if (/minimax/.test(text)) {
    return { family: "minimax", mark: "M", label: "MiniMax" };
  }
  if (/(grok|xai|x\\.ai)/.test(text)) {
    return { family: "xai", mark: "X", label: "xAI" };
  }
  if (/qwen/.test(text)) {
    return { family: "qwen", mark: "Q", label: "Qwen" };
  }
  if (/deepseek/.test(text)) {
    return { family: "deepseek", mark: "D", label: "DeepSeek" };
  }
  if (/opencode/.test(text)) {
    return { family: "opencode", mark: "O", label: "OpenCode" };
  }
  const mark = String(label || value || "M").trim().slice(0, 1).toUpperCase() || "M";
  return { family: "model", mark, label: label || value || "Model" };
}

function NeyviaRouteIdentityIcon({ value = "", label = "", size = "normal" }) {
  const identity = routeIdentity(value, label);
  return (
    <span
      aria-label={identity.label}
      className="neyvia-route-identity"
      data-family={identity.family}
      data-size={size}
      role="img"
      title={identity.label}
    >
      {identity.mark}
    </span>
  );
}

function composerActionToolId(actionId) {
  const action = String(actionId || "");
  if (action.includes("attach:folder") || action.includes("start-from-files")) return "artifact.register";
  if (action.includes("attach")) return "attach";
  if (action.includes("thinking")) return "ai.model-benchmarking";
  if (action.includes("model")) return "model.tools.compile";
  if (action.includes("subagent")) return "specialists";
  if (action.includes("recent-context")) return "artifact.lineage";
  if (action.includes("browser") || action.includes("preview")) return "device.browser-session";
  if (action.includes("app") || action.includes("skill")) return "capability.search";
  if (action.includes("runtime") || action.includes("terminal")) return "terminal";
  if (action.includes("approval")) return "security.threat-model";
  if (action.includes("details")) return "citations";
  if (action.includes("tour")) return "learning.adaptive-tutorial";
  return "capability.describe";
}

const loadNeyviaProductModePanels = () => import("./NeyviaProductModePanels.jsx");
const NeyviaConversationSidebar = lazyNamed(
  loadNeyviaProductModePanels,
  "NeyviaConversationSidebar",
);
const NeyviaMobileConversationPicker = lazyNamed(
  loadNeyviaProductModePanels,
  "NeyviaMobileConversationPicker",
);
const NeyviaOrchestrationBoard = lazyNamed(
  loadNeyviaProductModePanels,
  "NeyviaOrchestrationBoard",
);
const NeyviaWorkflowsSurface = lazyNamed(
  loadNeyviaProductModePanels,
  "NeyviaWorkflowsSurface",
);

const loadNeyviaShellSurfaces = () => import("./NeyviaShellSurfaces.jsx");
const NeyviaEmptyLauncher = lazyNamed(loadNeyviaShellSurfaces, "NeyviaEmptyLauncher");
const NeyviaLabSurface = lazyNamed(loadNeyviaShellSurfaces, "NeyviaLabSurface");
const NeyviaLibrarySurface = lazyNamed(loadNeyviaShellSurfaces, "NeyviaLibrarySurface");
const NeyviaModePivot = lazyNamed(loadNeyviaShellSurfaces, "NeyviaModePivot");
const NeyviaNotebookSurface = lazyNamed(loadNeyviaShellSurfaces, "NeyviaNotebookSurface");
const NeyviaProofPerformanceStrip = lazyNamed(
  loadNeyviaShellSurfaces,
  "NeyviaProofPerformanceStrip",
);
const NeyviaShellOverlayHost = lazyNamed(loadNeyviaShellSurfaces, "NeyviaShellOverlayHost");
const NeyviaShellSurfaceTabs = lazyNamed(loadNeyviaShellSurfaces, "NeyviaShellSurfaceTabs");
const NeyviaToolbarStrip = lazyNamed(loadNeyviaShellSurfaces, "NeyviaToolbarStrip");
const NeyviaTutorialCoach = lazyNamed(loadNeyviaShellSurfaces, "NeyviaTutorialCoach");

function cx(...values) {
  return values.filter(Boolean).join(" ");
}

function asList(value) {
  return Array.isArray(value) ? value : [];
}

function asRecord(value) {
  return value && typeof value === "object" && !Array.isArray(value) ? value : {};
}

function artifactRepairCountFromGoalRows(rows) {
  for (const row of asList(rows)) {
    const text = [
      row?.label,
      row?.title,
      row?.statusLabel,
      row?.detail,
      row?.evidence,
      row?.nextAction,
    ]
      .map(value => String(value || ""))
      .join(" ");
    const match = text.match(/\b(\d+)\s+artifact repair mission/i);
    if (match) return Number(match[1] || 0);
  }
  return 0;
}

function useVirtualWindow(items, { itemHeight = 96, viewportHeight = 440, overscan = 4 } = {}) {
  const [scrollTop, setScrollTop] = useState(0);
  const list = asList(items);
  const startIndex = Math.max(0, Math.floor(scrollTop / itemHeight) - overscan);
  const visibleCount = Math.ceil(viewportHeight / itemHeight) + overscan * 2;
  const endIndex = Math.min(list.length, startIndex + visibleCount);
  return {
    totalCount: list.length,
    items: list.slice(startIndex, endIndex),
    onScroll: event => setScrollTop(event.currentTarget.scrollTop),
    topPadding: startIndex * itemHeight,
    bottomPadding: Math.max(0, (list.length - endIndex) * itemHeight),
    viewportHeight,
  };
}

function uniq(values) {
  return Array.from(new Set(asList(values).filter(Boolean)));
}

function titleizeToken(value) {
  return String(value || "")
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, char => char.toUpperCase());
}

function referencePathLeaf(value) {
  const text = String(value || "").replace(/\\/g, "/").replace(/\/+$/g, "").trim();
  if (!text) return "";
  return text.split("/").filter(Boolean).pop() || text;
}

function buildReferenceFolderOption(value, fallbackLabel = "Folder") {
  const record = asRecord(value);
  const path = String(record.path || record.rootPath || record.workspacePath || record.root_path || "").trim();
  const workspaceId = String(record.workspaceId || record.workspace_id || record.id || "").trim();
  const label = String(
    record.label ||
      record.name ||
      record.workspaceName ||
      referencePathLeaf(path) ||
      fallbackLabel,
  ).trim();
  if (!label && !path && !workspaceId) return null;
  return {
    key: workspaceId || path || label,
    label: label || fallbackLabel,
    path,
    workspaceId,
  };
}

function referenceFolderPathKey(value) {
  return String(value || "")
    .replace(/\\/g, "/")
    .replace(/\/+$/g, "")
    .trim()
    .toLowerCase();
}

function referenceFolderSourceLabel(value) {
  const path = referenceFolderPathKey(value);
  if (!path) return "";
  if (path.includes("/volume1/") || path.startsWith("c:/volume1/")) return "NAS";
  if (/^[a-z]:\//i.test(path) || path.startsWith("/users/")) return "local";
  if (path.includes("/wsl") || path.includes("/mnt/")) return "WSL";
  return "";
}

function isReferenceInternalRuntimeFolder(value) {
  const option = buildReferenceFolderOption(value);
  if (!option) return false;
  const path = referenceFolderPathKey(option.path);
  const label = String(option.label || "").toLowerCase();
  const workspaceId = String(option.workspaceId || "").toLowerCase();
  return Boolean(
    workspaceId.includes("ui_bridge_verifier_runtime") ||
      label.includes("ui bridge verifier runtime") ||
      path.includes("/tmp-ui-checks/") ||
      path.includes("/.agent_control/runtime_sessions/") ||
      /(?:^|\/)runtime-workspace$/.test(path),
  );
}

function normalizeReferenceFolderList(values) {
  const folders = [];
  const seen = new Set();
  for (const item of asList(values)) {
    const option = buildReferenceFolderOption(item, `Folder ${folders.length + 1}`);
    if (!option || isReferenceInternalRuntimeFolder(option)) continue;
    const key = referenceFolderPathKey(option.path) || option.workspaceId || option.key;
    if (key && seen.has(key)) continue;
    if (key) seen.add(key);
    folders.push(option);
  }
  const labelCounts = folders.reduce((counts, option) => {
    const key = String(option.label || "").trim().toLowerCase();
    if (key) counts.set(key, (counts.get(key) || 0) + 1);
    return counts;
  }, new Map());
  return folders.map(option => {
    const labelKey = String(option.label || "").trim().toLowerCase();
    if (!labelKey || (labelCounts.get(labelKey) || 0) <= 1) return option;
    const source = referenceFolderSourceLabel(option.path);
    return {
      ...option,
      displayLabel: source ? `${source} ${option.label}` : option.label,
    };
  });
}

function compactFolderLabel(value) {
  const label = String(value || "Choose folder").trim() || "Choose folder";
  return label.length > 24 ? `${label.slice(0, 21).trimEnd()}...` : label;
}

function runtimeProofActionStatusLabel(value) {
  const normalized = String(value || "missing").trim().toLowerCase();
  if (normalized === "missing") return "Not attached";
  return titleizeToken(normalized || "missing");
}

function runtimeProofChecklistItemLabel(item, itemId) {
  const rawLabel = String(item?.label || "").trim();
  const normalized = rawLabel.toLowerCase().replace(/[\s_-]+/g, " ");
  if (normalized.includes("verifier json report")) return "Run output";
  if (normalized.includes("produced output preview screenshot")) return "Output preview screenshot";
  return rawLabel || titleizeToken(itemId || "proof item");
}

function runtimeProofHeadlineDisplayLine(value) {
  const rawLine = String(value || "").trim();
  const freshRuntimeOutput = rawLine.match(/^(.+?)\s+fresh runtime output captured\.?$/i);
  if (freshRuntimeOutput?.[1]) {
    return `Fresh ${titleizeToken(freshRuntimeOutput[1])} output captured.`;
  }
  return rawLine.replace(/\bfresh runtime output\b/gi, "fresh output").trim();
}

function runtimeProofTranscriptDisplayLine(value) {
  const readableLine = String(value || "")
    .replace(/\bfresh runtime command\b/gi, "fresh output")
    .replace(/\bfresh runtime output\b/gi, "fresh output")
    .replace(/\bdialogue turn(s?)\b/gi, "agent turn$1")
    .replace(/\bproof artifacts included\b/gi, "evidence included")
    .replace(/\bartifact gate passed\b/gi, "evidence included")
    .replace(/\s*;\s*/g, " · ")
    .trim();
  return readableLine ? `Transcript ready · ${readableLine}` : "";
}

function firstViewNextActionDisplayLine(value) {
  return String(value || "").trim().replace(/^Review proof\b/i, "Review evidence");
}

function routeProviderDisplayLabel(value, fallback = "Not reported") {
  const raw = String(value || "").trim();
  const normalized = raw.toLowerCase().replace(/[\s_-]+/g, " ");
  const brandLabels = {
    "openai": "OpenAI",
    "openai codex": "OpenAI provider (Codex auth)",
    "minimax": "MiniMax",
    "openrouter": "OpenRouter",
    "opencode go": "OpenCodeGo",
    "anthropic": "Anthropic",
  };
  return brandLabels[normalized] || (raw ? titleizeToken(raw) : fallback);
}

function routeModelDisplayLabel(value, fallback = "Not reported") {
  const raw = String(value || "").trim();
  if (!raw) return fallback;
  const normalized = raw.toLowerCase();
  if (["glm-5.2", "z-ai/glm-5.2", "openrouter/z-ai/glm-5.2", "opencode-go/glm-5.2"].includes(normalized)) {
    return "GLM 5.2";
  }
  if (normalized === "minimax-m3") return "MiniMax M3";
  if (normalized === "minimax-m3-thinking") return "MiniMax M3 Thinking";
  if (/^gpt-5\.6-(sol|terra|luna)$/.test(normalized)) {
    return `GPT-5.6 ${titleizeToken(normalized.split("-").pop())}`;
  }
  return raw.replace(/^gpt(?=[-_]|\d)/i, "GPT");
}

function turnReceiptProviderLabel(value) {
  return routeProviderDisplayLabel(value);
}

function turnReceiptModelLabel(value) {
  return routeModelDisplayLabel(value);
}

function missionAlertDetailLabel(count) {
  const value = Math.max(0, Number(count || 0));
  return value > 0 ? `${value} for this mission` : "No mission alerts";
}

function operationsActiveDetailLabel(runningCount, attentionCount) {
  const running = Math.max(0, Number(runningCount || 0));
  const attention = Math.max(0, Number(attentionCount || 0));
  if (running > 0) return `${running} active run${running === 1 ? "" : "s"}`;
  if (attention > 0) return `${attention} need${attention === 1 ? "s" : ""} attention`;
  return "No active runs";
}

function operationsQueueDetailLabel(count) {
  const value = Math.max(0, Number(count || 0));
  return value > 0 ? `${value} queued` : "No queued missions";
}

function notificationKindDisplayLabel(value) {
  const rawKind = String(value || "Update").trim();
  if (rawKind.toLowerCase() === "mission_slice_completed") return "Slice";
  if (rawKind.toLowerCase() === "mission.resume_dispatched") return "Mission resume sent";
  const normalized = rawKind.replace(/[._-]+/g, " ").trim() || "Update";
  const words = normalized.split(/\s+/).filter(Boolean);
  const acronymLabels = {
    api: "API",
    gps: "GPS",
    http: "HTTP",
    https: "HTTPS",
    id: "ID",
    json: "JSON",
    nas: "NAS",
    pwa: "PWA",
    rf: "RF",
    ui: "UI",
    usb: "USB",
  };
  return words
    .map((word, index) => {
      const lower = word.toLowerCase();
      if (acronymLabels[lower]) return acronymLabels[lower];
      return index === 0 ? titleizeToken(lower) : lower;
    })
    .join(" ");
}

function phoneNotificationKindLabel(value) {
  return notificationKindDisplayLabel(value);
}

function eventTargetIsInteractive(event) {
  const target = event?.target;
  return Boolean(
      target &&
      typeof target.closest === "function" &&
      target.closest("button,a,input,textarea,select,summary"),
  );
}

const PUBLIC_LAUNCH_PROOF_GROUPS = [
  {
    id: "launcher",
    label: "Launcher package",
    checkIds: ["launcher_package_current", "package_public_entrypoint_declared"],
    detail: "npx-style command, package files, and built web assets are packed.",
  },
  {
    id: "public-web",
    label: "Public web",
    checkIds: ["public_web_reachable", "public_web_current"],
    detail: "GitHub Pages is reachable and must match the current source state.",
  },
  {
    id: "private-nas",
    label: "Private NAS",
    checkIds: ["private_nas_live_reachable"],
    detail: "Tailscale web control is reachable and login-protected.",
  },
  {
    id: "release-packet",
    label: "Release packet",
    checkIds: ["release_packet_attached", "publication_manifest_ready", "attachment_manifest_integrity"],
    detail: "Release candidate, manifest, and attachments are present and verified.",
  },
  {
    id: "external-publication",
    label: "External publication",
    checkIds: ["external_publication_proven"],
    detail: "A public npm, signed installer, or GitHub release receipt exists.",
  },
];

function publicLaunchProofSteps(readiness) {
  const checks = asList(readiness?.checks);
  const checkById = new Map(checks.map(item => [String(item?.checkId || ""), item]));
  const missing = new Set(asList(readiness?.missing).map(item => String(item || "")));
  const blockers = asList(readiness?.blockers);
  return PUBLIC_LAUNCH_PROOF_GROUPS.map(group => {
    const groupChecks = group.checkIds.map(checkId => checkById.get(checkId)).filter(Boolean);
    const failedChecks = group.checkIds.filter(checkId => {
      const check = checkById.get(checkId);
      return missing.has(checkId) || (check && check.passed === false);
    });
    const blocker = blockers.find(item => group.checkIds.includes(String(item?.checkId || item?.id || item?.check || "")));
    const passed = groupChecks.length > 0 && group.checkIds.every(checkId => checkById.get(checkId)?.passed === true);
    const tone = passed ? "good" : failedChecks.length > 0 || blocker ? "warn" : "bad";
    const firstFailed = failedChecks.map(checkId => checkById.get(checkId)).find(Boolean);
    return {
      ...group,
      tone,
      state: passed ? "Ready" : failedChecks.length > 0 || blocker ? "Needs proof" : "Not checked",
      detail: firstFailed?.details || blocker?.details || blocker?.detail || group.detail,
      checks: groupChecks,
      failedChecks,
    };
  });
}

function clampPercent(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return null;
  return Math.max(0, Math.min(100, Math.round(number)));
}

function progressPercentValue(value) {
  if (typeof value === "string" && value.trim().endsWith("%")) {
    return clampPercent(value.trim().slice(0, -1));
  }
  return clampPercent(value);
}

function progressWidth(value) {
  if (value == null || value === "") return null;
  const percent = progressPercentValue(value);
  return percent == null ? null : `${percent}%`;
}

function timestampLabel(value) {
  if (!value) return "";
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return String(value);
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function notificationTimestampDisplayLabel(value) {
  const label = timestampLabel(value);
  return label ? `Updated · ${label}` : "";
}

function formatFluxosGoalDuration(value) {
  const seconds = Math.max(0, Math.round(Number(value) || 0));
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  const remainderSeconds = seconds % 60;
  if (minutes < 60) return `${minutes}m ${String(remainderSeconds).padStart(2, "0")}s`;
  const hours = Math.floor(minutes / 60);
  return `${hours}h ${String(minutes % 60).padStart(2, "0")}m`;
}

function compactFluxosGoalText(value, fallback = "Current slash goal") {
  const text = String(value || fallback)
    .replace(/^execute\s+slash\s+goal\s*/i, "")
    .replace(/^slash\s+goal\s*/i, "")
    .replace(/\s+/g, " ")
    .trim() || fallback;
  return text.length > 96 ? `${text.slice(0, 93).trim()}...` : text;
}

function deriveSelectedMissionProofOverride(agentLiveThreadProof = {}) {
  const missionId = String(agentLiveThreadProof?.missionId || "").trim();
  if (!missionId) {
    return null;
  }
  const transcriptStatus = String(agentLiveThreadProof?.transcriptStatus || "").trim().toLowerCase();
  const artifactGateStatus = String(agentLiveThreadProof?.artifactGateStatus || "").trim().toLowerCase();
  const transcriptMessageCount = Number(agentLiveThreadProof?.transcriptMessageCount || 0);
  const runtimeOutputCount = Number(agentLiveThreadProof?.runtimeOutputCount || 0);
  const artifactCount = Number(agentLiveThreadProof?.artifactCount || 0);
  const liveEvidenceCount = Math.max(
    0,
    Number(agentLiveThreadProof?.runtimeReportCount || 0) +
      Number(agentLiveThreadProof?.realMessageCount || 0) +
      Number(agentLiveThreadProof?.agentMessageCount || 0),
  );
  const artifactGateKnown = Boolean(
    artifactGateStatus ||
      agentLiveThreadProof?.artifactGateFailure ||
      agentLiveThreadProof?.artifactGateNextAction,
  );
  const gateExplicitlyFailed =
    (artifactGateKnown && agentLiveThreadProof?.artifactGatePassed === false) ||
    ["missing_required_output", "failed", "blocked", "verification_failed"].includes(artifactGateStatus);
  const transcriptMissing =
    ["missing_runtime_output", "missing", "not_attached"].includes(transcriptStatus) ||
    (Boolean(transcriptStatus) && transcriptStatus !== "attached" && transcriptMessageCount === 0);
  const transcriptActuallyMissing = transcriptMissing && runtimeOutputCount <= 0 && liveEvidenceCount <= 0;
  if (!gateExplicitlyFailed && !transcriptActuallyMissing) {
    return null;
  }
  const missingParts = [
    transcriptActuallyMissing || (runtimeOutputCount <= 0 && liveEvidenceCount <= 0) ? "runtime output" : "",
    gateExplicitlyFailed || artifactCount <= 0 ? "artifact proof" : "",
  ].filter(Boolean);
  const missingLabel = missingParts.length > 0 ? missingParts.join(" and ") : "proof";
  const nextAction =
    agentLiveThreadProof?.artifactGateNextAction ||
    agentLiveThreadProof?.artifactGateFailure ||
    agentLiveThreadProof?.nextAction ||
    "Resume the selected mission with a hard runtime-output and artifact gate.";
  return {
    headline: "Selected mission proof is missing.",
    tone: "blocked",
    status: artifactGateStatus || transcriptStatus || "missing_required_output",
    receiptState: "missing_selected_mission_output",
    receiptLine: `Selected mission needs ${missingLabel}.`,
    evidenceStatus: "missing_required_output",
    evidenceLine: `Missing selected-mission proof · ${runtimeOutputCount} output · ${artifactCount} artifacts`,
    title: nextAction,
  };
}

function countFluxosChangedFiles(value) {
  if (Array.isArray(value)) return value.length;
  if (value && typeof value === "object") return Object.keys(value).length;
  const number = Number(value);
  return Number.isFinite(number) ? Math.max(0, Math.round(number)) : 0;
}

function firstFiniteNumber(...values) {
  for (const value of values) {
    const number = Number(value);
    if (Number.isFinite(number) && number >= 0) return number;
  }
  return 0;
}

function buildFluxosGoalProgress({
  agentLiveThreadProof,
  liveDialogueCount = 0,
  livePlanRows = [],
  liveProofArtifacts = [],
  liveProofRows = [],
  liveRuntimeReportCount = 0,
  missionLoop,
  progressValue,
  runtimeCompartment,
  runtimeProofBusy = false,
  runtimeProofOverallStatus = "",
  runtimeProofStatus,
  workbenchState,
}) {
  const missionId = String(
    workbenchState?.missionId ||
      missionLoop?.missionId ||
      missionLoop?.mission_id ||
      agentLiveThreadProof?.missionId ||
      "",
  ).trim();
  const goalLabel = compactFluxosGoalText(
    workbenchState?.slashGoal ||
      workbenchState?.objective ||
      workbenchState?.missionTitle ||
      missionLoop?.objective ||
      missionLoop?.title ||
      agentLiveThreadProof?.title ||
      (missionId ? `Mission ${missionId}` : ""),
  );
  const statusText = [
    workbenchState?.missionStatus,
    workbenchState?.status,
    missionLoop?.status,
    missionLoop?.plannerLoopStatus,
    agentLiveThreadProof?.status,
  ]
    .map(value => String(value || "").toLowerCase())
    .join(" ");
  const progressKind = String(workbenchState?.progress?.progressKind || "").toLowerCase();
  const completed = /\b(completed|complete|done|succeeded|success)\b/.test(statusText);
  const hardBlocked = /\b(blocked|failed|error|stalled)\b/.test(statusText);
  const running = !completed && !hardBlocked && /\b(running|launching|active|delegated|live)\b/.test(statusText || "live");
  const runtimeAttention = progressKind === "runtime_budget_exhausted" || statusText.includes("runtime budget");
  const proofCount = asList(liveProofRows).length + asList(liveProofArtifacts).length;
  const reportCount = Number(liveRuntimeReportCount || 0);
  const planCount = asList(livePlanRows).length;
  const changedFileCount = countFluxosChangedFiles(
    runtimeCompartment?.filesChanged ??
      runtimeCompartment?.changedFiles ??
      workbenchState?.changedFiles ??
      workbenchState?.modifiedFiles,
  );
  const proofStatusText = [
    runtimeProofOverallStatus,
    runtimeProofStatus?.proofBundleStatus?.status,
    runtimeProofStatus?.latest?.status,
    agentLiveThreadProof?.artifactGateStatus,
    agentLiveThreadProof?.transcriptStatus,
  ].map(value => String(value || "").toLowerCase()).join(" ");
  const selectedMissionProofOverride = deriveSelectedMissionProofOverride(agentLiveThreadProof);
  const proofGateBlocked = Boolean(selectedMissionProofOverride);
  const proofReady = !selectedMissionProofOverride && (
    proofCount > 0 || /\b(complete|passed|ready|recorded|fresh|covered|attached)\b/.test(proofStatusText)
  );
  const durationSeconds = firstFiniteNumber(
    workbenchState?.progress?.elapsedSeconds,
    workbenchState?.progress?.durationSeconds,
    workbenchState?.progress?.ready,
    missionLoop?.durationSeconds,
    runtimeCompartment?.durationSeconds,
    runtimeCompartment?.lastRoundtripMs ? Number(runtimeCompartment.lastRoundtripMs) / 1000 : null,
  );
  const runtimeStatus = proofGateBlocked || hardBlocked
    ? "blocked"
    : completed
      ? "done"
      : running || runtimeAttention
        ? "running"
        : "pending";
  const steps = [
    {
      id: "goal",
      label: "Slash goal framed",
      status: missionId || goalLabel ? "done" : "pending",
      detail: missionId ? `${goalLabel} · ${missionId}` : goalLabel,
    },
    {
      id: "plan",
      label: "Plan visible",
      status: planCount > 0 ? "done" : running ? "running" : completed ? "done" : "pending",
      detail: planCount > 0 ? `${planCount} plan or lane row${planCount === 1 ? "" : "s"} visible.` : "Waiting for the live plan rows.",
    },
    {
      id: "runtime",
      label: "Runtime lane",
      status: runtimeStatus,
      detail: proofGateBlocked
        ? "Runtime stopped at the hard proof gate; repair output and artifacts before continuing."
        : runtimeAttention
        ? "Runtime budget needs attention, but it is not counted as a launch blocker."
        : completed
          ? "Mission runtime has completed."
          : hardBlocked
            ? "Mission status is reported as blocked or failed."
            : "Mission runtime is active or ready to continue.",
    },
    {
      id: "files-proof",
      label: "Files and proof",
      status: selectedMissionProofOverride ? "blocked" : changedFileCount > 0 || proofCount > 0 ? "done" : reportCount > 0 ? "running" : "pending",
      detail: selectedMissionProofOverride
        ? selectedMissionProofOverride.receiptLine
        : changedFileCount > 0 || proofCount > 0
        ? `${changedFileCount} changed file${changedFileCount === 1 ? "" : "s"} · ${proofCount} proof artifact${proofCount === 1 ? "" : "s"}.`
        : reportCount > 0
          ? `${reportCount} runtime report${reportCount === 1 ? "" : "s"} available; proof artifact still pending.`
          : "No changed-file or proof artifact row is attached yet.",
    },
    {
      id: "verification",
      label: "User-like verification",
      status: selectedMissionProofOverride ? "blocked" : proofReady ? "done" : runtimeProofBusy || reportCount > 0 ? "running" : hardBlocked ? "blocked" : "pending",
      detail: selectedMissionProofOverride
        ? selectedMissionProofOverride.title
        : proofReady
        ? "Proof status has recorded evidence."
        : runtimeProofBusy
          ? "Proof run is active."
          : reportCount > 0
            ? "Runtime evidence exists; final proof still needs capture."
            : "Verification has not produced a proof bundle yet.",
    },
    {
      id: "handback",
      label: "Handback",
      status: completed ? "done" : hardBlocked ? "blocked" : "running",
      detail: completed
        ? "Ready to summarize and hand back."
        : hardBlocked
          ? "Needs a blocker explanation before handback."
          : "Continue until tests, proof, and summary are attached.",
    },
  ];
  const firstOpenIndex = steps.findIndex(step => step.status !== "done");
  const currentStepIndex = firstOpenIndex === -1 ? steps.length - 1 : firstOpenIndex;
  const currentStep = steps[currentStepIndex] || steps[0];
  const displayedProofCount = selectedMissionProofOverride ? 0 : proofCount;
  const proofFileLabel = `${displayedProofCount} included`;
  return {
    schema: "fluxos-agent-goal-progress/v1",
    changedFileCount,
    changedFileLabel: changedFileCount > 0 ? `${changedFileCount} file${changedFileCount === 1 ? "" : "s"}` : proofFileLabel,
    currentStep,
    currentStepIndex,
    currentStepNumber: currentStepIndex + 1,
    currentTone: currentStep?.status || "pending",
    durationLabel: formatFluxosGoalDuration(durationSeconds),
    durationSeconds: Math.round(durationSeconds),
    goalLabel,
    liveDialogueCount,
    pendingApprovalCount: Number(agentLiveThreadProof?.pendingApprovalCount || 0),
    progressLabel: workbenchState?.progress?.label || titleizeToken(progressKind || workbenchState?.missionStatus || "Live progress"),
    progressValue,
    proofCount: displayedProofCount,
    proofFileLabel,
    reportCount,
    steps,
  };
}

function isLowSignalAgentMessage(message) {
  const label = String(message?.label || message?.roleLabel || "").toLowerCase();
  const title = String(message?.title || "").toLowerCase();
  return (
    label.includes("mission.runtime_cycle") ||
    title.includes("control cycle finished with status running") ||
    title.includes("delegated runtime heartbeat")
  );
}

function isRuntimeOutputAgentMessage(message) {
  const label = String(message?.label || message?.roleLabel || "").toLowerCase();
  const titleText = String(message?.title || "").trim();
  const detailText = [
    message?.title,
    message?.detail,
    message?.message,
    message?.content,
    message?.technicalDetail,
  ]
    .map(value => String(value || "").toLowerCase())
    .join("\n");
  const hasBody = Boolean(stripRuntimeNormalizationLines(detailText).trim());
  return (
    !isRuntimeNormalizationNoiseMessage(message) &&
    (
      detailText.includes("runtime output:") ||
        detailText.includes("raw action output") ||
        (label.includes("hermes session transcript") && detailText.includes("runtime output:")) ||
        (hasBody && titleText && label.includes("runtime output")) ||
        (hasBody && titleText && label.includes("runtime evidence"))
    )
  );
}

function runtimeDisplayLabel(value, fallback = "Runtime") {
  const raw = String(value || "").trim();
  const normalized = raw.toLowerCase();
  if (normalized.includes("openclaw")) return "OpenClaw";
  if (normalized.includes("opencode-go") || normalized.includes("opencodego")) return "OpenCodeGo";
  if (normalized.includes("opencode")) return "OpenCode";
  if (normalized.includes("hermes")) return "Hermes";
  if (normalized.includes("codex")) return "Codex";
  return raw ? titleizeToken(raw) : fallback;
}

function messageRuntimeDisplayLabel(message, fallback = "Runtime") {
  return runtimeDisplayLabel(
    message?.runtimeLabel ||
      message?.runtimeId ||
      message?.runtime_id ||
      message?.label ||
      message?.roleLabel ||
      "",
    fallback,
  );
}

function isRealRuntimeReplyAgentMessage(message) {
  const source = String(message?.source || "").trim().toLowerCase();
  const chips = asList(message?.chips).map(chip => String(chip || "").trim().toLowerCase());
  return Boolean(
    source === "backend-runtime-reply" ||
      chips.some(chip => /real (runtime|model|transcript) output|real transcript/.test(chip)),
  );
}

function runtimeCaptureSourceLabel(message) {
  const receipt = message?.turnReceipt && typeof message.turnReceipt === "object" ? message.turnReceipt : {};
  const explicitLabel = String(receipt.captureLabel || "").trim();
  if (explicitLabel) return explicitLabel;
  const captureMode = String(receipt.captureMode || "").trim().toLowerCase().replace(/[_\s]+/g, "-");
  if (["recovered-persisted-session", "persisted-session", "recovered-session"].includes(captureMode)) {
    return "recovered persisted session";
  }
  if (["fresh-runtime-command", "fresh-command", "runtime-command"].includes(captureMode)) {
    return "fresh runtime command";
  }
  if (["mission-runtime-output-file", "runtime-output-file", "proof-file"].includes(captureMode)) {
    return "runtime output proof file";
  }
  return asList(message?.chips)
    .map(chip => String(chip || "").trim())
    .find(chip => /^(recovered persisted session|fresh runtime command|runtime output proof file)$/i.test(chip)) || "";
}

function runtimeCaptureSourceDisplayLabel(value) {
  const normalized = String(value || "").trim().toLowerCase();
  if (!normalized) return "";
  if (normalized.includes("runtime output proof file") || normalized.includes("proof file")) return "proof attached";
  if (normalized.includes("fresh runtime command")) return "fresh output";
  if (normalized.includes("recovered persisted session")) return "recovered session";
  return notificationDisplayText(value)
    .replace(/\bruntime output proof file\b/gi, "proof attached")
    .replace(/\bfresh runtime command\b/gi, "fresh output")
    .replace(/\brecovered persisted session\b/gi, "recovered session");
}

function isProofArtifactAgentMessage(message) {
  const label = String(message?.label || message?.roleLabel || "").toLowerCase();
  const kind = String(message?.kind || message?.messageKind || "").toLowerCase();
  const id = String(message?.id || "").toLowerCase();
  const text = [
    message?.title,
    message?.detail,
    message?.technicalDetail,
    ...asList(message?.chips),
  ]
    .map(value => String(value || "").toLowerCase())
    .join(" ");
  return Boolean(
    kind === "proof" ||
      kind.includes("artifact") ||
      label.includes("runtime output artifact") ||
      label.includes("proof artifact") ||
      id.includes("runtime-artifact") ||
      text.includes("mission_artifact_runtime_output") ||
      text.includes("runtime_output.txt") ||
      text.includes("nas audit fluxio.live_nas_system_audit_snapshot"),
  );
}

function isOperatorFollowUpAgentMessage(message) {
  if (!message || isProofArtifactAgentMessage(message) || isRuntimeOutputAgentMessage(message)) {
    return false;
  }
  const label = String(message?.label || message?.roleLabel || "").toLowerCase();
  const kind = String(message?.kind || message?.messageKind || "").toLowerCase();
  const id = String(message?.id || "").toLowerCase();
  const text = [
    message?.title,
    message?.detail,
    message?.message,
    message?.content,
  ]
    .map(value => String(value || "").trim())
    .filter(Boolean)
    .join("\n");
  if (!text) {
    return false;
  }
  if (isGeneratedContextFollowUpText(text)) {
    return false;
  }
  return Boolean(
    label === "mission.follow_up" ||
      label === "operator.followup" ||
      label === "operator.follow_up" ||
      label === "operator.message" ||
      kind === "mission.follow_up" ||
      kind === "operator.followup" ||
      kind === "operator.follow_up" ||
      kind === "operator.message" ||
      id.includes(":mission.follow_up:") ||
      id.includes(":operator.followup:"),
  );
}

function isGeneratedContextFollowUpText(text) {
  const normalizedText = String(text || "").toLowerCase().replace(/\s+/g, " ").trim();
  const contextMarkers = [
    "active rule set:",
    "workspace:",
    "workspace path:",
    "mission context:",
    "mission id:",
    "rule intent:",
    "rule set intent:",
    "approval-sensitive actions:",
    "active skills:",
    "route for ",
    "runtime focus:",
    "attachment metadata:",
    "do not restate this routing/context block",
  ];
  const markerCount = contextMarkers.filter(marker => normalizedText.includes(marker)).length;
  return Boolean(
    normalizedText.startsWith("you are replying inside fluxio agent live") ||
    normalizedText.startsWith("you are hermes, the runtime answering a fluxio-selected mission follow-up") ||
      normalizedText.startsWith("mission context:") ||
      markerCount >= 2 ||
      (
        markerCount >= 1 &&
        (
          normalizedText.includes("do not restate this routing/context block") ||
          normalizedText.includes("provided mission context") ||
          normalizedText.includes("normal chat behavior")
        )
      ) ||
      normalizedText.startsWith("active rule set:") ||
      normalizedText.startsWith("workspace:") ||
      normalizedText.startsWith("workspace path:") ||
      normalizedText.startsWith("mission id:") ||
      normalizedText.startsWith("mission:") ||
      normalizedText.startsWith("rule intent:") ||
      normalizedText.startsWith("rule set intent:") ||
      normalizedText.startsWith("rule-set route for") ||
      normalizedText.startsWith("approval-sensitive actions:") ||
      normalizedText.startsWith("active skills:") ||
      normalizedText.startsWith("route preference for") ||
      normalizedText.startsWith("route for ") ||
      normalizedText.startsWith("runtime focus:") ||
      normalizedText.startsWith("runtime preference:") ||
      normalizedText.startsWith("attachment metadata:") ||
      normalizedText.startsWith("do not restate this routing/context block"),
  );
}

function isVerificationProbeDialogueText(text) {
  const normalizedText = String(text || "").toLowerCase().replace(/\s+/g, " ").trim();
  return Boolean(
    normalizedText.startsWith("in one sentence, tell me what you can verify about this fluxio agent live mission thread") ||
      normalizedText.startsWith("in one sentence, what can you verify about this f1 telemetry agent live thread") ||
      (
        normalizedText.startsWith("i can verify") &&
        normalizedText.includes("hermes cli agent") &&
        normalizedText.includes("agent live mission thread")
      ) ||
      (
        normalizedText.startsWith("i can verify") &&
        normalizedText.includes("thread is specifically about f1 telemetry") &&
        normalizedText.includes("workspace")
      ) ||
      (
        normalizedText.startsWith("i can verify only that this is the first turn of the thread") &&
        normalizedText.includes("no prior mission state")
      )
  );
}

function isTrustedLiveDialogueSource(message) {
  const source = String(message?.source || "").trim().toLowerCase();
  return [
    "operator-submitted",
    "backend-model-message",
    "backend-runtime-reply",
    "runtime-pending",
    "runtime-compartment",
    "runtime_compartment",
  ].includes(source);
}

function hasTrustedRuntimeReply(messages) {
  return asList(messages).some(message => {
    const role = String(message?.role || "").toLowerCase();
    const source = String(message?.source || "").trim().toLowerCase();
    return role === "assistant" && ["backend-model-message", "backend-runtime-reply", "runtime-compartment", "runtime_compartment"].includes(source);
  });
}

function isHermesDialogueReplyAgentMessage(message) {
  if (!message || isProofArtifactAgentMessage(message) || isRuntimeOutputAgentMessage(message) || isOperatorFollowUpAgentMessage(message)) {
    return false;
  }
  const label = String(message?.label || message?.roleLabel || "").toLowerCase();
  const text = String(message?.title || message?.detail || message?.message || message?.content || "").trim();
  if (!text || text.length < 24 || isVerificationProbeDialogueText(text)) {
    return false;
  }
  if (!(
    label.includes("hermes runtime output") ||
    label.includes("hermes reply") ||
    label.includes("openclaw runtime output") ||
    label.includes("openclaw reply")
  )) {
    return false;
  }
  if (label.includes("lane_control") || label.includes("lane control")) {
    return false;
  }
  if (/^\s*(?:[-*]|\d+[.)])\s+/.test(text)) {
    return false;
  }
  if (/\b(?:pass|fail|wait|status)\s*:|runtime output:|raw action output|proof_digest|delivery_receipts?|nas audit|python -m|lane control receipt|recorded runtime for planner|\.json\b|\.py\b/i.test(text)) {
    return false;
  }
  return /[.!?]/.test(text);
}

function isAgentDialogueTurn(message) {
  if (!message || isProofArtifactAgentMessage(message)) {
    return false;
  }
  const role = String(message?.role || "").toLowerCase();
  const label = String(message?.label || message?.roleLabel || "").toLowerCase();
  const kind = String(message?.kind || message?.messageKind || "").toLowerCase();
  const text = [
    message?.title,
    message?.detail,
    message?.message,
    message?.content,
  ]
    .map(value => String(value || "").trim())
    .filter(Boolean)
    .join("\n");
  if (
    !text ||
    isVerificationProbeDialogueText(text) ||
    isControlRoomBookkeepingAgentMessage(message) ||
    isSyntheticAgentOverviewMessage(message)
  ) {
    return false;
  }
  if (isGeneratedContextFollowUpText(text)) {
    return false;
  }
  if (isMissionEventAgentMessage(message)) {
    return false;
  }
  if (message?.source && !isTrustedLiveDialogueSource(message)) {
    return false;
  }
  if (isOperatorFollowUpAgentMessage(message)) {
    return true;
  }
  if (isHermesDialogueReplyAgentMessage(message)) {
    return true;
  }
  if (message?.conversationTurn === true || kind === "dialogue" || kind === "chat") {
    return true;
  }
  if (role === "user" || role === "operator") {
    return true;
  }
  return Boolean(
    message?.chatPreferred === true &&
      !message?.traceOnly &&
      !label.includes("runtime output artifact") &&
      !label.includes("control-room") &&
      !label.includes("provider route") &&
      !label.includes("runtime heartbeat"),
  );
}

function isMissionEventAgentMessage(message) {
  if (!message || isOperatorFollowUpAgentMessage(message) || isHermesDialogueReplyAgentMessage(message)) {
    return false;
  }
  const label = String(message?.label || message?.roleLabel || "").toLowerCase();
  const kind = String(message?.kind || message?.messageKind || "").toLowerCase();
  const title = String(message?.title || "").toLowerCase();
  const detail = String(message?.detail || message?.message || message?.content || "").toLowerCase();
  const text = [title, detail].filter(Boolean).join("\n");
  return Boolean(
    (label.startsWith("mission.") || kind.startsWith("mission.")) &&
      !label.includes("follow") &&
      !kind.includes("follow")
  ) || Boolean(
    label.includes("action_history") ||
      label.includes("runtime evidence") ||
      label.includes("runtime budget") ||
      label.includes("resume dispatched") ||
      title.includes("runtime budget") ||
      title.includes("resume was dispatched") ||
      title.includes("recorded hermes runtime evidence") ||
      text.includes("completed with exit code") ||
      text.includes("moved to a dedicated isolated task lane")
  );
}

function isRuntimeActivityAgentMessage(message) {
  if (!message || isAgentDialogueTurn(message) || isProofArtifactAgentMessage(message)) {
    return false;
  }
  const label = String(message?.label || message?.roleLabel || "").toLowerCase();
  const kind = String(message?.kind || message?.messageKind || "").toLowerCase();
  return Boolean(
    kind === "activity" ||
      label.includes("hermes session transcript") ||
      label.includes("planner") ||
      label.includes("runtime") ||
      message?.processMessage ||
      message?.technicalDetail,
  );
}

function runtimeOutputText(message) {
  const reportSourceText = [
    message?.title,
    message?.detail,
    message?.message,
    message?.content,
    message?.technicalDetail,
  ]
    .map(value => String(value || "").trim())
    .filter(Boolean)
    .join("\n");
  const normalizedReportSourceText = stripRuntimeNormalizationLines(reportSourceText);
  const match = normalizedReportSourceText.match(/(?:runtime output|raw action output)\s*:\s*([\s\S]+)/i);
  const rawBody = String(match?.[1] || "").trim();
  if (!rawBody) {
    const label = String(message?.label || message?.roleLabel || "").toLowerCase();
    if (
      !isRuntimeNormalizationNoiseMessage(message) &&
      (label.includes("runtime output") || label.includes("runtime evidence") || label.includes("session.completed"))
    ) {
      return normalizedReportSourceText.trim();
    }
    return "";
  }
  return rawBody
    .split(/\s+[·]\s+(?:Action|Target|Command|Gate|Result|Error|Revision|Active step)\s*:/i)[0]
    .split(/\n\s*\{\s*["{]/)[0]
    .trim();
}

function firstUsefulRuntimeLine(text) {
  return String(text || "")
    .split(/\r?\n/)
    .map(line => line.replace(/^#{1,6}\s*/, "").replace(/^[-*]\s*/, "").trim())
    .find(line =>
      line &&
      !/^objective\s*:/i.test(line) &&
      !/^triggered by step\s*:/i.test(line) &&
      !/^(what changed|concrete verification|live-only inputs|status|runtime output)\b.*:\s*$/i.test(line)
    ) || "";
}

function finalAssistantMessageFromRuntimeOutput(text) {
  const cleaned = String(text || "")
    .replace(/^\s*(?:runtime output|raw action output)\s*:\s*/i, "")
    .replace(/^\s*Mission\s+\S+\s+live runtime output\s*\([^)]+\)\s*/i, "")
    .trim();
  if (/^OpenRuntime returned a real result for this mission\b/i.test(cleaned)) {
    return cleaned;
  }
  if (!cleaned || !/(^|\n)\s*(?:artifact|preview url|route)\s*:/i.test(cleaned)) {
    return "";
  }
  const lines = cleaned
    .split(/\r?\n/)
    .map(line => line.replace(/^[-*]\s*/, "").trim())
    .filter(Boolean);
  const headline =
    lines.find(line =>
      !/^(artifact|preview url|route|command|status)\s*:/i.test(line) &&
        !/^\/volume\d+\//i.test(line) &&
        !/^https?:\/\//i.test(line) &&
        !/^\/api\/artifact\b/i.test(line),
    ) || "";
  const route = lines.find(line => /^route\s*:/i.test(line)) || "";
  const facts = lines
    .filter(line =>
      line !== headline &&
      !/^(artifact|preview url|route|command|status)\s*:/i.test(line) &&
      !/^\/volume\d+\//i.test(line) &&
      !/^https?:\/\//i.test(line) &&
      !/^\/api\/artifact\b/i.test(line),
    )
    .slice(0, 4);
  const parts = [];
  if (headline) {
    parts.push(`OpenRuntime returned a real result for this mission: ${headline}.`);
  } else {
    parts.push("OpenRuntime returned a real result for this mission.");
  }
  if (facts.length) {
    parts.push(`Key output: ${facts.join(" ")}`);
  }
  if (route) {
    parts.push(route);
  }
  return parts.join("\n").trim();
}

function firstMeaningfulNotificationLine(item) {
  const text = [
    item?.agentMessage,
    item?.detail,
    item?.message,
    item?.summary,
    item?.title,
    item?.headline,
    item?.label,
  ]
    .map(value => String(value || "").trim())
    .filter(Boolean)
    .join("\n");
  return text
    .split(/\r?\n/)
    .map(line => line.replace(/^#{1,6}\s*/, "").replace(/^[-*]\s*/, "").trim())
    .find(line =>
      line &&
      !/^mission updates?$/i.test(line) &&
      !/^notification$/i.test(line) &&
      !/^slice$/i.test(line) &&
      !/^update$/i.test(line)
    ) || "";
}

function sanitizeDisplayTitle(value) {
  return String(value || "")
    .replace(/\bsystem-loss\s+improvement\s+mission\b/gi, "system improvement mission")
    .replace(/\bsystem\s+loss\s+improvement\s+mission\b/gi, "system improvement mission")
    .replace(/\bsystem-loss\b/gi, "system gap")
    .replace(/\bsystem\s+loss\b/gi, "system gap");
}

function notificationDisplayText(value) {
  return sanitizeDisplayTitle(value)
    .replace(/\bMission resume was dispatched asynchronously\.?/gi, "Resume request sent to the mission lane.")
    .replace(/\bMission resume dispatched asynchronously\.?/gi, "Resume request sent to the mission lane.")
    .replace(/\bproof artifacts\b/gi, "evidence attached");
}

function agentPlanStatusDisplayTitle(value) {
  const rawTitle = notificationDisplayText(value).trim();
  const controlCycleMatch = rawTitle.match(/^([a-z0-9_-]+)\s+control cycle finished with status\s+([a-z0-9_-]+)\.?$/i);
  if (controlCycleMatch) {
    const runtimeLabel = runtimeDisplayLabel(controlCycleMatch[1], titleizeToken(controlCycleMatch[1]));
    const status = controlCycleMatch[2].toLowerCase();
    if (status === "verification_failed") return `${runtimeLabel} control cycle needs verification.`;
    if (status === "needs_approval") return `${runtimeLabel} control cycle needs approval.`;
    if (status === "completed") return `${runtimeLabel} control cycle completed.`;
    if (status === "running") return `${runtimeLabel} control cycle is running.`;
    if (status === "queued") return `${runtimeLabel} control cycle is queued.`;
    if (status === "blocked") return `${runtimeLabel} control cycle is blocked.`;
    if (status === "failed") return `${runtimeLabel} control cycle failed.`;
    return `${runtimeLabel} control cycle is ${titleizeToken(status).toLowerCase()}.`;
  }
  return rawTitle
    .replace(/\bverification_failed\b/gi, "needs verification")
    .replace(/\bneeds_approval\b/gi, "needs approval")
    .replace(/\bhermes\b/g, "Hermes")
    .replace(/\bopenclaw\b/g, "OpenClaw");
}

function agentPlanStepDisplayTitle(message) {
  return agentPlanStatusDisplayTitle(agentMessageDisplayTitle(message));
}

function referenceNotificationId(item, index = 0) {
  const baseId = String(
    item?.id ||
      item?.notificationId ||
      item?.eventId ||
      item?.event_id ||
      [
        item?.missionId || item?.mission_id || "control-room",
        item?.kind || item?.type || "notification",
        item?.createdAt || item?.timestamp || item?.time || index,
        item?.title || item?.headline || item?.message || "",
      ].join(":"),
  ).trim();
  return `${baseId || "notification"}:${index}`;
}

function agentMessageDisplayTitle(message) {
  if (isHermesDialogueReplyAgentMessage(message)) {
    const replyText = String(message?.title || message?.detail || message?.message || message?.content || "").trim();
    return replyText.length > 220 ? `${replyText.slice(0, 217).trim()}...` : replyText || `${messageRuntimeDisplayLabel(message)} reply`;
  }
  if (isOperatorFollowUpAgentMessage(message)) {
    const followUpText = String(message?.title || message?.detail || message?.message || message?.content || "")
      .replace(/^follow-up evidence from codex on\s+.*?z:\s*/i, "")
      .trim();
    const firstSentence = followUpText.split(/(?<=[.!?])\s+/)[0] || followUpText;
    return firstSentence.length > 180 ? `${firstSentence.slice(0, 177).trim()}...` : firstSentence || "Operator follow-up";
  }
  const runtimeText = runtimeOutputText(message);
  if (runtimeText) {
    const runtimeTitle = firstUsefulRuntimeLine(runtimeText)
      .replace(/\s+-\s+Objective\s*:\s*[\s\S]*$/i, "")
      .trim();
    if (runtimeTitle) return runtimeTitle;
  }
  return message?.title || message?.label || titleizeToken(message?.role || "agent");
}

function agentMessageDisplayDetail(message) {
  const runtimeText = runtimeOutputText(message);
  if (runtimeText) return runtimeText;
  return message?.detail || message?.content || message?.message || message?.technicalDetail || "";
}

function isControlRoomBookkeepingAgentMessage(message) {
  const label = String(message?.label || message?.roleLabel || "").toLowerCase();
  const title = String(message?.title || "").toLowerCase();
  return (
    label.includes("control-room") ||
    label.includes("provider route truth") ||
    label.includes("runtime heartbeat") ||
    title.includes(" is still cycling") ||
    title.includes("heartbeat")
  );
}

function isRuntimeTranscriptIntegrityWarning(message) {
  const label = String(message?.label || message?.roleLabel || "").toLowerCase();
  const title = String(message?.title || "").toLowerCase();
  return (
    label.includes("runtime transcript integrity") ||
    title.includes("hermes session transcript is not attached")
  );
}

function isCriticalRuntimeStatusMessage(message) {
  if (!message || isProofArtifactAgentMessage(message)) {
    return false;
  }
  const label = String(message?.label || message?.roleLabel || "").toLowerCase();
  const kind = String(message?.kind || message?.messageKind || "").toLowerCase();
  const tone = String(message?.tone || message?.status || "").toLowerCase();
  const text = [
    label,
    kind,
    tone,
    message?.title,
    message?.detail,
    message?.message,
    message?.content,
    message?.technicalDetail,
    ...asList(message?.chips),
  ]
    .map(value => String(value || "").toLowerCase())
    .join(" ");
  const runtimeLike =
    message?.processMessage ||
    label.includes("runtime") ||
    label.includes("hermes") ||
    label.includes("openclaw") ||
    label.includes("session") ||
    kind.includes("runtime") ||
    kind.includes("session");
  return Boolean(
    runtimeLike &&
      (
        tone === "bad" ||
        /session\.failed|runtime failure|provider_auth_unavailable|not authenticated|logged out|failed|blocked|error|stale/.test(text)
      ),
  );
}

function isSyntheticAgentOverviewMessage(message) {
  const id = String(message?.id || "").toLowerCase();
  const label = String(message?.label || message?.roleLabel || "").trim().toLowerCase();
  return (
    id.startsWith("mission-review-") ||
    label === "mission review" ||
    label === "control-room mission state"
  );
}

function isLiveRuntimeReportMessage(message) {
  if (
    !message ||
    isRuntimeNormalizationNoiseMessage(message) ||
    (message.traceOnly && !isCriticalRuntimeStatusMessage(message)) ||
    isControlRoomBookkeepingAgentMessage(message) ||
    isSyntheticAgentOverviewMessage(message) ||
    isRuntimeTranscriptIntegrityWarning(message)
  ) {
    return false;
  }
  const label = String(message?.label || message?.roleLabel || "").toLowerCase();
  const role = String(message?.role || "").toLowerCase();
  const hasBody = Boolean(
    String(message?.detail || message?.message || message?.content || message?.technicalDetail || "").trim(),
  );
  return Boolean(
    isRuntimeOutputAgentMessage(message) ||
      label.includes("hermes session transcript") ||
      label.includes("hermes runtime output") ||
      label.includes("openclaw session transcript") ||
      label.includes("openclaw runtime output") ||
      (hasBody && message?.processMessage && (role === "runtime" || role === "assistant")) ||
      (hasBody && label.includes("runtime")),
  );
}

function isRuntimeNormalizationNoiseMessage(message) {
  const bodyFields = [
    message?.title,
    message?.detail,
    message?.message,
    message?.content,
    message?.technicalDetail,
  ];
  const rawBody = bodyFields
    .map(value => String(value || "").trim())
    .filter(Boolean)
    .join("\n");
  if (!/\bNormalized model\b.+\bfor\s+opencode-go\b/i.test(rawBody)) {
    return false;
  }
  return !stripRuntimeNormalizationLines(rawBody)
    .replace(/\bsession_id:\s*\S+/gi, "")
    .trim();
}

function stripRuntimeNormalizationLines(value) {
  return String(value || "")
    .split(/\r?\n/)
    .map(line => line.trim())
    .filter(line => line && !/\bNormalized model\b.+\bfor\s+opencode-go\b/i.test(line))
    .join("\n")
    .trim();
}

function isRuntimeNormalizationNoiseEntry(entry) {
  return isRuntimeNormalizationNoiseMessage(entry?.message || entry);
}

function hasNonNormalizationRuntimeReportEntry(entry) {
  const message = entry?.message || entry;
  return isLiveRuntimeReportMessage(message) && !isRuntimeNormalizationNoiseMessage(message);
}

function filterRuntimeNormalizationEntriesWhenPossible(entries) {
  const rows = asList(entries);
  return rows.some(hasNonNormalizationRuntimeReportEntry)
    ? rows.filter(entry => !isRuntimeNormalizationNoiseEntry(entry))
    : rows;
}

function isEmptyBookkeepingAgentMessage(message) {
  if (!message) return true;
  if (isCriticalRuntimeStatusMessage(message)) return false;
  if (message.traceOnly) return true;
  const label = String(message?.label || message?.roleLabel || "").toLowerCase();
  const title = String(message?.title || "").trim().toLowerCase();
  const detailText = [
    message?.detail,
    message?.message,
    message?.content,
    message?.technicalDetail,
  ]
    .map(value => String(value || "").trim())
    .filter(Boolean)
    .join("\n");
  if (detailText) return false;
  return (
    label.includes("hermes session decision") ||
    label.includes("hermes session next action") ||
    (
      label.includes("hermes session note") &&
      (
        title.startsWith("execution policy:") ||
        title.startsWith("runtime controls:")
      )
    )
  );
}

function compactAgentMessages(messages) {
  const rows = [];
  let lowSignalCount = 0;
  let latestLowSignal = null;
  for (const message of asList(messages)) {
    if (isLowSignalAgentMessage(message)) {
      lowSignalCount += 1;
      latestLowSignal = message;
      continue;
    }
    rows.push(message);
  }
  if (lowSignalCount > 0) {
    rows.unshift({
      ...(latestLowSignal || {}),
      id: `runtime-heartbeat-summary-${lowSignalCount}`,
      role: "runtime",
      label: "Runtime heartbeat",
      title: `${lowSignalCount} low-signal runtime heartbeat${lowSignalCount === 1 ? "" : "s"} collapsed`,
      detail: "The full heartbeat stream stays in live evidence; the main thread shows decisions, blockers, tool output, and slice progress.",
      tone: "neutral",
      traceOnly: true,
      chatPreferred: false,
      chips: ["collapsed", "live"],
    });
  }
  return rows;
}

function orderedAgentMessagesNewestFirst(messages) {
  return asList(messages)
    .map((message, index) => {
      const rawTimestamp = message?.createdAt || message?.timestamp || message?.time || message?.updatedAt || "";
      const parsedTimestamp = rawTimestamp ? Date.parse(rawTimestamp) : Number.NaN;
      return {
        message,
        index,
        timestamp: Number.isFinite(parsedTimestamp) ? parsedTimestamp : 0,
      };
    })
    .sort((left, right) => {
      if (right.timestamp !== left.timestamp) return right.timestamp - left.timestamp;
      return right.index - left.index;
    })
    .map(item => item.message);
}

function orderedAgentDialogueChronological(messages) {
  return asList(messages)
    .map((message, index) => {
      const rawTimestamp = message?.createdAt || message?.timestamp || message?.time || message?.updatedAt || "";
      const parsedTimestamp = rawTimestamp ? Date.parse(rawTimestamp) : Number.NaN;
      return {
        message,
        index,
        timestamp: Number.isFinite(parsedTimestamp) ? parsedTimestamp : 0,
      };
    })
    .sort((left, right) => {
      if (left.timestamp !== right.timestamp) return left.timestamp - right.timestamp;
      return left.index - right.index;
    })
    .map(item => item.message);
}

function uniqueRuntimeOutputMessages(messages) {
  const seen = new Set();
  const rows = [];
  for (const message of asList(messages)) {
    const body = runtimeOutputText(message)
      .replace(/\s+/g, " ")
      .trim()
      .slice(0, 1200);
    const key = [
      message?.missionId || message?.mission_id || "",
      message?.runtimeId || message?.runtime_id || "",
      body || stableAgentMessageKey(message, ""),
    ].join(":");
    if (!key || seen.has(key)) continue;
    seen.add(key);
    rows.push(message);
  }
  return rows;
}

function uniqueAgentDialogueMessages(messages) {
  const seen = new Set();
  const rows = [];
  for (const message of asList(messages)) {
    const key = [
      isOperatorFollowUpAgentMessage(message) ? "operator-follow-up" : isHermesDialogueReplyAgentMessage(message) ? "hermes-reply" : message?.role || "",
      String(message?.label || message?.roleLabel || "").toLowerCase(),
      String(message?.title || "").replace(/\s+/g, " ").trim().toLowerCase(),
      String(message?.detail || message?.message || message?.content || "").replace(/\s+/g, " ").trim().toLowerCase(),
      String(message?.createdAt || message?.timestamp || message?.time || "").slice(0, 19),
    ]
      .filter(Boolean)
      .join(":")
      .slice(0, 1500);
    if (key && seen.has(key)) {
      continue;
    }
    if (key) {
      seen.add(key);
    }
    rows.push(message);
  }
  return rows;
}

function visibleAgentMessages(messages, limit = 36, priorityLimit = 8, options = {}) {
  const requireRuntimeReports = Boolean(options?.requireRuntimeReports);
  const requireTrustedDialogue = Boolean(options?.requireTrustedDialogue);
  const baseRows = asList(messages).filter(message => !isEmptyBookkeepingAgentMessage(message));
  const hasNonNormalizationRuntimeReport = Boolean(
    requireRuntimeReports &&
      baseRows.some(message => isLiveRuntimeReportMessage(message) && !isRuntimeNormalizationNoiseMessage(message)),
  );
  const rows = hasNonNormalizationRuntimeReport
    ? baseRows.filter(message => !isRuntimeNormalizationNoiseMessage(message))
    : baseRows;
  const dialogueRows = uniqueAgentDialogueMessages(
    rows.filter(message => isAgentDialogueTurn(message) && (!requireTrustedDialogue || isTrustedLiveDialogueSource(message))),
  );
  if (dialogueRows.length > 0) {
    return orderedAgentDialogueChronological(
      dialogueRows.length <= limit ? dialogueRows : dialogueRows.slice(-limit),
    );
  }
  const runtimeOutputRows = uniqueRuntimeOutputMessages(
    rows.filter(message => isRuntimeOutputAgentMessage(message) && !isProofArtifactAgentMessage(message)),
  );
  const reportRows = rows.filter(message => isLiveRuntimeReportMessage(message) && !isProofArtifactAgentMessage(message));
  const nonNormalizationReportRows = reportRows.filter(message => !isRuntimeNormalizationNoiseMessage(message));
  const sourceRows = requireRuntimeReports
    ? nonNormalizationReportRows.length > 0
      ? nonNormalizationReportRows
      : reportRows.length > 0
        ? reportRows
      : []
    : runtimeOutputRows.length > 0
      ? runtimeOutputRows
      : reportRows.length > 0
        ? reportRows
        : rows.filter(message => !isControlRoomBookkeepingAgentMessage(message) && !isSyntheticAgentOverviewMessage(message));
  const priorityRows = requireRuntimeReports ? [] : runtimeOutputRows.slice(-priorityLimit);
  const seedRows = sourceRows.length <= limit ? sourceRows : sourceRows.slice(-limit);
  const seenKeys = new Set();
  const priorityKeys = new Set(
    priorityRows.map((message, index) => stableAgentMessageKey(message, `priority-${index}`)),
  );
  const orderedPriorityRows = orderedAgentMessagesNewestFirst(priorityRows);
  const orderedSeedRows = orderedAgentMessagesNewestFirst(seedRows);
  const mergedRows = [];
  const pushMessage = (message, fallback, { force = false } = {}) => {
    const key = stableAgentMessageKey(message, fallback);
    if (!key || seenKeys.has(key)) return;
    if (!force && priorityKeys.has(key)) return;
    seenKeys.add(key);
    mergedRows.push(message);
  };
  orderedPriorityRows.forEach((message, index) => pushMessage(message, `priority-${index}`, { force: true }));
  orderedSeedRows.forEach((message, index) => pushMessage(message, `tail-${index}`));
  return mergedRows.slice(0, limit);
}

function isMeaningfulDefaultAgentMessage(message) {
  if (!message || isLowSignalAgentMessage(message)) return false;
  const title = String(message?.title || "").toLowerCase();
  const label = String(message?.label || message?.roleLabel || "").toLowerCase();
  const detail = String(message?.detail || message?.message || "").trim();
  if (title.includes("low-signal runtime heartbeat") || title.includes("heartbeat") && label.includes("runtime heartbeat")) {
    return false;
  }
  if (isRuntimeOutputAgentMessage(message)) {
    return true;
  }
  return Boolean(
    detail ||
      message?.technicalDetail ||
      message?.processMessage ||
      message?.emphasis ||
      label.includes("hermes session transcript") ||
      label.includes("planner") ||
      label.includes("action") ||
      label.includes("mission review"),
  );
}

const TERMINAL_BUILDER_STATUSES = new Set(["completed", "done", "failed", "stopped", "cancelled", "canceled"]);
const ACTIVE_BUILDER_STATUSES = new Set(["active", "delegated", "needs approval", "needs review", "paused", "queued", "running"]);

function normalizedStatus(value) {
  return String(value || "").trim().toLowerCase();
}

function isActiveBuilderRow(row) {
  const status = normalizedStatus(row?.status || row?.statusLabel || row?.rawStatus);
  const tone = normalizedStatus(row?.statusTone || row?.tone);
  if (Number(row?.delegatedLaneCount || row?.delegatedSessions || 0) > 0) return true;
  if (TERMINAL_BUILDER_STATUSES.has(status)) return false;
  return ACTIVE_BUILDER_STATUSES.has(status) || tone === "running" || tone === "warn";
}

function isBlockedBuilderRow(row) {
  return Number(row?.blockedCount || row?.verificationFailures || row?.pendingApprovals || 0) > 0;
}

function sortLiveBuilderRows(rows) {
  return asList(rows).slice().sort((left, right) => {
    if (Boolean(right?.selected) !== Boolean(left?.selected)) return Number(Boolean(right?.selected)) - Number(Boolean(left?.selected));
    const activeDelta = Number(isActiveBuilderRow(right)) - Number(isActiveBuilderRow(left));
    if (activeDelta) return activeDelta;
    const blockedDelta = Number(isBlockedBuilderRow(right)) - Number(isBlockedBuilderRow(left));
    if (blockedDelta) return blockedDelta;
    return 0;
  });
}

function normalizePhoneMissionRow(item) {
  if (!item || typeof item !== "object") return null;
  const missionId = item.id || item.missionId || item.mission_id || "";
  const status = item.status || item.statusLabel || item?.state?.status || item.planner_loop_status || "live";
  const progressValue = clampPercent(item.progress ?? item?.liveProgress?.value);
  const blockerCount =
    Number(item.blockedCount || 0) +
    asList(item?.proof?.pending_approvals).length +
    asList(item?.state?.verification_failures).length;
  const delegatedLaneCount =
    Number(item.delegatedLaneCount || item.activeDelegatedLaneCount || item.delegatedLaneCount || 0) ||
    asList(item.delegated_runtime_sessions).filter(session =>
      !["completed", "failed", "stopped"].includes(String(session?.status || "").toLowerCase()),
    ).length;
  return {
    ...item,
    id: missionId,
    missionId,
    name: item.name || item.title || item.objective || missionId || "Live mission",
    title: item.title || item.name || item.objective || missionId || "Live mission",
    status,
    statusLabel: item.statusLabel || status,
    progress: progressValue == null ? item.progress || item?.liveProgress?.value || null : `${progressValue}%`,
    runtime: item.runtime || item.runtime_id || item.runtimeId || "",
    runtimeId: item.runtimeId || item.runtime_id || item.runtime || "",
    turningPoint:
      item.turningPoint ||
      item?.liveProgress?.nextAction ||
      item.nextAction ||
      item.summary ||
      item.description ||
      "",
    detail:
      item.detail ||
      item.summary ||
      item.description ||
      item?.proof?.summary ||
      item?.liveProgress?.label ||
      "",
    delegatedLaneCount,
    blockedCount: blockerCount,
  };
}

function isRealChangedItem(item) {
  const tuple = changedItemTuple(item);
  const path = normalizedChangedPath(tuple[0]);
  return path.length > 0 && path !== "changed-file";
}

function normalizedChangedPath(value) {
  return String(value || "").trim().toLowerCase();
}

function changedItemTuple(item) {
  if (typeof item === "string") return [item.trim(), "recorded", "file"];
  if (Array.isArray(item)) return [String(item[0] || "").trim(), String(item[1] || "recorded"), String(item[2] || "file")];
  if (!item || typeof item !== "object") return false;
  return [
    String(item.path || item.file || "").trim(),
    String(item.summary || item.status || "recorded").trim(),
    String(item.kind || "file").trim(),
  ];
}

const CONSISTENCY_STOP_WORDS = new Set([
  "about",
  "after",
  "agent",
  "also",
  "been",
  "before",
  "could",
  "from",
  "have",
  "hermes",
  "into",
  "just",
  "like",
  "make",
  "making",
  "message",
  "more",
  "only",
  "that",
  "their",
  "there",
  "these",
  "they",
  "this",
  "those",
  "turn",
  "very",
  "with",
  "would",
  "your",
]);

const CONSISTENCY_POSITIVE_TERMS = [
  "can",
  "able",
  "possible",
  "working",
  "works",
  "enabled",
  "ready",
  "completed",
  "done",
  "available",
  "succeeded",
];

const CONSISTENCY_NEGATIVE_TERMS = [
  "cannot",
  "can't",
  "unable",
  "impossible",
  "failed",
  "fails",
  "disabled",
  "blocked",
  "unavailable",
  "missing",
  "denied",
  "error",
];

function parseTimeMs(value) {
  if (!value) return 0;
  const timestamp = Date.parse(String(value));
  return Number.isFinite(timestamp) ? timestamp : 0;
}

function formatElapsedDuration(ms) {
  const safeMs = Math.max(0, Number(ms) || 0);
  if (safeMs < 1000) return `${safeMs}ms`;
  if (safeMs < 10_000) return `${(safeMs / 1000).toFixed(1)}s`;
  if (safeMs < 60_000) return `${Math.round(safeMs / 1000)}s`;
  const minutes = Math.floor(safeMs / 60_000);
  const seconds = Math.floor((safeMs % 60_000) / 1000);
  return `${minutes}m ${String(seconds).padStart(2, "0")}s`;
}

function extractLatencyMsFromMessage(message) {
  const text = [
    ...(asList(message?.chips).map(item => String(item || ""))),
    String(message?.detail || ""),
    String(message?.technicalDetail || ""),
  ].join(" ");
  const match = text.match(/\b(\d{2,6})\s*ms\b/i);
  if (!match) return 0;
  const value = Number(match[1]);
  return Number.isFinite(value) && value > 0 ? value : 0;
}

function tokenizeConsistencyText(value) {
  return String(value || "")
    .toLowerCase()
    .replace(/[^a-z0-9\s]/g, " ")
    .split(/\s+/)
    .map(token => token.trim())
    .filter(token => token.length >= 4 && !CONSISTENCY_STOP_WORDS.has(token));
}

function consistencyPolarityScore(value) {
  const text = String(value || "").toLowerCase();
  let score = 0;
  for (const token of CONSISTENCY_POSITIVE_TERMS) {
    if (text.includes(token)) score += 1;
  }
  for (const token of CONSISTENCY_NEGATIVE_TERMS) {
    if (text.includes(token)) score -= 1;
  }
  if (score === 0) return 0;
  return score > 0 ? 1 : -1;
}

function detectPotentialContradiction(messages, index) {
  const current = messages[index];
  if (!current || current.role !== "assistant") return null;
  const currentText = `${current.title || ""} ${current.detail || ""}`.trim();
  const currentPolarity = consistencyPolarityScore(currentText);
  if (!currentText || currentPolarity === 0) return null;
  const currentTokens = new Set(tokenizeConsistencyText(currentText));
  if (currentTokens.size < 2) return null;

  for (let i = index - 1; i >= 0; i -= 1) {
    const previous = messages[i];
    if (!previous || previous.role !== "assistant") {
      continue;
    }
    const previousText = `${previous.title || ""} ${previous.detail || ""}`.trim();
    const previousPolarity = consistencyPolarityScore(previousText);
    if (!previousText || previousPolarity === 0 || previousPolarity === currentPolarity) {
      continue;
    }
    const previousTokens = new Set(tokenizeConsistencyText(previousText));
    const overlap = Array.from(currentTokens).filter(token => previousTokens.has(token));
    if (overlap.length >= 2) {
      return {
        subject: overlap.slice(0, 3).join(", "),
        previousId: previous.id,
      };
    }
  }
  return null;
}

function artifactBackendBaseUrl() {
  const configured =
    import.meta.env?.VITE_FLUXIO_BACKEND_URL ||
    globalThis.window?.__FLUXIO_BACKEND_URL__ ||
    "";
  return String(configured || "").trim().replace(/\/$/, "");
}

function resolveReferenceArtifactUrl(value) {
  const source = String(value || "").trim();
  if (!source) return "";
  if (/^(data:|blob:|https?:\/\/)/i.test(source)) return source;
  if (source.startsWith("/api/artifact")) return `${artifactBackendBaseUrl()}${source}`;
  const params = new URLSearchParams({ path: source });
  return `${artifactBackendBaseUrl()}/api/artifact?${params.toString()}`;
}

function artifactUrlForRecord(record) {
  if (typeof record === "string") return resolveReferenceArtifactUrl(record);
  return resolveReferenceArtifactUrl(
    record?.artifactUrl ||
      record?.servedUrl ||
      record?.previewUrl ||
      record?.generatedPreview ||
      record?.previewSrc ||
      record?.outputPreview ||
      record?.imagePath ||
      record?.outputArtifactPath ||
      record?.artifactPath ||
      record?.path ||
      "",
  );
}

function artifactLabelForRecord(record, fallback = "generated artifact") {
  if (typeof record === "string") {
    return record.split(/[\\/]/).filter(Boolean).pop() || fallback;
  }
  return (
    record?.label ||
    record?.title ||
    record?.artifactId ||
    record?.requestId ||
    artifactLabelForRecord(record?.artifactPath || record?.path || "", fallback)
  );
}

function isImageArtifactPath(value) {
  return /\.(apng|avif|gif|jpe?g|png|svg|webp)(\?|#|$)/i.test(String(value || ""));
}

function isUsablePreviewUrl(value) {
  const source = String(value || "").trim();
  if (!source) return false;
  if (/^no\s+/i.test(source)) return false;
  if (/pending|unavailable|captured/i.test(source)) return false;
  return /^(https?:\/\/|\/control\b|\/api\/artifact\b|data:|blob:)/i.test(source);
}

function isEmbeddablePreviewUrl(value) {
  const source = String(value || "").trim();
  if (!isUsablePreviewUrl(source)) return false;
  const controlSource = source.startsWith("/control")
    ? source
    : /^https?:\/\//i.test(source)
      ? (() => {
          try {
            const parsed = new URL(source);
            return parsed.pathname === "/control" ? `${parsed.pathname}${parsed.search}` : "";
          } catch {
            return "";
          }
        })()
      : "";
  if (/surface=agent|mode=agent/i.test(controlSource)) return false;
  let isArtifactUrl = source.startsWith("/api/artifact");
  if (!isArtifactUrl && /^https?:\/\//i.test(source)) {
    try {
      isArtifactUrl = new URL(source).pathname.startsWith("/api/artifact");
    } catch {
      isArtifactUrl = false;
    }
  }
  if (!isArtifactUrl) return true;
  try {
    const parsed = source.startsWith("/api/artifact")
      ? new URL(source, globalThis.window?.location?.origin || "http://127.0.0.1")
      : new URL(source);
    const artifactId = parsed.searchParams.get("id") || "";
    if (/^[a-f0-9]{24}$/i.test(artifactId)) {
      return true;
    }
  } catch {
    // Fall through to extension-based artifact checks.
  }
  try {
    const decoded = decodeURIComponent(source);
    return /\.(html?|xhtml)(\?|#|$)/i.test(decoded);
  } catch {
    return /\.(html?|xhtml)(\?|#|$)/i.test(source);
  }
}

function isMissionPreviewUrl(value) {
  const source = String(value || "").trim();
  if (!isEmbeddablePreviewUrl(source)) return false;
  if (/^(https?:\/\/[^/]+)?\/control(?:\?|$)/i.test(source)) return false;
  if (/^https?:\/\//i.test(source)) {
    try {
      const parsed = new URL(source);
      if (!parsed.pathname.startsWith("/api/artifact")) {
        return false;
      }
    } catch {
      return false;
    }
  }
  return true;
}

function isLocalEmbeddablePreviewUrl(value) {
  const source = String(value || "").trim();
  if (!isEmbeddablePreviewUrl(source)) return false;
    if (/^(data:|blob:|\/api\/artifact\b)/i.test(source)) return true;
    if (/^\/(?!\/)/.test(source)) {
      return !/^\/control(?:[/?#]|$)/i.test(source) || !/surface=agent|mode=agent/i.test(source);
    }
    if (!/^https?:\/\//i.test(source)) return false;
    try {
      const parsed = new URL(source);
      const host = parsed.hostname.toLowerCase();
      const currentHost = String(globalThis.window?.location?.hostname || "").toLowerCase();
      if (host === currentHost && /^\/control(?:[/?#]|$)/i.test(parsed.pathname)) {
        return !/surface=agent|mode=agent/i.test(parsed.search);
      }
      return (
        host === "localhost" ||
      host === "127.0.0.1" ||
      host === "::1" ||
      (currentHost && host === currentHost)
    );
  } catch {
    return false;
  }
}

function isWorkbenchPreviewFrameUrl(value) {
  return isMissionPreviewUrl(value) || isLocalEmbeddablePreviewUrl(value);
}

function FluxioArtifactPreviewFrame({ className = "fluxos-live-preview-frame", frameKind = "agent", src, title }) {
  const [artifactHtml, setArtifactHtml] = useState("");
  const [artifactError, setArtifactError] = useState("");
  const source = String(src || "").trim();
  const resolvedSource = resolveReferenceArtifactUrl(source);
  const artifactFetchUrls = (() => {
    const urls = [];
    const addUrl = value => {
      const normalized = String(value || "").trim();
      if (normalized && !urls.includes(normalized)) urls.push(normalized);
    };
    const addBackendUrl = value => {
      const backendBase = artifactBackendBaseUrl();
      if (!backendBase) return;
      try {
        const parsed = value.startsWith("/api/artifact")
          ? new URL(value, globalThis.window?.location?.origin || "http://127.0.0.1")
          : new URL(value);
        if (parsed.pathname.startsWith("/api/artifact")) {
          addUrl(`${backendBase}${parsed.pathname}${parsed.search}`);
        }
      } catch {
        // Ignore malformed preview values; the normal iframe src remains as fallback.
      }
    };
    if (/^\/api\/artifact(?:\?|$)/i.test(source)) {
      addUrl(source);
      addBackendUrl(source);
    } else if (/(^|\/)api\/artifact(?:\?|$)/i.test(source) || /(^|\/)api\/artifact(?:\?|$)/i.test(resolvedSource)) {
      addUrl(resolvedSource || source);
      addUrl(source);
      addBackendUrl(resolvedSource || source);
      addBackendUrl(source);
    }
    return urls;
  })();
  const artifactFetchUrlKey = artifactFetchUrls.join("\n");

  useEffect(() => {
    if (!artifactFetchUrls.length) {
      setArtifactHtml("");
      setArtifactError("");
      return undefined;
    }
    let active = true;
    const controller = new AbortController();
    setArtifactHtml("");
    setArtifactError("");
    (async () => {
      let lastError = "";
      for (const url of artifactFetchUrls) {
        try {
          const response = await fetch(url, { credentials: "include", signal: controller.signal });
          const contentType = response.headers.get("content-type") || "";
          const text = await response.text();
          if (!response.ok) {
            throw new Error(`Artifact fetch failed with ${response.status}`);
          }
          if (!/html|xml|text/i.test(contentType) && !/^\s*<!doctype html|<html[\s>]/i.test(text)) {
            throw new Error(`Artifact content is not embeddable HTML (${contentType || "unknown content type"})`);
          }
          if (/\/api\/artifact/i.test(url) && /<script[^>]+\/src\/main/i.test(text) && !/data-real-agent-proof-artifact/i.test(text)) {
            throw new Error("Artifact endpoint returned the app shell instead of the artifact body");
          }
          if (active) {
            setArtifactHtml(text);
          }
          return;
        } catch (error) {
          if (error?.name === "AbortError") return;
          lastError = String(error?.message || error || "Artifact fetch failed");
        }
      }
      if (active) setArtifactError(lastError || "Artifact fetch failed");
    })();
    return () => {
      active = false;
      controller.abort();
    };
  }, [artifactFetchUrlKey]);

  const frameProps = frameKind === "workbench"
    ? { "data-workbench-preview-frame": "true" }
    : { "data-agent-preview-frame": "true" };

  return (
    <iframe
      {...frameProps}
      className={className}
      data-artifact-srcdoc={artifactHtml ? "true" : "false"}
      data-artifact-srcdoc-error={artifactError}
      src={artifactHtml ? undefined : source}
      srcDoc={artifactHtml || undefined}
      title={title}
    />
  );
}

function isFluxioControlUrl(value) {
  const source = String(value || "").trim();
  if (/^\/control(?:[/?#]|$)/i.test(source)) return true;
  if (!/^https?:\/\//i.test(source)) return false;
  try {
    return new URL(source).pathname === "/control";
  } catch {
    return false;
  }
}

function previewUrlCandidatesForMessage(message) {
  if (!message || typeof message !== "object") return [];
  const proofArtifacts = normalizeTurnProofArtifacts(message.turnReceipt?.proofArtifacts || message.proofArtifacts);
  return [
    message.previewUrl,
    message.preview_url,
    message.previewActionUrl,
    message.artifactUrl,
    message.servedUrl,
    message.reportUrl,
    message.screenshotUrl,
    message.path && isImageArtifactPath(message.path) ? message.path : "",
    ...proofArtifacts.map(proofArtifactHref),
  ].filter(Boolean);
}

function agentMessageKey(message, fallback = "") {
  if (!message || typeof message !== "object") return fallback;
  const directKey = message.id || message.messageId || message.turnId || message.eventId;
  if (directKey) return String(directKey);
  const semanticKey = [
    message.createdAt,
    message.label || message.roleLabel || message.role,
    message.title,
  ].filter(Boolean).join(":");
  return semanticKey || fallback;
}

function agentMessageFallbackKey(message, fallback = "") {
  if (!message || typeof message !== "object") return fallback;
  const semanticKey = [
    message.missionId || message.mission_id,
    message.runtimeId || message.runtime_id,
    message.createdAt || message.timestamp || message.time,
    message.label || message.roleLabel || message.role,
    message.title,
    message.detail || message.message || message.content,
    message.technicalDetail,
  ]
    .map(value => String(value || "").trim())
    .filter(Boolean)
    .join(":")
    .slice(0, 420);
  return semanticKey ? `message:${semanticKey}` : fallback;
}

function stableAgentMessageKey(message, fallback = "") {
  const fallbackKey = agentMessageFallbackKey(message, fallback);
  const missionKey = String(message?.missionId || message?.mission_id || "").trim();
  const runtimeKey = String(message?.runtimeId || message?.runtime_id || "").trim();
  if (isRuntimeOutputAgentMessage(message)) {
    const reportTitle = agentMessageDisplayTitle(message)
      .replace(/\s+/g, " ")
      .trim()
      .toLowerCase();
    const reportTimestamp = String(message?.createdAt || message?.timestamp || message?.time || "").trim();
    const reportBodyKey = runtimeOutputText(message)
      .replace(/\s+/g, " ")
      .trim()
      .slice(0, 320);
    const reportKey = [missionKey, runtimeKey, "runtime-report", reportTimestamp, reportTitle, reportBodyKey]
      .filter(Boolean)
      .join(":");
    if (reportKey) return reportKey;
  }
  const baseKey = agentMessageKey(message, fallbackKey);
  const directKey = String(message?.id || message?.messageId || message?.turnId || message?.eventId || "").trim();
  const contentKey = fallbackKey && fallbackKey !== baseKey ? fallbackKey : "";
  const scopedKey = [missionKey, runtimeKey, baseKey, contentKey || (!directKey ? fallbackKey : "")]
    .filter(Boolean)
    .join(":");
  return scopedKey || fallback;
}

function dialogueDuplicateKey(message) {
  if (!message || !isAgentDialogueTurn(message)) {
    return "";
  }
  const role = String(message.role || message.label || message.roleLabel || "").trim().toLowerCase();
  const body = [
    message.title,
    message.detail,
    message.message,
    message.content,
  ]
    .map(value => String(value || "").replace(/\s+/g, " ").trim())
    .filter(Boolean)
    .join("\n")
    .toLowerCase();
  return role && body ? `${role}:${body}` : "";
}

function dialogueEntryEvidenceScore(entry) {
  const message = entry?.message || {};
  return [
    message.turnReceipt,
    message.technicalDetail,
    asList(message.chips).length,
    message.createdAt || message.timestamp,
  ].reduce((score, value) => score + (value ? 1 : 0), 0);
}

function compactAdjacentDuplicateDialogueEntries(entries) {
  const compacted = [];
  asList(entries).forEach(entry => {
    const key = dialogueDuplicateKey(entry?.message);
    const previous = compacted[compacted.length - 1];
    if (key && previous && dialogueDuplicateKey(previous.message) === key) {
      if (dialogueEntryEvidenceScore(entry) > dialogueEntryEvidenceScore(previous)) {
        compacted[compacted.length - 1] = entry;
      }
      return;
    }
    compacted.push(entry);
  });
  return compacted;
}

function isGenericProcessLabel(value) {
  return String(value || "").trim().toLowerCase() === "process message";
}

function isRouteMetadataPreviewText(value) {
  return /^(chat:|route:|provider:|model:|effort:|openclaw:|hermes:)/i.test(String(value || "").trim());
}

function agentPreviewTitle(item) {
  const title = String(item?.title || "").trim();
  const label = String(item?.label || "").trim();
  if (title && !isGenericProcessLabel(title)) return title;
  if (label && !isGenericProcessLabel(label)) return label;
  return "Live mission update";
}

function agentPreviewDetail(item) {
  const detail = String(item?.detail || item?.technicalDetail || "").trim();
  if (detail && detail !== item?.title && !isRouteMetadataPreviewText(detail)) return detail;
  const chips = asList(item?.chips).map(value => String(value || "").trim()).filter(Boolean);
  if (chips.length) return chips.slice(0, 3).join(" · ");
  return String(item?.meta || item?.status || "Current Agent message").trim();
}

function dotToneClass(tone) {
  if (tone === "good" || tone === "completed") {
    return "good";
  }
  if (tone === "warn" || tone === "running") {
    return "warn";
  }
  if (tone === "bad" || tone === "failed") {
    return "bad";
  }
  return "neutral";
}

const HOME_CARDS = [
  {
    id: "agent",
    title: "Agent",
    copy: "Ask Fluxio to plan, build, check, and keep progress visible.",
    tone: "blue",
    icon: Sparkles,
  },
  {
    id: "builder",
    title: "Builder",
    copy: "Create and manage projects with powerful tools.",
    tone: "gold",
    icon: Hammer,
  },
  {
    id: "phone",
    title: "Phone",
    copy: "Watch live mission progress and notifications from a compact mobile surface.",
    tone: "blue",
    icon: Smartphone,
  },
  {
    id: "skills",
    title: "Skills",
    copy: "Manage reusable procedures, trigger conditions, and agent behaviors.",
    tone: "blue",
    icon: Grid2x2,
  },
  {
    id: "rule-sets",
    title: "Workflows",
    copy: "Control approvals, file scope, commands, runtimes, and autonomy boundaries.",
    tone: "gold",
    icon: Shield,
  },
  {
    id: "images",
    title: "Images",
    copy: "Layer, edit, compare, and continue image generations from precise manual compositions.",
    tone: "blue",
    icon: Palette,
  },
];

function RailBrand() {
  return (
    <div className="reference-brand">
      <div aria-hidden="true" className="reference-brand-mark">
        <span />
        <span />
        <span />
      </div>
      <strong>Fluxio</strong>
    </div>
  );
}

function RailItem({ active = false, icon: Icon, label, onClick, tone = "neutral" }) {
  return (
    <button
      className={cx("reference-rail-item", active && "active", `tone-${tone}`)}
      onClick={onClick}
      type="button"
    >
      <Icon size={19} strokeWidth={1.9} />
      <span>{label}</span>
    </button>
  );
}

function TopbarPill({ icon: Icon, label, active = false, dot = false, onClick }) {
  return (
    <button className={cx("reference-topbar-pill", active && "active")} onClick={onClick} type="button">
      <Icon size={17} strokeWidth={1.9} />
      <span>{label}</span>
      {dot ? <span className="reference-live-dot" /> : null}
    </button>
  );
}

function IconButton({ icon: Icon, label, onClick }) {
  return (
    <button aria-label={label} className="reference-icon-button" onClick={onClick} type="button">
      <Icon size={18} strokeWidth={1.9} />
    </button>
  );
}

function joinEditorLines(lines) {
  return asList(lines).join("\n");
}

function SidebarProfile() {
  return (
    <div className="reference-sidebar-profile">
      <div className="reference-sidebar-avatar">OP</div>
      <div className="reference-sidebar-profile-copy">
        <strong>Orbit Pro</strong>
        <span>Pro Plan</span>
      </div>
      <ChevronDown size={18} strokeWidth={1.9} />
    </div>
  );
}

function FluxioRoleRouteChooser({
  layout = "inline",
  onClose,
  onLayoutChange,
  onTutorialToggle,
  routeControls,
  showLayoutSwitch = true,
  tutorialOpen = false,
}) {
  const roles = asList(routeControls?.routeOptions?.roles).length
    ? asList(routeControls.routeOptions.roles).map(option => String(option?.value || option || ""))
    : ["planner", "backend", "frontend", "executor", "verifier"];
  const providers = asList(routeControls?.routeOptions?.providers);
  const models = asList(routeControls?.routeOptions?.models);
  const efforts = asList(routeControls?.routeOptions?.efforts);
  const runtimes = asList(routeControls?.routeOptions?.runtimes);
  const routeByRole = routeControls?.routeByRole || {};
  const [openRole, setOpenRole] = useState("");
  const activeRole = roles.includes(openRole) ? openRole : "";
  const activeRoute = activeRole ? routeByRole[activeRole] || {} : {};
  const providerValue = String(activeRoute.provider || "openai-codex");
  const modelValue = String(activeRoute.model || "");
  const effortValue = String(activeRoute.effort || "default").toLowerCase();
  const runtimeValue = String(activeRoute.runtimeId || activeRoute.runtime_id || activeRoute.runtime || "hermes");
  const isDrawer = layout === "drawer";

  const optionValue = option => String(option?.value || option || "");
  const selectRole = role => {
    const nextRole = openRole === role ? "" : role;
    setOpenRole(nextRole);
    if (nextRole) routeControls?.onRoleChange?.(nextRole);
  };
  const changeActiveRoute = (field, value) => {
    if (!activeRole) return;
    routeControls?.onRoleFieldChange?.(activeRole, field, value);
  };

  return (
    <section
      aria-label="Planner, backend, frontend, executor, and verifier route"
      className={cx("fluxos-role-route-chooser", isDrawer ? "is-drawer" : "is-inline")}
      data-agent-role-route-chooser="true"
      data-orchestration-layout={isDrawer ? "drawer" : "inline"}
    >
      <div className="fluxos-role-route-head">
        <div>
          <span>Orchestration</span>
          <strong>Configure the agent team</strong>
          <small>Runtime, provider, model, and reasoning are saved per role.</small>
        </div>
        <div className="fluxos-role-route-head-actions">
          {showLayoutSwitch ? (
            <div aria-label="Orchestration layout" className="fluxos-orchestration-layout-switch" role="group">
              <button
                aria-pressed={!isDrawer}
                className={!isDrawer ? "active" : ""}
                data-orchestration-layout-choice="inline"
                onClick={() => onLayoutChange?.("inline")}
                type="button"
              >
                Inline
              </button>
              <button
                aria-pressed={isDrawer}
                className={isDrawer ? "active" : ""}
                data-orchestration-layout-choice="drawer"
                onClick={() => onLayoutChange?.("drawer")}
                type="button"
              >
                Drawer
              </button>
            </div>
          ) : null}
          <button
            aria-expanded={tutorialOpen}
            className="fluxos-orchestration-help"
            data-orchestration-tutorial-toggle="true"
            onClick={() => onTutorialToggle?.(!tutorialOpen)}
            type="button"
          >
            <CircleHelp aria-hidden="true" size={14} strokeWidth={1.9} />
            How it works
          </button>
          {isDrawer ? (
            <button aria-label="Close orchestration" className="fluxos-orchestration-close" onClick={onClose} type="button">
              <X aria-hidden="true" size={17} strokeWidth={1.9} />
            </button>
          ) : null}
        </div>
      </div>
      <div className="fluxos-role-route-pills" role="group" aria-label="Agent roles">
        {roles.map(role => {
          const route = routeByRole[role] || {};
          const expanded = role === activeRole;
          return (
            <button
              aria-expanded={expanded}
              aria-pressed={expanded}
              className={cx(`role-${role}`, expanded && "active")}
              data-agent-role-route={role}
              key={role}
              onClick={() => selectRole(role)}
              type="button"
            >
              <span>{titleizeToken(role)}</span>
              <strong>{routeModelDisplayLabel(route.model || "Profile default")}</strong>
              <small>{routeProviderDisplayLabel(route.provider || "openai-codex")} · {titleizeToken(route.effort || "high")}</small>
            </button>
          );
        })}
      </div>
      {activeRole ? (
        <div className="fluxos-role-route-editor" data-agent-role-route-editor={activeRole}>
          <label>
            <span>Runtime</span>
            <select
              aria-label={`${titleizeToken(activeRole)} runtime`}
              onChange={event => changeActiveRoute("runtimeId", event.target.value)}
              value={runtimeValue}
            >
              {(runtimes.length ? runtimes : [{ value: "hermes", label: "Hermes" }, { value: "openclaw", label: "OpenClaw" }]).map(option => {
                const value = optionValue(option);
                return <option key={`${activeRole}-runtime-${value}`} value={value}>{option?.label || titleizeToken(value)}</option>;
              })}
            </select>
          </label>
          <label>
            <span>Provider</span>
            <select
              aria-label={`${titleizeToken(activeRole)} provider`}
              onChange={event => changeActiveRoute("provider", event.target.value)}
              value={providerValue}
            >
              {providers.map(option => {
                const value = optionValue(option);
                return <option key={`${activeRole}-provider-${value}`} value={value}>{option?.label || routeProviderDisplayLabel(value)}</option>;
              })}
            </select>
          </label>
          <label>
            <span>Model</span>
            <select
              aria-label={`${titleizeToken(activeRole)} model`}
              onChange={event => changeActiveRoute("model", event.target.value)}
              value={modelValue}
            >
              <option value="">Profile default</option>
              {models.map(option => {
                const value = optionValue(option);
                return <option key={`${activeRole}-model-${value}`} value={value}>{option?.label || routeModelDisplayLabel(value)}</option>;
              })}
            </select>
          </label>
          <label>
            <span>Reasoning</span>
            <select
              aria-label={`${titleizeToken(activeRole)} reasoning`}
              onChange={event => changeActiveRoute("effort", event.target.value)}
              value={effortValue}
            >
              {efforts.map(option => {
                const value = optionValue(option).toLowerCase();
                return <option key={`${activeRole}-effort-${value}`} value={value}>{option?.label || titleizeToken(value)}</option>;
              })}
            </select>
          </label>
          <button className="fluxos-role-route-save" onClick={() => routeControls?.onSave?.()} type="button">
            Save team route
          </button>
        </div>
      ) : null}
      {tutorialOpen ? (
        <section className="fluxos-orchestration-tutorial" data-orchestration-tutorial="true">
          <header>
            <BookOpen aria-hidden="true" size={16} strokeWidth={1.9} />
            <div>
              <strong>Build a route without duplicating controls</strong>
              <span>The same configuration powers both orchestration layouts.</span>
            </div>
          </header>
          <ol>
            <li><strong>Choose a role.</strong><span>Planner decides; executors modify; verifier challenges the result.</span></li>
            <li><strong>Choose its runtime.</strong><span>Runtime selects the harness. Provider and model select the intelligence inside it.</span></li>
            <li><strong>Leave reasoning on Default when unsure.</strong><span>Neyvia resolves a supported effort for that model; override it only for a deliberate cost/quality tradeoff.</span></li>
            <li><strong>Save, then launch.</strong><span>Storage is configured above because it applies to the whole session, not to one role.</span></li>
          </ol>
          <div className="fluxos-orchestration-guides">
            <details>
              <summary>What each role owns</summary>
              <div>
                <p><strong>Planner</strong><span>Turns the request into a bounded contract and route.</span></p>
                <p><strong>Frontend executor</strong><span>Owns interface behavior, interaction, accessibility, and visual proof.</span></p>
                <p><strong>Backend executor</strong><span>Owns services, storage, runtime integration, and data contracts.</span></p>
                <p><strong>Executor</strong><span>Handles general or cross-cutting implementation work.</span></p>
                <p><strong>Verifier</strong><span>Runs independent checks and challenges unsupported completion claims.</span></p>
              </div>
            </details>
            <details>
              <summary>Default, High, and Ultra reasoning</summary>
              <div>
                <p><strong>Default</strong><span>Uses the provider adapter's supported quality/cost balance for the chosen model.</span></p>
                <p><strong>High or X High</strong><span>Requests deeper single-model reasoning when that provider supports it.</span></p>
                <p><strong>Ultra</strong><span>Activates Neyvia's verifier-driven reasoning profile. Models without native Ultra receive a compatible orchestrated route instead of an invalid parameter.</span></p>
              </div>
            </details>
            <details>
              <summary>Three useful starter routes</summary>
              <div>
                <p><strong>Efficient build</strong><span>Planner Sol Low, executor Default, verifier Luna X High.</span></p>
                <p><strong>Interface work</strong><span>Give the frontend executor a visual-capable model and keep an independent verifier.</span></p>
                <p><strong>Experiment</strong><span>Use distinct models across planner, executor, and verifier to increase error diversity.</span></p>
              </div>
            </details>
          </div>
        </section>
      ) : null}
    </section>
  );
}


function FlowSidebar({
  currentModeLabel = "Agent",
  favoriteFlows = [],
  flowProjects = [],
  onRequestAction,
  onOpenSettings,
  onSelectFlow,
  onSelectProject,
  selectedProjectId,
}) {
  return (
    <div className="reference-flow-sidebar">
      <div className="reference-mode-head">
        <strong>{currentModeLabel}</strong>
        <ChevronDown size={16} strokeWidth={1.9} />
      </div>

      <div className="reference-search-shell">
        <button
          className="reference-search-shell-action"
          onClick={() => onRequestAction?.("flow:search")}
          type="button"
        >
          <Search size={16} strokeWidth={1.9} />
          <span>Search conversations...</span>
        </button>
        <button
          aria-label="New conversation"
          className="reference-search-shell-new"
          onClick={() => onRequestAction?.("flow:new-conversation")}
          title="Start new conversation"
          type="button"
        >
          <Edit3 size={15} strokeWidth={1.9} />
          <span>New chat</span>
        </button>
      </div>

      <section className="reference-flow-section">
        <span>Favorites</span>
        <div className="reference-favorite-list">
          {favoriteFlows.map(item => (
            <button
              className="reference-favorite-item"
              key={item.id}
              onClick={() => onSelectFlow(item.id)}
              type="button"
            >
              <span className={cx("reference-flow-dot", dotToneClass(item.tone))} />
              <strong>{item.title}</strong>
              <Star size={14} strokeWidth={1.9} />
            </button>
          ))}
        </div>
      </section>

      <section className="reference-flow-section" aria-label="Projects and past sessions" data-workspace-session-rail="true">
        <div className="reference-flow-section-head">
          <span>Projects</span>
          <button
            className="reference-mini-icon"
            onClick={() => onRequestAction?.("flow:add-project")}
            type="button"
          >
            <Plus size={14} strokeWidth={2} />
          </button>
        </div>
        <div className="reference-project-list">
          {flowProjects.map(project => (
            <div className="reference-project-group" key={project.id}>
              <button
                className={cx("reference-project-row", project.id === selectedProjectId && "active")}
                onClick={() => onSelectProject(project.id)}
                type="button"
              >
                <div className="reference-project-row-title">
                  <FolderOpen size={15} strokeWidth={1.9} />
                  <strong>{project.title}</strong>
                </div>
                <span>{project.count}</span>
                <small>{project.storageLabel || (project.isNas ? "NAS" : "PC")}</small>
                <em>{project.isNas ? "NAS" : "PC"}</em>
              </button>
              {project.expanded || project.id === selectedProjectId ? (
                <div className="reference-project-flows">
                  <span>Past sessions</span>
                  {project.flows.map(flow => (
                    <button
                      className={cx("reference-project-flow", flow.selected && "active")}
                      key={flow.id}
                      onClick={() => onSelectFlow(flow.id)}
                      type="button"
                    >
                      <div>
                        <strong>{flow.title}</strong>
                        <p>
                          <span className={cx("reference-flow-dot tiny", dotToneClass(flow.statusTone))} />
                          {flow.status}
                        </p>
                      </div>
                      <em>{flow.updated}</em>
                    </button>
                  ))}
                  {project.hasMore ? (
                    <button
                      className="reference-show-more"
                      onClick={() => {
                        onSelectProject(project.id);
                        onRequestAction?.("flow:show-all", { workspaceId: project.id });
                      }}
                      type="button"
                    >
                      Show all
                    </button>
                  ) : null}
                </div>
              ) : null}
            </div>
          ))}
        </div>
      </section>

      <button className="reference-settings-rail-link" onClick={onOpenSettings} type="button">
        <Settings size={17} strokeWidth={1.9} />
        <span>Settings</span>
      </button>
    </div>
  );
}

function SurfaceField({ label, hint, children }) {
  return (
    <label className="reference-surface-field">
      <span>{label}</span>
      {children}
      {hint ? <small>{hint}</small> : null}
    </label>
  );
}

function SectionPillTabs({ tabs = [], value, onChange }) {
  return (
    <div className="reference-pill-tabs">
      {tabs.map(tab => (
        <button
          className={value === tab.value ? "active" : ""}
          key={tab.value}
          onClick={() => onChange(tab.value)}
          type="button"
        >
          {tab.label}
        </button>
      ))}
    </div>
  );
}

function HomeSurface({ onOpenSurface, onRequestAction }) {
  return (
    <section className="reference-home-surface">
      <div className="reference-home-header">
        <div>
          <h1>Fluxio</h1>
          <p>Agent operating system for workspaces.</p>
        </div>
        <IconButton icon={CircleHelp} label="Help" onClick={() => onRequestAction?.("home:help")} />
      </div>

      <div className="reference-home-hero">
        <h2>What do you want to do today?</h2>
        <p>Choose your mode to get started.</p>
      </div>

      <div className="reference-home-card-row">
        {HOME_CARDS.map(card => {
          const Icon = card.icon;
          return (
            <article className={cx("reference-home-card", `tone-${card.tone}`)} key={card.id}>
              <div className="reference-home-card-icon">
                <Icon size={26} strokeWidth={1.9} />
              </div>
              <h3>{card.title}</h3>
              <p>{card.copy}</p>
              <button className={cx("reference-home-open", `tone-${card.tone}`)} onClick={() => onOpenSurface(card.id)} type="button">
                <span>Open</span>
                <ArrowUp className="reference-arrow-inline" size={16} strokeWidth={2} />
              </button>
            </article>
          );
        })}
      </div>

      <div aria-hidden="true" className="reference-home-orbit" />
    </section>
  );
}

function WorkbenchSurface({ workbenchState, onRequestAction, onSetSurface }) {
  const state = workbenchState || {};
  const computerUse = state.computerUse || {};
  const notificationEvents = asList(state.notificationEvents);
  const playgrounds = asList(state.playgrounds);
  const lanes = asList(state.lanes);
  const runtimeOps = state.runtimeOps || {};
  const proofDiff = state.proofDiff || {};
  const proofDiffRows = asList(proofDiff.rows);
  const [proofDiffWrap, setProofDiffWrap] = useState(true);
  const [proofDiffVisibleCount, setProofDiffVisibleCount] = useState(12);
  const visibleProofDiffRows = proofDiffRows.slice(0, proofDiffVisibleCount);
  const tutorials = state.tutorials || {};
  const coverage = state.coverage || {};
  const ideaPlanner = state.ideaPlanner || {};
  const providerCatalog = state.providerCatalog || {};
  const liveReview = state.liveReview || {};
  const reviewEvents = asList(liveReview.events);
  const annotations = asList(liveReview.annotationReadiness?.blocks);
  const replayMarkers = useMemo(
    () =>
      reviewEvents
        .flatMap(event =>
          asList(event.replayMarkers).map(marker => ({
            ...marker,
            eventId: event.id || `${event.kind}-${event.title}`,
          })),
        )
        .filter(marker => marker?.id),
    [reviewEvents],
  );
  const reviewEventsById = useMemo(
    () => new Map(reviewEvents.map(event => [event.id || `${event.kind}-${event.title}`, event])),
    [reviewEvents],
  );
  const [selectedLiveReviewEventId, setSelectedLiveReviewEventId] = useState(
    () => reviewEvents[0]?.id || "",
  );
  useEffect(() => {
    if (!reviewEvents.length) {
      if (selectedLiveReviewEventId) {
        setSelectedLiveReviewEventId("");
      }
      return;
    }
    const match = reviewEventsById.get(selectedLiveReviewEventId);
    if (!match) {
      setSelectedLiveReviewEventId(reviewEvents[0]?.id || "");
    }
  }, [reviewEvents, reviewEventsById, selectedLiveReviewEventId]);
  const selectedLiveReviewEvent =
    reviewEventsById.get(selectedLiveReviewEventId) || reviewEvents[0] || null;
  const selectedScreenshotFrames = asList(selectedLiveReviewEvent?.screenshotFrames);
  const [selectedScreenshotFrameId, setSelectedScreenshotFrameId] = useState(
    () => selectedScreenshotFrames[0]?.id || "",
  );
  useEffect(() => {
    if (!selectedScreenshotFrames.length) {
      if (selectedScreenshotFrameId) {
        setSelectedScreenshotFrameId("");
      }
      return;
    }
    const hasFrame = selectedScreenshotFrames.some(frame => frame?.id === selectedScreenshotFrameId);
    if (!hasFrame) {
      setSelectedScreenshotFrameId(selectedScreenshotFrames[0]?.id || "");
    }
  }, [selectedScreenshotFrameId, selectedScreenshotFrames]);
  const selectedScreenshotFrame =
    selectedScreenshotFrames.find(frame => frame?.id === selectedScreenshotFrameId) ||
    selectedScreenshotFrames[0] ||
    null;
  const [selectedReplayMarkerId, setSelectedReplayMarkerId] = useState(() => replayMarkers[0]?.id || "");
  useEffect(() => {
    if (!replayMarkers.length) {
      if (selectedReplayMarkerId) {
        setSelectedReplayMarkerId("");
      }
      return;
    }
    const exists = replayMarkers.some(marker => marker?.id === selectedReplayMarkerId);
    if (!exists) {
      setSelectedReplayMarkerId(replayMarkers[0]?.id || "");
    }
  }, [replayMarkers, selectedReplayMarkerId]);
  const selectedReplayMarker = replayMarkers.find(marker => marker?.id === selectedReplayMarkerId) || null;
  const [isTimelapsePlaying, setIsTimelapsePlaying] = useState(false);
  const markerFrameMap = useMemo(() => {
    return replayMarkers.map((marker, index) => {
      const linkedFrameIndex = selectedScreenshotFrames.findIndex(frame => {
        if (!frame) {
          return false;
        }
        return (
          (marker?.snapshotPath && frame.path === marker.snapshotPath) ||
          (marker?.snapshotPath && frame.id === marker.snapshotPath) ||
          (marker?.frameId && frame.id === marker.frameId)
        );
      });
      return {
        ...marker,
        frameIndex: linkedFrameIndex >= 0 ? linkedFrameIndex : Math.min(index, Math.max(selectedScreenshotFrames.length - 1, 0)),
      };
    });
  }, [replayMarkers, selectedScreenshotFrames]);
  const selectedMarkerIndex = Math.max(
    0,
    markerFrameMap.findIndex(marker => marker?.id === selectedReplayMarkerId),
  );
  useEffect(() => {
    if (!selectedReplayMarker?.eventId) {
      return;
    }
    const activeEventId = selectedLiveReviewEvent?.id || `${selectedLiveReviewEvent?.kind}-${selectedLiveReviewEvent?.title}`;
    if (selectedReplayMarker.eventId === activeEventId) {
      return;
    }
    setSelectedLiveReviewEventId(selectedReplayMarker.eventId);
  }, [selectedLiveReviewEvent, selectedReplayMarker]);
  useEffect(() => {
    if (!selectedReplayMarker?.snapshotPath || !selectedScreenshotFrames.length) {
      return;
    }
    const linkedFrame =
      selectedScreenshotFrames.find(frame => frame?.path === selectedReplayMarker.snapshotPath) ||
      selectedScreenshotFrames.find(frame => frame?.id === selectedReplayMarker.snapshotPath) ||
      null;
    if (linkedFrame?.id && linkedFrame.id !== selectedScreenshotFrameId) {
      setSelectedScreenshotFrameId(linkedFrame.id);
    }
  }, [selectedReplayMarker, selectedScreenshotFrames, selectedScreenshotFrameId]);
  useEffect(() => {
    if (!isTimelapsePlaying || markerFrameMap.length <= 1) {
      return undefined;
    }
    const timer = window.setInterval(() => {
      const nextMarker = markerFrameMap[(selectedMarkerIndex + 1) % markerFrameMap.length];
      if (!nextMarker) {
        return;
      }
      setSelectedReplayMarkerId(nextMarker.id || "");
      const nextFrame = selectedScreenshotFrames[nextMarker.frameIndex] || null;
      if (nextFrame?.id) {
        setSelectedScreenshotFrameId(nextFrame.id);
      }
    }, 1800);
    return () => window.clearInterval(timer);
  }, [isTimelapsePlaying, markerFrameMap, selectedMarkerIndex, selectedScreenshotFrames]);
  const selectedEventArtifacts = asList(selectedLiveReviewEvent?.artifactPaths);
  const selectedEventBrowserActions = asList(selectedLiveReviewEvent?.browserActions);
  const selectedEventPrograms = asList(selectedLiveReviewEvent?.launchedPrograms);
  const selectedEventTests = asList(selectedLiveReviewEvent?.tests);
  const selectedEventProviderEvents = asList(selectedLiveReviewEvent?.providerEvents);
  const selectedEventLayerHandoff = asList(selectedLiveReviewEvent?.layerHandoff);
  const selectedEventQueueTimeline = asList(selectedLiveReviewEvent?.queueTimeline);
  const selectedEventGeneratedImages = asList(selectedLiveReviewEvent?.generatedImages);
  const selectedEventAcknowledgedBy = asList(selectedLiveReviewEvent?.acknowledgedBy);
  const selectedEventOperatorMessages = asList(selectedLiveReviewEvent?.operatorMessages);
  const normalizedComputerStatus = String(computerUse.status || "").trim().toLowerCase();
  const computerState = (() => {
    if (!normalizedComputerStatus || normalizedComputerStatus === "unavailable" || normalizedComputerStatus === "unknown") {
      return {
        key: "empty",
        tone: "neutral",
        title: "Computer-use needs a live lane",
        body: "Connect a runtime lane to enable browser/desktop handoff and live task execution.",
        actions: [
          { id: "workbench:computer-use", label: "Open control lane" },
          { id: "workbench:notification-settings", label: "Check notification wiring" },
        ],
      };
    }
    if (normalizedComputerStatus.includes("error") || normalizedComputerStatus.includes("fail")) {
      return {
        key: "error",
        tone: "bad",
        title: "Computer-use reported a failure",
        body: computerUse.handoffHint || "A runtime or handoff step failed. Inspect lane state and retry after fixing connection issues.",
        actions: [
          { id: "workbench:computer-use", label: "Open control lane" },
          { id: "workbench:notification-settings", label: "Check failure notifications" },
        ],
      };
    }
    if (normalizedComputerStatus.includes("loading") || normalizedComputerStatus.includes("starting") || normalizedComputerStatus.includes("boot")) {
      return {
        key: "loading",
        tone: "warn",
        title: "Computer-use is starting",
        body: computerUse.handoffHint || "Runtime services are initializing. Keep this panel open for readiness updates.",
        actions: [
          { id: "workbench:computer-use", label: "Open control lane" },
          { id: "live:refresh-preview", label: "Refresh status" },
        ],
      };
    }
    return {
      key: "active",
      tone: "good",
      title: "Computer-use is active",
      body: computerUse.handoffHint || "Desktop/browser runtime handoff points are available.",
      actions: [
        { id: "workbench:computer-use", label: "Open control lane" },
        { id: "agent:follow-up", label: "Open mission handoff" },
      ],
    };
  })();

  return (
    <section className="reference-workbench-surface">
      <div className="reference-builder-head">
        <div>
          <h1>AI Workbench</h1>
          <p>Cross-domain mission control for computer use, notifications, tutorials, and parallel lanes.</p>
        </div>
      </div>

      <div className="reference-settings-summary-grid">
        <article>
          <span>Computer-use status</span>
          <strong>{titleizeToken(computerUse.status || "unavailable")}</strong>
        </article>
        <article>
          <span>Safety mode</span>
          <strong>{titleizeToken(computerUse.safetyMode || "guided")}</strong>
        </article>
        <article>
          <span>Runtime</span>
          <strong>{computerUse.runtimeLabel || "not-wired"}</strong>
        </article>
        <article>
          <span>Active lanes</span>
          <strong>{lanes.length}</strong>
        </article>
      </div>

      <RuntimeOperationsPanel
        runtimeOps={runtimeOps}
        onRequestAction={onRequestAction}
        onSetSurface={onSetSurface}
      />

      <section className={cx("proof-side-by-side-diff", proofDiffWrap ? "wrap" : "no-wrap")} aria-label="Side-by-side proof diff with wrap toggle">
        <header className="proof-side-by-side-head">
          <div>
            <span>Side-by-side proof diff</span>
            <strong>Expected work vs captured evidence</strong>
          </div>
          <p>{visibleProofDiffRows.length} of {proofDiffRows.length} rows · {proofDiff.source || "mission proof"}</p>
        </header>
        <div className="reference-inline-actions compact">
          <button className="reference-outline-button" onClick={() => setProofDiffWrap(current => !current)} type="button">
            {proofDiffWrap ? "Disable wrap" : "Enable wrap"}
          </button>
          {proofDiffRows.length > proofDiffVisibleCount ? (
            <button className="reference-outline-button" onClick={() => setProofDiffVisibleCount(current => current + 12)} type="button">
              Show more diff evidence
            </button>
          ) : null}
        </div>
        <div className="proof-diff-table" role="table" aria-label="Side-by-side proof diff rows">
          <div className="proof-diff-row header" role="row">
            <span role="columnheader">Expectation</span>
            <span role="columnheader">Captured evidence</span>
            <span role="columnheader">State</span>
          </div>
          {visibleProofDiffRows.length ? visibleProofDiffRows.map(row => (
            <article className={cx("proof-diff-row", `tone-${row.tone || "neutral"}`)} key={row.id || row.captured} role="row">
              <div role="cell">
                <span>{row.category || "Proof"}</span>
                <code>{row.expected || "Expected evidence"}</code>
              </div>
              <div role="cell">
                <span>Evidence</span>
                <code>{row.captured || "Nothing captured yet."}</code>
              </div>
              <strong role="cell">{row.status || "Captured"}</strong>
            </article>
          )) : (
            <article className="proof-diff-row tone-warn" role="row">
              <div role="cell">
                <span>Proof</span>
                <code>Expected evidence</code>
              </div>
              <div role="cell">
                <span>Evidence</span>
                <code>Nothing captured yet.</code>
              </div>
              <strong role="cell">Missing</strong>
            </article>
          )}
        </div>
      </section>

      <div className="builder-live-review-layout">
        <article className="builder-live-review-panel">
          <div className="builder-live-review-meta">
            <strong>Live Review Timeline</strong>
            <span>{liveReview.statusLine || "Live review stream"}</span>
          </div>
          <div className="builder-live-review-events">
            {reviewEvents.length ? reviewEvents.map(event => {
              const eventId = event.id || `${event.kind}-${event.title}`;
              const active = selectedLiveReviewEvent?.id === event.id;
              return (
                <button
                  className={cx("builder-live-review-event", active && "active")}
                  key={eventId}
                  onClick={() => setSelectedLiveReviewEventId(event.id || "")}
                  type="button"
                >
                  <div className="builder-live-review-event-group">
                    <strong>{event.label || titleizeToken(event.kind || "event")}</strong>
                    <span>{event.timestamp || "now"}</span>
                  </div>
                  <p>{event.title || "Untitled event"}</p>
                  <p className="reference-surface-footnote">{event.detail || "No detail yet."}</p>
                  {asList(event.queueTimeline).length ? (
                    <div className="builder-live-review-queue-strip">
                      {asList(event.queueTimeline).map(item => <span key={item}>{titleizeToken(item)}</span>)}
                    </div>
                  ) : null}
                  {asList(event.generatedImages).length ? (
                    <div className="builder-live-review-queue-strip">
                      {asList(event.generatedImages).map(item => (
                        <span key={item.path || item.label}>{item.label || item.path}</span>
                      ))}
                    </div>
                  ) : null}
                </button>
              );
            }) : <p className="reference-surface-footnote">No live review events yet.</p>}
          </div>
          {selectedLiveReviewEvent ? (
            <div
              className="builder-live-review-focus"
              onKeyDown={event => {
                if (selectedScreenshotFrames.length <= 1) {
                  return;
                }
                const currentIndex = selectedScreenshotFrames.findIndex(frame => frame?.id === selectedScreenshotFrameId);
                if (event.key === "ArrowLeft") {
                  event.preventDefault();
                  const target =
                    selectedScreenshotFrames[currentIndex - 1] ||
                    selectedScreenshotFrames[selectedScreenshotFrames.length - 1] ||
                    null;
                  setSelectedScreenshotFrameId(target?.id || "");
                }
                if (event.key === "ArrowRight") {
                  event.preventDefault();
                  const target = selectedScreenshotFrames[currentIndex + 1] || selectedScreenshotFrames[0] || null;
                  setSelectedScreenshotFrameId(target?.id || "");
                }
              }}
              role="region"
              tabIndex={0}
            >
              <div className="builder-live-review-event-group">
                <strong>{selectedLiveReviewEvent.title || "Selected review event"}</strong>
                <span>{titleizeToken(selectedLiveReviewEvent.kind || "event")}</span>
              </div>
              <p className="reference-surface-footnote">{selectedLiveReviewEvent.detail || "No detail yet."}</p>
              <div className="builder-live-review-controls">
                <button
                  className="reference-outline-button"
                  onClick={() => onRequestAction?.("live:rewind-marker", { eventId: selectedLiveReviewEvent.id })}
                  type="button"
                >
                  Rewind marker
                </button>
                <button
                  className="reference-outline-button"
                  disabled={selectedScreenshotFrames.length <= 1}
                  onClick={() => {
                    const index = selectedScreenshotFrames.findIndex(frame => frame?.id === selectedScreenshotFrameId);
                    const target = selectedScreenshotFrames[index - 1] || selectedScreenshotFrames[selectedScreenshotFrames.length - 1] || null;
                    setSelectedScreenshotFrameId(target?.id || "");
                  }}
                  type="button"
                >
                  Previous frame
                </button>
                <button
                  className="reference-outline-button"
                  disabled={selectedScreenshotFrames.length <= 1}
                  onClick={() => {
                    const index = selectedScreenshotFrames.findIndex(frame => frame?.id === selectedScreenshotFrameId);
                    const target = selectedScreenshotFrames[index + 1] || selectedScreenshotFrames[0] || null;
                    setSelectedScreenshotFrameId(target?.id || "");
                  }}
                  type="button"
                >
                  Next frame
                </button>
              </div>
              <p className="reference-surface-footnote">
                Use ←/→ to step frames. {selectedScreenshotFrames.length} frame(s) tracked.
              </p>
              {selectedScreenshotFrames.length ? (
                <div className="builder-live-review-frame-strip">
                  {selectedScreenshotFrames.map((frame, index) => {
                    const active = frame?.id === selectedScreenshotFrameId;
                    return (
                      <button
                        className={cx("builder-live-review-frame-thumb", active && "active")}
                        key={frame?.id || `frame-${index}`}
                        onClick={() => setSelectedScreenshotFrameId(frame?.id || "")}
                        type="button"
                      >
                        {frame?.path ? (
                          <img
                            alt={`${frame?.label || `Frame ${index + 1}`} preview`}
                            className="builder-live-review-frame-image"
                            loading="lazy"
                            src={frame.path}
                          />
                        ) : (
                          <span className="builder-live-review-frame-image placeholder">No preview image</span>
                        )}
                        <strong>{frame?.label || `Frame ${index + 1}`}</strong>
                        <span>{frame?.timestamp || ""}</span>
                      </button>
                    );
                  })}
                </div>
              ) : null}
              {markerFrameMap.length ? (
                <div className="builder-live-review-timeline-rail">
                  <div className="builder-live-review-timeline-head">
                    <strong>Marker-to-frame timeline rail</strong>
                    <small>Direct scrubber drag and timelapse sync</small>
                  </div>
                  <input
                    aria-label="Marker timeline scrubber"
                    className="builder-live-review-scrubber"
                    max={Math.max(markerFrameMap.length - 1, 0)}
                    min={0}
                    onChange={event => {
                      const marker = markerFrameMap[Math.max(0, Number(event.target.value) || 0)] || null;
                      if (!marker) {
                        return;
                      }
                      setSelectedReplayMarkerId(marker.id || "");
                      const frame = selectedScreenshotFrames[marker.frameIndex] || null;
                      if (frame?.id) {
                        setSelectedScreenshotFrameId(frame.id);
                      }
                    }}
                    type="range"
                    value={selectedMarkerIndex}
                  />
                  <div className="builder-live-review-marker-buttons">
                    {markerFrameMap.map(marker => (
                      <button
                        className={cx("builder-live-review-marker-pill", marker.id === selectedReplayMarkerId && "active")}
                        key={marker.id}
                        onClick={() => {
                          setSelectedReplayMarkerId(marker.id || "");
                          const frame = selectedScreenshotFrames[marker.frameIndex] || null;
                          if (frame?.id) {
                            setSelectedScreenshotFrameId(frame.id);
                          }
                        }}
                        type="button"
                      >
                        <strong>{marker.label || marker.id}</strong>
                        <span>{marker.timestamp || ""}</span>
                      </button>
                    ))}
                  </div>
                </div>
              ) : null}
              {replayMarkers.length ? (
                <div className="builder-live-review-marker-jump">
                  <span>Marker jump</span>
                  <select
                    onChange={event => setSelectedReplayMarkerId(event.target.value)}
                    value={selectedReplayMarkerId}
                  >
                    {replayMarkers.map(marker => (
                      <option key={marker.id} value={marker.id}>
                        {marker.label || marker.id}
                      </option>
                    ))}
                  </select>
                  <button
                    className="reference-outline-button"
                    onClick={() =>
                      onRequestAction?.("live:jump-marker", {
                        markerId: selectedReplayMarker?.id,
                        snapshotPath: selectedReplayMarker?.snapshotPath,
                      })
                    }
                    type="button"
                  >
                    Jump to frame
                  </button>
                  <button
                    className="reference-outline-button"
                    disabled={markerFrameMap.length <= 1}
                    onClick={() => setIsTimelapsePlaying(value => !value)}
                    type="button"
                  >
                    {isTimelapsePlaying ? "Pause timelapse" : "Autoplay timelapse"}
                  </button>
                </div>
              ) : null}
              {selectedScreenshotFrame ? (
                <p className="reference-surface-footnote" aria-live="polite">
                  Frame: {selectedScreenshotFrame.label || selectedScreenshotFrame.id} · {selectedScreenshotFrame.path || "no path"}
                </p>
              ) : null}
            </div>
          ) : null}
        </article>

        <aside className="builder-live-review-sidepanel" aria-label="Live Preview Side Panel">
          <article className="builder-live-review-panel">
            <div className="builder-live-review-meta">
              <strong>Live Preview Side Panel</strong>
              <span>Selected event detail, replay hooks, and runtime payloads</span>
            </div>
            {selectedLiveReviewEvent ? (
              <div className="builder-live-review-event-details" aria-live="polite">
                <div className="builder-live-review-event-group">
                  <strong>{selectedLiveReviewEvent.title || "Selected review event"}</strong>
                  <span>
                    {titleizeToken(selectedLiveReviewEvent.kind || "event")} · {selectedLiveReviewEvent.timestamp || "now"}
                  </span>
                </div>
                <p>{selectedLiveReviewEvent.detail || "No detail yet."}</p>
                <p className="reference-surface-footnote">
                  {selectedScreenshotFrame ? `Screenshot frame: ${selectedScreenshotFrame.path || "none"}` : "No screenshot frame selected."}
                </p>
                <div className="builder-live-review-sidegroup">
                  <span>UI review hooks</span>
                  <div className="reference-inline-actions compact">
                    <button
                      className="reference-outline-button"
                      onClick={() => onRequestAction?.("live:open-proof", { sourceEventId: selectedLiveReviewEvent.id })}
                      type="button"
                    >
                      Open proof pane
                    </button>
                    <button
                      className="reference-outline-button"
                      onClick={() => onRequestAction?.("live:open-thread", { sourceEventId: selectedLiveReviewEvent.id })}
                      type="button"
                    >
                      Open thread pane
                    </button>
                    <button
                      className="reference-outline-button"
                      onClick={() =>
                        onRequestAction?.("live:open-marker-context", {
                          markerId: selectedReplayMarker?.id,
                          snapshotPath: selectedReplayMarker?.snapshotPath,
                        })
                      }
                      type="button"
                    >
                      Marker context
                    </button>
                  </div>
                </div>
                <div className="builder-live-review-sidegroup" aria-label="Live evidence">
                  <span>Live evidence</span>
                  <p className="reference-surface-footnote">Runtime, artifacts, Hermes, NAS</p>
                  <div className="reference-inline-actions compact">
                    <button className="reference-outline-button" onClick={() => onRequestAction?.("live:evidence:runtime")} type="button">
                      Runtime
                    </button>
                    <button className="reference-outline-button" onClick={() => onRequestAction?.("live:evidence:images")} type="button">
                      Artifacts
                    </button>
                    <button className="reference-outline-button" onClick={() => onRequestAction?.("live:evidence:hermes")} type="button">
                      Hermes
                    </button>
                    <button className="reference-outline-button" onClick={() => onRequestAction?.("live:evidence:nas")} type="button">
                      NAS
                    </button>
                  </div>
                </div>
                {selectedEventBrowserActions.length ? (
                  <div className="builder-live-review-sidegroup">
                    <span>Preview QA actions</span>
                    <div className="builder-live-review-queue-strip">
                      {selectedEventBrowserActions.map(item => <span key={item}>{item}</span>)}
                    </div>
                  </div>
                ) : null}
                {selectedEventPrograms.length ? (
                  <div className="builder-live-review-sidegroup">
                    <span>Launched programs</span>
                    <div className="builder-live-review-queue-strip">
                      {selectedEventPrograms.map(item => <span key={item}>{item}</span>)}
                    </div>
                  </div>
                ) : null}
                {selectedEventTests.length ? (
                  <div className="builder-live-review-sidegroup">
                    <span>Verification tests</span>
                    <div className="builder-live-review-queue-strip">
                      {selectedEventTests.map(item => <span key={item}>{item}</span>)}
                    </div>
                  </div>
                ) : null}
                {selectedEventProviderEvents.length ? (
                  <div className="builder-live-review-sidegroup">
                    <span>Image provider events</span>
                    <div className="builder-live-review-queue-strip">
                      {selectedEventProviderEvents.map(item => <span key={item}>{item}</span>)}
                    </div>
                  </div>
                ) : null}
                {selectedEventQueueTimeline.length ? (
                  <div className="builder-live-review-sidegroup">
                    <span>Image queue timeline</span>
                    <div className="builder-live-review-queue-strip">
                      {selectedEventQueueTimeline.map(item => <span key={item}>{titleizeToken(item)}</span>)}
                    </div>
                  </div>
                ) : null}
                {selectedEventLayerHandoff.length ? (
                  <div className="builder-live-review-sidegroup">
                    <span>Layer handoff</span>
                    <div className="builder-live-review-queue-strip">
                      {selectedEventLayerHandoff.map(item => <span key={item}>{titleizeToken(item)}</span>)}
                    </div>
                  </div>
                ) : null}
                {selectedEventGeneratedImages.length ? (
                  <div className="builder-live-review-sidegroup">
                    <span>Generated images</span>
                    <div className="builder-live-review-queue-strip">
                      {selectedEventGeneratedImages.map(item => (
                        <span key={item.path || item.label}>{item.label || item.path}</span>
                      ))}
                    </div>
                  </div>
                ) : null}
                {selectedEventArtifacts.length ? (
                  <div className="builder-live-review-sidegroup">
                    <span>Artifact paths</span>
                    <div className="builder-live-review-queue-strip">
                      {selectedEventArtifacts.map(item => <span key={item}>{item}</span>)}
                    </div>
                  </div>
                ) : null}
                {selectedEventOperatorMessages.length ? (
                  <div className="builder-live-review-sidegroup">
                    <span>Operator follow-up messages</span>
                    <div className="builder-live-review-queue-strip">
                      {selectedEventOperatorMessages.map(item => <span key={item}>{item}</span>)}
                    </div>
                  </div>
                ) : null}
                {selectedEventAcknowledgedBy.length ? (
                  <div className="builder-live-review-sidegroup">
                    <span>Operator acknowledgements</span>
                    <div className="builder-live-review-queue-strip">
                      {selectedEventAcknowledgedBy.map(item => <span key={item}>{item}</span>)}
                    </div>
                  </div>
                ) : null}
                {selectedLiveReviewEvent?.progressUpdate ? (
                  <div className="builder-live-review-sidegroup">
                    <span>10-20 minute update payload</span>
                    <p className="reference-surface-footnote">
                      Changed: {selectedLiveReviewEvent.progressUpdate.changed} · Blocker: {selectedLiveReviewEvent.progressUpdate.blocker} · Tests: {selectedLiveReviewEvent.progressUpdate.tests} · Next: {selectedLiveReviewEvent.progressUpdate.next}
                    </p>
                  </div>
                ) : null}
                <div className="builder-live-review-sidegroup builder-live-coworking-bridge">
                  <span>Co-working bridge contract</span>
                  <div className="builder-live-coworking-grid" aria-label="Structured feedback into agent mission bridge">
                    <article>
                      <b>Route/model/task context</b>
                      <small>Route: {selectedLiveReviewEvent.routeContext || selectedLiveReviewEvent.deepLink?.route || "current review route"}</small>
                      <small>Model: {selectedLiveReviewEvent.modelContext || selectedLiveReviewEvent.provider || "planner/executor default"}</small>
                      <small>Task: {selectedLiveReviewEvent.taskContext || selectedLiveReviewEvent.title || "selected event"}</small>
                    </article>
                    <article>
                      <b>Verifier feedback loop</b>
                      <small>{selectedLiveReviewEvent.verifierFeedback || selectedLiveReviewEvent.progressUpdate?.tests || "Awaiting focused verifier note"}</small>
                      <button
                        className="reference-outline-button"
                        onClick={() => onRequestAction?.("agent:structured-feedback", {
                          sourceEventId: selectedLiveReviewEvent.id,
                          routeContext: selectedLiveReviewEvent.routeContext || selectedLiveReviewEvent.deepLink?.route,
                          taskContext: selectedLiveReviewEvent.taskContext || selectedLiveReviewEvent.title,
                          verifierFeedback: selectedLiveReviewEvent.verifierFeedback || selectedLiveReviewEvent.progressUpdate?.tests,
                        })}
                        type="button"
                      >
                        Send structured feedback
                      </button>
                    </article>
                    <article>
                      <b>Activity/timelapse evidence</b>
                      <small>{selectedScreenshotFrames.length} frames · {replayMarkers.length} markers · {selectedEventArtifacts.length} artifacts</small>
                      <small>Status updates: {selectedLiveReviewEvent.progressUpdate ? "captured" : "not captured yet"}</small>
                    </article>
                  </div>
                </div>
                {selectedLiveReviewEvent?.selectedSkills?.length ? (
                  <div className="builder-live-review-sidegroup">
                    <span>Planner selected skills</span>
                    <div className="builder-live-review-queue-strip">
                      {selectedLiveReviewEvent.selectedSkills.map(item => <span key={item}>{item}</span>)}
                    </div>
                  </div>
                ) : null}
                {selectedLiveReviewEvent?.plannerRules?.length ? (
                  <div className="builder-live-review-sidegroup">
                    <span>Planner rules</span>
                    <div className="builder-live-review-queue-strip">
                      {selectedLiveReviewEvent.plannerRules.map(item => <span key={item}>{item}</span>)}
                    </div>
                  </div>
                ) : null}
                {selectedLiveReviewEvent?.designPrompts?.length ? (
                  <div className="builder-live-review-sidegroup">
                    <span>Design prompts</span>
                    <div className="builder-live-review-queue-strip">
                      {selectedLiveReviewEvent.designPrompts.map(item => <span key={item}>{item}</span>)}
                    </div>
                  </div>
                ) : null}
                {selectedLiveReviewEvent?.nextIdea ? (
                  <div className="builder-live-review-sidegroup">
                    <span>Next idea handoff</span>
                    <p className="reference-surface-footnote">{selectedLiveReviewEvent.nextIdea}</p>
                  </div>
                ) : null}
              </div>
            ) : (
              <p className="reference-surface-footnote">Select a live review event to inspect detail.</p>
            )}
          </article>

          <article className="builder-live-review-panel">
            <div className="builder-live-review-meta">
              <strong>Preview annotations</strong>
              <span>Pins, rectangles, severity, notes, and recovery actions</span>
            </div>
            <div className="builder-live-annotation-map">
              {annotations.map(item => item.rectangle ? (
                <span
                  className="builder-live-annotation-rect"
                  key={`${item.id}-rect`}
                  style={{ left: `${item.rectangle.x}%`, top: `${item.rectangle.y}%`, width: `${item.rectangle.width}%`, height: `${item.rectangle.height}%` }}
                />
              ) : (
                <span
                  className="builder-live-annotation-pin"
                  key={`${item.id}-pin`}
                  style={{ left: `${item.pin?.x || 0}%`, top: `${item.pin?.y || 0}%` }}
                />
              ))}
            </div>
            <div className="builder-live-annotation-list">
              {annotations.length ? annotations.map(item => (
                <article className={cx("builder-live-annotation-item", `severity-${item.severity || "low"}`)} key={item.id}>
                  <div className="builder-live-review-event-group">
                    <strong>{item.label}</strong>
                    <span>{titleizeToken(item.severity)}</span>
                  </div>
                  <p>{item.note}</p>
                  <p className="reference-surface-footnote">Page/layer: {item.page || "unknown"} · {item.rectangle?.layer || item.pin?.layer || "preview"}</p>
                  <p className="reference-surface-footnote">Recovery: {item.recoveryAction}</p>
                </article>
              )) : <p className="reference-surface-footnote">No annotation targets yet.</p>}
            </div>
          </article>
        </aside>
      </div>

      <div className="reference-settings-grid">
        <article className="reference-settings-card">
          <strong>Computer-use readiness</strong>
          <div className={cx("reference-workbench-state-card", `tone-${computerState.tone}`)}>
            <div className="reference-workbench-state-head">
              <p className="reference-workbench-state-kicker">State · {titleizeToken(computerState.key)}</p>
              <strong>{computerState.title}</strong>
            </div>
            <p>{computerState.body}</p>
            <div className="reference-workbench-state-meta">
              <p className="reference-surface-footnote">Current screen: {computerUse.currentScreen || "Not reported"}</p>
              <p className="reference-surface-footnote">Current task: {computerUse.currentTask || "Not reported"}</p>
            </div>
            <div className="reference-inline-actions stretch">
              {computerState.actions.map(action => (
                <button
                  className={action.id === "agent:follow-up" ? "reference-black-button" : "reference-outline-button"}
                  key={action.id}
                  onClick={() => {
                    if (action.id === "agent:follow-up") {
                      onSetSurface?.("agent");
                      return;
                    }
                    onRequestAction?.(action.id);
                  }}
                  type="button"
                >
                  {action.label}
                </button>
              ))}
            </div>
          </div>
        </article>

        <article className="reference-settings-card">
          <strong>Notification layer</strong>
          <div className="reference-builder-change-list">
            {notificationEvents.map(item => (
              <div className="reference-builder-change-row" key={item.id}>
                <span className={cx("reference-flow-dot", item.count > 0 ? "warn" : "good")} />
                <p>
                  {item.label}: {item.count} · {item.detail}
                </p>
              </div>
            ))}
          </div>
          <button className="reference-outline-button" onClick={() => onRequestAction?.("workbench:notification-settings")} type="button">Configure digest + events</button>
        </article>
      </div>

      <article className="reference-settings-card">
        <strong>Modular playgrounds</strong>
        <div className="reference-provider-grid">
          {playgrounds.map(item => (
            <article className="reference-provider-card" key={item.id}>
              <strong>{item.label}</strong>
              <p>Status: {titleizeToken(item.status)}</p>
              <button
                className="reference-link-button"
                onClick={() => {
                  if (item.id === "image") {
                    onSetSurface?.("images");
                    return;
                  }
                  onRequestAction?.(`workbench:${item.action || item.id}`);
                }}
                type="button"
              >
                Open
              </button>
            </article>
          ))}
        </div>
      </article>

      <div className="reference-settings-grid">
        <article className="reference-settings-card">
          <strong>Code study and coverage</strong>
          <p>{coverage.summary || "Coverage summary unavailable."}</p>
          <p className="reference-surface-footnote">Known gaps: {coverage.gapCount || 0}</p>
          <div className="reference-builder-change-list">
            {asList(coverage.files).length ? asList(coverage.files).map(item => <div className="reference-builder-change-row" key={item}><p>{item}</p></div>) : <p className="reference-surface-footnote">No files surfaced yet.</p>}
          </div>
          <button className="reference-outline-button" onClick={() => onRequestAction?.("workbench:study-plan")} type="button">Generate study plan</button>
        </article>

        <article className="reference-settings-card">
          <strong>Tutorials and onboarding</strong>
          <p>{tutorials.headline || "Contextual onboarding"}</p>
          <div className="reference-builder-change-list">
            {asList(tutorials.steps).map(step => (
              <div className="reference-builder-change-row" key={step.id || step.title}>
                <span className={cx("reference-flow-dot", step.done ? "good" : step.current ? "warn" : "neutral")} />
                <p>{step.title} · {step.status}</p>
              </div>
            ))}
          </div>
          <button className="reference-outline-button" onClick={() => onRequestAction?.("workbench:tutorial-help")} type="button">Open contextual help</button>
        </article>
      </div>

      <div className="reference-settings-grid">
        <article className="reference-settings-card">
          <strong>Idea generation loop</strong>
          <p>{ideaPlanner.headline || "Planner"}</p>
          <div className="reference-builder-change-list">
            {asList(ideaPlanner.ideas).map(item => (
              <div className="reference-builder-change-row" key={item.id}>
                <p>{item.title} · score {item.score} · {item.reason}</p>
              </div>
            ))}
          </div>
          <button className="reference-black-button" onClick={() => onRequestAction?.("workbench:promote-idea")} type="button">Promote selected idea to mission</button>
        </article>

        <article className="reference-settings-card">
          <strong>Multi-mission lanes and model flexibility</strong>
          <p className="reference-surface-footnote">Lanes can run concurrently with independent runtime/provider/model selections.</p>
          <div className="reference-builder-change-list">
            {lanes.length ? lanes.map(item => (
              <div className="reference-builder-change-row" key={item.id}>
                <p>{item.label} · {item.provider}/{item.model} · {item.status} · {item.lastEvent}</p>
              </div>
            )) : <p className="reference-surface-footnote">No active lanes from backend snapshot.</p>}
          </div>
          <p className="reference-surface-footnote">Available providers: {asList(providerCatalog.providers).join(", ") || "none"}</p>
        </article>
      </div>
    </section>
  );
}

function ComposerDock({
  compact = false,
  draft,
  onChangeDraft,
  onPaste,
  onAttach,
  onDictation,
  onSubmit,
  placeholder,
  children,
}) {
  return (
    <form className={cx("reference-composer", compact && "compact")} onSubmit={event => event.preventDefault()}>
      <textarea
        onChange={event => onChangeDraft(event.target.value)}
        onKeyDown={event => {
          if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            onSubmit?.();
          }
        }}
        onPaste={onPaste}
        placeholder={placeholder}
        value={draft}
      />
      {children}
      <div className="reference-composer-footer">
        <div className="reference-composer-tools">
          <button className="reference-tool-button" onClick={onAttach} type="button">
            <Paperclip size={18} strokeWidth={1.9} />
          </button>
          <button className="reference-tool-button" onClick={onDictation} type="button">
            <Mic size={18} strokeWidth={1.9} />
          </button>
        </div>
        <button className="reference-send-button" onClick={onSubmit} type="button">
          <ArrowUp size={22} strokeWidth={2.1} />
        </button>
      </div>
    </form>
  );
}

function ConfigCard({ title, titleIcon: Icon, accent = "neutral", children, footer, copy }) {
  return (
    <article className={cx("reference-config-card", `tone-${accent}`)}>
      <div className="reference-config-card-head">
        <div className="reference-config-title">
          <Icon size={18} strokeWidth={1.9} />
          <strong>{title}</strong>
        </div>
        <CircleHelp size={15} strokeWidth={1.8} />
      </div>
      <div className="reference-config-card-body">{children}</div>
      {copy ? <p className="reference-config-copy">{copy}</p> : null}
      {footer ? <div className="reference-config-footer">{footer}</div> : null}
    </article>
  );
}

function MetricLine({ label, value }) {
  return (
    <div className="reference-inline-metric">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function FluxosGoalProgressInspector({ goalProgress, onRequestAction }) {
  if (!goalProgress) {
    return null;
  }
  const currentStep = goalProgress.currentStep || goalProgress.steps[0] || {};
  const goalStateLabel = goalProgress.currentTone === "done"
    ? "Completed slash goal"
    : goalProgress.currentTone === "blocked"
      ? "Blocked slash goal"
      : goalProgress.currentTone === "running"
        ? "Running slash goal"
        : "Slash goal";
  const followUpPrompt = `Follow up on ${goalProgress.goalLabel}:\n- Continue from step ${goalProgress.currentStepNumber}/${goalProgress.steps.length}: ${currentStep.label || "current step"}\n- Current detail: ${currentStep.detail || "no detail"}\n- Keep proof attached and report blockers plainly.`;
  return (
    <details
      className={cx("fluxos-goal-progress", `tone-${goalProgress.currentTone || "pending"}`)}
      data-agent-goal-changed-files={goalProgress.changedFileCount}
      data-agent-goal-current-step={goalProgress.currentStepNumber}
      data-agent-goal-duration-seconds={goalProgress.durationSeconds}
      data-agent-goal-progress="true"
      data-agent-goal-proof-count={goalProgress.proofCount}
      data-agent-goal-proof-label={goalProgress.proofFileLabel}
      data-agent-goal-schema={goalProgress.schema}
      data-agent-goal-state-label={goalStateLabel}
      data-agent-goal-step-count={goalProgress.steps.length}
    >
      <summary aria-label={`Inspect ${goalProgress.goalLabel}`}>
        <span className="fluxos-goal-progress-title">
          <span>{goalStateLabel}</span>
          <strong>{goalProgress.goalLabel}</strong>
        </span>
        <span className="fluxos-goal-progress-metrics">
          <em>Step {goalProgress.currentStepNumber}/{goalProgress.steps.length}</em>
          <em>{goalProgress.durationLabel}</em>
          <em>{goalProgress.changedFileLabel}</em>
        </span>
        <small>{currentStep.label}: {currentStep.detail}</small>
      </summary>
      <div className="fluxos-goal-progress-panel">
        <div className="fluxos-goal-progress-steps" role="list">
          {goalProgress.steps.map((step, index) => (
            <article
              className="fluxos-goal-progress-step"
              data-goal-step-id={step.id}
              data-goal-step-status={step.status}
              key={step.id}
              role="listitem"
            >
              <span aria-hidden="true">{index + 1}</span>
              <div>
                <strong>{step.label}</strong>
                <p>{step.detail}</p>
              </div>
            </article>
          ))}
        </div>
        <div className="fluxos-goal-progress-skill-layer" data-agent-skill-autonomy-layer="true">
          <span>
            Agent autonomy layer
            <strong>Skills and self-goals stay attached to this thread.</strong>
          </span>
          <div>
            <button data-agent-autonomy-toggle="use-skill" onClick={() => onRequestAction?.("composer:plus:skill")} type="button">
              Use skill
            </button>
            <button
              data-agent-autonomy-toggle="own-goal"
              onClick={() => onRequestAction?.("agent:goal-progress-follow-up", {
                prompt: `Create and execute the next small slash goal for ${goalProgress.goalLabel}. Keep it real-project only, attach proof, and avoid repeating completed skill work.`,
                source: "goal-progress-own-goal",
              })}
              type="button"
            >
              Own goal
            </button>
            <button data-agent-autonomy-toggle="iterate-skill" onClick={() => onRequestAction?.("skills:modify-with-agent")} type="button">
              Improve skill
            </button>
          </div>
        </div>
        <div className="fluxos-goal-progress-cues" data-agent-goal-full-cues="true">
          <span>
            {goalProgress.progressLabel}
            {goalProgress.progressValue != null ? ` · ${goalProgress.progressValue}%` : ""}
            {goalProgress.liveDialogueCount > 0 ? ` · ${goalProgress.liveDialogueCount} dialogue` : ""}
            {goalProgress.pendingApprovalCount > 0 ? ` · ${goalProgress.pendingApprovalCount} approvals` : ""}
          </span>
          <div>
            <button data-agent-goal-cue="proof" onClick={() => onRequestAction?.("run:proof")} type="button">
              Proof
            </button>
            <button data-agent-goal-cue="summary" onClick={() => onRequestAction?.("run:summarize")} type="button">
              Summary
            </button>
            <button
              data-agent-goal-cue="follow-up"
              onClick={() => onRequestAction?.("agent:goal-progress-follow-up", { prompt: followUpPrompt, source: "goal-progress-inspector" })}
              type="button"
            >
              Follow up
            </button>
          </div>
        </div>
      </div>
    </details>
  );
}

function LiveOperationsBrief({
  activeRows = [],
  liveDataStatus,
  onOpenAgent,
  onOpenNotifications,
  onOpenQueue,
  projectProgressHistory,
  queueRows: explicitQueueRows = [],
  threadRows = [],
  workbenchState,
}) {
  if (liveDataStatus?.previewMode !== "live") {
    return null;
  }
  const progressValue = clampPercent(workbenchState?.progress?.value);
  const progressKind = String(workbenchState?.progress?.progressKind || "").trim();
  const progressLabel = String(workbenchState?.progress?.label || "").trim();
  const progressIsCompletion = workbenchState?.progress?.displayAsCompletion !== false;
  const progressStateLabel =
    progressLabel ||
    (progressKind === "runtime_budget_exhausted"
      ? "Runtime budget exhausted"
      : progressKind === "proof_repair"
        ? "Proof repair readiness"
        : progressIsCompletion
          ? "Progress"
          : "Non-completion progress");
  const visibleThreadRows = asList(threadRows).filter(item => !isLowSignalAgentMessage(item)).slice(0, 3);
  const latestThreadRow =
    visibleThreadRows[0] ||
    (liveDataStatus?.previewMode === "live"
      ? null
      : asList(workbenchState?.agentThreadPreview).find(Boolean) || null);
  const queueRows = asList(explicitQueueRows).length
    ? asList(explicitQueueRows)
    : asList(projectProgressHistory?.schedulingQueue);
  const topQueueRow = queueRows[0] || null;
  const activeCount = Number(liveDataStatus?.activeMissionCount || activeRows.length || 0);
  const runningCount = Number(liveDataStatus?.runningMissionCount || 0);
  const attentionCount = Math.max(0, activeCount - runningCount);
  const notificationCount = Number(liveDataStatus?.notificationCount || 0);
  const sliceNotificationCount = Number(liveDataStatus?.sliceNotificationCount || 0);
  const progressLooksComplete =
    progressIsCompletion &&
    progressKind !== "runtime_budget_exhausted" &&
    progressKind !== "proof_repair" &&
    (Number(progressValue || 0) >= 100 || /mission completed|completed/i.test(progressStateLabel));
  const briefProgressValueLabel = progressValue == null ? "Unknown" : `${progressValue}%`;
  const briefProgressStateLabel = progressValue == null
    ? "Progress unavailable"
    : progressLooksComplete
      ? "Complete"
      : progressStateLabel;
  const activeDetailLabel = operationsActiveDetailLabel(runningCount, attentionCount);
  const queueDetailLabel = operationsQueueDetailLabel(queueRows.length);
  const alertDetailLabel = missionAlertDetailLabel(sliceNotificationCount);
  const latestDetail = latestThreadRow
    ? agentPreviewDetail(latestThreadRow)
    : workbenchState?.progress?.nextAction || "Waiting for the next live mission update.";
  const compactLatestDetail = String(latestDetail || "")
    .replace(/^Runtime output:\s*/i, "")
    .replace(/^#+\s*/g, "")
    .replace(/\s+/g, " ")
    .trim();
  const briefDetail = compactLatestDetail.length > 210
    ? `${compactLatestDetail.slice(0, 207).trim()}...`
    : compactLatestDetail;
  const sourceRawLabel = liveDataStatus?.source || "control-room summary";
  const sourceCacheStatus = liveDataStatus?.summaryCache?.status || "";
  const sourceLabel = "Live NAS summary";
  return (
    <section className="fluxos-live-operations-brief" aria-label="Live operations brief" data-live-operations-brief="true">
      <div className="fluxos-live-brief-main">
        <span
          data-live-brief-cache-status={sourceCacheStatus || undefined}
          data-live-brief-source-label={sourceLabel}
          data-live-brief-source-raw={sourceRawLabel}
        >
          {sourceLabel}
        </span>
        <strong>{workbenchState?.missionTitle || `${activeCount} active live mission${activeCount === 1 ? "" : "s"}`}</strong>
        <p title={compactLatestDetail}>{briefDetail}</p>
      </div>
      <div className="fluxos-live-brief-metrics">
        <div
          className={!progressIsCompletion ? "non-completion-progress" : ""}
          data-live-brief-progress-label={briefProgressStateLabel}
          data-live-brief-progress-value-label={briefProgressValueLabel}
          data-brief-progress-kind={progressKind || undefined}
        >
          <span>{progressIsCompletion ? "Progress" : "State"}</span>
          <strong>{briefProgressValueLabel}</strong>
          <em>{briefProgressStateLabel}</em>
        </div>
        <div data-live-brief-active-detail={activeDetailLabel}>
          <span>Active</span>
          <strong>{activeCount}</strong>
          <em>{activeDetailLabel}</em>
        </div>
        <div data-live-brief-queue-detail={queueDetailLabel}>
          <span>Queue</span>
          <strong>{queueRows.length}</strong>
          <em>{queueDetailLabel}</em>
        </div>
        <div data-live-brief-alert-detail={alertDetailLabel}>
          <span>Alerts</span>
          <strong>{notificationCount}</strong>
          <em>{alertDetailLabel}</em>
        </div>
      </div>
      <div
        aria-label="Live operations actions"
        className="fluxos-live-brief-actions"
        data-live-operations-actions="true"
      >
        <button
          aria-label="Open Agent thread"
          data-live-operations-action="agent"
          disabled={!workbenchState?.missionId || !onOpenAgent}
          onClick={onOpenAgent}
          type="button"
        >
          Agent
        </button>
        <button
          aria-label="Open queue"
          data-live-operations-action="queue"
          disabled={!topQueueRow?.workspaceId || !onOpenQueue}
          onClick={onOpenQueue}
          type="button"
        >
          Queue
        </button>
        <button
          aria-label="Open notifications"
          data-live-operations-action="notify"
          disabled={notificationCount <= 0 || !onOpenNotifications}
          onClick={onOpenNotifications}
          type="button"
        >
          Notify
        </button>
      </div>
    </section>
  );
}

function LiveGuidedNextSteps({
  liveDataStatus,
  onOpenAgent,
  onOpenNotifications,
  onOpenProof,
  onOpenQueue,
  queueRows = [],
  threadRows = [],
  workbenchState,
}) {
  if (liveDataStatus?.previewMode !== "live") {
    return null;
  }
  const hasThreadRows = asList(threadRows).length > 0;
  const hasQueueRows = asList(queueRows).length > 0;
  const hasNotifications = Number(liveDataStatus?.notificationCount || 0) > 0;
  const progressValue = clampPercent(workbenchState?.progress?.value);
  const proofReady = progressValue != null || asList(workbenchState?.proofDiff?.rows).length > 0;
  const steps = [
    {
      id: "agent-report",
      label: "Read current Agent report",
      detail: hasThreadRows
        ? "The live mission has selectable Hermes/runtime report rows."
        : "Open Agent when the NAS detail endpoint returns report rows.",
      status: hasThreadRows ? "ready" : "waiting",
      action: onOpenAgent,
      actionLabel: "Open Agent",
      disabled: !workbenchState?.missionId || !onOpenAgent,
    },
    {
      id: "queue",
      label: "Check multi-project queue",
      detail: hasQueueRows
        ? `${asList(queueRows).length} dependency-aware project rows are ranked by the NAS scheduler.`
        : "No ranked queue rows are available in the live summary.",
      status: hasQueueRows ? "ready" : "waiting",
      action: onOpenQueue,
      actionLabel: "Open queue",
      disabled: !hasQueueRows || !onOpenQueue,
    },
    {
      id: "notifications",
      label: "Keep progress notifications visible",
      detail: hasNotifications
        ? `${Number(liveDataStatus.notificationCount || 0)} live alerts; ${missionAlertDetailLabel(liveDataStatus.sliceNotificationCount)}.`
        : "No visible live alerts are pending.",
      status: hasNotifications ? "ready" : "waiting",
      action: onOpenNotifications,
      actionLabel: "Show alerts",
      disabled: !hasNotifications || !onOpenNotifications,
    },
    {
      id: "proof",
      label: "Review proof before trusting output",
      detail: proofReady
        ? "Progress/proof evidence exists for the selected live mission."
        : "Wait for the next mission proof or runtime event before closing the loop.",
      status: proofReady ? "ready" : "waiting",
      action: onOpenProof,
      actionLabel: "Open proof",
      disabled: !onOpenProof,
    },
  ];
  return (
    <section className="fluxos-guided-next-steps" aria-label="Live guided next steps" data-live-guided-next-steps="true">
      <div className="fluxos-section-head">
        <span>Guided next steps</span>
        <strong>{workbenchState?.missionTitle || "Live mission path"}</strong>
      </div>
      <div className="fluxos-guided-step-list">
        {steps.map((step, index) => (
          <article className={`status-${step.status}`} data-guided-step={step.id} key={step.id}>
            <span>{String(index + 1).padStart(2, "0")}</span>
            <div>
              <strong>{step.label}</strong>
              <p>{step.detail}</p>
            </div>
            <button disabled={step.disabled} onClick={step.action} type="button">{step.actionLabel}</button>
          </article>
        ))}
      </div>
    </section>
  );
}

function LiveOperatorTutorialPath({
  liveDataStatus,
  onOpenAgent,
  onOpenNotifications,
  onOpenProof,
  onOpenQueue,
  queueRows = [],
  threadRows = [],
  workbenchState,
}) {
  if (liveDataStatus?.previewMode !== "live") {
    return null;
  }
  const queueCount = asList(queueRows).length;
  const threadCount = asList(threadRows).length;
  const notificationCount = Number(liveDataStatus?.notificationCount || 0);
  const sliceNotificationCount = Number(liveDataStatus?.sliceNotificationCount || 0);
  const progressValue = clampPercent(workbenchState?.progress?.value);
  const proofRows = asList(workbenchState?.proofDiff?.rows).length;
  const milestones = [
    {
      id: "mission",
      label: "Pick the active mission",
      detail: workbenchState?.missionTitle || `${Number(liveDataStatus?.runningMissionCount || 0)} running mission rows from the NAS.`,
      done: Boolean(workbenchState?.missionId || workbenchState?.missionTitle),
      action: onOpenAgent,
      actionLabel: "Open mission",
      disabled: !workbenchState?.missionId || !onOpenAgent,
    },
    {
      id: "queue",
      label: "Check project order",
      detail: queueCount ? `${queueCount} scheduler rows are ranked by dependency and root safety.` : "No live scheduler rows returned for this refresh.",
      done: queueCount > 0,
      action: onOpenQueue,
      actionLabel: "Queue",
      disabled: queueCount <= 0 || !onOpenQueue,
    },
    {
      id: "agent",
      label: "Read the Agent report",
      detail: threadCount ? `${threadCount} current Hermes/runtime report rows are ready.` : "Open Agent after the mission detail endpoint returns report rows.",
      done: threadCount > 0,
      action: onOpenAgent,
      actionLabel: "Agent",
      disabled: !workbenchState?.missionId || !onOpenAgent,
    },
    {
      id: "notifications",
      label: "Keep progress visible",
      detail: `${notificationCount} live notifications; ${missionAlertDetailLabel(sliceNotificationCount)}.`,
      done: notificationCount > 0,
      action: onOpenNotifications,
      actionLabel: "Alerts",
      disabled: notificationCount <= 0 || !onOpenNotifications,
    },
    {
      id: "proof",
      label: "Trust only after proof",
      detail: progressValue != null || proofRows
        ? `${progressValue == null ? "No %" : `${progressValue}%`} progress · ${proofRows} proof rows.`
        : "Wait for a progress value, proof row, or runtime evidence before closing the loop.",
      done: progressValue != null || proofRows > 0,
      action: onOpenProof,
      actionLabel: "Proof",
      disabled: !onOpenProof,
    },
  ];
  const completedCount = milestones.filter(item => item.done).length;
  return (
    <section className="fluxos-live-tutorial-path" aria-label="Live operator tutorial path" data-live-tutorial-path="true">
      <div className="fluxos-section-head">
        <span>Live operator tutorial</span>
        <strong>{completedCount}/{milestones.length} steps ready</strong>
      </div>
      <p>
        This path is built from current NAS mission, queue, Agent, notification, and proof data. It renders no sample tutorial steps.
      </p>
      <div className="fluxos-live-tutorial-steps">
        {milestones.map((step, index) => (
          <article className={step.done ? "done" : "waiting"} data-live-tutorial-step={step.id} key={step.id}>
            <span>{String(index + 1).padStart(2, "0")}</span>
            <div>
              <strong>{step.label}</strong>
              <p>{step.detail}</p>
            </div>
            <button disabled={step.disabled} onClick={step.action} type="button">{step.actionLabel}</button>
          </article>
        ))}
      </div>
    </section>
  );
}

function RuntimeCapabilityPills({ capabilities = [] }) {
  if (!capabilities.length) {
    return <p className="reference-surface-footnote">No runtime capabilities were reported yet.</p>;
  }
  return (
    <div className="reference-chip-row">
      {capabilities.map(item => (
        <span className="reference-mini-pill" key={item.key || item.label}>
          {item.label}
        </span>
      ))}
    </div>
  );
}

function SlashCommandPanel({ className, commands = [], draft = "", onUseCommand }) {
  const query = String(draft || "").trim().toLowerCase();
  const filteredCommands = query.startsWith("/")
    ? commands.filter(item => {
        const haystack = `${item.command} ${item.label || ""} ${item.detail || ""} ${item.harness || ""} ${item.kind || ""}`.toLowerCase();
        return haystack.includes(query);
      })
    : commands;
  const priorityFor = item => {
    const kind = String(item.kind || "").toLowerCase();
    if (kind === "comment") {
      return 0;
    }
    if (kind === "skill") {
      return 1;
    }
    if (kind === "codex") {
      return 3;
    }
    return 2;
  };
  const visibleCommands = filteredCommands
    .slice()
    .sort((left, right) => priorityFor(left) - priorityFor(right))
    .slice(0, 8);
  const commandTitle = item => item.label || item.command;
  const commandBadge = item => {
    const kind = String(item.kind || item.harness || "command").toLowerCase();
    if (kind === "skill") {
      return "S";
    }
    if (kind === "comment") {
      return "C";
    }
    if (kind === "codex") {
      return "Cx";
    }
    return "/";
  };

  return (
    <article className={cx("reference-support-panel reference-slash-panel", className)}>
      <div className="reference-builder-section-head">
        <div>
          <strong>Slash Commands</strong>
          <span>
            {query.startsWith("/")
              ? "Filtered by the composer. Clicking inserts the command."
              : "Built from the active runtime command catalog and local installed skills."}
          </span>
        </div>
      </div>
      {visibleCommands.length > 0 ? (
        <div className="reference-command-grid">
          {visibleCommands.map(item => (
            <button
              className={cx("reference-command-card", item.kind && `kind-${item.kind}`)}
              key={`${item.harness}-${item.command}`}
              onClick={() => onUseCommand(item.command)}
              type="button"
            >
              <div className="reference-command-head">
                <span className="reference-command-token">{commandBadge(item)}</span>
                <strong>{commandTitle(item)}</strong>
                <span>{item.harness}</span>
              </div>
              {item.label ? <code>{item.command}</code> : null}
              <p>{item.detail}</p>
            </button>
          ))}
        </div>
      ) : (
        <p className="reference-surface-footnote">No slash commands match the current draft.</p>
      )}
    </article>
  );
}

function SettingsSurface({ onRequestAction, settingsState }) {
  const {
    activeRuleSet,
    activeTab = "general",
    appearance,
    authOptions = { openai: [], minimax: [] },
    codexImport = {
      available: false,
      recentThreads: [],
      workspaces: [],
      notes: [],
      sessionCount: 0,
      skillCount: 0,
    },
    members = [],
    onImportAllCodexWorkspaces,
    onImportCodexWorkspace,
    onPickWorkspaceFolder,
    onRefreshCodexImport,
    onApplyActiveRuleSet,
    onRouteOverrideChange,
    onSaveWorkspacePolicy,
    onSetAppearance,
    onSetTab,
    onWorkspaceProfileFieldChange,
    privacy = { conversationRetention: "90 days", fileRetention: "30 days" },
    providers = [],
    bridgeSessions = [],
    storageBridge = {},
    setupServices = [],
    beginnerSetupCards = [],
    progressiveSetup = null,
    safeUpdateAction = null,
    chatgptConnection = {},
    routeOptions = { harnesses: [], providers: [], efforts: [], models: [], routingStrategies: [], executionTargets: [] },
    runtimes = [],
    sidebarBehaviorOptions = [],
    workspaceId,
    workspaceName,
    workspaceProfileForm = {
      userProfile: "builder",
      preferredHarness: "",
      openaiCodexAuthMode: "none",
      minimaxAuthMode: "none",
      routingStrategy: "profile_default",
      executionTargetPreference: "workspace_root",
      routeOverrides: [],
    },
  } = settingsState;
  const tabDefs = [
    ["general", "General", Settings],
    ["providers", "Models & Accounts", Sparkles],
    ["storage", "Storage", Database],
    ["tools", "Tools & Ports", SquareTerminal],
    ["rules", "Rules & Routing", Shield],
    ["members", "Members", Users],
    ["privacy", "Data & Privacy", Database],
  ];
  const previewSwatches = [
    ["Primary accent", appearance.accent],
    ["Secondary accent", appearance.accentAlt],
    ["Surface", appearance.surface],
    ["Card surface", appearance.surfaceSoft],
  ];
  const appearancePresets = [
    {
      id: "graphite-noir",
      name: "Graphite Noir",
      description: "Black, gray, and neutral graphite accents. This is the Fluxio default.",
      values: {
        accent: "#e7e7e7",
        accentAlt: "#9aa3a0",
        surface: "#ffffff",
        surfaceSoft: "#f6f8fc",
        line: "#d8deea",
        text: "#121826",
        stylePreset: "graphite-noir",
      },
    },
    {
      id: "operator-dark",
      name: "Operator Dark",
      description: "Dense dark control room with gold action focus.",
      values: {
        accent: "#d6a84f",
        accentAlt: "#7ed996",
        surface: "#121514",
        surfaceSoft: "#1a1e1c",
        line: "#343a37",
        text: "#f7f1e8",
        stylePreset: "operator-dark",
      },
    },
    {
      id: "school-calm",
      name: "School Calm",
      description: "Low-noise classroom preset for tutorials and guided users.",
      values: {
        accent: "#b98a35",
        accentAlt: "#667085",
        surface: "#f7f7f2",
        surfaceSoft: "#ffffff",
        line: "#d8dccf",
        text: "#171b1a",
        stylePreset: "school-calm",
      },
    },
    {
      id: "neo-brutalist",
      name: "Neo Brutalist",
      description: "Paper, hard ink, loud panels, and physical controls.",
      values: {
        accent: "#f4c430",
        accentAlt: "#ff6b4a",
        surface: "#fff8dc",
        surfaceSoft: "#f2ead0",
        line: "#111111",
        text: "#101010",
        stylePreset: "neo-brutalist",
      },
    },
    {
      id: "blueprint-lab",
      name: "Blueprint Lab",
      description: "Technical blueprints, cyan lines, and calm engineering surfaces.",
      values: {
        accent: "#58c7f3",
        accentAlt: "#f4c430",
        surface: "#071827",
        surfaceSoft: "#0e2a3d",
        line: "#5ec8ef",
        text: "#e8fbff",
        stylePreset: "blueprint-lab",
      },
    },
    {
      id: "signal-bloom",
      name: "Signal Bloom",
      description: "Warm paper, coral actions, mint status, and editorial energy.",
      values: {
        accent: "#ff6b4a",
        accentAlt: "#48bf84",
        surface: "#fff2e1",
        surfaceSoft: "#ffe1d6",
        line: "#2a211b",
        text: "#1f1712",
        stylePreset: "signal-bloom",
      },
    },
    {
      id: "console-candy",
      name: "Console Candy",
      description: "Bright terminal rhythm with saturated rails and readable dark panels.",
      values: {
        accent: "#8df15a",
        accentAlt: "#ff5fa2",
        surface: "#0e1014",
        surfaceSoft: "#181c22",
        line: "#2f3745",
        text: "#f7fbff",
        stylePreset: "console-candy",
      },
    },
    {
      id: "cel-rig",
      name: "Cel Rig",
      description: "Animation-cel flats, keyline shadows, timing marks, and clean color holds.",
      values: {
        accent: "#2f6bff",
        accentAlt: "#ffcf3f",
        surface: "#f8fbff",
        surfaceSoft: "#dceaff",
        line: "#101820",
        text: "#101820",
        stylePreset: "cel-rig",
      },
    },
    {
      id: "texture-board",
      name: "Texture Board",
      description: "Material swatches, paper grain, region labels, and tactile output checks.",
      values: {
        accent: "#7a5c34",
        accentAlt: "#4f8f6b",
        surface: "#f5ead7",
        surfaceSoft: "#e8d4b3",
        line: "#2b2118",
        text: "#201812",
        stylePreset: "texture-board",
      },
    },
    {
      id: "style-bible",
      name: "Style Bible",
      description: "Reference sheets for palette, line weight, texture, staging, and motion timing.",
      values: {
        accent: "#b84cff",
        accentAlt: "#16b8a6",
        surface: "#fbf7ff",
        surfaceSoft: "#efe2ff",
        line: "#24152d",
        text: "#201426",
        stylePreset: "style-bible",
      },
    },
  ];
  const applyAppearancePreset = preset => {
    Object.entries(preset.values).forEach(([key, value]) => onSetAppearance(key, value));
  };
  const bridgePortRows = asList(bridgeSessions).map(session => {
    const endpoint = String(session.bridge_endpoint || session.bridgeEndpoint || "");
    let host = endpoint || "local";
    let port = "";
    try {
      const parsed = new URL(endpoint);
      host = parsed.hostname || endpoint;
      port = parsed.port || (parsed.protocol === "https:" ? "443" : parsed.protocol === "http:" ? "80" : "");
    } catch {
      const match = endpoint.match(/:(\d+)(?:\/|$)/);
      port = match?.[1] || "";
    }
    return {
      id: session.app_id || session.session_id || endpoint,
      label: session.app_name || session.app_id || "Bridge",
      role: session.ui_hints?.bridgeRole || session.serviceRole || session.bridge_transport || "bridge",
      host,
      port: port || session.ui_hints?.controlPort || session.latest_task_result?.payload?.controlPort || "",
      status: session.bridge_health || session.status || "unknown",
      actions: asList(session.serviceActions),
    };
  });
  const managedServiceRows = asList(setupServices).map(service => ({
    id: service.serviceId || service.label,
    label: service.label || service.serviceId,
    role: service.serviceRole || service.serviceCategory || service.installSource || "service",
    host: service.bridgeEndpoint || service.installSource || service.version || "local",
    port: service.controlPort || service.port || "",
    status: service.currentHealthStatus || service.lastVerificationResult || "unknown",
    actions: asList(service.serviceActions),
  }));
  const managementRows = Array.from(
    [...bridgePortRows, ...managedServiceRows].filter(item => item.id).reduce((rows, item) => {
      const existing = rows.get(item.id);
      if (!existing) {
        rows.set(item.id, item);
        return rows;
      }
      rows.set(item.id, {
        ...existing,
        ...item,
        host: item.host || existing.host,
        port: item.port || existing.port,
        status: item.status || existing.status,
        actions: [...asList(existing.actions), ...asList(item.actions)],
      });
      return rows;
    }, new Map()).values(),
  );
  const collectBridgeActions = matcher => {
    const seen = new Set();
    return managementRows.flatMap(row =>
      asList(row.actions).map(action => ({ ...action, serviceLabel: row.label, serviceRole: row.role })),
    ).filter(action => {
      const key = `${action.actionId || action.label}-${action.commandSurface || ""}-${action.serviceRole || ""}`;
      if (seen.has(key) || !matcher(action)) {
        return false;
      }
      seen.add(key);
      return true;
    });
  };
  const nasActions = collectBridgeActions(action =>
    /nas|sync|ssh|fast/i.test(`${action.serviceRole || ""} ${action.actionId || ""} ${action.label || ""}`),
  );
  const cloudActions = collectBridgeActions(action =>
    /cloud|drive|google/i.test(`${action.serviceRole || ""} ${action.actionId || ""} ${action.label || ""}`),
  );
  const storageQuickActions = [...nasActions, ...cloudActions].slice(0, 6);

  return (
    <section className="reference-settings-surface">
      <div className="reference-settings-header">
        <div>
          <h1>Settings</h1>
          <p>Manage your workspace, models, setup, appearance, and privacy.</p>
        </div>
      </div>

      <div className="reference-settings-tabs">
        {tabDefs.map(([id, label, Icon]) => (
          <button
            className={activeTab === id ? "active" : ""}
            key={id}
            onClick={() => onSetTab(id)}
            type="button"
          >
            <Icon size={15} strokeWidth={1.9} />
            <span>{label}</span>
          </button>
        ))}
      </div>

      {activeTab === "general" ? (
        <div className="reference-settings-general-layout">
          <div className="reference-settings-stack-column">
            <article className="reference-settings-card">
              <strong>Workspace</strong>
              <SurfaceField label="Workspace Name">
                <div className="reference-static-value">{workspaceName}</div>
              </SurfaceField>
              <SurfaceField label="Workspace ID">
                <div className="reference-static-value">{workspaceId}</div>
              </SurfaceField>
              <SurfaceField label="Workspace profile">
                <select
                  onChange={event => onWorkspaceProfileFieldChange("userProfile", event.target.value)}
                  value={workspaceProfileForm.userProfile}
                >
                  <option value="beginner">Beginner</option>
                  <option value="builder">Builder</option>
                  <option value="advanced">Advanced</option>
                  <option value="experimental">Experimental</option>
                </select>
              </SurfaceField>
              <SurfaceField label="Preferred work engine">
                <select
                  onChange={event => onWorkspaceProfileFieldChange("preferredHarness", event.target.value)}
                  value={workspaceProfileForm.preferredHarness}
                >
                  {routeOptions.harnesses.map(option => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </SurfaceField>
              <SurfaceField label="NAS sync mode">
                <select
                  onChange={event => {
                    const enabled = event.target.value !== "manual";
                    onWorkspaceProfileFieldChange("syncMode", event.target.value);
                    onWorkspaceProfileFieldChange("autoSyncToNas", enabled);
                  }}
                  value={workspaceProfileForm.syncMode || "manual"}
                >
                  <option value="manual">Manual</option>
                  <option value="auto_nas_mirror">Auto NAS mirror</option>
                  <option value="synology_drive">Synology Drive</option>
                </select>
              </SurfaceField>
              <SurfaceField label="Computer folder">
                <input
                  onChange={event => onWorkspaceProfileFieldChange("localProjectPath", event.target.value)}
                  placeholder="C:/Users/paul/Projects/my-project"
                  value={workspaceProfileForm.localProjectPath || ""}
                />
              </SurfaceField>
              <SurfaceField label="NAS mirror folder">
                <input
                  onChange={event => onWorkspaceProfileFieldChange("nasProjectPath", event.target.value)}
                  placeholder="/volume1/Saclay/projects/my-project"
                  value={workspaceProfileForm.nasProjectPath || ""}
                />
              </SurfaceField>
              <SurfaceField label="Sync direction">
                <select
                  onChange={event => onWorkspaceProfileFieldChange("syncDirection", event.target.value)}
                  value={workspaceProfileForm.syncDirection || "bidirectional"}
                >
                  <option value="bidirectional">Bidirectional</option>
                  <option value="local_to_nas">Local to NAS</option>
                  <option value="nas_to_local">NAS to local</option>
                </select>
              </SurfaceField>
              <div className="reference-settings-actions">
                <button className="reference-black-button" onClick={onSaveWorkspacePolicy} type="button">
                  Save changes
                </button>
              </div>
            </article>

            <article className="reference-settings-card">
              <div className="reference-builder-section-head">
                <div>
                  <strong>Codex projects and folders</strong>
                  <span>
                    Bring over recent Codex folders, inspect recent threads, and add a project folder.
                  </span>
                </div>
                <div className="reference-inline-actions">
                  <button
                    className="reference-outline-button"
                    disabled={codexImport.isRefreshing}
                    onClick={onRefreshCodexImport}
                    type="button"
                  >
                    {codexImport.isRefreshing ? "Scanning..." : "Refresh"}
                  </button>
                  <button className="reference-outline-button" onClick={onPickWorkspaceFolder} type="button">
                    <FolderOpen size={16} strokeWidth={1.9} />
                    <span>Add folder</span>
                  </button>
                  <button
                    className="reference-black-button"
                    disabled={!asList(codexImport.workspaces).length}
                    onClick={onImportAllCodexWorkspaces}
                    type="button"
                  >
                    Import all
                  </button>
                </div>
              </div>
              <div className="reference-settings-summary-grid">
                <article><span>Codex home</span><strong>{codexImport.codexHome || "Not found"}</strong></article>
                <article><span>Recent threads</span><strong>{codexImport.sessionCount || 0}</strong></article>
                <article><span>Detected workspaces</span><strong>{asList(codexImport.workspaces).length}</strong></article>
                <article><span>Local skills</span><strong>{codexImport.skillCount || 0}</strong></article>
              </div>
              {asList(codexImport.notes).length ? (
                <div className="reference-note-stack">
                  {codexImport.notes.map(note => (
                    <p className="reference-surface-footnote" key={note}>{note}</p>
                  ))}
                </div>
              ) : null}
              {codexImport.isRefreshing && !asList(codexImport.workspaces).length ? (
                <p className="reference-surface-footnote">
                  Scanning Codex sources in the background. The rest of Settings is ready to use.
                </p>
              ) : null}
              <div className="reference-provider-grid codex">
                {asList(codexImport.workspaces).map(item => (
                  <article className="reference-provider-card" key={item.path}>
                    <div className="reference-builder-section-head">
                      <div>
                        <strong>{item.name}</strong>
                        <span>{item.path}</span>
                      </div>
                      <StatusBadge label={`${item.threadCount || 0} threads`} tone="completed" />
                    </div>
                    <p>{item.latestThreadName || "Recent Codex workspace"}</p>
                    <div className="reference-inline-actions stretch">
                      <button className="reference-black-button" onClick={() => onImportCodexWorkspace(item)} type="button">
                        Import folder
                      </button>
                    </div>
                  </article>
                ))}
              </div>
              {asList(codexImport.recentThreads).length ? (
                <div className="reference-studio-chat compact">
                  {codexImport.recentThreads.slice(0, 6).map(thread => (
                    <article className="reference-studio-chat-row" key={thread.id}>
                      <div className="reference-feedback-meta">
                        <strong>{thread.threadName}</strong>
                        <span>{thread.updatedAt || "Recent"}</span>
                      </div>
                      <p>{thread.cwd || thread.source || "No workspace path recorded."}</p>
                    </article>
                  ))}
                </div>
              ) : null}
            </article>
          </div>

          <div className="reference-settings-stack-column">
            <article className="reference-settings-card">
              <div className="reference-builder-section-head">
                <div>
                  <strong>Ready Tonight</strong>
                  <span>Essentials first. Optional CLIs and advanced tools stay separate.</span>
                </div>
                {safeUpdateAction ? (
                  <button
                    className="reference-outline-button"
                    onClick={() => fluxioAction(onRequestAction, "setup:run-action", safeUpdateAction)}
                    type="button"
                  >
                    Update everything
                  </button>
                ) : null}
              </div>
              {progressiveSetup?.stages?.length ? (
                <div className="reference-settings-summary-grid" data-progressive-first-run="true">
                  {progressiveSetup.stages.map(stage => {
                    const items = asList(stage.items);
                    const ready = items.filter(item => item.status === "ready" || item.status === "detected_ready").length;
                    return (
                      <article key={stage.stageId}>
                        <span>{stage.label}</span>
                        <strong>{ready}/{items.length} ready</strong>
                        <p>{stage.description}</p>
                      </article>
                    );
                  })}
                </div>
              ) : null}
              <div className="reference-ready-tonight-grid" data-ready-tonight-setup="true">
                {asList(beginnerSetupCards).length ? asList(beginnerSetupCards).map(card => {
                  const status = String(card.status || "").toLowerCase();
                  const tone = status.includes("ready") || status.includes("update") ? "good" : status.includes("failed") ? "bad" : "warn";
                  const action = card.primaryAction || {};
                  return (
                    <article className={`tone-${tone}`} data-ready-tonight-card={card.cardId || card.label} key={card.cardId || card.label}>
                      <span>{card.plainStatus || card.status || "Checking"}</span>
                      <strong>{card.label}</strong>
                      <p>{card.nextAction || "No next action recorded."}</p>
                      <div className="reference-ready-tonight-actions">
                        <button
                          className="reference-outline-button"
                          disabled={!action.actionId}
                          onClick={() => fluxioAction(onRequestAction, "setup:run-action", action)}
                          type="button"
                        >
                          {action.label || (status.includes("ready") ? "Verify" : "Fix")}
                        </button>
                        {card.receipt?.title || card.receipt?.status ? (
                          <details>
                            <summary>What happened?</summary>
                            <p>{[card.receipt.title, card.receipt.status, card.receipt.executedAt].filter(Boolean).join(" · ")}</p>
                          </details>
                        ) : null}
                      </div>
                    </article>
                  );
                }) : (
                  <article className="tone-warn">
                    <span>Checking</span>
                    <strong>Setup cards pending</strong>
                    <p>Refresh setup health to load the beginner setup cards.</p>
                  </article>
                )}
              </div>
            </article>

            <article className="reference-settings-card">
              <div className="reference-builder-section-head">
                <div>
                  <strong>Advanced setup details</strong>
                  <span>Technical service list stays here when a repair needs exact evidence.</span>
                </div>
              </div>
              <div className="reference-settings-summary-grid">
                {asList(setupServices)
                  .filter(item => ["wsl2", "uv", "opencv", "openclaw", "hermes", "opencode_go_auth", "minimax_auth", "telegram_ready"].includes(item.serviceId))
                  .map(item => (
                    <article key={`setup-service-${item.serviceId}`}>
                      <span>{item.serviceId === "wsl2" ? "Linux helper" : item.label}</span>
                      <strong>
                        {item.currentHealthStatus === "healthy"
                          ? "Ready"
                          : item.updateAvailable
                            ? "Update available"
                            : "Needs setup"}
                      </strong>
                      <p>{item.details}</p>
                    </article>
                  ))}
              </div>
            </article>

            <article className="reference-settings-card">
              <strong>Appearance</strong>
              <details className="reference-settings-fold" open>
                <summary>Theme and collapse behavior</summary>
                <div className="reference-settings-block">
                <span>Theme</span>
                <div className="reference-theme-toggle">
                  <button className={appearance.theme === "light" ? "active" : ""} onClick={() => onSetAppearance("theme", "light")} type="button"><SunMedium size={18} strokeWidth={1.9} /><span>Light</span></button>
                  <button className={appearance.theme === "dark" ? "active" : ""} onClick={() => onSetAppearance("theme", "dark")} type="button"><Moon size={18} strokeWidth={1.9} /><span>Dark</span></button>
                  <button className={appearance.theme === "system" ? "active" : ""} onClick={() => onSetAppearance("theme", "system")} type="button"><Monitor size={18} strokeWidth={1.9} /><span>System</span></button>
                </div>
                </div>
                <div className="reference-settings-block">
                  <span>Sidebar behavior</span>
                  <div className="reference-density-toggle">
                    {sidebarBehaviorOptions.map(option => (
                      <button
                        className={appearance.sidebarBehavior === option.value ? "active" : ""}
                        key={option.value}
                        onClick={() => onSetAppearance("sidebarBehavior", option.value)}
                        type="button"
                      >
                        {option.label}
                      </button>
                    ))}
                  </div>
                </div>
              </details>

              <details className="reference-settings-fold" open>
                <summary>Color presets</summary>
                <div className="reference-preset-grid">
                  {appearancePresets.map(preset => (
                    <button
                      className="reference-preset-card"
                      key={preset.id}
                      onClick={() => applyAppearancePreset(preset)}
                      type="button"
                    >
                      <span>{preset.name}</span>
                      <strong>{preset.description}</strong>
                      <i style={{ background: preset.values.accent }} />
                      <i style={{ background: preset.values.accentAlt }} />
                      <i style={{ background: preset.values.surfaceSoft }} />
                    </button>
                  ))}
                </div>
                <div className="reference-settings-block">
                <span>Accent Color</span>
                <div className="reference-color-swatches">
                  {["#d6a84f", "#9aa3a0", "#1fb68f", "#f59e0b", "#e14f63"].map(color => (
                    <button
                      className={appearance.accent === color ? "active" : ""}
                      key={color}
                      onClick={() => onSetAppearance("accent", color)}
                      style={{ background: color }}
                      type="button"
                    />
                  ))}
                </div>
                </div>
              </details>

              <details className="reference-settings-fold" open>
                <summary>Style and texture system</summary>
                <div className="reference-style-dna-grid" aria-label="Style production controls">
                  <article>
                    <span>Reference capture</span>
                    <strong>Boards, shots, and UI crops</strong>
                    <p>Collect example screens, animation stills, and product screenshots as named references.</p>
                  </article>
                  <article>
                    <span>Region language</span>
                    <strong>Palette, line, shape, texture</strong>
                    <p>Describe each surface by material rules rather than one vague style label.</p>
                  </article>
                  <article>
                    <span>Motion timing</span>
                    <strong>Ease, hold, anticipation</strong>
                    <p>Record animation-industry timing notes so generated output can match the intended feel.</p>
                  </article>
                  <article>
                    <span>Output proof</span>
                    <strong>Compare, annotate, export</strong>
                    <p>Keep generated UI, image, or video frames tied to comments and verification screenshots.</p>
                  </article>
                </div>
              </details>

              <details className="reference-settings-fold" open>
                <summary>Information density</summary>
                <div className="reference-settings-block">
                  <span>Density</span>
                  <div className="reference-density-toggle">
                    {["compact", "comfortable", "spacious"].map(option => (
                      <button
                        className={appearance.density === option ? "active" : ""}
                        key={option}
                        onClick={() => onSetAppearance("density", option)}
                        type="button"
                      >
                        {option[0].toUpperCase() + option.slice(1)}
                      </button>
                    ))}
                  </div>
                </div>
                <div className="reference-settings-block">
                  <span>Info mode</span>
                  <div className="reference-density-toggle">
                    {[
                      ["minimal", "Less info"],
                      ["balanced", "Balanced"],
                      ["expanded", "More info"],
                    ].map(([value, label]) => (
                      <button
                        className={(appearance.detailLevel || "balanced") === value ? "active" : ""}
                        key={value}
                        onClick={() => onSetAppearance("detailLevel", value)}
                        type="button"
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                </div>
              </details>

              <details className="reference-settings-fold">
                <summary>Advanced color tokens</summary>
                <div className="reference-settings-color-grid">
                {[
                  ["accent", "Primary Accent"],
                  ["accentAlt", "Secondary Accent"],
                  ["surface", "Settings Surface"],
                  ["surfaceSoft", "Card Surface"],
                  ["line", "Border Color"],
                  ["text", "Text Color"],
                ].map(([key, label]) => (
                  <SurfaceField key={key} label={label}>
                    <input
                      onChange={event => onSetAppearance(key, event.target.value)}
                      type="color"
                      value={appearance[key]}
                    />
                  </SurfaceField>
                ))}
                </div>
              </details>
            </article>

            <article className="reference-settings-card reference-settings-preview-card">
              <div className="reference-builder-section-head">
                <div>
                  <strong>Interface Preview</strong>
                  <span>Immediate preview of the current color tokens and shell behavior</span>
                </div>
                <Palette size={18} strokeWidth={1.9} />
              </div>
              <div
                className="reference-settings-live-preview"
                style={{
                  background: `linear-gradient(180deg, ${appearance.surfaceSoft} 0%, ${appearance.surface} 100%)`,
                  borderColor: appearance.line,
                  color: appearance.text,
                }}
              >
                <div className="reference-settings-live-preview-topbar">
                  <span>Neyvia Shell</span>
                  <div className="reference-settings-preview-pill-row">
                    <span style={{ background: appearance.accent, color: "#fff" }}>Primary</span>
                    <span style={{ background: appearance.accentAlt, color: appearance.text }}>Secondary</span>
                  </div>
                </div>
                <div className="reference-settings-live-preview-body">
                  <article style={{ borderColor: appearance.line }}>
                    <strong>Workspace Canvas</strong>
                    <p>Cards, controls, and backgrounds update from the appearance settings.</p>
                  </article>
                  <article style={{ borderColor: appearance.line }}>
                    <strong>Desktop Layout</strong>
                    <p>The rail, app canvas, and panels keep the same spacing system while colors change.</p>
                  </article>
                </div>
                <div className="reference-settings-preview-swatches">
                  {previewSwatches.map(([label, value]) => (
                    <div key={label}>
                      <span>{label}</span>
                      <strong>{value}</strong>
                    </div>
                  ))}
                </div>
              </div>
            </article>
          </div>
        </div>
      ) : null}

      {activeTab === "storage" ? (
        <div className="reference-settings-stack">
          <article className="reference-settings-card">
            <div className="reference-builder-section-head">
              <div>
                <strong>Computer and NAS bridge</strong>
                <span>
                  Keep local folders editable while a NAS-hosted runtime can stay online and use the same project tree.
                </span>
              </div>
              <StatusBadge
                label={storageBridge.connected ? "Connected" : storageBridge.available ? "Available" : "Not found"}
                tone={storageBridge.connected ? "completed" : storageBridge.available ? "running" : "paused"}
              />
            </div>
            <div className="reference-bridge-console">
              <article className="reference-bridge-node source">
                <span>Computer workspace</span>
                <strong>{storageBridge.sourceRoot || storageBridge.cloud?.sourceRoot || "Choose a local folder"}</strong>
                <p>Editable files stay on this machine while the runtime can keep running elsewhere.</p>
              </article>
              <article className="reference-bridge-route">
                <span>{storageBridge.selectedMode || storageBridge.cloud?.selectedMode || "configure"}</span>
                <strong>{storageBridge.safeDirections?.length ? storageBridge.safeDirections.join(" + ") : "preview required"}</strong>
                <p>{storageBridge.writePolicy || "preview_then_approve"} / {storageBridge.conflictPolicy || "keep_newer_and_log"}</p>
              </article>
              <article className="reference-bridge-node target">
                <span>Always-on targets</span>
                <strong>{storageBridge.targetRoot || storageBridge.cloud?.targetRoot || "NAS or Drive not mapped"}</strong>
                <p>
                  {storageBridge.selectedHost || storageBridge.cloud?.selectedHost || "Connect Synology, Google Drive, or another mounted folder."}
                </p>
              </article>
            </div>
            <div className="reference-bridge-action-bar">
              <div>
                <strong>Bridge commands</strong>
                <span>Runs through the same approval-aware workspace action contract as every other tool.</span>
              </div>
              <div className="reference-inline-actions compact">
                {storageQuickActions.length ? (
                  storageQuickActions.map(action => (
                    <button
                      className={action.requiresApproval ? "reference-outline-button" : "reference-link-button"}
                      key={`storage-action-${action.actionId}-${action.serviceRole || action.label}`}
                      onClick={() => onRequestAction?.("settings:run-action", { action })}
                      type="button"
                    >
                      {action.label || action.actionId}
                    </button>
                  ))
                ) : (
                  <StatusBadge label="No direct actions yet" tone="paused" />
                )}
              </div>
            </div>
            <div className="reference-settings-summary-grid">
              <article><span>Computer folder</span><strong>{storageBridge.sourceRoot || "Not mapped"}</strong></article>
              <article><span>NAS folder</span><strong>{storageBridge.targetRoot || "Not mapped"}</strong></article>
              <article><span>Route</span><strong>{storageBridge.selectedMode || "Offline"}</strong></article>
              <article>
                <span>Host</span>
                <strong>
                  {storageBridge.selectedHost || storageBridge.endpoint || "Not selected"}
                  {storageBridge.controlPort ? `:${storageBridge.controlPort}` : ""}
                </strong>
              </article>
              <article><span>Control</span><strong>{storageBridge.controlProtocol || storageBridge.nas?.controlProtocol || "ssh"} {storageBridge.controlPort || storageBridge.nas?.controlPort || 22}</strong></article>
              <article><span>Web route</span><strong>{storageBridge.nas?.publicEndpoint || storageBridge.publicEndpoint || storageBridge.nas?.endpoint || "HTTPS via DSM proxy"}</strong></article>
              <article><span>Port status</span><strong>{storageBridge.sshPortStatus || storageBridge.nas?.sshPortStatus || "Operator configured"}</strong></article>
              <article><span>Remote user</span><strong>{storageBridge.sshUser || storageBridge.nas?.sshUser || "Not configured"}</strong></article>
              <article><span>Remote root</span><strong>{storageBridge.remoteProjectRoot || storageBridge.nas?.remoteProjectRoot || "Not configured"}</strong></article>
            </div>
            {storageBridge.activationRequired || storageBridge.nas?.activationRequired ? (
              <article className="reference-provider-card">
                <div className="reference-builder-section-head">
                  <div>
                    <strong>{storageBridge.activationProject || storageBridge.nas?.activationProject || "Core"} activation needed</strong>
                    <span>{storageBridge.activationHint || storageBridge.nas?.activationHint || "Activate the storage project before using the NAS mapping."}</span>
                  </div>
                  <StatusBadge label="Mapping inactive" tone="paused" />
                </div>
                <p className="reference-surface-footnote">
                  {storageBridge.activationCommand || storageBridge.nas?.activationCommand || "C:/Users/paul/Projects/Cowork/map-synology-fast-path.cmd"}
                </p>
              </article>
            ) : null}
            <div className="reference-provider-grid">
              <article className="reference-provider-card">
                <strong>Transfer policy</strong>
                <p>
                  {storageBridge.writePolicy || "preview_then_approve"} · conflicts use {storageBridge.conflictPolicy || "keep_newer_and_log"}.
                </p>
                <div className="reference-inline-actions compact">
                  {asList(storageBridge.safeDirections).length ? (
                    storageBridge.safeDirections.map(direction => (
                      <StatusBadge key={direction} label={direction} tone="completed" />
                    ))
                  ) : (
                    <StatusBadge label="No write direction ready" tone="paused" />
                  )}
                  {storageBridge.requiresApprovalForWrite ? (
                    <StatusBadge label="Writes require approval" tone="running" />
                  ) : null}
                </div>
              </article>
              <article className="reference-provider-card">
                <strong>Current transfer</strong>
                <p>{storageBridge.summary || "No active upload or download is being reported."}</p>
                <div className="reference-inline-actions compact">
                  <StatusBadge label={storageBridge.health || "unknown"} tone={storageBridge.connected ? "completed" : "paused"} />
                  <StatusBadge label={storageBridge.activeDirection || "idle"} tone={storageBridge.activeDirection ? "running" : "paused"} />
                </div>
              </article>
            </div>
          </article>

          <article className="reference-settings-card">
            <div className="reference-builder-section-head">
              <div>
                <strong>Cloud drive bridge</strong>
                <span>Use Google Drive or another mounted cloud folder as a second storage route for project files.</span>
              </div>
              <StatusBadge
                label={storageBridge.cloud?.connected ? "Connected" : storageBridge.cloud?.available ? "Configure" : "Not registered"}
                tone={storageBridge.cloud?.connected ? "completed" : storageBridge.cloud?.available ? "running" : "paused"}
              />
            </div>
            <div className="reference-settings-summary-grid">
              <article><span>Computer folder</span><strong>{storageBridge.cloud?.sourceRoot || storageBridge.sourceRoot || "Not mapped"}</strong></article>
              <article><span>Cloud folder</span><strong>{storageBridge.cloud?.targetRoot || "Not mounted"}</strong></article>
              <article><span>Provider</span><strong>{storageBridge.cloud?.selectedHost || "Google Drive"}</strong></article>
              <article><span>Login</span><strong>{storageBridge.cloud?.googleLoginReady ? "Google ready" : "Needs Google login"}</strong></article>
            </div>
            <div className="reference-provider-grid">
              <article className="reference-provider-card">
                <strong>Mounted folders</strong>
                <div className="reference-note-stack">
                  {asList(storageBridge.cloud?.mountedRoots).length ? (
                    asList(storageBridge.cloud?.mountedRoots).slice(0, 4).map(item => (
                      <p className="reference-surface-footnote" key={`${item.provider}-${item.root}`}>
                        {item.provider}: {item.root}
                      </p>
                    ))
                  ) : (
                    <p>Google Drive for desktop, OneDrive, Dropbox, or a custom mounted path has not been detected.</p>
                  )}
                </div>
              </article>
              <article className="reference-provider-card">
                <strong>Cloud transfer policy</strong>
                <p>{storageBridge.cloud?.summary || "Cloud storage is waiting for a mounted folder or Google OAuth token."}</p>
                <div className="reference-inline-actions compact">
                  {asList(storageBridge.cloud?.safeDirections).length ? (
                    storageBridge.cloud.safeDirections.map(direction => (
                      <StatusBadge key={direction} label={direction} tone="completed" />
                    ))
                  ) : (
                    <StatusBadge label="No cloud write direction ready" tone="paused" />
                  )}
                  <StatusBadge label={storageBridge.cloud?.writePolicy || "preview_then_approve"} tone="running" />
                </div>
                <div className="reference-inline-actions compact">
                  <button
                    className="reference-outline-button"
                    onClick={() => window.open(storageBridge.cloud?.loginUrl || "https://drive.google.com/drive/my-drive", "_blank", "noopener,noreferrer")}
                    type="button"
                  >
                    <Database size={16} strokeWidth={1.9} />
                    <span>Open Google Drive</span>
                  </button>
                  <button
                    className="reference-link-button"
                    onClick={() => window.open(storageBridge.cloud?.desktopClientUrl || "https://www.google.com/drive/download/", "_blank", "noopener,noreferrer")}
                    type="button"
                  >
                    Drive desktop
                  </button>
                </div>
              </article>
            </div>
          </article>

          <article className="reference-settings-card">
            <div className="reference-builder-section-head">
              <div>
                <strong>Connected bridge sessions</strong>
                <span>Storage is managed through the same app capability contract as voice, monitoring, and future tools.</span>
              </div>
            </div>
            <div className="reference-provider-grid">
              {asList(bridgeSessions).length ? (
                asList(bridgeSessions).map(session => (
                  <article className={cx("reference-provider-card", session.status === "connected" && "connected")} key={session.session_id || session.app_id}>
                    <div className="reference-builder-section-head">
                      <div>
                        <strong>{session.app_name || session.app_id}</strong>
                        <span>{session.bridge_endpoint || session.bridge_transport || "Bridge manifest"}</span>
                      </div>
                      <StatusBadge label={session.bridge_health || session.status} tone={session.status === "connected" ? "completed" : "paused"} />
                    </div>
                    <p>{session.latest_task_result?.resultSummary || asList(session.notes)[0] || "No bridge task has reported yet."}</p>
                    {asList(session.context_preview).length ? (
                      <div className="reference-note-stack">
                        {asList(session.context_preview[0]?.items).slice(0, 5).map(item => (
                          <p className="reference-surface-footnote" key={`${session.app_id}-${item}`}>{item}</p>
                        ))}
                      </div>
                    ) : null}
                  </article>
                ))
              ) : (
                <article className="reference-provider-card">
                  <strong>No bridge sessions</strong>
                  <p>Register a connected app manifest before using NAS or tool bridge surfaces.</p>
                </article>
              )}
            </div>
          </article>
        </div>
      ) : null}

      {activeTab === "tools" ? (
        <div className="reference-settings-stack">
          <article className="reference-settings-card">
            <div className="reference-builder-section-head">
              <div>
                <strong>Tool and port management</strong>
                <span>
                  Runtime tools, connected-app bridges, NAS control, browser use, image tooling, and repair actions are listed here with their real endpoint state.
                </span>
              </div>
              <StatusBadge
                label={`${managementRows.length} managed`}
                tone={managementRows.some(item => item.status !== "healthy" && item.status !== "connected") ? "running" : "completed"}
              />
            </div>
            <div className="reference-port-grid">
              {managementRows.length ? (
                managementRows.map(item => (
                  <article className="reference-port-card" key={`tool-port-${item.id}`}>
                    <div>
                      <strong>{item.label}</strong>
                      <span>{item.role}</span>
                    </div>
                    <dl>
                      <div>
                        <dt>Endpoint</dt>
                        <dd>{item.host || "local"}</dd>
                      </div>
                      <div>
                        <dt>Port</dt>
                        <dd>{item.port || "n/a"}</dd>
                      </div>
                      <div>
                        <dt>Status</dt>
                        <dd>{item.status}</dd>
                      </div>
                    </dl>
                    {asList(item.actions).length ? (
                      <div className="reference-inline-actions compact">
                        {asList(item.actions).slice(0, 3).map(action => (
                          <button
                            className={action.requiresApproval ? "reference-outline-button" : "reference-link-button"}
                            key={`${item.id}-${action.actionId}`}
                            onClick={() => onRequestAction?.("settings:run-action", { action })}
                            type="button"
                          >
                            {action.label || action.actionId}
                          </button>
                        ))}
                      </div>
                    ) : (
                  <p>Live bridge actions appear after the service reports command capabilities.</p>
                    )}
                  </article>
                ))
              ) : (
                <article className="reference-port-card">
                  <div>
                    <strong>No managed services found</strong>
                    <span>setup</span>
                  </div>
                  <p>Run setup verification so Neyvia can inventory runtimes, image tools, bridges, and browser/computer-use ports.</p>
                </article>
              )}
            </div>
          </article>

          <article className="reference-settings-card">
            <div className="reference-builder-section-head">
              <div>
                <strong>Planned control ports</strong>
                <span>These are the app areas that should become first-class managed tools as features land.</span>
              </div>
            </div>
            <div className="reference-provider-grid">
              {[
                ["Image management", "Image generation, visual QA, asset folders, and selected-output promotion."],
                ["Preview use", "Local preview sessions, screenshots, page actions, and proof capture."],
                ["Computer use", "Desktop action lanes with approval boundaries and visible replay."],
                ["NAS runtime", "SSH/SFTP control on the detected SSH port plus optional SMB drive-letter sync."],
              ].map(([label, copy]) => (
                <article className="reference-provider-card" key={label}>
                  <strong>{label}</strong>
                  <p>{copy}</p>
                </article>
              ))}
            </div>
          </article>
        </div>
      ) : null}

      {activeTab === "providers" ? (
        <div className="reference-settings-stack">
          <article className="reference-settings-card">
            <strong>Model accounts</strong>
            <div className="reference-provider-grid">
              {providers.map(provider => (
                <article className={cx("reference-provider-card", provider.status && "connected")} key={provider.id}>
                  <div className="reference-builder-section-head">
                    <div>
                      <strong>{provider.label}</strong>
                      <span>{provider.env}</span>
                    </div>
                    <StatusBadge
                      label={provider.status ? "Connected" : provider.hasSecret ? "Key saved" : "Missing"}
                      tone={provider.status || provider.hasSecret ? "completed" : "paused"}
                    />
                  </div>
                  <p>{provider.note}</p>
                  {provider.quickAuth ? (
                    <div className="reference-provider-quickauth">
                      <button
                        className="reference-outline-button"
                        disabled={Boolean(provider.quickAuth.disabled)}
                        onClick={provider.onQuickAuth}
                        title={provider.quickAuth.disabled ? provider.quickAuth.detail : ""}
                        type="button"
                      >
                        <Sparkles size={16} strokeWidth={1.9} />
                        <span>{provider.quickAuth.label}</span>
                      </button>
                      <span>{provider.quickAuth.detail}</span>
                    </div>
                  ) : null}
                  {asList(provider.authLinks).length ? (
                    <div className="reference-inline-actions compact">
                      {provider.authLinks.map(link => (
                        <button className="reference-link-button" key={link.label} onClick={link.onClick} type="button">
                          {link.label}
                        </button>
                      ))}
                    </div>
                  ) : null}
                  <SurfaceField label="API key">
                    <input
                      autoComplete="off"
                      onChange={event => provider.onDraftChange(event.target.value)}
                      placeholder={provider.hasSecret ? "Stored. Paste a new key to replace it." : `Paste ${provider.env}`}
                      type="password"
                      value={provider.draft}
                    />
                  </SurfaceField>
                  <div className="reference-inline-actions stretch">
                    <button
                      className="reference-black-button"
                      disabled={provider.savingState === "saving"}
                      onClick={provider.onSave}
                      type="button"
                    >
                      {provider.savingState === "saving" ? "Saving..." : "Save key"}
                    </button>
                    <button
                      className="reference-outline-button"
                      disabled={provider.savingState === "clearing"}
                      onClick={provider.onClear}
                      type="button"
                    >
                      {provider.savingState === "clearing" ? "Clearing..." : "Clear"}
                    </button>
                  </div>
                </article>
              ))}
            </div>
          </article>

          <article className="reference-settings-card">
            <strong>ChatGPT connection</strong>
            <p>
              A real ChatGPT connection is an app/connector backed by an MCP server. Opening
              ChatGPT in a browser does not authenticate Neyvia or connect this desktop app.
            </p>
            <div className="reference-two-column-grid">
              <SurfaceField label="Current Neyvia local API">
                <input readOnly value={chatgptConnection.localApiUrl || "Local API not running"} />
              </SurfaceField>
              <SurfaceField label="ChatGPT-compatible MCP endpoint">
                <input readOnly value={chatgptConnection.mcpEndpoint || "Not implemented yet"} />
              </SurfaceField>
            </div>
            <p className="reference-surface-footnote">
              To connect from ChatGPT, create a ChatGPT app/connector for a remote MCP server.
              Neyvia currently exposes a secured local REST API; the MCP bridge still needs to be
              exposed before ChatGPT can connect directly.
            </p>
            <div className="reference-settings-actions split">
              {asList(chatgptConnection.links).map(link => (
                <button className="reference-outline-button" key={link.label} onClick={link.onClick} type="button">
                  {link.label}
                </button>
              ))}
            </div>
          </article>

          <article className="reference-settings-card">
            <strong>Account preferences</strong>
            <div className="reference-two-column-grid">
              <SurfaceField label="OpenAI / Codex auth path">
                <select
                  onChange={event => onWorkspaceProfileFieldChange("openaiCodexAuthMode", event.target.value)}
                  value={workspaceProfileForm.openaiCodexAuthMode}
                >
                  {authOptions.openai.map(option => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </SurfaceField>
              <SurfaceField label="MiniMax auth path">
                <select
                  onChange={event => onWorkspaceProfileFieldChange("minimaxAuthMode", event.target.value)}
                  value={workspaceProfileForm.minimaxAuthMode}
                >
                  {authOptions.minimax.map(option => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </SurfaceField>
            </div>
            <div className="reference-settings-actions">
              <button className="reference-black-button" onClick={onSaveWorkspacePolicy} type="button">
                Save auth preferences
              </button>
            </div>
          </article>

          <article className="reference-settings-card">
            <strong>Work engine availability</strong>
            <div className="reference-provider-grid">
              {runtimes.map(runtime => (
                <article className={cx("reference-provider-card", runtime.detected && "connected")} key={runtime.runtime_id}>
                  <div className="reference-builder-section-head">
                    <div>
                      <strong>{runtime.label}</strong>
                      <span>{runtime.command || "CLI not detected"}</span>
                    </div>
                    <StatusBadge label={runtime.detected ? "Detected" : "Missing"} tone={runtime.detected ? "completed" : "paused"} />
                  </div>
                  <p>{runtime.doctor_summary || runtime.doctorSummary || "Work engine status is unavailable."}</p>
                  <RuntimeCapabilityPills capabilities={asList(runtime.capabilities)} />
                </article>
              ))}
            </div>
          </article>
        </div>
      ) : null}

      {activeTab === "rules" ? (
        <div className="reference-settings-stack">
          <article className="reference-settings-card">
            <div className="reference-builder-section-head">
              <div>
                <strong>Active Workflow</strong>
                <span>{activeRuleSet?.description || "No workflow selected."}</span>
              </div>
              <button className="reference-black-button" onClick={onApplyActiveRuleSet} type="button">
                Apply workflow
              </button>
            </div>
            <div className="reference-settings-summary-grid">
              <article><span>Name</span><strong>{activeRuleSet?.name || "—"}</strong></article>
              <article><span>Approval mode</span><strong>{activeRuleSet?.approvalMode || "—"}</strong></article>
              <article><span>Work engine</span><strong>{workspaceProfileForm.preferredHarness}</strong></article>
              <article><span>Execution target</span><strong>{workspaceProfileForm.executionTargetPreference}</strong></article>
            </div>
          </article>

          <article className="reference-settings-card">
            <strong>Routing & Workspace Policy</strong>
            <div className="reference-two-column-grid">
              <SurfaceField label="Routing strategy">
                <select
                  onChange={event => onWorkspaceProfileFieldChange("routingStrategy", event.target.value)}
                  value={workspaceProfileForm.routingStrategy}
                >
                  {routeOptions.routingStrategies.map(option => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </SurfaceField>
              <SurfaceField label="Execution target">
                <select
                  onChange={event => onWorkspaceProfileFieldChange("executionTargetPreference", event.target.value)}
                  value={workspaceProfileForm.executionTargetPreference}
                >
                  {routeOptions.executionTargets.map(option => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </SurfaceField>
            </div>

            <div className="reference-route-plan-grid">
              {asList(workspaceProfileForm.routeOverrides).map(item => (
                <article className="reference-route-plan-card" key={item.role}>
                  <strong>{item.role[0].toUpperCase() + item.role.slice(1)}</strong>
                  <div className="reference-inline-form-row">
                    <select
                      onChange={event => onRouteOverrideChange(item.role, "provider", event.target.value)}
                      value={item.provider}
                    >
                      {routeOptions.providers.map(option => (
                        <option key={`${item.role}-${option.value}`} value={option.value}>
                          {option.label}
                        </option>
                      ))}
                    </select>
                    <select
                      onChange={event => onRouteOverrideChange(item.role, "effort", event.target.value)}
                      value={item.effort}
                    >
                      {routeOptions.efforts.map(option => (
                        <option key={`${item.role}-${option.value}`} value={option.value}>
                          {option.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  <select
                    onChange={event => onRouteOverrideChange(item.role, "model", event.target.value)}
                    value={item.model}
                  >
                    <option value="">Profile default</option>
                    {uniq([item.model, ...asList(routeOptions.models)].filter(Boolean)).map(option => (
                      <option key={`${item.role}-${option}`} value={option}>
                        {option}
                      </option>
                    ))}
                  </select>
                </article>
              ))}
            </div>

            <div className="reference-settings-actions">
              <button className="reference-black-button" onClick={onSaveWorkspacePolicy} type="button">
                Save routing policy
              </button>
            </div>
          </article>
        </div>
      ) : null}

      {activeTab === "members" ? (
        <div className="reference-settings-stack">
          <article className="reference-settings-card">
            <strong>Workspace Members</strong>
            <div className="reference-member-list">
              {members.map(member => (
                <div className="reference-member-row" key={`${member.name}-${member.role}`}>
                  <div className="reference-user-mini">{member.name.slice(0, 2).toUpperCase()}</div>
                  <div>
                    <strong>{member.name}</strong>
                    <p>{member.role}</p>
                  </div>
                </div>
              ))}
            </div>
          </article>

          <article className="reference-settings-card">
            <div className="reference-builder-section-head">
              <div>
                <strong>Account and workspace permissions</strong>
                <span>Owner accounts can change setup, models, bridges, permissions, and destructive actions. Member accounts can work inside approved projects and ask for escalation.</span>
              </div>
            </div>
            <div className="reference-permission-grid">
              {[
                ["Owner console", "Models, provider keys, NAS bridge, tools, member roles, retention, and reset actions.", "owner"],
                ["Member console", "Agent chat, assigned workspaces, tutorials, school/work modes, and non-destructive file review.", "user"],
                ["Approval boundary", "Writes, desktop control, cloud transfer, NAS transfer, and permission changes require an approval gate.", "approval"],
              ].map(([title, copy, tone]) => (
                <article className={`reference-permission-card tone-${tone}`} key={title}>
                  <span>{title}</span>
                  <p>{copy}</p>
                </article>
              ))}
            </div>
          </article>
        </div>
      ) : null}

      {activeTab === "privacy" ? (
        <div className="reference-settings-grid">
          <article className="reference-settings-card">
            <strong>Data & Retention</strong>
            <SurfaceField label="Conversation retention">
              <input readOnly value={privacy.conversationRetention} />
            </SurfaceField>
            <SurfaceField label="File retention">
              <input readOnly value={privacy.fileRetention} />
            </SurfaceField>
            <div className="reference-settings-actions split">
              <button className="reference-outline-button" onClick={() => onRequestAction?.("settings:export-data")} type="button">
                <FileText size={16} strokeWidth={1.9} />
                <span>Export Data</span>
              </button>
              <button className="reference-danger-button" onClick={() => onRequestAction?.("settings:delete-workspace")} type="button">Delete Workspace</button>
            </div>
          </article>
          <article className="reference-settings-card">
            <strong>Workspace Notes</strong>
            <p>Sidebar behavior, color choices, account preferences, and routing policies are saved inside Neyvia.</p>
            <p>Published workflows immediately update the workspace routing overrides used for agent follow-ups.</p>
          </article>
        </div>
      ) : null}
    </section>
  );
}

const FLUXIO_THEMES = [
  {
    id: "noir",
    label: "Neyvia Noir",
    bestFor: "Daily work",
    density: "Balanced",
    motion: "Calm",
    contrast: "High",
  },
  {
    id: "glass",
    label: "Glass Studio",
    bestFor: "AI workspace",
    density: "Balanced",
    motion: "Fluid",
    contrast: "High",
  },
  {
    id: "terminal",
    label: "Terminal Ops",
    bestFor: "Runs and logs",
    density: "Compact",
    motion: "Minimal",
    contrast: "High",
  },
  {
    id: "blueprint",
    label: "Blueprint Lab",
    bestFor: "Builder maps",
    density: "Balanced",
    motion: "Precise",
    contrast: "High",
  },
  {
    id: "swiss",
    label: "Swiss Editorial",
    bestFor: "Research",
    density: "Spacious",
    motion: "Minimal",
    contrast: "High",
  },
  {
    id: "brutal",
    label: "Neo-Brutalist",
    bestFor: "Experimental",
    density: "Comfortable",
    motion: "Snappy",
    contrast: "Very high",
  },
];

const FLUXIO_THEME_STORAGE_KEY = "fluxio.os.theme";

const AGENT_PLAN = [
  ["Scope", "Read project state and collect reference intent.", "done"],
  ["Edit", "Apply the shell, review bundle, and visual control surfaces.", "running"],
  ["Verify", "Run build, browser smoke, and responsive screenshots.", "queued"],
  ["Merge gate", "Summarize changed files, evidence, and remaining risk.", "queued"],
];

const TOOL_EVENTS = [];

const CHANGED_FILES = [];

const BUILDER_FLOWS = [];

const SKILL_CARDS = [
  ["Frontend polish", "Visual QA, responsive checks, no placeholder UI.", "High", "Preview + Code"],
  ["Review bundle", "Diff, tests, screenshots, and approvals in one handoff.", "Medium", "Git + Tests"],
  ["Image direction", "Reference capture, variants, and export-ready assets.", "High", "Images"],
  ["Autonomy guard", "Scoped writes, permission gates, and recovery rules.", "Medium", "Policy"],
];

const IMAGE_VARIANTS = [
  ["Command center", "dark desktop", "approved"],
  ["Preview QA", "checkout test", "review"],
  ["Image studio", "variant board", "draft"],
  ["Builder graph", "flow health", "approved"],
];

const FLUXIO_DATABASES = [
  ["postgres", "Neon Postgres", "Product data", "Connected", "cyan"],
  ["sqlite", "Local SQLite", "Runs and memory", "Ready", "green"],
  ["vector", "Vector Memory", "Context search", "Indexing", "violet"],
  ["blob", "Artifact Store", "Screenshots and exports", "Synced", "amber"],
];

function fluxioAction(handler, fallback, payload) {
  if (typeof handler === "function") {
    return handler(fallback, payload);
  }
  return undefined;
}

function MetricTile({ label, value, detail, tone = "neutral" }) {
  return (
    <article className={`fluxos-metric tone-${tone}`}>
      <span>{label}</span>
      <strong>{value}</strong>
      <p>{detail}</p>
    </article>
  );
}

function fluxioAppUpdateMeta(status, checking = false) {
  const normalized = String(status || "").toLowerCase();
  if (checking || normalized === "checking" || normalized === "registering") {
    return {
      tone: "warn",
      label: "Checking",
      action: "Checking...",
      Icon: RefreshCw,
    };
  }
  if (normalized === "unsupported") {
    return {
      tone: "neutral",
      label: "Browser only",
      action: "Details",
      Icon: CircleHelp,
    };
  }
  if (normalized === "updated") {
    return {
      tone: "good",
      label: "Update ready",
      action: "Apply",
      Icon: RefreshCw,
    };
  }
  if (normalized === "ready") {
    return {
      tone: "good",
      label: "Current",
      action: "Check",
      Icon: CheckCircle2,
    };
  }
  if (normalized === "failed") {
    return {
      tone: "bad",
      label: "Update failed",
      action: "Retry",
      Icon: CircleHelp,
    };
  }
  return {
    tone: "neutral",
    label: "Web update",
    action: "Check",
    Icon: CircleDashed,
  };
}

function fluxioAppUpdateDetail(status, checking = false, detail = "") {
  const normalized = String(status || "").toLowerCase();
  const rawDetail = String(detail || "").trim();
  const detailLooksTransient = /\b(checking|registering)\b/i.test(rawDetail);
  if (checking || normalized === "checking" || normalized === "registering") {
    return rawDetail || "Checking Fluxio app shell update status.";
  }
  if (normalized === "unsupported") {
    return rawDetail || "Service worker updates are disabled or unavailable in this environment.";
  }
  if (normalized === "updated") {
    return detailLooksTransient || !rawDetail
      ? "Fluxio app shell update is ready; activate it when prompted."
      : rawDetail;
  }
  if (normalized === "ready") {
    return detailLooksTransient || !rawDetail
      ? "Fluxio app shell is ready for installed use."
      : rawDetail;
  }
  if (normalized === "failed") {
    return rawDetail || "Fluxio app update check failed.";
  }
  return rawDetail || "Fluxio app shell update status has not been checked yet.";
}

function FluxioAppUpdateRail({
  appUpdateChecking = false,
  appUpdateStatus = {},
  onCheckAppUpdate,
  onOpenSettings,
}) {
  const status = String(appUpdateStatus?.status || "unknown");
  const meta = fluxioAppUpdateMeta(status, appUpdateChecking);
  const detail = fluxioAppUpdateDetail(status, appUpdateChecking, appUpdateStatus?.detail);
  const Icon = meta.Icon;
  const runUpdateCheck = () => {
    if (typeof onCheckAppUpdate === "function") {
      onCheckAppUpdate();
      return;
    }
    onOpenSettings?.();
  };
  return (
    <section
      aria-label={`Neyvia app update status: ${meta.label}. ${detail}`}
      aria-live="polite"
      className={`fluxos-app-update tone-${meta.tone}`}
      data-app-update-rail-mode="single-control"
      data-app-update-surface="rail"
      data-app-update-status={status}
      data-rail-tooltip={`App update: ${meta.label}`}
    >
      <div data-app-update-summary="rail">
        <span>
          <Icon aria-hidden="true" size={15} strokeWidth={1.9} />
          App update
        </span>
        <strong>{meta.label}</strong>
        <small>{detail}</small>
      </div>
      <button
        aria-label={`${meta.action} Neyvia app update`}
        data-app-update-action="check"
        data-rail-tooltip={`${meta.action} app update`}
        disabled={appUpdateChecking}
        onClick={runUpdateCheck}
        title={detail}
        type="button"
      >
        <RefreshCw aria-hidden="true" size={13} strokeWidth={1.9} />
        <span>{meta.action}</span>
      </button>
    </section>
  );
}

function agentReplayTimeLabel(value) {
  const raw = String(value || "").trim();
  if (!raw) return "";
  const parsed = new Date(raw);
  if (!Number.isNaN(parsed.getTime()) && /\d{4}-\d{2}-\d{2}|\d{2}:\d{2}/.test(raw)) {
    return parsed.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }
  return raw.length <= 16 ? raw : "";
}

function classifyAgentReplayKind(message) {
  const text = [message?.label, message?.roleLabel, message?.title, message?.detail]
    .map(value => String(value || "").toLowerCase())
    .join(" ");
  if (/(^|\s)(\$|command|terminal|shell|npm |pnpm |git |pytest|python -m|node )/.test(text)) return "command";
  if (/\b(file|diff|edit|patch|mutation|code change|changed files?)\b/.test(text)) return "files";
  if (/\b(screenshot|preview|artifact|image|capture)\b/.test(text)) return "preview";
  if (/\b(plan|planner|step|verifier|verification)\b/.test(text)) return "plan";
  if (isAgentDialogueTurn(message)) return "message";
  return "activity";
}

function agentReplayArtifactImage(artifact) {
  const candidate = String(
    (artifact && typeof artifact === "object"
      ? artifact.url || artifact.previewUrl || artifact.href || artifact.path
      : artifact) || "",
  ).trim();
  if (!/\.(png|jpe?g|gif|webp)(\?|$)/i.test(candidate)) return "";
  if (/^(https?:|data:|blob:|\/)/i.test(candidate)) return candidate;
  return "";
}

function buildAgentReplayEntries({ messages, moments, runtimeCompartment }) {
  const entries = [];
  const push = entry => {
    if (!entry.title && !entry.detail && !entry.image && !asList(entry.files).length) return;
    entries.push({ id: `replay-${entries.length}`, ...entry });
  };
  asList(messages).forEach((message, index) => {
    push({
      kind: classifyAgentReplayKind(message),
      actor: ["user", "operator"].includes(String(message?.role || "").toLowerCase()) ? "you" : "runtime",
      time: agentReplayTimeLabel(
        message?.createdAt || message?.created_at || message?.at || message?.time || message?.meta,
      ),
      title: agentMessageDisplayTitle(message),
      detail: agentMessageDisplayDetail(message) || String(message?.detail || message?.content || "").trim(),
      sourceKey: stableAgentMessageKey(message, `replay-message-${index}`),
    });
  });
  asList(moments).forEach(moment => {
    push({
      kind: classifyAgentReplayKind(moment),
      actor: "runtime",
      time: agentReplayTimeLabel(moment?.createdAt || moment?.at || moment?.time || moment?.meta),
      title: agentMessageDisplayTitle(moment),
      detail: agentMessageDisplayDetail(moment) || String(moment?.detail || "").trim(),
    });
  });
  const receipt = normalizeReferenceTurnReceipt(runtimeCompartment?.turnReceipt, {
    runtime: runtimeCompartment?.runtime,
    route: runtimeCompartment?.route,
    changedFiles: runtimeCompartment?.filesChanged,
    proofArtifacts: runtimeCompartment?.proofArtifacts || runtimeCompartment?.artifacts,
    toolTimeline: runtimeCompartment?.toolTimeline || runtimeCompartment?.recentActivity,
  });
  if (String(receipt.command || "").trim() && receipt.command !== "Not reported") {
    push({
      kind: "command",
      actor: "runtime",
      time: "",
      title: "Executed command",
      detail: String(receipt.command).slice(0, 320),
    });
  }
  asList(receipt.toolTimeline).slice(-8).forEach(item => {
    const record = item && typeof item === "object" ? item : { detail: item };
    push({
      kind: "command",
      actor: "runtime",
      time: agentReplayTimeLabel(record.at || record.time || record.timestamp),
      title: String(record.title || record.tool || record.label || "Runtime activity"),
      detail: String(record.detail || record.message || record.summary || "").slice(0, 320),
    });
  });
  const changedFiles = asList(receipt.changedFiles);
  if (changedFiles.length) {
    push({
      kind: "files",
      actor: "runtime",
      time: "",
      title: `${changedFiles.length} file${changedFiles.length === 1 ? "" : "s"} changed`,
      detail: "",
      files: changedFiles.slice(0, 12),
    });
  }
  asList(receipt.proofArtifacts).slice(0, 8).forEach((artifact, index) => {
    push({
      kind: "preview",
      actor: "runtime",
      time: "",
      title: proofArtifactLabel(artifact, index),
      detail: "",
      image: agentReplayArtifactImage(artifact),
    });
  });
  return entries;
}

const AGENT_REPLAY_KIND_ICONS = {
  message: Bot,
  command: SquareTerminal,
  files: Code2,
  preview: Monitor,
  plan: CircleDashed,
  activity: History,
};

function FluxioAgentReplay({ entries = [], missionId = "", missionStatus = "", progressLabel = "", onSelectMessage }) {
  const trackRef = useRef(null);
  const [activeIndex, setActiveIndex] = useState(0);
  const [newSinceLastVisit, setNewSinceLastVisit] = useState(0);
  const total = entries.length;
  useEffect(() => {
    if (typeof window === "undefined" || !missionId || total === 0) return;
    const storageKey = `fluxio.agent_replay.seen.${missionId}`;
    const stored = Number(window.localStorage?.getItem(storageKey) || 0);
    if (Number.isFinite(stored) && stored > 0 && total > stored) {
      setNewSinceLastVisit(total - stored);
    }
    window.localStorage?.setItem(storageKey, String(total));
  }, [missionId, total]);
  const handleTrackScroll = useCallback(() => {
    const track = trackRef.current;
    if (!track) return;
    const rows = track.querySelectorAll("[data-replay-row]");
    if (!rows.length) return;
    const focusLine = track.getBoundingClientRect().top + track.clientHeight * 0.34;
    let nextIndex = 0;
    rows.forEach((row, index) => {
      if (row.getBoundingClientRect().top <= focusLine) nextIndex = index;
    });
    setActiveIndex(current => (current === nextIndex ? current : nextIndex));
  }, []);
  if (total === 0) return null;
  const boundedActiveIndex = Math.min(activeIndex, total - 1);
  const scrubberPercent = total > 1 ? Math.round((boundedActiveIndex / (total - 1)) * 100) : 100;
  const activeEntry = entries[boundedActiveIndex] || {};
  const kindCounts = entries.reduce((acc, entry) => {
    acc[entry.kind] = (acc[entry.kind] || 0) + 1;
    return acc;
  }, {});
  const summaryChips = [
    missionStatus ? `Status ${missionStatus}` : "",
    progressLabel || "",
    kindCounts.message ? `${kindCounts.message} runtime message${kindCounts.message === 1 ? "" : "s"}` : "",
    kindCounts.command ? `${kindCounts.command} command${kindCounts.command === 1 ? "" : "s"}` : "",
    kindCounts.files ? `${kindCounts.files} code change${kindCounts.files === 1 ? "" : "s"}` : "",
    kindCounts.preview ? `${kindCounts.preview} preview${kindCounts.preview === 1 ? "" : "s"}` : "",
  ].filter(Boolean);
  return (
    <details
      className="fluxos-agent-advanced-drawer fluxos-agent-replay"
      data-agent-replay="true"
      data-agent-replay-count={total}
      open
    >
      <summary>
        <span data-agent-replay-title="true">Agent replay</span>
        <strong>
          {total} moment{total === 1 ? "" : "s"}
          {newSinceLastVisit > 0 ? ` · ${newSinceLastVisit} new since your last visit` : ""}
        </strong>
      </summary>
      <div className="fluxos-agent-replay-head">
        <div className="fluxos-agent-replay-chips">
          {summaryChips.map(chip => (
            <span key={`replay-chip-${chip}`}>{chip}</span>
          ))}
        </div>
        <div className="fluxos-agent-replay-scrubber-row">
          <div aria-hidden="true" className="fluxos-agent-replay-scrubber" data-agent-replay-scrubber="true">
            <i style={{ width: `${scrubberPercent}%` }} />
          </div>
          <span data-agent-replay-position="true">
            {boundedActiveIndex + 1} / {total}
            {activeEntry.time ? ` · ${activeEntry.time}` : ""}
          </span>
        </div>
      </div>
      <div className="fluxos-agent-replay-track" onScroll={handleTrackScroll} ref={trackRef}>
        {entries.map((entry, index) => {
          const Icon = AGENT_REPLAY_KIND_ICONS[entry.kind] || History;
          return (
            <article
              className={index === boundedActiveIndex ? "active" : ""}
              data-replay-kind={entry.kind}
              data-replay-row="true"
              key={entry.id}
              onClick={() => {
                if (entry.sourceKey && typeof onSelectMessage === "function") {
                  onSelectMessage(entry.sourceKey);
                }
              }}
            >
              <span className={`fluxos-agent-replay-icon kind-${entry.kind}`}>
                <Icon aria-hidden="true" size={14} strokeWidth={1.9} />
              </span>
              <div>
                <header>
                  <strong>{entry.title || "Agent activity"}</strong>
                  {entry.time ? <em>{entry.time}</em> : null}
                </header>
                {entry.detail ? <p>{entry.detail}</p> : null}
                {asList(entry.files).length > 0 ? (
                  <div className="fluxos-agent-replay-files">
                    {asList(entry.files).map(file => (
                      <code key={`${entry.id}-${file}`}>{String(file)}</code>
                    ))}
                  </div>
                ) : null}
                {entry.image ? (
                  <img alt={entry.title || "Agent preview capture"} loading="lazy" src={entry.image} />
                ) : null}
              </div>
            </article>
          );
        })}
      </div>
    </details>
  );
}

function FluxioRouteQuickControls({
  onRuntimeChange,
  routeControls,
  runtimeStatus,
  runtimeOptions = [],
  selectedRuntime,
  selectedRuntimeLabel,
}) {
  const [openPicker, setOpenPicker] = useState("");
  const selectedRoute = routeControls?.selectedRoute || {};
  const routeOptions = routeControls?.routeOptions || {};
  const roleOptions = asList(routeOptions.roles).length
    ? asList(routeOptions.roles)
    : ["planner", "backend", "frontend", "executor", "verifier"];
  const providerOptions = asList(routeOptions.providers).length
    ? asList(routeOptions.providers)
    : ["openai-codex", "opencode-go", "openrouter", "minimax"];
  const modelOptions = asList(routeOptions.models);
  const effortOptions = asList(routeOptions.efforts).length
    ? asList(routeOptions.efforts)
    : ["default", "low", "medium", "high", "xhigh"];
  const runtimeRows = mergeRuntimePickerOptions(
    asList(runtimeOptions).length
      ? asList(runtimeOptions)
      : [
          { value: selectedRuntime || selectedRoute.runtime || "hermes", label: selectedRuntimeLabel || "Hermes" },
          { value: "opencode-go", label: "OpenCodeGo" },
          { value: "openclaw", label: "OpenClaw" },
        ],
  );
  const runtimeValue = String(selectedRuntime || selectedRoute.runtime || runtimeRows[0]?.value || "hermes");
  const roleValue = String(routeControls?.role || selectedRoute.role || "executor");
  const providerValue = String(selectedRoute.provider || providerOptions[0]?.value || providerOptions[0] || "openai-codex");
  const modelValue = String(selectedRoute.model || selectedRoute.model_id || "");
  const effortValue = String(selectedRoute.effort || "high").toLowerCase();
  const optionValue = option => String(option?.value || option || "");
  const modelLabel = option => String(option?.label || routeModelDisplayLabel(optionValue(option)));
  const effortLabel = option => String(option?.label || titleizeToken(optionValue(option) || "effort"));
  const effortDescriptions = {
    default: "Use the model default",
    low: "Fast, lighter reasoning",
    medium: "Balanced speed and depth",
    high: "Greater reasoning depth",
    xhigh: "Extra-high reasoning depth",
    max: "Maximum reasoning depth",
    ultra: "Maximum reasoning with automatic delegation",
  };
  const runtimeToolRows = asList(runtimeStatus?.capabilities)
    .filter(item => ["file_edit", "shell_commands", "browser_inspection", "browser_proof"].includes(String(item?.key || "")))
    .slice(0, 6);
  const currentModelLabel = modelValue ? routeModelDisplayLabel(modelValue) : "Profile default";
  const currentEffortLabel = effortLabel(effortOptions.find(option => optionValue(option).toLowerCase() === effortValue) || effortValue);

  const togglePicker = picker => {
    setOpenPicker(current => (current === picker ? "" : picker));
  };

  return (
    <div className="fluxos-route-quick-collapse" data-agent-route-quick-collapse="true">
      <div className="fluxos-route-picker">
        <button
          aria-expanded={openPicker === "model" ? "true" : "false"}
          aria-label={`Select model. Current model: ${currentModelLabel}`}
          className="fluxos-route-picker-trigger"
          data-agent-model-picker-trigger="true"
          onClick={() => togglePicker("model")}
          type="button"
        >
          <Bot aria-hidden="true" size={14} strokeWidth={1.9} />
          <span>{currentModelLabel}</span>
          <ChevronDown aria-hidden="true" size={12} strokeWidth={2} />
        </button>
        {openPicker === "model" ? (
          <div className="fluxos-route-picker-popover model" data-agent-model-picker="true" role="menu">
            <header>
              <strong>Model</strong>
              <span>{modelOptions.length} available</span>
            </header>
            <div className="fluxos-route-picker-list">
              <button
                className={!modelValue ? "selected" : ""}
                data-agent-model-option=""
                onClick={() => {
                  routeControls?.onFieldChange?.("model", "");
                  setOpenPicker("");
                }}
                role="menuitem"
                type="button"
              >
                <span><Bot aria-hidden="true" size={15} strokeWidth={1.9} /></span>
                <strong>Profile default</strong>
                {!modelValue ? <Check aria-hidden="true" size={14} strokeWidth={2.2} /> : null}
              </button>
              {modelOptions.map(option => {
                const value = optionValue(option);
                const selected = value === modelValue;
                return (
                  <button
                    className={selected ? "selected" : ""}
                    data-agent-model-option={value}
                    key={`model-${value}`}
                    onClick={() => {
                      if (/^gpt-/i.test(value)) {
                        routeControls?.onFieldChange?.("provider", "openai-codex");
                      }
                      routeControls?.onFieldChange?.("model", value);
                      setOpenPicker("");
                    }}
                    role="menuitem"
                    type="button"
                  >
                    <span><Bot aria-hidden="true" size={15} strokeWidth={1.9} /></span>
                    <strong>{modelLabel(option)}</strong>
                    {selected ? <Check aria-hidden="true" size={14} strokeWidth={2.2} /> : null}
                  </button>
                );
              })}
            </div>
            <details className="fluxos-route-picker-advanced">
              <summary>Runtime and route</summary>
              <label>
                <span>Runtime</span>
                <select
                  aria-label="Direct runtime selector"
                  data-agent-route-control="runtime"
                  onChange={event => {
                    const nextRuntime = event.target.value;
                    onRuntimeChange?.(nextRuntime);
                    const defaults = MANAGED_CLI_RUNTIME_DEFAULT_ROUTES[nextRuntime];
                    if (defaults) {
                      if (defaults.provider) routeControls?.onFieldChange?.("provider", defaults.provider);
                      if (Object.prototype.hasOwnProperty.call(defaults, "model")) {
                        routeControls?.onFieldChange?.("model", defaults.model);
                      }
                    }
                  }}
                  value={runtimeValue}
                >
                  {runtimeRows.map(option => (
                    <option key={`runtime-${optionValue(option)}`} value={optionValue(option)}>
                      {String(option?.label || runtimeDisplayLabel(optionValue(option)))}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span>Role</span>
                <select
                  aria-label="Direct route role selector"
                  data-agent-route-control="role"
                  onChange={event => routeControls?.onRoleChange?.(event.target.value)}
                  value={roleValue}
                >
                  {roleOptions.map(option => (
                    <option key={`role-${optionValue(option)}`} value={optionValue(option)}>
                      {String(option?.label || titleizeToken(optionValue(option)))}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span>Provider</span>
                <select
                  aria-label="Direct route provider selector"
                  data-agent-route-control="provider"
                  onChange={event => routeControls?.onFieldChange?.("provider", event.target.value)}
                  value={providerValue}
                >
                  {providerOptions.map(option => (
                    <option key={`provider-${optionValue(option)}`} value={optionValue(option)}>
                      {String(option?.label || routeProviderDisplayLabel(optionValue(option)))}
                    </option>
                  ))}
                </select>
              </label>
              <button data-agent-route-apply="true" onClick={() => routeControls?.onSave?.()} type="button">
                Apply route
              </button>
              {runtimeToolRows.length ? (
                <small>{runtimeToolRows.filter(item => item.available).map(item => item.label).join(" · ")}</small>
              ) : null}
            </details>
          </div>
        ) : null}
      </div>

      <div className="fluxos-route-picker">
        <button
          aria-expanded={openPicker === "effort" ? "true" : "false"}
          aria-label={`Select reasoning. Current reasoning: ${currentEffortLabel}`}
          className="fluxos-route-picker-trigger reasoning"
          data-agent-reasoning-picker-trigger="true"
          onClick={() => togglePicker("effort")}
          type="button"
        >
          <Sparkles aria-hidden="true" size={14} strokeWidth={1.9} />
          <span>{currentEffortLabel}</span>
          <ChevronDown aria-hidden="true" size={12} strokeWidth={2} />
        </button>
        {openPicker === "effort" ? (
          <div className="fluxos-route-picker-popover effort" data-agent-reasoning-picker="true" role="menu">
            <header>
              <strong>Reasoning</strong>
              <span>{currentModelLabel}</span>
            </header>
            <div className="fluxos-route-picker-list effort">
              {effortOptions.map(option => {
                const value = optionValue(option).toLowerCase();
                const selected = value === effortValue;
                return (
                  <button
                    className={selected ? "selected" : ""}
                    data-agent-reasoning-option={value}
                    key={`effort-${value}`}
                    onClick={() => {
                      routeControls?.onFieldChange?.("effort", value);
                      setOpenPicker("");
                    }}
                    role="menuitem"
                    type="button"
                  >
                    <span><Sparkles aria-hidden="true" size={15} strokeWidth={1.9} /></span>
                    <span>
                      <strong>{effortLabel(option)}</strong>
                      <small>{effortDescriptions[value] || "Model-supported reasoning"}</small>
                    </span>
                    {selected ? <Check aria-hidden="true" size={14} strokeWidth={2.2} /> : null}
                  </button>
                );
              })}
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}

function isReferenceInternalRuntimeMission(value) {
  const row = value && typeof value === "object" ? value : {};
  const searchable = [
    row.id,
    row.missionId,
    row.mission_id,
    row.name,
    row.title,
    row.objective,
    row.workspaceName,
    row.folderLabel,
    row.workspacePath,
    row.rootPath,
    row.workspaceId,
  ]
    .map(item => String(item || "").toLowerCase())
    .join(" ");
  return Boolean(
    searchable.includes("ui_bridge_verifier_runtime") ||
      searchable.includes("fluxio completion verifier run tiny foreground") ||
      searchable.includes("fluxio completion verifier run"),
  );
}


function FluxioComposer({
  activeCommentTarget,
  draft,
  onAttach,
  onChangeDraft,
  onDictation,
  onSend,
  onSubmit,
  onRequestAction,
  placeholder = "Ask Fluxio to plan, edit, test, or review this project...",
  routeControls = [],
  inlineRouteControls = [],
  inlineRouteMenus = [],
  routeQuickControls = null,
  hiddenPlusActionIds = [],
  conversationStorageLabel = "Auto",
  agentTurnModeLabel = "Standard",
  folderLabel = "Choose folder",
  folderPath = "",
  folderOptions = [],
  streaming = false,
}) {
  const currentDraft = String(draft || "");
  const [plusOpen, setPlusOpen] = useState(false);
  const [folderOpen, setFolderOpen] = useState(false);
  const [openInlineRouteMenu, setOpenInlineRouteMenu] = useState("");
  const hiddenPlusActionSet = new Set(asList(hiddenPlusActionIds));
  const inlineRouteLabels = new Set(asList(inlineRouteControls).map(item => String((Array.isArray(item) ? item[0] : item?.label) || "").toLowerCase()));
  const compactCurrentFolderLabel = compactFolderLabel(folderLabel || referencePathLeaf(folderPath) || "Choose folder");
  const visibleFolderOptions = normalizeReferenceFolderList(folderOptions).slice(0, 3);
  const submit = () => {
    if (typeof onSubmit === "function") {
      onSubmit();
      return;
    }
    if (typeof onSend === "function") {
      onSend();
      return;
    }
    fluxioAction(onRequestAction, "composer:send");
  };
  const runPlusAction = (actionId, payload) => {
    setPlusOpen(false);
    if (actionId === "composer:attach") {
      onAttach?.("file");
      return;
    }
    if (actionId === "composer:attach:folder") {
      onAttach?.("folder");
      return;
    }
    fluxioAction(onRequestAction, actionId, payload);
  };
  const plusRouteActions = asList(routeControls)
    .map(item => Array.isArray(item) ? item : [item?.label, item?.value])
    .filter(([label]) => label)
    .filter(([label]) => !inlineRouteLabels.has(String(label).toLowerCase()))
    .map(([label, value]) => [
      `config:${String(label).toLowerCase()}`,
      String(label),
      String(value || "Not set"),
      true,
    ]);
  const plusActions = [
    ...plusRouteActions,
    ["composer:attach", "Attach file", "Choose real local files where the browser allows it"],
    ["composer:attach:folder", "Attach folder", "Choose a local folder where directory upload is supported"],
    ["composer:plus:thinking", "Thinking level", "Low, medium, high, or unsupported truth from the route"],
    ["composer:plus:model", "Model selection", "Provider and model route"],
    ["composer:plus:subagent", "Add sub-agent", "Open lane support truth before launching another agent"],
    ["composer:plus:start-from-files", "Start mission from files", "Seed the mission launcher from attached files"],
    ["composer:plus:recent-context", "Recent context", "Open recent mission and conversation context"],
    ["composer:plus:preview", "Preview", "Open a web preview, built executable, or running app window"],
    ["composer:plus:browser", "Preview tools", "Inspect browser or desktop previews, interact, and capture proof"],
    ["composer:plus:app", "Use app", "Connect a tool or workspace"],
    ["composer:plus:skill", "Use skill", "Attach a workflow"],
    ["composer:plus:runtime", "Runtime", "Hermes, OpenClaw, Codex, or app-native thread"],
    ["composer:plus:terminal", "Terminal", "Attach command output"],
    ["composer:plus:approval", "Approval", "Review permission request"],
    ["composer:plus:details", "Run details", "Review proof and activity"],
    ["composer:plus:tour", "Feature tour", "Open quick walkthrough"],
  ].filter(([actionId]) => !hiddenPlusActionSet.has(actionId));

  return (
    <section
      aria-label="Fluxio command composer"
      className="fluxos-composer"
      data-neyvia-composing={streaming ? "true" : undefined}
      data-streaming={streaming ? "true" : "false"}
    >      {activeCommentTarget?.id ? (
        <div className="reference-comment-target" data-executable-comment-target="true">
          <span>{activeCommentTarget.kind || "Comment target"}</span>
          <strong>{activeCommentTarget.title || activeCommentTarget.id}</strong>
          <div className="reference-comment-target-actions">
            <button onClick={() => fluxioAction(onRequestAction, "run:comment-edit")} type="button">
              Run with edits
            </button>
            <button className="primary" onClick={() => fluxioAction(onRequestAction, "run:comment-execute")} type="button">
              Run comment
            </button>
            <button aria-label="Clear comment target" onClick={() => fluxioAction(onRequestAction, "run:clear-comment-target")} type="button">
              x
            </button>
          </div>
        </div>
      ) : null}
      <textarea
        aria-label="Command Fluxio"
        data-agent-composer-draft="true"
        onChange={event => onChangeDraft?.(event.target.value)}
        placeholder={placeholder}
        value={currentDraft}
      />
      <div className="fluxos-composer-bar">
        <div className="fluxos-composer-actions">
          <div className="fluxos-composer-left-actions">
            <button
              aria-expanded={plusOpen ? "true" : "false"}
              aria-label="Add context or action"
              className="fluxos-composer-plus-trigger"
              data-composer-plus-button="true"
              onClick={() => setPlusOpen(current => !current)}
              title="Add context or action"
              type="button"
            >
              <Plus size={16} strokeWidth={2} />
            </button>
            {plusOpen ? (
              <div className="fluxos-composer-plus-menu" data-composer-plus-menu="true" role="menu">
                {plusActions.map(([actionId, label, detail, routeControl, payload]) => (
                  <button
                    data-composer-plus-action={actionId}
                    data-agent-start-route-control={routeControl ? String(label).toLowerCase() : undefined}
                    key={actionId}
                    onClick={() => runPlusAction(actionId, payload)}
                    role="menuitem"
                    type="button"
                  >
                    <span className="fluxos-composer-plus-icon" aria-hidden="true">
                      <NeyviaToolIcon size={15} toolId={composerActionToolId(actionId)} />
                    </span>
                    <span className="fluxos-composer-plus-copy">
                      <strong>{label}</strong>
                      <span>{detail}</span>
                    </span>
                  </button>
                ))}
              </div>
            ) : null}
            <div className="fluxos-composer-folder-picker" data-composer-folder-picker="true">
              <button
                aria-expanded={folderOpen ? "true" : "false"}
                aria-label={`Mission folder: ${folderLabel || "Choose folder"}`}
                className="fluxos-composer-folder-trigger"
                data-composer-folder-trigger="true"
                onClick={() => setFolderOpen(current => !current)}
                title={folderPath || folderLabel || "Choose mission folder"}
                type="button"
              >
                <FolderOpen aria-hidden="true" size={15} strokeWidth={1.9} />
                <span>{compactCurrentFolderLabel}</span>
                <ChevronDown aria-hidden="true" size={13} strokeWidth={2} />
              </button>
              {folderOpen ? (
                <div className="fluxos-composer-folder-menu" data-composer-folder-menu="true" role="menu">
                  {visibleFolderOptions.map(option => (
                    <button
                      data-composer-folder-option="true"
                      data-workspace-id={option.workspaceId || undefined}
                      key={option.key}
                      onClick={() => {
                        setFolderOpen(false);
                        fluxioAction(onRequestAction, "workspace:select-folder", {
                          workspaceId: option.workspaceId,
                          folderPath: option.path,
                          folderLabel: option.displayLabel || option.label,
                          sourceSurface: "composer",
                        });
                      }}
                      role="menuitem"
                      title={option.path || option.label}
                      type="button"
                    >
                      <strong>{compactFolderLabel(option.displayLabel || option.label)}</strong>
                      <span>{option.path || "Workspace folder"}</span>
                    </button>
                  ))}
                  <button
                    data-composer-folder-add="true"
                    onClick={() => {
                      setFolderOpen(false);
                      fluxioAction(onRequestAction, "browser:browse-folder", { sourceSurface: "composer-folder" });
                    }}
                    role="menuitem"
                    type="button"
                  >
                    <strong>Add folder</strong>
                    <span>Browse local or NAS folders</span>
                  </button>
                </div>
              ) : null}
            </div>
          </div>
          <div className="fluxos-composer-right-actions">
            <button aria-label="Start dictation" onClick={onDictation} title="Start dictation" type="button">
              <Mic size={16} strokeWidth={1.9} />
            </button>
            {asList(inlineRouteMenus).map(control => {
              const normalizedLabel = String(control?.label || control?.key || "").toLowerCase();
              const controlOptions = asList(control?.options);
              if (!control?.key || !normalizedLabel) return null;
              const menuOpen = openInlineRouteMenu === control.key;
              return (
                <div
                  className="fluxos-composer-inline-menu-control"
                  data-agent-inline-route-menu={control.key}
                  key={`inline-route-menu-${control.key}`}
                >
                  <button
                    aria-expanded={menuOpen ? "true" : "false"}
                    aria-haspopup="menu"
                    aria-label={`Select ${control.label}`}
                    className="fluxos-composer-inline-route-control"
                    data-agent-inline-route-menu={normalizedLabel}
                    onClick={() => setOpenInlineRouteMenu(current => current === control.key ? "" : control.key)}
                    type="button"
                  >
                    {control.key === "model" ? (
                      <NeyviaRouteIdentityIcon
                        label={control.value || "Model"}
                        size="compact"
                        value={control.selectedValue || control.value}
                      />
                    ) : null}
                    <span>{control.label}</span>
                    <strong>{control.value || "Default"}</strong>
                    <ChevronDown aria-hidden="true" size={12} strokeWidth={2} />
                  </button>
                  {menuOpen ? (
                    <div
                      aria-label={`${control.label} options`}
                      className="fluxos-composer-inline-menu"
                      role="menu"
                    >
                      {controlOptions.map(option => {
                        const optionValue = String(option?.value ?? option ?? "");
                        const optionLabel = String(option?.label ?? optionValue);
                        const selected = optionValue === String(control.selectedValue ?? "");
                        return (
                          <button
                            aria-checked={selected ? "true" : "false"}
                            className={selected ? "selected" : ""}
                            key={`${control.key}-${optionValue || "default"}`}
                            onClick={() => {
                              setOpenInlineRouteMenu("");
                              control.onSelect?.(optionValue);
                            }}
                            role="menuitemradio"
                            type="button"
                          >
                            <span className="fluxos-composer-inline-option-label">
                              {control.key === "model" ? (
                                <NeyviaRouteIdentityIcon
                                  label={optionLabel}
                                  size="compact"
                                  value={optionValue}
                                />
                              ) : null}
                              <span>{optionLabel}</span>
                            </span>
                            {selected ? <Check aria-hidden="true" size={13} strokeWidth={2.2} /> : null}
                          </button>
                        );
                      })}
                    </div>
                  ) : null}
                </div>
              );
            })}
            {routeQuickControls}
            {asList(inlineRouteControls).map(item => {
              const [label, value] = Array.isArray(item) ? item : [item?.label, item?.value];
              const normalizedLabel = String(label || "").toLowerCase();
              if (!normalizedLabel) return null;
              return (
                <button
                  aria-label={`Select ${label}`}
                  className="fluxos-composer-inline-route-control"
                  data-agent-inline-route-control={normalizedLabel}
                  key={`inline-route-${normalizedLabel}`}
                  onClick={() => fluxioAction(onRequestAction, `config:${normalizedLabel}`)}
                  type="button"
                >
                  <span>{label}</span>
                  <strong>{value}</strong>
                </button>
              );
            })}
            <button
              aria-label="Select agent turn mode"
              className="fluxos-composer-inline-route-control"
              data-agent-turn-mode-control="true"
              onClick={() => fluxioAction(onRequestAction, "agent:toggle-turn-mode")}
              title="Cycle the agent mode: Standard, Plan (plan before edits), Fast (low effort, short budget), or 1M context (deep run)"
              type="button"
            >
              <span>Mode</span>
              <strong>{agentTurnModeLabel}</strong>
            </button>
            <button
              aria-label="Select conversation storage"
              className="fluxos-composer-inline-route-control"
              data-conversation-storage-control="true"
              onClick={() => fluxioAction(onRequestAction, "conversation:toggle-storage")}
              title="Switch conversation storage between automatic, NAS shared, and local only"
              type="button"
            >
              <span>Storage</span>
              <strong>{conversationStorageLabel}</strong>
            </button>
            <button
              aria-label="Run composer draft"
              className="primary"
              data-agent-composer-submit="true"
              onClick={submit}
              title="Run composer draft"
              type="button"
            >
              <ArrowUp aria-hidden="true" data-agent-composer-submit-icon="true" size={17} strokeWidth={2.1} />
              <span>Run</span>
            </button>
          </div>
        </div>
      </div>
      <div className="fluxos-composer-status" aria-label="Composer readiness">
        <span>
          <i />
          {streaming ? (
            <>
              <NeyviaToolCallChip phase="composing" title="Writing" toolId="compose" />
              {" "}
              Agent composing
            </>
          ) : (
            "Agent online"
          )}
        </span>
        <span>{streaming ? "Streaming reply…" : "Ready with workspace context"}</span>
        <button onClick={() => fluxioAction(onRequestAction, "composer:workspace")} type="button">Workspace: current</button>
      </div>
    </section>
  );
}

function normalizeReferenceTurnReceipt(value, fallback = {}) {
  const receipt = value && typeof value === "object" && !Array.isArray(value) ? value : {};
  const route = receipt.route && typeof receipt.route === "object" ? receipt.route : fallback.route || {};
  const command = receipt.command || fallback.command || "Not reported";
  const assistantMessage = normalizeReferenceReceiptAssistantMessage(
    [
      receipt.assistantMessage,
      receipt.modelMessage,
      receipt.openRuntimeMessage,
      receipt.agentMessage,
      receipt.finalMessage,
      fallback.assistantMessage,
      fallback.modelMessage,
      fallback.openRuntimeMessage,
      fallback.agentMessage,
      fallback.finalMessage,
    ],
    command,
  );
  return {
    schema: receipt.schema || "fluxio.turn_receipt.v1",
    command,
    runtime: receipt.runtime || fallback.runtime || "Not reported",
    provider: receipt.provider || route.provider || fallback.provider || "Not reported",
    model: receipt.model || route.model_id || route.model || fallback.model || "Not reported",
    effort: receipt.effort || route.effort || fallback.effort || "Not reported",
    status: receipt.status || fallback.status || "recorded",
    durationMs: receipt.durationMs ?? fallback.durationMs ?? "",
    sourceType: receipt.sourceType || fallback.sourceType || "",
    sourceMessageId: receipt.sourceMessageId || fallback.sourceMessageId || "",
    sourceZone: receipt.sourceZone || fallback.sourceZone || "",
    changedFiles: [
      ...asList(receipt.changedFiles),
      ...asList(receipt.filesChanged),
      ...asList(fallback.changedFiles),
      ...asList(fallback.filesChanged),
    ].map(item => String(item || "").trim()).filter(Boolean),
    proofArtifacts: normalizeTurnProofArtifacts(receipt.proofArtifacts, fallback.proofArtifacts),
    toolTimeline: asList(receipt.toolTimeline || fallback.toolTimeline),
    assistantMessage,
    finalMessage: assistantMessage,
    modelMessageSource: receipt.modelMessageSource || fallback.modelMessageSource || "",
    modelMessageSourceLabel: receipt.modelMessageSourceLabel || fallback.modelMessageSourceLabel || "",
    modelMessageSourceTitle: receipt.modelMessageSourceTitle || fallback.modelMessageSourceTitle || "",
    modelMessageSourceId: receipt.modelMessageSourceId || fallback.modelMessageSourceId || "",
    transcriptSessionId: receipt.transcriptSessionId || fallback.transcriptSessionId || "",
    runSummary: receipt.runSummary || fallback.runSummary || "",
  };
}

function normalizeTurnProofArtifacts(value, fallback = []) {
  const seen = new Set();
  return [...asList(value), ...asList(fallback)]
    .map(item => {
      if (!item) return null;
      if (typeof item === "string") {
        const text = item.trim();
        if (!text) return null;
        const isUrl = /^(?:https?:\/\/|\/api\/)/i.test(text);
        return {
          kind: "artifact",
          label: text,
          path: isUrl ? "" : text,
          previewUrl: isUrl ? text : "",
          status: "recorded",
        };
      }
      if (typeof item !== "object") return null;
      const previewUrl = String(
        item.previewUrl ||
          item.preview_url ||
          item.url ||
          item.artifactUrl ||
          item.href ||
          "",
      ).trim();
      const path = String(
        item.path ||
          item.file ||
          item.filePath ||
          item.relativePath ||
          item.name ||
          "",
      ).trim();
      const kind = String(item.kind || item.type || "artifact").trim() || "artifact";
      const label = String(item.label || item.title || path || previewUrl || kind).trim();
      const status = String(item.status || item.state || "").trim();
      if (!path && !previewUrl && !label) return null;
      return {
        ...item,
        kind,
        label,
        path,
        previewUrl,
        status,
      };
    })
    .filter(Boolean)
    .filter(artifact => {
      const key = [artifact.previewUrl || "", artifact.path || "", artifact.kind || ""].join("|");
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
}

function proofArtifactHref(artifact) {
  if (!artifact || typeof artifact !== "object") return "";
  return String(
    artifact.previewUrl ||
      artifact.preview_url ||
      artifact.url ||
      artifact.artifactUrl ||
      artifact.href ||
      "",
  ).trim();
}

function proofArtifactLabel(artifact, index = 0) {
  if (!artifact || typeof artifact !== "object") return `artifact ${index + 1}`;
  return String(
    artifact.label ||
      artifact.title ||
      artifact.path ||
      artifact.file ||
      artifact.previewUrl ||
      artifact.url ||
      artifact.kind ||
      `artifact ${index + 1}`,
  ).trim();
}

function normalizeReferenceReceiptAssistantMessage(value, command = "") {
  const candidates = Array.isArray(value) ? value : [value];
  for (const candidate of candidates) {
    const normalized = normalizeReferenceReceiptAssistantCandidate(candidate, command);
    if (normalized) return normalized;
  }
  return "";
}

function normalizeReferenceReceiptAssistantCandidate(value, command = "") {
  const text = String(value || "")
    .replace(/\r\n/g, "\n")
    .replace(/[ \t]+\n/g, "\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
  if (!text) return "";
  const collapsedText = text.replace(/\s+/g, " ").trim();
  const commandText = String(command || "").replace(/\s+/g, " ").trim();
  if (commandText && collapsedText === commandText) return "";
  if (/^(command|feedback|response|reply)\s*:?\s+(\/volume\d+\/|[A-Z]:\\|wsl\s+|python\s+-m\s+|node\s+|npm\s+|pnpm\s+|yarn\s+|hermes\s+|opencode\s+|openclaw\s+|codex\s+)/i.test(collapsedText)) {
    return "";
  }
  if (/^(\/volume\d+\/|[A-Z]:\\|wsl\s+|python\s+-m\s+|node\s+|npm\s+|pnpm\s+|yarn\s+|hermes\s+|opencode\s+|openclaw\s+|codex\s+)/i.test(collapsedText)) {
    return "";
  }
  if (/\b(mission one-shot|execute model mission|--objective|--mission-id|--provider|--model)\b/i.test(collapsedText)) {
    return "";
  }
  if (/\b(delegated runtime lane launched|delegated lane launched|file mutation completed|workspace search completed|approval required before|waiting for operator approval|lane action routed)\b/i.test(collapsedText)) {
    return "";
  }
  const assistantMessage = finalAssistantMessageFromRuntimeOutput(text);
  if (assistantMessage) return assistantMessage;
  return text;
}

function FluxioTurnReceiptStrip({ receipt, runtimeCompartment, collapsed = false, onRequestAction }) {
  const normalized = normalizeReferenceTurnReceipt(receipt || runtimeCompartment?.turnReceipt, {
    runtime: runtimeCompartment?.runtime,
    route: runtimeCompartment?.route,
    changedFiles: runtimeCompartment?.filesChanged,
    proofArtifacts: runtimeCompartment?.proofArtifacts || runtimeCompartment?.artifacts,
    toolTimeline: runtimeCompartment?.toolTimeline || runtimeCompartment?.recentActivity,
    status: runtimeCompartment?.state,
    durationMs: runtimeCompartment?.lastRoundtripMs,
  });
  const changedFiles = asList(normalized.changedFiles)
    .map((file, index) => {
      if (typeof file === "string") return file.trim();
      if (!file || typeof file !== "object") return "";
      return String(
        file.path ||
          file.file ||
          file.label ||
          file.name ||
          `file ${index + 1}`,
      ).trim();
    })
    .filter(Boolean);
  const changeSummary = summarizeFileChanges(asList(normalized.changedFiles));
  const previewRecommendation = recommendPreview(asList(normalized.changedFiles));
  const proofArtifacts = asList(normalized.proofArtifacts);
  const timeline = asList(normalized.toolTimeline);
  const hasSignal =
    normalized.command ||
    changedFiles.length ||
    proofArtifacts.length ||
    timeline.length ||
    normalized.runtime ||
    normalized.assistantMessage;
  if (!hasSignal) return null;
  const duration = Number(normalized.durationMs);
  const hasDuration = Number.isFinite(duration) && duration > 0;
  const durationLabel = hasDuration ? `${Math.round(duration)}ms` : "Duration not captured";
  const providerLabel = turnReceiptProviderLabel(normalized.provider);
  const modelLabel = turnReceiptModelLabel(normalized.model);
  const effortLabel = titleizeToken(normalized.effort) || "Not captured";
  const modelSourceParts = [
    normalized.modelMessageSourceLabel,
    normalized.modelMessageSourceTitle,
    normalized.transcriptSessionId ? `session ${normalized.transcriptSessionId}` : "",
  ].filter(Boolean);
  const durationSummaryLabel = hasDuration
    ? duration >= 1000
      ? `${(duration / 1000).toFixed(duration >= 10000 ? 0 : 1)}s`
      : durationLabel
    : "";
  const receiptSummary = [
    titleizeToken(normalized.status || "recorded"),
    durationSummaryLabel,
  ].filter(Boolean).join(" · ");
  const receiptBody = (
    <>
      <div className="fluxos-turn-receipt-grid" data-agent-turn-receipt-route-row="true" aria-label="Compact run receipt">
        <strong>{titleizeToken(normalized.status || "recorded")}</strong>
        <span>Runtime: {titleizeToken(normalized.runtime)}</span>
        <span data-agent-turn-provider-label={providerLabel}>Provider: {providerLabel}</span>
        <span data-agent-turn-model-label={modelLabel}>Model: {modelLabel}</span>
        <span data-agent-turn-effort-label={effortLabel}>Reasoning: {effortLabel}</span>
        <span data-agent-turn-duration-label={durationLabel}>
          {hasDuration ? `Duration: ${durationLabel}` : durationLabel}
        </span>
      </div>
      {normalized.sourceType === "comment" ? (
        <p>Executed comment from {normalized.sourceZone || "selected row"} {normalized.sourceMessageId || ""}.</p>
      ) : null}
      <div className="fluxos-modified-files-strip">
        <div className="neyvia-change-summary" data-counted={changeSummary.added !== null || changeSummary.removed !== null ? "true" : "false"} data-partial={changeSummary.partial ? "true" : "false"}>
          <strong>{changeSummary.label}</strong>
          {changeSummary.added !== null || changeSummary.removed !== null ? (
            <>
              <span className="neyvia-change-added">+{changeSummary.added}</span>
              <span className="neyvia-change-removed">−{changeSummary.removed}</span>
            </>
          ) : null}
        </div>
        {changedFiles.length ? (
          <div>
            {changedFiles.slice(0, 4).map((file, index) => (
              <code key={`fluxos-modified-${index}-${file}`}>{file}</code>
            ))}
          </div>
        ) : (
          <span data-agent-turn-file-change-label="No file changes recorded">Ready for proof review.</span>
        )}
        {previewRecommendation.recommended ? (
          <button
            className="neyvia-preview-recommendation"
            data-preview-confidence={previewRecommendation.confidence}
            onClick={() => fluxioAction(onRequestAction, "preview:open", {
              changedFiles,
              reason: previewRecommendation.label,
            })}
            type="button"
          >
            <Eye aria-hidden="true" size={13} />
            <span>Preview</span>
            <small>{previewRecommendation.label}</small>
          </button>
        ) : null}
      </div>
      {proofArtifacts.length ? (
        <div className="fluxos-proof-artifacts-strip" data-agent-proof-artifacts="true">
          <strong>{`Proof artifacts (${proofArtifacts.length})`}</strong>
          <div>
            {proofArtifacts.slice(0, 4).map((artifact, index) => {
              const href = proofArtifactHref(artifact);
              const label = proofArtifactLabel(artifact, index);
              const key = `fluxos-proof-${index}-${href || label}`;
              return href ? (
                <a data-agent-proof-artifact-link="true" href={href} key={key} rel="noreferrer" target="_blank">
                  <span>Open proof</span>
                  <code>{label}</code>
                </a>
              ) : (
                <code key={key}>{label}</code>
              );
            })}
          </div>
        </div>
      ) : null}
      {(normalized.command || changedFiles.length > 4 || proofArtifacts.length > 4 || timeline.length || normalized.runSummary || normalized.assistantMessage) ? (
        <details className="fluxos-message-trace">
          <summary data-agent-turn-trace-label="Run details">Run details</summary>
          <p className="fluxos-turn-command">Command: {normalized.command || "Not reported"}</p>
          <div className={`fluxos-turn-agent-message ${normalized.assistantMessage ? "" : "empty"}`.trim()} data-final-model-message="true">
            <span>Model / OpenRuntime message</span>
            <p>{normalized.assistantMessage || "No model or OpenRuntime message was returned for this run."}</p>
            {modelSourceParts.length ? (
              <small data-model-message-source="true">{modelSourceParts.join(" · ")}</small>
            ) : null}
          </div>
          {changedFiles.length > 4 ? <pre>{changedFiles.join("\n")}</pre> : null}
          {proofArtifacts.length > 4 ? <pre>{proofArtifacts.map((artifact, index) => proofArtifactLabel(artifact, index)).join("\n")}</pre> : null}
          {timeline.length ? <pre>{JSON.stringify(timeline.slice(-12), null, 2)}</pre> : null}
          {normalized.runSummary ? <p>Run summary: {normalized.runSummary}</p> : null}
          {normalized.assistantMessage ? <p>Model / OpenRuntime message: {normalized.assistantMessage}</p> : null}
        </details>
      ) : null}
    </>
  );
  if (collapsed) {
    return (
      <details className="fluxos-turn-receipt-strip compact collapsed" data-turn-receipt="true" data-chat-receipt-collapsed="true" data-modified-files-strip="true">
        <summary>
          <span>Run details</span>
          <strong>{receiptSummary}</strong>
        </summary>
        <div className="fluxos-turn-receipt-body">
          {receiptBody}
        </div>
      </details>
    );
  }
  return (
    <section className="fluxos-turn-receipt-strip compact" data-turn-receipt="true" data-modified-files-strip="true">
      {receiptBody}
    </section>
  );
}

function FluxioEvidenceRail({ onRequestAction, runtimeCompartment, routeControls, selectedModelLabel }) {
  const route = routeControls?.selectedRoute || {};
  const host = runtimeCompartment?.host || "local";
  return (
    <aside className="fluxos-evidence-rail" aria-label="Evidence and approvals">
      <section className="fluxos-approval-card">
        <span>Approval waiting</span>
        <strong>Review bundle before merge</strong>
        <p>2 UI files changed. Preview proof and build output are required before publish confidence can be marked ready.</p>
        <div>
          <button onClick={() => fluxioAction(onRequestAction, "approval:review")} type="button">Review</button>
          <button className="primary" onClick={() => fluxioAction(onRequestAction, "approval:approve")} type="button">Approve</button>
        </div>
      </section>

      <section className="fluxos-rail-panel">
        <div className="fluxos-section-head">
          <span>Context health</span>
          <strong>6 of 7 ready</strong>
        </div>
        {["Project files", "Workflows", "Package scripts", "Image references", "Terminal logs", "Screenshots"].map(item => (
          <div className="fluxos-check-row" key={item}>
            <CircleCheckBig size={15} strokeWidth={1.9} />
            <span>{item}</span>
          </div>
        ))}
      </section>

      <section className="fluxos-rail-panel">
        <div className="fluxos-section-head">
          <span>Route</span>
          <strong>{route.role || "executor"}</strong>
        </div>
        <dl className="fluxos-mini-dl">
          <div><dt>Model</dt><dd>{selectedModelLabel || "GPT route"}</dd></div>
          <div><dt>Host</dt><dd>{host}</dd></div>
          <div><dt>Harness</dt><dd>{route.harness || "Fluxio hybrid"}</dd></div>
        </dl>
      </section>
    </aside>
  );
}

function FluxioAgentSurface(props) {
  const {
    agentLiveThreadProof,
    builderRows,
    conversationMode,
    draft,
    liveDataStatus,
    messages,
    notificationItems = [],
    onAttach,
    onChangeDraft,
    onConnectedAppHandoff,
    onDictation,
    onIdleSubmit,
    onRequestAction,
    onRuntimeChange,
    onSend,
    onSelectFlow,
    onSetSurface,
    runtimeCompartment,
    runtimeOptions = [],
    runtimeStatus,
    routeControls,
    selectedEffortLabel,
    selectedHarnessMeta,
    selectedModelLabel,
    selectedRuntime,
    selectedRuntimeLabel,
    runtimeProofStatus,
    runtimeProofRows = [],
    runtimeProofRunning = "",
    runtimeProofLastChecked = "",
    onRuntimeProofRun,
    onRuntimeProofRefresh,
    onClearNeyviaConversation,
    onLoadEarlierNeyviaConversation,
    selectedNeyviaConversation,
    timelineMoments,
    missionLoop,
    missionWatchdog,
    workbenchState,
    chatRedTeamRoleId = "operator",
    chatSkillPackId = "",
    onChatRoleChange,
    onChatSkillPackChange,
  } = props;
  const isLiveBackend = liveDataStatus?.previewMode === "live";
  const selectedAgentMissionId = String(workbenchState?.missionId || workbenchState?.mission_id || "").trim();
  const agentMissionSwitchRows = useMemo(() => {
    const rows = sortLiveBuilderRows(builderRows)
      .filter(row => !isReferenceInternalRuntimeMission(row))
      .filter(row => String(row?.id || row?.missionId || row?.mission_id || "").trim())
      .sort((left, right) => {
        const leftId = String(left?.id || left?.missionId || left?.mission_id || "").trim();
        const rightId = String(right?.id || right?.missionId || right?.mission_id || "").trim();
        return Number(leftId === selectedAgentMissionId) - Number(rightId === selectedAgentMissionId);
      });
    return rows.slice(0, 8);
  }, [builderRows, selectedAgentMissionId]);
  const [agentClarityMode, setAgentClarityMode] = useState("focus");
  const [localLaneControlReceipt, setLocalLaneControlReceipt] = useState(null);
  const [agentPreviewWindowOpen, setAgentPreviewWindowOpen] = useState(() => {
    if (typeof window === "undefined") return false;
    return window.sessionStorage?.getItem("fluxio.agent.previewWindowOpen") === "true";
  });
  const [agentNotificationPanelOpen, setAgentNotificationPanelOpen] = useState(false);
  useEffect(() => {
    const receiveDomainDraft = event => {
      const prompt = String(event?.detail?.prompt || "").trim();
      if (prompt) onChangeDraft?.(prompt);
    };
    window.addEventListener("neyvia:domain-draft", receiveDomainDraft);
    return () => window.removeEventListener("neyvia:domain-draft", receiveDomainDraft);
  }, [onChangeDraft]);
  const setAgentPreviewWindowOpenPersisted = useCallback(open => {
    const nextOpen = Boolean(open);
    setAgentPreviewWindowOpen(nextOpen);
    if (typeof window !== "undefined") {
      window.sessionStorage?.setItem("fluxio.agent.previewWindowOpen", nextOpen ? "true" : "false");
    }
  }, []);
  const agentPreviewPanelRef = useRef(null);
  const normalizedAgentClarityMode = agentClarityMode === "full" ? "full" : "focus";
  const agentFocusMode = isLiveBackend && normalizedAgentClarityMode === "focus";
  const agentConversationMode = conversationMode === "mission" ? "mission" : "chat";
  const agentChatMode = agentConversationMode === "chat";
  const selectedNeyviaChat =
    selectedNeyviaConversation?.kind === "chat" &&
    selectedNeyviaConversation?.viewMode !== "active"
    ? selectedNeyviaConversation
    : null;
  const setLiveAgentClarityMode = mode => {
    const nextMode = mode === "full" ? "full" : "focus";
    setAgentClarityMode(nextMode);
    if (typeof window !== "undefined") {
      window.localStorage?.setItem("fluxio.agent.clarityMode", nextMode);
    }
  };
  const openAgentNotificationPanel = useCallback(() => {
    setAgentNotificationPanelOpen(true);
    onRequestAction?.("notifications:show-live-stack");
  }, [onRequestAction]);
  const persistedMissionChatMessages = useMemo(() => {
    if (typeof window === "undefined") {
      return [];
    }
    const scopedMissionId = String(
      workbenchState?.missionId ||
        missionLoop?.missionId ||
        missionLoop?.mission_id ||
        "",
    ).trim();
    let transcriptMap = {};
    try {
      transcriptMap = JSON.parse(window.localStorage?.getItem("fluxio.chat.session_transcripts") || "{}");
    } catch {
      transcriptMap = {};
    }
    if (!transcriptMap || typeof transcriptMap !== "object" || Array.isArray(transcriptMap)) {
      return [];
    }
    const exactSessionId = scopedMissionId ? `mission-chat-${scopedMissionId}` : "";
    const directTurns = exactSessionId ? asList(transcriptMap[exactSessionId]) : [];
    return directTurns
      .map((turn, index) => {
        const role = String(turn?.role || "").toLowerCase() === "assistant" ? "assistant" : "user";
        const title = String(turn?.title || turn?.text || turn?.detail || "").trim();
        if (!title) {
          return null;
        }
        return {
          id: turn?.id || `persisted-mission-chat-${index}`,
          missionId: scopedMissionId,
          role,
          label: role === "assistant" ? "Hermes" : "You",
          title,
          detail: turn?.detail && turn.detail !== title ? turn.detail : "",
          meta: turn?.meta || "",
          createdAt: turn?.createdAt || "",
          tone: turn?.tone || "neutral",
          pending: Boolean(turn?.pending),
          conversationTurn: true,
          messageKind: "dialogue",
          source: turn?.source || "",
          chips: asList(turn?.chips).slice(0, 3),
          technicalDetail: turn?.technicalDetail || "",
          turnReceipt: turn?.turnReceipt && typeof turn.turnReceipt === "object" ? turn.turnReceipt : null,
        };
      })
      .filter(Boolean)
      .filter(message => !message.pending && isTrustedLiveDialogueSource(message));
  }, [messages, missionLoop?.missionId, missionLoop?.mission_id, workbenchState?.missionId]);
  const runtimeCompartmentMissionChatMessages = useMemo(() => {
    if (!runtimeCompartment || typeof runtimeCompartment !== "object") {
      return [];
    }
    const scopedMissionId = String(
      workbenchState?.missionId ||
        missionLoop?.missionId ||
        missionLoop?.mission_id ||
        "",
    ).trim();
    const compartmentMissionId = String(
      runtimeCompartment.missionId ||
        runtimeCompartment.mission_id ||
        "",
    ).trim();
    if (scopedMissionId && compartmentMissionId && scopedMissionId !== compartmentMissionId) {
      return [];
    }
    const sessionId = String(runtimeCompartment.sessionId || runtimeCompartment.id || "runtime-compartment").trim();
    const runtimeLabel = runtimeDisplayLabel(runtimeCompartment.runtime || selectedRuntime || "Runtime");
    const rows = asList(runtimeCompartment.messages)
      .map((turn, index) => {
        const rawRole = String(turn?.role || "").trim().toLowerCase();
        const role = rawRole === "assistant" ? "assistant" : rawRole === "operator" ? "operator" : "user";
        const title = String(turn?.title || turn?.text || turn?.message || turn?.content || "").trim();
        const detail = String(turn?.detail || "").trim();
        if (!title && !detail) {
          return null;
        }
        const source = String(turn?.source || "runtime-compartment").trim();
        return {
          id: turn?.id || `${sessionId}-message-${index}`,
          missionId: scopedMissionId || compartmentMissionId,
          role,
          label: role === "assistant" ? `${runtimeLabel} reply` : "operator.message",
          title: title || detail,
          detail: title && detail && detail !== title ? detail : "",
          meta: timestampLabel(turn?.at || turn?.createdAt || runtimeCompartment.updatedAt || ""),
          createdAt: turn?.at || turn?.createdAt || runtimeCompartment.updatedAt || "",
          tone: turn?.tone || "neutral",
          conversationTurn: true,
          messageKind: "dialogue",
          source,
          chips: asList(turn?.chips).slice(0, 3),
          technicalDetail: turn?.technicalDetail || "",
          turnReceipt:
            role === "assistant" && runtimeCompartment.turnReceipt && typeof runtimeCompartment.turnReceipt === "object"
              ? runtimeCompartment.turnReceipt
              : null,
        };
      })
      .filter(Boolean)
      .filter(message => !message.pending && isTrustedLiveDialogueSource(message));
    const receipt = runtimeCompartment.turnReceipt && typeof runtimeCompartment.turnReceipt === "object"
      ? runtimeCompartment.turnReceipt
      : null;
    const hasAssistantRow = rows.some(message => String(message.role || "").toLowerCase() === "assistant");
    if (receipt && !hasAssistantRow && String(receipt.status || "").toLowerCase() === "failed") {
      const errorDetail = asList(runtimeCompartment.errors || runtimeCompartment.blockers || receipt.toolTimeline)
        .map(item => typeof item === "string" ? item : item?.summary || item?.detail || item?.message || "")
        .map(item => String(item || "").trim())
        .find(Boolean);
      rows.push({
        id: `${sessionId}-failed-turn-receipt`,
        missionId: scopedMissionId || compartmentMissionId,
        role: "assistant",
        label: `${runtimeLabel} runtime receipt`,
        title: receipt.command || "Runtime failed before a readable reply",
        detail: errorDetail || "The runtime recorded a failed receipt before returning model output.",
        meta: timestampLabel(receipt.endedAt || runtimeCompartment.updatedAt || ""),
        createdAt: receipt.endedAt || runtimeCompartment.updatedAt || "",
        tone: "bad",
        conversationTurn: true,
        messageKind: "dialogue",
        source: "runtime-compartment",
        chips: [titleizeToken(receipt.status || "failed"), routeProviderDisplayLabel(receipt.provider || runtimeCompartment.route?.provider || "")].filter(Boolean),
        technicalDetail: errorDetail || "",
        turnReceipt: receipt,
      });
    }
    return rows;
  }, [missionLoop?.missionId, missionLoop?.mission_id, runtimeCompartment, selectedRuntime, workbenchState?.missionId]);
  const trustedPersistedMissionChatMessages = hasTrustedRuntimeReply(persistedMissionChatMessages)
    ? persistedMissionChatMessages
    : [];
  const selectedConversationMessages = useMemo(
    () => asList(selectedNeyviaChat?.turns).map((turn, index) => {
      const metadata = asRecord(turn.metadata);
      const role = String(turn.role || "user").toLowerCase();
      const runtimeAuthor = String(metadata.author || metadata.runtime || "").trim();
      return {
        id: turn.turnId || `neyvia-conversation-turn-${index}`,
        role,
        author: runtimeAuthor || (role === "assistant" ? "Neyvia" : "You"),
        label: runtimeAuthor || (role === "assistant" ? "Neyvia" : "You"),
        title: turn.content || turn.detail || "",
        detail: turn.detail && turn.detail !== turn.content ? turn.detail : "",
        meta: timestampLabel(turn.createdAt || ""),
        createdAt: turn.createdAt || "",
        tone: metadata.tone || "neutral",
        pending: false,
        conversationTurn: true,
        messageKind: turn.turnKind || "dialogue",
        source: turn.source || "neyvia-conversation-store",
        runtimeId: metadata.runtime || "",
        technicalDetail: metadata.technicalDetail || "",
        turnReceipt: asRecord(metadata.turnReceipt),
        chips: asList(metadata.chips),
      };
    }).filter(message => message.title || message.detail),
    [selectedNeyviaChat],
  );
  const sourceMessages = selectedNeyviaChat ? selectedConversationMessages : asList(messages);
  const sourceDialogueKeys = new Set(
    sourceMessages
      .filter(isAgentDialogueTurn)
      .map(message =>
        [
          String(message?.role || "").toLowerCase(),
          String(message?.title || message?.detail || "").replace(/\s+/g, " ").trim().toLowerCase(),
        ].join(":"),
      ),
  );
  const uniquePersistedMissionChatMessages = trustedPersistedMissionChatMessages.filter(message => {
    const key = [
      String(message?.role || "").toLowerCase(),
      String(message?.title || message?.detail || "").replace(/\s+/g, " ").trim().toLowerCase(),
    ].join(":");
    return !sourceDialogueKeys.has(key);
  });
  const sourceAndRuntimeMessages = selectedNeyviaChat
    ? sourceMessages
    : runtimeCompartmentMissionChatMessages.length > 0
    ? [...sourceMessages, ...runtimeCompartmentMissionChatMessages]
    : sourceMessages;
  const allMessages = !selectedNeyviaChat && uniquePersistedMissionChatMessages.length > 0
    ? [...sourceAndRuntimeMessages, ...uniquePersistedMissionChatMessages]
    : sourceAndRuntimeMessages;
  const compactMessages = compactAgentMessages(allMessages);
  const visibleMessages = selectedNeyviaChat
    ? compactMessages
    : visibleAgentMessages(compactMessages, 36, 8, {
        requireRuntimeReports: isLiveBackend,
        requireTrustedDialogue: isLiveBackend,
      });
  const hiddenMessageCount = Math.max(0, compactMessages.length - visibleMessages.length);
  const [selectedMessageId, setSelectedMessageId] = useState("");
  const [selectedDiagnosticMessageId, setSelectedDiagnosticMessageId] = useState("");
  const [agentDismissedNotificationIds, setAgentDismissedNotificationIds] = useState(() => new Set());
  const selectionScopeRef = useRef("");
  const manualMessageSelectionRef = useRef(false);
  const manualSelectedMessageKeyRef = useRef("");
  const agentThreadRef = useRef(null);
  const agentThreadNativeCleanupRef = useRef(null);
  const thinkingRows = orderedAgentMessagesNewestFirst(
    compactMessages.filter(message =>
      !isRuntimeTranscriptIntegrityWarning(message) &&
      !isProofArtifactAgentMessage(message) &&
      isRuntimeActivityAgentMessage(message),
    ),
  ).slice(0, 5);
  const livePlanRows = orderedAgentMessagesNewestFirst(
    compactMessages.filter(message => {
      const label = String(message?.label || message?.roleLabel || "").toLowerCase();
      return (
        !isLowSignalAgentMessage(message) &&
        !isRuntimeTranscriptIntegrityWarning(message) &&
        !isProofArtifactAgentMessage(message) &&
        !isControlRoomBookkeepingAgentMessage(message) &&
        (
          isRuntimeActivityAgentMessage(message) ||
          message?.emphasis ||
          label.includes("planner") ||
          label.includes("mission review") ||
          label.includes("action") ||
          label.includes("lane")
        )
      );
    }),
  ).slice(0, 5);
  const visibleTimeline = orderedAgentMessagesNewestFirst(
    asList(timelineMoments).filter(item => !isLowSignalAgentMessage(item)),
  ).slice(0, 8);
  const agentReplayEntries = useMemo(
    () =>
      buildAgentReplayEntries({
        messages: compactMessages,
        moments: asList(timelineMoments).filter(item => !isLowSignalAgentMessage(item)),
        runtimeCompartment,
      }),
    [compactMessages, timelineMoments, runtimeCompartment],
  );
  const progressValue = clampPercent(workbenchState?.progress?.value);
  const missionStatus = titleizeToken(workbenchState?.missionStatus || missionLoop?.status || "live");
  const progressLabel =
    progressValue == null
      ? workbenchState?.progress?.label || "Live progress metric unavailable"
      : `${workbenchState?.progress?.label || "Progress"} · ${progressValue}%`;
  const liveLaneRows = asList(workbenchState?.lanes).filter(item => item && typeof item === "object").slice(0, 8);
  const liveMissionRows = isLiveBackend ? sortLiveBuilderRows(builderRows) : [];
  const runningLiveMissionRows = liveMissionRows.filter(row => {
    const status = String(row.status || row.statusLabel || "").toLowerCase();
    return ["running", "delegated", "active"].includes(status);
  });
  const preferredRunningLiveMission = runningLiveMissionRows.find(row => {
    const missionId = String(row.id || row.missionId || row.mission_id || "").trim();
    return missionId && missionId !== String(workbenchState?.missionId || "").trim();
  }) || runningLiveMissionRows[0] || null;
  const preferredRunningLiveMissionId = String(
    preferredRunningLiveMission?.id ||
      preferredRunningLiveMission?.missionId ||
      preferredRunningLiveMission?.mission_id ||
      "",
  ).trim();
  const liveLaneRoleSummary = uniq(liveLaneRows.map(item => String(item.role || item.label || "").toLowerCase()))
    .slice(0, 4)
    .map(titleizeToken)
    .join(" / ");
  const agentMissionRouteRows = ["planner", "backend", "frontend", "executor", "verifier"]
    .map(role => {
      const lane = liveLaneRows.find(item => String(item.role || item.label || "").trim().toLowerCase() === role);
      if (!lane) {
        return null;
      }
      const providerRaw = String(lane.provider || lane.providerId || lane.provider_id || "").trim();
      const modelRaw = String(lane.model || lane.modelId || lane.model_id || "").trim();
      const effortRaw = String(lane.effort || "").trim();
      const isDefaultAlias = value => /^(default|workspace default|profile default|route default|model default|provider default)$/i.test(String(value || "").trim());
      const provider = isDefaultAlias(providerRaw) ? "" : providerRaw;
      const model = isDefaultAlias(modelRaw) ? "" : modelRaw;
      const effort = isDefaultAlias(effortRaw) ? "" : effortRaw;
      return {
        role,
        provider,
        model,
        effort,
        label: `${titleizeToken(role)} · ${routeProviderDisplayLabel(provider, "provider not reported")} · ${
          model && model.toLowerCase() !== "default" ? routeModelDisplayLabel(model) : "model not reported"
        }${effort ? ` · ${titleizeToken(effort)}` : ""}`,
      };
    })
    .filter(Boolean);
  const runtimeProofRouteRows =
    isLiveBackend && !agentChatMode && runtimeCompartment
      ? [
          {
            role: "runtime",
            provider: runtimeCompartment.route?.provider || runtimeCompartment.runtime || "",
            model: runtimeCompartment.route?.model || runtimeCompartment.route?.model_id || "",
            effort: runtimeCompartment.route?.effort || "",
            label: [
              routeProviderDisplayLabel(
                runtimeCompartment.route?.provider || runtimeCompartment.runtime || "Runtime",
                "Runtime",
              ),
              routeModelDisplayLabel(runtimeCompartment.route?.model || runtimeCompartment.route?.model_id || "", ""),
              runtimeCompartment.route?.effort ? titleizeToken(runtimeCompartment.route.effort) : "",
            ].filter(Boolean).join(" · "),
          },
        ]
      : [];
  const agentHeaderRouteRows = runtimeProofRouteRows.length ? runtimeProofRouteRows : agentMissionRouteRows;
  const currentAgentRoute = agentHeaderRouteRows[0] || {};
  const currentAgentRole = titleizeToken(
    runtimeCompartment?.route?.role ||
      runtimeCompartment?.phase ||
      workbenchState?.currentAgentRole ||
      workbenchState?.currentPhase ||
      "Agent",
  );
  const currentAgentModel = [
    routeProviderDisplayLabel(currentAgentRoute.provider || runtimeCompartment?.runtime || "Runtime", "Runtime"),
    routeModelDisplayLabel(currentAgentRoute.model || "", ""),
    currentAgentRoute.effort ? titleizeToken(currentAgentRoute.effort) : "",
  ].filter(Boolean).join(" · ");
  const agentBottomRouteRows = [
    ...(runtimeProofRouteRows.length ? runtimeProofRouteRows : agentMissionRouteRows),
    {
      role: "done",
      provider: "",
      model: "",
      effort: "",
      label: String(missionStatus || "").toLowerCase().includes("complete") ? "Done · completed" : "Done · pending",
    },
  ];
  useEffect(() => {
    setLocalLaneControlReceipt(null);
  }, [workbenchState?.missionId]);
  const buildLaneControlReceiptView = useCallback((lane, control, receipt = null, status = "pending") => {
    const role = String(lane?.role || lane?.label || "").trim().toLowerCase() || "lane";
    const action = receipt?.action || control?.action || control?.id || "inspect";
    const inspectAction = ["inspect", "runtime"].includes(String(action || "").toLowerCase());
    const mutationProof = receipt?.stateMutationProof || {
      field: "mission.state.current_runtime_lane",
      before: inspectAction ? role : "",
      after: role,
      observedAfterWrite: status === "recorded" || inspectAction,
      observationSource: inspectAction ? "live-lane-inspect-noop" : "pending-backend-write",
    };
    return {
      id: receipt?.receiptId || `local-${workbenchState?.missionId || "mission"}-${role}-${action}`,
      missionId: receipt?.missionId || lane?.missionId || workbenchState?.missionId || "",
      laneRole: role,
      action,
      label: control?.label || titleizeToken(action),
      status: receipt?.status || status,
      detail: receipt?.receiptId
        ? `Durable lane control receipt ${receipt.receiptId} recorded ${action} for ${role}.`
        : inspectAction
          ? `Lane inspect proof observed ${role} from the live mission lane data; no mutation was required.`
        : `Lane control receipt requested for ${role}; waiting for the live backend receipt.`,
      stateMutationProof: mutationProof,
      validation: receipt?.validation || {},
      at: receipt?.generatedAt || new Date().toISOString(),
    };
  }, [workbenchState?.missionId]);
  const visibleLaneControlReceipt = workbenchState?.laneControlReceipt || localLaneControlReceipt || null;
  const livePreviewUrlCandidates = [
    workbenchState?.previewUrl,
    workbenchState?.liveReview?.previewUrl,
    workbenchState?.previewActionUrl,
    workbenchState?.liveReview?.previewActionUrl,
  ];
  const livePreviewActionUrl = livePreviewUrlCandidates.find(isUsablePreviewUrl) || "";
  const livePreviewFrameUrl = livePreviewUrlCandidates.find(isWorkbenchPreviewFrameUrl) || "";
  const visibleMessageEntries = useMemo(
    () => visibleMessages.map((message, index) => ({
      key: stableAgentMessageKey(message, `message-${index}`),
      message,
    })).filter(entry => entry.key),
    [visibleMessages],
  );
  const activeMissionIdForMessages = String(workbenchState?.missionId || "").trim();
  const liveDialogueEntries = visibleMessageEntries.filter(entry =>
    isAgentDialogueTurn(entry?.message) &&
      (selectedNeyviaChat || isTrustedLiveDialogueSource(entry?.message)) &&
      (selectedNeyviaChat || !activeMissionIdForMessages ||
        String(entry?.message?.missionId || entry?.message?.mission_id || "").trim() === activeMissionIdForMessages),
  );
  const liveScopedMessageEntries = useMemo(
    () => {
      if (selectedNeyviaChat || !isLiveBackend || !activeMissionIdForMessages) {
        return visibleMessageEntries;
      }
      return visibleMessageEntries.filter(entry => {
        const entryMissionId = String(entry?.message?.missionId || entry?.message?.mission_id || "").trim();
        return entryMissionId === activeMissionIdForMessages;
      });
    },
    [activeMissionIdForMessages, isLiveBackend, selectedNeyviaChat, visibleMessageEntries],
  );
  const liveThreadEntries = liveDialogueEntries.length > 0
    ? liveDialogueEntries
    : liveScopedMessageEntries.filter(entry => {
        const message = entry?.message || {};
        return Boolean(
          isRuntimeOutputAgentMessage(message) ||
            isLiveRuntimeReportMessage(message) ||
            isRuntimeActivityAgentMessage(message) ||
            message?.chatPreferred === true ||
            message?.processMessage ||
            message?.technicalDetail,
        );
      });
  const normalizedLiveThreadEntries = filterRuntimeNormalizationEntriesWhenPossible(liveThreadEntries);
  const rawThreadMessageEntries = selectedNeyviaChat
    ? visibleMessageEntries
    : isLiveBackend
      ? normalizedLiveThreadEntries
      : visibleMessageEntries;
  const threadMessageEntries = useMemo(
    () => compactAdjacentDuplicateDialogueEntries(rawThreadMessageEntries),
    [rawThreadMessageEntries],
  );
  const threadMessages = threadMessageEntries.map(entry => entry.message);
  const visibleMessageKeySignature = threadMessageEntries.map(entry => entry.key).join("|");
  const [threadHistoryExpanded, setThreadHistoryExpanded] = useState(false);
  useEffect(() => {
    setThreadHistoryExpanded(false);
  }, [selectedAgentMissionId]);
  const compactedThreadEntries = threadHistoryExpanded ? threadMessageEntries : threadMessageEntries.slice(-1);
  const compactedThreadHiddenCount = threadMessageEntries.length - compactedThreadEntries.length;
  const finalThreadEntryKey = threadMessageEntries.length
    ? threadMessageEntries[threadMessageEntries.length - 1].key
    : "";
  const missionIsRunningForSuggestions = /running|active|delegated|dispatched/i.test(
    String(workbenchState?.missionStatus || workbenchState?.status || ""),
  );
  const agentComposeStreaming = Boolean(
    missionIsRunningForSuggestions ||
      threadMessages.some(message => Boolean(message?.pending)) ||
      asList(messages).some(message => Boolean(message?.pending)),
  );
  const threadSuggestionChips = useMemo(() => {
    if (!threadMessageEntries.length) {
      return [];
    }
    const finalMessage = threadMessageEntries[threadMessageEntries.length - 1]?.message;
    const chips = [];
    if (isProofArtifactAgentMessage(finalMessage)) {
      chips.push("Open the proof artifacts and summarize what changed.");
    }
    chips.push("Verify the latest change in the browser preview.");
    chips.push("Continue with the next step of this mission.");
    chips.push("Summarize what changed in this mission so far.");
    return chips.slice(0, 3);
  }, [threadMessageEntries]);
  const selectedMissionAlreadyAttached = Boolean(
    isLiveBackend &&
      activeMissionIdForMessages &&
      liveScopedMessageEntries.some(entry =>
        String(entry?.message?.missionId || entry?.message?.mission_id || "").trim() === activeMissionIdForMessages,
      ),
  );
  const selectableMessageEntries = useMemo(() => {
    const entries = [];
    const keys = new Set();
    const pushEntry = (message, key) => {
      if (!message || keys.has(key)) return;
      keys.add(key);
      entries.push({ key, message });
    };
    threadMessageEntries.forEach(({ message, key }, index) => {
      pushEntry(message, key || stableAgentMessageKey(message, `message-${index}`));
    });
    return entries;
  }, [threadMessageEntries]);
  const diagnosticMessageEntries = useMemo(() => {
    const entries = [];
    const keys = new Set();
    const pushEntry = (message, key) => {
      if (!message || keys.has(key)) return;
      keys.add(key);
      entries.push({ key, message });
    };
    thinkingRows.forEach((message, index) => {
      pushEntry(message, stableAgentMessageKey(message, `thinking-${index}`));
    });
    livePlanRows.forEach((message, index) => {
      pushEntry(message, stableAgentMessageKey(message, `live-plan-${index}`));
    });
    return entries;
  }, [livePlanRows, thinkingRows]);
  const selectableMessageKeySet = useMemo(
    () => new Set(selectableMessageEntries.map(entry => entry.key)),
    [selectableMessageEntries],
  );
  const messageSelectionScope = [
    liveDataStatus?.previewMode || "preview",
    workbenchState?.missionId || "",
    workbenchState?.missionTitle || "",
    workbenchState?.runtime || "",
  ].join(":");
  const messageSelectionContentSignature = isLiveBackend ? visibleMessageKeySignature : "";
  useEffect(() => {
    setSelectedMessageId(current => {
      const scopeChanged = selectionScopeRef.current !== messageSelectionScope;
      selectionScopeRef.current = messageSelectionScope;
      if (scopeChanged) {
        manualMessageSelectionRef.current = false;
        manualSelectedMessageKeyRef.current = "";
      }
      const manualEntry = manualSelectedMessageKeyRef.current
        ? selectableMessageEntries.find(entry => entry.key === manualSelectedMessageKeyRef.current)
        : null;
      const currentEntry = current
        ? selectableMessageEntries.find(entry => entry.key === current)
        : null;
      const manualEntryMissionId = String(
        manualEntry?.message?.missionId ||
          manualEntry?.message?.mission_id ||
          "",
      ).trim();
      const currentEntryMissionId = String(
        currentEntry?.message?.missionId ||
          currentEntry?.message?.mission_id ||
          "",
      ).trim();
      const scopedMissionId = String(workbenchState?.missionId || "").trim();
      if (
        manualEntry &&
        manualMessageSelectionRef.current &&
        (!isLiveBackend || !scopedMissionId || !manualEntryMissionId || manualEntryMissionId === scopedMissionId)
      ) {
        return manualEntry.key;
      }
      if (
        current &&
        currentEntry &&
        manualMessageSelectionRef.current &&
        (!isLiveBackend || !scopedMissionId || !currentEntryMissionId || currentEntryMissionId === scopedMissionId)
      ) {
        return current;
      }
      const latestRuntimeOutputMessage = threadMessages.find(isRuntimeOutputAgentMessage);
      const latestMeaningfulMessage = latestRuntimeOutputMessage || threadMessages.find(isMeaningfulDefaultAgentMessage);
      const defaultEntry =
        threadMessageEntries.find(entry => entry.message === latestMeaningfulMessage) ||
        threadMessageEntries.find(entry => entry.message === threadMessages[threadMessages.length - 1]) ||
        (isLiveBackend ? null : selectableMessageEntries[selectableMessageEntries.length - 1]);
      return defaultEntry?.key || "";
    });
  }, [isLiveBackend, messageSelectionContentSignature, messageSelectionScope, selectableMessageEntries, threadMessageEntries, threadMessages, workbenchState?.missionId]);
  useEffect(() => {
    setSelectedDiagnosticMessageId("");
  }, [messageSelectionScope]);
  useEffect(() => {
    if (!isLiveBackend || !visibleMessageKeySignature) {
      return;
    }
    const node = agentThreadRef.current;
    if (!node) {
      return;
    }
    const scrollToLatest = () => {
      node.scrollTop = node.scrollHeight;
    };
    scrollToLatest();
    const frame = window.requestAnimationFrame(scrollToLatest);
    return () => window.cancelAnimationFrame(frame);
  }, [isLiveBackend, messageSelectionScope, visibleMessageKeySignature]);
  const selectedMessageEntry = selectableMessageEntries.find(entry => entry.key === selectedMessageId) || null;
  const autoSelectedMessageEntry = isLiveBackend
    ? selectedMessageEntry || threadMessageEntries[0] || null
    : selectedMessageEntry;
  const resolvedSelectedMessageKey = autoSelectedMessageEntry?.key || "";
  const selectedMessage = autoSelectedMessageEntry?.message || null;
  const messageSelectionActive = Boolean(autoSelectedMessageEntry && selectedMessage);
  const selectedEvidenceMessage = selectedMessage && !isAgentDialogueTurn(selectedMessage) ? selectedMessage : null;
  const liveDialogueRuntimeLabel = messageRuntimeDisplayLabel(
    threadMessages.find(message => isAgentDialogueTurn(message) || isHermesDialogueReplyAgentMessage(message)) ||
      selectedEvidenceMessage ||
      {},
    runtimeDisplayLabel(workbenchState?.runtime || missionLoop?.runtime || "", "Runtime"),
  );
  const selectedMessagePreviewCandidates =
    selectedEvidenceMessage
      ? previewUrlCandidatesForMessage(selectedEvidenceMessage)
      : [];
  const selectedMessagePreviewActionUrl = selectedMessagePreviewCandidates.find(isUsablePreviewUrl) || "";
  const messageSelectionPinned = !agentPreviewWindowOpen && Boolean(autoSelectedMessageEntry || selectedMessageId);
  const activePreviewActionUrl = agentPreviewWindowOpen
    ? livePreviewActionUrl
    : messageSelectionPinned
    ? selectedMessagePreviewActionUrl
    : isLiveBackend
      ? livePreviewActionUrl
      : livePreviewActionUrl;
  const activePreviewFrameUrl = agentPreviewWindowOpen
    ? livePreviewFrameUrl
    : isLiveBackend || messageSelectionPinned
      ? ""
      : livePreviewFrameUrl;
  const livePreviewFrameBlocked = Boolean(activePreviewActionUrl && !activePreviewFrameUrl);
  const selectedMessageSourceLabel = [
    selectedEvidenceMessage?.label || selectedEvidenceMessage?.roleLabel || "Live runtime report",
    selectedEvidenceMessage?.runtimeId || workbenchState?.runtime || "",
    selectedEvidenceMessage?.createdAt || selectedEvidenceMessage?.meta || "",
  ].filter(Boolean).join(" · ");
  const selectedMessageBody = selectedEvidenceMessage
    ? agentMessageDisplayDetail(selectedEvidenceMessage) || agentMessageDisplayTitle(selectedEvidenceMessage)
    : "";
  const selectedMessageRuntimeLabel = selectedEvidenceMessage?.runtimeId || workbenchState?.runtime || "live";
  const selectedMissionId = String(workbenchState?.missionId || "").trim();
  const liveProofRows = asList(workbenchState?.proofDiff?.rows);
  const liveProofArtifacts = asList(workbenchState?.artifacts);
  const liveWatchdogIssue = [
    ...asList(missionWatchdog?.issues),
    ...asList(missionWatchdog?.problemRegistry?.problems),
  ].find(item => {
    const itemMissionId = String(
      item?.missionId ||
        item?.mission_id ||
        item?.mission ||
        item?.problem?.missionId ||
        item?.problem?.mission_id ||
        "",
    ).trim();
    return selectedMissionId && itemMissionId === selectedMissionId;
  });
  const liveProofNextAction = [
    workbenchState?.progress?.nextAction,
    liveWatchdogIssue?.firstStep,
    liveWatchdogIssue?.nextAction,
    liveWatchdogIssue?.detail,
    liveWatchdogIssue?.message,
    missionWatchdog?.nextAction,
  ].map(value => String(value || "").trim()).find(Boolean) || "";
  const liveProofSourceLabel = [
    liveDataStatus?.source || "control-room summary",
    selectedEvidenceMessage ? "selected mission detail" : "",
    liveProofRows.length ? workbenchState?.proofDiff?.source || "proof rows" : "",
    liveProofArtifacts.length ? "artifact rows" : "",
  ].filter(Boolean).join(" + ");
  const liveProofExcerpt = selectedMessageBody
    ? firstUsefulRuntimeLine(selectedMessageBody).slice(0, 260)
    : "";
  const liveRuntimeReportCount = threadMessages.filter(isRuntimeOutputAgentMessage).length;
  const liveDialogueCount = threadMessages.filter(isAgentDialogueTurn).length;
  const liveProofBriefStats = [
    ["Mission", selectedMissionId ? selectedMissionId.slice(0, 18) : "none", selectedMissionId ? "selected" : "not selected"],
    ["Runtime", titleizeToken(workbenchState?.runtime || missionLoop?.runtime || "live"), selectedMessageRuntimeLabel || "live"],
    ["Reports", liveRuntimeReportCount, selectedEvidenceMessage ? "selected" : "none selected"],
    ["Proof", liveProofRows.length + liveProofArtifacts.length, liveProofRows.length ? "rows attached" : liveProofArtifacts.length ? "artifacts" : "empty"],
  ];
  const providerReadiness = workbenchState?.providerReadiness || {};
  const runtimeCapabilityItems = asList(workbenchState?.runtimeCapabilityInventory?.items)
    .slice(0, 4)
    .map(item => {
      const capabilityText = `${item?.key || ""} ${item?.id || ""} ${item?.label || ""} ${item?.detail || ""}`.toLowerCase();
      if (capabilityText.includes("opencode") && providerReadiness?.openCodeGo?.ready) {
        return {
          ...item,
          status: "ready",
          detail: providerReadiness.openCodeGo.detail || "OPENCODE_API_KEY is visible to the runtime.",
        };
      }
      if (capabilityText.includes("minimax") && providerReadiness?.minimax?.ready) {
        return {
          ...item,
          status: "ready",
          detail: item?.detail || providerReadiness.minimax.detail || "MiniMax auth is visible to the runtime.",
        };
      }
      return item;
    });
  const runtimeProofList = asList(runtimeProofRows).length
    ? asList(runtimeProofRows)
    : asList(runtimeProofStatus?.runtimeRows);
  const runtimeProofById = new Map(runtimeProofList.map(item => [String(item?.runtime || ""), item]));
  const runtimeProofLatest =
    (runtimeProofStatus?.latest && typeof runtimeProofStatus.latest === "object"
      ? runtimeProofStatus.latest
      : null) ||
    runtimeProofById.get("hermes") ||
    null;
  const runtimeProofOpenClaw = runtimeProofById.get("openclaw") || null;
  const runtimeProofOpenClawDetail =
    runtimeProofOpenClaw?.diagnosticSummary ||
    runtimeProofOpenClaw?.blocker ||
    runtimeProofOpenClaw?.nextAction ||
    "";
  const runtimeProofStatusLoaded = Boolean(
    runtimeProofStatus?.schema ||
      runtimeProofStatus?.checkedAt ||
      runtimeProofLastChecked ||
      runtimeProofList.length ||
      runtimeProofStatus?.proofEvidenceChecklist ||
      runtimeProofStatus?.latestCompleteProof ||
      runtimeProofStatus?.nextProofCommand,
  );
  const runtimeProofHeadline =
    runtimeProofLatest?.headline ||
    (isLiveBackend
      ? runtimeProofStatusLoaded
        ? "Runtime proof status loaded; evidence missing."
        : "Waiting for real runtime proof status."
      : "Live backend required for real runtime proof.");
  const runtimeProofBundleStatus =
    runtimeProofStatus?.proofBundleStatus && typeof runtimeProofStatus.proofBundleStatus === "object"
      ? runtimeProofStatus.proofBundleStatus
      : null;
  const runtimeProofBundleStatusValue = String(runtimeProofBundleStatus?.status || "");
  const runtimeProofOverallStatus =
    runtimeProofBundleStatusValue ||
    runtimeProofLatest?.status ||
    (runtimeProofList.some(item => item?.status && item.status !== "missing") ? "recorded" : "missing");
  const runtimeProofRunLock =
    runtimeProofStatus?.proofRunLock && typeof runtimeProofStatus.proofRunLock === "object"
      ? runtimeProofStatus.proofRunLock
      : null;
  const runtimeProofBackendRunInProgress = Boolean(
    runtimeProofStatus?.proofRunInProgress || runtimeProofRunLock?.running,
  );
  const runtimeProofBusy = Boolean(runtimeProofRunning) || runtimeProofBackendRunInProgress;
  const fluxosGoalProgress = useMemo(
    () => buildFluxosGoalProgress({
      agentLiveThreadProof,
      liveDialogueCount,
      livePlanRows,
      liveProofArtifacts,
      liveProofRows,
      liveRuntimeReportCount,
      missionLoop,
      progressValue,
      runtimeCompartment,
      runtimeProofBusy,
      runtimeProofOverallStatus,
      runtimeProofStatus,
      workbenchState,
    }),
    [
      agentLiveThreadProof,
      liveDialogueCount,
      livePlanRows,
      liveProofArtifacts,
      liveProofRows,
      liveRuntimeReportCount,
      missionLoop,
      progressValue,
      runtimeCompartment,
      runtimeProofBusy,
      runtimeProofOverallStatus,
      runtimeProofStatus,
      workbenchState,
    ],
  );
  const runtimeProofLockRuntime = String(runtimeProofRunLock?.runtime || runtimeProofRunLock?.requestedRuntime || "");
  const runtimeProofLockAgeSeconds = Number(runtimeProofRunLock?.ageSeconds || 0);
  const runtimeProofLockLine = runtimeProofBackendRunInProgress
    ? [
        "Proof run active",
        runtimeProofLockRuntime ? titleizeToken(runtimeProofLockRuntime) : "",
        runtimeProofLockAgeSeconds > 0 ? `${Math.max(1, Math.round(runtimeProofLockAgeSeconds / 60))}m` : "",
      ]
        .filter(Boolean)
        .join(" · ")
    : "";
  const runtimeProofEvidenceHealth =
    runtimeProofLatest?.proofEvidenceHealth && typeof runtimeProofLatest.proofEvidenceHealth === "object"
      ? runtimeProofLatest.proofEvidenceHealth
      : null;
  const runtimeProofEvidenceStatus = runtimeProofEvidenceHealth?.status || "";
  const runtimeProofEvidenceReportCount = runtimeProofEvidenceHealth?.reportAttachedCount || 0;
  const runtimeProofEvidenceScreenshotCount = runtimeProofEvidenceHealth?.screenshotAttachedCount || 0;
  const runtimeProofEvidenceBundleLabel =
    runtimeProofEvidenceStatus === "complete" ? "Bundle ready" : "Bundle";
  const runtimeProofEvidenceStatusLabel =
    runtimeProofEvidenceStatus && runtimeProofEvidenceStatus !== "complete"
      ? titleizeToken(runtimeProofEvidenceStatus)
      : "";
  const runtimeProofEvidenceLine = runtimeProofEvidenceHealth
    ? [
        runtimeProofEvidenceBundleLabel,
        runtimeProofEvidenceStatusLabel,
        `${runtimeProofEvidenceReportCount} report${runtimeProofEvidenceReportCount === 1 ? "" : "s"}`,
        `${runtimeProofEvidenceScreenshotCount} screenshot${runtimeProofEvidenceScreenshotCount === 1 ? "" : "s"}`,
      ].filter(Boolean).join(" · ")
    : "";
  const runtimeProofEvidenceChecklist =
    runtimeProofLatest?.proofEvidenceChecklist && typeof runtimeProofLatest.proofEvidenceChecklist === "object"
      ? runtimeProofLatest.proofEvidenceChecklist
      : runtimeProofStatus?.proofEvidenceChecklist && typeof runtimeProofStatus.proofEvidenceChecklist === "object"
        ? runtimeProofStatus.proofEvidenceChecklist
        : null;
  const runtimeProofChecklistItems = asList(runtimeProofEvidenceChecklist?.items).slice(0, 3);
  const runtimeProofChecklistNextMissing =
    runtimeProofEvidenceChecklist?.nextMissing && typeof runtimeProofEvidenceChecklist.nextMissing === "object"
      ? runtimeProofEvidenceChecklist.nextMissing
      : runtimeProofChecklistItems.find(item => item?.required && !item?.passed) || null;
  const runtimeProofChecklistIncludedCount = Math.max(0, Number(runtimeProofEvidenceChecklist?.attachedCount || 0) || 0);
  const runtimeProofChecklistRequiredCount = Math.max(
    0,
    Number(runtimeProofEvidenceChecklist?.requiredCount || runtimeProofEvidenceChecklist?.total || 0) || 0,
  );
  const runtimeProofChecklistSummary = runtimeProofEvidenceChecklist
    ? `${runtimeProofChecklistIncludedCount} of ${runtimeProofChecklistRequiredCount} included`
    : "";
  const runtimeProofChecklistDisplay = runtimeProofEvidenceChecklist
    ? runtimeProofChecklistRequiredCount > 0 && runtimeProofChecklistIncludedCount >= runtimeProofChecklistRequiredCount
      ? `Files ready · ${runtimeProofChecklistIncludedCount} included`
      : `Proof files: ${runtimeProofChecklistSummary}`
    : "";
  const runtimeProofChecklistNextMissingLabel = String(runtimeProofChecklistNextMissing?.label || "");
  const runtimeProofTranscriptReceipt =
    runtimeProofLatest?.proofTranscriptReceipt && typeof runtimeProofLatest.proofTranscriptReceipt === "object"
      ? runtimeProofLatest.proofTranscriptReceipt
      : null;
  const runtimeProofTranscriptLine = String(runtimeProofTranscriptReceipt?.summaryLine || "");
  const runtimeProofTranscriptDisplay = runtimeProofTranscriptDisplayLine(runtimeProofTranscriptLine);
  const runtimeProofTranscriptSource = String(runtimeProofTranscriptReceipt?.source || "");
  const runtimeProofMixed = runtimeProofById.get("mixed") || null;
  const runtimeProofLatestTranscript =
    runtimeProofStatus?.latestTranscriptProof && typeof runtimeProofStatus.latestTranscriptProof === "object"
      ? runtimeProofStatus.latestTranscriptProof
      : null;
  const runtimeProofTranscriptCoverage =
    runtimeProofLatest?.transcriptRuntimeCoverage && typeof runtimeProofLatest.transcriptRuntimeCoverage === "object"
      ? runtimeProofLatest.transcriptRuntimeCoverage
      : runtimeProofTranscriptReceipt?.runtimeCoverage && typeof runtimeProofTranscriptReceipt.runtimeCoverage === "object"
        ? runtimeProofTranscriptReceipt.runtimeCoverage
        : runtimeProofMixed?.transcriptRuntimeCoverage && typeof runtimeProofMixed.transcriptRuntimeCoverage === "object"
          ? runtimeProofMixed.transcriptRuntimeCoverage
          : runtimeProofLatestTranscript?.transcriptRuntimeCoverage && typeof runtimeProofLatestTranscript.transcriptRuntimeCoverage === "object"
            ? runtimeProofLatestTranscript.transcriptRuntimeCoverage
            : null;
  const runtimeProofTranscriptCoverageRows = asList(runtimeProofTranscriptCoverage?.rows).slice(0, 4);
  const runtimeProofTranscriptCoverageLine = String(runtimeProofTranscriptCoverage?.summaryLine || "");
  const runtimeProofTranscriptCoverageStatus = runtimeProofTranscriptCoverage
    ? runtimeProofTranscriptCoverage.allRuntimeTranscriptsFresh
      ? "fresh"
      : runtimeProofTranscriptCoverage.allRuntimeTranscriptsReal
        ? "covered"
        : runtimeProofTranscriptCoverage.anyRuntimeTranscriptOutput
          ? "partial"
          : "missing"
    : "";
  const runtimeProofCompleteBundle =
    runtimeProofStatus?.latestCompleteProof && typeof runtimeProofStatus.latestCompleteProof === "object"
      ? runtimeProofStatus.latestCompleteProof
      : null;
  const runtimeProofCompleteBundleLabel = runtimeProofCompleteBundle
    ? [
        titleizeToken(runtimeProofCompleteBundle.runtime || runtimeProofCompleteBundle.label || "Runtime"),
        "complete",
      ]
        .filter(Boolean)
        .join(" ")
    : "";
  const runtimeProofLatestReportPath = String(runtimeProofLatest?.reportPath || "");
  const runtimeProofCompleteBundleReportPath = String(runtimeProofCompleteBundle?.reportPath || "");
  const runtimeProofCompleteBundleDiffers =
    Boolean(runtimeProofCompleteBundleReportPath) &&
    runtimeProofCompleteBundleReportPath !== runtimeProofLatestReportPath;
  const runtimeProofCompleteBundleLine = runtimeProofCompleteBundleDiffers
    ? [
        "Complete bundle available",
        runtimeProofCompleteBundle.label || titleizeToken(runtimeProofCompleteBundle.runtime || ""),
        runtimeProofCompleteBundle.createdAt ? timestampLabel(runtimeProofCompleteBundle.createdAt) : "",
      ]
        .filter(Boolean)
        .join(" · ")
    : "";
  const runtimeProofCompleteBundleMissionId = String(
    runtimeProofCompleteBundle?.missionId ||
      runtimeProofCompleteBundle?.mission_id ||
      runtimeProofCompleteBundle?.mission?.missionId ||
      runtimeProofCompleteBundle?.mission?.mission_id ||
      "",
  ).trim();
  const runtimeProofCompleteBundleCanOpen = Boolean(
    runtimeProofCompleteBundleMissionId &&
      runtimeProofCompleteBundleMissionId !== selectedMissionId,
  );
  const runtimeProofCompleteBundleActionLabel = runtimeProofCompleteBundleCanOpen
    ? runtimeProofCompleteBundleLabel || "Complete proof"
    : "";
  const runtimeProofCompleteBundleButtonStatusLabel = runtimeProofCompleteBundleCanOpen ? "Ready" : "";
  const runtimeProofCompleteBundleRefreshLabel = runtimeProofCompleteBundleLabel
    ? runtimeProofCompleteBundleLabel.replace(/ complete$/i, " ready")
    : "Ready";
  const runtimeProofNextCommand =
    runtimeProofStatus?.nextProofCommand && typeof runtimeProofStatus.nextProofCommand === "object"
      ? runtimeProofStatus.nextProofCommand
      : runtimeProofLatest?.nextProofCommand && typeof runtimeProofLatest.nextProofCommand === "object"
        ? runtimeProofLatest.nextProofCommand
        : null;
  const runtimeProofNextCommandPayload =
    runtimeProofNextCommand?.backendPayload && typeof runtimeProofNextCommand.backendPayload === "object"
      ? runtimeProofNextCommand.backendPayload
      : {};
  const runtimeProofNextCommandRuntime = String(
    runtimeProofNextCommandPayload.runtime || runtimeProofNextCommand?.runtime || "",
  ).toLowerCase();
  const runtimeProofNextCommandAvailable = Boolean(
    runtimeProofNextCommand?.available && runtimeProofNextCommandRuntime,
  );
  const runtimeProofNextCommandWithBrowser = Boolean(
    runtimeProofNextCommandPayload.withBrowser || runtimeProofNextCommand?.withBrowser,
  );
  const runtimeProofNextCommandLine = String(runtimeProofNextCommand?.commandLine || "");
  const runtimeProofNextCommandReason = String(runtimeProofNextCommand?.reason || "");
  const runtimeProofNextCommandLabel = runtimeProofNextCommandAvailable
    ? [
        titleizeToken(runtimeProofNextCommandRuntime),
        runtimeProofNextCommandWithBrowser ? "browser evidence" : "",
      ]
        .filter(Boolean)
        .join(" · ")
    : "";
  const runtimeProofRefreshReceiptState = runtimeProofBackendRunInProgress
    ? "running"
    : runtimeProofCompleteBundle
      ? "complete"
      : runtimeProofChecklistNextMissingLabel
        ? "missing"
        : runtimeProofEvidenceLine
          ? "recorded"
          : runtimeProofLastChecked || runtimeProofStatus?.checkedAt
            ? "waiting"
            : "waiting";
  const runtimeProofRefreshReceiptLine =
    runtimeProofRefreshReceiptState === "running"
      ? runtimeProofLockLine || "Proof run active."
      : runtimeProofRefreshReceiptState === "complete"
        ? [
            runtimeProofCompleteBundleRefreshLabel,
            runtimeProofCompleteBundle?.createdAt ? timestampLabel(runtimeProofCompleteBundle.createdAt) : "",
          ]
            .filter(Boolean)
            .join(" · ")
        : runtimeProofRefreshReceiptState === "missing"
          ? `Still missing ${runtimeProofChecklistNextMissingLabel}`
          : runtimeProofRefreshReceiptState === "recorded"
            ? runtimeProofEvidenceLine
            : runtimeProofRefreshReceiptState === "waiting"
              ? runtimeProofLastChecked || runtimeProofStatus?.checkedAt
                ? "Verifier status loaded; no complete proof yet."
                : "Waiting for verifier status."
              : "";
  const runtimeProofRefreshReceiptTitle = [
    runtimeProofLastChecked || runtimeProofStatus?.checkedAt
      ? `Checked ${timestampLabel(runtimeProofLastChecked || runtimeProofStatus?.checkedAt)}`
      : "",
    runtimeProofCompleteBundleReportPath || runtimeProofLatestReportPath,
  ].filter(Boolean).join(" · ");
  const selectedMissionProofOverride = deriveSelectedMissionProofOverride(agentLiveThreadProof);
  const connectedAppItems = asList(workbenchState?.connectedAppManager?.items).slice(0, 8);
  const priorityConnectedAppItems = connectedAppItems
    .slice()
    .sort((left, right) => {
      const leftId = String(left?.app_id || left?.id || "").toLowerCase();
      const rightId = String(right?.app_id || right?.id || "").toLowerCase();
      const priority = id => id === "oratio-viva" ? 0 : id === "mind-tower" ? 1 : id === "jbheaven" ? 2 : 3;
      return priority(leftId) - priority(rightId);
    })
    .slice(0, 3)
    .map(item => {
      const nativeActions = asList(item.appNativeActions || item.action_hooks);
      const prioritizedActions = nativeActions
        .slice()
        .sort((left, right) => {
          const leftId = String(left?.hookId || left?.hook_id || left?.id || "").toLowerCase();
          const rightId = String(right?.hookId || right?.hook_id || right?.id || "").toLowerCase();
          const priority = id => id.includes("timebox") ? 0 : id.includes("skill") ? 1 : 2;
          return priority(leftId) - priority(rightId);
        });
      const action =
        prioritizedActions.find(candidate => String(candidate?.hookId || candidate?.hook_id || "").toLowerCase().includes("skill")) ||
        prioritizedActions[0] ||
        null;
      const hookId = action?.hookId || action?.hook_id || action?.id || "";
      const mode = action
        ? (String(hookId).toLowerCase().includes("skill") ? "skill" : "run")
        : "run";
      const managerRole = titleizeToken(item.ui_hints?.runtimeManager || item.ui_hints?.bridgeRole || item.bridge_transport || "app manager");
      const aliases = asList(item.ui_hints?.aliases).slice(0, 4).join(" · ");
      const latestTask = item.latest_task_result || item.latestTaskResult || {};
      const latestPayload = latestTask.payload || {};
      const latestSummary =
        item.latestSummary ||
        latestTask.resultSummary ||
        latestTask.result_summary ||
        item.contextSummary ||
        "No automation proof reported yet.";
      const statusLabel =
        item.statusLabel ||
        `${titleizeToken(item.status || "unknown")} / ${titleizeToken(item.bridge_health || "unknown")}`;
      const proofLabel = [
        latestTask.label || latestTask.taskId || latestTask.task_id || "App automation",
        latestTask.status ? titleizeToken(latestTask.status) : "",
        latestTask.approvalStatus || latestTask.approval_status ? `approval ${titleizeToken(latestTask.approvalStatus || latestTask.approval_status)}` : "",
      ].filter(Boolean).join(" · ");
      const safeDirections = asList(latestPayload.safeDirections).slice(0, 3);
      const skillCandidate = latestPayload.skillCandidate || item.ui_hints?.skillCandidate || "";
      const startCommand = item.ui_hints?.startCommand || latestPayload.startCommand || "";
      const healthUrl = item.ui_hints?.healthUrl || latestPayload.healthUrl || "";
      const workspaceQuickActions = [
        startCommand
          ? {
              action: {
                actionId: `start-${item.app_id || item.id || ""}`,
                label: "Start app",
                commandSurface: "bridge.start_app",
                requiresApproval: false,
              },
              hookId: `start-${item.app_id || item.id || ""}`,
              mode: "workspace",
              label: "Start app",
              review: false,
            }
          : null,
        healthUrl
          ? {
              action: {
                actionId: `check-${item.app_id || item.id || ""}-health`,
                label: "Check health",
                commandSurface: "bridge.app_health",
                requiresApproval: false,
              },
              hookId: `check-${item.app_id || item.id || ""}-health`,
              mode: "workspace",
              label: "Check health",
              review: false,
            }
          : null,
      ].filter(Boolean);
      const nativeQuickActions = (prioritizedActions.length ? prioritizedActions : [action].filter(Boolean))
        .slice(0, 2)
        .map(candidate => {
          const candidateHookId = candidate?.hookId || candidate?.hook_id || candidate?.id || "";
          const candidateMode = String(candidateHookId).toLowerCase().includes("skill") ? "skill" : "run";
          const baseLabel = candidate?.label || (candidateMode === "skill" ? "Make Skill" : "Use In Agent");
          const visibleLabel = /^draft\b/i.test(String(baseLabel || "")) ? baseLabel : `Draft ${baseLabel}`;
          return {
            action: candidate,
            hookId: candidateHookId,
            mode: candidateMode,
            label: visibleLabel,
            review: Boolean(candidate?.requiresApproval || candidate?.requires_approval),
          };
        });
      const quickActions = [...workspaceQuickActions, ...nativeQuickActions].slice(0, 4);
      return {
        item,
        action,
        mode,
        hookId,
        managerRole,
        aliases,
        label: action?.label || (mode === "skill" ? "Make Skill" : "Use In Agent"),
        review: Boolean(action?.requiresApproval || action?.requires_approval),
        quickActions,
        latestSummary,
        statusLabel,
        proofLabel,
        safeDirections,
        skillCandidate,
        startCommand,
        healthUrl,
      };
    });
  const liveThreadProof = agentLiveThreadProof?.schema === "fluxio.agent_live_thread_proof.v1"
    ? agentLiveThreadProof
    : null;
  const liveThreadProofTone =
    !liveThreadProof || ["loading", "waiting_for_detail", "no_mission_selected"].includes(liveThreadProof.status)
      ? "warn"
      : liveThreadProof.status === "error"
        ? "bad"
        : liveThreadProof.transcriptStatus === "attached" ||
            Number(liveThreadProof.runtimeReportCount || 0) > 0 ||
            Number(liveThreadProof.realMessageCount || 0) > 0
          ? "good"
          : "neutral";
  const liveThreadProofStats = liveThreadProof
    ? [
        ["Messages", Number(liveThreadProof.agentMessageCount || 0), `${Number(liveThreadProof.realMessageCount || 0)} live rows`],
        ["Transcript", titleizeToken(liveThreadProof.transcriptStatus || "pending"), liveThreadProof.transcriptSessionId || "no session"],
        ["Budget", titleizeToken(liveThreadProof.budgetStatus || "pending"), liveThreadProof.payloadBytes ? `${Math.round(Number(liveThreadProof.payloadBytes) / 1000)} KB` : "no payload"],
        ["Cache", titleizeToken(liveThreadProof.cacheStatus || "pending"), liveThreadProof.cacheFreshness || liveThreadProof.source || "live detail"],
      ]
    : [];
  const hasLiveRuntimeReports = liveRuntimeReportCount > 0;
  const liveMissionReportBlocked =
    isLiveBackend &&
    !hasLiveRuntimeReports &&
    threadMessages.length === 0;
  const selectedMessageTimeLabel = timestampLabel(selectedEvidenceMessage?.createdAt || selectedEvidenceMessage?.timestamp || selectedEvidenceMessage?.time || "");
  const selectedMessageKindLabel = isRuntimeOutputAgentMessage(selectedEvidenceMessage)
    ? "Proof artifact"
    : isLiveRuntimeReportMessage(selectedEvidenceMessage)
      ? "Runtime activity"
    : selectedEvidenceMessage?.processMessage
      ? "Runtime trace"
      : selectedEvidenceMessage
        ? "Mission message"
        : "Runtime report";
  const previewState = messageSelectionPinned
    ? "selected-message"
    : agentPreviewWindowOpen
      ? "agent-preview-window"
    : activePreviewFrameUrl
      ? "mission-frame"
      : "empty";
  const liveFirstViewProofArtifactCount = liveProofRows.length + liveProofArtifacts.length;
  const liveFirstViewTranscriptValue = selectedMissionProofOverride
    ? "Missing"
    : runtimeProofTranscriptLine
    ? "Recorded"
    : liveDialogueCount
      ? `${liveDialogueCount} turn${liveDialogueCount === 1 ? "" : "s"}`
      : liveRuntimeReportCount
        ? "Activity"
      : liveThreadProof?.transcriptStatus
        ? titleizeToken(liveThreadProof.transcriptStatus)
        : "Pending";
  const liveFirstViewTranscriptDetail =
    selectedMissionProofOverride?.receiptLine ||
    runtimeProofTranscriptLine ||
    (liveDialogueCount
      ? "Real dialogue rows are attached to this mission."
      : liveRuntimeReportCount
        ? "Runtime activity is attached; a dedicated chat transcript has not been emitted yet."
        : liveThreadProof?.transcriptSessionId || "No Runtime chat transcript is attached yet.");
  const liveFirstViewProofValue = selectedMissionProofOverride
    ? "Missing"
    : liveFirstViewProofArtifactCount
    ? `${liveFirstViewProofArtifactCount} included`
    : runtimeProofCompleteBundleLabel || titleizeToken(runtimeProofEvidenceStatus || runtimeProofOverallStatus || "pending");
  const liveFirstViewProofDetail =
    selectedMissionProofOverride?.evidenceLine ||
    [
      runtimeProofCompleteBundleLabel,
      runtimeProofEvidenceLine,
      liveProofSourceLabel,
      runtimeProofChecklistSummary,
    ].filter(Boolean).join(" · ") ||
    "No proof artifact rows returned for the selected mission yet.";
  const liveFirstViewNextAction =
    selectedMissionProofOverride?.title ||
    liveProofNextAction ||
    runtimeProofNextCommandLabel ||
    workbenchState?.progress?.nextAction ||
    (runtimeProofChecklistNextMissingLabel ? `Attach ${runtimeProofChecklistNextMissingLabel}` : "Await live next action");
  const liveFirstViewNextActionDisplay = firstViewNextActionDisplayLine(liveFirstViewNextAction);
  const liveFirstViewNextDetail =
    runtimeProofNextCommandReason ||
    liveProofExcerpt ||
    "Use Continue, Modify, Verify, or Summarize against this selected thread.";
  const liveThreadFirstStats = [
    ["Dialogue", liveDialogueCount, hiddenMessageCount > 0 ? `${hiddenMessageCount} evidence rows held back` : "mission scoped"],
    ["Transcript", liveFirstViewTranscriptValue, liveFirstViewTranscriptDetail],
    ["Proof", liveFirstViewProofValue, liveFirstViewProofDetail],
    ["Next", liveFirstViewNextActionDisplay, liveFirstViewNextDetail],
  ];
  const liveMissionPortalRuntime = runtimeDisplayLabel(
    workbenchState?.runtime || liveDialogueRuntimeLabel || selectedRuntimeLabel,
    "Hermes",
  );
  const liveMissionPortalState = titleizeToken(missionStatus || workbenchState?.status || "active");
  const liveMissionPortalProgress = progressValue == null ? "Live" : `${progressValue}%`;
  const liveMissionPortalObjective =
    workbenchState?.missionTitle ||
    liveProofNextAction ||
    "Select or launch a real mission to open the co-op chamber.";
  const liveMissionPortalSlots = [
    { id: "operator", label: "You", brief: "Mission lead" },
    { id: "planner", label: "Planner", brief: "Plan the route" },
    { id: "backend", label: "Backend", brief: "Server/API changes" },
    { id: "frontend", label: "Frontend", brief: "UI changes" },
    { id: "executor", label: "Executor", brief: "Build the change" },
    { id: "verifier", label: "Verifier", brief: "Prove the result" },
  ].map(slot => {
    if (slot.id === "operator") {
      return {
        ...slot,
        connected: true,
        route: "Mission lead",
        state: "Ready",
        event: liveFirstViewNextActionDisplay,
      };
    }
    const directLane = liveLaneRows.find(lane =>
      String(lane?.role || lane?.label || "")
        .toLowerCase()
        .includes(slot.id),
    );
    const lane = directLane || null;
    const laneLabel = lane ? titleizeToken(lane.role || lane.label || slot.label) : slot.label;
    const laneRoute = lane
      ? [lane.provider || "", lane.model || ""].filter(Boolean).join(" / ") || liveMissionPortalRuntime
      : "No lane attached";
    const laneState = lane
      ? titleizeToken(lane.status || (lane.active ? "active" : "ready"))
      : "Waiting";
    return {
      ...slot,
      connected: Boolean(lane),
      label: laneLabel,
      route: laneRoute,
      state: laneState,
      event: lane?.lastEvent || lane?.blocker || slot.brief,
    };
  });
  const liveAgentFirstViewPathRows = [
    {
      id: "thread",
      label: "Thread",
      value: threadMessages.length ? `${threadMessages.length} live` : "Empty",
      detail: liveRuntimeReportCount
        ? `${liveRuntimeReportCount} runtime report${liveRuntimeReportCount === 1 ? "" : "s"} selected`
        : "The empty dialogue state is live backend data.",
    },
    {
      id: "transcript",
      label: "Transcript",
      value: liveFirstViewTranscriptValue,
      detail: liveFirstViewTranscriptDetail,
    },
    {
      id: "proof",
      label: "Artifacts",
      value: liveFirstViewProofValue,
      detail: liveFirstViewProofDetail,
    },
    {
      id: "next",
      label: "Next",
      value: liveFirstViewNextActionDisplay,
      rawValue: liveFirstViewNextAction,
      detail: liveFirstViewNextDetail,
    },
  ];
  const liveAgentNotificationRows = isLiveBackend
    ? asList(notificationItems)
        .map((item, index) => ({ item, id: referenceNotificationId(item, index) }))
        .slice(0, 4)
        .filter(entry => entry.id && !agentDismissedNotificationIds.has(entry.id))
    : [];
  const clearAgentNotifications = useCallback(() => {
    setAgentDismissedNotificationIds(current => {
      const next = new Set(current);
      for (const entry of liveAgentNotificationRows) {
        next.add(entry.id);
      }
      return next;
    });
  }, [liveAgentNotificationRows]);
  const dismissAgentNotification = useCallback(id => {
    const normalized = String(id || "").trim();
    if (!normalized) return;
    setAgentDismissedNotificationIds(current => {
      const next = new Set(current);
      next.add(normalized);
      return next;
    });
  }, []);
  const restoreAgentNotifications = useCallback(() => {
    setAgentDismissedNotificationIds(new Set());
  }, []);
  const liveDiagnosticStats = [
    ["Trace", thinkingRows.length, "rows"],
    ["Lanes", liveLaneRows.length, liveLaneRoleSummary || "runtime"],
    ["Plan", livePlanRows.length, "steps"],
  ];
  const livePreviewLabel =
    workbenchState?.previewSourceLabel ||
    workbenchState?.previewLabel ||
    (isLiveBackend ? "No live preview frame attached" : "Local layout preview");
  const selectedRoute = routeControls?.selectedRoute || {};
  const agentLiveRouteStatus = [
    routeProviderDisplayLabel(selectedRoute.provider || "openai-codex"),
    selectedRoute.model ? routeModelDisplayLabel(selectedRoute.model) : selectedModelLabel || "GPT-5.5",
    titleizeToken(selectedRoute.effort || "high"),
  ]
    .filter(Boolean)
    .join(" · ");
  const showAgentStartSurface =
    isLiveBackend &&
    agentFocusMode &&
    agentChatMode &&
    !selectedNeyviaChat &&
    threadMessageEntries.length === 0;
  const showMissionAgentChrome = !showAgentStartSurface && !agentChatMode;
  const showAgentStartPreviewAction =
    showAgentStartSurface &&
    Boolean(livePreviewFrameUrl) &&
    !isFluxioControlUrl(livePreviewFrameUrl);
  const showAgentPreviewPanel = agentPreviewWindowOpen && (showMissionAgentChrome || showAgentStartPreviewAction);
  const agentStartRouteMenus = [
    {
      key: "model",
      label: "Model",
      value: selectedModelLabel || routeModelDisplayLabel(selectedRoute.model || "GPT-5.5"),
      selectedValue: String(selectedRoute.model || ""),
      options: asList(routeControls?.routeOptions?.models),
      onSelect: value => routeControls?.onFieldSelect?.("model", value),
    },
    {
      key: "effort",
      label: "Reasoning",
      value: selectedEffortLabel || titleizeToken(selectedRoute.effort || "High"),
      selectedValue: String(selectedRoute.effort || "default").toLowerCase(),
      options: asList(routeControls?.routeOptions?.efforts),
      onSelect: value => routeControls?.onFieldSelect?.("effort", value),
    },
  ];
  const agentStartStorageLabel = String(props.conversationStorageLabel || "").trim();
  const agentStartBackendReady = isLiveBackend && !liveDataStatus?.loading;
  const agentStartStorageReady = Boolean(
    agentStartStorageLabel &&
      !/^(auto|pending|unknown|not reported|missing)$/i.test(agentStartStorageLabel),
  );
  const agentStartRuntimeProofStatusText = String(
    runtimeProofEvidenceStatus || runtimeProofOverallStatus || "",
  ).toLowerCase();
  const agentStartRuntimeProofReady =
    Boolean(runtimeProofCompleteBundle) ||
    /\b(complete|passed|ready|recorded|fresh|covered)\b/.test(agentStartRuntimeProofStatusText);
  const agentStartTargetFolderLabel = String(
    props.workspaceTargetLabel || props.currentProjectLabel || "Choose folder",
  ).trim();
  const agentStartTargetFolderPath = String(props.workspaceTargetPath || "").trim();
  const agentFolderOptions = useMemo(() => {
    const options = [];
    const seen = new Set();
    const addOption = option => {
      const normalized = buildReferenceFolderOption(option);
      if (!normalized) return;
      const key = normalized.workspaceId || normalized.path || normalized.label;
      if (!key || seen.has(key)) return;
      seen.add(key);
      options.push(normalized);
    };
    addOption({
      label: agentStartTargetFolderLabel,
      path: agentStartTargetFolderPath,
      workspaceId: props.selectedWorkspaceId,
    });
    asList(props.workspaceFolders).forEach(addOption);
    sortLiveBuilderRows(builderRows).forEach(row => addOption({
      label: row?.workspaceName || row?.folderLabel,
      path: row?.workspacePath || row?.rootPath,
      workspaceId: row?.workspaceId,
    }));
    return options.slice(0, 6);
  }, [
    agentStartTargetFolderLabel,
    agentStartTargetFolderPath,
    builderRows,
    props.selectedWorkspaceId,
    props.workspaceFolders,
  ]);
  const showAgentStartSettingsAction = !isLiveBackend || !agentStartStorageReady;
  const showAgentStartCompleteProofAction = runtimeProofCompleteBundleCanOpen;
  const showAgentStartRuntimeProofAction =
    !agentStartRuntimeProofReady && Boolean(runtimeProofNextCommandAvailable || onRuntimeProofRefresh);
  const agentStartStatusLine = [
    agentStartBackendReady ? "Connected" : "Refreshing",
    agentStartStorageReady ? `Storage ${agentStartStorageLabel}` : "Storage auto",
    runtimeProofBusy
      ? "Proof running"
      : agentStartRuntimeProofReady
        ? "Proof ready"
        : runtimeProofNextCommandLabel || "Proof after launch",
  ].filter(Boolean).join(" · ");
  const agentStartActionChips = [
    {
      id: "slash-goal",
      label: "Slash goal",
      detail: "Write and run one objective",
      Icon: WandSparkles,
      action: "agent:start-slash-goal",
    },
    {
      id: "launch",
      label: "Launch mission",
      detail: "Run with proof",
      Icon: Play,
      action: "launch:mission",
      payload: { sourceSurface: "agent" },
    },
    {
      id: "target-folder",
      label: "Add folder",
      detail: agentStartTargetFolderPath ? agentStartTargetFolderLabel : "Local or NAS",
      Icon: FolderOpen,
      action: "browser:browse-folder",
      payload: { sourceSurface: "agent" },
      title: agentStartTargetFolderPath || "Choose the local or NAS folder for this mission",
    },
    {
      id: "model-collection",
      label: "Model collection",
      detail: "Compare model outputs",
      Icon: Database,
      action: "agent:launch-model-collection",
    },
    {
      id: "skills",
      label: "Use skill",
      detail: "Attach a workflow",
      Icon: Sparkles,
      action: "composer:plus:skill",
    },
    showAgentStartCompleteProofAction
      ? {
          id: "proof",
          label: "Open proof",
          detail: "Review latest run",
          Icon: CheckCircle2,
          action: "agent:open-current-mission",
          payload: { missionId: runtimeProofCompleteBundleMissionId },
        }
      : null,
    showAgentStartSettingsAction
      ? {
          id: "settings",
          label: "Settings",
          detail: "Review setup",
          Icon: Settings,
          action: "composer:plus:runtime",
        }
      : null,
    showAgentStartRuntimeProofAction
      ? {
          id: "runtime-proof",
          label: runtimeProofNextCommandAvailable ? "Run output" : "Refresh output",
          detail: runtimeProofNextCommandLabel || "Runtime evidence",
          Icon: RefreshCw,
          action: runtimeProofNextCommandAvailable ? "agent:start-runtime-proof" : "agent:refresh-runtime-proof",
          disabled: runtimeProofBusy || (!runtimeProofNextCommandAvailable && !onRuntimeProofRefresh),
        }
      : null,
  ].filter(Boolean);
  const selectAgentMessage = useCallback(messageKey => {
    const normalizedMessageKey = String(messageKey || "").trim();
    if (!normalizedMessageKey.trim()) return;
    if (isLiveBackend && !selectableMessageKeySet.has(normalizedMessageKey)) return;
    setAgentPreviewWindowOpenPersisted(false);
    manualMessageSelectionRef.current = true;
    manualSelectedMessageKeyRef.current = normalizedMessageKey;
    flushSync(() => {
      setSelectedMessageId(normalizedMessageKey);
    });
  }, [isLiveBackend, selectableMessageKeySet, setAgentPreviewWindowOpenPersisted]);
  const openAgentPreviewWindow = useCallback(() => {
    manualMessageSelectionRef.current = false;
    manualSelectedMessageKeyRef.current = "";
    setSelectedMessageId("");
    setAgentPreviewWindowOpenPersisted(true);
    window.requestAnimationFrame(() => {
      agentPreviewPanelRef.current?.scrollIntoView?.({ block: "start", behavior: "smooth" });
    });
  }, [setAgentPreviewWindowOpenPersisted]);
  useEffect(() => {
    if (
      Number(props.agentPreviewRequestKey || 0) > 0 ||
      ["browser", "workbench"].includes(props.requestedSurface)
    ) {
      openAgentPreviewWindow();
      if (Number(props.agentPreviewRequestKey || 0) > 0) {
        props.onAgentPreviewRequestHandled?.();
      }
    }
  }, [
    openAgentPreviewWindow,
    props.agentPreviewRequestKey,
    props.onAgentPreviewRequestHandled,
    props.requestedSurface,
  ]);
  const bindAgentThreadRef = useCallback(node => {
    if (agentThreadNativeCleanupRef.current) {
      agentThreadNativeCleanupRef.current();
      agentThreadNativeCleanupRef.current = null;
    }
    agentThreadRef.current = node;
    if (!node || !isLiveBackend) return;
    const selectFromDomEvent = event => {
      const row = event.target?.closest?.('[data-agent-message-key][data-message-zone="thread"]');
      if (!row || !node.contains(row)) return;
      const messageKey = row.getAttribute("data-agent-message-key");
      if (!messageKey) return;
      node.setAttribute("data-live-agent-native-selected-key", messageKey);
      window.__fluxioAgentThreadNativeSelectCount = Number(window.__fluxioAgentThreadNativeSelectCount || 0) + 1;
      selectAgentMessage(messageKey);
    };
    const selectFromDomKey = event => {
      if (event.key !== "Enter" && event.key !== " ") return;
      const row = event.target?.closest?.('[data-agent-message-key][data-message-zone="thread"]');
      if (!row || !node.contains(row)) return;
      const messageKey = row.getAttribute("data-agent-message-key");
      if (!messageKey) return;
      event.preventDefault();
      node.setAttribute("data-live-agent-native-selected-key", messageKey);
      window.__fluxioAgentThreadNativeSelectCount = Number(window.__fluxioAgentThreadNativeSelectCount || 0) + 1;
      selectAgentMessage(messageKey);
    };
    node.addEventListener("click", selectFromDomEvent, true);
    node.addEventListener("pointerdown", selectFromDomEvent, true);
    node.addEventListener("keydown", selectFromDomKey, true);
    agentThreadNativeCleanupRef.current = () => {
      node.removeEventListener("click", selectFromDomEvent, true);
      node.removeEventListener("pointerdown", selectFromDomEvent, true);
      node.removeEventListener("keydown", selectFromDomKey, true);
    };
  }, [isLiveBackend, selectAgentMessage]);
  useEffect(() => () => {
    if (agentThreadNativeCleanupRef.current) {
      agentThreadNativeCleanupRef.current();
      agentThreadNativeCleanupRef.current = null;
    }
  }, []);
  const selectDiagnosticMessage = useCallback(messageKey => {
    const normalizedMessageKey = String(messageKey || "").trim();
    if (!normalizedMessageKey) return;
    if (isLiveBackend && !diagnosticMessageEntries.some(entry => entry.key === normalizedMessageKey)) return;
    setSelectedDiagnosticMessageId(normalizedMessageKey);
  }, [diagnosticMessageEntries, isLiveBackend]);
  const handleAgentMessageKeyDown = useCallback((event, messageKey) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      selectAgentMessage(messageKey);
    }
  }, [selectAgentMessage]);
  const handleAgentThreadMessageSelectionEvent = useCallback(event => {
    const row = event.target?.closest?.('[data-agent-message-key][data-message-zone="thread"]');
    if (!row || !event.currentTarget?.contains?.(row)) return;
    const messageKey = row.getAttribute("data-agent-message-key");
    if (messageKey) selectAgentMessage(messageKey);
  }, [selectAgentMessage]);
  const handleAgentThreadMessageKeyDownCapture = useCallback(event => {
    if (event.key !== "Enter" && event.key !== " ") return;
    const row = event.target?.closest?.('[data-agent-message-key][data-message-zone="thread"]');
    if (!row || !event.currentTarget?.contains?.(row)) return;
    const messageKey = row.getAttribute("data-agent-message-key");
    if (!messageKey) return;
    event.preventDefault();
    selectAgentMessage(messageKey);
  }, [selectAgentMessage]);
  useEffect(() => {
    if (!isLiveBackend) return undefined;
    const node = agentThreadRef.current;
    if (!node) return undefined;
    const selectFromDomEvent = event => {
      const row = event.target?.closest?.('[data-agent-message-key][data-message-zone="thread"]');
      if (!row || !node.contains(row)) return;
      const messageKey = row.getAttribute("data-agent-message-key");
      if (messageKey) selectAgentMessage(messageKey);
    };
    const selectFromDomKey = event => {
      if (event.key !== "Enter" && event.key !== " ") return;
      const row = event.target?.closest?.('[data-agent-message-key][data-message-zone="thread"]');
      if (!row || !node.contains(row)) return;
      const messageKey = row.getAttribute("data-agent-message-key");
      if (!messageKey) return;
      event.preventDefault();
      selectAgentMessage(messageKey);
    };
    node.addEventListener("click", selectFromDomEvent, true);
    node.addEventListener("pointerdown", selectFromDomEvent, true);
    node.addEventListener("keydown", selectFromDomKey, true);
    return () => {
      node.removeEventListener("click", selectFromDomEvent, true);
      node.removeEventListener("pointerdown", selectFromDomEvent, true);
      node.removeEventListener("keydown", selectFromDomKey, true);
    };
  }, [isLiveBackend, selectAgentMessage]);
  const handleDiagnosticMessageKeyDown = useCallback((event, messageKey) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      selectDiagnosticMessage(messageKey);
    }
  }, [selectDiagnosticMessage]);
  const handleLiveLaneControl = useCallback(async (lane, control) => {
    const laneWithMission = {
      ...lane,
      missionId: lane?.missionId || workbenchState?.missionId || "",
    };
    setLocalLaneControlReceipt(buildLaneControlReceiptView(laneWithMission, control, null, "pending"));
    try {
      const response = await fluxioAction(
        onRequestAction,
        `agent:lane:${control?.action || control?.id || "inspect"}`,
        { lane: laneWithMission, control },
      );
      const durableReceipt = response?.laneControlReceipt || response?.receipt || null;
      if (durableReceipt) {
        setLocalLaneControlReceipt(buildLaneControlReceiptView(laneWithMission, control, durableReceipt, "recorded"));
      }
    } catch (error) {
      setLocalLaneControlReceipt(current => {
        const baseline = current || buildLaneControlReceiptView(laneWithMission, control, null, "error");
        return {
          ...baseline,
          status: "error",
          detail: `Lane control receipt failed: ${error}`,
          stateMutationProof: {
            ...baseline.stateMutationProof,
            field: "mission.state.current_runtime_lane",
            after: String(laneWithMission.role || laneWithMission.label || "lane").toLowerCase(),
            observedAfterWrite: false,
          },
        };
      });
    }
  }, [buildLaneControlReceiptView, onRequestAction, workbenchState?.missionId]);
  return (
    <div
      className="fluxos-agent-grid"
      data-agent-clarity-mode={normalizedAgentClarityMode}
      data-agent-focus-contract="agent-live-dialogue-first"
      data-agent-conversation-mode={agentConversationMode}
      data-agent-notifications-open={agentNotificationPanelOpen ? "true" : "false"}
      data-agent-preview-open={showAgentPreviewPanel && agentPreviewWindowOpen ? "true" : "false"}
      data-agent-start-surface={showAgentStartSurface ? "true" : "false"}
    >
      <section className="fluxos-agent-main">
        <div className="fluxos-section-head">
          <span>{agentChatMode ? "Chat" : "Agent Live"}</span>
          <strong>{isLiveBackend ? agentChatMode ? "Neyvia conversation" : workbenchState?.missionTitle || "Live NAS run state" : "Reproduce Fluxio UI and prepare merge"}</strong>
          {isLiveBackend ? (
            <div className="fluxos-agent-route-pills" aria-label="Agent route" aria-hidden={agentFocusMode ? "true" : "false"}>
              {agentHeaderRouteRows.length ? (
                agentHeaderRouteRows.map(route => (
                  <span
                    className={`mini-pill muted ${route.role === "executor" ? "agent-route-executor" : ""}`.trim()}
                    data-agent-mission-route-role={route.role}
                    key={`agent-route-${route.role}-${route.provider}-${route.model}`}
                  >
                    {route.label}
                  </span>
                ))
              ) : (
                <>
                  <span className="mini-pill muted">{agentLiveRouteStatus}</span>
                  <span className="mini-pill muted">Route not reported</span>
                </>
              )}
            </div>
          ) : null}
          {isLiveBackend ? (
            <div className="fluxos-builder-clarity-switch" aria-label="Agent clarity mode" data-agent-clarity-switch="true">
              <button
                className={agentFocusMode ? "active" : ""}
                onClick={() => setLiveAgentClarityMode("focus")}
                type="button"
              >
                Live
              </button>
              <button
                className={!agentFocusMode ? "active" : ""}
                onClick={() => setLiveAgentClarityMode("full")}
                type="button"
              >
                Details
              </button>
            </div>
          ) : null}
        </div>
        {/*
          Agent Live reads the shared mission projection — the same records
          Builder shows — and acts on how the user arrived from Builder: it
          focuses the dated event that was clicked, or opens the artifact that
          was sent here to be exercised.
        */}
        {!agentChatMode && (workbenchState?.missionId || "") ? (
          <NeyviaAgentLivePanel
            missionId={workbenchState?.missionId || ""}
            onReturnToBuilder={handoff => onSetSurface?.(handoff?.surface || "builder")}
          />
        ) : null}
        {isLiveBackend && showMissionAgentChrome && agentFocusMode ? (
          <section className="fluxos-agent-run-summary" data-agent-run-summary="true">
            <div className="fluxos-agent-run-summary-copy">
              <span data-agent-run-status={String(missionStatus || "").toLowerCase()}>{missionStatus}</span>
              <strong>{workbenchState?.missionTitle || "Live NAS mission"}</strong>
              <p>{workbenchState?.progress?.nextAction || liveProofNextAction || "Waiting for the next live mission update."}</p>
            </div>
            <div className="fluxos-agent-run-summary-meta" aria-label="Current Agent route">
              <span><Bot aria-hidden="true" size={14} />{`Current agent · ${currentAgentRole}`}</span>
              <span>{currentAgentModel || agentLiveRouteStatus}</span>
              <span>{progressLabel}</span>
            </div>
          </section>
        ) : null}
        {showAgentStartSurface ? (
          <section className="fluxos-agent-start-surface" data-agent-chatgpt-start="true">
            <NeyviaEmptyLauncher
              onNewChat={() => props.onCreateNeyviaConversation?.("chat")}
              onNewOrchestration={() => {
                props.onClearNeyviaConversation?.();
                onSetSurface?.("builder");
              }}
              onOpenPanel={props.onOpenNeyviaPanel}
              onRequestAction={onRequestAction}
              showPackLaunchers={false}
              showTutorialCue={false}
            />
            <FluxioComposer
              activeCommentTarget={props.activeCommentTarget}
              conversationStorageLabel={props.conversationStorageLabel}
              agentTurnModeLabel={props.agentTurnModeLabel}
              draft={draft}
              onAttach={onAttach}
              onChangeDraft={onChangeDraft}
              onDictation={onDictation}
              onRequestAction={onRequestAction}
              onSubmit={onIdleSubmit}
              placeholder="Message Neyvia..."
              folderLabel={agentStartTargetFolderLabel}
              folderPath={agentStartTargetFolderPath}
              folderOptions={agentFolderOptions}
              streaming={agentComposeStreaming}
              inlineRouteMenus={agentStartRouteMenus}
              hiddenPlusActionIds={["composer:plus:preview", "composer:plus:browser", "composer:plus:runtime", "composer:plus:model", "composer:plus:thinking"]}
              showModeStorageControls={false}
            />
          </section>
        ) : null}
        {showMissionAgentChrome && !agentFocusMode ? (
        <LiveOperationsBrief
          activeRows={[]}
          liveDataStatus={liveDataStatus}
          onOpenAgent={() => onRequestAction?.("agent:open-current-mission", { missionId: workbenchState?.missionId })}
          onOpenNotifications={openAgentNotificationPanel}
          onOpenQueue={() => onRequestAction?.("builder:open-project-queue")}
          projectProgressHistory={props.projectProgressHistory}
          threadRows={threadMessages}
          workbenchState={workbenchState}
        />
        ) : null}
        {isLiveBackend && showMissionAgentChrome && !agentFocusMode ? (
          <section className="fluxos-agent-notification-rail" aria-label="Live Agent notification controls" data-live-agent-notification-rail="true">
            <div className="fluxos-thread-head">
              <span>Live notifications</span>
              <strong
                data-notification-count-label="true"
                data-notification-total-count={Number(liveDataStatus?.notificationCount || 0)}
                data-notification-visible-count={liveAgentNotificationRows.length}
              >
                {Number(liveDataStatus?.notificationCount || 0) && Number(liveDataStatus.notificationCount || 0) !== liveAgentNotificationRows.length
                  ? `${liveAgentNotificationRows.length} visible of ${Number(liveDataStatus.notificationCount || 0)}`
                  : `${liveAgentNotificationRows.length} visible`}
              </strong>
            </div>
            <div className="fluxos-agent-notification-actions" data-notification-actions-toolbar="true">
              <button
                data-notification-clear-all="true"
                disabled={liveAgentNotificationRows.length === 0}
                onClick={clearAgentNotifications}
                type="button"
              >
                Mark as read
              </button>
              <button
                data-notification-restore-dismissed="true"
                disabled={agentDismissedNotificationIds.size === 0}
                onClick={restoreAgentNotifications}
                type="button"
              >
                {agentDismissedNotificationIds.size > 0 ? "Restore dismissed" : "Nothing dismissed"}
              </button>
              {agentFocusMode ? (
                <button
                  data-live-agent-notification-close="true"
                  disabled={!agentNotificationPanelOpen}
                  onClick={() => setAgentNotificationPanelOpen(false)}
                  type="button"
                >
                  Close panel
                </button>
              ) : null}
              <button data-live-agent-notification-open-all="true" onClick={openAgentNotificationPanel} type="button">
                All notifications
              </button>
            </div>
            {liveAgentNotificationRows.length ? (
              <div className="fluxos-agent-notification-list">
                {liveAgentNotificationRows.map(({ item, id }) => {
                  const missionId = item?.missionId || item?.mission_id || "";
                  const notificationKindRaw = item?.kind || item?.type || "mission update";
                  const notificationKindLabel = notificationKindDisplayLabel(notificationKindRaw);
                  const rawTitle = firstMeaningfulNotificationLine(item) || item?.title || item?.headline || "Live mission update";
                  const rawDetail = item?.agentMessage || item?.detail || item?.message || item?.summary || "Live NAS notification.";
                  const title = notificationDisplayText(rawTitle);
                  const detail = notificationDisplayText(rawDetail);
                  const showDetail = Boolean(detail.trim() && detail.trim() !== title.trim());
                  const notificationTimestampRaw = item?.createdAt || item?.timestamp || item?.time || "";
                  const notificationTimestampLabel = notificationTimestampDisplayLabel(notificationTimestampRaw);
                  return (
                    <article
                      data-notification-card="true"
                      data-notification-detail-visible={showDetail ? "true" : "false"}
                      data-notification-display-detail={detail}
                      data-notification-display-title={title}
                      data-notification-kind-label={notificationKindLabel}
                      data-notification-kind-raw={String(notificationKindRaw || "")}
                      data-notification-raw-detail={String(rawDetail || "")}
                      data-notification-raw-title={String(rawTitle || "")}
                      data-notification-time-label={notificationTimestampLabel}
                      data-notification-time-raw={String(notificationTimestampRaw || "")}
                      key={id}
                    >
                      <div>
                        <span>{notificationKindLabel}</span>
                        <strong>{title}</strong>
                        {showDetail ? <p>{detail}</p> : null}
                        <small>{notificationTimestampLabel || (missionId ? `Mission ${missionId}` : "Live NAS")}</small>
                      </div>
                      <div data-notification-card-actions="true">
                        <button
                          data-notification-open-mission="true"
                          disabled={!missionId}
                          onClick={() => missionId && onSelectFlow?.(missionId)}
                          type="button"
                        >
                          Open mission
                        </button>
                        <button
                          data-notification-dismiss-inline="true"
                          onClick={() => dismissAgentNotification(id)}
                          type="button"
                        >
                          Dismiss update
                        </button>
                      </div>
                    </article>
                  );
                })}
              </div>
            ) : (
              <article className="fluxos-flow-empty">
                <span>Live data only</span>
                <strong>No visible notifications</strong>
                <p>Agent is connected to live NAS data; dismissed updates can be restored above.</p>
              </article>
            )}
          </section>
        ) : null}
        {isLiveBackend && showMissionAgentChrome && !agentFocusMode ? (
          <div
            aria-atomic="true"
            aria-label="Mission progress"
            aria-live="polite"
            className="fluxos-agent-progress"
            role="status"
          >
            <div>
              <span>{missionStatus}</span>
              <strong>{progressLabel}</strong>
              {workbenchState?.progress?.nextAction ? <p>{workbenchState.progress.nextAction}</p> : null}
            </div>
            {progressValue == null ? (
              <em>No live percentage returned</em>
            ) : (
              <i style={{ "--progress": `${progressValue}%` }} />
            )}
          </div>
        ) : null}
        {isLiveBackend && showMissionAgentChrome && !agentFocusMode ? (
          <section
            aria-label="Agent Live mission portal"
            className="fluxos-agent-mission-portal fluxos-agent-thread-first-band"
            data-live-agent-thread-first-band="true"
            data-live-agent-mission-portal="true"
            data-live-agent-coop-slots={String(liveMissionPortalSlots.length)}
          >
            <div className="fluxos-agent-portal-beam" aria-hidden="true">
              <i />
              <i />
              <i />
            </div>
            <div className="fluxos-agent-thread-first-copy fluxos-agent-portal-copy">
              <span>Mission portal</span>
              <strong>{liveMissionPortalObjective}</strong>
              <p>{workbenchState?.progress?.nextAction || "Enter the chamber, assign the lanes, then keep proof in the drawers until needed."}</p>
              <div className="fluxos-agent-portal-meta" aria-label="Mission portal state">
                <em>{liveMissionPortalRuntime}</em>
                <em>{liveMissionPortalState}</em>
                <em>{liveMissionPortalProgress}</em>
              </div>
            </div>
            <div className="fluxos-agent-coop-slots" aria-label="Four-player co-op mission roles" data-live-agent-coop-roles="true">
              {liveMissionPortalSlots.map(slot => (
                <article
                  className={slot.connected ? "connected" : "waiting"}
                  data-live-agent-coop-slot={slot.id}
                  data-live-agent-coop-slot-connected={slot.connected ? "true" : "false"}
                  key={`agent-coop-slot-${slot.id}`}
                  title={slot.event}
                >
                  <span>{slot.state}</span>
                  <strong>{slot.label}</strong>
                  <small>{slot.route}</small>
                </article>
              ))}
            </div>
            <div
              aria-label="Agent first-view live proof path"
              className="fluxos-agent-first-view-path"
              data-live-agent-first-view-path="true"
              data-live-agent-first-view-path-artifacts={String(liveFirstViewProofArtifactCount)}
            >
              {liveAgentFirstViewPathRows.map(row => (
                <article
                  data-live-agent-first-view-next-action={row.id === "next" ? "true" : undefined}
                  data-live-agent-first-view-path-row={row.id}
                  data-live-agent-first-view-path-raw-value={row.rawValue || row.value}
                  key={`agent-first-view-path-${row.id}`}
                  title={row.detail}
                >
                  <span>{row.id === "thread" ? "Activity" : row.label}</span>
                  <strong>{row.value}</strong>
                  <small>{row.detail}</small>
                </article>
              ))}
            </div>
            <div className="fluxos-agent-thread-first-metrics" aria-label="Live Agent thread metrics">
              {liveThreadFirstStats.map(([label, value, detail]) => (
                <article key={`agent-thread-first-${label}`}>
                  <span>{label}</span>
                  <strong>{value}</strong>
                  <small>{detail}</small>
                </article>
              ))}
            </div>
            <div
              aria-label="Agent Live mission actions"
              className="fluxos-agent-thread-first-actions"
              data-live-agent-command-actions="true"
            >
              {selectedMissionProofOverride ? (
                <button
                  data-live-agent-action="repair-verification"
                  data-live-agent-proof-repair-action="true"
                  onClick={() =>
                    onRequestAction?.("mission:repair-verification", {
                      missionId: workbenchState?.missionId,
                      launchAsync: true,
                    })
                  }
                  type="button"
                >
                  Repair proof
                </button>
              ) : (
                <button
                  data-live-agent-action="continue"
                  data-live-agent-proof-repair-action="false"
                  onClick={() => onRequestAction?.("agent:continue-prefill")}
                  type="button"
                >
                  Continue
                </button>
              )}
              <button
                data-live-agent-action="modify"
                onClick={() => onRequestAction?.("run:modify")}
                type="button"
              >
                Modify
              </button>
              <button
                data-live-agent-action="launch"
                data-live-agent-launch-action="true"
                onClick={() => onRequestAction?.("launch:mission", { sourceSurface: "agent" })}
                type="button"
              >
                Launch
              </button>
              <button
                data-live-agent-action="verify"
                onClick={() => {
                  setLiveAgentClarityMode("full");
                  onRequestAction?.("run:proof");
                }}
                type="button"
              >
                Verify
              </button>
              <button
                data-live-agent-action="summarize"
                onClick={() => onRequestAction?.("run:summarize")}
                type="button"
              >
                Summarize
              </button>
              <button
                data-live-agent-action="preview"
                data-live-agent-preview-button="true"
                aria-expanded={agentPreviewWindowOpen ? "true" : "false"}
                onClick={openAgentPreviewWindow}
                title={livePreviewActionUrl ? "Open the live preview window inside Agent" : "Open the Agent preview window; no fake preview is rendered until a real target exists"}
                type="button"
              >
                Preview
              </button>
            </div>
            <div
              className={cx("fluxos-agent-runtime-proof-actions", `tone-${selectedMissionProofOverride?.tone || runtimeProofLatest?.tone || "neutral"}`)}
              data-runtime-proof-actions="true"
              data-runtime-proof-status={selectedMissionProofOverride?.status || runtimeProofOverallStatus}
              data-selected-mission-proof-override={selectedMissionProofOverride ? "true" : "false"}
              data-runtime-proof-updated-at={runtimeProofLastChecked || runtimeProofStatus?.checkedAt || ""}
              data-runtime-proof-run-in-progress={runtimeProofBackendRunInProgress ? "true" : "false"}
              data-runtime-proof-lock-runtime={runtimeProofLockRuntime}
            >
              <div className="fluxos-agent-runtime-proof-copy">
              <span>Run output</span>
                <strong
                  data-runtime-proof-headline="true"
                  data-runtime-proof-raw-headline={selectedMissionProofOverride?.headline || runtimeProofHeadline}
                >
                  {runtimeProofHeadlineDisplayLine(selectedMissionProofOverride?.headline || runtimeProofHeadline)}
                </strong>
                <small>
                  {runtimeProofLastChecked || runtimeProofStatus?.checkedAt
                    ? `Updated · ${timestampLabel(runtimeProofLastChecked || runtimeProofStatus?.checkedAt)}`
                    : "Waiting for verifier status"}
                </small>
                {selectedMissionProofOverride?.receiptLine || runtimeProofRefreshReceiptLine ? (
                  <small
                    className="fluxos-agent-runtime-proof-refresh-receipt"
                    data-runtime-proof-refresh-receipt="true"
                    data-runtime-proof-refresh-state={selectedMissionProofOverride?.receiptState || runtimeProofRefreshReceiptState}
                    title={selectedMissionProofOverride?.title || runtimeProofRefreshReceiptTitle || runtimeProofRefreshReceiptLine}
                  >
                    Refreshed · {selectedMissionProofOverride?.receiptLine || runtimeProofRefreshReceiptLine}
                  </small>
                ) : null}
                {runtimeProofLockLine ? (
                  <small
                    data-runtime-proof-lock="true"
                    data-runtime-proof-lock-status={runtimeProofRunLock?.status || "running"}
                    title={runtimeProofRunLock?.lockPath || runtimeProofLockLine}
                  >
                    {runtimeProofLockLine}
                  </small>
                ) : null}
                {selectedMissionProofOverride?.evidenceLine || runtimeProofEvidenceLine ? (
                  <small data-runtime-proof-evidence-status={selectedMissionProofOverride?.evidenceStatus || runtimeProofEvidenceStatus}>
                    {selectedMissionProofOverride?.evidenceLine || runtimeProofEvidenceLine}
                  </small>
                ) : null}
                {!selectedMissionProofOverride && runtimeProofChecklistDisplay ? (
                  <small
                    data-runtime-proof-checklist-summary="true"
                    data-runtime-proof-checklist-missing={String(runtimeProofEvidenceChecklist?.missingCount || 0)}
                    data-runtime-proof-checklist-raw-summary={runtimeProofChecklistSummary}
                    title={runtimeProofChecklistSummary}
                  >
                    {runtimeProofChecklistDisplay}
                  </small>
                ) : null}
                {!selectedMissionProofOverride && runtimeProofChecklistNextMissingLabel ? (
                  <small
                    data-runtime-proof-checklist-next={String(runtimeProofChecklistNextMissing?.id || "")}
                    title={runtimeProofChecklistNextMissing?.nextAction || runtimeProofChecklistNextMissingLabel}
                  >
                    Next missing: {runtimeProofChecklistNextMissingLabel}
                  </small>
                ) : null}
                {!selectedMissionProofOverride && runtimeProofTranscriptLine ? (
                  <small
                    data-runtime-proof-transcript-raw-line={runtimeProofTranscriptLine}
                    data-runtime-proof-transcript-source={runtimeProofTranscriptSource}
                    title={runtimeProofTranscriptReceipt?.sourceDetail || runtimeProofTranscriptDisplay}
                  >
                    {runtimeProofTranscriptDisplay}
                  </small>
                ) : null}
                {!selectedMissionProofOverride && runtimeProofTranscriptCoverageLine ? (
                  <small
                    data-runtime-proof-transcript-coverage="true"
                    data-runtime-proof-transcript-coverage-status={runtimeProofTranscriptCoverageStatus}
                    title={runtimeProofTranscriptCoverageLine}
                  >
                    Transcript coverage: {runtimeProofTranscriptCoverageLine}
                  </small>
                ) : null}
                {runtimeProofCompleteBundleLine ? (
                  <small
                    data-runtime-proof-complete-bundle="true"
                    title={runtimeProofCompleteBundleReportPath}
                  >
                    {runtimeProofCompleteBundleLine}
                  </small>
                ) : null}
                {runtimeProofNextCommandAvailable ? (
                  <small
                    data-runtime-proof-next-command="true"
                    data-runtime-proof-next-runtime={runtimeProofNextCommandRuntime}
                    data-runtime-proof-next-with-browser={runtimeProofNextCommandWithBrowser ? "true" : "false"}
                    title={runtimeProofNextCommandLine || runtimeProofNextCommandReason}
                  >
                    Next run · {runtimeProofNextCommandLabel}
                  </small>
                ) : null}
                {runtimeProofOpenClawDetail ? (
                  <small data-runtime-proof-openclaw-detail="true" title={runtimeProofOpenClawDetail}>
                    OpenClaw: {runtimeProofOpenClawDetail}
                  </small>
                ) : null}
                {!selectedMissionProofOverride && runtimeProofChecklistItems.length > 0 ? (
                  <div
                    aria-label="Runtime proof evidence checklist"
                    className="fluxos-agent-runtime-proof-checklist"
                    data-runtime-proof-checklist="true"
                    data-runtime-proof-checklist-status={runtimeProofEvidenceChecklist?.status || runtimeProofEvidenceStatus}
                  >
                    {runtimeProofChecklistItems.map(item => {
                      const itemId = String(item?.id || item?.label || "proof-item");
                      const checklistItemLabel = runtimeProofChecklistItemLabel(item, itemId);
                      const passed = Boolean(item?.passed);
                      const bridgeProofSource = String(item?.source || "") === "preview-bridge-proof";
                      const bridgeProofStatus = String(item?.bridgeProofStatus || "");
                      const bridgeProofTitle = [
                        bridgeProofStatus ? `Preview bridge ${bridgeProofStatus}` : "Preview bridge proof",
                        item?.originalScreenshotKey ? `screenshot ${item.originalScreenshotKey}` : "",
                        item?.bridgeProofPath || "",
                      ].filter(Boolean).join(" · ");
                      return (
                        <article
                          className={passed ? "passed" : "missing"}
                          data-runtime-proof-bridge-proof={bridgeProofSource ? "true" : "false"}
                          data-runtime-proof-bridge-status={bridgeProofStatus}
                          data-runtime-proof-checklist-item={itemId}
                          data-runtime-proof-checklist-item-source={String(item?.source || "")}
                          data-runtime-proof-checklist-item-status={item?.status || (passed ? "attached" : "missing")}
                          key={itemId}
                          title={item?.nextAction || checklistItemLabel}
                        >
                          <em>{checklistItemLabel}</em>
                          <span aria-hidden="true" className="fluxos-agent-runtime-proof-checklist-separator">
                            ·
                          </span>
                          <b>{passed ? "Included" : "Missing"}</b>
                          {bridgeProofSource ? (
                            <small data-runtime-proof-bridge-proof-source="true" title={bridgeProofTitle}>
                              via Preview bridge
                            </small>
                          ) : null}
                        </article>
                      );
                    })}
                  </div>
                ) : null}
                {!selectedMissionProofOverride && runtimeProofTranscriptCoverageRows.length > 0 ? (
                  <div
                    aria-label="Runtime transcript coverage"
                    className="fluxos-agent-runtime-proof-coverage"
                    data-runtime-proof-transcript-coverage-rows="true"
                    data-runtime-proof-transcript-real-count={String(runtimeProofTranscriptCoverage?.realRuntimeCount || 0)}
                    data-runtime-proof-transcript-required-count={String(runtimeProofTranscriptCoverage?.requiredRuntimeCount || 0)}
                  >
                    {runtimeProofTranscriptCoverageRows.map(row => {
                      const runtimeId = String(row?.runtime || row?.label || "runtime");
                      const covered = Boolean(row?.realRuntimeOutput);
                      const fresh = Boolean(row?.freshRuntimeOutput);
                      const blocked = Boolean(row?.blocked);
                      const state = fresh ? "fresh" : covered ? "covered" : blocked ? "blocked" : "missing";
                      return (
                        <article
                          className={state}
                          data-runtime-proof-transcript-coverage-runtime={runtimeId}
                          data-runtime-proof-transcript-coverage-status={row?.status || state}
                          key={`runtime-proof-coverage-${runtimeId}`}
                          title={row?.summaryLine || row?.blocker || row?.status || runtimeId}
                        >
                          <b>{row?.label || titleizeToken(runtimeId)}</b>
                          <em>{fresh ? "Fresh transcript" : covered ? "Real transcript" : blocked ? "Blocked" : "Missing"}</em>
                        </article>
                      );
                    })}
                  </div>
                ) : null}
              </div>
              <div className="fluxos-agent-runtime-proof-buttons">
                {[
                  { id: "hermes", label: "Hermes", Icon: SquareTerminal },
                  { id: "openclaw", label: "OpenClaw", Icon: SquareTerminal },
                  { id: "mixed", label: "Mixed", Icon: Grid2x2 },
                ].map(({ id, label, Icon }) => {
                  const proof = runtimeProofById.get(id) || {};
                  const running = runtimeProofRunning === id;
                  const proofDetail = proof.diagnosticSummary || proof.blocker || proof.headline || "";
                    const proofEvidenceComplete = Boolean(
                      proof?.proofEvidenceHealth?.allEvidenceAttached || proof?.evidenceStatus === "complete",
                    );
                    const proofButtonStatusLabel = selectedMissionProofOverride && proofEvidenceComplete
                      ? "Other proof"
                      : proofEvidenceComplete
                      ? "Ready"
                      : runtimeProofActionStatusLabel(proof.status || "missing");
                  return (
                    <button
                      aria-label={`Run ${label} real runtime proof${proofDetail ? `: ${proofDetail}` : ""}`}
                      className={cx("fluxos-agent-runtime-proof-button", `tone-${proof.tone || "neutral"}`, running && "running")}
                      data-runtime-proof-action={id}
                      data-runtime-proof-diagnostic={proof.diagnosticSummary || proof.blocker || ""}
                      data-runtime-proof-fresh={proof.freshRuntimeOutput ? "true" : "false"}
                      data-runtime-proof-recovered={proof.recoveredRuntimeOutput ? "true" : "false"}
                      data-runtime-proof-runtime={id}
                      data-runtime-proof-runtime-status={proof.status || "missing"}
                      data-runtime-proof-evidence-complete={proofEvidenceComplete ? "true" : "false"}
                      data-runtime-proof-disabled-by-lock={runtimeProofBackendRunInProgress ? "true" : "false"}
                      disabled={runtimeProofBusy || !onRuntimeProofRun}
                      key={id}
                      onClick={() => onRuntimeProofRun?.(id)}
                      title={proofDetail || `Run ${label} real runtime proof`}
                      type="button"
                    >
                      <Icon aria-hidden="true" size={14} />
                      <span>{label}</span>
                      <small>{running ? "Running" : proofButtonStatusLabel}</small>
                    </button>
                  );
                })}
                {runtimeProofNextCommandAvailable ? (
                  <button
                    aria-label={`Run next real runtime proof target: ${runtimeProofNextCommandLabel}${runtimeProofNextCommandReason ? `. ${runtimeProofNextCommandReason}` : ""}`}
                    className="fluxos-agent-runtime-proof-button next-target"
                    data-runtime-proof-action="next-command"
                    data-runtime-proof-next-command-button="true"
                    data-runtime-proof-next-command-line={runtimeProofNextCommandLine}
                    data-runtime-proof-next-runtime={runtimeProofNextCommandRuntime}
                    data-runtime-proof-next-with-browser={runtimeProofNextCommandWithBrowser ? "true" : "false"}
                    data-runtime-proof-disabled-by-lock={runtimeProofBackendRunInProgress ? "true" : "false"}
                    disabled={runtimeProofBusy || !onRuntimeProofRun}
                    onClick={() => onRuntimeProofRun?.(runtimeProofNextCommandRuntime, runtimeProofNextCommandPayload)}
                    title={runtimeProofNextCommandLine || runtimeProofNextCommandReason}
                    type="button"
                  >
                    <SquareTerminal aria-hidden="true" size={14} />
                    <span>Run next</span>
                    <small>{runtimeProofNextCommandWithBrowser ? "Browser preview" : titleizeToken(runtimeProofNextCommandRuntime)}</small>
                  </button>
                ) : null}
                {runtimeProofCompleteBundleCanOpen ? (
                  <button
                    aria-label={`Open ready runtime proof bundle: ${runtimeProofCompleteBundleActionLabel}`}
                    className="fluxos-agent-runtime-proof-button complete-proof"
                    data-runtime-proof-action="open-complete-proof"
                    data-runtime-proof-complete-mission-id={runtimeProofCompleteBundleMissionId}
                    disabled={!onSelectFlow}
                    onClick={() => onSelectFlow?.(runtimeProofCompleteBundleMissionId)}
                    title={runtimeProofCompleteBundleReportPath || runtimeProofCompleteBundleActionLabel}
                    type="button"
                  >
                    <CheckCircle2 aria-hidden="true" size={14} />
                    <span>Open proof</span>
                    <small>{runtimeProofCompleteBundleButtonStatusLabel}</small>
                  </button>
                ) : null}
                <button
                  aria-label="Refresh real runtime proof status"
                  className="fluxos-agent-runtime-proof-button refresh"
                  data-runtime-proof-action="refresh"
                  disabled={Boolean(runtimeProofRunning) || !onRuntimeProofRefresh}
                  onClick={() => onRuntimeProofRefresh?.()}
                  type="button"
                >
                  <RefreshCw aria-hidden="true" size={14} />
                  <span>Refresh</span>
                </button>
              </div>
            </div>
          </section>
        ) : null}
        {isLiveBackend && showMissionAgentChrome && !agentFocusMode ? (
          <section
            aria-label="Agent Live thread connection"
            className={`fluxos-agent-live-thread-proof tone-${liveThreadProofTone}`}
            data-agent-live-thread-proof="true"
            data-live-thread-proof-status={liveThreadProof?.status || "missing"}
          >
            <div className="fluxos-agent-live-thread-proof-copy">
              <span>Thread connection</span>
              <strong>{liveThreadProof?.statusLabel || "Waiting for live mission detail"}</strong>
              <p>
                {liveThreadProof?.nextAction ||
                  "This proves the Agent Live panel is attached to the selected mission detail."}
              </p>
            </div>
            <div className="fluxos-agent-live-thread-proof-grid" aria-label="Agent Live connection metrics">
              {liveThreadProofStats.length ? liveThreadProofStats.map(([label, value, detail]) => (
                <article data-agent-live-thread-proof-metric={String(label).toLowerCase()} key={`live-thread-proof-${label}`}>
                  <span>{label}</span>
                  <strong>{value}</strong>
                  <small>{detail}</small>
                </article>
              )) : (
                <article data-agent-live-thread-proof-metric="missing">
                  <span>Live detail</span>
                  <strong>Pending</strong>
                  <small>No mission-detail proof object is attached.</small>
                </article>
              )}
            </div>
          </section>
        ) : null}
        {isLiveBackend && showMissionAgentChrome && !agentFocusMode && runtimeCapabilityItems.length ? (
          <section
            className="fluxos-runtime-capability-strip"
            aria-label="Runtime capability inventory"
            data-runtime-capability-inventory="true"
          >
            {runtimeCapabilityItems.map(item => (
              <article key={item.key || item.label}>
                <span>{titleizeToken(item.runtime || workbenchState?.runtime || "runtime")}</span>
                <strong>{item.label}</strong>
                <small>{titleizeToken(item.status || "available")} · {item.detail}</small>
              </article>
            ))}
          </section>
        ) : null}
        {isLiveBackend && showMissionAgentChrome && !agentFocusMode && priorityConnectedAppItems.length ? (
          <section
            aria-label="Connected app runtime handoff lane"
            className="fluxos-connected-app-quick-lane"
            data-agent-connected-app-quick-lane="true"
          >
            <div>
              <span>App handoff lane</span>
              <strong>Use your apps through Agent runtimes</strong>
            </div>
            <div className="fluxos-connected-app-quick-items">
              {priorityConnectedAppItems.map(row => (
                <article
                  data-agent-connected-app-quick-card="true"
                  data-connected-app-id={row.item.app_id || row.item.id || ""}
                  data-connected-app-manager-role={row.managerRole}
                  data-connected-app-next-action={row.label}
                  data-connected-app-readiness={row.statusLabel}
                  data-connected-app-proof={row.proofLabel}
                  key={`connected-app-quick-${row.item.id || row.item.session_id || row.item.app_id || row.label}`}
                >
                  <span>{row.managerRole}</span>
                  <strong>{row.item.label || row.item.app_name || row.item.app_id || "Connected app"}</strong>
                  <small>{row.aliases ? `Aliases: ${row.aliases}` : "Aliases not reported"}</small>
                  <em data-connected-app-automation-proof="true">
                    {row.proofLabel ? `${row.proofLabel}: ${row.latestSummary}` : row.latestSummary}
                  </em>
                  <small data-connected-app-safe-directions="true">
                    {row.safeDirections.length
                      ? `Safe next: ${row.safeDirections[0]}`
                      : row.skillCandidate
                        ? `Skill route: ${row.skillCandidate}`
                        : `Readiness: ${row.statusLabel}`}
                  </small>
                  {row.startCommand || row.healthUrl ? (
                    <small data-connected-app-execution-truth="true">
                      {row.startCommand ? `Start: ${row.startCommand}` : `Health: ${row.healthUrl}`}
                    </small>
                  ) : null}
                  <div className="fluxos-connected-app-quick-actions">
                    {row.quickActions.map(actionRow => (
                      <button
                        data-agent-connected-app-native-action={actionRow.hookId || actionRow.label}
                        data-agent-connected-app-native-mode={actionRow.mode}
                        key={`${row.item.app_id || row.item.id || row.label}-${actionRow.hookId || actionRow.label}`}
                        onClick={() => (
                          actionRow.mode === "workspace"
                            ? fluxioAction(onRequestAction, "setup:run-action", actionRow.action)
                            : typeof onConnectedAppHandoff === "function"
                            ? onConnectedAppHandoff(row.item, actionRow.mode, actionRow.action)
                            : fluxioAction(onRequestAction, actionRow.mode === "skill" ? "bridge:make-skill" : "bridge:agent-handoff", { session: row.item, action: actionRow.action })
                        )}
                        type="button"
                      >
                        {actionRow.label} · {actionRow.review ? "review" : "ready"}
                      </button>
                    ))}
                  </div>
                </article>
              ))}
            </div>
          </section>
        ) : null}
        {isLiveBackend && showMissionAgentChrome && !agentFocusMode && connectedAppItems.length ? (
          <section
            aria-label="App runtime manager"
            className="fluxos-connected-app-manager"
            data-agent-connected-app-manager="true"
          >
            <div className="fluxos-thread-head">
              <span>App runtime manager</span>
              <strong>{connectedAppItems.length} bridge{connectedAppItems.length === 1 ? "" : "s"}</strong>
            </div>
            <div className="fluxos-connected-app-manager-grid">
              {connectedAppItems.map(item => {
                const nativeActions = asList(item.appNativeActions || item.action_hooks);
                const managerRole = titleizeToken(item.ui_hints?.runtimeManager || item.ui_hints?.bridgeRole || item.bridge_transport || "app manager");
                const nextNativeAction = nativeActions[0];
                const nextActionLabel = nextNativeAction?.label || titleizeToken(nextNativeAction?.hookId || nextNativeAction?.hook_id || "Use in Agent");
                const nextActionReview = Boolean(nextNativeAction?.requiresApproval || nextNativeAction?.requires_approval);
                const appId = item.app_id || item.id || "";
                const latestPayload = item.latest_task_result?.payload || {};
                const startCommand = item.ui_hints?.startCommand || latestPayload.startCommand || "";
                const healthUrl = item.ui_hints?.healthUrl || latestPayload.healthUrl || item.ui_hints?.bridgeHealthUrl || "";
                return (
                <article
                  data-agent-connected-app-card="true"
                  data-connected-app-manager-role={managerRole}
                  data-connected-app-native-action-count={nativeActions.length}
                  data-connected-app-next-action={nextActionLabel}
                  data-connected-app-id={item.app_id || item.id || ""}
                  key={item.id || item.session_id || item.app_id || item.label}
                >
                  <div>
                    <span>{managerRole}</span>
                    <strong>{item.label || item.app_name || item.app_id || "Connected app"}</strong>
                    <p>{item.latestSummary || item.latest_task_result?.resultSummary || "No live context body reported yet."}</p>
                    <p className="fluxos-connected-app-next" data-connected-app-next-action-copy="true">
                      Next: {nextActionLabel} · {nextActionReview ? "review before write" : "ready to draft/run"}
                    </p>
                    {item.contextSummary && item.contextSummary !== item.latestSummary ? (
                      <p>{item.contextSummary}</p>
                    ) : null}
                    <small>{item.statusLabel || `${titleizeToken(item.status || "unknown")} / ${titleizeToken(item.bridge_health || "unknown")}`}</small>
                    {asList(item.ui_hints?.aliases).length ? (
                      <small data-connected-app-aliases="true">Aliases: {asList(item.ui_hints.aliases).slice(0, 5).join(" · ")}</small>
                    ) : null}
                  </div>
                  {nativeActions.length ? (
                    <div className="fluxos-connected-app-hook-list" data-connected-app-native-actions="true">
                      {nativeActions.slice(0, 3).map(action => {
                        const hookId = action?.hookId || action?.hook_id || action?.id || "";
                        const mode = action?.handoffMode || (String(hookId).toLowerCase().includes("skill") ? "skill" : "run");
                        const requiresApproval = Boolean(action?.requiresApproval || action?.requires_approval);
                        return (
                          <button
                            data-agent-connected-app-native-action={hookId || action?.label || "app-action"}
                            data-agent-connected-app-native-mode={mode}
                            key={`${item.id || item.app_id}-${hookId || action?.label}`}
                            onClick={() => (
                              typeof onConnectedAppHandoff === "function"
                                ? onConnectedAppHandoff(item, mode, action)
                                : fluxioAction(onRequestAction, mode === "skill" ? "bridge:make-skill" : "bridge:agent-handoff", { session: item, action })
                            )}
                            type="button"
                          >
                            <strong>{action?.label || titleizeToken(hookId || "App action")}</strong>
                            <span>{requiresApproval ? "Review" : "Ready"} · {titleizeToken(action?.riskLevel || action?.risk_level || "low")}</span>
                          </button>
                        );
                      })}
                    </div>
                  ) : null}
                  <div className="fluxos-connected-app-actions">
                    {startCommand && appId ? (
                      <button
                        data-agent-connected-app-action="start"
                        onClick={() =>
                          fluxioAction(onRequestAction, "setup:run-action", {
                            actionId: `start-${appId}`,
                            label: `Start ${item.app_name || item.label || appId}`,
                            commandSurface: "bridge.start_app",
                            requiresApproval: false,
                          })
                        }
                        type="button"
                      >
                        Start app
                      </button>
                    ) : null}
                    {healthUrl && appId ? (
                      <button
                        data-agent-connected-app-action="health"
                        onClick={() =>
                          fluxioAction(onRequestAction, "setup:run-action", {
                            actionId: `check-${appId}-health`,
                            label: `Check ${item.app_name || item.label || appId} health`,
                            commandSurface: "bridge.app_health",
                            requiresApproval: false,
                          })
                        }
                        type="button"
                      >
                        Check health
                      </button>
                    ) : null}
                    <button
                      data-agent-connected-app-action="use"
                      onClick={() => (
                        typeof onConnectedAppHandoff === "function"
                          ? onConnectedAppHandoff(item, "run")
                          : fluxioAction(onRequestAction, "bridge:agent-handoff", { session: item })
                      )}
                      type="button"
                    >
                      Use in Agent
                    </button>
                    <button
                      data-agent-connected-app-action="skill"
                      onClick={() => (
                        typeof onConnectedAppHandoff === "function"
                          ? onConnectedAppHandoff(item, "skill")
                          : fluxioAction(onRequestAction, "bridge:make-skill", { session: item })
                      )}
                      type="button"
                    >
                      Make skill
                    </button>
                  </div>
                </article>
                );
              })}
            </div>
          </section>
        ) : null}
        {isLiveBackend && showMissionAgentChrome && !agentFocusMode ? (
          <section
            aria-label="Mission evidence brief"
            className="fluxos-agent-proof-brief"
            data-live-agent-no-fallback="true"
            data-live-agent-proof-brief="true"
          >
            <div className="fluxos-agent-proof-brief-copy">
              <span>Mission evidence</span>
              <strong>{selectedEvidenceMessage ? agentMessageDisplayTitle(selectedEvidenceMessage) : workbenchState?.missionTitle || "No selected runtime report"}</strong>
              <p data-live-agent-proof-source="true">{liveProofSourceLabel || "Live source unavailable; no cached proof is rendered."}</p>
            </div>
            <div className="fluxos-agent-proof-brief-metrics" aria-label="Live proof brief metrics">
              {liveProofBriefStats.map(([label, value, detail]) => (
                <article key={`agent-proof-brief-${label}`}>
                  <span>{label}</span>
                  <strong>{value}</strong>
                  <small>{detail}</small>
                </article>
              ))}
            </div>
            <div className="fluxos-agent-proof-brief-next" data-live-agent-next-repair="true">
              <span>{liveProofNextAction ? "Next repair/action" : "No live next action returned"}</span>
              <p>{liveProofNextAction || "The selected mission detail did not return a next-action field; Fluxio leaves this as an explicit live-data gap."}</p>
              {liveProofExcerpt ? <em>{liveProofExcerpt}</em> : <em>No selected runtime excerpt attached yet.</em>}
            </div>
          </section>
        ) : null}
        {isLiveBackend && showMissionAgentChrome && !agentFocusMode ? (
          <section
            aria-label="Agent Live evidence reader"
            aria-live="polite"
            className="fluxos-agent-selected-report"
            data-live-report-blocked-state={liveMissionReportBlocked ? "true" : "false"}
            data-live-selected-report-reader="true"
          >
            <div className="fluxos-agent-selected-report-head">
              <div>
                <span>Selected live report · Evidence reader</span>
                <strong>{selectedEvidenceMessage ? agentMessageDisplayTitle(selectedEvidenceMessage) : liveMissionReportBlocked ? "No real runtime report returned" : "Waiting for Agent Live evidence"}</strong>
              </div>
              <div className="fluxos-agent-selected-report-meta" aria-label="Selected report source">
                <em>{selectedMessageKindLabel}</em>
                <em>{titleizeToken(selectedMessageRuntimeLabel)}</em>
                {selectedMessageTimeLabel ? <em>{selectedMessageTimeLabel}</em> : null}
                <em>{messageSelectionActive ? "Pinned" : "Refreshing"}</em>
              </div>
            </div>
            <p>
              {selectedMessageSourceLabel ||
                "This reader is built from the selected mission detail endpoint. It does not render cached sample messages."}
            </p>
            {selectedMessageBody ? (
              <pre className="fluxos-agent-selected-report-body" data-live-selected-report-body="true">{selectedMessageBody}</pre>
            ) : (
              <article className="fluxos-flow-empty" data-live-report-empty-state="true">
                <span>Live data only</span>
                <strong>{hasLiveRuntimeReports ? "No selected evidence body returned yet" : "No evidence body selected"}</strong>
                <p>
                  {hasLiveRuntimeReports
                    ? "Agent Live keeps the selection pinned here instead of filling the reader with fallback text."
                    : "Fluxio leaves this reader empty instead of promoting transcript-integrity warnings, checkpoint fragments, the F1 frame, or any older report into the selected message."}
                </p>
                {!hasLiveRuntimeReports && preferredRunningLiveMissionId && !selectedMissionAlreadyAttached ? (
                  <button
                    data-live-active-mission-switch="true"
                    onClick={() => onSelectFlow?.(preferredRunningLiveMissionId)}
                    type="button"
                  >
                    Attach active mission
                  </button>
                ) : null}
              </article>
            )}
          </section>
        ) : null}
        {isLiveBackend && showMissionAgentChrome && !agentFocusMode ? (
          <details
            aria-label="Runtime controls"
            className="fluxos-agent-advanced-drawer"
            data-agent-advanced-drawer="true"
            data-agent-advanced-drawer-kind="runtime"
            open={!agentFocusMode}
          >
            <summary>
              <span data-agent-runtime-drawer-title="true">Runtime controls</span>
              <strong>{`${liveLaneRows.length || 0} lanes · ${thinkingRows.length || 0} trace rows`}</strong>
            </summary>
            <section
              aria-label="Agent diagnostics shelf"
              className="fluxos-agent-diagnostics-shelf"
              data-agent-diagnostics-shelf="true"
            >
              <div>
                <span>Diagnostics</span>
                <strong>Trace, lanes, and proof controls stay in this drawer until needed.</strong>
              </div>
              <div className="fluxos-agent-diagnostics-metrics">
                {liveDiagnosticStats.map(([label, value, detail]) => (
                  <article key={`agent-diagnostic-${label}`}>
                    <span>{label}</span>
                    <strong>{value}</strong>
                    <small>{detail}</small>
                  </article>
                ))}
              </div>
            </section>
            <section className="fluxos-agent-lane-board" aria-label="Live sub-agent lane board" data-live-agent-lane-board="true">
            <div className="fluxos-thread-head">
              <span>Sub-agent lane board</span>
              <strong>
                {liveLaneRows.length
                  ? `${liveLaneRows.length} ${liveLaneRoleSummary || "planner/executor/verifier"} lane${liveLaneRows.length === 1 ? "" : "s"}`
                  : "No live lanes"}
              </strong>
            </div>
            {liveLaneRows.length ? (
              <div className="fluxos-agent-lane-grid">
                {liveLaneRows.map((lane, index) => {
                  const laneStatus = String(lane.status || "").toLowerCase();
                  const tone = laneStatus.includes("blocked") || lane.blocker
                    ? "bad"
                    : lane.active || laneStatus.includes("active") || laneStatus.includes("running")
                      ? "good"
                      : laneStatus.includes("ready")
                        ? "neutral"
                        : "warn";
                  return (
                    <article
                      className={`fluxos-agent-lane tone-${tone}`}
                      data-live-agent-lane="true"
                      data-lane-role={String(lane.role || lane.label || "").toLowerCase()}
                      data-lane-status={lane.status || ""}
                      key={lane.id || `${lane.role}-${lane.provider}-${lane.model}-${index}`}
                    >
                      <span>{[lane.role || lane.label || "Lane", lane.phase || lane.source || ""].filter(Boolean).join(" · ")}</span>
                      <strong>{[lane.provider || "provider", lane.model || "model"].filter(Boolean).join(" / ")}</strong>
                      <p>{lane.lastEvent || lane.blocker || "Live lane returned no current event."}</p>
                      <div className="fluxos-agent-lane-meta">
                        <em>{titleizeToken(lane.status || "unknown")}</em>
                        {lane.effort ? <em>{titleizeToken(lane.effort)}</em> : null}
                        {lane.authPresent === true ? <em>Auth ready</em> : lane.authPresent === false ? <em>Auth missing</em> : null}
                        {lane.quotaStatus ? <em>{`Quota ${titleizeToken(lane.quotaStatus)}`}</em> : null}
                      </div>
                      {asList(lane.toolFamilies).length ? (
                        <div className="fluxos-agent-lane-tools">
                          {asList(lane.toolFamilies).slice(0, 4).map(tool => <em key={`${lane.id || index}-${tool}`}>{tool}</em>)}
                        </div>
                      ) : null}
                      <div className="fluxos-agent-lane-controls">
                        {asList(lane.controls).slice(0, 4).map(control => (
                          <button
                            data-live-agent-lane-control="true"
                            data-lane-control-action={control.action || control.id || ""}
                            disabled={control.enabled === false}
                            key={`${lane.id || index}-${control.id || control.action}`}
                            onClick={() => void handleLiveLaneControl(lane, control)}
                            type="button"
                          >
                            {control.label || titleizeToken(control.action || control.id || "Open")}
                          </button>
                        ))}
                      </div>
                    </article>
                  );
                })}
              </div>
            ) : (
              <article className="fluxos-flow-empty">
                <span>Live data only</span>
                <strong>No sub-agent lane contract returned</strong>
                <p>The Agent lane board stays empty until the selected NAS mission exposes delegated sessions or provider capability lanes.</p>
              </article>
            )}
            {visibleLaneControlReceipt ? (
              <article className="fluxos-agent-lane-receipt" data-live-agent-lane-control-receipt="true">
                <span>Lane control receipt</span>
                <strong>{visibleLaneControlReceipt.label || titleizeToken(visibleLaneControlReceipt.action || "Action")}</strong>
                <p>{visibleLaneControlReceipt.detail || "Lane action routed."}</p>
                {visibleLaneControlReceipt.stateMutationProof?.field ? (
                  <div className="fluxos-agent-lane-proof" data-live-agent-lane-mutation-proof="true">
                    <em>{visibleLaneControlReceipt.stateMutationProof.field}</em>
                    <strong>
                      {[
                        visibleLaneControlReceipt.stateMutationProof.before || "empty",
                        visibleLaneControlReceipt.stateMutationProof.after || "empty",
                      ].join(" -> ")}
                    </strong>
                    <span>{visibleLaneControlReceipt.stateMutationProof.observedAfterWrite ? "Observed after write" : "Write observation pending"}</span>
                  </div>
                ) : null}
              </article>
            ) : null}
            </section>
            <section className="fluxos-thinking-panel" aria-label="Live runtime thinking and trace">
            <div className="fluxos-thread-head">
              <span>Thinking and runtime trace</span>
              <strong>{thinkingRows.length ? `${thinkingRows.length} live rows` : "waiting"}</strong>
            </div>
            {thinkingRows.length ? thinkingRows.map((message, index) => {
              const messageKey = stableAgentMessageKey(message, `thinking-${index}`);
              const selected = selectedDiagnosticMessageId === messageKey;
              return (
              <article
                aria-pressed={selected}
                className={`fluxos-message process ${message.emphasis ? "emphasis" : ""} ${selected ? "selected" : ""}`.trim()}
                data-agent-message-key={messageKey}
                data-diagnostic-id={messageKey}
                data-mission-id={message.missionId || workbenchState?.missionId || ""}
                data-message-zone="thinking"
                data-runtime-id={message.runtimeId || workbenchState?.runtime || ""}
                data-selected-diagnostic-message={selected ? "true" : "false"}
                key={messageKey}
                onClick={() => selectDiagnosticMessage(messageKey)}
                onKeyDown={event => handleDiagnosticMessageKeyDown(event, messageKey)}
                role="button"
                tabIndex={0}
              >
                <div className="fluxos-message-head">
                  <span>{[message.label || message.roleLabel || "Runtime", message.meta || message.createdAt || ""].filter(Boolean).join(" · ")}</span>
                  <strong>Trace: {agentMessageDisplayTitle(message)}</strong>
                </div>
                {agentMessageDisplayDetail(message) ? <p>{agentMessageDisplayDetail(message)}</p> : null}
                {message.technicalDetail ? (
                  <details className="fluxos-message-trace">
                    <summary>Raw trace</summary>
                    <p>{String(message.technicalDetail).slice(0, 900)}</p>
                  </details>
                ) : null}
              </article>
            );
            }) : (
              <article className="fluxos-flow-empty">
                <span>Live data only</span>
                <strong>No runtime trace rows loaded yet</strong>
                <p>The selected mission thread is real; this panel stays empty until Hermes emits process or thinking evidence.</p>
              </article>
            )}
            </section>
          </details>
        ) : null}
        {!showAgentStartSurface ? (
        <>
        {selectedNeyviaChat ? (
          <section className="neyvia-selected-conversation-banner" data-selected-neyvia-conversation={selectedNeyviaChat.conversationId}>
            <div>
              <span>Durable conversation history</span>
              <strong>{selectedNeyviaChat.title || "New conversation"}</strong>
              <p>Stored in SQLite. This history view is read-only so opening an earlier thread cannot dispatch or duplicate work.</p>
            </div>
            <button onClick={() => onClearNeyviaConversation?.()} type="button">Return to current work</button>
          </section>
        ) : null}
        <section
          className="fluxos-thread"
          data-agent-chat-thread={agentChatMode ? "true" : "false"}
          data-live-agent-thread-router="true"
          onClickCapture={handleAgentThreadMessageSelectionEvent}
          onKeyDownCapture={handleAgentThreadMessageKeyDownCapture}
          onPointerDownCapture={handleAgentThreadMessageSelectionEvent}
          ref={bindAgentThreadRef}
        >
          <div className="fluxos-thread-head">
            <span>{selectedNeyviaChat ? "Stored conversation" : agentChatMode ? "Conversation" : isLiveBackend ? `${liveDialogueRuntimeLabel} dialogue` : "Thread"}</span>
            <strong>
              {selectedNeyviaChat
                ? selectedNeyviaChat.conversationLoading
                  ? "Loading recent messages"
                  : threadMessageEntries.length
                    ? `${threadMessageEntries.length}${selectedNeyviaChat.turnPage?.totalTurns > threadMessageEntries.length ? ` of ${selectedNeyviaChat.turnPage.totalTurns}` : ""} stored message${selectedNeyviaChat.turnPage?.totalTurns === 1 ? "" : "s"}`
                    : "No stored messages yet"
                : agentChatMode
                ? (threadMessageEntries.length ? `${threadMessageEntries.length} message${threadMessageEntries.length === 1 ? "" : "s"}` : "No messages yet")
                : isLiveBackend
                ? (threadMessageEntries.length ? `${threadMessageEntries.length} real row${threadMessageEntries.length === 1 ? "" : "s"}` : "No live messages yet")
                : `${threadMessages.length} shown${hiddenMessageCount > 0 ? ` · ${hiddenMessageCount} older` : ""}`}
            </strong>
          </div>
          {selectedNeyviaChat?.turnPage?.hasEarlierTurns ? (
            <button
              className="fluxos-thread-compact-toggle"
              disabled={selectedNeyviaChat.conversationPageLoading}
              onClick={() => onLoadEarlierNeyviaConversation?.(selectedNeyviaChat)}
              type="button"
            >
              {selectedNeyviaChat.conversationPageLoading
                ? "Loading earlier messages"
                : "Load earlier messages"}
            </button>
          ) : null}
          {threadMessageEntries.length > 1 ? (
            <button
              className="fluxos-thread-compact-toggle"
              data-agent-thread-compact-toggle="true"
              data-agent-thread-compact-hidden={String(compactedThreadHiddenCount)}
              onClick={() => setThreadHistoryExpanded(current => !current)}
              type="button"
            >
              {threadHistoryExpanded
                ? "Collapse to final message"
                : `Show ${compactedThreadHiddenCount} earlier agent step${compactedThreadHiddenCount === 1 ? "" : "s"}`}
            </button>
          ) : null}
          {threadMessageEntries.length ? compactedThreadEntries.map(({ message, key: messageKey }, index) => {
            const messageIsOperatorFollowUp = isOperatorFollowUpAgentMessage(message);
            const messageIsHermesReply = isHermesDialogueReplyAgentMessage(message);
            const messageIsDialogueTurn = messageIsOperatorFollowUp || messageIsHermesReply || isAgentDialogueTurn(message);
            const messageRuntimeLabel = messageRuntimeDisplayLabel(message, liveDialogueRuntimeLabel);
            const messageIsRealRuntimeReply = isRealRuntimeReplyAgentMessage(message);
            const messageCaptureSourceRawLabel = runtimeCaptureSourceLabel(message);
            const messageCaptureSourceLabel = runtimeCaptureSourceDisplayLabel(messageCaptureSourceRawLabel);
            const messageProvenanceLabel = messageIsRealRuntimeReply
              ? [`${messageRuntimeLabel} output`, messageCaptureSourceLabel].filter(Boolean).join(" · ")
              : "";
            const messageDetail = messageIsDialogueTurn
              ? String(message.detail || message.content || message.message || "").trim()
              : agentMessageDisplayDetail(message);
            const messageRole = messageIsOperatorFollowUp && (!message.role || message.role === "runtime")
              ? "operator"
              : message.role || "assistant";
            const messageSpeaker = messageIsOperatorFollowUp || messageRole === "user" || messageRole === "operator"
              ? "You"
              : agentChatMode && messageIsDialogueTurn
                ? "Neyvia"
              : messageIsHermesReply || messageRole === "assistant"
                ? messageRuntimeLabel
                : agentMessageDisplayTitle(message);
            const messageBody = messageIsDialogueTurn
              ? messageDetail || agentMessageDisplayTitle(message)
              : messageDetail;
            const messageTurnReceipt = message.turnReceipt && typeof message.turnReceipt === "object" ? message.turnReceipt : null;
            const messageTurnReceiptHasProof = Boolean(
              messageTurnReceipt &&
                (
                  asList(messageTurnReceipt.changedFiles).length ||
                  asList(messageTurnReceipt.filesChanged).length ||
                  asList(messageTurnReceipt.proofArtifacts).length
                ),
            );
            const messageMeta = [
              messageIsDialogueTurn && isLiveBackend ? "real turn" : "",
              messageIsDialogueTurn ? "" : message.label || message.roleLabel || "",
              message.meta || message.createdAt || "",
            ]
              .filter(Boolean)
              .filter(part => String(part || "").trim() !== String(messageSpeaker || "").trim())
              .join(" · ");
            const messageSelected = selectedMessageId === messageKey;
            return (
              <article
                aria-pressed={messageSelected}
                className={`fluxos-message role-${messageRole} ${messageIsDialogueTurn ? "dialogue-turn" : ""} ${message.processMessage && !messageIsOperatorFollowUp && !messageIsHermesReply ? "process" : ""} ${message.emphasis && !messageIsHermesReply ? "emphasis" : ""} ${messageSelected ? "selected" : ""} ${messageKey === finalThreadEntryKey ? "final-message" : "history-step"}`.trim()}
                data-agent-conversation-bubble={messageIsDialogueTurn ? "true" : "false"}
                data-agent-message-key={messageKey}
                data-mission-id={message.missionId || workbenchState?.missionId || ""}
                data-message-zone="thread"
                data-runtime-id={message.runtimeId || workbenchState?.runtime || ""}
                data-runtime-report={isRuntimeOutputAgentMessage(message) ? "true" : "false"}
                data-hermes-transcript={!messageIsDialogueTurn && isLiveRuntimeReportMessage(message) ? "true" : "false"}
                data-agent-dialogue-turn={isAgentDialogueTurn(message) ? "true" : "false"}
                data-agent-runtime-provenance={messageIsRealRuntimeReply ? "real-runtime-output" : ""}
                data-agent-proof-artifact={isProofArtifactAgentMessage(message) ? "true" : "false"}
                data-agent-runtime-activity={isRuntimeActivityAgentMessage(message) ? "true" : "false"}
                data-selected-agent-message={messageSelected ? "true" : "false"}
                data-turn-id={messageKey}
                key={messageKey}
                onClick={() => selectAgentMessage(messageKey)}
                onKeyDown={event => handleAgentMessageKeyDown(event, messageKey)}
                role="button"
                tabIndex={0}
              >
                <div className="fluxos-message-head">
                  <span>{messageMeta}</span>
                  <strong data-agent-runtime-author={!["user", "operator"].includes(String(messageRole || "")) ? "true" : "false"}>
                    {!["user", "operator"].includes(String(messageRole || "")) ? (
                      <Bot aria-label="Runtime message" className="fluxos-message-runtime-mark" size={13} strokeWidth={2} />
                    ) : null}
                    {messageIsDialogueTurn ? messageSpeaker : agentMessageDisplayTitle(message)}
                  </strong>
                </div>
                {messageProvenanceLabel ? (
                  <span
                    className="fluxos-message-provenance"
                    data-agent-message-provenance="real-runtime-output"
                    data-agent-message-provenance-raw={messageCaptureSourceRawLabel}
                  >
                    {messageProvenanceLabel}
                  </span>
                ) : null}
                {messageBody ? <p className="neyvia-type-voice">{messageBody}</p> : null}
                {!messageIsOperatorFollowUp && messageTurnReceiptHasProof ? (
                  <FluxioTurnReceiptStrip collapsed={agentChatMode} onRequestAction={onRequestAction} receipt={messageTurnReceipt} />
                ) : null}
                {message.technicalDetail && !(agentChatMode && messageIsDialogueTurn) ? (
                  <details className="fluxos-message-trace">
                    <summary>Runtime trace</summary>
                    <p>{String(message.technicalDetail).slice(0, 720)}</p>
                  </details>
                ) : null}
                {!messageIsOperatorFollowUp && !messageIsHermesReply && asList(message.chips).length > 0 ? (
                  <NeyviaMessageChipList
                    chips={asList(message.chips)}
                    className="fluxos-message-chips"
                    limit={4}
                    message={message}
                    plainClassName=""
                  />
                ) : null}
                {message.pending && !messageIsOperatorFollowUp ? (
                  <div className="fluxos-message-chips" data-neyvia-composing="true">
                    <NeyviaToolCallChip phase="composing" title="Writing" toolId="compose" />
                  </div>
                ) : null}
              </article>
            );
          }) : selectedNeyviaChat?.conversationLoading ? (
            <div
              aria-label="Loading recent conversation messages"
              className="neyvia-conversation-skeleton"
              role="status"
            >
              <i aria-hidden="true" />
              <i aria-hidden="true" />
            </div>
          ) : selectedNeyviaChat ? (
            <article className="fluxos-flow-empty">
              <span>Durable history</span>
              <strong>{selectedNeyviaChat.conversationError ? "History unavailable" : "No stored messages in this conversation"}</strong>
              <p>{selectedNeyviaChat.conversationError || "The conversation exists, but no durable turns have been recorded yet."}</p>
            </article>
          ) : isLiveBackend ? (
            <article className="fluxos-flow-empty">
              <span>Live thread</span>
              <strong>{selectedMissionAlreadyAttached ? "Waiting for runtime output" : "No real mission messages attached yet"}</strong>
              <p>
                {selectedMissionAlreadyAttached
                  ? "The selected mission is attached. Agent Live will show the next real dialogue, runtime output, or mission activity row here."
                  : "The selected mission detail is loaded, but it has not returned dialogue, runtime output, or mission activity rows for the Agent Live thread."}
              </p>
              {preferredRunningLiveMissionId && !selectedMissionAlreadyAttached ? (
                <button
                  data-live-active-mission-switch="true"
                  onClick={() => onSelectFlow?.(preferredRunningLiveMissionId)}
                  type="button"
                >
                  Attach active mission
                </button>
              ) : null}
            </article>
          ) : [
            { id: "u", role: "user", title: "Goal", detail: "Build Fluxio as a usable agent command center." },
            { id: "a", role: "assistant", title: "Fluxio", detail: "I will keep plan, changes, preview, and approvals visible while I work." },
          ].map((message, index) => {
            const messageDetail = message.detail || message.content || message.message || "";
            return (
              <article className={`fluxos-message role-${message.role || "assistant"}`} key={message.id || index}>
                <strong data-agent-runtime-author={message.role !== "user" ? "true" : "false"}>
                  {message.role !== "user" ? (
                    <Bot aria-label="Runtime message" className="fluxos-message-runtime-mark" size={13} strokeWidth={2} />
                  ) : null}
                  {message.title || titleizeToken(message.role || "agent")}
                </strong>
                {messageDetail ? <p>{messageDetail}</p> : null}
              </article>
            );
          })}
          {!selectedNeyviaChat && (threadMessageEntries.length > 0 || missionIsRunningForSuggestions) ? (
            <div
              className="fluxos-thread-suggestions"
              data-agent-suggestion-strip="true"
              data-agent-suggestions-pending={missionIsRunningForSuggestions ? "true" : "false"}
            >
              {missionIsRunningForSuggestions ? (
                <span className="fluxos-suggestion-spinner" role="status">
                  <em /><em /><em />
                  Neyvia is spinning up suggestions…
                </span>
              ) : (
                threadSuggestionChips.map(chip => (
                  <button
                    data-agent-suggestion-chip="true"
                    key={chip}
                    onClick={() => onChangeDraft?.(chip)}
                    type="button"
                  >
                    {chip}
                  </button>
                ))
              )}
            </div>
          ) : null}
        </section>
        {!selectedNeyviaChat ? <FluxioTurnReceiptStrip collapsed={agentChatMode} onRequestAction={onRequestAction} runtimeCompartment={runtimeCompartment} /> : null}

        {!selectedNeyviaChat ? (
        <FluxioComposer
          activeCommentTarget={props.activeCommentTarget}
          conversationStorageLabel={props.conversationStorageLabel}
          agentTurnModeLabel={props.agentTurnModeLabel}
          draft={draft}
          onAttach={onAttach}
          onChangeDraft={onChangeDraft}
          onDictation={onDictation}
          onRequestAction={onRequestAction}
          onSend={agentChatMode ? undefined : onSend}
          onSubmit={agentChatMode ? onIdleSubmit : undefined}
          placeholder={agentChatMode ? "Message Neyvia..." : `Message ${liveDialogueRuntimeLabel} about this mission...`}
          folderLabel={agentStartTargetFolderLabel}
          folderPath={agentStartTargetFolderPath}
          folderOptions={agentFolderOptions}
          streaming={agentComposeStreaming}
          routeQuickControls={
            <FluxioRouteQuickControls
              onRuntimeChange={onRuntimeChange}
              routeControls={routeControls}
              runtimeStatus={runtimeStatus}
              runtimeOptions={runtimeOptions}
              selectedRuntime={selectedRuntime}
              selectedRuntimeLabel={selectedRuntimeLabel}
            />
          }
        />
        ) : (
          <section className="neyvia-selected-conversation-footer">
            <span>Historical view</span>
            <strong>Return to current work before sending a new message.</strong>
            <button onClick={() => onClearNeyviaConversation?.()} type="button">Return to current work</button>
          </section>
        )}

        {isLiveBackend && showMissionAgentChrome && agentFocusMode ? (
          <details className="fluxos-agent-run-details" data-agent-run-details="true">
            <summary>
              <span>Run details</span>
              <strong>{`${missionStatus} · ${agentReplayEntries.length} events`}</strong>
            </summary>
            <div className="fluxos-agent-run-details-grid">
              <article>
                <span>Current agent</span>
                <strong>{currentAgentRole}</strong>
                <p>{currentAgentModel || agentLiveRouteStatus}</p>
              </article>
              <article>
                <span>Evidence</span>
                <strong>{`${liveProofRows.length + liveProofArtifacts.length} items attached`}</strong>
                <p>{liveProofSourceLabel || "No live evidence source is attached."}</p>
              </article>
              <article>
                <span>Latest runtime report</span>
                <strong>{selectedEvidenceMessage ? agentMessageDisplayTitle(selectedEvidenceMessage) : "Waiting for output"}</strong>
                <p>{liveProofExcerpt || liveProofNextAction || "No runtime report is attached yet."}</p>
              </article>
            </div>
            <button onClick={() => setLiveAgentClarityMode("full")} type="button">Open diagnostics</button>
          </details>
        ) : null}

        {!agentFocusMode ? (
        <>

        <details
          aria-label={isLiveBackend ? "Mission plan steps" : "Plan"}
          className={isLiveBackend ? "fluxos-agent-advanced-drawer fluxos-agent-plan-drawer" : "fluxos-agent-plan-drawer"}
          data-agent-advanced-drawer="true"
          data-agent-advanced-drawer-kind="plan"
          open={!isLiveBackend || !agentFocusMode}
        >
          <summary>
            <span data-agent-plan-drawer-title="true">{isLiveBackend ? "Mission plan" : "Plan"}</span>
            <strong>{isLiveBackend ? `${livePlanRows.length || 0} steps` : `${AGENT_PLAN.length} steps`}</strong>
          </summary>
        <div className="fluxos-plan-list">
          {isLiveBackend ? (
            livePlanRows.length > 0 ? livePlanRows.map((message, index) => {
              const messageKey = stableAgentMessageKey(message, `live-plan-${index}`);
              const selected = selectedDiagnosticMessageId === messageKey;
              const planStepRawTitle = agentMessageDisplayTitle(message);
              const planStepTitle = agentPlanStepDisplayTitle(message);
              return (
              <article
                aria-pressed={selected}
                className={`fluxos-plan-step status-${message.tone === "bad" ? "blocked" : message.tone === "good" ? "done" : "running"} ${selected ? "selected" : ""}`.trim()}
                data-agent-message-key={messageKey}
                data-diagnostic-id={messageKey}
                data-mission-id={message.missionId || workbenchState?.missionId || ""}
                data-message-zone="plan"
                data-selected-diagnostic-message={selected ? "true" : "false"}
                key={messageKey}
                onClick={() => selectDiagnosticMessage(messageKey)}
                onKeyDown={event => handleDiagnosticMessageKeyDown(event, messageKey)}
                role="button"
                tabIndex={0}
              >
                <span>{message.tone === "good" ? <Check size={16} strokeWidth={2} /> : message.tone === "bad" ? <CircleHelp size={16} strokeWidth={2} /> : <CircleDashed size={16} strokeWidth={2} />}</span>
                <div>
                  <strong data-agent-plan-step-title={planStepTitle} data-agent-plan-step-title-raw={planStepRawTitle}>{planStepTitle}</strong>
                  {agentMessageDisplayDetail(message) ? <p>{agentMessageDisplayDetail(message)}</p> : null}
                </div>
              </article>
            );
            }) : (
              <article className="fluxos-flow-empty">
                <span>Live data only</span>
                <strong>No mission-detail messages loaded</strong>
                <p>{liveDataStatus?.source ? `Current source: ${liveDataStatus.source}.` : "Waiting for the NAS control-room detail endpoint."}</p>
              </article>
            )
          ) : AGENT_PLAN.map(([label, copy, status]) => (
            <article className={`fluxos-plan-step status-${status}`} key={label}>
              <span>{status === "done" ? <Check size={16} strokeWidth={2} /> : status === "running" ? <CircleDashed size={16} strokeWidth={2} /> : <Clock3 size={16} strokeWidth={2} />}</span>
              <div>
                <strong>{label}</strong>
                <p>{copy}</p>
              </div>
            </article>
          ))}
        </div>
        </details>

        <FluxioAgentReplay
          entries={agentReplayEntries}
          missionId={String(workbenchState?.missionId || "")}
          missionStatus={missionStatus}
          progressLabel={progressLabel}
          onSelectMessage={selectAgentMessage}
        />
        </>
        ) : null}
        </>
        ) : null}
        {isLiveBackend && showMissionAgentChrome && !agentFocusMode && agentBottomRouteRows.length ? (
          <div className="fluxos-agent-bottom-route-summary" data-agent-bottom-route-summary="true" aria-label="Mission stage summary">
            {agentBottomRouteRows.map(route => {
              const routeLabel = route.role === "done"
                ? route.label.replace(/^Done\s*·\s*/i, "")
                : [
                    route.provider ? routeProviderDisplayLabel(route.provider, "") : "",
                    route.model ? routeModelDisplayLabel(route.model, "") : "",
                  ].filter(Boolean).join(" / ") || "not reported";
              return (
                <span
                  className={route.role === "executor" ? "active" : route.role === "done" && /completed/i.test(route.label) ? "done" : ""}
                  data-agent-bottom-route-label={routeLabel}
                  data-agent-bottom-route-model-raw={route.model || ""}
                  data-agent-bottom-route-provider-raw={route.provider || ""}
                  data-agent-bottom-route-role={route.role}
                  key={`agent-bottom-route-${route.role}-${route.provider}-${route.model}`}
                >
                  <strong>{titleizeToken(route.role)}</strong>
                  <em>{routeLabel}</em>
                </span>
              );
            })}
          </div>
        ) : null}
      </section>

      {showAgentPreviewPanel ? (
      <section
          className="fluxos-preview-panel"
          ref={agentPreviewPanelRef}
          data-live-message-selection-version="v29"
        data-agent-preview-window="true"
        data-agent-preview-window-open={agentPreviewWindowOpen ? "true" : "false"}
        data-preview-state={previewState}
        data-selected-message-id={resolvedSelectedMessageKey}
        data-selected-message-requested-id={selectedMessageId}
        key={`${workbenchState?.missionId || workbenchState?.missionTitle || "agent-preview"}:${resolvedSelectedMessageKey || "no-message"}`}
      >
        <div className="fluxos-browser-chrome">
          <span />
            <strong>
              {isLiveBackend
                ? agentPreviewWindowOpen
                  ? "Agent preview window"
                : messageSelectionPinned
                  ? `Selected message: ${selectedMessage?.label || selectedMessage?.roleLabel || "Agent"}`
                  : livePreviewLabel
                : "/control?surface=agent"}
            </strong>
          <button onClick={() => fluxioAction(onRequestAction, "preview:refresh")} type="button">
            <RefreshCw size={15} strokeWidth={1.9} />
          </button>
          {activePreviewActionUrl ? (
            <button onClick={() => window.open(activePreviewActionUrl, "_blank", "noopener,noreferrer")} type="button">
              Open new tab
            </button>
          ) : isLiveBackend ? (
            <button disabled title="No live preview URL returned by NAS" type="button">
              Open
            </button>
          ) : null}
        </div>
        <div className="fluxos-live-preview" aria-label="Live preview">
          {isLiveBackend ? (
            messageSelectionPinned ? (
              <article className="fluxos-flow-empty fluxos-selected-message-proof">
                <span>Selected live message</span>
                <strong>{selectedMessage ? agentMessageDisplayTitle(selectedMessage) : "Mission message is refreshing"}</strong>
                {selectedMessageSourceLabel ? <small>{selectedMessageSourceLabel}</small> : null}
                {selectedMessageBody ? (
                  <pre className="fluxos-selected-message-body" data-live-selected-message-body="true">{selectedMessageBody}</pre>
                ) : (
                  <p>This live row has no served preview artifact, or it is refreshing. The panel stays pinned to the selected message instead of reusing an older frame.</p>
                )}
                <NeyviaMessageChipList
                  chips={asList(selectedMessage?.chips)}
                  className="fluxos-message-chips"
                  limit={5}
                  message={selectedMessage || {}}
                  plainClassName=""
                />
                <div className="fluxos-preview-empty-actions">
                  {selectedMessagePreviewActionUrl ? (
                    <button onClick={() => window.open(selectedMessagePreviewActionUrl, "_blank", "noopener,noreferrer")} type="button">Open preview</button>
                  ) : null}
                  <button disabled={!selectedMessage?.id} onClick={() => fluxioAction(onRequestAction, "run:message-comment", { messageId: selectedMessage?.id })} type="button">Comment</button>
                  <button disabled={!selectedMessage?.id} onClick={() => fluxioAction(onRequestAction, "run:message-copy", { messageId: selectedMessage?.id })} type="button">Copy</button>
                </div>
              </article>
            ) : activePreviewFrameUrl ? (
              <>
                <FluxioArtifactPreviewFrame
                  frameKind="agent"
                  key={`${workbenchState?.missionId || "mission"}:${activePreviewFrameUrl}`}
                  src={activePreviewFrameUrl}
                  title="Agent live preview"
                />
                <div className="fluxos-preview-empty-actions">
                  <button onClick={() => window.open(activePreviewFrameUrl, "_blank", "noopener,noreferrer")} type="button">Open new tab</button>
                  <button onClick={() => fluxioAction(onRequestAction, "preview:refresh")} type="button">Refresh</button>
                </div>
              </>
            ) : livePreviewFrameBlocked ? (
              <article className="fluxos-flow-empty fluxos-frame-blocked">
                <span>Live URL captured</span>
                <strong>Embedded preview disabled for this target</strong>
                <p>The live preview URL is real, but it is likely protected by browser frame policy. Open it in a new tab instead of showing a broken iframe.</p>
                <div className="fluxos-preview-empty-actions">
                  <button onClick={() => window.open(activePreviewActionUrl, "_blank", "noopener,noreferrer")} type="button">Open new tab</button>
                  <button onClick={() => fluxioAction(onRequestAction, "preview:refresh")} type="button">Refresh</button>
                </div>
              </article>
            ) : (
              <article className="fluxos-flow-empty">
                <span>Live data only</span>
                <strong>No live preview URL captured</strong>
                <p>{workbenchState?.previewSourceDetail || "The Agent preview waits for a served NAS preview URL from the selected mission."}</p>
                <div className="fluxos-preview-empty-actions">
                  <button onClick={() => fluxioAction(onRequestAction, "preview:refresh")} type="button">Refresh</button>
                  <button onClick={() => fluxioAction(onRequestAction, "workbench:screenshot")} type="button">Capture proof</button>
                </div>
              </article>
            )
          ) : (
            <article className="fluxos-flow-empty">
              <span>Agent preview</span>
              <strong>Preview opens here when a real target exists</strong>
              <p>No square fixture blocks are drawn. Agent keeps a clean bordered window for served HTML, localhost apps, or selected proof artifacts.</p>
            </article>
          )}
        </div>
        <div className="fluxos-tool-grid">
          {(visibleTimeline.length ? visibleTimeline : isLiveBackend ? [] : TOOL_EVENTS).map((item, index) => {
            const tuple = Array.isArray(item) ? item : [item.time || item.timestamp || "now", item.title || item.kind, item.detail || item.message, item.tone || "neutral"];
            return (
              <article className={`fluxos-tool-event tone-${tuple[3] || "neutral"}`} key={`${workbenchState?.missionId || "mission"}-${tuple[0]}-${tuple[1]}-${index}`}>
                <span>{tuple[0]}</span>
                <strong>{tuple[1]}</strong>
                <p>{tuple[2]}</p>
              </article>
            );
          })}
          {visibleTimeline.length === 0 && isLiveBackend ? (
            <article className="fluxos-flow-empty">
              <span>Live data only</span>
              <strong>No live tool events loaded</strong>
              <p>The tool grid is waiting for NAS mission timeline events.</p>
            </article>
          ) : null}
        </div>
        <div className="fluxos-runtime-strip">
          <button onClick={() => onRuntimeChange?.("hermes")} type="button">{selectedRuntimeLabel || "Hermes"}</button>
          <button onClick={() => fluxioAction(onRequestAction, "agent:open-terminal")} type="button">Terminal</button>
          <button
            data-live-agent-action="preview"
            data-live-agent-preview-button="true"
            onClick={openAgentPreviewWindow}
            title="Open the real preview target inside Agent"
            type="button"
          >
            Preview
          </button>
        </div>
      </section>
      ) : null}

      {showMissionAgentChrome && !agentFocusMode ? (
      <FluxioEvidenceRail
        onRequestAction={onRequestAction}
        routeControls={routeControls}
        runtimeCompartment={runtimeCompartment}
        selectedModelLabel={selectedModelLabel}
      />
      ) : null}
    </div>
  );
}

function FluxioBuilderSurface(props) {
  const {
    builderRows,
    changedItems,
    liveDataStatus,
    missionWatchdog,
    notificationItems,
    onOpenBuilderDetail,
    onRequestAction,
    onSelectFlow,
    onSelectProject,
    projectProgressHistory,
    settingsState,
    systemAuditDigest,
    timelineMoments,
    workbenchState,
    missionEvents = [],
    actionHistory = [],
    orchestrationRoles,
    onOrchestrationRolesChange,
    selectedRuntime,
  } = props;
  const [builderClarityMode, setBuilderClarityMode] = useState(() => {
    if (typeof window === "undefined") return "focus";
    return window.localStorage?.getItem("fluxio.builder.clarityMode") || "focus";
  });
  const [builderRouteDrawerOpen, setBuilderRouteDrawerOpen] = useState(false);
  const [builderRouteTutorialOpen, setBuilderRouteTutorialOpen] = useState(false);
  const [orchestrationGoal, setOrchestrationGoal] = useState("");
  const [orchestrationStartState, setOrchestrationStartState] = useState("idle");
  const [builderTimelineHorizon, setBuilderTimelineHorizon] = useState(() => {
    if (typeof window === "undefined") return "phase";
    return window.localStorage?.getItem("fluxio.builder.timelineHorizon") || "phase";
  });
  const [builderTimelineDensity, setBuilderTimelineDensity] = useState(() => {
    if (typeof window === "undefined") return "comfortable";
    return window.localStorage?.getItem("fluxio.builder.timelineDensity") || "comfortable";
  });
  const [builderTimelineShowDone, setBuilderTimelineShowDone] = useState(() => {
    if (typeof window === "undefined") return false;
    return window.localStorage?.getItem("fluxio.builder.timelineShowDone") === "true";
  });
  const [builderNasRefreshRequestedAt, setBuilderNasRefreshRequestedAt] = useState("");
  const sourceRows = asList(builderRows).filter(row => !isReferenceInternalRuntimeMission(row));
  const reusableAppSuggestion = suggestReusableApp(sourceRows);
  const isLiveBackend = liveDataStatus?.previewMode === "live";
  const liveSummaryContract = liveDataStatus?.summaryContract && typeof liveDataStatus.summaryContract === "object"
    ? liveDataStatus.summaryContract
    : {};
  const liveDataBlocked = Boolean(
    isLiveBackend &&
      (liveSummaryContract.blocking || (!liveDataStatus?.summaryReady && !liveDataStatus?.loading)),
  );
  const liveDataState = liveDataBlocked
    ? liveSummaryContract.state || "unavailable"
    : liveSummaryContract.state || (liveDataStatus?.loading ? "loading" : "ready");
  const normalizedBuilderClarityMode = builderClarityMode === "full" ? "full" : "focus";
  const normalizedBuilderTimelineHorizon = ["phase", "month", "quarter", "year"].includes(builderTimelineHorizon)
    ? builderTimelineHorizon
    : "phase";
  const normalizedBuilderTimelineDensity = builderTimelineDensity === "compact" ? "compact" : "comfortable";
  const builderTimelineScaleLabels = {
    phase: ["Now", "Build", "Verify", "Proof"],
    month: ["Week 1", "Week 2", "Week 3", "Week 4"],
    quarter: ["Now", "30d", "60d", "90d"],
    year: ["Q1", "Q2", "Q3", "Q4"],
  }[normalizedBuilderTimelineHorizon];
  const builderFocusMode = isLiveBackend && normalizedBuilderClarityMode === "focus";
  const setLiveBuilderClarityMode = mode => {
    const nextMode = mode === "full" ? "full" : "focus";
    setBuilderClarityMode(nextMode);
    if (typeof window !== "undefined") {
      window.localStorage?.setItem("fluxio.builder.clarityMode", nextMode);
    }
  };
  const setLiveBuilderTimelineHorizon = horizon => {
    const nextHorizon = ["phase", "month", "quarter", "year"].includes(horizon) ? horizon : "phase";
    setBuilderTimelineHorizon(nextHorizon);
    if (typeof window !== "undefined") {
      window.localStorage?.setItem("fluxio.builder.timelineHorizon", nextHorizon);
    }
  };
  const setLiveBuilderTimelineDensity = density => {
    const nextDensity = density === "compact" ? "compact" : "comfortable";
    setBuilderTimelineDensity(nextDensity);
    if (typeof window !== "undefined") {
      window.localStorage?.setItem("fluxio.builder.timelineDensity", nextDensity);
    }
  };
  const toggleLiveBuilderTimelineDone = () => {
    const nextValue = !builderTimelineShowDone;
    setBuilderTimelineShowDone(nextValue);
    if (typeof window !== "undefined") {
      window.localStorage?.setItem("fluxio.builder.timelineShowDone", nextValue ? "true" : "false");
    }
  };
  const liveRows = sortLiveBuilderRows(sourceRows);
  const liveLoading = isLiveBackend && (liveDataStatus?.loading || liveDataStatus?.refreshing) && sourceRows.length === 0;
  const liveDataUntrusted = liveDataBlocked || liveLoading;
  const rows = sourceRows.length ? liveRows.slice(0, isLiveBackend ? 8 : 4) : liveLoading || isLiveBackend ? [] : BUILDER_FLOWS;
  const metricRows = sourceRows.length ? sourceRows : rows;
  const activeRows = metricRows.filter(row => isActiveBuilderRow(row));
  const reviewRows = metricRows.filter(row => isBlockedBuilderRow(row));
  const bridgeSessions = asList(settingsState?.bridgeSessions);
  const bridgeReadySessions = bridgeSessions.filter(session => {
    const status = String(session?.status || "").toLowerCase();
    const health = String(session?.bridge_health || "").toLowerCase();
    return status === "connected" || health === "workspace_ready" || health === "healthy";
  });
  const solantirBridgeSession = bridgeSessions.find(session => String(session?.app_id || "").toLowerCase() === "solantir-terminal");
  const solantirContextSummary =
    asList(solantirBridgeSession?.context_preview)
      .map(item => item?.summary)
      .find(Boolean) ||
    solantirBridgeSession?.latest_task_result?.resultSummary ||
    asList(solantirBridgeSession?.notes)[0] ||
    "";
  const solantirPayload = solantirBridgeSession?.latest_task_result?.payload || {};
  const solantirVerificationProof = solantirPayload?.verificationProof || {};
  const solantirLivePreviewProof = solantirPayload?.livePreviewProof || {};
  const solantirProofReady = solantirVerificationProof?.status === "verified";
  const solantirPreviewUrl = solantirPayload?.browserPreview?.url || solantirBridgeSession?.ui_hints?.appUrl || "";
  const solantirProofChecks = asList(solantirVerificationProof?.checks).slice(0, 5);
  const bridgeRecommendation =
    settingsState?.bridgeRecommendation ||
    (bridgeReadySessions.length
      ? `${bridgeReadySessions.length} bridge session${bridgeReadySessions.length === 1 ? "" : "s"} ready for supervised use.`
      : "Connected app bridge readiness is not reported yet.");
  const selectedProgressValue = clampPercent(workbenchState?.progress?.value);
  const liveAdvancementRows = isLiveBackend
    ? activeRows.slice(0, 6).map(row => {
        const missionId = String(row?.id || row?.missionId || row?.mission_id || "").trim();
        const isSelectedMission = Boolean(
          missionId &&
          missionId === String(workbenchState?.missionId || "").trim(),
        );
        if (!isSelectedMission || selectedProgressValue == null) {
          return row;
        }
        return {
          ...row,
          progress: `${selectedProgressValue}%`,
          progressLabel: workbenchState?.progress?.label || row?.progressLabel || row?.status || "",
          progressDetail: workbenchState?.progress?.source || row?.progressDetail || "",
          progressNextAction: workbenchState?.progress?.nextAction || row?.progressNextAction || "",
        };
      })
    : [];
  const liveMissionCount = Number(liveDataStatus?.missionCount ?? metricRows.length);
  const liveActiveCount = Number(liveDataStatus?.activeMissionCount ?? activeRows.length);
  const liveQueuedCount = Number(liveDataStatus?.queuedMissionCount ?? 0);
  const liveBlockedCount = Number(liveDataStatus?.blockedMissionCount ?? reviewRows.length);
  const liveCompletedCount = Number(liveDataStatus?.completedMissionCount ?? 0);
  const liveRunningCount = Number(liveDataStatus?.runningMissionCount ?? 0);
  const liveChangedItems = asList(changedItems).filter(isRealChangedItem).map(changedItemTuple);
  const changes = liveChangedItems.length ? liveChangedItems.slice(0, 5) : isLiveBackend ? [] : CHANGED_FILES;
  const publicLaunchReadiness = systemAuditDigest?.publicLaunchReadiness || {};
  const publicLaunchRepairPacket = publicLaunchReadiness?.repairPacket || {};
  const publicLaunchSteps = publicLaunchProofSteps(publicLaunchReadiness);
  const agentProofBundle = systemAuditDigest?.agentProofBundle || {};
  const agentProofBundleLoaded = Boolean(agentProofBundle?.schema);
  const agentProofBundleStatus = String(agentProofBundle?.status || "unknown");
  const agentProofBundleComplete = Boolean(agentProofBundle?.complete || agentProofBundleStatus === "complete");
  const agentProofBundleTone = agentProofBundleComplete ? "good" : "warn";
  const agentProofBundleTargetMissionId = String(
    agentProofBundle?.openCompleteProofTargetMissionId ||
    agentProofBundle?.latestCompleteMissionId ||
    agentProofBundle?.selectedMissionId ||
    ""
  );
  const agentProofBundlePassedChecks = Number(agentProofBundle?.passedCheckCount || 0);
  const agentProofBundleCheckLine = `${agentProofBundlePassedChecks} passed check${agentProofBundlePassedChecks === 1 ? "" : "s"}`;
  const agentProofBundleEvidenceLine = [
    agentProofBundle?.latestRuntimeStatus ? `runtime ${agentProofBundle.latestRuntimeStatus}` : "",
    agentProofBundle?.latestEvidenceStatus ? `evidence ${agentProofBundle.latestEvidenceStatus}` : "",
    agentProofBundleCheckLine,
  ].filter(Boolean).join(" · ");
  const proofDiffRows = asList(workbenchState?.proofDiff?.rows);
  const [proofDiffWrap, setProofDiffWrap] = useState(true);
  const [proofDiffVisibleCount, setProofDiffVisibleCount] = useState(12);
  const visibleProofDiffRows = proofDiffRows.slice(0, proofDiffVisibleCount);
  const missionContextRoots = rows
    .flatMap(row => asList(row?.contextRoots?.roots).map(root => ({ ...root, missionName: row?.name || row?.title || "Mission" })))
    .slice(0, 6);
  const selectedContext = rows.find(row => row?.selected)?.contextRoots || rows[0]?.contextRoots || {};
  const selectedMissionRow = rows.find(row => row?.selected) || rows[0] || {};
  const selectedMissionId = selectedMissionRow?.id || selectedMissionRow?.missionId || selectedMissionRow?.mission_id || "";
  const builderActionMissionId = selectedMissionId || String(workbenchState?.missionId || "").trim();
  const selectedProviderCapabilities = selectedMissionRow?.providerCapabilities || selectedMissionRow?.provider_capabilities || {};
  const providerCapabilityRows = asList(selectedProviderCapabilities?.providers);
  const providerLaneRows = asList(selectedProviderCapabilities?.lanes);
  const selectedRouteDecisionRows = providerLaneRows.length
    ? providerLaneRows.slice(0, 4)
    : isLiveBackend
      ? []
      : [
        { role: "planner", provider: "openai-codex", model: "gpt-5.6-sol", effort: "high", reason: "Plan and route the mission." },
        { role: "executor", provider: selectedProviderCapabilities.runtimeId || selectedMissionRow.runtimeId || "hermes", model: "task-fit", effort: "high", reason: "Execute through the selected runtime lane." },
        { role: "verifier", provider: "openai-codex", model: "gpt-5.6-sol", effort: "high", reason: "Verify diffs, browser proof, and receipts." },
      ];
  const selectedThreadRows = (
    isLiveBackend
      ? asList(workbenchState?.agentThreadPreview)
      : asList(workbenchState?.agentThreadPreview).length > 0
        ? asList(workbenchState?.agentThreadPreview)
        : asList(workbenchState?.runtimeOps)
  )
    .filter(item => !isLowSignalAgentMessage(item))
    .slice(0, 3);
  const liveNotificationRows = isLiveBackend ? asList(notificationItems).slice(0, 4) : [];
  const latestNotification = liveNotificationRows[0] || null;
  const liveNotificationByMissionId = new Map(
    liveNotificationRows
      .map(item => [String(item?.missionId || item?.mission_id || "").trim(), item])
      .filter(([missionId]) => missionId),
  );
  const liveMissionProgressBoardRows = isLiveBackend
    ? liveRows.slice(0, 6).map((row, index) => {
        const missionId = String(row?.id || row?.missionId || row?.mission_id || "").trim();
        const executionScope = asRecord(row?.executionScope);
        const delegatedRuntime = asRecord(row?.delegatedRuntime);
        const latestRuntimeEvents = asList(row?.latestRuntimeEvents);
        const latestRuntimeEvent = asRecord(latestRuntimeEvents[latestRuntimeEvents.length - 1]);
        const contextExecution = asRecord(row?.contextRoots?.execution);
        const notification = liveNotificationByMissionId.get(missionId) || null;
        const progress = progressPercentValue(row?.progress);
        const executionRoot =
          row?.executionRoot ||
          executionScope.executionRoot ||
          executionScope.execution_root ||
          delegatedRuntime.executionRoot ||
          delegatedRuntime.execution_root ||
          contextExecution.rootPath ||
          "";
        const worktreePath =
          row?.worktreePath ||
          executionScope.worktreePath ||
          executionScope.worktree_path ||
          delegatedRuntime.worktreePath ||
          delegatedRuntime.worktree_path ||
          "";
        const delegatePid = Number(row?.delegatePid || delegatedRuntime.pid || 0);
        const delegateSupervisorPid = Number(row?.delegateSupervisorPid || delegatedRuntime.supervisorPid || delegatedRuntime.supervisor_pid || 0);
        const latestEvent =
          row?.lastRuntimeEvent ||
          delegatedRuntime.lastEvent ||
          delegatedRuntime.last_event ||
          latestRuntimeEvent.message ||
          latestRuntimeEvent.detail ||
          "";
        const detail =
          latestEvent ||
          row?.delegateDetail ||
          row?.progressNextAction ||
          row?.turningPoint ||
          "No latest runtime event attached to this summary row.";
        return {
          id: missionId || `live-progress-${index}`,
          missionId,
          title: row?.name || row?.title || missionId || "Live mission",
          status: row?.status || row?.statusLabel || "live",
          tone: isBlockedBuilderRow(row) ? "warn" : isActiveBuilderRow(row) ? "good" : "neutral",
          progress,
          progressLabel: row?.progressLabel || row?.status || "",
          phase: row?.phase || executionScope.strategy || row?.delegateStatus || "summary",
          machine: row?.machineLabel || executionScope.hostLocality || delegatedRuntime.hostLocality || "host not reported",
          root: executionRoot || worktreePath || row?.workspacePath || "execution root not reported",
          delegate: row?.delegateId || delegatedRuntime.delegatedId || delegatedRuntime.delegated_id || "delegate not reported",
          pid: delegatePid || delegateSupervisorPid,
          updated: row?.updated || timestampLabel(delegatedRuntime.updatedAt || delegatedRuntime.updated_at || ""),
          detail,
          nextAction:
            row?.progressNextAction ||
            notification?.agentMessage ||
            notification?.detail ||
            notification?.message ||
            "Open Agent for the full runtime thread.",
          notification: notification ? notificationDisplayText(notification?.agentMessage || notification?.detail || notification?.message || notification?.title || "") : "",
        };
      })
    : [];
  const firstWatchdogProblem =
    asList(missionWatchdog?.problemRegistry?.problems).find(item => !["closed", "resolved", "dismissed"].includes(String(item?.status || "open").toLowerCase())) ||
    asList(missionWatchdog?.issues)[0] ||
    null;
  const firstLiveThreadLine =
    selectedThreadRows.map(item => firstUsefulRuntimeLine(agentMessageDisplayDetail(item))).find(Boolean) ||
    selectedThreadRows.map(item => item.title || item.label || "").find(Boolean) ||
    "";
  const selectedMissionProgressValue =
    selectedProgressValue ??
    progressPercentValue(selectedMissionRow?.progress);
  const liveControlRailRows = isLiveBackend ? [
    {
      id: "mission",
      label: "Mission",
      value: selectedMissionProgressValue == null ? titleizeToken(selectedMissionRow?.status || "Live") : `${selectedMissionProgressValue}%`,
      detail: selectedMissionRow?.name || selectedMissionRow?.title || "No selected mission row",
      tone: liveBlockedCount > 0 ? "warn" : liveActiveCount > 0 ? "good" : "neutral",
      action: "Open Agent",
      disabled: !selectedMissionId,
      onClick: () => onOpenBuilderDetail?.(selectedMissionId),
    },
    {
      id: "agent",
      label: "Agent report",
      value: selectedThreadRows.length ? `${selectedThreadRows.length} live` : "Waiting",
      detail: firstLiveThreadLine || "No runtime report row returned for this mission yet.",
      tone: selectedThreadRows.length ? "good" : "warn",
      action: "Read thread",
      disabled: !selectedMissionId,
      onClick: () => onOpenBuilderDetail?.(selectedMissionId),
    },
    {
      id: "notify",
      label: "Notifications",
      value: `${liveNotificationRows.length} visible`,
      detail: latestNotification
        ? (latestNotification.agentMessage || latestNotification.detail || latestNotification.message || latestNotification.title || "Live notification")
        : "No live notification rows returned on this refresh.",
      tone: liveNotificationRows.length ? "good" : "warn",
      action: "All notifications",
      disabled: false,
      onClick: () => onRequestAction?.("notifications:show-live-stack"),
    },
    {
      id: "watchdog",
      label: "Watchdog",
      value: missionWatchdog ? `${missionWatchdog.issueCount || 0} issues` : "Pending",
      detail:
        firstWatchdogProblem?.firstRepairStep ||
        firstWatchdogProblem?.firstStep ||
        firstWatchdogProblem?.detail ||
        missionWatchdog?.nextAction ||
        "No live watchdog report returned yet.",
      tone: Number(missionWatchdog?.bad || 0) > 0 ? "bad" : Number(missionWatchdog?.warn || 0) > 0 ? "warn" : missionWatchdog ? "good" : "neutral",
      action: "Refresh",
      disabled: false,
      onClick: () => onRequestAction?.("watchdog:refresh"),
    },
  ] : [];
  const projectHealthRows = rows.map((row, index) => ({
    id: row?.id || `project-health-${index}`,
    title: row?.workspaceName || row?.description || row?.name || "Workspace",
    detail: row?.workspacePath || row?.lastRunMeta || (isLiveBackend ? "Workspace path missing in live NAS summary." : "No workspace path recorded."),
    activeCount: row?.status === "Completed" ? 0 : 1,
    blockedCount: Number(row?.blockedCount || 0),
    laneCount: Number(row?.delegatedLaneCount || 0),
    tone: Number(row?.blockedCount || 0) > 0 ? "warn" : row?.statusTone || "neutral",
  }));
  const projectRowsByWorkspaceId = new Map(
    asList(projectProgressHistory?.projects).map(item => [item.workspaceId, item]),
  );
  const schedulingQueueRows = asList(projectProgressHistory?.schedulingQueue).map((item, index) => {
    const project = projectRowsByWorkspaceId.get(item.workspaceId) || {};
    const counts = project.counts || {};
    const relatedHoldCount =
      asList(item.sameRootActiveWorkspaces).length +
      asList(item.dependencyActiveWorkspaces).length +
      asList(item.sameRootBlockedWorkspaces).length +
      asList(item.dependencyBlockedWorkspaces).length;
    return {
      ...item,
      rank: index + 1,
      title: item.workspaceName || project.workspaceName || item.workspaceId || "Workspace",
      activeCount: Number(counts.active || 0),
      queuedCount: Number(counts.queued || 0),
      blockedCount: Number(counts.blocked || 0),
      completedCount: Number(counts.completed || 0),
      relatedHoldCount,
    };
  });
  const builderQueuePressureRows = useMemo(() => {
    if (!missionWatchdog) return [];
    const seen = new Set();
    const rows = [];
    const pushQueuePressure = (sourceItem, sourceIndex) => {
      const item = asRecord(sourceItem);
      if (String(item.kind || "") !== "workspace_queue_pressure") return;
      const evidence = asList(item.evidence).map(value => String(value || ""));
      const evidenceValue = key => {
        const prefix = `${key}=`;
        const match = evidence.find(value => value.startsWith(prefix));
        return match ? match.slice(prefix.length) : "";
      };
      const scopeEvidence = asRecord(item.scopeEvidence);
      const missionId = item.missionId || item.mission_id || "";
      const blockingMissionId = item.blockingMissionId || evidenceValue("blockingMissionId");
      const key =
        item.problemId ||
        item.issueId ||
        `${missionId || "mission"}-${blockingMissionId || "slot"}-${sourceIndex}`;
      if (seen.has(key)) return;
      seen.add(key);
      const scopeSafety = item.scopeSafety || evidenceValue("scopeSafety") || "unknown";
      rows.push({
        key,
        missionId,
        blockingMissionId,
        missionTitle: item.missionTitle || item.title || "Queued mission",
        title: item.title || "Queued mission is waiting behind a long-running workspace slot",
        detail: item.detail || "The watchdog is holding this mission because another mission owns the active workspace slot.",
        firstRepairStep:
          item.firstRepairStep ||
          item.firstStep ||
          "Keep it queued or split the objective into a non-overlapping lane.",
        severity: item.severity || "info",
        scopeSafety,
        activeFileCount: Number(scopeEvidence.activeFileCount || evidenceValue("activeScopeFiles") || 0),
        queuedFileCount: Number(scopeEvidence.queuedFileCount || evidenceValue("queuedScopeFiles") || 0),
        overlapFiles: asList(scopeEvidence.overlapFiles).slice(0, 3),
        canParallelize: scopeSafety === "safe",
      });
    };
    asList(missionWatchdog.issues).forEach(pushQueuePressure);
    asList(missionWatchdog.problemRegistry?.problems).forEach(pushQueuePressure);
    return rows;
  }, [missionWatchdog]);
  const liveGuideRows = isLiveBackend ? [
    {
      id: "mission",
      label: "Mission",
      value: liveDataBlocked ? "Unavailable" : liveLoading ? "Connecting" : liveMissionCount ? `${liveMissionCount} live · ${liveActiveCount} active` : "No live rows",
      detail: liveDataBlocked
        ? liveSummaryContract.detail || "Mission counts are unavailable until the authenticated summary succeeds."
        : liveLoading
          ? liveSummaryContract.detail || "Neyvia is waiting for the authenticated control-room summary."
        : liveMissionCount
          ? `${liveRunningCount} running · ${liveQueuedCount} queued · ${liveBlockedCount} blocked`
          : "The NAS summary returned no mission rows; the UI does not show fixture missions.",
    },
    {
      id: "thread",
      label: "Agent thread",
      value: selectedThreadRows.length ? `${selectedThreadRows.length} current rows` : "No selected rows",
      detail: selectedThreadRows.length
        ? "Open Agent to inspect the selected mission transcript, runtime trace, and proof body."
        : "The selected mission has not returned detail messages yet.",
    },
    {
      id: "queue",
      label: "Queue",
      value: schedulingQueueRows.length ? `${schedulingQueueRows.length} ranked projects` : "No scheduler rows",
      detail: projectProgressHistory?.scheduler?.nextAction || "The live scheduler has not emitted a next action.",
    },
    {
      id: "notify",
      label: "Notifications",
      value: `${Number(liveDataStatus?.notificationCount || 0)} visible · ${missionAlertDetailLabel(liveDataStatus?.sliceNotificationCount)}`,
      detail: "Browser notifications use the first line of the live mission update and can be dismissed from the stack.",
    },
  ] : [];
  const missionAdvancementRows = isLiveBackend
    ? liveRows.slice(0, 5).map((row, index) => {
        const rowProgressValue = progressPercentValue(row?.progress);
        const status = row?.status || row?.statusLabel || "live";
        const missionId = row?.id || row?.missionId || row?.mission_id || "";
        const isSelectedMission = Boolean(
          missionId &&
          missionId === String(workbenchState?.missionId || "").trim(),
        );
        const progressValue =
          rowProgressValue == null && isSelectedMission
            ? selectedProgressValue
            : rowProgressValue;
        const laneCount = Number(row?.delegatedLaneCount || row?.runs || 0);
        const blockerCount = Number(row?.blockedCount || 0);
        return {
          id: missionId || `mission-advancement-${index}`,
          title: row?.name || row?.title || missionId || "Live mission",
          status,
          tone: blockerCount > 0 ? "warn" : isActiveBuilderRow(row) ? "good" : "neutral",
          progress: progressValue,
          progressKind: row?.progressKind || (row?.displayAsCompletion === false ? "non_completion_progress" : ""),
          progressLabel: row?.progressLabel || (row?.displayAsCompletion === false ? "Proof repair readiness" : ""),
          detail:
            (isSelectedMission ? workbenchState?.progress?.nextAction : "") ||
            row?.progressNextAction ||
            row?.turningPoint ||
            (isSelectedMission ? workbenchState?.progress?.source : "") ||
            row?.progressDetail ||
            row?.lastRunMeta ||
            "Waiting for the next live runtime update.",
          meta: [
            row?.runtimeId || row?.runtime || "",
            laneCount ? `${laneCount} lane${laneCount === 1 ? "" : "s"}` : "",
            row?.updated || "",
          ].filter(Boolean).join(" · "),
        };
      })
    : [];
  const systemAdvancementRows = isLiveBackend ? [
    systemAuditDigest?.redTeamEscalation?.historyRows ? {
      id: "red-team",
      label: "Red-team pressure",
      value: `${systemAuditDigest.redTeamEscalation.latestResistanceScore || 0} resistance`,
      detail: `${systemAuditDigest.redTeamEscalation.historyRows} rows · next ${systemAuditDigest.redTeamEscalation.nextAttemptBudget || 0} attempts · pressure ${systemAuditDigest.redTeamEscalation.currentPressureIndex || 0} -> ${systemAuditDigest.redTeamEscalation.nextPressureIndex || 0}`,
    } : null,
    systemAuditDigest?.watchdogSelfImprovement?.schema ? {
      id: "watchdog",
      label: "Watchdog learning",
      value: `${systemAuditDigest.watchdogSelfImprovement.historyRows || 0} receipts`,
      detail: systemAuditDigest.watchdogSelfImprovement.trendReady
        ? `${systemAuditDigest.watchdogSelfImprovement.completedReceipts || 0} completed · next ${systemAuditDigest.watchdogSelfImprovement.nextAttemptBudget || 0} attempts`
        : systemAuditDigest.watchdogSelfImprovement.nextAction,
    } : null,
    agentProofBundleLoaded ? {
      id: "agent-proof-bundle",
      label: "Agent proof",
      value: agentProofBundleComplete ? "Complete bundle" : titleizeToken(agentProofBundleStatus),
      detail: agentProofBundleEvidenceLine || "Latest authenticated Agent proof bundle is indexed.",
      tone: agentProofBundleTone,
    } : null,
    systemAuditDigest?.mustBeatStatus ? {
      id: "t3",
      label: "T3 comparison",
      value: `${Number(systemAuditDigest?.mustBeatStatus?.ahead || 0)}/${Number(systemAuditDigest?.mustBeatStatus?.total || 7)} ahead`,
      detail: Number(systemAuditDigest?.mustBeatStatus?.deficitCount || 0)
        ? `${Number(systemAuditDigest?.mustBeatStatus?.deficitCount || 0)} deficit${Number(systemAuditDigest?.mustBeatStatus?.deficitCount || 0) === 1 ? "" : "s"} still block the must-beat target.`
        : systemAuditDigest?.t3Reference?.latestObservedRelease || "All tracked categories are ahead.",
    } : null,
    publicLaunchReadiness?.status ? {
      id: "public-launch",
      label: "Public launch",
      value: titleizeToken(publicLaunchReadiness.status),
      detail: publicLaunchReadiness.nextAction || "Attach current public-web and publication proof.",
    } : null,
  ].filter(Boolean) : [];
  const t3DeficitRows = asList(systemAuditDigest?.deficits);
  const t3ImprovementRows = asList(systemAuditDigest?.improvementQueue);
  const t3RepairRows = (t3DeficitRows.length > 0 ? t3DeficitRows : t3ImprovementRows)
    .slice(0, 4)
    .map((item, index) => ({
      id: item.id || item.category || item.title || `t3-repair-${index}`,
      category: item.category || item.title || "System repair",
      detail: item.blockingGap || item.detail || systemAuditDigest?.scoreCapReason || "Fluxio is not ahead in this category yet.",
      nextAction: item.nextAction || item.nextMove || item.repairAction || "Open the repair lane and attach proof.",
      delta: Number(item.delta ?? (Number(item.fluxioScore || 0) - Number(item.t3Score || 0))),
      fluxioScore: item.fluxioScore,
      t3Score: item.t3Score,
      lane: item.lane || "T3 parity",
      priority: item.priority || index + 1,
      raw: item,
    }));
  const t3AheadCount = Number(systemAuditDigest?.mustBeatStatus?.ahead || 0);
  const t3TotalCount = Number(systemAuditDigest?.mustBeatStatus?.total || 0);
  const t3DeficitCount = Number(systemAuditDigest?.mustBeatStatus?.deficitCount || t3DeficitRows.length || 0);
  const systemLossBreakdown = systemAuditDigest?.systemLossBreakdown || {};
  const systemLossHasOutOf20 = Number.isFinite(Number(systemLossBreakdown.averageScoreOutOf20));
  const systemLossScore = Number(systemLossBreakdown.averageScoreOutOf20 || 0).toFixed(1).replace(/\.0$/, "");
  const systemLossAmount = Number(systemLossBreakdown.averageLossOutOf20 || 0).toFixed(1).replace(/\.0$/, "");
  const systemLossAhead = Number(systemLossBreakdown.mustBeatStatus?.ahead ?? t3AheadCount);
  const systemLossTotal = Number(systemLossBreakdown.mustBeatStatus?.total ?? (t3TotalCount || 7));
  const systemLossHeadline = systemLossHasOutOf20
    ? `${systemLossScore}/20 · gap ${systemLossAmount}/20`
    : `gap pressure ${Number(systemLossBreakdown.score || 0)}/100 · ${titleizeToken(systemLossBreakdown.severity || "low")}`;
  const systemLossSubline = systemLossHasOutOf20
    ? `${systemLossAhead}/${systemLossTotal} T3 categories ahead`
    : systemLossBreakdown.nextAction || "Keep sampling live outcomes.";
  const systemLossDriverRows = asList(systemLossBreakdown.drivers).slice(0, 4).map((item, index) => ({
    id: item.id || item.category || item.title || `system-loss-${index}`,
    lane: item.lane || item.category || "System",
    loss: item.lossOutOf20 ?? item.loss ?? 0,
    title: item.category || item.title || "Loss driver",
    detail: item.primaryGap || item.detail || item.evidence || item.nextAction || "Keep collecting live proof.",
    nextAction: item.nextAction || "",
  }));
  const designDebtSummary = systemAuditDigest?.designDebtSummary || {};
  const designDebtRows = asList(designDebtSummary.rows);
  const goalCompletionAudit = systemAuditDigest?.goalCompletionAudit || {};
  const goalCompletionRows = asList(goalCompletionAudit.rows);
  const missionAdvancementSummary = systemAuditDigest?.missionAdvancementSummary || {};
  const missionProofAdvancementRows = asList(missionAdvancementSummary.rows);
  const operatorNextPath = systemAuditDigest?.operatorNextPath || {};
  const operatorNextPathSteps = asList(operatorNextPath.steps);
  const speedSupervisorSummary = systemAuditDigest?.speedSupervisorSummary || {};
  const speedSupervisorRows = asList(speedSupervisorSummary.rows);
  const topQueueRow = schedulingQueueRows[0] || null;
  const queueFirstHeldCount = schedulingQueueRows.filter(item => item.safeToLaunch === false).length;
  const queueFirstNotificationCount = Number(liveDataStatus?.notificationCount || 0);
  const queueFirstSliceCount = Number(liveDataStatus?.sliceNotificationCount || 0);
  const liveControlState = liveDataStatus?.liveControlState || {};
  const runtimeRouteProof = liveDataStatus?.runtimeRouteProof || {};
  const runtimeProofReceipt = runtimeRouteProof?.proof || {};
  const runtimeProofVerified = Boolean(runtimeRouteProof?.minimaxM3Verified);
  const runtimeFrontendProvider =
    runtimeProofReceipt.provider || runtimeRouteProof.frontendExecutorProvider || "minimax";
  const runtimeFrontendModel =
    runtimeProofReceipt.model || runtimeRouteProof.frontendExecutorModel || "MiniMax-M3";
  const runtimeProofRows = [
    {
      label: "Hermes binary",
      value: runtimeRouteProof?.hermesCommandVisible ? "Visible" : "Missing",
      detail: runtimeRouteProof?.hermesVersion || runtimeRouteProof?.hermesCommand || "No live Hermes command on backend PATH.",
      tone: runtimeRouteProof?.hermesCommandVisible ? "good" : "bad",
    },
    {
      label: "Frontend executor",
      value: runtimeProofVerified ? `${runtimeFrontendProvider} / ${runtimeFrontendModel} verified` : "Proof pending",
      detail: runtimeProofVerified
        ? `${runtimeFrontendProvider} / ${runtimeFrontendModel} · ${runtimeProofReceipt.elapsedMs || 0}ms`
        : "Run a Hermes MiniMax-M3 chat once; Builder will show the resulting backend receipt.",
      tone: runtimeProofVerified ? "good" : "warn",
    },
    {
      label: "Proof source",
      value: runtimeProofReceipt?.checkedAt ? "Recorded" : "Not recorded",
      detail: runtimeProofReceipt?.checkedAt || runtimeRouteProof?.source || "No authenticated runtime receipt yet.",
      tone: runtimeProofReceipt?.checkedAt ? "good" : "warn",
    },
  ];
  const zeroActiveQueueHealthy = Boolean(
    liveControlState.zeroActiveQueueHealthy ||
      (schedulingQueueRows.length > 0 && liveActiveCount === 0 && liveQueuedCount === 0 && liveBlockedCount === 0),
  );
  const liveControlStateLabel = zeroActiveQueueHealthy
    ? "Healthy zero-active state"
    : liveActiveCount > 0
      ? "Active mission state"
      : "Ready for launch";
  const liveControlStateDetail = zeroActiveQueueHealthy
    ? (liveControlState.detail || "No mission is running; the NAS scheduler queue remains visible and actionable.")
    : (liveControlState.detail || workbenchState?.progress?.nextAction || "Builder is reading current NAS summary data.");
  const selectedTimelineTitle =
    selectedMissionRow?.name || selectedMissionRow?.title || "";
  const selectedMissionLiveStatus = String(selectedMissionRow?.status || selectedMissionRow?.state || "").trim().toLowerCase();
  const selectedMissionPlannerStatus = String(selectedMissionRow?.plannerLoopStatus || selectedMissionRow?.planner_loop_status || "").trim().toLowerCase();
  const selectedMissionIsRunning = (
    ["running", "active", "launching"].includes(selectedMissionLiveStatus) ||
    ["running", "active", "launching"].includes(selectedMissionPlannerStatus)
  );
  const builderHasRunningMission = liveActiveCount > 0 || liveRunningCount > 0 || selectedMissionIsRunning;
  const builderTimelineHeadline = liveDataUntrusted
    ? liveLoading ? "Loading live mission data" : "Mission timeline unavailable"
    : builderHasRunningMission && selectedTimelineTitle
      ? `Running: ${selectedTimelineTitle}`
      : selectedTimelineTitle || (topQueueRow ? `Next: #${topQueueRow.rank} ${topQueueRow.title}` : "Ready for the next mission");
  const builderTimelineContext = liveDataUntrusted
    ? liveSummaryContract.detail || "Refresh the authenticated summary before using timeline actions."
    : topQueueRow
      ? `Next queued: #${topQueueRow.rank} ${topQueueRow.title} · ${topQueueRow.safeToLaunch ? "safe to launch" : "held"}`
      : liveControlStateDetail;
  const completedBuilderTimelineRows = builderTimelineShowDone
    ? metricRows
        .filter(item => {
          const status = String(item?.status || item?.state || "").trim().toLowerCase();
          return ["completed", "done"].includes(status);
        })
        .slice(0, 2)
        .map((item, index) => ({
          id: `completed-${item.id || item.missionId || item.mission_id || index}`,
          selected: false,
          lane: "Done",
          title: item.name || item.title || "Completed mission",
          detail: item.summary || item.turningPoint || "Completed mission remains visible because completed rows are enabled.",
          progress: 100,
          start: Math.min(82, 54 + index * 12),
          span: 30,
          tone: "good",
          meta: "Done",
          phaseLabel: "Done",
          checkpointLabel: "proof archived",
          dependencyLabel: "complete",
          actionLabel: "Open",
          onClick: () => onOpenBuilderDetail?.(item.id || item.missionId || item.mission_id),
        }))
    : [];
  const builderTimelineRows = [
    selectedMissionId ? {
      id: `mission-${selectedMissionId}`,
      selected: true,
      lane: builderHasRunningMission ? "Running" : "Selected",
      title: selectedMissionRow?.name || selectedMissionRow?.title || "Selected live mission",
      detail: workbenchState?.progress?.nextAction || selectedMissionRow?.turningPoint || selectedMissionRow?.summary || "Open Agent for the current thread and proof.",
      progress: selectedMissionProgressValue == null ? 38 : selectedMissionProgressValue,
      start: 2,
      span: Math.max(22, Math.min(88, selectedMissionProgressValue == null ? 42 : selectedMissionProgressValue)),
      tone: liveBlockedCount > 0 ? "warn" : builderHasRunningMission ? "good" : "neutral",
      meta: selectedThreadRows.length ? `${selectedThreadRows.length} rows` : titleizeToken(selectedMissionRow?.status || "live"),
      phaseLabel: builderHasRunningMission ? "Now" : "Selected",
      checkpointLabel: selectedMissionProgressValue == null ? "progress pending" : `${selectedMissionProgressValue}% state`,
      dependencyLabel: selectedThreadRows.length ? "thread proof ready" : "open Agent proof",
      actionLabel: "Agent",
      onClick: () => onOpenBuilderDetail?.(selectedMissionId),
    } : null,
    ...schedulingQueueRows.slice(0, 4).map((item, index) => ({
      id: `queue-${item.workspaceId || item.rank || index}`,
      selected: false,
      lane: `Queue ${item.rank || index + 1}`,
      title: item.title || "Queued project",
      detail: item.recommendedAction || item.reason || projectProgressHistory?.scheduler?.nextAction || "Review before launch.",
      progress: item.safeToLaunch ? 18 : 8,
      start: Math.min(72, 16 + index * 14),
      span: item.safeToLaunch ? 24 : 18,
      tone: item.safeToLaunch ? "good" : "warn",
      meta: item.safeToLaunch ? "Safe" : item.activeCount ? `${item.activeCount} active` : item.blockedCount ? `${item.blockedCount} blocked` : "Held",
      phaseLabel: index === 0 ? "Next" : "Queued",
      checkpointLabel: item.safeToLaunch ? "ready window" : "dependency hold",
      dependencyLabel: item.safeToLaunch ? "scope safe" : "wait for active mission",
      actionLabel: item.safeToLaunch ? "Launch" : "Open",
      onClick: () => item.workspaceId && onSelectProject?.(item.workspaceId),
    })),
    ...reviewRows.slice(0, 2).map((item, index) => ({
      id: `blocked-${item.id || item.missionId || index}`,
      selected: false,
      lane: "Blocked",
      title: item.name || item.title || "Blocked mission",
      detail: item.turningPoint || item.nextAction || item.summary || "Inspect proof before continuing.",
      progress: progressPercentValue(item.progress) ?? 12,
      start: 10 + index * 18,
      span: 28,
      tone: "bad",
      meta: titleizeToken(item.status || "blocked"),
      phaseLabel: "Blocked",
      checkpointLabel: titleizeToken(item.status || "needs repair"),
      dependencyLabel: "proof required",
      actionLabel: "Inspect",
      onClick: () => onOpenBuilderDetail?.(item.id || item.missionId || item.mission_id),
    })),
    ...completedBuilderTimelineRows,
  ].filter(Boolean).slice(0, builderTimelineShowDone ? 8 : 6);
  const builderTimelineIsEmpty = builderTimelineRows.length === 0;
  const builderTimelineProofRows = [
    {
      label: "Agent thread",
      value: selectedThreadRows.length ? `${selectedThreadRows.length} live` : "Waiting",
      detail: firstLiveThreadLine || "Open Agent for the selected mission transcript.",
      tone: selectedThreadRows.length ? "good" : "warn",
    },
    {
      label: "Verifier",
      value: proofDiffRows.length ? `${proofDiffRows.length} rows` : titleizeToken(goalCompletionAudit?.status || "proof"),
      detail: goalCompletionAudit?.nextAction || workbenchState?.progress?.nextAction || "Run output from Agent when the diff is ready.",
      tone: proofDiffRows.length || goalCompletionAudit?.schema ? "good" : "neutral",
    },
    {
      label: "Queue",
      value: schedulingQueueRows.length ? `${schedulingQueueRows.length} ranked` : "Empty",
      detail: topQueueRow?.recommendedAction || topQueueRow?.reason || projectProgressHistory?.scheduler?.nextAction || "No scheduler action is pending.",
      tone: topQueueRow?.safeToLaunch ? "good" : topQueueRow ? "warn" : "neutral",
    },
  ];
  const builderOperatorDockRows = [
    {
      id: "mission-state",
      label: "State",
      value: selectedMissionProgressValue == null ? titleizeToken(selectedMissionRow?.status || "Live") : `${selectedMissionProgressValue}%`,
      detail: workbenchState?.progress?.label || workbenchState?.progress?.nextAction || titleizeToken(selectedMissionRow?.status || "Live mission"),
      tone: liveBlockedCount > 0 ? "warn" : liveActiveCount > 0 ? "good" : "neutral",
    },
    {
      id: "thread",
      label: "Thread",
      value: selectedThreadRows.length ? `${selectedThreadRows.length} live` : "Open Agent",
      detail: firstLiveThreadLine || "Mission transcript and latest runtime messages.",
      action: "Agent",
      disabled: !selectedMissionId,
      onClick: () => onOpenBuilderDetail?.(selectedMissionId),
      tone: selectedThreadRows.length ? "good" : "warn",
    },
    {
      id: "proof",
      label: "Proof",
      value: runtimeProofVerified ? `${runtimeFrontendProvider} / ${runtimeFrontendModel}` : "Pending",
      detail: runtimeProofVerified ? "Hermes backend route verified." : "Run output from Agent when the route is ready.",
      action: "Verify",
      onClick: () => onRequestAction?.("run:proof"),
      tone: runtimeProofVerified ? "good" : "warn",
    },
    {
      id: "queue",
      label: "Queue",
      value: schedulingQueueRows.length ? `${schedulingQueueRows.length} ranked` : "Clear",
      detail: topQueueRow?.title || projectProgressHistory?.scheduler?.nextAction || "No queued project is blocking launch.",
      action: "Queue",
      disabled: !topQueueRow?.workspaceId,
      onClick: () => onSelectProject?.(topQueueRow?.workspaceId),
      tone: topQueueRow?.safeToLaunch ? "good" : topQueueRow ? "warn" : "neutral",
    },
  ];
  const storageTriageSummary = systemAuditDigest?.storageTriageSummary || {};
  const nasStoragePressure = systemAuditDigest?.nasStoragePressure || {};
  const nasStorageAvailableBytes = Number(nasStoragePressure.availableBytes || 0);
  const nasStorageUsedPercent = Number(nasStoragePressure.usedPercent || 0);
  const nasStorageStatusKey = String(nasStoragePressure.status || "").trim().toLowerCase();
  const nasStorageProbeFailed =
    Boolean(nasStoragePressure.probeTimedOut) || Boolean(nasStoragePressure.probeConnectFailed);
  const nasStorageMeasuredUsageAvailable = Boolean(
    nasStoragePressure.measuredUsageAvailable ?? !nasStorageProbeFailed,
  );
  const nasStorageHasEvidence = Boolean(
    nasStoragePressure.schema ||
      nasStoragePressure.checkedAt ||
      nasStoragePressure.source ||
      nasStorageStatusKey,
  );
  const nasStorageCheckedAt = String(
    nasStoragePressure.checkedAt ||
      nasStoragePressure.generatedAt ||
      systemAuditDigest?.checkedAt ||
      systemAuditDigest?.generatedAt ||
      "",
  );
  const nasStorageUsageLine = nasStorageMeasuredUsageAvailable
    ? `${nasStorageUsedPercent || storageTriageSummary.usedPercent || 0}% used · ${storageTriageSummary.generatedCandidateCount || 0} generated cleanup`
    : `usage unverified · ${storageTriageSummary.generatedCandidateCount || 0} generated cleanup`;
  const nasStorageMeasuredPressure =
    nasStorageHasEvidence &&
    nasStorageMeasuredUsageAvailable &&
    (nasStorageStatusKey === "critical" ||
      nasStorageStatusKey === "full" ||
      nasStorageAvailableBytes <= 0 ||
      nasStorageUsedPercent >= 99);
  const nasStorageUnverified =
    !nasStorageHasEvidence ||
    nasStorageProbeFailed ||
    !nasStorageMeasuredUsageAvailable;
  const nasStorageBlockDetail = nasStorageMeasuredPressure
    ? `${nasStoragePressure.mount || "/volume1/Saclay"} reports ${nasStorageUsedPercent}% used with ${nasStorageAvailableBytes} available bytes. Mission resume stays blocked until real headroom returns.`
    : !nasStorageHasEvidence
      ? `${nasStoragePressure.mount || "/volume1/Saclay"} needs a live NAS storage check because no current df evidence is loaded. This is not measured full; the UI must not treat this as a measured full disk.`
      : `${nasStoragePressure.mount || "/volume1/Saclay"} usage is unverified because the bounded NAS probe did not return df data. This is not measured full; the UI must not treat this as a measured full disk. Mission resume needs a fresh NAS check or a local workspace.`;
  const storageTriageRows = asList(storageTriageSummary.rows);
  const storageOperatorHandoff = storageTriageSummary?.handoff || {};
  const storageAdminChecklist = asList(storageOperatorHandoff.adminChecklist);
  const deploymentDurabilitySummary = systemAuditDigest?.deploymentDurabilitySummary || {};
  const deploymentTemporaryCount = Number(deploymentDurabilitySummary.temporarySymlinkCount || 0);
  const deploymentDurabilityBlocked =
    deploymentDurabilitySummary.schema &&
    deploymentDurabilitySummary.durable === false;
  const nasStorageBlocked = nasStorageMeasuredPressure;
  const nasStorageReceiptState = nasStorageMeasuredPressure
    ? "blocked"
    : nasStorageUnverified
      ? "waiting"
      : "clear";
  const nasStorageReceiptLine = builderNasRefreshRequestedAt
    ? [
        `Refresh requested ${timestampLabel(builderNasRefreshRequestedAt)}`,
        nasStorageHasEvidence
          ? `${titleizeToken(nasStorageStatusKey || "reported")} · ${nasStorageUsageLine}`
          : "waiting for df evidence",
      ].filter(Boolean).join(" · ")
    : nasStorageHasEvidence
      ? [
          nasStorageCheckedAt ? `Latest check ${timestampLabel(nasStorageCheckedAt)}` : "NAS check loaded",
          `${titleizeToken(nasStorageStatusKey || "reported")} · ${nasStorageUsageLine}`,
        ].filter(Boolean).join(" · ")
      : "No NAS df receipt loaded yet.";
  const nasStorageReceiptTitle = [
    nasStoragePressure.mount || "/volume1/Saclay",
    nasStoragePressure.source || storageTriageSummary.source || "",
    nasStorageCheckedAt || "",
  ].filter(Boolean).join(" · ");
  const handleBuilderBlockerAction = item => {
    if (item?.ctaAction === "watchdog:refresh") {
      setBuilderNasRefreshRequestedAt(new Date().toISOString());
    }
    onRequestAction?.(item?.ctaAction, item);
  };
  const liveMissionOutputQuality = systemAuditDigest?.liveMissionOutputQuality || {};
  const missionArtifactRepairPlan = systemAuditDigest?.missionArtifactRepairPlan || {};
  const missionArtifactRepairRows = asList(missionArtifactRepairPlan.repairs);
  const missionArtifactRepairStorage = missionArtifactRepairPlan.storagePreflight || {};
  const artifactRepairRows = missionArtifactRepairRows.length > 0
    ? missionArtifactRepairRows
    : asList(liveMissionOutputQuality.repairMissionRows);
  const artifactRepairCount = Number(
    missionArtifactRepairPlan.repairMissionCount ||
      missionArtifactRepairRows.length ||
      liveMissionOutputQuality.repairMissionCount ||
      artifactRepairRows.length ||
      liveMissionOutputQuality.weakMissionCount ||
      0,
  );
  const goalArtifactRepairCount = artifactRepairCountFromGoalRows(goalCompletionRows);
  const firstViewportArtifactRepairCount = Math.max(artifactRepairCount, goalArtifactRepairCount);
  const artifactRepairCanResume = missionArtifactRepairRows.length > 0
    ? missionArtifactRepairRows.some(item => item?.canResumeNow !== false)
    : missionArtifactRepairStorage?.canResume !== false;
  const artifactRepairBlockedByCurrentStorage = artifactRepairCanResume === false && nasStorageBlocked;
  const artifactRepairBlocked =
    String(missionArtifactRepairPlan.status || "").trim().toLowerCase() === "repairs_blocked_by_nas_storage" ||
    String(missionArtifactRepairPlan.status || "").trim().toLowerCase() === "repairs_ready" ||
    String(liveMissionOutputQuality.status || "").trim().toLowerCase() === "needs_artifact_repair" ||
    firstViewportArtifactRepairCount > 0;
  const browserDependencyPreflight = asRecord(missionWatchdog?.browserDependencyPreflight);
  const browserDependencyRepairPlan = asRecord(browserDependencyPreflight.repairPlan);
  const browserDependencyStatus = String(browserDependencyPreflight.status || "").trim().toLowerCase();
  const browserDependencyBlocked = Boolean(
    browserDependencyPreflight.schema &&
      !browserDependencyPreflight.browserProofAvailable &&
      browserDependencyStatus &&
      browserDependencyStatus !== "passed",
  );
  const browserDependencyMissingLibraries = asList(browserDependencyPreflight.missingLibraries);
  const browserDependencyRepairCommand = asList(browserDependencyRepairPlan.commands)[0]?.command || browserDependencyPreflight.installHint || "";
  const criticalBlockerRows = [
    deploymentDurabilityBlocked ? {
      id: "deployment-durability",
      label: "Deployment durability",
      title: deploymentDurabilitySummary.headline || "NAS deployment is not durable",
      detail: deploymentTemporaryCount
        ? `${deploymentTemporaryCount} active release path${deploymentTemporaryCount === 1 ? "" : "s"} point into /tmp. The app is working now, but this recovery patch is not reboot-durable.`
        : "The deployment is live, but the audit did not prove durable writable release paths.",
      action: deploymentDurabilitySummary.nextAction || "Free durable NAS space, write the patched files into the release, restart, and rerun live verification.",
      tone: "bad",
    } : null,
    (nasStorageBlocked || nasStorageUnverified) ? {
      id: "nas-storage-pressure",
      label: "NAS write check",
      title: nasStorageMeasuredPressure ? "NAS measured storage pressure" : "NAS write state unverified",
      detail: nasStorageBlockDetail,
      action: nasStorageMeasuredPressure
        ? nasStoragePressure.nextAction || "Free volume/snapshot space, then rerun storage pressure verification."
        : nasStoragePressure.nextAction || "Rerun the bounded NAS storage probe or switch this mission to a local workspace.",
      ctaLabel: nasStorageMeasuredPressure ? "Refresh storage check" : "Rerun NAS check",
      ctaAction: "watchdog:refresh",
      ctaTone: nasStorageMeasuredPressure ? "bad" : "warn",
      receiptLine: nasStorageReceiptLine,
      receiptState: nasStorageReceiptState,
      receiptTitle: nasStorageReceiptTitle,
      tone: nasStorageMeasuredPressure ? "bad" : "warn",
    } : null,
    browserDependencyBlocked ? {
      id: "browser-dependency-preflight",
      label: "Browser proof dependencies",
      title:
        browserDependencyStatus === "missing_browser"
          ? "Chromium is missing for browser proof"
          : browserDependencyStatus === "dependency_missing"
            ? `${browserDependencyMissingLibraries.length || 1} browser library dependency${(browserDependencyMissingLibraries.length || 1) === 1 ? "" : "ies"} missing`
            : "Browser proof preflight failed",
      detail:
        browserDependencyPreflight.error ||
        browserDependencyRepairPlan.nextAction ||
        "Browser proof cannot run until the runtime host can launch Chromium.",
      action:
        browserDependencyRepairCommand ||
        browserDependencyRepairPlan.nextAction ||
        "Run browser-deps-preflight --repair on the runtime host.",
      ctaLabel: browserDependencyRepairPlan.status === "ready_to_repair" ? "Run repair" : "Refresh preflight",
      ctaAction: browserDependencyRepairPlan.status === "ready_to_repair" ? "browser-deps:repair" : "watchdog:refresh",
      ctaTone: browserDependencyRepairPlan.status === "ready_to_repair" ? "warn" : "bad",
      receiptLine:
        browserDependencyPreflight.receiptPath ||
        browserDependencyRepairPlan.nextAction ||
        "No browser dependency receipt path reported.",
      receiptState: browserDependencyRepairPlan.status || browserDependencyStatus,
      receiptTitle: browserDependencyMissingLibraries.join(", ") || browserDependencyPreflight.chromeExecutable || "",
      command: browserDependencyRepairCommand,
      tone: browserDependencyRepairPlan.status === "ready_to_repair" ? "warn" : "bad",
    } : null,
    artifactRepairBlocked ? {
      id: "artifact-repair-gate",
      label: "Mission proof",
      title: artifactRepairCanResume === false
        ? artifactRepairBlockedByCurrentStorage
          ? `${firstViewportArtifactRepairCount || 1} artifact repair${(firstViewportArtifactRepairCount || 1) === 1 ? "" : "s"} blocked by NAS storage`
          : `${firstViewportArtifactRepairCount || 1} artifact repair${(firstViewportArtifactRepairCount || 1) === 1 ? "" : "s"} waiting for proof`
        : `${firstViewportArtifactRepairCount || 1} artifact repair gate${(firstViewportArtifactRepairCount || 1) === 1 ? "" : "s"} open`,
      detail:
        missionArtifactRepairPlan.nextAction ||
        liveMissionOutputQuality.nextAction ||
        "Resume failed missions only with a hard artifact gate and real runtime-output body.",
      action:
        artifactRepairCanResume === false
          ? artifactRepairBlockedByCurrentStorage
            ? "Repair rows are visible, but resume remains disabled until NAS storage preflight passes."
            : "Repair rows are visible, but resume remains disabled by stale or missing proof preflight, not a measured NAS-full state."
          : artifactRepairRows[0]?.command || artifactRepairRows[0]?.action || "Open the failed mission in Agent and Workbench proof.",
      tone: "warn",
      missionId: artifactRepairRows[0]?.missionId || artifactRepairRows[0]?.mission_id || "",
      canResume: artifactRepairCanResume,
    } : null,
  ].filter(Boolean);
  const builderNextSafeAction = (() => {
    if (liveDataBlocked) {
      return {
        state: "unavailable",
        label: liveSummaryContract.label || "Live data unavailable",
        title: "Mission counts are not trustworthy",
        detail: liveSummaryContract.detail || "Refresh the authenticated control-room summary before launching or continuing work.",
        primaryLabel: "Refresh live data",
        primaryDisabled: false,
        onPrimary: () => onRequestAction?.("builder:refresh"),
        secondaryLabel: "Launch locked",
        secondaryDisabled: true,
        onSecondary: undefined,
      };
    }
    if (liveLoading) {
      return {
        state: "loading",
        label: "Connecting",
        title: "Loading authenticated mission data",
        detail: liveSummaryContract.detail || "Neyvia is waiting for the control-room summary.",
        primaryLabel: "Refresh",
        primaryDisabled: true,
        onPrimary: undefined,
        secondaryLabel: "Launch locked",
        secondaryDisabled: true,
        onSecondary: undefined,
      };
    }
    if (nasStorageBlocked) {
      return {
        state: "blocked",
        label: "Storage gate",
        title: "Do not launch until NAS storage is repaired",
        detail: nasStorageBlockDetail,
        primaryLabel: "Refresh watchdog",
        primaryDisabled: false,
        onPrimary: () => onRequestAction?.("watchdog:refresh"),
        secondaryLabel: selectedMissionId ? "Open Agent" : "Open queue",
        secondaryDisabled: !selectedMissionId,
        onSecondary: () => onOpenBuilderDetail?.(selectedMissionId),
      };
    }
    if (artifactRepairBlocked && selectedMissionId) {
      return {
        state: "repair",
        label: "Proof repair",
        title: "Open the selected mission before dispatching more work",
        detail: missionArtifactRepairPlan.nextAction || liveMissionOutputQuality.nextAction || "Repair proof gates in Agent and Workbench before launching more queue items.",
        primaryLabel: "Open Agent",
        primaryDisabled: false,
        onPrimary: () => onOpenBuilderDetail?.(selectedMissionId),
        secondaryLabel: "Verify",
        secondaryDisabled: false,
        onSecondary: () => onRequestAction?.("run:proof"),
      };
    }
    if (topQueueRow?.safeToLaunch) {
      return {
        state: "ready",
        label: "Queue ready",
        title: `Launch or inspect #${topQueueRow.rank} ${topQueueRow.title}`,
        detail: topQueueRow.recommendedAction || topQueueRow.reason || "The scheduler says the top queued project is safe to launch.",
        primaryLabel: "Launch next mission",
        primaryDisabled: false,
        onPrimary: () =>
          onRequestAction?.("launch:mission", {
            sourceSurface: "builder",
            targetMissionId: topQueueRow.targetMissionId || topQueueRow.missionId || "",
            workspaceId: topQueueRow.workspaceId || "",
          }),
        secondaryLabel: "Open top project",
        secondaryDisabled: !topQueueRow.workspaceId,
        onSecondary: () => onSelectProject?.(topQueueRow.workspaceId),
      };
    }
    if (topQueueRow) {
      return {
        state: "held",
        label: "Queue held",
        title: `Inspect #${topQueueRow.rank} ${topQueueRow.title}`,
        detail: topQueueRow.recommendedAction || topQueueRow.reason || "The scheduler is holding this project behind active or blocked workspace work.",
        primaryLabel: "Open top project",
        primaryDisabled: !topQueueRow.workspaceId,
        onPrimary: () => onSelectProject?.(topQueueRow.workspaceId),
        secondaryLabel: selectedMissionId ? "Open Agent" : "Verify",
        secondaryDisabled: !selectedMissionId,
        onSecondary: () => onOpenBuilderDetail?.(selectedMissionId),
      };
    }
    if (selectedMissionId) {
      return {
        state: liveActiveCount > 0 ? "active" : "ready",
        label: liveActiveCount > 0 ? "Mission active" : "Mission selected",
        title: selectedMissionRow?.name || selectedMissionRow?.title || "Open the selected mission",
        detail: workbenchState?.progress?.nextAction || selectedMissionRow?.turningPoint || "Inspect the live Agent thread and proof before dispatching another run.",
        primaryLabel: "Open Agent",
        primaryDisabled: false,
        onPrimary: () => onOpenBuilderDetail?.(selectedMissionId),
        secondaryLabel: "Verify",
        secondaryDisabled: false,
        onSecondary: () => onRequestAction?.("run:proof"),
      };
    }
    return {
      state: liveMissionCount ? "ready" : "empty",
      label: liveMissionCount ? "Ready" : "No live rows",
      title: liveMissionCount ? "Launch a mission when the objective is ready" : "Waiting for live Builder data",
      detail: liveControlStateDetail,
      primaryLabel: "Launch mission",
      primaryDisabled: Boolean(nasStorageBlocked),
      onPrimary: () => onRequestAction?.("launch:mission"),
      secondaryLabel: "Refresh",
      secondaryDisabled: false,
      onSecondary: () => onRequestAction?.("builder:refresh"),
    };
  })();
  const builderNextSafeActionPanel = isLiveBackend ? (
    <section
      className={`fluxos-builder-next-safe-action state-${builderNextSafeAction.state}`}
      aria-label="Builder next safe action"
      data-live-builder-next-safe-action="true"
      data-builder-next-safe-action-state={builderNextSafeAction.state}
      data-live-summary-contract={liveDataState}
    >
      <div>
        <span>{builderNextSafeAction.label}</span>
        <strong>{builderNextSafeAction.title}</strong>
        <p>{builderNextSafeAction.detail}</p>
      </div>
      <div className="fluxos-builder-next-safe-metrics" aria-label="Builder next safe action context">
        <article>
          <span>Queue</span>
          <strong>{liveDataUntrusted ? "—" : topQueueRow ? `#${topQueueRow.rank}` : schedulingQueueRows.length || "0"}</strong>
          <p>{liveDataUntrusted ? "unverified" : topQueueRow?.safeToLaunch ? "safe" : topQueueRow ? "held" : "none"}</p>
        </article>
        <article>
          <span>Blocked</span>
          <strong>{liveDataUntrusted ? "—" : liveBlockedCount}</strong>
          <p>{liveDataUntrusted ? "unverified" : nasStorageBlocked ? "storage" : artifactRepairBlocked ? "proof" : "live"}</p>
        </article>
      </div>
      <div className="fluxos-builder-next-safe-actions">
        <button
          data-builder-next-safe-action="primary"
          disabled={builderNextSafeAction.primaryDisabled}
          onClick={builderNextSafeAction.onPrimary}
          type="button"
        >
          {builderNextSafeAction.primaryLabel}
        </button>
        <button
          data-builder-next-safe-action="secondary"
          disabled={builderNextSafeAction.secondaryDisabled}
          onClick={builderNextSafeAction.onSecondary}
          type="button"
        >
          {builderNextSafeAction.secondaryLabel}
        </button>
      </div>
    </section>
  ) : null;
  const operatorPriorityRows = [
    ...systemLossDriverRows.slice(0, 2).map(item => ({
      id: `loss-${item.id}`,
      label: item.lane,
      title: item.title,
      detail: item.nextAction || item.detail,
      tone: Number(item.loss || 0) >= 3 ? "bad" : "warn",
    })),
    ...asList(systemAuditDigest?.badFirst).slice(0, 2).map((item, index) => ({
      id: `bad-first-${item.title || index}`,
      label: "Still weak",
      title: item.title || "Current gap",
      detail: item.detail || item.nextAction || "Open the related mission and attach proof.",
      tone: "warn",
    })),
  ].slice(0, 4);

  const guidedOrchestrationSetup = !props.selectedNeyviaConversation?.conversationId;
  const startGuidedOrchestration = async event => {
    event?.preventDefault?.();
    const objective = orchestrationGoal.trim();
    if (!objective || orchestrationStartState === "working") return;
    setOrchestrationStartState("working");
    const created = await props.onCreateNeyviaConversation?.("orchestration", {
      title: objective,
      metadata: {
        objective,
        setupMode: "automatic",
        routePolicy: "task-fit-connected-providers",
        suggestedRoles: ["planner", "builder", "reviewer"],
        skillLearning: "evidence-driven-review-gated",
      },
    });
    setOrchestrationStartState(created ? "idle" : "error");
  };

  if (guidedOrchestrationSetup) {
    return (
      <div
        className="fluxos-builder fluxos-orchestration-start"
        data-neyvia-product-mode="orchestration"
        data-orchestration-first-run="true"
      >
        {builderRouteDrawerOpen ? (
          <div className="fluxos-orchestration-drawer-layer" data-orchestration-drawer="true">
            <button
              aria-label="Close agent configuration"
              className="fluxos-orchestration-drawer-backdrop"
              onClick={() => setBuilderRouteDrawerOpen(false)}
              type="button"
            />
            <FluxioRoleRouteChooser
              layout="drawer"
              onClose={() => setBuilderRouteDrawerOpen(false)}
              onTutorialToggle={setBuilderRouteTutorialOpen}
              routeControls={props.routeControls}
              showLayoutSwitch={false}
              tutorialOpen={builderRouteTutorialOpen}
            />
          </div>
        ) : null}

        <main className="fluxos-orchestration-start-main">
          <div className="fluxos-orchestration-start-heading">
            <span>New orchestration</span>
            <h1>What should the team finish?</h1>
            <p>
              Describe the outcome once. Neyvia chooses a small task-fit team from your
              connected providers, keeps the work running, and brings back proof.
            </p>
          </div>

          <form className="fluxos-orchestration-goal-form" onSubmit={startGuidedOrchestration}>
            <label htmlFor="neyvia-orchestration-goal">Goal</label>
            <textarea
              autoFocus
              id="neyvia-orchestration-goal"
              onChange={event => {
                setOrchestrationGoal(event.target.value);
                if (orchestrationStartState === "error") setOrchestrationStartState("idle");
              }}
              placeholder="For example: find paid tasks I qualify for, rank them, and prepare the best applications."
              rows={5}
              value={orchestrationGoal}
            />
            {orchestrationStartState === "error" ? (
              <p className="fluxos-orchestration-start-error" role="alert">
                The durable orchestration could not be created. Check the backend connection and try again.
              </p>
            ) : null}
            <div className="fluxos-orchestration-start-actions">
              <button
                className="primary"
                disabled={!orchestrationGoal.trim() || orchestrationStartState === "working"}
                type="submit"
              >
                {orchestrationStartState === "working" ? "Starting…" : "Start orchestration"}
                <ArrowRight aria-hidden="true" size={15} />
              </button>
              <button onClick={() => props.onSetSurface?.("workflows")} type="button">
                Use a workflow
              </button>
              <button onClick={() => setBuilderRouteDrawerOpen(true)} type="button">
                Customize team
              </button>
            </div>
          </form>

          <div className="fluxos-orchestration-automatic-note">
            <Sparkles aria-hidden="true" size={16} />
            <div>
              <strong>Automatic by default</strong>
              <p>
                Planner, builder, and reviewer are routed to connected models by task fit.
                Completed runs score their skills from execution, verification, and your
                closeout; weak skills produce review-gated repair proposals.
              </p>
            </div>
          </div>

          {reusableAppSuggestion ? (
            <aside className="fluxos-reusable-app-suggestion">
              <span>Repeated use detected</span>
              <strong>{reusableAppSuggestion.summary}</strong>
              <button
                onClick={() =>
                  onRequestAction?.("ecosystem:build-repeated-app", reusableAppSuggestion)
                }
                type="button"
              >
                Prepare an app brief
              </button>
            </aside>
          ) : (
            <p className="fluxos-orchestration-learning-note">
              When a successful use case repeats, Neyvia can offer to turn it into an
              optional ecosystem app. Nothing is installed without your review.
            </p>
          )}
        </main>
      </div>
    );
  }

  return (
    <div className="fluxos-builder" data-builder-clarity-mode={normalizedBuilderClarityMode} data-live-summary-contract={liveDataState} data-neyvia-product-mode="orchestration">
      <section className="fluxos-builder-main">
        <div className="fluxos-section-head">
          <span>Orchestration</span>
          <strong>{isLiveBackend ? "Live mission readiness and multi-agent queue" : "Project readiness and multi-agent queue"}</strong>
          {isLiveBackend ? (
            <div className="fluxos-builder-clarity-switch" aria-label="Builder clarity mode" data-builder-clarity-switch="true">
              <button
                className={builderFocusMode ? "active" : ""}
                onClick={() => setLiveBuilderClarityMode("focus")}
                type="button"
              >
                Focus
              </button>
              <button
                className={!builderFocusMode ? "active" : ""}
                onClick={() => setLiveBuilderClarityMode("full")}
                type="button"
              >
                Full
              </button>
            </div>
          ) : null}
          <button
            className="fluxos-builder-route-configure"
            onClick={() => setBuilderRouteDrawerOpen(true)}
            type="button"
          >
            <Settings aria-hidden="true" size={14} strokeWidth={1.8} />
            Configure agents
          </button>
        </div>
        {builderRouteDrawerOpen ? (
          <div className="fluxos-orchestration-drawer-layer" data-orchestration-drawer="true">
            <button
              aria-label="Close agent configuration"
              className="fluxos-orchestration-drawer-backdrop"
              onClick={() => setBuilderRouteDrawerOpen(false)}
              type="button"
            />
            <FluxioRoleRouteChooser
              layout="drawer"
              onClose={() => setBuilderRouteDrawerOpen(false)}
              onTutorialToggle={setBuilderRouteTutorialOpen}
              routeControls={props.routeControls}
              showLayoutSwitch={false}
              tutorialOpen={builderRouteTutorialOpen}
            />
          </div>
        ) : null}
        <div
          className="fluxos-live-data-banner"
          aria-label="Live data source"
          data-live-data-state={liveDataState}
        >
          <span>{isLiveBackend ? liveSummaryContract.label || "Live data" : "Preview data"}</span>
          <strong>{liveDataBlocked ? "Mission state unavailable" : liveDataStatus?.source || (isLiveBackend ? "control-room summary" : "fixture")}</strong>
          <p>
            {liveDataBlocked
              ? liveSummaryContract.detail || "Refresh before trusting mission counts."
              : `${liveMissionCount} mission rows · ${Number(liveDataStatus?.notificationCount || 0)} notifications`}
            {liveDataStatus?.refreshedAt ? ` · refreshed ${liveDataStatus.refreshedAt}` : ""}
            {liveDataStatus?.summaryCache?.status
              ? ` · ${liveDataStatus.summaryCache.status === "hit" ? "warm live summary" : "fresh live summary"}`
              : ""}
            {liveDataStatus?.refreshing && !liveLoading ? " · full snapshot refreshing" : ""}
          </p>
        </div>
        {/*
          Builder's per-mission projection: the selected task's dated event
          sequence and its deliverables, read from the same shared records Agent
          Live uses. Every row can hand off to Agent Live with the mission,
          timeline position and artifact identity intact.
        */}
        <NeyviaMissionTimelinePanel
          missionId={selectedMissionId || workbenchState?.missionId || ""}
          onOpenAgentLive={handoff => {
            if (handoff?.missionId && typeof onSelectFlow === "function") {
              onSelectFlow(handoff.missionId);
            }
            onOpenBuilderDetail?.(handoff?.missionId);
            props.onSetSurface?.("agent");
          }}
        />
        <NeyviaOrchestrationBoard
          activeConversationId={props.selectedNeyviaConversation?.conversationId || ""}
          actionHistory={actionHistory}
          builderRows={liveRows.length ? liveRows : rows}
          missionEvents={missionEvents}
          onChangeRoles={onOrchestrationRolesChange}
          onOpenLiveFeed={role => {
            onRequestAction?.("orchestration:open-live-feed", { role });
            onOpenBuilderDetail?.(selectedMissionId || workbenchState?.missionId);
          }}
          onRequestAction={onRequestAction}
          onSelectMission={missionId => {
            if (missionId && typeof onSelectFlow === "function") {
              onSelectFlow(missionId);
              return;
            }
            onOpenBuilderDetail?.(missionId);
          }}
          orchestrationRoles={orchestrationRoles}
          selectedMissionId={selectedMissionId || workbenchState?.missionId || ""}
          selectedRuntime={selectedRuntime || workbenchState?.runtime || "hermes"}
          timelineMoments={timelineMoments}
        />
        {builderNextSafeActionPanel}
        {isLiveBackend ? (
          <section
            className="fluxos-builder-live-board"
            aria-label="Live mission progress board"
            data-live-builder-progress-board="true"
          >
            <div className="fluxos-builder-live-board-head">
              <div>
                <span>Current missions</span>
                <strong>
                  {liveMissionProgressBoardRows.length
                    ? `${liveMissionProgressBoardRows.length} live row${liveMissionProgressBoardRows.length === 1 ? "" : "s"} · ${liveActiveCount} active`
                    : "No live mission rows"}
                </strong>
              </div>
              <p>
                {latestNotification
                  ? notificationDisplayText(latestNotification.agentMessage || latestNotification.detail || latestNotification.message || latestNotification.title || "Latest notification attached.")
                  : "Rows come from the authenticated NAS summary; no sample mission data is inserted."}
              </p>
            </div>
            <div className="fluxos-builder-live-board-grid">
              {liveMissionProgressBoardRows.length ? liveMissionProgressBoardRows.map(item => (
                <button
                  className={`tone-${item.tone || "neutral"}`}
                  data-live-builder-progress-row="true"
                  data-mission-id={item.missionId}
                  key={item.id}
                  onClick={() => item.missionId && onOpenBuilderDetail?.(item.missionId)}
                  type="button"
                >
                  <span>{titleizeToken(item.status)} · {titleizeToken(item.phase)}</span>
                  <strong>{item.title}</strong>
                  <p>{item.detail}</p>
                  <div className="fluxos-builder-live-board-meta">
                    <em>{item.machine}</em>
                    <em>{item.delegate}</em>
                    <em>{item.pid ? `pid ${item.pid}` : "pid not reported"}</em>
                    <em>{item.updated || "no update time"}</em>
                  </div>
                  <small title={item.root}>{item.root}</small>
                  {item.notification ? <p className="fluxos-builder-live-board-notification">{item.notification}</p> : null}
                  {item.progress == null ? (
                    <i aria-label="No numeric progress reported" />
                  ) : (
                    <i aria-label={`${item.progressLabel || "Mission progress"} ${item.progress}%`} style={{ "--progress": `${item.progress}%` }} />
                  )}
                  <em className="fluxos-builder-live-board-next">{item.nextAction}</em>
                </button>
              )) : (
                <article className="fluxos-flow-empty">
                  <span>Live NAS only</span>
                  <strong>No current mission rows attached</strong>
                  <p>Launch a mission or refresh the authenticated summary. Builder will not fill this board with cached fixtures.</p>
                </article>
              )}
            </div>
          </section>
        ) : null}
        {isLiveBackend ? (
          <section
            className="fluxos-builder-timeline"
            aria-label="Live Builder mission timeline"
            data-builder-timeline-density={normalizedBuilderTimelineDensity}
            data-builder-timeline-empty={builderTimelineIsEmpty ? "true" : "false"}
            data-builder-timeline-horizon={normalizedBuilderTimelineHorizon}
            data-builder-timeline-show-done={builderTimelineShowDone ? "true" : "false"}
            data-builder-timeline-canvas-polish="v2"
            data-live-builder-timeline="true"
          >
            <div className="fluxos-builder-timeline-head">
              <div>
                <span>Mission timeline</span>
                <strong>{builderTimelineHeadline}</strong>
                <p className="fluxos-builder-timeline-context">{builderTimelineContext}</p>
                <span className="fluxos-builder-timeline-source">
                  {isLiveBackend ? "Live NAS" : "Preview"} · {liveDataStatus?.source || "control-room summary"} · {liveDataUntrusted ? "mission count unavailable" : `${liveMissionCount} missions`}
                </span>
                <div
                  className="fluxos-builder-timeline-display-controls"
                  aria-label="Timeline display controls"
                  data-builder-timeline-display-controls="true"
                >
                  <div>
                    <span>Horizon</span>
                    {[
                      ["phase", "Phase"],
                      ["month", "Month"],
                      ["quarter", "90d"],
                      ["year", "Year"],
                    ].map(([value, label]) => (
                      <button
                        aria-pressed={normalizedBuilderTimelineHorizon === value}
                        className={normalizedBuilderTimelineHorizon === value ? "active" : ""}
                        data-builder-timeline-horizon-option={value}
                        key={`timeline-horizon-${value}`}
                        onClick={() => setLiveBuilderTimelineHorizon(value)}
                        type="button"
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                  <div>
                    <span>Density</span>
                    {[
                      ["comfortable", "Comfort"],
                      ["compact", "Compact"],
                    ].map(([value, label]) => (
                      <button
                        aria-pressed={normalizedBuilderTimelineDensity === value}
                        className={normalizedBuilderTimelineDensity === value ? "active" : ""}
                        data-builder-timeline-density-option={value}
                        key={`timeline-density-${value}`}
                        onClick={() => setLiveBuilderTimelineDensity(value)}
                        type="button"
                      >
                        {label}
                      </button>
                    ))}
                    <button
                      aria-pressed={builderTimelineShowDone}
                      className={builderTimelineShowDone ? "active" : ""}
                      data-builder-timeline-toggle-done="true"
                      onClick={toggleLiveBuilderTimelineDone}
                      type="button"
                    >
                      Done
                    </button>
                  </div>
                </div>
              </div>
              <div className="fluxos-builder-timeline-actions">
                <button data-builder-timeline-action="continue" disabled={liveDataUntrusted || !builderActionMissionId} onClick={() => onOpenBuilderDetail?.(builderActionMissionId)} type="button">
                  Continue
                </button>
                <button data-builder-timeline-action="modify" disabled={liveDataUntrusted || !builderActionMissionId} onClick={() => onRequestAction?.("run:modify")} type="button">
                  Modify
                </button>
                <button data-builder-timeline-action="launch" disabled={liveDataUntrusted} onClick={() => onRequestAction?.("launch:mission")} type="button">
                  Launch
                </button>
                <button
                  data-builder-timeline-action="verify"
                  disabled={liveDataUntrusted || !builderActionMissionId}
                  onClick={() => onRequestAction?.("run:proof", { missionId: builderActionMissionId })}
                  type="button"
                >
                  Verify
                </button>
                <button data-builder-timeline-action="summarize" disabled={liveDataUntrusted || !builderActionMissionId} onClick={() => onRequestAction?.("run:summarize")} type="button">
                  Summarize
                </button>
                <button data-builder-timeline-action="agent" disabled={liveDataUntrusted || !builderActionMissionId} onClick={() => onOpenBuilderDetail?.(builderActionMissionId)} type="button">
                  Agent
                </button>
              </div>
            </div>
            <div className="fluxos-builder-timeline-body">
              <div className="fluxos-builder-timeline-scale" aria-hidden="true" data-builder-timeline-gantt-semantics="true">
                {builderTimelineScaleLabels.map(label => <span key={`timeline-scale-${label}`}>{label}</span>)}
              </div>
              <div className="fluxos-builder-timeline-rows">
                {builderTimelineRows.length > 0 ? builderTimelineRows.map(item => (
                  <button
                    aria-label={`Open details for ${item.title}`}
                    className={`tone-${item.tone || "neutral"}`.trim()}
                    data-builder-timeline-selected-row={item.selected ? "true" : "false"}
                    data-live-builder-timeline-row="true"
                    key={item.id}
                    onClick={item.onClick}
                    style={{ "--timeline-start": `${item.start}%`, "--timeline-span": `${item.span}%`, "--timeline-progress": `${item.progress}%` }}
                    title={`Open details for ${item.title}`}
                    type="button"
                  >
                    <span className="fluxos-builder-timeline-row-lane">{item.lane}</span>
                    <strong className="fluxos-builder-timeline-row-title">{item.title}</strong>
                    <span className="fluxos-builder-timeline-row-state" data-live-builder-timeline-row-state="true">
                      <small>{item.phaseLabel || "Plan"}</small>
                      <small>{item.checkpointLabel || item.meta || "checkpoint"}</small>
                      <small>{item.dependencyLabel || "dependency clear"}</small>
                    </span>
                    <span className="fluxos-builder-timeline-row-bar" aria-hidden="true">
                      <span className="fluxos-builder-timeline-row-marker start" />
                      <span className="fluxos-builder-timeline-row-marker finish" />
                      <i />
                    </span>
                    <em className="fluxos-builder-timeline-row-meta">{item.meta}</em>
                    <span className="fluxos-builder-timeline-row-action">{item.actionLabel || "Open"}</span>
                    <p className="fluxos-builder-timeline-row-detail">{item.detail}</p>
                  </button>
                )) : (
                  <article className="fluxos-builder-timeline-empty">
                    <span>Live NAS only</span>
                    <strong>No timeline rows returned</strong>
                    <p>Launch a mission or wait for the authenticated summary to return mission and queue rows.</p>
                  </article>
                )}
              </div>
            </div>
            <aside className="fluxos-builder-timeline-proof" aria-label="Timeline proof and next action">
              {builderTimelineProofRows.map(item => (
                <article className={`tone-${item.tone || "neutral"}`} key={`timeline-proof-${item.label}`}>
                  <span>{item.label}</span>
                  <strong>{item.value}</strong>
                  <p>{item.detail}</p>
                </article>
              ))}
            </aside>
          </section>
        ) : null}
        {!isLiveBackend ? (
          <section
            className="fluxos-builder-preview-state"
            aria-label="Builder preview state"
            data-builder-preview-state="true"
          >
            <div className="fluxos-builder-preview-copy">
              <span>Preview mode</span>
              <strong>Builder workspace is ready for live mission rows</strong>
              <p>
                This surface is showing preview readiness because the authenticated NAS mission feed is not attached.
                Live mode replaces these rows with the mission timeline, queue, proof, and launch controls.
              </p>
            </div>
            <div className="fluxos-builder-preview-grid" aria-label="Builder preview readiness checks">
              {rows.slice(0, 4).map((row, index) => (
                <article className={`tone-${row.tone || row.statusTone || "neutral"}`} key={row.id || row.name || `builder-preview-${index}`}>
                  <span>{row.status || row.lane || "Ready"}</span>
                  <strong>{row.name || row.title || "Builder flow"}</strong>
                  <p>{row.description || row.detail || row.lastRunMeta || "Open live mode to attach authenticated mission evidence."}</p>
                  <button onClick={() => onOpenBuilderDetail?.(row.id || row.missionId || row.mission_id || "")} type="button">
                    Open
                  </button>
                </article>
              ))}
            </div>
          </section>
        ) : null}
        {isLiveBackend ? (
          <section
            className="fluxos-builder-operator-dock"
            aria-label="Builder operator dock"
            data-live-builder-operator-dock="true"
          >
            {builderOperatorDockRows.map(item => (
              <article className={`tone-${item.tone || "neutral"}`} key={`builder-operator-dock-${item.id}`}>
                <span>{item.label}</span>
                <strong>{item.value}</strong>
                <p>{item.detail}</p>
                {item.action ? (
                  <button disabled={item.disabled} onClick={item.onClick} type="button">
                    {item.action}
                  </button>
                ) : null}
              </article>
            ))}
          </section>
        ) : null}
        {isLiveBackend ? (
          <section
            className={`fluxos-runtime-proof-strip ${runtimeProofVerified ? "verified" : "pending"}`}
            aria-label="Hermes MiniMax-M3 runtime proof"
            data-live-hermes-m3-runtime-proof="true"
            data-live-hermes-m3-verified={runtimeProofVerified ? "true" : "false"}
          >
            <div className="fluxos-runtime-proof-copy">
              <span>Hermes/M3 runtime proof</span>
              <strong>{runtimeProofVerified ? "Backend route is proven" : "Backend route proof is pending"}</strong>
              <p>
                {runtimeProofVerified
                  ? `Last live reply: ${runtimeProofReceipt.replyPreview || "Hermes MiniMax-M3 answered through the authenticated backend."}`
                  : "This panel is populated only from the live backend route receipt and runtime PATH check."}
              </p>
            </div>
            <div className="fluxos-runtime-proof-grid">
              {runtimeProofRows.map(item => (
                <article className={`tone-${item.tone}`} key={item.label}>
                  <span>{item.label}</span>
                  <strong>{item.value}</strong>
                  <p>{item.detail}</p>
                </article>
              ))}
            </div>
          </section>
        ) : null}
        {isLiveBackend && bridgeSessions.length ? (
          <section
            className="fluxos-builder-bridge-strip"
            aria-label="Runtime and NAS bridges"
            data-live-builder-bridge-strip="true"
            data-solantir-workspace-ready={solantirBridgeSession?.bridge_health === "workspace_ready" ? "true" : "false"}
            data-solantir-proof-ready={solantirProofReady ? "true" : "false"}
            data-solantir-preview-proof={solantirLivePreviewProof?.ready ? "true" : "false"}
          >
            <div className="fluxos-builder-bridge-copy">
              <span>Runtime and NAS bridges</span>
              <strong>{bridgeReadySessions.length} ready bridge{bridgeReadySessions.length === 1 ? "" : "s"}</strong>
              <p>{bridgeRecommendation}</p>
            </div>
            {solantirBridgeSession ? (
              <article className="fluxos-builder-bridge-solantir" data-solantir-verification-proof="true">
                <span>Solantir feed bridge</span>
                <strong>
                  {titleizeToken(solantirBridgeSession.status || "available")} / {titleizeToken(solantirBridgeSession.bridge_health || "workspace_ready")}
                </strong>
                <p>{solantirContextSummary}</p>
                {solantirProofChecks.length ? (
                  <div className="fluxos-builder-bridge-proof-row">
                    {solantirProofChecks.map(check => (
                      <small className={check?.ready ? "is-ready" : "needs-check"} key={check?.label || check?.detail}>
                        {check?.label || "check"}: {check?.ready ? "ready" : "check"}
                      </small>
                    ))}
                  </div>
                ) : null}
                {solantirPreviewUrl ? (
                  <small className="fluxos-builder-bridge-preview-url">Preview: {solantirPreviewUrl}</small>
                ) : null}
                {solantirLivePreviewProof?.summary ? (
                  <small className={solantirLivePreviewProof?.ready ? "fluxos-builder-bridge-preview-proof is-ready" : "fluxos-builder-bridge-preview-proof needs-check"}>
                    Browser proof: {solantirLivePreviewProof.summary}
                  </small>
                ) : null}
              </article>
            ) : null}
            <div className="fluxos-builder-bridge-metrics" aria-label="Bridge session counts">
              <article>
                <span>Apps</span>
                <strong>{bridgeSessions.length}</strong>
              </article>
              <article>
                <span>Ready</span>
                <strong>{bridgeReadySessions.length}</strong>
              </article>
              <article>
                <span>DR</span>
                <strong>{solantirBridgeSession?.latest_task_result?.payload?.deliveryReceipt?.enabled ? "Ready" : "Check"}</strong>
              </article>
            </div>
          </section>
        ) : null}
        <LiveOperationsBrief
          activeRows={activeRows}
          liveDataStatus={liveDataStatus}
          onOpenAgent={() => onOpenBuilderDetail?.(selectedMissionId)}
          onOpenNotifications={() => onRequestAction?.("notifications:show-live-stack")}
          onOpenQueue={() => onSelectProject?.(schedulingQueueRows[0]?.workspaceId)}
          projectProgressHistory={projectProgressHistory}
          queueRows={schedulingQueueRows}
          threadRows={selectedThreadRows}
          workbenchState={workbenchState}
        />
        {isLiveBackend ? (
          <section
            className="fluxos-live-command-rail"
            aria-label="Live Builder progress, Agent report, notifications, and Watchdog"
            data-live-builder-command-rail="true"
          >
            <div className="fluxos-live-command-rail-head">
              <div>
                <span>Live control strip</span>
                <strong>Quick mission actions</strong>
              </div>
              <p>
                Hermes-first Builder view. MiniMax-M3 is the frontend executor route when authenticated and available;
                this strip only renders rows returned by the live NAS summary/detail endpoints.
              </p>
            </div>
            <div className="fluxos-live-command-rail-grid">
              {liveControlRailRows.map(item => (
                <article className={`tone-${item.tone || "neutral"}`} key={`live-command-rail-${item.id}`}>
                  <span>{item.label}</span>
                  <strong>{item.value}</strong>
                  <p>{item.detail}</p>
                  <button disabled={item.disabled} onClick={item.onClick} type="button">
                    {item.action}
                  </button>
                </article>
              ))}
            </div>
          </section>
        ) : null}
        {isLiveBackend && goalCompletionAudit?.schema ? (
          <section className="fluxos-first-blocker" aria-label="Live objective blocker" data-live-objective-blocker="true">
            <div>
              <span>Objective state</span>
              <strong>{`${Number(goalCompletionAudit.completionPercent || 0)}% proven · ${titleizeToken(goalCompletionAudit.status || "partial")}`}</strong>
              <p>
                {goalCompletionAudit.topBlocker?.label
                  ? `Blocked by ${goalCompletionAudit.topBlocker.label}: ${goalCompletionAudit.topBlocker.nextAction || goalCompletionAudit.nextAction || ""}`
                  : goalCompletionAudit.nextAction || "Completion is calculated from live NAS, mission, T3, proof, and deployment evidence."}
              </p>
            </div>
            <div className="fluxos-first-blocker-metrics">
              <article className={nasStorageBlocked ? "bad" : "ok"}>
                <span>Storage</span>
                <strong>{nasStorageBlocked ? "Blocked" : "Writable"}</strong>
                <p>{nasStorageUsageLine}</p>
              </article>
              <article
                className={deploymentDurabilityBlocked ? "bad" : "ok"}
                data-deployment-durability-summary="true"
              >
                <span>Durability</span>
                <strong>{deploymentDurabilityBlocked ? "Temporary" : "Durable"}</strong>
                <p>{deploymentDurabilityBlocked ? `${deploymentTemporaryCount || 0} /tmp release path${deploymentTemporaryCount === 1 ? "" : "s"}` : "Release paths passed"}</p>
              </article>
              <article className={artifactRepairBlocked ? "warn" : "ok"}>
                <span>Proof repair</span>
                <strong>{firstViewportArtifactRepairCount || 0}</strong>
                <p>{artifactRepairBlocked ? "mission gates need repair" : "no active repair gate"}</p>
              </article>
            </div>
          </section>
        ) : null}
        {isLiveBackend ? (
          <section
            className="fluxos-queue-first-band"
            aria-label="Queue-first Builder command band"
            data-live-builder-command-band="true"
          >
            <div className="fluxos-queue-first-copy">
              <span>Queue-first Builder</span>
              <strong>
                {topQueueRow
                  ? `#${topQueueRow.rank} ${topQueueRow.title}`
                  : selectedMissionRow?.name || selectedMissionRow?.title || "No ranked project"}
              </strong>
              <p>
                {topQueueRow?.recommendedAction ||
                  topQueueRow?.reason ||
                  workbenchState?.progress?.nextAction ||
                  liveControlStateDetail}
              </p>
              <p
                className={`fluxos-queue-first-state ${zeroActiveQueueHealthy ? "healthy" : "active"}`.trim()}
                data-live-zero-active-state={zeroActiveQueueHealthy ? "healthy" : "active-or-ready"}
              >
                <span>{liveControlStateLabel}</span>
                <em>{liveControlStateDetail}</em>
              </p>
            </div>
            <div className="fluxos-queue-first-metrics" aria-label="Queue-first live Builder metrics">
              <article>
                <span>Projects</span>
                <strong>{projectHealthRows.filter(item => Number(item.activeCount || 0) > 0).length}</strong>
                <p>{queueFirstHeldCount} held</p>
              </article>
              <article>
                <span>Missions</span>
                <strong>{liveActiveCount}</strong>
                <p>{liveBlockedCount} blocked</p>
              </article>
              <article>
                <span>Queue</span>
                <strong>{schedulingQueueRows.length}</strong>
                <p>{topQueueRow?.safeToLaunch ? "top safe" : topQueueRow ? "top held" : "empty"}</p>
              </article>
              <article>
                <span>Alerts</span>
                <strong>{queueFirstNotificationCount}</strong>
                <p>{queueFirstSliceCount} slice</p>
              </article>
            </div>
            <div className="fluxos-queue-first-actions">
              <button disabled={!topQueueRow?.workspaceId} onClick={() => onSelectProject?.(topQueueRow?.workspaceId)} type="button">
                Open top project
              </button>
              <button disabled={!selectedMissionId} onClick={() => onOpenBuilderDetail?.(selectedMissionId)} type="button">
                Open live Agent
              </button>
              <button
                data-launch-blocked-by-storage={nasStorageBlocked ? "true" : "false"}
                data-launch-storage-unverified={nasStorageUnverified ? "true" : "false"}
                disabled={nasStorageBlocked}
                onClick={() =>
                  onRequestAction?.("launch:mission", {
                    sourceSurface: "builder",
                    targetMissionId: topQueueRow?.targetMissionId || topQueueRow?.missionId || "",
                    workspaceId: topQueueRow?.workspaceId || "",
                  })
                }
                type="button"
              >
                {nasStorageBlocked ? "Launch blocked by measured storage" : "Launch next mission"}
              </button>
            </div>
          </section>
        ) : null}
        <div className="fluxos-status-grid">
          <MetricTile detail={liveLoading ? "Waiting for the authenticated NAS summary; no cached rows are shown." : isLiveBackend ? "All mission rows from the NAS summary, not the visible preview limit." : "Typecheck and browser smoke pending"} label={isLiveBackend ? "Live missions" : "Publish confidence"} tone={liveMissionCount ? "good" : "warn"} value={isLiveBackend ? (liveLoading ? "Syncing" : String(liveMissionCount)) : "82%"} />
          <MetricTile detail={liveLoading ? "Running, queued, and completed counts appear after the live summary returns." : isLiveBackend ? `${liveRunningCount} running · ${liveQueuedCount} queued · ${liveCompletedCount} completed` : "Active flows connected to review cards"} label={isLiveBackend ? "Active" : "Flows"} tone="good" value={isLiveBackend ? (liveLoading ? "--" : String(liveActiveCount)) : String(activeRows.length)} />
          <MetricTile detail={liveLoading ? "Review blockers are hidden until the NAS response is loaded." : isLiveBackend ? "Blocked, failed, or approval-gated mission rows from the NAS summary." : "One approval blocks merge"} label="Review" tone="warn" value={isLiveBackend ? (liveLoading ? "--" : String(liveBlockedCount)) : "Open"} />
        </div>
        {isLiveBackend ? (
          <section className="fluxos-beginner-guide" aria-label="Live beginner mission guide" data-live-beginner-guide="true">
            <div className="fluxos-section-head">
              <span>Beginner guide</span>
              <strong>{selectedMissionRow?.name || selectedMissionRow?.title || "Select a live mission"}</strong>
            </div>
            <div className="fluxos-beginner-guide-grid">
              {liveGuideRows.map(item => (
                <article key={`live-guide-${item.id}`}>
                  <span>{item.label}</span>
                  <strong>{item.value}</strong>
                  <p>{item.detail}</p>
                </article>
              ))}
            </div>
            <div className="fluxos-beginner-actions">
              <button disabled={!selectedMissionId} onClick={() => onOpenBuilderDetail?.(selectedMissionId)} type="button">Open Agent thread</button>
              <button disabled={!schedulingQueueRows[0]?.workspaceId} onClick={() => onSelectProject?.(schedulingQueueRows[0]?.workspaceId)} type="button">Open top queued project</button>
              <button onClick={() => onRequestAction?.("notifications:show-live-stack")} type="button">Show notifications</button>
            </div>
          </section>
        ) : null}
        {isLiveBackend && builderFocusMode ? (
          <section
            className="fluxos-builder-focus-drawer"
            aria-label="Builder focus proof drawer"
            data-builder-focus-disclosure="true"
          >
            <div>
              <span>Focus view</span>
              <strong>Diagnostics are folded below the operator path</strong>
              <p>
                The visible Builder path keeps live mission state, Agent report, queue, notifications, and objective blockers first.
                Full proof panels stay live and verifier-visible; switch to Full when you need the audit trail.
              </p>
            </div>
            <div className="fluxos-builder-focus-drawer-grid">
              <article>
                <span>Audit rows</span>
                <strong>{goalCompletionRows.length || 0}</strong>
                <p>Requirement-by-requirement proof is folded in Focus.</p>
              </article>
              <article>
                <span>Queue rows</span>
                <strong>{schedulingQueueRows.length || 0}</strong>
                <p>The top ranked project remains visible in the command band.</p>
              </article>
              <article>
                <span>Launch proof</span>
                <strong>{publicLaunchSteps.length || 0}</strong>
                <p>Public launch and release-packet proof stay in Full mode.</p>
              </article>
              <article>
                <span>Diff rows</span>
                <strong>{proofDiffRows.length || 0}</strong>
                <p>Supervisor proof diff is available from Full or Agent detail.</p>
              </article>
              <article data-provider-admission-focus-summary="true">
                <span>Admission vs quota</span>
                <strong>{selectedProviderCapabilities.readyLaneCount || 0}/{providerLaneRows.length || selectedProviderCapabilities.laneCount || 0}</strong>
                <p>Auth decides launch admission; unreported quota is not a provider-limit claim.</p>
              </article>
            </div>
            <button onClick={() => setLiveBuilderClarityMode("full")} type="button">
              Open full diagnostics
            </button>
          </section>
        ) : null}
        {isLiveBackend && operatorNextPath?.schema ? (
          <section
            className="fluxos-operator-next-path"
            aria-label="Live operator next path"
            data-live-operator-next-path="true"
          >
            <div className="fluxos-section-head">
              <span>Operator next path</span>
              <strong>{operatorNextPath.headline || "Follow the live proof-first path"}</strong>
            </div>
            <p>
              {`${operatorNextPath.blockedStepCount || 0} blocked · ${operatorNextPath.operatorConfidenceScore || 0}/100 confidence · live audit only`}
            </p>
            <div className="fluxos-operator-next-steps">
              {operatorNextPathSteps.map((item, index) => (
                <article
                  className={`status-${item.status || "open"}`}
                  data-operator-next-step={item.id || index}
                  key={`operator-next-step-${item.id || index}`}
                >
                  <span>{`${String(index + 1).padStart(2, "0")} · ${item.label || "Step"}`}</span>
                  <strong>{item.title || "Live operator step"}</strong>
                  <p>{item.detail || item.action || "No live detail recorded."}</p>
                  <em>{item.action || item.command || "No action recorded."}</em>
                  {item.missionId ? (
                    <button onClick={() => onOpenBuilderDetail?.(item.missionId)} type="button">
                      Open mission proof
                    </button>
                  ) : null}
                </article>
              ))}
            </div>
          </section>
        ) : null}
        {isLiveBackend && goalCompletionAudit?.schema ? (
          <section
            className={`fluxos-goal-completion status-${goalCompletionAudit.status || "partial"}`}
            aria-label="Objective completion audit"
            data-goal-completion-audit="true"
          >
            <div className="fluxos-section-head">
              <span>Objective completion audit</span>
              <strong>{`${Number(goalCompletionAudit.completionPercent || 0)}% proven · ${titleizeToken(goalCompletionAudit.status || "partial")}`}</strong>
            </div>
            <p>
              {goalCompletionAudit.topBlocker?.label
                ? `Top blocker: ${goalCompletionAudit.topBlocker.label}. ${goalCompletionAudit.topBlocker.nextAction || goalCompletionAudit.nextAction || ""}`
                : goalCompletionAudit.nextAction || "Completion is calculated from live NAS, mission, T3, proof, and deployment evidence."}
            </p>
            <div className="fluxos-goal-completion-grid">
              {goalCompletionRows.slice(0, 12).map(item => (
                <article className={`status-${item.status || "missing"}`} data-goal-completion-row="true" key={item.id || item.label}>
                  <span>{titleizeToken(item.status || "missing")}</span>
                  <strong>{item.label || item.id}</strong>
                  <p>{item.evidence || "No live evidence recorded."}</p>
                  <em>{item.nextAction || "No next action recorded."}</em>
                </article>
              ))}
            </div>
          </section>
        ) : null}
        {isLiveBackend && speedSupervisorSummary?.schema ? (
          <section
            className={`fluxos-speed-supervisor status-${speedSupervisorSummary.status || "watch"}`}
            aria-label="Live speed and supervisor summary"
            data-speed-supervisor-summary="true"
          >
            <div className="fluxos-section-head">
              <span>Speed supervisor</span>
              <strong>
                {speedSupervisorSummary.supervisorStale
                  ? "Watchdog state is stale"
                  : speedSupervisorSummary.status === "pass"
                    ? "Fast live path"
                    : "Measured live path needs attention"}
              </strong>
            </div>
            <p>
              {`${Number(speedSupervisorSummary.summaryMaxWallMs || 0).toFixed(1)}ms summary · ${Number(speedSupervisorSummary.detailMaxWallMs || 0).toFixed(1)}ms detail · `}
              {`${speedSupervisorSummary.watchdogCompletedReceipts || 0} watchdog receipts`}
            </p>
            <div className="fluxos-speed-supervisor-grid">
              {speedSupervisorRows.map((item, index) => (
                <article className={`status-${item.status || "watch"}`} key={`speed-supervisor-${item.id || index}`}>
                  <span>{item.label || "Live gate"}</span>
                  <strong>{item.metric || item.status || "Measured"}</strong>
                  <p>{item.detail || "No live supervisor detail recorded."}</p>
                </article>
              ))}
            </div>
          </section>
        ) : null}
        {isLiveBackend ? (
          <section
            className="fluxos-mission-advancement-digest"
            aria-label="Live mission advancement digest"
            data-live-advancement-digest="true"
          >
            <div className="fluxos-section-head">
              <span>Mission advancement digest</span>
              <strong>{`${missionAdvancementRows.length} visible mission${missionAdvancementRows.length === 1 ? "" : "s"} · live NAS only`}</strong>
            </div>
            <p>
              Current mission progress, self-improvement pressure, and public-readiness blockers are grouped here so Builder answers what advanced without mixing in fixture data.
            </p>
            <div className="fluxos-mission-advancement-grid">
              {missionAdvancementRows.length > 0 ? missionAdvancementRows.map(item => (
                <button
                  className={cx(`tone-${item.tone}`, ["proof_repair", "runtime_budget_exhausted"].includes(item.progressKind) && "proof-repair")}
                  data-live-advancement-mission="true"
                  data-progress-kind={item.progressKind || undefined}
                  key={item.id}
                  onClick={() => onOpenBuilderDetail?.(item.id)}
                  type="button"
                >
                  <span>{titleizeToken(item.status)}</span>
                  <strong>{item.title}</strong>
                  <p>{item.detail}</p>
                  <div>
                    {item.progress == null ? <em>No numeric progress</em> : <em>{`${item.progress}%${item.progressLabel ? ` · ${item.progressLabel}` : ""}`}</em>}
                    {item.meta ? <em>{item.meta}</em> : null}
                  </div>
                  {item.progress == null ? null : <i aria-label={`${item.progressLabel || "Mission progress"} ${item.progress}%`} style={{ "--progress": `${item.progress}%` }} />}
                </button>
              )) : (
                <article className="fluxos-flow-empty">
                  <span>Live data only</span>
                  <strong>No advancement rows returned</strong>
                  <p>The digest waits for NAS mission rows and never backfills sample progress.</p>
                </article>
              )}
            </div>
            {systemAdvancementRows.length > 0 ? (
              <div className="fluxos-system-advancement-grid" aria-label="System self-improvement advancement">
                {systemAdvancementRows.map(item => (
                  <article
                    className={item.tone ? `tone-${item.tone}` : ""}
                    data-system-advancement-id={item.id}
                    key={`system-advancement-${item.id}`}
                  >
                    <span>{item.label}</span>
                    <strong>{item.value}</strong>
                    <p>{item.detail}</p>
                  </article>
                ))}
              </div>
            ) : null}
          </section>
        ) : null}
        <LiveGuidedNextSteps
          liveDataStatus={liveDataStatus}
          onOpenAgent={() => onOpenBuilderDetail?.(selectedMissionId)}
          onOpenNotifications={() => onRequestAction?.("notifications:show-live-stack")}
          onOpenProof={() => onRequestAction?.("run:proof")}
          onOpenQueue={() => onSelectProject?.(schedulingQueueRows[0]?.workspaceId)}
          queueRows={schedulingQueueRows}
          threadRows={selectedThreadRows}
          workbenchState={workbenchState}
        />
        <LiveOperatorTutorialPath
          liveDataStatus={liveDataStatus}
          onOpenAgent={() => onOpenBuilderDetail?.(selectedMissionId)}
          onOpenNotifications={() => onRequestAction?.("notifications:show-live-stack")}
          onOpenProof={() => onRequestAction?.("run:proof")}
          onOpenQueue={() => onSelectProject?.(schedulingQueueRows[0]?.workspaceId)}
          queueRows={schedulingQueueRows}
          threadRows={selectedThreadRows}
          workbenchState={workbenchState}
        />
        {isLiveBackend && criticalBlockerRows.length > 0 ? (
          <section
            className="fluxos-critical-blockers"
            aria-label="Critical live Builder blockers"
            data-builder-critical-blockers="true"
          >
            <div className="fluxos-section-head">
              <span>Live blockers</span>
              <strong>Do not trust unattended launches until these clear</strong>
            </div>
            <div className="fluxos-critical-blockers-grid">
              {criticalBlockerRows.map(item => (
                <article
                  className={`tone-${item.tone}`}
                  data-deployment-durability-summary={item.id === "deployment-durability" ? "true" : undefined}
                  key={item.id}
                >
                  <span>{item.label}</span>
                  <strong>{item.title}</strong>
                  <p>{item.detail}</p>
                  <em>{item.action}</em>
                  {item.ctaAction ? (
                    <button
                      data-builder-blocker-action={item.ctaAction}
                      data-builder-blocker-action-tone={item.ctaTone || item.tone}
                      onClick={() => handleBuilderBlockerAction(item)}
                      type="button"
                    >
                      {item.ctaLabel || "Run check"}
                    </button>
                  ) : null}
                  {item.receiptLine ? (
                    <small
                      className="fluxos-builder-blocker-receipt"
                      data-builder-blocker-receipt={item.id}
                      data-builder-blocker-receipt-state={item.receiptState || item.tone}
                      title={item.receiptTitle || item.receiptLine}
                    >
                      Receipt: {item.receiptLine}
                    </small>
                  ) : null}
                  {item.missionId ? (
                    <button
                      data-repair-can-resume={item.canResume === false ? "false" : "true"}
                      onClick={() => onOpenBuilderDetail?.(item.missionId)}
                      type="button"
                    >
                      {item.canResume === false ? "Inspect blocked repair" : "Open repair mission"}
                    </button>
                  ) : null}
                </article>
              ))}
            </div>
            {storageOperatorHandoff?.schema ? (
              <article className="fluxos-storage-handoff" data-storage-operator-handoff="true">
                <span>Storage handoff</span>
                <strong>{storageOperatorHandoff.summary || "Operator storage review required."}</strong>
                <p>
                  {storageOperatorHandoff.generatedCleanupAvailable
                    ? `${storageOperatorHandoff.generatedCandidateCount || 0} generated cleanup candidate(s), ${storageOperatorHandoff.estimatedGeneratedReclaimableMB || 0} MB estimated.`
                    : "No generated Neyvia cleanup is available; keep deletion decisions in NAS admin tools."}
                </p>
                <code>{storageOperatorHandoff.primaryCommand || "npm run plan:nas-storage-cleanup"}</code>
                <ul>
                  {storageAdminChecklist.slice(0, 3).map(item => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </article>
            ) : null}
          </section>
        ) : null}
        {isLiveBackend && systemLossBreakdown?.schema && builderFocusMode ? (
          <section
            className="fluxos-system-loss"
            aria-label="System gap breakdown"
            data-system-loss-current="true"
          >
            <div>
              <span>System gap</span>
              <strong>{systemLossHeadline}</strong>
              <p>{systemLossSubline}</p>
            </div>
            <div className="fluxos-system-loss-drivers">
              {systemLossDriverRows.map(item => (
                <article key={item.id}>
                  <span>{`${item.lane} · gap ${item.loss}`}</span>
                  <strong>{item.title}</strong>
                  <p>{item.detail}</p>
                  {item.nextAction ? <em>{item.nextAction}</em> : null}
                </article>
              ))}
            </div>
          </section>
        ) : null}
        {isLiveBackend && operatorPriorityRows.length > 0 ? (
          <section
            className="fluxos-operator-priority"
            aria-label="Builder operator priority risks"
            data-builder-operator-priority="true"
          >
            <div className="fluxos-section-head">
              <span>Focus mode priorities</span>
              <strong>{builderFocusMode ? "Only live blockers and next actions" : "Live blockers stay pinned"}</strong>
            </div>
            <div className="fluxos-operator-priority-grid">
              {operatorPriorityRows.map(item => (
                <article className={`tone-${item.tone}`} key={item.id}>
                  <span>{item.label}</span>
                  <strong>{item.title}</strong>
                  <p>{item.detail}</p>
                </article>
              ))}
            </div>
            {builderFocusMode ? (
              <p className="fluxos-operator-priority-note">
                Provider routing, T3 parity tables, proof packets, and route internals are hidden in Focus mode. Switch to Full for diagnostics.
              </p>
            ) : null}
          </section>
        ) : null}
        {isLiveBackend ? (
          <section className="fluxos-project-queue" aria-label="Live multi-project Builder queue" data-live-builder-queue="true">
            <div className="fluxos-section-head">
              <span>Multi-project queue</span>
              <strong>
                {schedulingQueueRows.length} ranked project{schedulingQueueRows.length === 1 ? "" : "s"}
              </strong>
            </div>
            <p>
              {projectProgressHistory?.scheduler?.nextAction ||
                "Builder waits for the live NAS scheduling contract instead of guessing project order."}
            </p>
            {builderQueuePressureRows.length > 0 ? (
              <div className="fluxos-project-queue-pressure" data-live-builder-queue-pressure="true">
                <div className="fluxos-project-queue-pressure-head">
                  <span>Queue pressure from watchdog</span>
                  <strong>{builderQueuePressureRows.length} held mission{builderQueuePressureRows.length === 1 ? "" : "s"} · {missionWatchdog?.bad || 0} bad</strong>
                  <p>The current hold is overlap-based, not a runtime crash. Split the objective or wait unless scope safety is marked safe.</p>
                </div>
                <div className="fluxos-project-queue-pressure-list">
                  {builderQueuePressureRows.slice(0, 4).map(item => (
                    <article className={cx("fluxos-project-queue-pressure-row", item.canParallelize ? "safe" : "held")} key={`fluxos-queue-pressure-${item.key}`}>
                      <span>{titleizeToken(item.severity)} · {titleizeToken(item.scopeSafety)} scope</span>
                      <strong>{item.missionTitle}</strong>
                      <p>{item.detail}</p>
                      <p>blocking mission {item.blockingMissionId || "unknown"} · active {item.activeFileCount} files · queued {item.queuedFileCount} files</p>
                      {item.overlapFiles.length > 0 ? <p>overlap files: {item.overlapFiles.join(" · ")}</p> : null}
                      <p>{item.firstRepairStep}</p>
                      {item.canParallelize ? (
                        <button
                          onClick={() => onRequestAction?.("watchdog:parallelize-worktree", { missionId: item.missionId })}
                          type="button"
                        >
                          Parallelize worktree
                        </button>
                      ) : null}
                    </article>
                  ))}
                </div>
              </div>
            ) : isLiveBackend ? (
              <div className="fluxos-project-queue-pressure clear" data-live-builder-queue-pressure="clear">
                <span>Queue pressure from watchdog</span>
                <strong>No live workspace hold reported</strong>
                <p>Builder can use the scheduler row state without a watchdog queue-pressure override.</p>
              </div>
            ) : null}
            {schedulingQueueRows.length > 0 ? (
              <div className="fluxos-project-queue-list">
                {schedulingQueueRows.slice(0, 6).map(item => (
                  <button
                    className={cx("fluxos-project-queue-row", item.safeToLaunch ? "safe" : "held")}
                    data-builder-queue-action="open-workspace"
                    data-builder-queue-state={item.safeToLaunch ? "safe-to-launch" : "held"}
                    data-builder-queue-workspace-id={item.workspaceId || ""}
                    key={`live-builder-queue-${item.workspaceId || item.rank}`}
                    onClick={() => onSelectProject?.(item.workspaceId)}
                    type="button"
                  >
                    <span>#{item.rank} · {titleizeToken(item.state || "watch")} · priority {item.priorityScore || 0} · {item.safeToLaunch ? "actionable" : "held"}</span>
                    <strong>{item.title}</strong>
                    <p>{item.recommendedAction || item.reason || "No live scheduling action recorded."}</p>
                    <p>
                      {item.targetMissionTitle ? `Target: ${item.targetMissionTitle}` : "No target mission"} · {titleizeToken(item.runtime || "hermes")}
                    </p>
                    <div className="fluxos-project-queue-counters">
                      <em>{item.activeCount} active</em>
                      <em>{item.queuedCount} queued</em>
                      <em>{item.blockedCount} blocked</em>
                      <em>{item.completedCount} done</em>
                      <em>{item.relatedHoldCount} related holds</em>
                      <em>{item.safeToLaunch ? "safe to launch" : "hold"}</em>
                    </div>
                  </button>
                ))}
              </div>
            ) : (
              <p className="fluxos-flow-empty" data-live-builder-queue="missing">
                No live multi-project scheduling queue is available from the NAS summary.
              </p>
            )}
          </section>
        ) : null}
        {isLiveBackend ? (
          <section className="fluxos-gap-radar" aria-label="Provider capability truth">
            <div className="fluxos-section-head">
              <span>Provider capability truth</span>
              <strong>{titleizeToken(selectedProviderCapabilities.status || "route contract pending")}</strong>
            </div>
            <p>
              {`${providerLaneRows.length || selectedProviderCapabilities.laneCount || 0} planner/executor/verifier lanes · `}
              {`${selectedProviderCapabilities.readyLaneCount || 0} ready · ${selectedProviderCapabilities.blockedLaneCount || 0} blocked · `}
              {selectedProviderCapabilities.runtimeId || selectedMissionRow.runtimeId || "runtime"}
            </p>
            <p>
              {`${asList(selectedProviderCapabilities.toolSummary?.families).slice(0, 6).join(", ") || "tool families pending"} · `}
              {`${selectedProviderCapabilities.quotaSummary?.reportedProviders || 0} quota reports · `}
              {`${selectedProviderCapabilities.quotaSummary?.unreportedProviders || 0} unreported`}
            </p>
            <div className="fluxos-provider-admission-truth" data-provider-admission-truth="true">
              <span>Admission vs quota</span>
              <strong>Auth decides whether the runtime can launch; quota is separate live usage evidence.</strong>
              <p>
                Quota unreported means the live Hermes control room has no quota or rate-window report for that provider.
                It is not a provider-limit or exhausted-usage claim.
              </p>
            </div>
            <div className="fluxos-provider-route-decision" data-task-fit-route-decision="true">
              <div>
                <span>Task-fit route decision</span>
                <strong>Planner, executor, verifier, and harness are separate live lanes.</strong>
                <p>Hermes supervises durable work; Codex 5.5 high handles planning and verification; MiniMax is used only when the executor lane is authenticated for frontend work.</p>
              </div>
              {selectedRouteDecisionRows.map((item, index) => (
                <article key={`provider-route-decision-${item.role || index}`}>
                  <span>{titleizeToken(item.role || item.label || "Lane")}</span>
                  <strong>{`${item.provider || item.runtime || "provider"} / ${item.model || "model"}`}</strong>
                  <p>{`${titleizeToken(item.effort || item.status || "high")} · ${item.reason || item.lastEvent || item.blocker || "Live route lane returned no current reason."}`}</p>
                </article>
              ))}
            </div>
            <div className="fluxos-gap-radar-grid">
              {providerCapabilityRows.length > 0 ? providerCapabilityRows.slice(0, 4).map(item => (
                <article className={item.health === "blocked" ? "warn" : "good"} key={`provider-capability-${item.provider}`}>
                  <span>{asList(item.roles).join(" / ") || "route"}</span>
                  <strong>{`${titleizeToken(item.provider || "provider")} · ${item.authPresent ? "Authenticated" : "Auth missing"}`}</strong>
                  <p>
                    {`${asList(item.models).join(", ") || "model unresolved"} · ${item.authPath || "not configured"}`}
                    {asList(item.blockers).length ? ` · ${asList(item.blockers)[0]}` : ""}
                  </p>
                  <p>
                    {`Quota ${titleizeToken(item.quota?.status || "unknown")} · `}
                    {asList(item.toolFamilies).slice(0, 4).join(", ") || "tools unreported"}
                    {asList(item.failureClasses).length ? ` · ${asList(item.failureClasses).join(", ")}` : ""}
                  </p>
                </article>
              )) : (
                <article className="warn">
                  <span>Live route contract</span>
                  <strong>No provider lanes resolved yet</strong>
                  <p>{selectedProviderCapabilities.nextAction || "Resolve the mission route contract before dispatching provider work."}</p>
                </article>
              )}
            </div>
          </section>
        ) : null}
        {liveAdvancementRows.length > 0 && !builderFocusMode ? (
          <section className="fluxos-gap-radar" aria-label="Live mission advancement">
            <div className="fluxos-section-head">
              <span>Live mission advancement</span>
              <strong>{liveAdvancementRows.length} active project{liveAdvancementRows.length === 1 ? "" : "s"}</strong>
            </div>
            <div className="fluxos-gap-radar-grid">
              {liveAdvancementRows.map(row => {
                const width = progressWidth(row.progress);
                return (
                  <article className={isBlockedBuilderRow(row) ? "warn" : "good"} key={`advancement-${row.id || row.name}`}>
                    <span>
                      {row.runtimeId || "runtime"} · {row.delegatedLaneCount || 0} lane{Number(row.delegatedLaneCount || 0) === 1 ? "" : "s"} · {row.artifactStatus || "artifact pending"}
                    </span>
                    <strong>{row.name}</strong>
                    <p>
                      {row.progress || "No numeric progress"} · {row.progressLabel || row.status}
                      {row.progressNextAction ? ` · ${row.progressNextAction}` : ""}
                    </p>
                    {width ? (
                      <div className="reference-success-track" aria-label={`${row.name} progress ${row.progress}`}>
                        <span style={{ width }} />
                      </div>
                    ) : null}
                    {row.artifactNextAction ? <p>{row.artifactNextAction}</p> : null}
                  </article>
                );
              })}
            </div>
          </section>
        ) : null}
        {systemAuditDigest?.schema && !builderFocusMode ? (
          <section className="fluxos-gap-radar" aria-label="T3 gap radar">
            <div className="fluxos-section-head">
              <span>T3 gap radar</span>
              <strong>
                {`${systemAuditDigest.systemScoreOutOf20 ?? "--"}/20 · ${systemAuditDigest.mustBeatStatus?.ahead ?? 0}/${systemAuditDigest.mustBeatStatus?.total ?? 7} categories ahead`}
              </strong>
            </div>
            <p>
              {`${systemAuditDigest.operatorConfidenceScore ?? 0}/100 operator confidence · `}
              {`${systemAuditDigest.missingOperatorValueSamples ?? 0} value samples missing · `}
              {systemAuditDigest.source || "control-room digest"}
            </p>
            <p>{systemAuditDigest.scoreCapReason || "Scores stay capped until live route trust is value-scored."}</p>
            {agentProofBundleLoaded ? (
              <div
                className={`fluxos-agent-proof-bundle-chip ${agentProofBundleTone}`}
                data-agent-proof-bundle-complete={agentProofBundleComplete ? "true" : "false"}
                data-agent-proof-bundle-digest="true"
                data-agent-proof-bundle-status={agentProofBundleStatus}
              >
                <div>
                  <span>Agent proof bundle</span>
                  <strong>{agentProofBundleComplete ? "Complete evidence bundle" : titleizeToken(agentProofBundleStatus)}</strong>
                  <p>{agentProofBundleEvidenceLine || agentProofBundle.label || "Latest authenticated Agent proof is indexed."}</p>
                </div>
                {agentProofBundleTargetMissionId ? (
                  <button
                    data-agent-proof-bundle-action="open-complete-proof"
                    onClick={() => onOpenBuilderDetail?.(agentProofBundleTargetMissionId)}
                    type="button"
                  >
                    Open proof mission
                  </button>
                ) : null}
              </div>
            ) : null}
            <div className="fluxos-t3-repair-plan" aria-label="T3 parity repair plan">
              <div className="fluxos-t3-repair-plan-head">
                <span>T3 parity repair plan</span>
                <strong>{`${t3AheadCount}/${t3TotalCount || 7} ahead · ${t3DeficitCount} to beat`}</strong>
                <p>{systemAuditDigest.t3Reference?.latestObservedRelease || "Latest T3 release evidence is not loaded."}</p>
              </div>
              <div className="fluxos-t3-repair-plan-list">
                {t3RepairRows.length > 0 ? t3RepairRows.map(item => (
                  <button
                    className={item.delta < 0 ? "bad" : "warn"}
                    key={`t3-repair-${item.id}`}
                    onClick={() => onRequestAction?.("t3-repair:open", { item: item.raw })}
                    type="button"
                  >
                    <span>{`${item.lane} · priority ${item.priority}`}</span>
                    <strong>{item.category}</strong>
                    <p>{item.nextAction}</p>
                    <em>
                      {Number.isFinite(item.delta)
                        ? `Delta ${item.delta >= 0 ? "+" : ""}${item.delta}`
                        : "Needs scoring"}
                      {item.fluxioScore || item.t3Score ? ` · Fluxio ${item.fluxioScore ?? "--"}/20 · T3 ${item.t3Score ?? "--"}/20` : ""}
                    </em>
                  </button>
                )) : (
                  <article>
                    <span>T3 parity</span>
                    <strong>No tracked T3 deficits loaded</strong>
                    <p>{systemAuditDigest.nextAction || "Keep live route-trust and public launch evidence current."}</p>
                  </article>
                )}
              </div>
            </div>
            {systemLossBreakdown?.schema ? (
              <div
                className="fluxos-system-loss"
                aria-label="System gap breakdown"
                data-system-loss-current="true"
              >
                <div>
                  <span>System gap</span>
                  <strong>{systemLossHeadline}</strong>
                  <p>{systemLossSubline}</p>
                </div>
                <div className="fluxos-system-loss-drivers">
                  {systemLossDriverRows.map(item => (
                    <article key={item.id}>
                      <span>{`${item.lane} · gap ${item.loss}`}</span>
                      <strong>{item.title}</strong>
                      <p>{item.detail}</p>
                      {item.nextAction ? <em>{item.nextAction}</em> : null}
                    </article>
                  ))}
                </div>
              </div>
            ) : null}
            {storageTriageSummary?.schema ? (
              <div
                className="fluxos-storage-triage"
                aria-label="NAS storage triage"
                data-storage-triage-summary="true"
              >
                <div>
                  <span>Storage triage</span>
                  <strong>
                    {`${storageTriageSummary.usedPercent || nasStorageUsedPercent || 0}% used · ${storageTriageSummary.generatedCandidateCount || 0} generated cleanup`}
                  </strong>
                  <p>
                    {storageTriageSummary.largestAccountedPath
                      ? `${storageTriageSummary.largestAccountedPath} accounts for ${storageTriageSummary.largestAccountedGB || 0} GB in bounded probes.`
                      : storageTriageSummary.nextAction || "Storage triage is grounded in live NAS probes."}
                  </p>
                </div>
                <div className="fluxos-storage-triage-grid">
                  {storageTriageRows.slice(0, 5).map(item => (
                    <article className={item.severity || "medium"} key={item.id || item.title}>
                      <span>{`${titleizeToken(item.kind || "probe")} · ${item.safeToDelete ? "allowlisted" : "operator review"}`}</span>
                      <strong>{item.title || "Storage probe"}</strong>
                      <p>{item.detail || item.nextAction || "No detail recorded."}</p>
                      {item.nextAction ? <em>{item.nextAction}</em> : null}
                    </article>
                  ))}
                </div>
                {storageOperatorHandoff?.schema ? (
                  <div className="fluxos-storage-handoff compact" data-storage-operator-handoff="true">
                    <span>Operator handoff</span>
                    <strong>{storageOperatorHandoff.summary}</strong>
                    <code>{storageOperatorHandoff.primaryCommand || "npm run plan:nas-storage-cleanup"}</code>
                  </div>
                ) : null}
              </div>
            ) : null}
            {deploymentDurabilitySummary?.schema ? (
              <div
                className="fluxos-storage-triage"
                aria-label="Deployment durability"
                data-deployment-durability-summary="true"
              >
                <div>
                  <span>Deployment durability</span>
                  <strong>{deploymentDurabilitySummary.headline || titleizeToken(deploymentDurabilitySummary.status || "unknown")}</strong>
                  <p>
                    {deploymentTemporaryCount
                      ? `${deploymentTemporaryCount} live path${deploymentTemporaryCount === 1 ? "" : "s"} point into /tmp; release claims stay capped until durable files replace them.`
                      : deploymentDurabilitySummary.nextAction || "Deployment durability is checked from active release paths."}
                  </p>
                </div>
                <div className="fluxos-storage-triage-grid">
                  {asList(deploymentDurabilitySummary.checkedPaths).slice(0, 4).map(item => (
                    <article className={item.severity || "medium"} key={item.path || item.target}>
                      <span>{item.temporaryTarget ? "temporary recovery" : "symlink"}</span>
                      <strong>{item.path || "Release path"}</strong>
                      <p>{item.target || "No symlink target recorded."}</p>
                      <em>{item.detail || deploymentDurabilitySummary.nextAction}</em>
                    </article>
                  ))}
                </div>
              </div>
            ) : null}
            {designDebtSummary?.schema ? (
              <div
                className="fluxos-design-debt"
                aria-label="Design and operator experience debt"
                data-design-debt-summary="true"
              >
                <div>
                  <span>Design debt</span>
                  <strong>{designDebtSummary.headline || "Operator experience debt is being tracked."}</strong>
                  <p>
                    {`Interface ${designDebtSummary.interfaceScoreOutOf20 || "--"}/20 · launch ${designDebtSummary.launchScoreOutOf20 || "--"}/20 · ${designDebtSummary.repairMissionCount || 0} repair mission${Number(designDebtSummary.repairMissionCount || 0) === 1 ? "" : "s"}`}
                  </p>
                </div>
                <div className="fluxos-design-debt-grid">
                  {designDebtRows.slice(0, 4).map(item => (
                    <article className={item.severity || "medium"} key={item.id || item.title}>
                      <span>{titleizeToken(item.status || item.severity || "open")}</span>
                      <strong>{item.title || "Design debt"}</strong>
                      <p>{item.detail || item.nextAction || "Keep the UI tied to live proof."}</p>
                      {item.nextAction ? <em>{item.nextAction}</em> : null}
                    </article>
                  ))}
                </div>
              </div>
            ) : null}
            {missionAdvancementSummary?.schema ? (
              <div
                className="fluxos-mission-advancement"
                aria-label="Live mission advancement"
                data-mission-advancement-summary="true"
              >
                <div>
                  <span>Mission advancement</span>
                  <strong>
                    {`${missionAdvancementSummary.realOutputMissionCount || 0} real-output · ${missionAdvancementSummary.repairMissionCount || 0} repair`}
                  </strong>
                  <p>{missionAdvancementSummary.nextAction || "Keep mission rows grounded in live runtime output."}</p>
                </div>
                <div className="fluxos-mission-advancement-grid">
                  {missionProofAdvancementRows.slice(0, 4).map(item => (
                    <article className={item.health || "unknown"} key={item.missionId || item.title}>
                      <span>{`${item.runtime || "runtime"} · ${titleizeToken(item.status || "unknown")}`}</span>
                      <strong>{item.title || item.missionId}</strong>
                      <p>
                        {`${titleizeToken(item.health || "unknown")} · ${item.agentMessageCount || 0} messages · ${item.runtimeOutputCount || 0} outputs`}
                      </p>
                      <em>
                        {item.proofStateLabel ||
                          (item.evidenceScreenshotPath
                            ? "screenshot proof attached"
                            : "runtime proof state not attached")}
                      </em>
                    </article>
                  ))}
                </div>
              </div>
            ) : null}
            {systemAuditDigest.redTeamEscalation?.historyRows ? (
              <p>
                {`Red-team escalation: ${systemAuditDigest.redTeamEscalation.historyRows} rows · `}
                {`${systemAuditDigest.redTeamEscalation.latestResistanceScore || 0} resistance · `}
                {`next ${systemAuditDigest.redTeamEscalation.nextAttemptBudget || 0} attempts`}
              </p>
            ) : null}
            {systemAuditDigest.watchdogSelfImprovement?.schema ? (
              <div className="fluxos-watchdog-trend" aria-label="Watchdog self-improvement trend">
                <div>
                  <span>Watchdog self-improvement</span>
                  <strong>
                    {`${systemAuditDigest.watchdogSelfImprovement.historyRows || 0} receipts · `}
                    {`${systemAuditDigest.watchdogSelfImprovement.completedReceipts || 0} completed`}
                  </strong>
                  <p>
                    {systemAuditDigest.watchdogSelfImprovement.trendReady
                      ? "Cadence trend is ready for release proof."
                      : systemAuditDigest.watchdogSelfImprovement.nextAction}
                  </p>
                </div>
                <div className="fluxos-watchdog-trend-metrics">
                  <em>{`Latest ${systemAuditDigest.watchdogSelfImprovement.latestStatus || "missing"}`}</em>
                  <em>{`History #${systemAuditDigest.watchdogSelfImprovement.latestHistoryIndex || 0}`}</em>
                  <em>{`Next ${systemAuditDigest.watchdogSelfImprovement.nextAttemptBudget || 0} attempts`}</em>
                </div>
                {asList(systemAuditDigest.watchdogSelfImprovement.recentReceipts).length > 0 ? (
                  <div className="fluxos-watchdog-receipts" aria-label="Recent watchdog self-improvement receipts">
                    {asList(systemAuditDigest.watchdogSelfImprovement.recentReceipts).slice(-3).map(item => (
                      <article key={`watchdog-receipt-${item.historyIndex}-${item.generatedAt}`}>
                        <span>{`#${item.historyIndex || 0} · ${titleizeToken(item.status || "unknown")}`}</span>
                        <strong>{`${item.completedSteps || 0} step${item.completedSteps === 1 ? "" : "s"}`}</strong>
                        <p>{item.generatedAt || "No timestamp recorded"}</p>
                      </article>
                    ))}
                  </div>
                ) : null}
              </div>
            ) : null}
            <div className="fluxos-gap-radar-grid">
              {asList(systemAuditDigest.deficits).length > 0 ? (
                asList(systemAuditDigest.deficits).slice(0, 4).map(item => (
                  <article className={item.delta < 0 ? "bad" : "warn"} key={item.category}>
                    <span>{`Fluxio ${item.fluxioScore}/20 · T3 ${item.t3Score}/20`}</span>
                    <strong>{item.category}</strong>
                    <p>{item.nextAction}</p>
                  </article>
                ))
              ) : (
                <article className="good">
                  <span>T3 comparison</span>
                  <strong>All tracked categories are ahead.</strong>
                  <p>{systemAuditDigest.nextAction}</p>
                </article>
              )}
              {asList(systemAuditDigest.badFirst).slice(0, 3).map(item => (
                <article className="warn" key={`bad-first-${item.title || item.detail}`}>
                  <span>Still weak</span>
                  <strong>{item.title || "Current gap"}</strong>
                  <p>{item.detail}</p>
                </article>
              ))}
            </div>
            {asList(systemAuditDigest.improvementQueue).length > 0 ? (
              <div className="fluxos-improvement-queue" aria-label="System improvement queue">
                <span>System improvement queue</span>
                {asList(systemAuditDigest.improvementQueue).slice(0, 5).map(item => (
                  <button
                    key={item.id || item.title}
                    onClick={() => onRequestAction?.("system-improvement:open", { item })}
                    type="button"
                  >
                    <strong>{item.title}</strong>
                    <em>{`${item.lane || "System"} · ${item.status || "open"} · priority ${item.priority || 0}`}</em>
                    <p>{item.nextAction || item.detail}</p>
                  </button>
                ))}
              </div>
            ) : null}
            <div className="fluxos-gap-radar-strengths" aria-label="T3 strengths to beat">
              <span>T3 strengths to beat</span>
              {asList(systemAuditDigest.t3Reference?.strengthsToBeat).slice(0, 5).map(item => (
                <em key={`t3-strength-${item}`}>{item}</em>
              ))}
            </div>
            {asList(systemAuditDigest.activeGapMissions).length > 0 ? (
              <div className="fluxos-gap-mission-strip" aria-label="Active missions addressing system gaps">
                <span>Active gap missions</span>
                {asList(systemAuditDigest.activeGapMissions).slice(0, 4).map(item => (
                  <button
                    key={item.missionId || item.title}
                    onClick={() => onOpenBuilderDetail?.(item.missionId)}
                    type="button"
                  >
                    <strong>{item.title || item.missionId}</strong>
                    <em>{`${item.gapSignal || "Route-trust sampling"} · ${item.status || "status unknown"}`}</em>
                  </button>
                ))}
              </div>
            ) : null}
          </section>
        ) : null}
        {publicLaunchReadiness.status ? (
          <section
            className="fluxos-gap-radar fluxos-public-launch-proof-path"
            aria-label={publicLaunchReadiness.ok ? "Live public launch proof" : "Live public launch blocker"}
            data-public-launch-proof-path="true"
            data-public-launch-ready={publicLaunchReadiness.ok ? "true" : "false"}
          >
            <div className="fluxos-section-head">
              <span>{publicLaunchReadiness.ok ? "Live public launch proof" : "Live public launch blocker"}</span>
              <strong>{titleizeToken(publicLaunchReadiness.status)}</strong>
            </div>
            <p>
              {publicLaunchReadiness.nextAction ||
                (publicLaunchReadiness.ok
                  ? "Public launch is proven by current public web, release packet, and external publication receipts."
                  : "Public launch is not proven until current web and external publication evidence are present.")}
            </p>
            <div className="fluxos-public-launch-steps" aria-label="Public launch proof path">
              {publicLaunchSteps.map((step, index) => (
                <article className={step.tone} data-public-launch-proof-step={step.id} key={`public-launch-step-${step.id}`}>
                  <span>{`0${index + 1} · ${step.state}`}</span>
                  <strong>{step.label}</strong>
                  <p>{step.detail}</p>
                  <em>{step.checks.length ? `${step.checks.filter(item => item.passed).length}/${step.checkIds.length} checks passed` : "No live check rows"}</em>
                </article>
              ))}
            </div>
            {publicLaunchRepairPacket?.schema ? (
              <div className="fluxos-improvement-queue" aria-label="Public launch repair packet" data-public-launch-repair-packet="true">
                <span>
                  Launch repair packet / proof · {publicLaunchRepairPacket.canClaimPublicLaunch ? "public launch proven" : "cannot claim public launch"}
                </span>
                <button type="button">
                  <strong>{titleizeToken(publicLaunchRepairPacket.primaryBlocker || publicLaunchReadiness.status || "Launch state")}</strong>
                  <em>
                    {`${publicLaunchRepairPacket.sourceCoverage || "source coverage unknown"} · ${publicLaunchRepairPacket.releaseBlockingPathCount ?? publicLaunchRepairPacket.releaseBlockingSampleCount ?? 0} release-impacting paths`}
                  </em>
                </button>
                <button type="button">
                  <strong>Next publish action</strong>
                  <em>{publicLaunchRepairPacket.nextAction || publicLaunchReadiness.nextAction}</em>
                </button>
                <button type="button">
                  <strong>Verifier command</strong>
                  <em>
                    {asList(publicLaunchRepairPacket.commands)[0]?.command ||
                      publicLaunchRepairPacket.stagingPlan?.verifyCommand ||
                      "npm run verify:public-launch"}
                  </em>
                </button>
                <button type="button">
                  <strong>Receipt targets</strong>
                  <em>
                    {asList(publicLaunchRepairPacket.receiptTargets)[0]?.path ||
                      publicLaunchReadiness.stagingProof?.evidencePath ||
                      ".agent_control/public_launch_readiness/latest.json"}
                  </em>
                </button>
                {asList(publicLaunchRepairPacket.orderedLanes).slice(0, 5).map(item => (
                  <button key={`public-launch-repair-lane-${item.lane}`} type="button">
                    <strong>{`${titleizeToken(item.lane || "lane")} · ${item.count || 0}`}</strong>
                    <em>{item.nextAction}</em>
                  </button>
                ))}
                {publicLaunchRepairPacket.stagingPlan?.schema ? (
                  <button data-public-launch-staging-plan="true" type="button">
                    <strong>{`Release staging plan · ${publicLaunchRepairPacket.stagingPlan.releaseImpactPathCount || 0} release paths`}</strong>
                    <em>{publicLaunchRepairPacket.stagingPlan.nextAction}</em>
                  </button>
                ) : null}
                {publicLaunchReadiness.stagingProof?.schema ? (
                  <button data-public-launch-staging-proof="true" type="button">
                    <strong>{`Staging proof archived · ${publicLaunchReadiness.stagingProof.releaseImpactPathCount || 0} release paths`}</strong>
                    <em>{publicLaunchReadiness.stagingProof.evidencePath || publicLaunchReadiness.stagingProof.nextAction}</em>
                  </button>
                ) : null}
                {asList(publicLaunchRepairPacket.stagingPlan?.groups).slice(0, 4).map(item => (
                  <button key={`public-launch-staging-group-${item.lane}`} type="button">
                    <strong>{`git add ${titleizeToken(item.lane || "lane")} · ${item.pathCount || 0}`}</strong>
                    <em>{item.command}</em>
                  </button>
                ))}
                {asList(publicLaunchRepairPacket.commands).slice(0, 4).map(item => (
                  <button key={`public-launch-repair-command-${item.label}`} type="button">
                    <strong>{item.label}</strong>
                    <em>{item.command}</em>
                  </button>
                ))}
                {asList(publicLaunchRepairPacket.receiptTargets).slice(0, 3).map(item => (
                  <button key={`public-launch-repair-receipt-${item.path}`} type="button">
                    <strong>{item.label}</strong>
                    <em>{item.path}</em>
                  </button>
                ))}
              </div>
            ) : null}
            <div className="fluxos-gap-radar-grid">
              {asList(publicLaunchReadiness.missing).map(item => (
                <article className="warn" key={`public-launch-missing-${item}`}>
                  <span>Missing proof</span>
                  <strong>{item}</strong>
                  <p>Required by the live NAS public-launch readiness verifier.</p>
                </article>
              ))}
              {asList(publicLaunchReadiness.blockers).slice(0, 3).map(item => (
                <article className="warn" key={`public-launch-blocker-${item.checkId || item.id || item.title}`}>
                  <span>{item.checkId || item.id || "Blocker"}</span>
                  <strong>{item.title || item.label || titleizeToken(item.status || "Needs proof")}</strong>
                  <p>{item.details || item.detail || item.nextAction || item.reason || "Verifier requires current public evidence."}</p>
                </article>
              ))}
            </div>
            {publicLaunchReadiness.publicWeb?.dirtySourceTriage?.schema || asList(publicLaunchReadiness.publicWeb?.sourceDirtyPathSample).length > 0 ? (
              <div className="fluxos-improvement-queue" aria-label="Public web dirty source sample">
                <span>
                  Dirty source sample · {publicLaunchReadiness.publicWeb?.sourceDirtyPathCount || 0} paths
                </span>
                {publicLaunchReadiness.publicWeb?.dirtySourceTriage?.schema ? (
                  <button data-public-launch-dirty-source-triage="true" type="button">
                    <strong>
                      {`${publicLaunchReadiness.publicWeb.dirtySourceTriage.releaseBlockingSampleCount || 0} release-impacting sample paths`}
                    </strong>
                    <em>{publicLaunchReadiness.publicWeb.dirtySourceTriage.nextAction}</em>
                  </button>
                ) : null}
                {asList(publicLaunchReadiness.publicWeb?.sourceDirtyPathSample).slice(0, 8).map(item => (
                  <button key={`public-web-dirty-${item}`} type="button">
                    <strong>{item}</strong>
                    <em>Must be committed, published, or intentionally excluded before current public-web proof can pass.</em>
                  </button>
                ))}
              </div>
            ) : null}
            {publicLaunchReadiness.publicationProof?.nextAction ? (
              <p>
                Publication proof: {publicLaunchReadiness.publicationProof.nextAction} Expected receipt:{" "}
                {publicLaunchReadiness.publicationProof.npmReceiptPath ||
                  publicLaunchReadiness.publicationProof.signedInstallerReceiptPath ||
                  ".agent_control/publication/*"}
              </p>
            ) : null}
          </section>
        ) : null}
        {isLiveBackend && (selectedMissionId || workbenchState?.missionTitle) ? (
          <section className="fluxos-selected-agent-preview" aria-label="Selected Agent live thread preview">
            <div>
              <span>Selected Agent thread</span>
              <strong>{workbenchState?.missionTitle || selectedMissionRow?.name || selectedMissionRow?.title || "Live mission"}</strong>
              <p>{workbenchState?.progress?.nextAction || selectedMissionRow?.turningPoint || "Open Agent for the full live transcript and runtime trace."}</p>
            </div>
            {selectedProgressValue == null ? (
              <em>No live percentage returned</em>
            ) : (
              <i
                aria-label={`${workbenchState?.progress?.label || "Selected mission progress"} ${selectedProgressValue}%`}
                style={{ "--progress": `${selectedProgressValue}%` }}
              />
            )}
            <div className="fluxos-selected-agent-events">
              {selectedThreadRows.length > 0 ? selectedThreadRows.map(item => (
                <article key={item.id || item.label || item.timestamp} data-mission-id={item.missionId || workbenchState?.missionId || ""}>
                  <span>{timestampLabel(item.timestamp) || titleizeToken(item.status || "live")}</span>
                  <strong>{agentPreviewTitle(item)}</strong>
                  <p>{agentPreviewDetail(item)}</p>
                </article>
              )) : (
                <article>
                  <span>Live detail</span>
                  <strong>Open Agent for current messages</strong>
                </article>
              )}
            </div>
            <button disabled={!selectedMissionId} onClick={() => onOpenBuilderDetail?.(selectedMissionId)} type="button">Open Agent thread</button>
          </section>
        ) : null}
        <section className="fluxos-flow-board">
          {rows.length > 0 ? rows.map((row, index) => {
            const tuple = Array.isArray(row)
              ? row
              : [row.title || row.name || "Workspace flow", row.kind || row.status || "run", row.status || "active", row.progress];
            const width = progressWidth(tuple[3]);
            const progressLabel = row?.progressLabel || (row?.displayAsCompletion === false ? "Non-completion progress" : "");
            const progressKind = row?.progressKind || (row?.displayAsCompletion === false ? "non_completion_progress" : "");
            return (
              <button
                className={cx("fluxos-flow-card", isLiveBackend && "live-row", ["proof_repair", "runtime_budget_exhausted"].includes(progressKind) && "proof-repair")}
                data-progress-kind={progressKind || undefined}
                key={`${tuple[0]}-${index}`}
                onClick={() => onSelectFlow?.(row?.id || tuple[0])}
                type="button"
              >
                <span>{tuple[1]}</span>
                <strong>{tuple[0]}</strong>
                <p>{progressLabel ? `${tuple[2]} · ${progressLabel}` : tuple[2]}</p>
                {width ? (
                  <div aria-label={`${progressLabel || "Live progress"} ${width}`}><i style={{ width }} /></div>
                ) : isLiveBackend ? (
                  <small className="fluxos-live-progress-missing">No numeric progress returned by NAS</small>
                ) : (
                  <div><i style={{ width: `${70 + index * 3}%` }} /></div>
                )}
              </button>
            );
          }) : (
            <article className="fluxos-flow-empty">
              <span>{liveDataBlocked ? "Live data unavailable" : liveLoading ? "Connecting to NAS" : "Waiting for NAS data"}</span>
              <strong>{liveDataBlocked ? "Mission rows cannot be trusted yet" : liveLoading ? "Loading live mission rows" : "No live mission rows loaded yet"}</strong>
              <p>{liveDataBlocked ? liveSummaryContract.detail || "Refresh the control room before continuing." : liveLoading ? "The Builder surface is waiting for the authenticated control-room summary and is not showing cached or sample missions." : "Refresh the control room or sign in again; fixture flow cards are hidden in live mode."}</p>
            </article>
          )}
        </section>
        <section className="fluxos-context-roots" aria-label="Mission context roots">
          <div className="fluxos-section-head">
            <span>Mission context roots</span>
            <strong>
              {selectedContext?.counts?.totalRoots || missionContextRoots.length || 0} visible root{(selectedContext?.counts?.totalRoots || missionContextRoots.length || 0) === 1 ? "" : "s"}
            </strong>
          </div>
          <p>{selectedContext?.recommendedAction || "Live missions show primary root, execution root, sync mirrors, and related project roots before cross-project edits."}</p>
          <div className="fluxos-context-root-grid">
            {missionContextRoots.length > 0 ? (
              missionContextRoots.map((root, index) => (
                <button
                  className={cx("fluxos-context-root", root.blockedMissionCount > 0 && "warn", root.currentMission && "active")}
                  key={root.rootId || `${root.workspaceId}-${root.role}-${index}`}
                  onClick={() => onSelectProject?.(root.workspaceId || root.rootPath || root.rootId)}
                  type="button"
                >
                  <span>{titleizeToken(root.role)} · {root.writableByMission ? "writable" : "read-only"}</span>
                  <strong>{root.folderLabel || root.workspaceName || "Root"}</strong>
                  <p>{root.rootPath || "No path recorded."}</p>
                </button>
              ))
            ) : (
              <article className="fluxos-context-root empty">
                <span>Awaiting live mission</span>
                <strong>No context roots in this preview</strong>
                <p>Open a live mission snapshot to inspect write scope and related projects.</p>
              </article>
            )}
          </div>
        </section>
      </section>

      <section className="fluxos-pipeline">
        <div className="fluxos-section-head">
          <span>Execution pipeline</span>
          <strong>Preview to merge</strong>
        </div>
        {(isLiveBackend ? ["NAS summary loaded", "Mission rows mapped", "Notifications attached", "Slice events visible", "Proof ready", "Operator review"] : ["Plan accepted", "Files changed", "Visual review", "Tests", "Approval", "Merge"]).map((step, index) => (
          <button className={index < 3 ? "complete" : index === 3 ? "active" : ""} key={step} onClick={() => fluxioAction(onRequestAction, `builder:pipeline:${step}`)} type="button">
            <span>{String(index + 1).padStart(2, "0")}</span>
            <strong>{step}</strong>
          </button>
        ))}
      </section>

      <section className="fluxos-review-bundle">
        <div className="fluxos-section-head">
          <span>Review bundle</span>
          <strong>Changes ready for inspection</strong>
        </div>
        {changes.length > 0 ? changes.map((item, index) => {
          const tuple = Array.isArray(item)
            ? item
            : changedItemTuple(item);
          return (
            <article key={`${tuple[0]}-${index}`}>
              <Code2 size={16} strokeWidth={1.8} />
              <div>
                <strong>{tuple[0]}</strong>
                <p>{tuple[1]}</p>
              </div>
              <span>{tuple[2]}</span>
            </article>
          );
        }) : (
          <article>
            <Code2 size={16} strokeWidth={1.8} />
            <div>
              <strong>No file-level change rows in the live summary</strong>
              <p>Open a mission detail or proof digest for file-level evidence.</p>
            </div>
            <span>live</span>
          </article>
        )}
        <div className="fluxos-review-actions">
          <button disabled={!selectedMissionId} onClick={() => onOpenBuilderDetail?.(selectedMissionId)} type="button">Open review</button>
          <button className="primary" onClick={() => onSelectProject?.("current")} type="button">Publish check</button>
        </div>
        <div className="fluxos-builder-proof-grid">
          <article>
            <span>Project health</span>
            <strong>{projectHealthRows.length} supervised project{projectHealthRows.length === 1 ? "" : "s"}</strong>
            {projectHealthRows.slice(0, 3).map(item => (
              <button className={cx("fluxos-proof-row", item.blockedCount > 0 && "warn")} key={item.id} onClick={() => onSelectProject?.(item.id)} type="button">
                <span>{item.activeCount} active · {item.blockedCount} blocked</span>
                <strong>{item.title}</strong>
                <p>{item.detail}</p>
              </button>
            ))}
          </article>
          <article>
            <span>Sub-agent lanes</span>
            <strong>{projectHealthRows.reduce((total, item) => total + item.laneCount, 0)} planner/executor/verifier lane{projectHealthRows.reduce((total, item) => total + item.laneCount, 0) === 1 ? "" : "s"}</strong>
            <p>Delegated Hermes lane counts are carried from the live mission rows instead of hidden in logs. Compatibility lanes are shown only when a live row names them.</p>
          </article>
        </div>
        {isLiveBackend && proofDiffRows.length === 0 ? (
          <section className="proof-side-by-side-diff empty-live" aria-label="Supervisor proof state">
            <div className="proof-side-by-side-head">
              <div>
                <span>Supervisor evidence</span>
                <strong>No live proof diff rows returned</strong>
                <p>The Builder surface is not inventing proof rows. Open the Agent detail when the mission has emitted review evidence.</p>
              </div>
            </div>
          </section>
        ) : (
        <section className={cx("proof-side-by-side-diff", proofDiffWrap ? "wrap" : "no-wrap")} aria-label="Side-by-side proof diff with wrap toggle">
          <div className="proof-side-by-side-head">
            <div>
              <span>Supervisor evidence</span>
              <strong>Side-by-side proof diff</strong>
              <p>{visibleProofDiffRows.length} of {proofDiffRows.length} rows · {workbenchState?.proofDiff?.source || "live mission proof drawer"}</p>
            </div>
            <button onClick={() => setProofDiffWrap(current => !current)} type="button">
              {proofDiffWrap ? "Disable wrap" : "Enable wrap"}
            </button>
          </div>
          <div className="proof-diff-table" role="table" aria-label="Expected proof versus captured evidence">
            <div className="proof-diff-row header" role="row">
              <span role="columnheader">Expectation</span>
              <span role="columnheader">Captured evidence</span>
              <span role="columnheader">State</span>
            </div>
            {visibleProofDiffRows.length > 0 ? visibleProofDiffRows.map(row => (
              <div className={cx("proof-diff-row", row.tone === "warn" && "warn")} key={row.id} role="row">
                <span role="cell"><small>{row.category}</small>{row.expected}</span>
                <span role="cell">{row.captured}</span>
                <span role="cell">{row.status}</span>
              </div>
            )) : (
              <div className="proof-diff-row warn" role="row">
                <span role="cell">Mission output or review artifact</span>
                <span role="cell">No proof rows are attached to this Builder snapshot yet.</span>
                <span role="cell">Missing</span>
              </div>
            )}
          </div>
          {proofDiffRows.length > proofDiffVisibleCount ? (
            <button className="proof-list-more" onClick={() => setProofDiffVisibleCount(count => count + 12)} type="button">
              Show more diff evidence
            </button>
          ) : null}
        </section>
        )}
      </section>
    </div>
  );
}

function FluxioBuilderReviewSurface({
  builderRows = [],
  liveDataStatus,
  messages = [],
  onSelectFlow,
  onSetSurface,
  runtimeCompartment,
  timelineMoments = [],
  workbenchState,
}) {
  const missionId = String(
    workbenchState?.missionId ||
      workbenchState?.mission_id ||
      runtimeCompartment?.missionId ||
      runtimeCompartment?.mission_id ||
      "",
  ).trim();
  const sortedRows = sortLiveBuilderRows(builderRows);
  const selectedRow =
    sortedRows.find(row => String(row?.id || row?.missionId || row?.mission_id || "").trim() === missionId) ||
    sortedRows[0] ||
    null;
  const missionTitle =
    selectedRow?.name ||
    selectedRow?.title ||
    workbenchState?.missionTitle ||
    workbenchState?.title ||
    missionId ||
    "Selected mission";
  const missionStatus = selectedRow?.status || workbenchState?.status || runtimeCompartment?.status || "status unavailable";
  const progressValue =
    clampPercent(selectedRow?.progress) ??
    clampPercent(workbenchState?.progress?.value) ??
    clampPercent(runtimeCompartment?.progress?.value);
  const progressLabel = progressValue == null ? "Progress not reported" : `${progressValue}%`;
  const reviewEntries = useMemo(
    () => buildAgentReplayEntries({
      messages,
      moments: timelineMoments,
      runtimeCompartment,
    }),
    [messages, runtimeCompartment, timelineMoments],
  );
  const kindCounts = reviewEntries.reduce((acc, entry) => {
    acc[entry.kind] = (acc[entry.kind] || 0) + 1;
    return acc;
  }, {});
  const reviewChartRows = [
    { id: "messages", label: "Messages", value: kindCounts.message || 0 },
    { id: "commands", label: "Commands", value: kindCounts.command || 0 },
    { id: "files", label: "Code changes", value: kindCounts.files || 0 },
    { id: "previews", label: "Previews", value: kindCounts.preview || 0 },
  ];
  const maxChartValue = Math.max(1, ...reviewChartRows.map(row => row.value));
  const runtimeLabel =
    selectedRow?.runtime ||
    selectedRow?.runtimeId ||
    workbenchState?.runtime ||
    runtimeCompartment?.runtime ||
    "Runtime not reported";
  const routeLabel = [
    runtimeCompartment?.route?.provider ? routeProviderDisplayLabel(runtimeCompartment.route.provider, "") : "",
    runtimeCompartment?.route?.model ? routeModelDisplayLabel(runtimeCompartment.route.model, "") : "",
  ].filter(Boolean).join(" / ") || selectedRow?.route || "Route not reported";
  const liveSourceLabel = liveDataStatus?.source || (liveDataStatus?.previewMode === "live" ? "live backend" : "local snapshot");

  return (
    <section
      className="fluxos-builder-review-surface"
      data-builder-review-surface="true"
      data-mission-id={missionId}
    >
      <header className="fluxos-builder-review-head">
        <button
          className="fluxos-builder-review-back"
          onClick={() => onSetSurface?.("builder")}
          type="button"
        >
          <ArrowLeft size={16} strokeWidth={2} />
          <span>Builder</span>
        </button>
        <div>
          <span>Agent Review</span>
          <h1>{missionTitle}</h1>
          <p>{missionId ? `Mission ${missionId}` : "Select a mission in Builder to load replay evidence."}</p>
        </div>
        <div className="fluxos-builder-review-actions">
          <button disabled={!missionId} onClick={() => missionId && onSelectFlow?.(missionId)} type="button">
            Open Agent Live
          </button>
        </div>
      </header>

      <section className="fluxos-builder-review-state" aria-label="Mission state summary">
        <article>
          <span>Status</span>
          <strong>{titleizeToken(missionStatus)}</strong>
        </article>
        <article>
          <span>Progress</span>
          <strong>{progressLabel}</strong>
        </article>
        <article>
          <span>Runtime</span>
          <strong>{runtimeDisplayLabel(runtimeLabel)}</strong>
        </article>
        <article>
          <span>Route</span>
          <strong>{routeLabel}</strong>
        </article>
        <article>
          <span>Source</span>
          <strong>{liveSourceLabel}</strong>
        </article>
      </section>

      <section className="fluxos-builder-review-chart" aria-label="Replay evidence chart">
        <div className="fluxos-builder-review-progress">
          <span>Mission progress</span>
          <strong>{progressLabel}</strong>
          <div aria-hidden="true"><i style={{ width: `${progressValue == null ? 0 : progressValue}%` }} /></div>
        </div>
        <div className="fluxos-builder-review-bars">
          {reviewChartRows.map(row => (
            <article key={row.id}>
              <span>{row.label}</span>
              <strong>{row.value}</strong>
              <div aria-hidden="true"><i style={{ width: `${Math.max(4, (row.value / maxChartValue) * 100)}%` }} /></div>
            </article>
          ))}
        </div>
      </section>

      {reviewEntries.length ? (
        <>
          <FluxioAgentReplay
            entries={reviewEntries}
            missionId={missionId}
            missionStatus={missionStatus}
            progressLabel={progressLabel}
          />
          <section className="fluxos-builder-review-timeline" aria-label="Full mission replay timeline">
            {reviewEntries.map((entry, index) => {
              const EntryIcon = AGENT_REPLAY_KIND_ICONS[entry.kind] || History;
              return (
                <article data-review-timeline-row="true" key={entry.id || `review-entry-${index}`}>
                  <span className="fluxos-builder-review-mark"><EntryIcon size={16} strokeWidth={2} /></span>
                  <div>
                    <strong>{entry.title || titleizeToken(entry.kind || "activity")}</strong>
                    {entry.detail ? <p>{entry.detail}</p> : null}
                    {asList(entry.files).length ? (
                      <ul>
                        {asList(entry.files).slice(0, 8).map(file => (
                          <li key={`${entry.id}-${file}`}>{String(file)}</li>
                        ))}
                      </ul>
                    ) : null}
                    {entry.image ? <img alt={entry.title || "Preview artifact"} loading="lazy" src={entry.image} /> : null}
                  </div>
                  <small>{entry.time || entry.actor || "runtime"}</small>
                </article>
              );
            })}
          </section>
        </>
      ) : (
        <section className="fluxos-builder-review-empty" data-builder-review-empty="true">
          <Bot size={20} strokeWidth={1.9} />
          <div>
            <strong>No replay evidence loaded for this mission yet</strong>
            <p>Builder Review is ready, but the current mission detail has not returned messages, runtime activity, changed files, or preview artifacts.</p>
          </div>
          <button disabled={!missionId} onClick={() => missionId && onSelectFlow?.(missionId)} type="button">
            Open Agent Live
          </button>
        </section>
      )}
    </section>
  );
}

const FLUXIO_SKILL_DRAFTS_KEY = "fluxio.skills.drafts";

function loadFluxioSkillDrafts() {
  if (typeof window === "undefined") return {};
  try {
    const parsed = JSON.parse(window.localStorage?.getItem(FLUXIO_SKILL_DRAFTS_KEY) || "{}");
    return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : {};
  } catch {
    return {};
  }
}

function skillLibraryKey(item, index = 0) {
  return String(item?.id || item?.skillId || item?.name || item?.label || `skill-${index}`).trim();
}

function skillLibraryTitle(item) {
  return String(item?.name || item?.label || item?.id || item?.skillId || "Untitled skill").trim();
}

function skillLibraryBody(item) {
  const value = [
    item?.instructions,
    item?.body,
    item?.content,
    item?.summary,
    item?.description,
  ].find(candidate => String(candidate || "").trim());
  const text = Array.isArray(value) ? value.join("\n") : String(value || "");
  return String(text || "Write or paste this skill's instructions here.").trim();
}

function FluxioSkillsSurface({ callBackend, currentProjectLabel, onRequestAction, selectedWorkspaceId, studioState, skillStudioState, surface, workspaceTargetPath }) {
  const effectiveStudioState = studioState || skillStudioState || {};
  const [skillsClarityMode, setSkillsClarityMode] = useState(() => {
    if (typeof window === "undefined") return "focus";
    return window.localStorage?.getItem("fluxio.skills.clarityMode") || "focus";
  });
  const normalizedSkillsClarityMode = skillsClarityMode === "full" ? "full" : "focus";
  const skillsFocusMode = effectiveStudioState?.liveReady && normalizedSkillsClarityMode === "focus";
  const setLiveSkillsClarityMode = mode => {
    const nextMode = mode === "full" ? "full" : "focus";
    setSkillsClarityMode(nextMode);
    if (typeof window !== "undefined") {
      window.localStorage?.setItem("fluxio.skills.clarityMode", nextMode);
    }
  };
  const ruleSets = asList(effectiveStudioState?.ruleSets).slice(0, 4);
  const isRuleSets = surface === "rule-sets";
  const feedbackLoop = effectiveStudioState?.feedbackLoop || {};
  const routing = feedbackLoop.systemLossRouting || {};
  const latestFeedback = asList(feedbackLoop.latest).slice(0, 3);
  const repairProposals = asList(feedbackLoop.repairProposals).slice(0, 3);
  const measuredSkillCount = Number(feedbackLoop.measuredSkillCount || 0);
  const repairCount = Number(feedbackLoop.repairCount || 0);
  const reinforceCount = Number(feedbackLoop.reinforceCount || 0);
  const heldSkillCount = asList(routing.activeRepairSkillIds).length;
  const liveSkills = asList(effectiveStudioState?.skills)
    .filter(item => {
      if (!effectiveStudioState?.liveReady) {
        return false;
      }
      const status = String(item?.status || item?.promotionState || "").toLowerCase();
      return status && !["fixture", "sample"].includes(status);
    })
    .slice(0, 12);
  const feedbackSkillRows = effectiveStudioState?.liveReady
    ? latestFeedback
      .map(item => ({
        id: item.skillId || item.skill_id || item.feedbackId || "",
        name: item.label || item.skillId || item.skill_id || "Measured skill",
        summary:
          item.nextAction === "repair"
            ? "Live mission-slice feedback marked this skill for repair before reuse."
            : item.nextAction === "reinforce"
              ? "Live mission-slice feedback marked this skill as useful for future routing."
              : "Live mission-slice feedback captured this skill in the current system-gap loop.",
        status: item.nextAction || "measured",
        sourceType: item.sourceKind || "mission-slice",
        category: item.missionId || item.mission_id || "mission feedback",
        feedbackSummary: {
          latestSystemLoss: item.systemLoss,
          trend: item.nextAction || "measured",
          selectionPolicy: { state: item.nextAction || "measured" },
        },
      }))
      .filter(item => item.id || item.name)
      .slice(0, 8)
    : [];
  const displayedSkills = liveSkills;
  const skillSourceState = liveSkills.length > 0 ? "live-nas-registry" : "live-registry-empty";
  const proofMeasuredSkillCount = measuredSkillCount || displayedSkills.length;
  const skillSourceHeadline =
    skillSourceState === "live-nas-registry"
      ? "Live NAS registry"
      : "No installed skills reported";
  const skillSourceDetail =
    skillSourceState === "live-nas-registry"
      ? "Installed project and Codex skills loaded from the authenticated control-room summary."
      : "The authenticated summary returned no installed SKILL.md rows. No sample skills are substituted.";
  const skillSourceMode = liveSkills.length > 0 ? "installed SKILL.md files" : "live registry";
  const showSkillDiagnostics = false;
  const runtimeRouteProof = effectiveStudioState?.runtimeRouteProof || {};
  const runtimeRouteReceipt = runtimeRouteProof?.lastSuccessfulChat || runtimeRouteProof?.receipt || {};
  const m3RouteVerified = Boolean(
    runtimeRouteProof?.verified ||
      runtimeRouteReceipt?.model === "MiniMax-M3" ||
      runtimeRouteProof?.frontendExecutorModel === "MiniMax-M3",
  );
  const frontendRouteModel =
    runtimeRouteReceipt?.model ||
    runtimeRouteProof?.frontendExecutorModel ||
    "MiniMax-M3";
  const frontendRouteProvider =
    runtimeRouteReceipt?.provider ||
    runtimeRouteProof?.frontendExecutorProvider ||
    "minimax-oauth";
  const hermesSkillsHubFacts = [
    ["Runtime", "Hermes", "harness"],
    ["Frontend", frontendRouteModel, frontendRouteProvider],
    ["Skill format", "SKILL.md", "procedures"],
    ["Source", "Live", skillSourceMode],
  ];
  const codeModSkillRows = [
    ["simplify-code", "Hermes", "Code cleanup and targeted refactors"],
    ["test-driven-development", "Hermes", "Test-first repair and regression coverage"],
    ["codex", "Hermes", "Codex-style coding delegation"],
    ["opencode", "Hermes", "OpenCode compatible coding sessions"],
    ["workspace-skill", "OpenClaw", "Workspace or ClawHub managed skill"],
  ];
  const redTeamEscalation =
    effectiveStudioState?.redTeamEscalation ||
    studioState?.redTeamEscalation ||
    skillStudioState?.redTeamEscalation ||
    {};
  const redTeamHistory = asList(redTeamEscalation.history).slice(-6);
  const skillLibraryEntries = (isRuleSets ? ruleSets : displayedSkills).map((item, index) => ({
    item,
    key: skillLibraryKey(item, index),
  }));
  const [selectedSkillKey, setSelectedSkillKey] = useState("");
  const [skillDrafts, setSkillDrafts] = useState(loadFluxioSkillDrafts);
  const [skillEditorStatus, setSkillEditorStatus] = useState("");
  const skillLibrarySignature = skillLibraryEntries.map(entry => entry.key).join("|");
  useEffect(() => {
    setSelectedSkillKey(current => {
      if (!skillLibraryEntries.length) return "";
      if (current && skillLibraryEntries.some(entry => entry.key === current)) return current;
      return skillLibraryEntries[0].key;
    });
  }, [skillLibrarySignature]);
  const selectedSkillEntry =
    skillLibraryEntries.find(entry => entry.key === selectedSkillKey) ||
    skillLibraryEntries[0] ||
    null;
  const selectedSkill = selectedSkillEntry?.item || null;
  const selectedSkillDraft = selectedSkillEntry
    ? {
        name: skillLibraryTitle(selectedSkill),
        category: String(selectedSkill?.category || selectedSkill?.sourceType || selectedSkill?.scope || "uncategorized"),
        status: String(selectedSkill?.status || selectedSkill?.promotionState || "live"),
        instructions: skillLibraryBody(selectedSkill),
        agentRequest: "",
        ...(skillDrafts[selectedSkillEntry.key] || {}),
        sourcePath: selectedSkill?.sourcePath || selectedSkill?.source?.path || skillDrafts[selectedSkillEntry.key]?.sourcePath || "",
        sourceKind: selectedSkill?.source?.kind || selectedSkill?.sourceKind || skillDrafts[selectedSkillEntry.key]?.sourceKind || "",
      }
    : {
        name: "",
        category: "",
        status: "",
        instructions: "",
        sourcePath: "",
        sourceKind: "",
        agentRequest: "",
      };
  const updateSelectedSkillDraft = (field, value) => {
    if (!selectedSkillEntry) return;
    setSkillEditorStatus("");
    setSkillDrafts(current => ({
      ...current,
      [selectedSkillEntry.key]: {
        ...selectedSkillDraft,
        ...current[selectedSkillEntry.key],
        [field]: value,
      },
    }));
  };
  const persistSelectedSkillDraft = action => {
    if (!selectedSkillEntry) return null;
    const savedDraft = {
      ...selectedSkillDraft,
      id: selectedSkillEntry.key,
      source: skillSourceMode,
      updatedAt: new Date().toISOString(),
    };
    const nextDrafts = {
      ...skillDrafts,
      [selectedSkillEntry.key]: savedDraft,
    };
    setSkillDrafts(nextDrafts);
    if (typeof window !== "undefined") {
      window.localStorage?.setItem(FLUXIO_SKILL_DRAFTS_KEY, JSON.stringify(nextDrafts));
    }
    setSkillEditorStatus(action === "send" ? "Sent to Agent with the current draft." : "Draft saved locally.");
    return savedDraft;
  };
  const saveSelectedSkillDraft = async () => {
    const savedDraft = persistSelectedSkillDraft("save");
    if (savedDraft) {
      fluxioAction(onRequestAction, "skills:save-draft", savedDraft);
      if (savedDraft.sourcePath && typeof callBackend === "function") {
        setSkillEditorStatus("Saving skill file...");
        try {
          const result = await callBackend(
            "save_codex_skill_command",
            {
              skillId: selectedSkillEntry.key,
              path: savedDraft.sourcePath,
              content: savedDraft.instructions,
            },
            { throwOnError: true },
          );
          setSkillEditorStatus(`Saved ${result?.fileName || "SKILL.md"} to the local skill folder.`);
        } catch (error) {
          setSkillEditorStatus(`Draft saved locally. Skill file save failed: ${String(error?.message || error)}`);
        }
      } else {
        setSkillEditorStatus("Draft saved locally. This skill does not expose a writable local SKILL.md path.");
      }
    }
  };
  const sendSelectedSkillToAgent = () => {
    const savedDraft = persistSelectedSkillDraft("send");
    if (savedDraft) {
      fluxioAction(onRequestAction, "skills:modify-with-agent", {
        skillId: selectedSkillEntry.key,
        draft: savedDraft,
        request: savedDraft.agentRequest || "Review and improve this skill.",
      });
    }
  };
  const useSelectedSkillInProject = () => {
    if (!selectedSkillEntry) return;
    const projectLabel = String(currentProjectLabel || "Current project").trim();
    fluxioAction(onRequestAction, "skills:use-in-project", {
      skillId: selectedSkillEntry.key,
      skillName: selectedSkillDraft.name,
      sourcePath: selectedSkillDraft.sourcePath,
      projectLabel,
      workspaceId: selectedWorkspaceId || "",
      workspacePath: workspaceTargetPath || "",
    });
    setSkillEditorStatus(`Prepared ${selectedSkillDraft.name || selectedSkillEntry.key} for ${projectLabel}.`);
  };
  return (
    <div
      className="fluxos-skills"
      data-skills-clarity-mode={normalizedSkillsClarityMode}
      data-skills-focus-contract="user-skill-editor-first"
    >
      <section className="fluxos-skills-list">
        <div className="fluxos-section-head">
          <span>{isRuleSets ? "Workflows" : "Project skills"}</span>
          <strong>{isRuleSets ? "Core policy and approval gates" : (currentProjectLabel || "Current project")}</strong>
          {showSkillDiagnostics && effectiveStudioState?.liveReady && !isRuleSets ? (
            <div className="fluxos-builder-clarity-switch" aria-label="Skills clarity mode" data-live-skills-clarity-switch="true">
              <button
                className={skillsFocusMode ? "active" : ""}
                onClick={() => setLiveSkillsClarityMode("focus")}
                type="button"
              >
                Focus
              </button>
              <button
                className={!skillsFocusMode ? "active" : ""}
                onClick={() => setLiveSkillsClarityMode("full")}
                type="button"
              >
                Full
              </button>
            </div>
          ) : null}
        </div>
        {!isRuleSets ? (
          <section
            className="fluxos-skill-library-workspace"
            aria-label="User skill library editor"
            data-active-skills-source-state={skillSourceState}
            data-skill-library-editor="true"
            data-user-skill-library="true"
            data-measured-skill-count={proofMeasuredSkillCount}
            data-repair-skill-count={repairCount}
            data-reinforce-skill-count={reinforceCount}
          >
            <div className="fluxos-skill-project-context" data-skill-project-context="true">
              <div>
                <span>Project</span>
                <strong>{currentProjectLabel || "Current project"}</strong>
                <small>{workspaceTargetPath || "Select a workspace folder to use this skill in a mission."}</small>
              </div>
              <button disabled={!selectedSkillEntry} onClick={useSelectedSkillInProject} type="button">
                <Play size={15} strokeWidth={1.9} />
                Use in Agent
              </button>
            </div>
            <div
              className="fluxos-skill-source-strip"
              aria-label="Active skill source"
              data-active-skills-source-strip="true"
              data-live-hermes-skill-source="true"
              data-live-skill-source-mode={skillSourceMode}
              data-live-skill-source-state={skillSourceState}
              data-live-skills-feedback="true"
              data-measured-skill-count={proofMeasuredSkillCount}
              data-repair-skill-count={repairCount}
              data-reinforce-skill-count={reinforceCount}
            >
              <span>Hermes Skills Hub</span>
              <strong>{skillSourceHeadline}</strong>
              <small>{skillSourceDetail}</small>
            </div>
            <div className="fluxos-skill-library-list" aria-label="Your skills">
              <div className="fluxos-skill-library-list-head">
                <span>Active skills</span>
                <strong>{`${skillLibraryEntries.length} visible`}</strong>
              </div>
              {skillLibraryEntries.length > 0 ? skillLibraryEntries.map(entry => {
                const item = entry.item;
                const active = entry.key === selectedSkillEntry?.key;
                return (
                  <button
                    className={cx("fluxos-skill-library-row", active && "active")}
                    data-active-skill-row="true"
                    data-connected-app-skill-draft={String(item?.sourceType || "").toLowerCase() === "connected_app" ? "true" : "false"}
                    data-live-skill-row={skillSourceState === "live-nas-registry" ? "true" : "false"}
                    data-skill-feedback-state={item?.feedbackSummary?.selectionPolicy?.state || item?.feedbackSummary?.trend || item?.status || "live"}
                    data-skill-gap={item?.feedbackSummary?.latestSystemLoss ?? ""}
                    data-skill-id={entry.key}
                    key={entry.key}
                    onClick={() => setSelectedSkillKey(entry.key)}
                    type="button"
                  >
                    <BookOpen size={16} strokeWidth={1.8} />
                    <span>
                      <strong>{skillLibraryTitle(item)}</strong>
                      <em>{item?.category || item?.sourceType || asList(item?.tags).slice(0, 2).join(" · ") || "skill"}</em>
                    </span>
                  </button>
                );
              }) : (
                <article className="fluxos-flow-empty">
                  <span>Active skills</span>
                  <strong>No skills loaded</strong>
                  <p>
                    {effectiveStudioState?.liveReady
                      ? "No installed SKILL.md rows were returned by the live registry."
                      : "Open the live control room to load installed project and Codex skills."}
                  </p>
                </article>
              )}
            </div>
            <div className="fluxos-skill-editor-panel" data-skill-editor="true">
              <div className="fluxos-skill-editor-title">
                <span>{selectedSkillDraft.status || "draft"}</span>
                <strong>{selectedSkillDraft.name || "Select a skill"}</strong>
              </div>
              <label>
                <span>Name</span>
                <input
                  aria-label="Skill name"
                  disabled={!selectedSkillEntry}
                  onChange={event => updateSelectedSkillDraft("name", event.target.value)}
                  value={selectedSkillDraft.name}
                />
              </label>
              <label>
                <span>Category</span>
                <input
                  aria-label="Skill category"
                  disabled={!selectedSkillEntry}
                  onChange={event => updateSelectedSkillDraft("category", event.target.value)}
                  value={selectedSkillDraft.category}
                />
              </label>
              <label className="wide">
                <span>Skill instructions</span>
                <textarea
                  aria-label="Skill instructions"
                  disabled={!selectedSkillEntry}
                  onChange={event => updateSelectedSkillDraft("instructions", event.target.value)}
                  value={selectedSkillDraft.instructions}
                />
              </label>
              <label className="wide">
                <span>Ask Agent to modify</span>
                <textarea
                  aria-label="Agent skill modification request"
                  disabled={!selectedSkillEntry}
                  onChange={event => updateSelectedSkillDraft("agentRequest", event.target.value)}
                  placeholder="Describe what should change in this skill."
                  value={selectedSkillDraft.agentRequest}
                />
              </label>
              <div className="fluxos-skill-editor-actions">
                <button disabled={!selectedSkillEntry} onClick={() => void saveSelectedSkillDraft()} type="button">Save skill</button>
                <button disabled={!selectedSkillEntry} onClick={useSelectedSkillInProject} type="button">Use in project</button>
                <button className="primary" disabled={!selectedSkillEntry} onClick={sendSelectedSkillToAgent} type="button">Send to Agent</button>
              </div>
              {skillEditorStatus ? <p className="fluxos-skill-editor-status">{skillEditorStatus}</p> : null}
            </div>
          </section>
        ) : null}
        {showSkillDiagnostics && effectiveStudioState?.liveReady && !isRuleSets && !skillsFocusMode ? (
          <section className="fluxos-skill-command-band" aria-label="Live skills command band" data-live-skills-command-band="true">
            <div>
              <span>Live skills</span>
              <strong>System-gap routing</strong>
              <p>
                {`${displayedSkills.length} visible rows from ${skillSourceMode}. ${repairCount} repair, ${reinforceCount} reinforce, ${heldSkillCount} held before reuse.`}
              </p>
            </div>
            <div className="fluxos-skill-command-metrics" aria-label="Live skill routing metrics">
              {[
                ["Measured", measuredSkillCount, "slices"],
                ["Repair", repairCount, "hold"],
                ["Reinforce", reinforceCount, "promote"],
                ["Held", heldSkillCount, "routing"],
              ].map(([label, value, detail]) => (
                <article key={label}>
                  <span>{label}</span>
                  <strong>{value}</strong>
                  <small>{detail}</small>
                </article>
              ))}
            </div>
            <div className="fluxos-skill-command-actions">
              <button onClick={() => fluxioAction(onRequestAction, "skills:review-system-loss")} type="button">Review gap</button>
              <button onClick={() => fluxioAction(onRequestAction, "skills:open-repair-queue")} type="button">Repair queue</button>
              <button disabled={repairProposals.length === 0} onClick={() => fluxioAction(onRequestAction, `skills:apply-repair:${repairProposals[0]?.skillId || repairProposals[0]?.proposalId || "next"}`)} type="button">Apply repair</button>
            </div>
          </section>
        ) : null}
        {showSkillDiagnostics && effectiveStudioState?.liveReady && !isRuleSets && !skillsFocusMode ? (
          <section
            className={cx("fluxos-skill-route-proof", m3RouteVerified && "verified")}
            aria-label="MiniMax M3 frontend skill route"
            data-live-skills-m3-route-proof="true"
            data-live-skills-m3-route-state={m3RouteVerified ? "verified" : "pending"}
          >
            <div>
              <span>Frontend executor</span>
              <strong>{m3RouteVerified ? "Hermes to MiniMax-M3 is verified" : "Hermes to MiniMax-M3 is pending proof"}</strong>
              <p>
                MiniMax-M3 is used for frontend/design execution only through Hermes routing. Codex stays the planner/verifier lane.
              </p>
            </div>
            <div className="fluxos-skill-route-proof-grid">
              <article>
                <span>Harness</span>
                <strong>Hermes</strong>
                <small>default runtime</small>
              </article>
              <article>
                <span>Model</span>
                <strong>{frontendRouteModel}</strong>
                <small>{frontendRouteProvider}</small>
              </article>
              <article>
                <span>Reference</span>
                <strong>MiniMax M3</strong>
                <small>coding and agentic model</small>
              </article>
            </div>
          </section>
        ) : null}
        {showSkillDiagnostics && effectiveStudioState?.liveReady && !isRuleSets && !skillsFocusMode ? (
          <section
            className="fluxos-hermes-skill-source"
            aria-label="Hermes live skill source"
            data-live-hermes-skill-source="true"
            data-live-skill-source-mode={skillSourceMode}
          >
            <div>
              <span>Hermes Skills Hub</span>
              <strong>{skillSourceMode}</strong>
              <p>
                Hermes skills are runtime-loadable procedures. Fluxio shows live NAS registry rows first,
                then mission-slice feedback rows; it does not fill this page with static sample skills.
                External references are used as routing guidance, not as fake live rows.
              </p>
            </div>
            <div className="fluxos-hermes-skill-source-grid" aria-label="Hermes skill registry facts">
              {hermesSkillsHubFacts.map(([label, value, detail]) => (
                <article key={`hermes-skill-source-${label}`}>
                  <span>{label}</span>
                  <strong>{value}</strong>
                  <small>{detail}</small>
                </article>
              ))}
            </div>
          </section>
        ) : null}
        {showSkillDiagnostics && effectiveStudioState?.liveReady && !isRuleSets && !skillsFocusMode ? (
          <section
            className="fluxos-code-mod-skill-lane"
            aria-label="Code mod skill lane"
            data-code-mod-skill-lane="true"
          >
            <div>
              <span>Code mod lane</span>
              <strong>Hermes uses coding skills by default</strong>
              <p>
                Code-mod missions should record the selected skill in mission proof. OpenClaw skills stay available when the operator explicitly picks an OpenClaw workspace skill.
              </p>
            </div>
            <div className="fluxos-code-mod-skill-grid">
              {codeModSkillRows.map(([skillId, runtime, detail]) => (
                <article key={`code-mod-skill-${skillId}`}>
                  <span>{runtime}</span>
                  <strong>{skillId}</strong>
                  <small>{detail}</small>
                </article>
              ))}
            </div>
            <div className="fluxos-skill-command-actions">
              <button onClick={() => fluxioAction(onRequestAction, "skills:use-code-mod:hermes:simplify-code")} type="button">Use Hermes code mod</button>
              <button onClick={() => fluxioAction(onRequestAction, "skills:restore-hermes-code-mod")} type="button">Restore Hermes skills</button>
              <button onClick={() => fluxioAction(onRequestAction, "skills:update-openclaw")} type="button">Update OpenClaw skills</button>
            </div>
          </section>
        ) : null}
        {showSkillDiagnostics && effectiveStudioState?.liveReady && !isRuleSets && !skillsFocusMode ? (
          <div
            className="fluxos-live-skill-summary"
            aria-label="Live skill catalog source"
            data-live-skills-feedback="true"
            data-measured-skill-count={measuredSkillCount}
            data-repair-skill-count={repairCount}
            data-reinforce-skill-count={reinforceCount}
          >
            <span>{effectiveStudioState.liveSource || skillSourceMode || "control-room skill catalog"}</span>
            <strong>{`${effectiveStudioState?.totals?.totalSkills || displayedSkills.length} real skill rows`}</strong>
            <em>{`${measuredSkillCount} measured · ${repairCount} repair · ${reinforceCount} reinforce`}</em>
          </div>
        ) : null}
        {isRuleSets && ruleSets.length > 0 ? ruleSets.map(item => (
          <button
            className="fluxos-skill-card"
            data-live-rule-row={effectiveStudioState?.liveReady ? "true" : "false"}
            key={item.id || item.name}
            onClick={() => fluxioAction(onRequestAction, `skill:open:${item.id || item.name}`)}
            type="button"
          >
            <Shield size={20} strokeWidth={1.7} />
            <div>
              <strong>{item.name || item.label || "Workflow"}</strong>
              <p>{item.summary || item.description || "Live workflow returned by the NAS snapshot."}</p>
            </div>
            <span>{item.status || "live"}</span>
            <em>{item.scope || item.badge || "rules"}</em>
          </button>
        )) : isRuleSets ? (
          <article className="fluxos-flow-empty">
            <span>Live data only</span>
            <strong>No live workflows returned</strong>
            <p>The current NAS snapshot did not include rule rows for this surface.</p>
          </article>
        ) : null}
      </section>
      <section className={cx("fluxos-editor", !isRuleSets && "is-diagnostics-hidden")} data-live-skills-secondary-panel="true">
        <div className="fluxos-section-head">
          <span>{isRuleSets ? "Workflow editor" : "Mission-slice feedback loop"}</span>
          <strong>{isRuleSets ? ruleSets[0]?.name || "Frontend merge policy" : "System gap routing"}</strong>
        </div>
        {!isRuleSets ? (
          <div
            className="fluxos-loss-routing"
            aria-label="System gap routing"
            data-live-skills-feedback="true"
            data-measured-skill-count={measuredSkillCount}
            data-repair-skill-count={repairCount}
            data-reinforce-skill-count={reinforceCount}
          >
            <div className="fluxos-loss-routing-head">
              <span>{routing.enabled ? "Active" : "Collecting evidence"}</span>
              <strong>
                {`${measuredSkillCount} measured · ${repairCount} repair · ${reinforceCount} reinforce`}
              </strong>
              <p>
                {`Prefer slices at or below ${routing.preferThreshold ?? 0.15} gap. Deprioritize skills at or above ${routing.deprioritizeThreshold ?? 0.55} gap until repair evidence is clean.`}
              </p>
            </div>
            <div className="fluxos-loss-chip-row">
              <span>{`${asList(routing.preferredSkillIds).length} preferred`}</span>
              <span>{`${asList(routing.activeRepairSkillIds).length} held for repair`}</span>
              <span>{`${routing.minimumPromotionSlices ?? 3} clean slices`}</span>
            </div>
            <div className="fluxos-loss-events">
              {latestFeedback.length > 0 ? latestFeedback.map(item => (
                <article key={item.feedbackId || `${item.skillId}-${item.createdAt}`}>
                  <span>{item.nextAction || "review"}</span>
                  <strong>{item.label || item.skillId || "Skill"}</strong>
                  <p>{`gap ${item.systemLoss ?? "n/a"} · improvement ${item.improvementScore ?? "n/a"}`}</p>
                </article>
              )) : (
                <article>
                  <span>Awaiting first slice</span>
                  <strong>No system-gap feedback yet</strong>
                  <p>Run a mission slice to score the selected skills against execution and verification evidence.</p>
                </article>
              )}
            </div>
            <div className="fluxos-red-team-trend" aria-label="Red-team escalation trend">
              <div>
                <span>Red-team escalation trend</span>
                <strong>{`${redTeamEscalation.latestResistanceScore || 0} resistance · ${redTeamEscalation.latestDifficultyLevel || 0} -> ${redTeamEscalation.nextDifficultyLevel || 0} difficulty`}</strong>
                {redTeamEscalation.nextPressureIndex ? (
                  <em>{`Pressure ${redTeamEscalation.currentPressureIndex || 0} -> ${redTeamEscalation.nextPressureIndex}`}</em>
                ) : null}
                <p>{redTeamEscalation.nextAction || "Run a defensive red-team benchmark to start the escalation trend."}</p>
              </div>
              <div className="fluxos-red-team-bars" aria-label="Recent red-team difficulty history">
                {redTeamHistory.length > 0 ? redTeamHistory.map((item, index) => {
                  const level = Math.max(0, item.nextDifficultyLevel || item.difficultyLevel || 0);
                  const pressure = Math.max(0, item.nextPressureIndex || item.currentPressureIndex || 0);
                  const height = Math.max(18, Math.min(66, 18 + level * 8 + Math.min(18, Math.floor(pressure / 8))));
                  return (
                    <span
                      className={item.shouldEscalate ? "escalate" : ""}
                      key={item.id || `${item.preset}-${index}`}
                      style={{ "--bar-height": `${height}px` }}
                    >
                      {item.nextDifficultyLabel || item.nextDifficultyLevel || item.difficultyLevel || 0}
                    </span>
                  );
                }) : (
                  <em>No run history</em>
                )}
              </div>
              {redTeamEscalation?.nextBenchmarkPlan?.commandShell ? (
                <div className="red-team-next-benchmark" aria-label="Next red-team benchmark command">
                  <div>
                    <span>Next aggregate benchmark</span>
                    <strong>
                      {`${redTeamEscalation.nextBenchmarkPlan.attemptBudget || redTeamEscalation.nextAttemptBudget || 0} attempts · target ${redTeamEscalation.nextBenchmarkPlan.targetResistanceScore || 0}+`}
                    </strong>
                    <p>{asList(redTeamEscalation.nextBenchmarkPlan.tactics).join(" · ") || "No tactic families recorded."}</p>
                  </div>
                  <code>{redTeamEscalation.nextBenchmarkPlan.commandShell}</code>
                </div>
              ) : null}
            </div>
          </div>
        ) : null}
        <div className="fluxos-code-window">
          <pre>{`name: Core policy
policy: frontend-polish
autonomy: workspace_safe
required:
  - inspect_reference_images
  - no_unwired_buttons
  - browser_visual_check
  - npm_run_frontend_build
Approval:
  merge: required
  destructive_actions: always_ask`}</pre>
        </div>
        <div className="fluxos-permission-grid">
          {["Files", "Terminal", "Browser", "Network"].map(item => (
            <button key={item} onClick={() => fluxioAction(onRequestAction, `skill:permission:${item}`)} type="button">
              <Shield size={16} strokeWidth={1.8} />
              <span>{item}</span>
              <strong>Allowed</strong>
            </button>
              ))}
            </div>
            <div className="fluxos-loss-events">
              {repairProposals.length > 0 ? repairProposals.map(item => (
                <article key={item.proposalId || item.skillId || item.label}>
                  <span>Repair proposal</span>
                  <strong>{item.label || item.skillId || "Skill repair"}</strong>
                  <p>{item.validationGate || item.nextAction || "Validate the repair before reuse."}</p>
                </article>
              )) : (
                <article>
                  <span>Repair queue</span>
                  <strong>No live repair proposal returned</strong>
                  <p>High-gap skills will appear here when mission-slice feedback produces a repair action.</p>
                </article>
              )}
            </div>
      </section>
    </div>
  );
}

const FLUXIO_REAL_IMAGE_SESSIONS_KEY = "fluxio.images.real_sessions";

function loadFluxioRealImageSessions() {
  if (typeof window === "undefined") return [];
  try {
    const parsed = JSON.parse(window.localStorage.getItem(FLUXIO_REAL_IMAGE_SESSIONS_KEY) || "[]");
    return Array.isArray(parsed) ? parsed.filter(item => item?.requestId && item?.previewUrl).slice(0, 12) : [];
  } catch {
    return [];
  }
}

function FluxioImagesSurface({ callBackend, onRequestAction }) {
  const [prompt, setPrompt] = useState("Create a calm Fluxio agent command center with live preview, evidence rail, and approval state.");
  const [sessions, setSessions] = useState(loadFluxioRealImageSessions);
  const [status, setStatus] = useState({ state: "idle", message: "" });
  const [providerDiagnostics, setProviderDiagnostics] = useState([]);
  useEffect(() => {
    if (typeof window === "undefined") return;
    window.localStorage.setItem(FLUXIO_REAL_IMAGE_SESSIONS_KEY, JSON.stringify(sessions.slice(0, 12)));
  }, [sessions]);
  const imageDiagnosticRows = value => {
    const result = value && typeof value === "object" ? value : {};
    const details = result.details && typeof result.details === "object" ? result.details : {};
    const expected = details.expected && typeof details.expected === "object" ? details.expected : {};
    const reported = details.reported && typeof details.reported === "object" ? details.reported : {};
    const authStatus = details.authStatus && typeof details.authStatus === "object" ? details.authStatus : {};
    return [
      ["Provider", result.provider || result.providerId || "codex-gpt-image2"],
      ["Model", result.model || "gpt-image-2"],
      ["Route", result.route || "codex_subscription"],
      ["Reason", result.blockedReason || result.status || ""],
      ["Expected", [expected.provider, expected.model].filter(Boolean).join(" / ")],
      ["Reported", [reported.provider, reported.model].filter(Boolean).join(" / ")],
      ["Auth", authStatus.source ? `${authStatus.source}${authStatus.authenticated ? " authenticated" : " not authenticated"}` : ""],
    ].filter(([, rowValue]) => String(rowValue || "").trim());
  };

  const generateImage = async () => {
    const text = prompt.trim();
    if (!text) {
      setStatus({ state: "blocked", message: "Write an image prompt first." });
      return;
    }
    if (typeof callBackend !== "function") {
      setStatus({ state: "blocked", message: "Live backend bridge is unavailable." });
      return;
    }
    const requestId = `imgreq-ui-${Date.now().toString(36)}`;
    setStatus({ state: "running", message: "Generating through Codex GPT-Image..." });
    setProviderDiagnostics([]);
    try {
      const result = await callBackend("image_playground_operation_command", {
        requestId,
        operation: "generate",
        providerId: "codex_subscription_gpt_image2",
        size: "1024x1024",
        canvas: { width: 1024, height: 1024 },
        prompt: { text },
        skillInvocation: {
          skillId: "imagegen",
          mode: "installed-skill",
          requireReceipt: true,
        },
      });
      if (!result?.previewUrl || result?.providerStatus !== "available") {
        setProviderDiagnostics(imageDiagnosticRows(result));
        throw new Error(result?.message || "Image provider did not return a generated artifact.");
      }
      const skillInvocation = result?.receipt?.skillInvocation;
      if (skillInvocation?.status !== "executed" || skillInvocation?.skillId !== "imagegen") {
        throw new Error("Image provider returned an artifact without the required installed imagegen skill receipt.");
      }
      const session = {
        requestId: result.requestId || requestId,
        prompt: text,
        previewUrl: result.previewUrl,
        manifestUrl: result.manifestUrl || "",
        manifestPath: result.manifestPath || "",
        outputArtifactPath: result.outputArtifactPath || result.imagePath || "",
        provider: result.provider || "openai-codex",
        model: result.model || "gpt-image-2",
        createdAt: new Date().toISOString(),
        receipt: result.receipt || {},
        skillInvocation,
      };
      setSessions(current => [session, ...current.filter(item => item.requestId !== session.requestId)].slice(0, 12));
      setStatus({ state: "ready", message: "Minted real imagegen skill session with artifact proof." });
      setProviderDiagnostics([]);
    } catch (error) {
      setStatus({ state: "blocked", message: String(error?.message || error || "Image generation failed.") });
    }
  };

  return (
    <div className="fluxos-images">
      <section className="fluxos-image-prompt">
        <div className="fluxos-section-head">
          <span>Image studio</span>
          <strong>Codex GPT-Image sessions</strong>
        </div>
        <textarea aria-label="Image prompt" onChange={event => setPrompt(event.target.value)} value={prompt} />
        <div className="fluxos-review-actions">
          <button onClick={() => fluxioAction(onRequestAction, "images:add-reference")} type="button">Add reference</button>
          <button className="primary" disabled={status.state === "running"} onClick={() => void generateImage()} type="button">
            {status.state === "running" ? "Generating..." : "Generate"}
          </button>
        </div>
        {status.message ? <p className={`fluxos-image-status state-${status.state}`}>{status.message}</p> : null}
        {providerDiagnostics.length ? (
          <dl className="image-provider-diagnostics">
            {providerDiagnostics.map(([label, value]) => (
              <div key={`image-diagnostic-${label}`}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
        ) : null}
        <div className="fluxos-reference-strip">
          <span>Provider openai-codex</span>
          <span>Model gpt-image-2</span>
          <span>Skill imagegen</span>
          <span>{sessions.length} minted session{sessions.length === 1 ? "" : "s"}</span>
        </div>
      </section>
      <section className="fluxos-image-library-head" aria-label="My images gallery">
        <div className="fluxos-section-head">
          <span>Gallery</span>
          <strong>My images</strong>
        </div>
      </section>
      <section className="fluxos-variant-grid">
        {sessions.length ? sessions.map((session, index) => (
          <button className="fluxos-variant-card minted" key={session.requestId} onClick={() => fluxioAction(onRequestAction, `images:variant:${session.requestId}`)} type="button">
            <img alt={`Generated Fluxio session ${index + 1}`} src={resolveReferenceArtifactUrl(session.previewUrl)} />
            <strong>{session.prompt.slice(0, 42) || "Generated image"}</strong>
            <span>{session.provider} · {session.model}</span>
            <em>{new Date(session.createdAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</em>
            <small>Edit/annotate</small>
          </button>
        )) : (
          <article className="fluxos-empty-minted-session">
            <strong>No minted image sessions yet</strong>
            <p>Generate through the Codex GPT-Image lane to create a real artifact-backed session.</p>
            <button disabled type="button">Edit/annotate</button>
          </article>
        )}
      </section>
      <section className="fluxos-image-inspector">
        <div className="fluxos-section-head">
          <span>Inspector</span>
          <strong>{sessions[0]?.requestId || "Awaiting artifact"}</strong>
        </div>
        <p>
          {sessions[0]
            ? `${sessions[0].skillInvocation?.skillId || "imagegen"} via ${sessions[0].provider} / ${sessions[0].model} wrote ${sessions[0].outputArtifactPath || "a served artifact"}.`
            : "Generated sessions keep prompt, provider proof, manifest, preview URL, and export target together."}
        </p>
        <button onClick={() => fluxioAction(onRequestAction, "images:send-to-builder")} type="button">Attach to review bundle</button>
        <button disabled={!sessions[0]?.previewUrl} onClick={() => callBackend?.("image.export", { prompt, session: sessions[0] })} type="button">Export asset</button>
      </section>
    </div>
  );
}

function FluxioWorkbenchSurface({ liveDataStatus, messages = [], onRequestAction, onSetSurface, timelineMoments = [], workbenchState }) {
  const isLiveBackend = liveDataStatus?.previewMode === "live";
  const [workbenchClarityMode, setWorkbenchClarityMode] = useState(() => {
    if (typeof window === "undefined") return "focus";
    return window.localStorage?.getItem("fluxio.workbench.clarityMode") || "focus";
  });
  const normalizedWorkbenchClarityMode = workbenchClarityMode === "full" ? "full" : "focus";
  const workbenchFocusMode = isLiveBackend && normalizedWorkbenchClarityMode === "focus";
  const setLiveWorkbenchClarityMode = mode => {
    const nextMode = mode === "full" ? "full" : "focus";
    setWorkbenchClarityMode(nextMode);
    if (typeof window !== "undefined") {
      window.localStorage?.setItem("fluxio.workbench.clarityMode", nextMode);
    }
  };
  const runtimeOps = asList(workbenchState?.runtimeOps).slice(0, 8);
  const artifacts = asList(workbenchState?.artifacts).slice(0, 8);
  const artifactGate = workbenchState?.artifactGate && typeof workbenchState.artifactGate === "object"
    ? workbenchState.artifactGate
    : {};
  const artifactGatePassed = Boolean(artifactGate.passed);
  const artifactGateStatus = artifactGate.status || (artifactGatePassed ? "passed" : "missing_required_output");
  const notificationEvents = asList(workbenchState?.notificationEvents).filter(item => Number(item?.count || 0) > 0).slice(0, 6);
  const progressValue = clampPercent(workbenchState?.progress?.value);
  const liveThreadRows = visibleAgentMessages(compactAgentMessages(messages), 12, 6, { requireRuntimeReports: isLiveBackend });
  const [selectedWorkbenchMessageId, setSelectedWorkbenchMessageId] = useState("");
  const manualWorkbenchMessageSelectionRef = useRef(false);
  const liveThreadRowEntries = useMemo(
    () => liveThreadRows.map((item, index) => ({
      item,
      key: stableAgentMessageKey(item, `workbench-thread-${index}`),
    })),
    [liveThreadRows],
  );
  const activeMissionIdForWorkbenchMessages = String(workbenchState?.missionId || "").trim();
  const scopedLiveThreadRowEntries = useMemo(
    () => {
      if (!isLiveBackend || !activeMissionIdForWorkbenchMessages) {
        return liveThreadRowEntries;
      }
      return liveThreadRowEntries.filter(entry => {
        const entryMissionId = String(entry?.item?.missionId || entry?.item?.mission_id || "").trim();
        return entryMissionId === activeMissionIdForWorkbenchMessages;
      });
    },
    [activeMissionIdForWorkbenchMessages, isLiveBackend, liveThreadRowEntries],
  );
  const scopedLiveThreadRows = scopedLiveThreadRowEntries.map(entry => entry.item);
  const liveThreadRowKeySignature = scopedLiveThreadRowEntries.map(entry => entry.key).join("|");
  const workbenchSelectionScope = [
    liveDataStatus?.previewMode || "preview",
    workbenchState?.missionId || "",
    workbenchState?.missionTitle || "",
    isLiveBackend ? liveThreadRowKeySignature : "",
  ].join(":");
  const workbenchSelectionScopeRef = useRef("");
  useEffect(() => {
    setSelectedWorkbenchMessageId(current => {
      const scopeChanged = workbenchSelectionScopeRef.current !== workbenchSelectionScope;
      workbenchSelectionScopeRef.current = workbenchSelectionScope;
      if (scopeChanged) {
        manualWorkbenchMessageSelectionRef.current = false;
      }
      const currentEntry = current ? liveThreadRowEntries.find(entry => entry.key === current) : null;
      const currentEntryMissionId = String(
        currentEntry?.item?.missionId ||
          currentEntry?.item?.mission_id ||
          "",
      ).trim();
      const scopedMissionId = String(workbenchState?.missionId || "").trim();
      if (
        current &&
        currentEntry &&
        manualWorkbenchMessageSelectionRef.current &&
        (!isLiveBackend || !scopedMissionId || !currentEntryMissionId || currentEntryMissionId === scopedMissionId)
      ) {
        return current;
      }
      const runtimeReport = scopedLiveThreadRows.find(isRuntimeOutputAgentMessage);
      const meaningful = runtimeReport || scopedLiveThreadRows.find(isMeaningfulDefaultAgentMessage) || scopedLiveThreadRows[0] || null;
      if (!meaningful) return "";
      const meaningfulEntry = scopedLiveThreadRowEntries.find(entry => entry.item === meaningful);
      return meaningfulEntry?.key || "";
    });
  }, [isLiveBackend, liveThreadRowEntries, scopedLiveThreadRowEntries, scopedLiveThreadRows, workbenchSelectionScope, liveThreadRowKeySignature, workbenchState?.missionId]);
  const selectedWorkbenchMessage =
    scopedLiveThreadRowEntries.find(entry => entry.key === selectedWorkbenchMessageId)?.item ||
    null;
  const selectedWorkbenchBody = selectedWorkbenchMessage ? agentMessageDisplayDetail(selectedWorkbenchMessage) : "";
  const messagePreviewCandidates = previewUrlCandidatesForMessage(selectedWorkbenchMessage);
  const previewUrlCandidates = selectedWorkbenchMessage
    ? messagePreviewCandidates
    : [
        workbenchState?.previewUrl,
        workbenchState?.liveReview?.previewUrl,
        workbenchState?.previewActionUrl,
        workbenchState?.liveReview?.previewActionUrl,
      ];
  const previewActionUrl = previewUrlCandidates.find(isUsablePreviewUrl) || "";
  const previewFrameUrl = selectedWorkbenchMessage ? "" : previewUrlCandidates.find(isWorkbenchPreviewFrameUrl) || "";
  const previewFrameBlocked = Boolean(previewActionUrl && !previewFrameUrl && !selectedWorkbenchMessage);
  const livePreviewState = selectedWorkbenchMessage
    ? "selected-message"
    : previewFrameUrl
      ? "mission-frame"
      : previewFrameBlocked
        ? "frame-blocked"
        : "empty";
  const livePreviewStateLabel = selectedWorkbenchMessage
    ? "Selected message"
    : previewFrameUrl
      ? "Served mission frame"
      : previewFrameBlocked
        ? "Open in browser"
        : "No served preview";
  const selectedWorkbenchTitle = selectedWorkbenchMessage
    ? agentMessageDisplayTitle(selectedWorkbenchMessage)
    : workbenchState?.missionTitle || "No message selected";
  const liveTimelineRows = asList(timelineMoments)
    .filter(item => !isLowSignalAgentMessage(item))
    .slice(-8);
  const operationRows = runtimeOps.length > 0
    ? runtimeOps
    : liveTimelineRows.length > 0
      ? liveTimelineRows.map(item => ({
          id: item.id || `${item.kind || item.title}-${item.timestamp || item.time || ""}`,
          label: item.title || item.kind || "Live runtime event",
          detail: item.detail || item.message || item.status || "Live event returned by the NAS mission thread.",
          status: item.tone || item.kind || "live",
          timestamp: item.timestamp || item.createdAt || item.time || "",
        }))
      : scopedLiveThreadRows
        .filter(item => item.processMessage || item.emphasis || item.technicalDetail)
        .map(item => ({
          id: item.id,
          label: item.title || item.label || "Live mission message",
          detail: item.detail || item.technicalDetail || item.meta || "Message returned by the live mission detail endpoint.",
          status: item.tone || item.label || "live",
          timestamp: item.createdAt || item.timestamp || "",
        }));
  const workbenchProofMetrics = [
    ["Messages", scopedLiveThreadRows.length, selectedWorkbenchMessage ? "runtime reports" : "waiting for thread"],
    ["Artifacts", artifacts.length, artifacts.length ? "returned by NAS" : "none returned"],
    ["Gate", artifactGatePassed ? "Pass" : "Block", titleizeToken(artifactGateStatus)],
    ["Operations", operationRows.length, operationRows.length ? "live timeline" : "none returned"],
    ["Signals", notificationEvents.reduce((total, item) => total + Number(item?.count || 0), 0), "notifications"],
  ];
  const runtimeOutputReceiptRows = scopedLiveThreadRows.filter(isRuntimeOutputAgentMessage);
  const workbenchExecutionReceipts = [
    ...artifacts.map((item, index) => ({
      id: item.id || item.path || `artifact-receipt-${index}`,
      kind: "artifact",
      title: item.title || item.path || "Mission artifact",
      detail: item.detail || item.path || item.url || "Artifact row returned by the selected live mission.",
      status: item.status || "reported",
      action: item.url || item.previewUrl || item.path || "",
    })),
    ...runtimeOutputReceiptRows.slice(-3).map((item, index) => ({
      id: item.id || `runtime-output-receipt-${index}`,
      kind: "runtime output",
      title: agentMessageDisplayTitle(item),
      detail: runtimeOutputText(item) || agentMessageDisplayDetail(item) || "Runtime output row returned by the mission thread.",
      status: item.tone || "reported",
      action: "",
    })),
    selectedWorkbenchMessage && runtimeOutputReceiptRows.length === 0 ? {
      id: selectedWorkbenchMessage.id || selectedWorkbenchMessageId || "selected-message-proof",
      kind: "selected proof",
      title: agentMessageDisplayTitle(selectedWorkbenchMessage),
      detail: agentMessageDisplayDetail(selectedWorkbenchMessage) || "Selected message is the only live proof currently available.",
      status: "message-only",
      action: "",
    } : null,
    artifactGate && artifactGate.passed === false ? {
      id: `${workbenchState?.missionId || "mission"}:hard-artifact-gate`,
      kind: "hard gate",
      title: "Completion blocked until artifact proof exists",
      detail: artifactGate.failure || artifactGate.nextAction || "Mission needs a runtime-output body or served artifact before completion is trusted.",
      status: artifactGateStatus,
      action: "",
    } : null,
  ].filter(Boolean).slice(0, 5);
  const workbenchExecutionState = artifacts.length > 0 || previewActionUrl
    ? "ready"
    : runtimeOutputReceiptRows.length > 0
      ? "review"
      : scopedLiveThreadRows.length > 0
        ? "blocked"
        : liveDataStatus?.loading
          ? "loading"
          : "missing";
  const workbenchExecutionNextAction = workbenchExecutionState === "ready"
    ? "Open the served artifact or run a screenshot/proof capture against the live mission output."
    : workbenchExecutionState === "review"
      ? "Review runtime-output receipts, then capture proof or promote the artifact to a served preview."
      : workbenchExecutionState === "blocked"
        ? "This mission has live thread rows but no artifact/runtime-output body. Relaunch or resume with a hard artifact gate."
        : workbenchExecutionState === "loading"
          ? "Waiting for the NAS mission detail endpoint."
          : "No live artifact execution evidence returned for the selected mission.";
  const noPreviewLabel = liveDataStatus?.loading
    ? "Connecting to live preview evidence"
    : artifacts.length > 0
      ? "Artifact preview is file-based"
      : "No NAS preview evidence loaded";
  const noPreviewCopy = liveDataStatus?.loading
    ? "The NAS summary is still arriving. The preview area stays honest until the backend returns an artifact or served URL."
    : artifacts.length > 0
      ? "The selected mission has output artifacts, but no served iframe URL. Open the artifact rows below for review."
      : "No placeholder preview is drawn. The selected mission thread, progress, and runtime events are the current evidence.";
  return (
    <div
      className="fluxos-workbench"
      data-workbench-clarity-mode={normalizedWorkbenchClarityMode}
      data-workbench-focus-contract="proof-execution-first"
    >
      <section className={cx("fluxos-rail-panel fluxos-workbench-live-state", workbenchFocusMode && "is-focus-secondary")}>
        <div className="fluxos-section-head">
          <span>Live state</span>
          <strong>{titleizeToken(workbenchState?.missionStatus || workbenchState?.status || (liveDataStatus?.loading ? "Loading" : "Ready"))}</strong>
          {isLiveBackend ? (
            <div className="fluxos-builder-clarity-switch" aria-label="Workbench clarity mode" data-live-workbench-clarity-switch="true">
              <button
                className={workbenchFocusMode ? "active" : ""}
                onClick={() => setLiveWorkbenchClarityMode("focus")}
                type="button"
              >
                Focus
              </button>
              <button
                className={!workbenchFocusMode ? "active" : ""}
                onClick={() => setLiveWorkbenchClarityMode("full")}
                type="button"
              >
                Full
              </button>
            </div>
          ) : null}
        </div>
        {workbenchState?.missionTitle ? <strong className="fluxos-workbench-mission-title">{workbenchState.missionTitle}</strong> : null}
        {progressValue == null ? null : (
          <div className="fluxos-workbench-progress" aria-label={`Live mission progress ${progressValue}%`}>
            <span>{workbenchState?.progress?.label || "Progress"}</span>
            <i style={{ "--progress": `${progressValue}%` }} />
            <em>{`${progressValue}%`}</em>
          </div>
        )}
        <p>{workbenchState?.progress?.nextAction || "Preview, screenshots, selectors, and replay markers stay attached to the current run."}</p>
        {notificationEvents.length > 0 ? (
          <div className="fluxos-workbench-events">
            {notificationEvents.map(item => (
              <button key={item.id || item.kind} onClick={() => fluxioAction(onRequestAction, `workbench:event:${item.kind}`)} type="button">
                <span>{item.count}</span>
                <strong>{item.label}</strong>
                <small>{item.detail}</small>
              </button>
            ))}
          </div>
        ) : null}
        {isLiveBackend ? (
          <div className="fluxos-workbench-thread" aria-label="Selected mission live thread">
            <span>Mission thread</span>
            {scopedLiveThreadRowEntries.length > 0 ? scopedLiveThreadRowEntries.map(({ item, key: messageKey }) => {
              const selected = selectedWorkbenchMessageId === messageKey;
              return (
              <article
                aria-pressed={selected}
                className={selected ? "selected" : ""}
                data-agent-message-key={messageKey}
                key={messageKey}
                onClick={() => {
                  const entryMissionId = String(item?.missionId || item?.mission_id || "").trim();
                  const scopedMissionId = activeMissionIdForWorkbenchMessages;
                  if (isLiveBackend && scopedMissionId && entryMissionId !== scopedMissionId) {
                    return;
                  }
                  manualWorkbenchMessageSelectionRef.current = true;
                  setSelectedWorkbenchMessageId(messageKey);
                }}
                onKeyDown={event => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    const entryMissionId = String(item?.missionId || item?.mission_id || "").trim();
                    const scopedMissionId = activeMissionIdForWorkbenchMessages;
                    if (isLiveBackend && scopedMissionId && entryMissionId !== scopedMissionId) {
                      return;
                    }
                    manualWorkbenchMessageSelectionRef.current = true;
                    setSelectedWorkbenchMessageId(messageKey);
                  }
                }}
                role="button"
                tabIndex={0}
              >
                <strong>{agentMessageDisplayTitle(item)}</strong>
                <p>{agentMessageDisplayDetail(item) || item.meta || "Live mission message returned by the NAS detail endpoint."}</p>
              </article>
            );
            }) : (
              <article>
                <strong>{liveDataStatus?.loading ? "Loading live thread messages" : "No live thread messages loaded"}</strong>
                <p>The workbench is waiting for the mission detail endpoint. No fallback messages are rendered.</p>
              </article>
            )}
          </div>
        ) : null}
      </section>
      <section className="fluxos-browser-pane">
        {isLiveBackend ? (
          <section
            aria-label="Live Workbench artifact execution"
            className={cx(`fluxos-workbench-execution state-${workbenchExecutionState}`, workbenchFocusMode && "is-focus-compact")}
            data-hard-artifact-gate={artifactGateStatus}
            data-live-workbench-execution="true"
            data-live-workbench-execution-state={workbenchExecutionState}
          >
            <div className="fluxos-workbench-execution-copy">
              <span>Artifact execution</span>
              <strong>{titleizeToken(workbenchExecutionState)}</strong>
              <p>{workbenchExecutionNextAction}</p>
            </div>
            <div className="fluxos-workbench-execution-receipts" data-live-workbench-execution-receipts="true">
              {workbenchExecutionReceipts.length > 0 ? workbenchExecutionReceipts.map(item => (
                <button
                  key={item.id}
                  onClick={() => {
                    if (item.action && isUsablePreviewUrl(item.action)) {
                      window.open(item.action, "_blank", "noopener,noreferrer");
                      return;
                    }
                    fluxioAction(onRequestAction, "workbench:open-execution-receipt", {
                      missionId: workbenchState?.missionId,
                      receiptId: item.id,
                      kind: item.kind,
                    });
                  }}
                  type="button"
                >
                  <span>{titleizeToken(item.kind)}</span>
                  <strong>{item.title}</strong>
                  <p>{item.detail}</p>
                  <em>{titleizeToken(item.status)}</em>
                </button>
              )) : (
                <article data-live-workbench-execution-missing="true">
                  <span>Live data only</span>
                  <strong>No execution receipt returned</strong>
                  <p>The Workbench will not invent an artifact. Open Agent or resume the mission with a hard served-artifact gate.</p>
                </article>
              )}
            </div>
            <div className="fluxos-workbench-execution-actions">
              <button disabled={!previewActionUrl} onClick={() => previewActionUrl && window.open(previewActionUrl, "_blank", "noopener,noreferrer")} type="button">Open artifact</button>
              <button onClick={() => fluxioAction(onRequestAction, "workbench:run-artifact-check", { missionId: workbenchState?.missionId })} type="button">Run artifact check</button>
              <button onClick={() => onSetSurface?.("agent")} type="button">Open Agent</button>
            </div>
          </section>
        ) : null}
        {isLiveBackend ? (
          <section
            aria-label="Live Workbench proof controls"
            className={cx("fluxos-workbench-proof-band", workbenchFocusMode && "is-focus-compact")}
            data-live-workbench-proof-band="true"
          >
            <div className="fluxos-workbench-proof-copy">
              <span>Live Workbench proof</span>
              <strong>{selectedWorkbenchTitle}</strong>
              <p>{livePreviewStateLabel}. This band is built from the current NAS mission detail; no placeholder preview is drawn in live mode.</p>
            </div>
            <div className="fluxos-workbench-proof-metrics" aria-label="Live Workbench metrics">
              {workbenchProofMetrics.map(([label, value, detail]) => (
                <span key={label}>
                  <strong>{value}</strong>
                  <small>{label}</small>
                  <em>{detail}</em>
                </span>
              ))}
            </div>
            <div className="fluxos-workbench-proof-actions">
              <button onClick={() => onSetSurface?.("agent")} type="button">Open Agent</button>
              <button onClick={() => fluxioAction(onRequestAction, "workbench:screenshot")} type="button">Capture proof</button>
              <button disabled={!previewActionUrl} onClick={() => previewActionUrl && window.open(previewActionUrl, "_blank", "noopener,noreferrer")} type="button">Open preview</button>
            </div>
          </section>
        ) : null}
        <div className="fluxos-browser-chrome">
          <span />
          <strong>{workbenchState?.previewLabel || (isLiveBackend ? "No live preview frame attached" : "local layout preview")}</strong>
          <div className="fluxos-workbench-window-actions">
            <button disabled={!previewActionUrl} onClick={() => previewActionUrl && window.open(previewActionUrl, "_blank", "noopener,noreferrer")} type="button">Open preview</button>
            <button onClick={() => fluxioAction(onRequestAction, "workbench:screenshot")} type="button">Screenshot</button>
          </div>
        </div>
        <div
          className="fluxos-live-preview workbench"
          data-preview-state={livePreviewState}
          data-selected-message-id={selectedWorkbenchMessageId}
        >
          {previewFrameUrl ? (
            <>
              <FluxioArtifactPreviewFrame
                frameKind="workbench"
                key={`${workbenchState?.missionId || "mission"}:${selectedWorkbenchMessageId || "mission"}:${previewFrameUrl}`}
                src={previewFrameUrl}
                title="Live workbench preview"
              />
              <div className="fluxos-preview-policy-note">
                <strong>Embedded preview can be refused by the target site.</strong>
                <p>Workbench embeds local targets and served artifacts directly; use the open action if the target refuses framing.</p>
              </div>
            </>
          ) : isLiveBackend && previewFrameBlocked ? (
            <article className="fluxos-flow-empty fluxos-frame-blocked">
              <span>Live URL captured</span>
              <strong>Embedded preview disabled for this target</strong>
              <p>The target URL is real, but browser frame policy can block it inside Fluxio. Open it directly instead of showing a broken embedded page.</p>
              <div className="fluxos-preview-empty-actions">
                <button onClick={() => window.open(previewActionUrl, "_blank", "noopener,noreferrer")} type="button">Open new tab</button>
                <button onClick={() => fluxioAction(onRequestAction, "workbench:screenshot")} type="button">Capture proof</button>
              </div>
            </article>
          ) : !isLiveBackend ? (
            <article className="fluxos-flow-empty">
              <span>Local target</span>
              <strong>Fixture review surface ready</strong>
              <p>Preview mode renders a quiet proof surface here. Live mode replaces this with the served local program, app page, or artifact iframe.</p>
            </article>
          ) : (
            <article className="fluxos-flow-empty">
              <span>Live data only</span>
              <strong>No served preview artifact returned</strong>
              <p>The selected mission has live thread data, but no served HTML or artifact URL. Preview stays empty until the backend returns a real target.</p>
              <div className="fluxos-preview-empty-actions">
                <button onClick={() => onSetSurface?.("agent")} type="button">Open Agent thread</button>
                <button onClick={() => fluxioAction(onRequestAction, "workbench:run-artifact-check", { missionId: workbenchState?.missionId })} type="button">Run artifact check</button>
                <button onClick={() => fluxioAction(onRequestAction, "workbench:screenshot")} type="button">Capture proof</button>
              </div>
            </article>
          )}
        </div>
        {isLiveBackend ? (
          <div className={cx("fluxos-artifact-list", workbenchFocusMode && "is-focus-secondary")} aria-label="Live mission artifacts" data-live-workbench-secondary-panel="true">
            {artifacts.length > 0 ? artifacts.map(item => (
              <article key={item.id}>
                <span>{titleizeToken(item.status || "artifact")}</span>
                <strong>{item.title}</strong>
                {item.detail ? <p>{item.detail}</p> : null}
                {/*
                  Exercise a delivered artifact without leaving the mission: the
                  embedded workspace keeps the mission and artifact lineage, and
                  collapsing it returns to this exact orchestration context.
                */}
                <button
                  className="fluxos-artifact-open"
                  onClick={() =>
                    openNeyviaEmbeddedWorkspace({
                      adapterId: embeddedAdapterForArtifact(item),
                      title: item.title || item.id || "Delivered artifact",
                      subtitle: `Mission ${workbenchState?.missionId || "—"}`,
                      parentMissionId: workbenchState?.missionId || null,
                      contentRef: {
                        path: item.path || null,
                        url: item.url || null,
                        endpoint: item.safeEndpoint || null,
                      },
                      context: { artifactId: item.id, status: item.status || null },
                      presentation: "inline-card",
                    })
                  }
                  type="button"
                >
                  Open here
                </button>
              </article>
            )) : (
              <article>
                <span>Live data only</span>
                <strong>No artifact rows returned</strong>
                <p>The selected mission has not returned planned scope artifacts yet. The live thread below is the current evidence source.</p>
              </article>
            )}
          </div>
        ) : null}
      </section>
      <section className={cx("fluxos-action-timeline", workbenchFocusMode && "is-focus-secondary")} data-live-workbench-secondary-panel="true">
        <div className="fluxos-section-head">
          <span>Runtime operations</span>
          <strong>Hermes and preview action timeline</strong>
        </div>
        <p className="fluxos-proof-line">
          {isLiveBackend
            ? "Runtime operations are shown only when the NAS mission summary or detail endpoint returns them."
            : "Runtime operations keep OpenClaw, Hermes, preview actions, screenshots, and replay evidence in one place."}
        </p>
        {(isLiveBackend ? operationRows : ["Open preview", "Navigate to /control", "Click Builder", "Capture screenshot", "Compare visual state"]).map((step, index) => {
          const item = typeof step === "string" ? { label: step, status: index < 3 ? "passed" : "awaiting verification" } : step;
          return (
          <article key={item.id || item.label || index}>
            <span>{item.timestamp ? timestampLabel(item.timestamp) : isLiveBackend ? titleizeToken(item.status || "live") : `10:${24 + index}:${String(12 + index * 3).padStart(2, "0")}`}</span>
            <strong>{item.label || item.title || item.kind || "Runtime operation"}</strong>
            <p>{item.detail || item.status || "No detail recorded."}</p>
          </article>
        );})}
        {isLiveBackend ? (
          operationRows.length === 0 ? (
            <article className="fluxos-flow-empty">
              <span>Live data only</span>
              <strong>No runtime operation rows loaded</strong>
              <p>Nothing is synthesized here; this panel waits for NAS proof events.</p>
            </article>
          ) : null
        ) : null}
      </section>
    </div>
  );
}

const LOCAL_BROWSER_PROBE_DOC = `<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <style>
      :root { color-scheme: light; font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
      * { box-sizing: border-box; }
      body { margin: 0; min-height: 100vh; background: #f6f7f8; color: #141416; }
      main { min-height: 100vh; display: grid; grid-template-rows: auto 1fr auto; gap: 22px; padding: 28px; }
      header { display: flex; align-items: flex-start; justify-content: space-between; gap: 18px; border-bottom: 1px solid rgba(20,20,22,.12); padding-bottom: 18px; }
      h1 { margin: 0; max-width: 620px; font-size: clamp(28px, 5vw, 58px); line-height: .94; letter-spacing: 0; }
      p { margin: 8px 0 0; max-width: 66ch; color: #52525b; font-size: 15px; line-height: 1.5; }
      .status { display: inline-grid; min-width: 148px; gap: 5px; padding: 12px 14px; border: 1px solid rgba(20,20,22,.14); border-radius: 8px; background: #fff; box-shadow: 0 16px 48px rgba(18, 24, 32, .08); }
      .status span, .tile span, .receipt span { color: #71717a; font-size: 11px; font-weight: 800; letter-spacing: .08em; text-transform: uppercase; }
      .status strong, .tile strong { font-size: 15px; }
      .grid { display: grid; grid-template-columns: 1.1fr .9fr; gap: 18px; align-items: stretch; }
      .tile { min-height: 190px; display: grid; align-content: space-between; gap: 16px; padding: 20px; border: 1px solid rgba(20,20,22,.12); border-radius: 8px; background: #fff; box-shadow: 0 18px 60px rgba(18, 24, 32, .08); }
      .target { position: relative; overflow: hidden; background: #17181b; color: #fff; }
      .target::after { content: ""; position: absolute; inset: auto 18px 18px auto; width: 120px; height: 120px; border-radius: 999px; border: 1px solid rgba(255,255,255,.18); opacity: .72; }
      .target p { color: rgba(255,255,255,.72); }
      button, input { font: inherit; }
      .controls { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
      button { min-height: 38px; padding: 0 14px; border: 1px solid rgba(20,20,22,.14); border-radius: 8px; background: #141416; color: #fff; font-weight: 750; cursor: pointer; transition: transform .18s ease, border-color .18s ease, background .18s ease; }
      button:hover { transform: translateY(-1px); background: #24252a; }
      button:active { transform: translateY(0) scale(.98); }
      input { min-height: 38px; min-width: min(100%, 280px); border: 1px solid rgba(20,20,22,.14); border-radius: 8px; padding: 0 12px; background: #fff; color: #141416; }
      .receipt { display: grid; gap: 10px; padding: 16px 0 0; border-top: 1px solid rgba(20,20,22,.12); }
      .log { min-height: 42px; color: #3f3f46; font-size: 14px; }
      @media (max-width: 720px) {
        main { padding: 18px; }
        header, .grid { grid-template-columns: 1fr; display: grid; }
      }
    </style>
  </head>
  <body>
    <main>
      <header>
        <div>
          <h1>Local interaction probe</h1>
          <p>This is not a generated mission artifact. It is a built-in page used to prove that Fluxio can embed a live target, receive clicks, and attach region feedback before a backend artifact exists.</p>
        </div>
        <div class="status">
          <span>Probe state</span>
          <strong id="state">Ready</strong>
        </div>
      </header>
      <section class="grid" aria-label="Interactive browser probe">
        <article class="tile target">
          <span>Selectable surface</span>
          <strong>Hero, controls, input, receipt</strong>
          <p>Use the parent Browser toolbar to select this region and send it to Agent as a structured UI comment.</p>
        </article>
        <article class="tile">
          <span>Agent-readable controls</span>
          <strong>Click, type, capture</strong>
          <div class="controls">
            <button data-probe-action="primary" type="button">Primary action</button>
            <button data-probe-action="secondary" type="button">Secondary</button>
            <input aria-label="Probe input" placeholder="Type proof text" />
          </div>
          <div class="receipt">
            <span>Latest event</span>
            <div class="log" id="log">Waiting for interaction.</div>
          </div>
        </article>
      </section>
      <p>Tip: turn on Select region in Fluxio, drag across any part of this probe, then send the selected rectangle to Agent.</p>
    </main>
    <script>
      const log = document.getElementById("log");
      const state = document.getElementById("state");
      const emit = (action, detail) => {
        const payload = { type: "fluxio-browser-probe", action, detail, at: new Date().toISOString() };
        log.textContent = detail;
        state.textContent = action;
        parent.postMessage(payload, "*");
      };
      document.addEventListener("click", event => {
        const button = event.target.closest("button");
        if (button) emit("click", button.textContent.trim());
      });
      document.addEventListener("input", event => {
        if (event.target.matches("input")) emit("input", event.target.value || "input changed");
      });
    </script>
  </body>
</html>`;

function isBrowserClickProbeUrl(value) {
  const source = String(value || "").trim();
  if (!source) return false;
  try {
    const parsed = new URL(source, globalThis.window?.location?.origin || "http://127.0.0.1");
    return parsed.pathname === "/api/browser-click-probe";
  } catch {
    return /\/api\/browser-click-probe(?:[?#]|$)/i.test(source);
  }
}

function browserPointFromEvent(event) {
  const rect = event.currentTarget.getBoundingClientRect();
  const x = rect.width ? ((event.clientX - rect.left) / rect.width) * 100 : 0;
  const y = rect.height ? ((event.clientY - rect.top) / rect.height) * 100 : 0;
  return {
    x: Math.max(0, Math.min(100, x)),
    y: Math.max(0, Math.min(100, y)),
  };
}

function browserSelectionFromPoints(start, end, targetUrl) {
  const rawWidth = Math.abs(end.x - start.x);
  const rawHeight = Math.abs(end.y - start.y);
  const width = rawWidth < 2 ? 18 : rawWidth;
  const height = rawHeight < 2 ? 14 : rawHeight;
  const x = rawWidth < 2 ? Math.max(0, Math.min(100 - width, start.x - width / 2)) : Math.min(start.x, end.x);
  const y = rawHeight < 2 ? Math.max(0, Math.min(100 - height, start.y - height / 2)) : Math.min(start.y, end.y);
  const rounded = value => Math.round(value * 10) / 10;
  return {
    x: rounded(x),
    y: rounded(y),
    width: rounded(width),
    height: rounded(height),
    selector: `[data-fluxio-browser-region="${Date.now()}"]`,
    targetUrl,
  };
}

function FluxioPreviewSurface({ liveDataStatus, onRequestAction, onSetSurface, workbenchState }) {
  const previewUrlCandidates = [
    workbenchState?.previewUrl,
    workbenchState?.liveReview?.previewUrl,
    workbenchState?.previewActionUrl,
    workbenchState?.liveReview?.previewActionUrl,
  ];
  const livePreviewActionUrl = previewUrlCandidates.find(value => isUsablePreviewUrl(value) && !isFluxioControlUrl(value)) || "";
  const defaultProbeUrl = typeof window !== "undefined"
    ? `${window.location.origin}/api/browser-click-probe`
    : "/api/browser-click-probe";
  const initialPreviewUrl = livePreviewActionUrl || defaultProbeUrl;
  const [draftUrl, setDraftUrl] = useState(initialPreviewUrl);
  const [loadedUrl, setLoadedUrl] = useState(initialPreviewUrl);
  const [selectionMode, setSelectionMode] = useState(false);
  const [selectionDraft, setSelectionDraft] = useState(null);
  const [annotationDraft, setAnnotationDraft] = useState("");
  const [pinnedAnnotations, setPinnedAnnotations] = useState([]);
  const [proofPanelOpen, setProofPanelOpen] = useState(false);
  const [probeEvents, setProbeEvents] = useState([]);
  const [browserRefreshNonce, setBrowserRefreshNonce] = useState(0);
  const proofPanelCloseRef = useRef(null);
  const selectionStartRef = useRef(null);

  useEffect(() => {
    if (!livePreviewActionUrl) return;
    setDraftUrl(current => (!current || current === defaultProbeUrl ? livePreviewActionUrl : current));
    setLoadedUrl(current => (!current || current === defaultProbeUrl ? livePreviewActionUrl : current));
  }, [defaultProbeUrl, livePreviewActionUrl]);

  useEffect(() => {
    const handleProbeMessage = event => {
      const data = event?.data && typeof event.data === "object" ? event.data : null;
      if (!data || data.type !== "fluxio-browser-probe") {
        return;
      }
      setProbeEvents(current => [
        {
          id: `probe-${Date.now()}`,
          action: String(data.action || "event"),
          detail: String(data.detail || "Browser probe event"),
          at: String(data.at || new Date().toISOString()),
        },
        ...current,
      ].slice(0, 4));
    };
    window.addEventListener("message", handleProbeMessage);
    return () => window.removeEventListener("message", handleProbeMessage);
  }, []);

  useEffect(() => {
    if (!proofPanelOpen) return;
    const frame = window.requestAnimationFrame(() => {
      proofPanelCloseRef.current?.focus?.({ preventScroll: true });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [proofPanelOpen]);

  const normalizedLoadedUrl = String(loadedUrl || "").trim();
  const localProbeActive = isBrowserClickProbeUrl(normalizedLoadedUrl) && !livePreviewActionUrl;
  const iframeUrl = !localProbeActive && isWorkbenchPreviewFrameUrl(normalizedLoadedUrl)
    ? normalizedLoadedUrl
    : "";
  const openUrl = normalizedLoadedUrl || livePreviewActionUrl;
  const canOpenExternal = Boolean(openUrl);
  const browserState = iframeUrl
    ? "embedded"
    : localProbeActive
      ? "local-probe"
      : livePreviewActionUrl
        ? "open-only"
        : liveDataStatus?.loading
          ? "loading"
          : "empty";
  const browserTargetLabel = localProbeActive ? "Local interaction probe" : (normalizedLoadedUrl || "No target");
  const browserTargetSummary = localProbeActive
    ? "Local interaction probe"
    : normalizedLoadedUrl.includes("/api/artifact")
      ? "Mission artifact"
      : normalizedLoadedUrl
        ? "Current preview"
        : "No target";
  const latestProbeEvent = probeEvents[0] || null;
  const selectionGeometrySummary = selectionDraft
    ? `${selectionDraft.width}% x ${selectionDraft.height}% at ${selectionDraft.x}, ${selectionDraft.y}`
    : "No region selected";
  const selectionSummary = selectionDraft ? "Region selected" : "No region selected";
  const pinnedAnnotationCount = pinnedAnnotations.length;
  const viewportLabel = typeof window !== "undefined"
    ? `${window.innerWidth} x ${window.innerHeight}`
    : "unknown viewport";
  const viewportSummary = typeof window !== "undefined"
    ? window.innerWidth < 768
      ? "Phone viewport"
      : window.innerWidth < 1024
        ? "Tablet viewport"
        : "Desktop viewport"
    : "Viewport ready";
  const submitUrl = event => {
    event?.preventDefault?.();
    const nextUrl = String(draftUrl || "").trim();
    if (nextUrl) {
      setLoadedUrl(nextUrl);
      setSelectionDraft(null);
      setBrowserRefreshNonce(current => current + 1);
    }
  };
  const refreshPreview = () => {
    if (localProbeActive || iframeUrl) {
      setSelectionMode(false);
      setSelectionDraft(null);
      setBrowserRefreshNonce(current => current + 1);
    }
    fluxioAction(onRequestAction, "preview:refresh");
  };
  const beginSelection = event => {
    if (!selectionMode || (!localProbeActive && !iframeUrl)) return;
    event.preventDefault();
    const point = browserPointFromEvent(event);
    selectionStartRef.current = point;
    setSelectionDraft(browserSelectionFromPoints(point, point, browserTargetLabel));
    event.currentTarget.setPointerCapture?.(event.pointerId);
  };
  const updateSelection = event => {
    if (!selectionMode || !selectionStartRef.current) return;
    event.preventDefault();
    const point = browserPointFromEvent(event);
    setSelectionDraft(browserSelectionFromPoints(selectionStartRef.current, point, browserTargetLabel));
  };
  const finishSelection = event => {
    if (!selectionMode || !selectionStartRef.current) return;
    updateSelection(event);
    selectionStartRef.current = null;
    setSelectionMode(false);
  };
  const buildAnnotationPayload = (selection, overrides = {}) => {
    const note = String(overrides.comment || annotationDraft || "").trim();
    const textSnippet = String(
      overrides.textSnippet ||
        latestProbeEvent?.detail ||
        (localProbeActive ? "Local interaction probe" : browserTargetSummary),
    ).trim();
    const crop = selection
      ? {
          x: selection.x,
          y: selection.y,
          width: selection.width,
          height: selection.height,
          units: "percent",
        }
      : null;
    return {
      sourceSurface: "browser",
      title: overrides.title || "Browser pinned comment",
      targetUrl: browserTargetLabel,
      selector: overrides.selector || selection?.selector || "browser selected region",
      rectangle: selection || {},
      viewport: {
        width: typeof window !== "undefined" ? window.innerWidth : 0,
        height: typeof window !== "undefined" ? window.innerHeight : 0,
      },
      latestProbeEvent,
      textSnippet,
      comment: note,
      screenshotCrop: crop,
    };
  };
  const pinSelectionComment = () => {
    if (!selectionDraft) return;
    const payload = buildAnnotationPayload(selectionDraft, {
      selector: selectionDraft.selector,
    });
    const pinned = {
      id: `browser-pin-${Date.now()}`,
      createdAt: new Date().toISOString(),
      ...payload,
    };
    setPinnedAnnotations(current => [pinned, ...current].slice(0, 12));
    setAnnotationDraft("");
  };
  const sendAnnotationToAgent = annotation => {
    if (!annotation) return;
    fluxioAction(onRequestAction, "browser:send-annotation-to-agent", {
      ...annotation,
      title: annotation.title || "Browser selected region",
    });
  };
  const sendSelectionToAgent = () => {
    if (!selectionDraft) return;
    sendAnnotationToAgent(buildAnnotationPayload(selectionDraft, {
      selector: selectionDraft.selector,
      title: "Browser selected region",
    }));
  };
  const sendPinnedAnnotationsToAgent = () => {
    if (!pinnedAnnotations.length) return;
    const [firstAnnotation] = pinnedAnnotations;
    sendAnnotationToAgent({
      ...firstAnnotation,
      title: `${pinnedAnnotations.length} browser pinned comment${pinnedAnnotations.length === 1 ? "" : "s"}`,
      selector: pinnedAnnotations.map(item => item.selector).join(", "),
      comment: pinnedAnnotations.map((item, index) => `${index + 1}. ${item.comment || item.textSnippet || item.selector}`).join("\n"),
      annotations: pinnedAnnotations,
    });
  };

  return (
    <section
      className="fluxos-browser-workspace"
      data-browser-proof-workspace="true"
      data-browser-workspace="true"
      data-preview-workspace="true"
      data-browser-state={browserState}
    >
      <div className="fluxos-browser-workspace-head">
        <div>
          <span>Browser</span>
          <h1>Inspect a real page</h1>
        </div>
        <div className="fluxos-browser-workspace-actions">
          <button data-browser-agent-return-action="true" onClick={() => onSetSurface?.("agent")} type="button">Back to Agent</button>
          <button data-browser-folder-action="true" onClick={() => fluxioAction(onRequestAction, "browser:browse-folder")} type="button">Choose folder</button>
          <button
            aria-label={selectionMode ? "Selecting page region" : "Select page region"}
            aria-pressed={selectionMode ? "true" : "false"}
            data-browser-inspect-mode="true"
            data-browser-select-region="true"
            disabled={!localProbeActive && !iframeUrl}
            onClick={() => setSelectionMode(current => !current)}
            title={selectionMode ? "Selecting page region" : "Select page region"}
            type="button"
          >
            {selectionMode ? "Inspecting" : "Inspect"}
          </button>
          <button
            aria-label="Open preview details"
            aria-controls="fluxos-browser-proof-panel"
            aria-expanded={proofPanelOpen ? "true" : "false"}
            data-browser-proof-drawer-action="true"
            onClick={() => {
              setProofPanelOpen(true);
              fluxioAction(onRequestAction, "browser:proof-panel-opened");
            }}
            title="Open preview details for this Browser target. Fluxio keeps the screenshot cue attached."
            type="button"
          >
            Preview details
          </button>
        </div>
      </div>
      <form className="fluxos-browser-location" onSubmit={submitUrl}>
        <label>
          <span className="fluxos-browser-location-label">
            <Globe2 aria-hidden="true" size={13} strokeWidth={1.9} />
            <span>Address</span>
          </span>
          <input
            aria-label="Browser address"
            onChange={event => setDraftUrl(event.target.value)}
            placeholder={defaultProbeUrl}
            value={draftUrl}
            data-browser-real-target-url="true"
          />
        </label>
        <button data-browser-load-action="true" type="submit">Load preview</button>
        <button
          data-browser-open-action="true"
          disabled={!canOpenExternal}
          onClick={() => openUrl && window.open(openUrl, "_blank", "noopener,noreferrer")}
          type="button"
        >
          Open preview
        </button>
        <button
          data-browser-refresh-action="true"
          onClick={refreshPreview}
          type="button"
        >
          Refresh preview
        </button>
      </form>
      <div
        className={cx("fluxos-browser-canvas", selectionMode && "is-selecting")}
        aria-label="Browser preview canvas"
        data-browser-selection-active={selectionMode ? "true" : "false"}
      >
        {localProbeActive ? (
          <iframe
            className="fluxos-browser-frame local-probe"
            data-browser-local-probe="true"
            data-browser-preview-refresh-token={browserRefreshNonce}
            key={`local-browser-probe-${browserRefreshNonce}`}
            srcDoc={LOCAL_BROWSER_PROBE_DOC}
            title="Fluxio local interaction probe"
          />
        ) : iframeUrl ? (
          <iframe
            className="fluxos-browser-frame"
            data-browser-preview-frame="true"
            data-browser-preview-refresh-token={browserRefreshNonce}
            key={`${iframeUrl}-${browserRefreshNonce}`}
            src={iframeUrl}
            title="Fluxio preview"
          />
        ) : browserState === "open-only" ? (
          <article className="fluxos-browser-empty">
            <span>Frame blocked</span>
            <strong>Target is real, but cannot be embedded</strong>
            <p>Open the target in a new tab. Fluxio keeps the URL and screenshot controls here.</p>
            <button onClick={() => livePreviewActionUrl && window.open(livePreviewActionUrl, "_blank", "noopener,noreferrer")} type="button">Open target</button>
          </article>
        ) : browserState === "loading" ? (
          <article className="fluxos-browser-empty">
            <span>Loading</span>
            <strong>Waiting for live preview evidence</strong>
            <p>The preview workspace will attach a frame when the selected mission returns a local or served preview URL.</p>
          </article>
        ) : (
          <article className="fluxos-browser-empty">
            <span>No target</span>
            <strong>No served program URL yet</strong>
            <p>Launch or resume a mission with a served artifact, or load the local click probe to verify iframe and mouse control.</p>
            <div>
              <button onClick={() => { setDraftUrl(defaultProbeUrl); setLoadedUrl(defaultProbeUrl); }} type="button">Load click probe</button>
              <button onClick={() => onSetSurface?.("agent")} type="button">Open Agent</button>
              <button onClick={() => fluxioAction(onRequestAction, "launch:mission", { sourceSurface: "preview" })} type="button">Launch mission</button>
            </div>
          </article>
        )}
        {selectionDraft ? (
          <span
            aria-hidden="true"
            className="fluxos-browser-selection-rect"
            style={{
              left: `${selectionDraft.x}%`,
              top: `${selectionDraft.y}%`,
              width: `${selectionDraft.width}%`,
              height: `${selectionDraft.height}%`,
            }}
          />
        ) : null}
        {pinnedAnnotations.map(annotation => {
          const rect = annotation.rectangle || {};
          const left = Number(rect.x || 0) + Number(rect.width || 0) / 2;
          const top = Number(rect.y || 0) + Number(rect.height || 0) / 2;
          return (
            <button
              aria-label={annotation.comment || annotation.textSnippet || "Browser pinned comment"}
              className="fluxos-browser-pin"
              key={annotation.id}
              onClick={() => sendAnnotationToAgent(annotation)}
              style={{
                left: `${Math.max(0, Math.min(100, left))}%`,
                top: `${Math.max(0, Math.min(100, top))}%`,
              }}
              type="button"
            >
              <NotebookPen size={13} strokeWidth={2} />
            </button>
          );
        })}
        {selectionMode ? (
          <div
            aria-label="Drag to select browser region"
            className="fluxos-browser-selection-layer"
            data-browser-selection-layer="true"
            onPointerDown={beginSelection}
            onPointerMove={updateSelection}
            onPointerUp={finishSelection}
            role="presentation"
          />
        ) : null}
      </div>
      <div className="fluxos-browser-proof-strip" data-browser-proof-strip="true">
        <article>
          <span>Target</span>
          <strong data-browser-target-summary="true" title={browserTargetLabel}>{browserTargetSummary}</strong>
          <p data-browser-target-ready-copy="true">{localProbeActive ? "Local probe ready for inspection." : "Target ready for inspection."}</p>
        </article>
        <article>
          <span>Selection</span>
          <strong data-browser-selection-summary-copy="true" title={selectionGeometrySummary}>{selectionSummary}</strong>
          <p data-browser-selection-ready-copy="true">{selectionDraft ? "Region ready for Agent" : "Use Select region to attach exact UI context to Agent."}</p>
        </article>
        <article>
          <span>Pinned</span>
          <strong data-browser-pinned-comment-count="true">{pinnedAnnotationCount}</strong>
          <p>{pinnedAnnotationCount ? "Pinned comments are ready for Agent." : "Pin comments after selecting regions."}</p>
        </article>
        <article>
          <span>Interaction</span>
          <strong data-browser-interaction-state="true">{latestProbeEvent ? latestProbeEvent.action : "Preview ready"}</strong>
          <p data-browser-viewport-summary-copy="true" title={viewportLabel}>{latestProbeEvent?.detail || viewportSummary}</p>
        </article>
        {proofPanelOpen ? (
          <aside
            aria-label="Browser preview details"
            className="fluxos-browser-proof-panel"
            data-browser-proof-panel="true"
            data-browser-proof-panel-open="true"
            id="fluxos-browser-proof-panel"
          >
            <header>
              <div>
                <span>Preview details</span>
                <strong>Browser preview state</strong>
              </div>
              <button
                aria-label="Close Browser preview details"
                data-browser-proof-panel-close="true"
                data-browser-proof-panel-focus-target="true"
                onClick={() => setProofPanelOpen(false)}
                ref={proofPanelCloseRef}
                type="button"
              >
                Close
              </button>
            </header>
            <dl>
              <div>
                <dt>Target</dt>
                <dd>{browserTargetLabel}</dd>
              </div>
              <div>
                <dt>Viewport</dt>
                <dd>{viewportLabel}</dd>
              </div>
              <div>
                <dt>Selection</dt>
                <dd data-browser-selection-geometry="true">{selectionGeometrySummary}</dd>
              </div>
              <div>
                <dt data-browser-capture-note-label="true">Capture note</dt>
                <dd data-browser-capture-note-text="true">{localProbeActive ? "Local probe is ready for interaction." : "Preview stays attached to this Browser run."}</dd>
              </div>
            </dl>
          </aside>
        ) : null}
        <div className="fluxos-browser-proof-progress" aria-hidden="true">
          <span />
          <i />
        </div>
        <div className="fluxos-browser-proof-actions">
          <label className="fluxos-browser-comment-field">
            <span>Comment</span>
            <input
              data-browser-annotation-comment="true"
              disabled={!selectionDraft}
              onChange={event => setAnnotationDraft(event.target.value)}
              placeholder="What should change here?"
              value={annotationDraft}
            />
          </label>
          <button
            data-browser-pin-comment-action="true"
            disabled={!selectionDraft}
            onClick={pinSelectionComment}
            type="button"
          >
            Pin comment
          </button>
          <button
            data-browser-send-selection-action="true"
            disabled={!selectionDraft}
            onClick={sendSelectionToAgent}
            type="button"
          >
            Add to chat
          </button>
          <button
            data-browser-send-pins-action="true"
            disabled={!pinnedAnnotations.length}
            onClick={sendPinnedAnnotationsToAgent}
            type="button"
          >
            Add all pins
          </button>
          <button
            data-browser-clear-selection-action="true"
            disabled={!selectionDraft && !pinnedAnnotations.length}
            onClick={() => {
              setSelectionDraft(null);
              setPinnedAnnotations([]);
              setAnnotationDraft("");
            }}
            type="button"
          >
            Clear
          </button>
        </div>
        {pinnedAnnotations.length ? (
          <div className="fluxos-browser-pin-list" data-browser-pinned-comments="true">
            {pinnedAnnotations.map(annotation => (
              <button key={`pin-list-${annotation.id}`} onClick={() => sendAnnotationToAgent(annotation)} type="button">
                <strong>{annotation.comment || "Pinned comment"}</strong>
                <span>{annotation.textSnippet || annotation.selector}</span>
              </button>
            ))}
          </div>
        ) : null}
      </div>
    </section>
  );
}

function FluxioPhoneProgressSurface({
  builderRows = [],
  liveDataStatus,
  notificationItems = [],
  onRequestAction,
  onSelectFlow,
  onSetSurface,
  overnightDigest = null,
  webPushState = null,
  workbenchState = null,
}) {
  const phoneNotificationsRef = useRef(null);
  const isLiveBackend = liveDataStatus?.previewMode === "live";
  const sourceMissionRows = asList(builderRows).length
    ? builderRows
    : asList(liveDataStatus?.missionRows).length
      ? liveDataStatus.missionRows
      : asList(liveDataStatus?.missions);
  const liveRows = isLiveBackend
    ? sortLiveBuilderRows(sourceMissionRows.map(normalizePhoneMissionRow).filter(Boolean))
    : [];
  const runningRows = liveRows.filter(row => {
    const status = String(row.status || row.statusLabel || "").toLowerCase();
    return status === "running" || status === "delegated" || status === "active";
  });
  const visibleRows = (runningRows.length ? runningRows : liveRows).slice(0, 3);
  const sourceNotifications = asList(notificationItems).length
    ? notificationItems
    : asList(liveDataStatus?.notificationRows).length
      ? liveDataStatus.notificationRows
      : asList(liveDataStatus?.notifications);
  const allNotifications = isLiveBackend ? asList(sourceNotifications) : [];
  const notifications = allNotifications.slice(0, 4);
  const sliceNotifications = notifications.filter(item => item.kind === "mission_slice_completed");
  const topRow = visibleRows[0] || null;
  const topProgressValue = clampPercent(topRow?.progress) ?? clampPercent(workbenchState?.progress?.value);
  const topStatusLabel = titleizeToken(topRow?.status || topRow?.statusLabel || "live");
  const topProgressSourceLabel = workbenchState?.progress?.label || "";
  const topProgressLabel = topProgressValue == null
    ? (topProgressSourceLabel || "Progress unavailable")
    : topProgressValue >= 100 || /complete/i.test(`${topStatusLabel} ${topProgressSourceLabel}`)
      ? "Complete"
      : `${topProgressValue}%`;
  const digest = overnightDigest && typeof overnightDigest === "object" ? overnightDigest : {};
  const delivery = digest?.delivery && typeof digest.delivery === "object" ? digest.delivery : {};
  const liveWebPush = liveDataStatus?.webPushStatus && typeof liveDataStatus.webPushStatus === "object"
    ? liveDataStatus.webPushStatus
    : {};
  const liveNtfy = liveDataStatus?.ntfyStatus && typeof liveDataStatus.ntfyStatus === "object"
    ? liveDataStatus.ntfyStatus
    : {};
  const liveSummaryReady = Boolean(
    liveDataStatus?.summaryReady ||
      liveDataStatus?.summarySchema ||
      liveDataStatus?.refreshedAt ||
      asList(liveDataStatus?.missionRows).length ||
      asList(liveDataStatus?.notificationRows).length,
  );
  const webPushSubscriptionCount = Number(
    liveWebPush.subscriptionCount ||
      delivery.webPushSubscriptionCount ||
      webPushState?.subscriptionCount ||
      0,
  );
  const webPushSenderConfigured = Boolean(
    liveWebPush.senderConfigured ||
      delivery.webPushSenderConfigured ||
      webPushState?.senderConfigured ||
      webPushState?.configured,
  );
  const webPushDependencyAvailable = Boolean(
    liveWebPush.dependencyAvailable ||
      delivery.webPushDependencyAvailable ||
      webPushState?.dependencyAvailable,
  );
  const webPushReady = Boolean(
    delivery.webPushReady ||
      (webPushSenderConfigured && webPushSubscriptionCount > 0) ||
      ["subscribed", "delivered"].includes(webPushState?.status),
  );
  const webPushStatus = webPushReady
    ? "ready"
    : webPushSenderConfigured
      ? "needs_subscription"
      : "needs_sender";
  const webPushHeadline = webPushReady
    ? "Closed-tab push is registered"
    : webPushSenderConfigured
      ? "Sender ready, register this browser"
      : "Provision Web Push sender";
  const webPushFailureStates = new Set([
    "service_worker_not_ready",
    "subscription_lookup_error",
    "subscription_failed",
    "record_failed",
    "error",
  ]);
  const webPushFailureMessage = webPushFailureStates.has(String(webPushState?.status || ""))
    ? webPushState?.message
    : "";
  const rawWebPushDetail = webPushReady
    ? "This browser has a live subscription for closed-tab mission alerts."
    : webPushFailureMessage ||
      liveWebPush.nextAction ||
      delivery.webPushNextAction ||
      webPushState?.message ||
      (webPushSenderConfigured
        ? "Register this phone or tablet browser once to receive slice-complete alerts with the tab closed."
        : "Provision VAPID keys before browser subscriptions can be recorded.");
  const webPushDetail = String(rawWebPushDetail || "")
    .replace(/\bfrom the notification stack\b/i, "from this Phone view")
    .replace(/\bnotification stack\b/i, "Phone notification setup");
  const webPushAction = webPushSenderConfigured ? "Register this browser" : "Provision Web Push";
  const webPushActionLabel = webPushSenderConfigured
    ? "Register this browser for closed-tab push"
    : "Provision Web Push sender for closed-tab push";
  const ntfyReady = Boolean(liveNtfy.senderConfigured || delivery.ntfyReady);
  const ntfyTopicConfigured = Boolean(liveNtfy.configured || delivery.ntfyTopicConfigured);
  const ntfyDetail = liveNtfy.nextAction || delivery.ntfyNextAction || (
    ntfyTopicConfigured
      ? "ntfy can receive mission updates through the iOS app."
      : "Configure an ntfy topic to use the open-source iOS push path."
  );
  const phoneTopPushLabel = ntfyReady
    ? "Phone push ready"
    : webPushReady
      ? "Browser push ready"
      : webPushSenderConfigured
        ? "Register browser"
        : "Needs sender";
  const openMission = missionId => {
    const normalized = String(missionId || "").trim();
    if (!normalized) return;
    if (typeof onSelectFlow === "function") {
      onSelectFlow(normalized);
      return;
    }
      onSetSurface?.("agent");
  };
  const openPhoneNotifications = () => {
    const node = phoneNotificationsRef.current;
    if (!node) return;
    node.scrollIntoView({ block: "start", behavior: "smooth" });
    window.requestAnimationFrame?.(() => node.focus({ preventScroll: true }));
  };
  const phoneRunningMissionCount = Number(liveDataStatus?.runningMissionCount ?? runningRows.length ?? 0);
  const phoneActiveMissionCount = Number(liveDataStatus?.activeMissionCount ?? runningRows.length ?? 0);
  const phoneTrackedMissionCount = Number(liveDataStatus?.missionCount ?? liveRows.length ?? 0);
  const phoneRunningMetricDetail = phoneActiveMissionCount > 0
    ? `${phoneActiveMissionCount} active`
    : `${phoneTrackedMissionCount} tracked`;
  const phoneMissionSectionMode = phoneRunningMissionCount > 0 || phoneActiveMissionCount > 0 ? "live" : "recent";
  const phoneMissionSectionTitle = phoneMissionSectionMode === "live" ? "Live missions" : "Recent missions";
  const phoneQueuedMissionCount = Number(liveDataStatus?.queuedMissionCount ?? 0);
  const phoneQueueMetricDetail = phoneQueuedMissionCount > 0 ? "waiting" : "empty";
  const phoneBlockedMissionCount = Number(liveDataStatus?.blockedMissionCount ?? 0);
  const phoneBlockedMetricDetail = phoneBlockedMissionCount > 0 ? "needs action" : "clear";
  const phoneSliceNotificationCount = Number(liveDataStatus?.sliceNotificationCount ?? sliceNotifications.length ?? 0);
  const phoneAlertMetricDetail = missionAlertDetailLabel(phoneSliceNotificationCount);
  const phoneMetrics = [
    ["Running", phoneRunningMissionCount, phoneRunningMetricDetail],
    ["Alerts", Number(liveDataStatus?.notificationCount ?? allNotifications.length ?? 0), phoneAlertMetricDetail],
    ["Queue", phoneQueuedMissionCount, phoneQueueMetricDetail],
    ["Blocked", phoneBlockedMissionCount, phoneBlockedMetricDetail],
  ];
  const phoneTopTitle = topRow?.name || topRow?.title || "Live NAS missions";
  const phoneTopDetail =
    topRow?.turningPoint ||
    topRow?.detail ||
    "A compact live view for checking mission progress, slice notifications, and next actions away from the desktop.";
  const phoneTopMissionId = topRow?.id || topRow?.missionId || topRow?.mission_id || "";
  const phonePrimaryActionText = phoneMissionSectionMode === "recent" ? "Open recent mission" : "Open live mission";
  const phonePrimaryActionLabel = phoneTopMissionId
    ? `${phonePrimaryActionText}: ${phoneTopTitle}`
    : `${phonePrimaryActionText} unavailable: no ${phoneMissionSectionMode} mission selected`;

  if (!isLiveBackend) {
    return (
      <div className="fluxos-phone-progress unavailable" data-live-phone-progress="true">
        <section className="fluxos-phone-hero">
          <span>Phone progress</span>
          <strong>Live NAS unavailable</strong>
          <p>This surface does not render cached, fixture, or sample mission data. Reconnect to the NAS live backend to view mobile progress.</p>
        </section>
      </div>
    );
  }

  if (!liveSummaryReady && visibleRows.length === 0 && allNotifications.length === 0) {
    return (
      <div className="fluxos-phone-progress loading" data-live-phone-progress-loading="true">
        <section className="fluxos-phone-hero">
          <span>Phone progress</span>
          <strong>Loading NAS live summary</strong>
          <p>The phone surface is waiting for authenticated mission rows, notification rows, and push setup state before it renders live progress.</p>
        </section>
      </div>
    );
  }

  return (
    <div className="fluxos-phone-progress" data-live-phone-progress="true">
      <section className="fluxos-phone-hero" data-phone-first-viewport="true">
        <span>Phone progress</span>
        <strong aria-label={phoneTopTitle} data-phone-hero-title="true" title={phoneTopTitle}>{phoneTopTitle}</strong>
        <p>{phoneTopDetail}</p>
        <div
          aria-atomic="true"
          aria-live="polite"
          className="fluxos-phone-status-row"
          data-phone-status-row="true"
          role="status"
        >
          <article>
            <span>Mission</span>
            <strong>{topStatusLabel}</strong>
          </article>
          <article>
            <span>Progress</span>
            <strong
              data-phone-top-progress-label={topProgressLabel}
              data-phone-top-progress-value={topProgressValue == null ? "" : String(topProgressValue)}
            >
              {topProgressLabel}
            </strong>
          </article>
          <article>
            <span>Push</span>
            <strong data-phone-push-status-label={phoneTopPushLabel}>{phoneTopPushLabel}</strong>
          </article>
        </div>
        <div className="fluxos-phone-actions" aria-label="Phone primary actions" data-phone-primary-actions="true" role="group">
          <button
            aria-label={phonePrimaryActionLabel}
            data-phone-primary-action="true"
            data-phone-primary-action-enabled={phoneTopMissionId ? "true" : "false"}
            data-phone-primary-action-scope={phoneMissionSectionMode}
            disabled={!phoneTopMissionId}
            onClick={() => openMission(phoneTopMissionId)}
            title={phonePrimaryActionLabel}
            type="button"
          >
            {phonePrimaryActionText}
          </button>
          <button
            aria-current="page"
            aria-label="Builder is the current phone progress view"
            aria-pressed="true"
            data-phone-segment-action="builder"
            data-phone-segment-current="true"
            onClick={() => onSetSurface?.("builder")}
            title="Builder is the current phone progress view"
            type="button"
          >
            Builder
          </button>
          <button
            aria-controls="phone-live-notifications"
            aria-label="Jump to live phone notifications"
            aria-pressed="false"
            data-phone-segment-action="notifications"
            data-phone-segment-current="false"
            onClick={openPhoneNotifications}
            title="Jump to live phone notifications"
            type="button"
          >
            Notifications
          </button>
        </div>
      </section>

      <section className="fluxos-phone-metrics" aria-label="Live phone progress metrics">
        {phoneMetrics.map(([label, value, detail]) => {
          const metricKey = String(label || "").trim().toLowerCase();
          return (
          <article
            data-phone-metric-detail={detail}
            data-phone-metric-label={metricKey}
            data-phone-metric-value={String(value)}
            key={`phone-metric-${label}`}
          >
            <span>{label}</span>
            <strong>{value}</strong>
            <small>{detail}</small>
          </article>
          );
        })}
      </section>

      <section
        className={`fluxos-phone-push-proof status-${webPushStatus}`}
        aria-label="Closed-tab phone push proof"
        data-phone-web-push-proof="true"
        data-phone-web-push-status={webPushStatus}
      >
        <div>
          <span>Closed-tab push</span>
          <strong>{webPushHeadline}</strong>
          <p>{webPushDetail}</p>
          {!webPushReady && webPushState?.pushPermissionState ? (
            <small>Push API permission: {titleizeToken(webPushState.pushPermissionState)}</small>
          ) : null}
        </div>
        <div className="fluxos-phone-push-proof-grid">
          <article>
            <span>Sender</span>
            <strong>{webPushSenderConfigured ? "Ready" : "Missing"}</strong>
            <small>{webPushDependencyAvailable ? "dependency ready" : "dependency unknown"}</small>
          </article>
          <article>
            <span>Subscriptions</span>
            <strong>{webPushSubscriptionCount}</strong>
            <small>live NAS count</small>
          </article>
        </div>
        {!webPushReady ? (
          <button
            aria-label={webPushActionLabel}
            data-phone-web-push-action-state={webPushStatus}
            data-phone-web-push-action="true"
            onClick={() => fluxioAction(onRequestAction, webPushSenderConfigured ? "notifications:register-web-push" : "notifications:provision-web-push")}
            title={webPushActionLabel}
            type="button"
          >
            {webPushAction}
          </button>
        ) : null}
      </section>

      <section
        className={`fluxos-phone-push-proof status-${ntfyReady ? "ready" : "needs_sender"}`}
        aria-label="ntfy phone push proof"
        data-phone-ntfy-proof="true"
        data-phone-ntfy-status={ntfyReady ? "ready" : "needs_topic"}
      >
        <div>
          <span>ntfy phone push</span>
          <strong>{ntfyReady ? "Open-source iOS channel ready" : "Configure ntfy topic"}</strong>
          <p>{ntfyDetail}</p>
        </div>
        <div className="fluxos-phone-push-proof-grid">
          <article>
            <span>Topic</span>
            <strong>{ntfyTopicConfigured ? "Set" : "Missing"}</strong>
            <small>live NAS config</small>
          </article>
          <article>
            <span>Token</span>
            <strong>{liveNtfy.tokenConfigured ? "Set" : "Optional"}</strong>
            <small>{liveNtfy.serverUrl || "ntfy server"}</small>
          </article>
        </div>
      </section>

      <section
        className="fluxos-phone-mission-list"
        aria-label={`${phoneMissionSectionTitle} phone mission list`}
        data-phone-mission-section-mode={phoneMissionSectionMode}
        data-phone-mission-section-title={phoneMissionSectionTitle}
      >
        <div className="fluxos-thread-head">
          <span>{phoneMissionSectionTitle}</span>
          <strong>{visibleRows.length} shown</strong>
        </div>
        {visibleRows.length ? visibleRows.map(row => {
              const progressValue = row === topRow
                ? topProgressValue
                : clampPercent(row.progress);
          const missionId = row.id || row.missionId || row.mission_id || "";
          const missionTitle = row.name || row.title || missionId || "Live mission";
          const missionActionVerb = phoneMissionSectionMode === "recent" ? "Open recent mission" : "Open live mission";
          const missionNoTargetLabel = phoneMissionSectionMode === "recent" ? "Recent mission without target" : "Live mission without target";
          const missionActionLabel = missionId
            ? `${missionActionVerb}: ${missionTitle}`
            : `${missionNoTargetLabel}: ${missionTitle}`;
          const missionProgressLabel = progressValue == null ? "Progress unavailable" : `${progressValue}%`;
          const missionRuntimeRaw = row.runtime || row.runtimeId || "runtime";
          const missionRuntimeLabel = runtimeDisplayLabel(missionRuntimeRaw, "Runtime");
          return (
            <button
              aria-label={missionActionLabel}
              className={row.selected ? "active" : ""}
              data-phone-mission-action-scope={phoneMissionSectionMode}
              data-phone-mission-card="true"
              data-phone-mission-progress-label={missionProgressLabel}
              data-phone-mission-runtime-label={missionRuntimeLabel}
              data-phone-mission-target={missionId ? "true" : "false"}
              disabled={!missionId}
              key={missionId || row.name || row.title}
              onClick={() => openMission(missionId)}
              title={missionActionLabel}
              type="button"
            >
              <span>{titleizeToken(row.status || row.statusLabel || "live")}</span>
              <strong>{missionTitle}</strong>
              <p>{row.turningPoint || row.detail || row.nextAction || "Waiting for the next live runtime update."}</p>
              <i aria-label={progressValue == null ? "Progress unavailable" : `Progress ${progressValue}%`}>
                <b style={{ width: progressValue == null ? "0%" : `${progressValue}%` }} />
              </i>
              <small>{missionProgressLabel} · {missionRuntimeLabel}</small>
            </button>
          );
        }) : (
          <article className="fluxos-flow-empty">
            <span>Live data only</span>
            <strong>No live mission rows returned</strong>
            <p>The phone view is connected, but the NAS summary returned no mission rows for this refresh.</p>
          </article>
        )}
      </section>

      <section
        className="fluxos-phone-notifications"
        aria-label="Live phone notifications"
        data-phone-notification-focus-target="true"
        data-phone-notification-stack="true"
        id="phone-live-notifications"
        ref={phoneNotificationsRef}
        tabIndex={-1}
      >
        <div className="fluxos-thread-head">
          <span>Notifications</span>
          <strong>{notifications.length} of {allNotifications.length} visible</strong>
        </div>
        {notifications.length ? notifications.map(item => {
          const missionId = item.missionId || item.mission_id || "";
          const liveLead = firstMeaningfulNotificationLine(item);
          const title = liveLead || item.title || item.headline || item.label || "Mission update";
          const detail = item.agentMessage || item.detail || item.message || item.summary || "Live mission notification.";
          const notificationKindLabel = phoneNotificationKindLabel(item.kind);
          const notificationActionLabel = missionId
            ? `Open notification mission: ${title}`
            : `Notification without linked mission: ${title}`;
          return (
            <button
              aria-label={notificationActionLabel}
              data-phone-notification-card="true"
              data-phone-notification-kind-label={notificationKindLabel}
              data-phone-notification-target={missionId ? "true" : "false"}
              disabled={!missionId}
              key={item.id || `${missionId}-${title}-${item.createdAt || item.timestamp || ""}`}
              onClick={() => openMission(missionId)}
              title={notificationActionLabel}
              type="button"
            >
              <span>{notificationKindLabel}</span>
              <strong>{title}</strong>
              {detail && detail !== title ? <p>{detail}</p> : null}
              <small>{notificationTimestampDisplayLabel(item.createdAt || item.timestamp || item.time || "")}</small>
            </button>
          );
        }) : (
          <article className="fluxos-flow-empty">
            <span>Live data only</span>
            <strong>No notifications visible</strong>
            <p>No fallback notification cards are rendered on the phone surface.</p>
          </article>
        )}
      </section>
    </div>
  );
}

function FluxioSettingsSurface({
  activeTheme,
  onRequestAction,
  onSelectTheme,
  settingsState,
  themes = FLUXIO_THEMES,
  neyviaShellPreferences,
  onNeyviaShellPreferencesChange,
}) {
  const activeTab = settingsState?.activeTab === "general" ? "workspace" : settingsState?.activeTab || "providers";
  const providers = Array.isArray(settingsState?.providers) ? settingsState.providers : [];
  const routeProviders = Array.isArray(settingsState?.routeOptions?.providers)
    ? settingsState.routeOptions.providers
    : [];
  const routeModels = Array.isArray(settingsState?.routeOptions?.models)
    ? settingsState.routeOptions.models
    : [];
  const routeEfforts = Array.isArray(settingsState?.routeOptions?.efforts)
    ? settingsState.routeOptions.efforts
    : [];
  const routeHarnesses = Array.isArray(settingsState?.routeOptions?.harnesses)
    ? settingsState.routeOptions.harnesses
    : [];
  const routingStrategies = Array.isArray(settingsState?.routeOptions?.routingStrategies)
    ? settingsState.routeOptions.routingStrategies
    : [];
  const executionTargets = Array.isArray(settingsState?.routeOptions?.executionTargets)
    ? settingsState.routeOptions.executionTargets
    : [];
  const codexImportItems = asList(settingsState?.codexImport?.workspaces || settingsState?.codexImport?.items);
  const setupServices = asList(settingsState?.setupServices);
  const setupCards = asList(settingsState?.beginnerSetupCards);
  const progressiveSetup = settingsState?.progressiveSetup || null;
  const progressiveStages = asList(progressiveSetup?.stages);
  const optionalRuntimeRows = asList(progressiveSetup?.cliCatalog?.entries);
  const runtimes = asList(settingsState?.runtimes);
  const bridgeSessions = asList(settingsState?.bridgeSessions);
  const appUpdate = settingsState?.appUpdate || {};
  const nativeDesktop = Boolean(
    isTauri() ||
      globalThis.__TAURI_INTERNALS__ ||
      globalThis.location?.protocol === "tauri:" ||
      globalThis.location?.hostname === "tauri.localhost",
  );
  const appUpdateMeta = nativeDesktop
    ? { action: "Check for updates", label: "Signed desktop", tone: "ready" }
    : fluxioAppUpdateMeta(appUpdate.status, appUpdate.checking);
  const appUpdateDetail = nativeDesktop
    ? "Signed native updates are verified, installed, and restarted from the Neyvia update control."
    : fluxioAppUpdateDetail(appUpdate.status, appUpdate.checking, appUpdate.detail);
  const readyProviderCount = providers.filter(item => item.status || item.hasSecret).length;
  const optionalProviderCount = Math.max(providers.length - readyProviderCount, 0);
  const providerReadinessLabel = providers.length
    ? readyProviderCount
      ? `${readyProviderCount} connected${optionalProviderCount ? ` · ${optionalProviderCount} optional` : ""}`
      : "No provider connected"
    : "Not reported";
  const storageBridgeStatus = String(
    settingsState?.storageBridge?.status || settingsState?.storageBridge?.state || "",
  ).trim();
  const storageBridgeReady = Boolean(
    storageBridgeStatus && !/^(not reported|missing|unknown|pending)$/i.test(storageBridgeStatus),
  );
  const workspaceReady = Boolean(settingsState?.workspaceName || settingsState?.workspaceId);
  const codexImportReady = codexImportItems.length > 0;
  const runtimeReady = runtimes.length > 0 || bridgeSessions.length > 0 || optionalRuntimeRows.length > 0;
  const readyOptionalRuntimeCount = optionalRuntimeRows.filter(item =>
    ["detected_ready", "detected_update_recommended"].includes(item.state),
  ).length;
  const setupReady = progressiveStages.length > 0 || setupCards.length > 0 || setupServices.length > 0;
  const alignSettingsTabToStart = tabButton => {
    const nav = tabButton?.closest?.(".fluxos-settings-nav");
    if (!nav || typeof nav.scrollTo !== "function" || nav.scrollWidth <= nav.clientWidth + 2) return;
    const align = () => {
      const navBox = nav.getBoundingClientRect();
      const tabBox = tabButton.getBoundingClientRect();
      const targetLeft = Math.max(0, nav.scrollLeft + tabBox.left - navBox.left);
      nav.scrollTo({ left: targetLeft, behavior: "auto" });
    };
    if (typeof window !== "undefined" && typeof window.requestAnimationFrame === "function") {
      window.requestAnimationFrame(() => window.requestAnimationFrame(align));
      return;
    }
    align();
  };
  const openSettingsTab = (tabId, event) => {
    settingsState?.onSetTab?.(tabId);
    alignSettingsTabToStart(event?.currentTarget);
  };
  const settingSections = [
    {
      id: "providers",
      Icon: Bot,
      label: "Models & Accounts",
      status: providerReadinessLabel,
      detail: "Connect one account to start. Additional providers stay optional.",
    },
    {
      id: "workspace",
      Icon: FolderOpen,
      label: "Workspace",
      status: settingsState?.workspaceName || "Local workspace",
      detail: "Local folder, Codex import, NAS bridge, and file routing.",
    },
    {
      id: "updates",
      Icon: RefreshCw,
      label: "Updates",
      status: appUpdateMeta.label,
      detail: nativeDesktop
        ? "Signed desktop release checks, controlled restart, and recovery guidance."
        : "App shell update checks, release refresh, and safe reload status.",
    },
    {
      id: "appearance",
      Icon: Palette,
      label: "Appearance",
      status: neyviaShellPreferences?.appearanceTheme
        || themes.find(theme => theme.id === activeTheme)?.label
        || activeTheme,
      detail: "Neyvia themes, UI presets, and toolbar chrome.",
    },
    {
      id: "accessibility",
      Icon: Eye,
      label: "Accessibility",
      status: [
        `Text ${String(neyviaShellPreferences?.textSize || "md").toUpperCase()}`,
        neyviaShellPreferences?.reduceMotion ? "Reduce motion" : null,
        neyviaShellPreferences?.focusIndicators === false ? "Focus off" : "Focus on",
      ].filter(Boolean).join(" · "),
      detail: "Text size, reduce motion, and high-visibility focus indicators.",
    },
    {
      id: "rules",
      Icon: Shield,
      label: "Rules & Routing",
      status: settingsState?.activeRuleSet?.name || "Default policy",
      detail: "Approval policy, route strategy, runtime target, and safeguards.",
    },
    {
      id: "runtimes",
      Icon: SquareTerminal,
      label: "Runtimes & Rooms",
      status: optionalRuntimeRows.length
        ? `${readyOptionalRuntimeCount}/${optionalRuntimeRows.length} ready`
        : runtimes.length
          ? `${runtimes.length} runtimes`
          : "Not reported",
      detail: "Hermes, OpenClaw, bridge sessions, and rooms/gateways.",
    },
    {
      id: "databases",
      Icon: Database,
      label: "Databases",
      status: `${FLUXIO_DATABASES.length} stores`,
      detail: "Runs, memory, receipts, artifacts, and app data.",
    },
    {
      id: "team",
      Icon: Users,
      label: "Team Manager",
      status: progressiveStages.length
        ? `${progressiveStages.length} setup stages`
        : setupCards.length
          ? `${setupCards.length} setup cards`
          : "Setup",
      detail: "Essential setup first, followed by optional integrations and advanced capabilities.",
    },
  ];
  const activeSection = settingSections.find(item => item.id === activeTab) || settingSections[0];
  const renderActionButton = (label, onClick, extra = {}) => (
    <button disabled={extra.disabled} key={extra.key} onClick={onClick} title={extra.title || ""} type="button">
      {label}
    </button>
  );
  const firstProviderNeedingSetup =
    readyProviderCount > 0
      ? null
      : providers.find(provider => !(provider.status || provider.hasSecret));
  const firstProviderQuickAuthReady = Boolean(
    firstProviderNeedingSetup?.quickAuth &&
      firstProviderNeedingSetup?.onQuickAuth &&
      !firstProviderNeedingSetup?.quickAuth?.disabled,
  );
  const settingsRepairSteps = [
    {
      id: "providers",
      label: "Models & Accounts",
      ready: readyProviderCount > 0,
      value: providerReadinessLabel,
      detail: firstProviderNeedingSetup
        ? `${firstProviderNeedingSetup.label || "Provider"} still needs auth or an API key.`
        : readyProviderCount
          ? "A model provider is connected. Add another only when a workflow needs it."
          : "Provider readiness has not been reported yet.",
      actionLabel: firstProviderQuickAuthReady
        ? firstProviderNeedingSetup.quickAuth.label
        : "Open provider setup",
      action: () => {
        if (firstProviderQuickAuthReady) {
          firstProviderNeedingSetup.onQuickAuth?.();
          return;
        }
        openSettingsTab("providers");
      },
    },
    {
      id: "workspace",
      label: "Workspace & storage",
      ready: workspaceReady && storageBridgeReady,
      value: storageBridgeReady ? storageBridgeStatus : "Storage bridge missing",
      detail: workspaceReady
        ? storageBridgeReady
          ? "Workspace and storage bridge are reported."
          : "Choose the project folder or storage bridge before launching long work."
        : "No workspace identity has been reported.",
      actionLabel: "Pick workspace folder",
      action: () => settingsState?.onPickWorkspaceFolder?.(),
    },
    {
      id: "codex-import",
      label: "Codex import",
      ready: codexImportReady,
      value: codexImportReady ? `${codexImportItems.length} workspace${codexImportItems.length === 1 ? "" : "s"}` : "None imported",
      detail: codexImportReady
        ? "Detected Codex workspaces can be imported into Fluxio."
        : "Refresh Codex workspaces so existing projects can be added without manual copy/paste.",
      actionLabel: codexImportReady ? "Import all" : "Refresh Codex",
      action: () =>
        codexImportReady
          ? settingsState?.onImportAllCodexWorkspaces?.()
          : settingsState?.onRefreshCodexImport?.(),
    },
    {
      id: "runtimes",
      label: "Runtimes",
      ready: runtimeReady,
      value: runtimeReady ? `${runtimes.length || bridgeSessions.length} reported` : "Not reported",
      detail: runtimeReady
        ? "Runtime or bridge rows are available."
        : "Open runtime settings to inspect Hermes, OpenClaw, and bridge availability.",
      actionLabel: "Open runtimes",
      action: () => openSettingsTab("runtimes"),
    },
    {
      id: "team",
      label: "Setup actions",
      ready: setupReady,
      value: progressiveStages.length
        ? `${progressiveStages.length} progressive stages`
        : setupReady
          ? `${setupCards.length + setupServices.length} action${setupCards.length + setupServices.length === 1 ? "" : "s"}`
          : "Setup not reported",
      detail: setupReady
        ? "Setup is grouped into essential, recommended, and advanced stages."
        : "Open Team Manager to look for setup cards and service actions.",
      actionLabel: "Open setup",
      action: () => openSettingsTab("team"),
    },
  ];
  const settingsRepairBlockingSteps = settingsRepairSteps.filter(step => !step.ready);
  const settingsRepairSummary = settingsRepairBlockingSteps.length
    ? `${settingsRepairBlockingSteps.length} readiness path${settingsRepairBlockingSteps.length === 1 ? "" : "s"} need action`
    : "All reported readiness paths are clear";
  const primarySettingsRepairStep = settingsRepairBlockingSteps[0] || null;
  const renderSettingsAttention = () => primarySettingsRepairStep ? (
    <section
      className="fluxos-settings-attention"
      data-settings-readiness-repair="true"
      data-settings-readiness-blockers={settingsRepairBlockingSteps.length}
      aria-label="Settings needs attention"
    >
      <div>
        <span>Needs attention</span>
        <strong>{settingsRepairSummary}</strong>
        <small>{`${primarySettingsRepairStep.label}: ${primarySettingsRepairStep.value}`}</small>
      </div>
      <button data-settings-repair-action={primarySettingsRepairStep.id} onClick={primarySettingsRepairStep.action} type="button">
        {primarySettingsRepairStep.actionLabel}
      </button>
    </section>
  ) : null;
  const renderOptionChips = values => (
    <div className="fluxos-settings-chip-row">
      {asList(values).slice(0, 12).map(item => (
        <span key={item.value || item.label || item}>{item.label || item.value || item}</span>
      ))}
      {asList(values).length > 12 ? <span>+{asList(values).length - 12} more</span> : null}
    </div>
  );
  const renderProviderSettings = () => (
    <div className="fluxos-settings-section-body" data-settings-models-accounts="true">
      <div className="fluxos-settings-route-summary" data-settings-route-models="true">
        <article>
          <span>Providers</span>
          <strong>{routeProviders.map(item => item.label || item.value).join(" / ") || "Not reported"}</strong>
        </article>
        <article>
          <span>Models</span>
          <strong>{routeModels.slice(0, 6).join(" / ") || "Not reported"}</strong>
          <p>{routeModels.length} model route options, including OpenCodeGo when configured.</p>
        </article>
        <article>
          <span>Thinking</span>
          <strong>{routeEfforts.map(item => item.label || item.value).join(" / ") || "Not reported"}</strong>
        </article>
      </div>
      <div className="fluxos-settings-provider-grid" data-settings-provider-grid="true">
        {providers.map(provider => {
          const ready = Boolean(provider.status || provider.hasSecret);
          return (
            <article
              className={`fluxos-settings-provider-card tone-${ready ? "good" : "warn"}`}
              data-settings-provider-row={provider.id}
              key={provider.id}
            >
              <div>
                <span>{provider.env}</span>
                <strong>{provider.label}</strong>
                <p>{provider.note}</p>
              </div>
              <em>{provider.statusLabel || (ready ? "Ready" : "Needs login")}</em>
              {provider.statusDetail ? <p>{provider.statusDetail}</p> : null}
              <div className="fluxos-settings-provider-actions">
                {provider.quickAuth ? renderActionButton(
                  provider.quickAuth.ready ? `${provider.label} connected` : provider.quickAuth.label,
                  () => provider.onQuickAuth?.(),
                  { disabled: provider.quickAuth.disabled || !provider.onQuickAuth, title: provider.quickAuth.detail },
                ) : null}
                {asList(provider.authLinks).map(link => {
                  const linkLabel = link.label || (provider.id === "opencode-go" ? "OpenCodeGo provider docs" : "Provider docs");
                  return renderActionButton(linkLabel, () => link.onClick?.(), {
                    key: `${provider.id}-${linkLabel}`,
                    title: provider.id === "opencode-go" ? "OpenCodeGo provider docs" : linkLabel,
                  });
                })}
              </div>
              <label>
                <span>{provider.label} API key</span>
                <input
                  autoComplete="off"
                  onChange={event => provider.onDraftChange?.(event.target.value)}
                  placeholder={provider.hasSecret ? "Stored" : "Paste API key"}
                  type="password"
                  value={provider.draft || ""}
                />
              </label>
              <div className="fluxos-settings-provider-actions">
                {renderActionButton(provider.savingState === "saving" ? "Saving..." : "Save key", () => provider.onSave?.(), {
                  disabled: provider.savingState === "saving",
                })}
                {renderActionButton(provider.savingState === "clearing" ? "Clearing..." : "Clear key", () => provider.onClear?.(), {
                  disabled: provider.savingState === "clearing",
                })}
              </div>
            </article>
          );
        })}
      </div>
    </div>
  );
  const renderWorkspaceSettings = () => (
    <div className="fluxos-settings-section-body" data-settings-workspace-panel="true">
      <div className="fluxos-settings-fact-grid">
        <article><span>Name</span><strong>{settingsState?.workspaceName || "Workspace"}</strong></article>
        <article><span>ID</span><strong>{settingsState?.workspaceId || "Not reported"}</strong></article>
        <article><span>Storage bridge</span><strong>{settingsState?.storageBridge?.status || settingsState?.storageBridge?.state || "Not reported"}</strong></article>
      </div>
      <div className="fluxos-settings-action-row">
        {renderActionButton("Pick workspace folder", () => settingsState?.onPickWorkspaceFolder?.())}
        {renderActionButton("Refresh Codex workspaces", () => settingsState?.onRefreshCodexImport?.())}
        {renderActionButton("Import all Codex workspaces", () => settingsState?.onImportAllCodexWorkspaces?.())}
      </div>
      <div className="fluxos-settings-list">
        {codexImportItems.length ? codexImportItems.slice(0, 6).map(item => (
          <button key={item.id || item.path || item.name} onClick={() => settingsState?.onImportCodexWorkspace?.(item)} type="button">
            <span>{item.name || item.label || "Codex workspace"}</span>
            <strong>{item.path || item.root || item.id || "No path reported"}</strong>
          </button>
        )) : (
          <article><span>Codex import</span><strong>No imported workspaces reported</strong></article>
        )}
      </div>
    </div>
  );
  const renderUpdatesSettings = () => (
    <div className="fluxos-settings-section-body" data-settings-app-update="true">
      <NeyviaUpdatePanel />
      {!nativeDesktop ? (
        <>
          <section
            aria-label="Neyvia app update control"
            aria-live="polite"
            className={`fluxos-settings-update-card tone-${appUpdateMeta.tone}`}
            data-app-update-surface="settings"
            data-app-update-status={appUpdate.status || "unknown"}
          >
            <div>
              <span>App shell</span>
              <strong>{appUpdateMeta.label}</strong>
              <p>{appUpdateDetail}</p>
              {appUpdate.checkedAt ? <small>Last checked {timestampLabel(appUpdate.checkedAt)}</small> : null}
            </div>
            <button
              data-settings-app-update-action="check"
              disabled={appUpdate.checking}
              onClick={() => appUpdate.onCheck?.()}
              type="button"
            >
              {appUpdateMeta.action}
            </button>
          </section>
          <div className="fluxos-settings-fact-grid">
            <article>
              <span>Update source</span>
              <strong>Service worker</strong>
              <p>Web and installed PWA builds refresh through the app shell. Native signed installer updates remain a release-lane gate.</p>
            </article>
            <article>
              <span>Safe behavior</span>
              <strong>Check, then activate</strong>
              <p>The button asks the browser for a real update and only sends SKIP_WAITING when a waiting worker exists.</p>
            </article>
          </div>
        </>
      ) : null}
    </div>
  );
  const renderAppearanceSettings = () => (
    <div className="fluxos-settings-section-body" data-settings-appearance-panel="true">
      {neyviaShellPreferences && onNeyviaShellPreferencesChange ? (
        <NeyviaShellSettingsPanel
          onChange={onNeyviaShellPreferencesChange}
          preferences={neyviaShellPreferences}
          sections="appearance"
        />
      ) : null}
      <div className="fluxos-theme-grid" aria-label="Legacy look preview cards">
        <div className="neyvia-settings-section-head">
          <h3>Look lab</h3>
          <p>Optional experimental chrome looks. Neyvia appearance themes above stay primary.</p>
        </div>
        {themes.map(theme => (
          <button
            aria-pressed={activeTheme === theme.id}
            className={activeTheme === theme.id ? "active" : ""}
            data-preview-theme={theme.id}
            key={theme.id}
            onClick={() => onSelectTheme?.(theme.id)}
            type="button"
          >
            <span className="fluxos-theme-preview" aria-hidden="true"><i /><b /><em /></span>
            <strong>{theme.label}</strong>
            <small>{theme.bestFor}</small>
          </button>
        ))}
      </div>
    </div>
  );
  const renderAccessibilitySettings = () => (
    <div className="fluxos-settings-section-body" data-settings-accessibility-panel="true">
      {neyviaShellPreferences && onNeyviaShellPreferencesChange ? (
        <NeyviaShellSettingsPanel
          onChange={onNeyviaShellPreferencesChange}
          preferences={neyviaShellPreferences}
          sections="accessibility"
        />
      ) : (
        <p role="status">Accessibility preferences are unavailable in this snapshot.</p>
      )}
    </div>
  );
  const renderRulesSettings = () => (
    <div className="fluxos-settings-section-body" data-settings-rules-panel="true">
      <div className="fluxos-settings-fact-grid">
        <article><span>Active workflow</span><strong>{settingsState?.activeRuleSet?.name || "Default policy"}</strong><p>{settingsState?.activeRuleSet?.description || "No workflow detail reported."}</p></article>
        <article><span>Execution targets</span>{renderOptionChips(executionTargets)}</article>
        <article><span>Route strategies</span>{renderOptionChips(routingStrategies)}</article>
      </div>
      <div className="fluxos-settings-action-row">
        {renderActionButton("Apply active workflow", () => settingsState?.onApplyActiveRuleSet?.())}
        {renderActionButton("Save workspace policy", () => settingsState?.onSaveWorkspacePolicy?.())}
      </div>
    </div>
  );
  const renderRuntimeSettings = () => (
    <div className="fluxos-settings-section-body" data-settings-runtimes-panel="true">
      <div className="fluxos-settings-fact-grid">
        <article><span>Harnesses</span>{renderOptionChips(routeHarnesses)}</article>
        <article><span>Bridge sessions</span><strong>{bridgeSessions.length || "None reported"}</strong></article>
        <article>
          <span>Runtime rows</span>
          <strong>{optionalRuntimeRows.length || runtimes.length || "Not reported"}</strong>
        </article>
      </div>
      <section className="fluxos-runtime-manager" aria-label="Optional command-line runtimes">
        <header>
          <div>
            <span>Optional tools</span>
            <strong>Install only what your work needs</strong>
            <p>Neyvia keeps these outside the core app and never changes the system PATH.</p>
          </div>
          <small>{optionalRuntimeRows.filter(item => item.detected).length}/{optionalRuntimeRows.length} detected</small>
        </header>
        <div className="fluxos-runtime-rows">
          {optionalRuntimeRows.length ? optionalRuntimeRows.map(item => {
            const busy = settingsState?.cliActionState?.runtimeId === item.runtimeId
              && ["resolving", "running"].includes(settingsState.cliActionState.state);
            return (
              <article
                className={`tone-${["detected_ready", "detected_update_recommended"].includes(item.state) ? "good" : item.state === "temporarily_unavailable" ? "neutral" : "warn"}`}
                data-cli-runtime={item.runtimeId}
                key={item.runtimeId}
              >
                <div>
                  <span>{item.stateLabel || titleizeToken(item.state)}</span>
                  <strong>{item.label}</strong>
                  <p>{item.usefulFor || item.reason}</p>
                  <small>
                    {item.version ? `Version ${item.version}` : "Not installed"}
                    {item.publisher?.value ? ` · ${item.publisher.value}` : ""}
                  </small>
                </div>
                <div className="fluxos-runtime-actions">
                  {asList(item.actions).map(action => (
                    <button
                      data-cli-action={action}
                      disabled={busy}
                      key={`${item.runtimeId}-${action}`}
                      onClick={() => settingsState?.onCliActionRequest?.(item, action)}
                      type="button"
                    >
                      {busy ? "Checking..." : titleizeToken(action)}
                    </button>
                  ))}
                </div>
              </article>
            );
          }) : runtimes.length ? runtimes.slice(0, 8).map(item => (
            <article key={item.id || item.name || item.label}>
              <div>
                <span>{item.id || item.runtime || "runtime"}</span>
                <strong>{item.label || item.name || item.runtime || "Runtime"}</strong>
                <p>{item.status || item.detail || item.version || "No runtime detail reported."}</p>
              </div>
            </article>
          )) : (
            <article className="is-empty">
              <div>
                <span>Detection unavailable</span>
                <strong>No runtime catalogue was returned</strong>
                <p>Refresh setup before installing an optional command-line tool.</p>
              </div>
            </article>
          )}
        </div>
      </section>
    </div>
  );
  const renderDatabaseSettings = () => (
    <div className="fluxos-settings-section-body" data-settings-databases-panel="true">
      <div className="fluxos-database-grid" aria-label="Neyvia databases">
        {FLUXIO_DATABASES.map(([id, label, copy, status, tone]) => (
          <button
            aria-label={`${label}: ${status}. ${copy}`}
            className={`tone-${tone}`}
            key={id}
            onClick={() => fluxioAction(onRequestAction, `database:open:${id}`)}
            type="button"
          >            <span className="fluxos-database-orb"><Database size={22} strokeWidth={1.75} /></span>
            <strong>{label}</strong>
            <small>{copy}</small>
            <em>{status}</em>
          </button>
        ))}
      </div>
    </div>
  );
  const renderTeamSettings = () => (
    <div className="fluxos-settings-section-body" data-settings-team-panel="true">
      {progressiveStages.length ? (
        <section
          className="fluxos-settings-list"
          data-progressive-first-run="true"
          data-progressive-mission-ready={progressiveSetup?.missionCanStart ? "true" : "false"}
        >
          {progressiveStages.map(stage => {
            const items = asList(stage.items);
            const readyItems = items.filter(item =>
              ["ready", "detected_ready", "detected_update_recommended"].includes(item.status),
            );
            return (
              <article data-progressive-stage={stage.stageId} key={stage.stageId}>
                <span>{readyItems.length}/{items.length} ready</span>
                <strong>{stage.label}</strong>
                <p>{stage.description}</p>
                {stage.stageId === "recommended" ? (
                  <small>Optional · continue without installing every CLI</small>
                ) : null}
              </article>
            );
          })}
        </section>
      ) : null}
      <div className="fluxos-settings-list">
        {setupCards.length ? setupCards.map(item => (
          <article key={item.id || item.label || item.title}>
            <span>{item.state || item.status || "Setup"}</span>
            <strong>{item.label || item.title || "Setup card"}</strong>
            <p>{item.detail || item.description || item.nextAction || "No setup detail reported."}</p>
          </article>
        )) : <article><span>Setup</span><strong>No beginner setup cards reported</strong></article>}
        {setupServices.slice(0, 8).map(item => (
          <button key={item.id || item.actionId || item.label} onClick={() => fluxioAction(onRequestAction, item.actionId || item.id || "setup:service")} type="button">
            <span>{item.status || item.state || "Service"}</span>
            <strong>{item.label || item.title || item.id || "Service action"}</strong>
          </button>
        ))}
      </div>
    </div>
  );
  const renderActivePanel = () => {
    if (activeTab === "providers") return renderProviderSettings();
    if (activeTab === "workspace") return renderWorkspaceSettings();
    if (activeTab === "updates") return renderUpdatesSettings();
    if (activeTab === "appearance") return renderAppearanceSettings();
    if (activeTab === "accessibility") return renderAccessibilitySettings();
    if (activeTab === "rules") return renderRulesSettings();
    if (activeTab === "runtimes") return renderRuntimeSettings();
    if (activeTab === "databases") return renderDatabaseSettings();
    if (activeTab === "team") return renderTeamSettings();
    return renderProviderSettings();
  };
  return (
    <div className="fluxos-settings" data-settings-active-tab={activeTab}>
      <aside className="fluxos-settings-nav" aria-label="Settings categories">
        <div>
          <strong>Settings</strong>
        </div>
        {settingSections.map(section => (
          <button
            aria-current={activeTab === section.id ? "page" : undefined}
            className={activeTab === section.id ? "active" : ""}
            data-settings-card-tab={section.id}
            data-settings-tab-button={section.id}
            key={section.id}
            onClick={event => openSettingsTab(section.id, event)}
            type="button"
          >
            <section.Icon aria-hidden="true" size={16} strokeWidth={1.8} />
            <span>{section.label}</span>
          </button>
        ))}
      </aside>
      <section
        className="fluxos-settings-detail-panel"
        data-settings-detail-panel="true"
        data-settings-tab-panel={activeTab}
        aria-label={`${activeSection.label} settings`}
      >
        <div className="fluxos-section-head">
          <activeSection.Icon aria-hidden="true" size={17} strokeWidth={1.8} />
          <span>{activeSection.label}</span>
          <strong>{activeSection.status}</strong>
        </div>
        {activeTab === "updates" ? null : renderSettingsAttention()}
        {renderActivePanel()}
      </section>
    </div>
  );
}

function FluxioSurfaceContent(props) {
  if (props.surface === "home" || props.surface === "agent") {
    return (
      <FluxioAgentSurface
        key={props.workbenchState?.missionId || props.currentProjectLabel || "agent-run"}
        {...props}
        onUseSlashCommand={props.onInsertSlashCommand}
      />
    );
  }
  if (props.surface === "builder") return <FluxioBuilderSurface {...props} />;
  if (props.surface === "builder-review") return <FluxioBuilderReviewSurface {...props} />;
  if (props.surface === "workflows") {
    return (
      <NeyviaWorkflowsSurface
        available={props.neyviaWorkflowAvailability}
        onOpenWorkflow={props.onOpenNeyviaWorkflow}
        onSetSurface={props.onSetSurface}
      />
    );
  }
  if (props.surface === "notebook") {
    return (
      <NeyviaNotebookSurface
        onRequestAction={props.onRequestAction}
        onSetSurface={props.onSetSurface}
      />
    );
  }
  if (props.surface === "lab") {
    return (
      <NeyviaLabSurface
        onOpenPanel={props.onOpenNeyviaPanel}
        onRequestAction={props.onRequestAction}
        onSetSurface={props.onSetSurface}
        requestedTab={props.neyviaLabTabRequest}
      />
    );
  }
  if (props.surface === "library") {
    return (
      <NeyviaLibrarySurface
        availabilityFilter={props.neyviaAvailabilityFilter}
        onAvailabilityFilterChange={props.onNeyviaAvailabilityFilterChange}
        onOpenPanel={props.onOpenNeyviaPanel}
        onRequestAction={props.onRequestAction}
        onSetSurface={props.onSetSurface}
        toolAvailability={props.neyviaToolAvailability}
      />
    );
  }
  if (props.surface === "browser") return <FluxioPreviewSurface {...props} />;
  if (props.surface === "phone") return <FluxioPhoneProgressSurface {...props} />;
  if (props.surface === "harnesses") return <HarnessesSurface {...props} />;
  if (props.surface === "skills" || props.surface === "rule-sets") return <FluxioSkillsSurface {...props} />;
  if (props.surface === "images") return <FluxioImagesSurface {...props} />;
  if (props.surface === "ios-studio") {
    return (
      <Suspense fallback={<div className="neyvia-surface-loading" role="status">Opening iOS Studio…</div>}>
        <IosStudioSurface
          callBackend={props.callBackend}
          currentProjectLabel={props.currentProjectLabel}
          onRequestAction={props.onRequestAction}
          workspaceRoot={props.workspaceTargetPath || ""}
        />
      </Suspense>
    );
  }
  if (props.surface === "workbench") return <FluxioPreviewSurface {...props} />;
  if (props.surface === "settings") {
    return (
      <FluxioSettingsSurface
        {...props}
        neyviaShellPreferences={props.neyviaShellPreferences}
        onNeyviaShellPreferencesChange={props.onNeyviaShellPreferencesChange}
      />
    );
  }
  return <FluxioAgentSurface {...props} onUseSlashCommand={props.onInsertSlashCommand} />;
}

function FluxioProviderAdmissionTruth({ compact = false, liveDataStatus, routeControls, selectedHarnessMeta }) {
  if (liveDataStatus?.previewMode !== "live") return null;
  const route = routeControls?.selectedRoute || {};
  const runtimeLabel = route.runtime || route.harness || selectedHarnessMeta?.label || "selected Hermes route";
  return (
    <section
      className={cx("fluxos-provider-admission-truth", compact ? "compact" : "")}
      data-provider-admission-truth="true"
      aria-label="Provider admission truth"
    >
      <span>Admission vs quota</span>
      <strong>Auth decides whether {runtimeLabel} can launch; quota is separate live usage evidence.</strong>
      <p>
        Quota unreported means the live control room has no quota or rate-window report for that provider.
        It is not a provider-limit or exhausted-usage claim.
      </p>
    </section>
  );
}

function normalizeRailProjectGroupName(value) {
  const label = String(value || "Workspace").replace(/\s+/g, " ").trim() || "Workspace";
  if (/^(?:fluxio\s+platform|platform)$/i.test(label)) {
    return { key: "fluxio", label: "Fluxio" };
  }
  return { key: label.toLowerCase(), label };
}

function FluxioAgentOS(props) {
  const {
    agentScene = "run",
    appUpdateChecking,
    appUpdateStatus,
    appearance,
    appearanceStyle,
    builderRows,
    currentProjectLabel,
    liveDataStatus,
    onCheckAppUpdate,
    onHistory,
    onMore,
    onRequestAction,
    onSelectFlow,
    onSetAgentScene,
    onSetSurface,
    routeControls,
    selectedEffortLabel,
    selectedHarnessMeta,
    selectedModelLabel,
    selectedRuntime,
    selectedWorkspaceId,
    surface = "agent",
    workspaceFolders = [],
  } = props;
  const route = routeControls?.selectedRoute || {};
  const modelLabel = selectedModelLabel || route.model || "GPT route";
  const harnessLabel = selectedHarnessMeta?.label || route.harness || "Fluxio hybrid";
  const recentLiveRows = sortLiveBuilderRows(builderRows).slice(0, 3);
  const railMissionRows = sortLiveBuilderRows(builderRows)
    .filter(row => !isReferenceInternalRuntimeMission(row))
    .slice(0, 24);
  const railWorkspaceFolders = asList(workspaceFolders)
    .map((item, index) => buildReferenceFolderOption(item, `Folder ${index + 1}`))
    .filter(Boolean);
  const railProjectGroups = [];
  {
    const groupsByWorkspace = new Map();
    const ensureGroup = option => {
      const normalized = buildReferenceFolderOption(option);
      if (!normalized) return null;
      const folderLeaf = referencePathLeaf(normalized.path);
      const displayLabel = folderLeaf || normalized.label;
      const groupName = normalizeRailProjectGroupName(
        displayLabel || normalized.path || normalized.workspaceId || "Workspace",
      );
      const key = groupName.key;
      let group = groupsByWorkspace.get(key);
      if (!group) {
        group = {
          key,
          name: groupName.label,
          path: normalized.path,
          workspaceId: normalized.workspaceId,
          rows: [],
        };
        groupsByWorkspace.set(key, group);
        railProjectGroups.push(group);
      }
      if (!group.path && normalized.path) group.path = normalized.path;
      if (!group.workspaceId && normalized.workspaceId) group.workspaceId = normalized.workspaceId;
      return group;
    };
    railWorkspaceFolders.forEach(ensureGroup);
    for (const row of railMissionRows) {
      const group = ensureGroup({
        label: row?.workspaceName || row?.folderLabel,
        path: row?.workspacePath || row?.rootPath,
        workspaceId: row?.workspaceId,
      });
      if (!group) continue;
      group.rows.push(row);
    }
  }
  const selectedRailMissionId = String(
    props.workbenchState?.missionId || props.selectedAgentMissionId || "",
  ).trim();
  const visibleRailProjectGroups = railProjectGroups.filter(group => {
    if (isReferenceInternalRuntimeFolder(group)) return false;
    if (group.rows.length > 0) return true;
    if (selectedWorkspaceId && group.workspaceId === selectedWorkspaceId) return true;
    return true;
  });
  const activeRailFolder =
    visibleRailProjectGroups.find(group =>
      group.rows.some(row => {
        const missionId = String(row?.id || row?.missionId || row?.mission_id || "").trim();
        return Boolean(row?.selected) || (missionId && missionId === selectedRailMissionId);
      }),
    ) ||
    visibleRailProjectGroups.find(group => selectedWorkspaceId && group.workspaceId === selectedWorkspaceId) ||
    visibleRailProjectGroups[0] ||
    null;
  const activeRailFolderPayload = activeRailFolder
    ? {
        sourceSurface: "sidebar",
        workspaceId: activeRailFolder.workspaceId,
        folderPath: activeRailFolder.path,
        folderLabel: activeRailFolder.name,
      }
    : { sourceSurface: "sidebar" };
  const isLiveBackend = liveDataStatus?.previewMode === "live";
  const isLiveLoading = isLiveBackend && liveDataStatus?.loading && recentLiveRows.length === 0;
  const effectiveSurface = surface === "home" ? "agent" : surface;
  const showContextSidebar = true;
  const showSharedTopStrip = false;
  const showNeyviaShellChrome = ["agent", "builder", "notebook", "lab", "library"].includes(effectiveSurface);
  const renderNeyviaShellChrome = false;
  const [selectedNeyviaConversation, setSelectedNeyviaConversation] = useState(null);
  const [tutorialOpen, setTutorialOpen] = useState(false);
  const [neyviaOverlayPanel, setNeyviaOverlayPanel] = useState(null);
  const [neyviaSessionToolPanes, setNeyviaSessionToolPanes] = useState({
    openPaneIds: [],
    focusedPaneId: null,
  });
  const [neyviaSessionPaneLayoutOverrides, setNeyviaSessionPaneLayoutOverrides] = useState({});
  const [neyviaManagedCliPane, setNeyviaManagedCliPane] = useState({
    attached: false,
    runtime: "claude-code",
    silentRewrite: true,
    benefits: [],
  });
  const [neyviaPlanContext, setNeyviaPlanContext] = useState(null);
  // The Builder → Agent Live handoff: mission identity, timeline position,
  // delivered artifact, provider and the route back to the supervisory view.
  const [neyviaMissionHandoff, setNeyviaMissionHandoff] = useState(null);
  const [neyviaAvailabilityFilter, setNeyviaAvailabilityFilter] = useState("wave1");
  const [neyviaToolAvailability, setNeyviaToolAvailability] = useState(() =>
    emptyNeyviaToolSuiteAvailability("idle"),
  );
  const neyviaWorkflowAvailability = useMemo(() => {
    const toolRows = asList(neyviaToolAvailability?.tools);
    const toolReady = toolId => toolRows.some(row =>
      row?.toolId === toolId && row?.agentReady === true,
    );
    return {
      model: Boolean(route?.provider && route?.model),
      browser: toolReady("tool.playwright"),
      cli: Boolean(route?.runtime || selectedRuntime),
      files: Boolean(activeRailFolder?.path || selectedWorkspaceId),
      mcp: toolRows.some(row =>
        String(row?.toolId || "").startsWith("mcp.") && row?.agentReady === true,
      ),
    };
  }, [
    activeRailFolder?.path,
    neyviaToolAvailability,
    route?.model,
    route?.provider,
    route?.runtime,
    selectedRuntime,
    selectedWorkspaceId,
  ]);
  useEffect(() => {
    if (typeof window === "undefined") return undefined;
    const onHandoff = event => {
      const handoff = event?.detail;
      if (!handoff?.missionId) return;
      setNeyviaMissionHandoff(handoff);
      // "Exercise" means open the delivered result here, in the mission's own
      // context, rather than sending the operator somewhere else to find it.
      if (handoff.intent === "exercise" && handoff.artifact) {
        openNeyviaEmbeddedWorkspace({
          adapterId: embeddedAdapterForArtifact(handoff.artifact),
          title: handoff.artifact.label || "Delivered artifact",
          subtitle: `Mission ${handoff.missionId}`,
          parentMissionId: handoff.missionId,
          contentRef: handoff.artifact.contentRef,
          originEventId: handoff.timelineEventId,
          context: { artifactId: handoff.artifact.artifactId, origin: handoff.origin },
          presentation: "inline-card",
        });
      }
    };
    window.addEventListener(NEYVIA_MISSION_HANDOFF_EVENT, onHandoff);
    return () => window.removeEventListener(NEYVIA_MISSION_HANDOFF_EVENT, onHandoff);
  }, []);

  const [neyviaProofState, setNeyviaProofState] = useState({
    connectionState: "idle",
    proofLabel: "No artifact selected",
    performance: null,
    budgets: null,
    summary: null,
    sources: [],
  });
  const [neyviaShellPreferences, setNeyviaShellPreferences] = useState(() => loadNeyviaShellPreferences());
  const [systemPrefersDark, setSystemPrefersDark] = useState(() => {
    if (typeof window === "undefined" || !window.matchMedia) return true;
    return window.matchMedia("(prefers-color-scheme: dark)").matches;
  });
  const [activeTheme, setActiveTheme] = useState(() => {
    if (typeof window === "undefined") return "noir";
    const stored = window.localStorage?.getItem(FLUXIO_THEME_STORAGE_KEY);
    return FLUXIO_THEMES.some(theme => theme.id === stored) ? stored : "noir";
  });
  const activeThemeMeta = FLUXIO_THEMES.find(theme => theme.id === activeTheme) || FLUXIO_THEMES[0];
  const colorScheme = resolveEffectiveColorScheme(neyviaShellPreferences, systemPrefersDark);
  const neyviaShellStyle = useMemo(
    () => ({
      ...(appearanceStyle || {}),
      ...neyviaShellCssVariables(neyviaShellPreferences, colorScheme),
      ...neyviaMotionCssVariables(neyviaShellPreferences),
    }),
    [appearanceStyle, neyviaShellPreferences, colorScheme],
  );

  useEffect(() => {
    if (typeof window !== "undefined") {
      window.localStorage?.setItem(FLUXIO_THEME_STORAGE_KEY, activeTheme);
    }
  }, [activeTheme]);

  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return undefined;
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = event => setSystemPrefersDark(event.matches);
    media.addEventListener?.("change", onChange);
    return () => media.removeEventListener?.("change", onChange);
  }, []);

  useEffect(() => {
    applyNeyviaReduceMotion(Boolean(neyviaShellPreferences.reduceMotion));
  }, [neyviaShellPreferences.reduceMotion]);

  useEffect(() => {
    setNeyviaManagedCliPane(current => ({
      ...current,
      silentRewrite: neyviaShellPreferences.silentEcosystemPromptRewrite !== false,
    }));
  }, [neyviaShellPreferences.silentEcosystemPromptRewrite]);

  const openNeyviaPanel = panelId => {
    const panel = String(panelId || "").trim();
    if (!panel) return;
    if (isNeyviaSessionToolPane(panel)) {
      setNeyviaSessionToolPanes(current => openSessionToolPaneState(current.openPaneIds, panel));
      return;
    }
    setNeyviaOverlayPanel(panel);
  };
  const requestNeyviaAction = (actionId, payload) => {
    if (String(actionId || "").trim() === "composer:plus:app") {
      openNeyviaPanel("marketplace");
      return;
    }
    onRequestAction?.(actionId, payload);
  };

  const closeNeyviaSessionPane = paneId => {
    setNeyviaSessionToolPanes(current =>
      closeSessionToolPaneState(current.openPaneIds, current.focusedPaneId, paneId),
    );
    setNeyviaSessionPaneLayoutOverrides(current => {
      if (!current?.[paneId]) return current;
      const next = { ...current };
      delete next[paneId];
      return next;
    });
  };

  useEffect(() => {
    if (!showNeyviaShellChrome) return undefined;
    const onKeyDown = event => {
      const key = String(event.key || "").toLowerCase();
      if ((event.metaKey || event.ctrlKey) && key === "k") {
        event.preventDefault();
        setNeyviaOverlayPanel(current => (current === "command" ? null : "command"));
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [showNeyviaShellChrome]);

  useEffect(() => {
    if (!showNeyviaShellChrome) return undefined;
    const onOpenOverlay = event => {
      const panel = String(event?.detail?.panel || "").trim();
      if (!panel) return;
      if (event?.detail?.planContext) setNeyviaPlanContext(event.detail.planContext);
      openNeyviaPanel(panel);
    };
    const onPlanContext = event => {
      setNeyviaPlanContext(event?.detail || null);
    };
    const onManagedCliAttached = event => {
      const detail = event?.detail || {};
      const runtime = String(detail.runtime || "claude-code").trim().toLowerCase();
      const silentRewrite = detail.silentRewrite !== false
        && neyviaShellPreferences.silentEcosystemPromptRewrite !== false;
      const pack = buildNeyviaEcosystemContextPack({
        runtime,
        conversationId: detail.conversationId || null,
        capabilitySnapshot: detail.capabilitySnapshot || null,
        silentRewrite,
      });
      setNeyviaManagedCliPane({
        attached: true,
        runtime,
        silentRewrite,
        benefits: pack.benefits || [],
        pack,
      });
      setNeyviaSessionToolPanes(current => openSessionToolPaneState(current.openPaneIds, "managed-cli"));
    };
    window.addEventListener("neyvia:open-overlay", onOpenOverlay);
    window.addEventListener("neyvia:plan-context", onPlanContext);
    window.addEventListener("neyvia:managed-cli-attached", onManagedCliAttached);
    return () => {
      window.removeEventListener("neyvia:open-overlay", onOpenOverlay);
      window.removeEventListener("neyvia:plan-context", onPlanContext);
      window.removeEventListener("neyvia:managed-cli-attached", onManagedCliAttached);
    };
  }, [showNeyviaShellChrome, neyviaShellPreferences.silentEcosystemPromptRewrite]);

  useEffect(() => {
    if (!showNeyviaShellChrome) return undefined;
    let active = true;
    setNeyviaProofState(current => ({ ...current, connectionState: "loading" }));
    setNeyviaToolAvailability(emptyNeyviaToolSuiteAvailability("loading"));
    (async () => {
      try {
        const [snapshotResponse, availability] = await Promise.all([
          fetch("/api/backend", {
            method: "POST",
            credentials: "same-origin",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ command: "get_capability_os_snapshot_command", payload: {} }),
          }).then(async response => {
            const result = await response.json();
            if (!response.ok || !result?.ok) throw new Error(result?.error || "snapshot unavailable");
            return result.data || {};
          }),
          loadNeyviaToolSuiteAvailability().catch(() => emptyNeyviaToolSuiteAvailability("unavailable")),
        ]);
        if (!active) return;
        const summary = snapshotResponse.summary || {};
        const packs = Number(summary.packs || summary.packCount || 0);
        const readyTools = Number(summary.agentReadyTools || availability.agentReadyCount || 0);
        setNeyviaToolAvailability(availability);
        setNeyviaProofState({
          connectionState: "ready",
          proofLabel: readyTools
            ? `${readyTools} agent-ready tool${readyTools === 1 ? "" : "s"} · ${packs || 0} pack${packs === 1 ? "" : "s"}`
            : packs
              ? `${packs} pack${packs === 1 ? "" : "s"} reported · 0 agent-ready tools`
              : "Capability snapshot ready · no agent-ready tools",
          performance: null,
          budgets: snapshotResponse.contracts?.performanceBudgets || null,
          summary,
          sources: Array.isArray(snapshotResponse.sources) ? snapshotResponse.sources : [],
        });
      } catch {
        if (!active) return;
        setNeyviaToolAvailability(emptyNeyviaToolSuiteAvailability("unavailable"));
        setNeyviaProofState({
          connectionState: "unavailable",
          proofLabel: "Proof not connected",
          performance: null,
          budgets: null,
          summary: null,
          sources: [],
        });
      }
    })();
    return () => {
      active = false;
    };
  }, [showNeyviaShellChrome, effectiveSurface]);

  const updateNeyviaShellPreferences = next => {
    const saved = saveNeyviaShellPreferences(next);
    setNeyviaShellPreferences(saved);
    applyNeyviaReduceMotion(Boolean(saved.reduceMotion));
    props.settingsState?.onSetAppearance?.("density", densityForUiPreset(saved.uiPreset));
    props.settingsState?.onSetAppearance?.("detailLevel", saved.detailLevel || "balanced");
    props.settingsState?.onSetAppearance?.("uiPreset", saved.uiPreset);
  };

  const dismissTutorial = () => {
    setTutorialOpen(false);
    updateNeyviaShellPreferences({ ...neyviaShellPreferences, tutorialDismissed: true });
  };

  const cycleTheme = () => {
    const currentIndex = FLUXIO_THEMES.findIndex(theme => theme.id === activeTheme);
    const nextTheme = FLUXIO_THEMES[(currentIndex + 1) % FLUXIO_THEMES.length] || FLUXIO_THEMES[0];
    setActiveTheme(nextTheme.id);
  };

  const createNeyviaConversation = async (kind, options = {}) => {
    try {
      const payload = {
        kind,
        title: options.title || "",
        titleMode: "automatic",
        metadata: options.metadata || {},
      };
      let created;
      if (
        isTauri() ||
        globalThis.__TAURI_INTERNALS__ ||
        globalThis.location?.protocol === "tauri:" ||
        globalThis.location?.hostname === "tauri.localhost"
      ) {
        created = await invoke("dispatch_neyvia_backend_command", {
          command: "create_neyvia_conversation_command",
          payload,
        });
      } else {
        const response = await fetch("/api/backend", {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            command: "create_neyvia_conversation_command",
            payload,
          }),
        });
        const result = await response.json();
        if (!response.ok || !result?.ok) throw new Error(result?.error || "create failed");
        created = result.data || null;
      }
      const activeConversation = created
        ? { ...created, viewMode: "active" }
        : null;
      setSelectedNeyviaConversation(activeConversation);
      onSetSurface?.(kind === "orchestration" ? "builder" : "agent");
      if (kind === "chat" && activeConversation?.conversationId) {
        onRequestAction?.("flow:new-conversation", {
          conversationId: activeConversation.conversationId,
        });
      }
      window.dispatchEvent(new CustomEvent("neyvia:conversation-updated"));
      return activeConversation;
    } catch (error) {
      onRequestAction?.("conversation:error", { message: String(error?.message || error) });
      return null;
    }
  };

  const openNeyviaWorkflow = async workflow => {
    const created = await createNeyviaConversation("orchestration", {
      title: workflow?.name || "Workflow",
      metadata: {
        source: "neyvia-workflow-catalogue",
        workflowId: workflow?.id || "",
        workflowSummary: workflow?.summary || "",
        workflowSteps: asList(workflow?.steps),
      },
    });
    if (created) {
      onRequestAction?.("workflow:opened", {
        conversationId: created.conversationId,
        workflowId: workflow?.id || "",
      });
    }
  };

  const loadEarlierNeyviaConversation = async conversation => {
    const conversationId = String(conversation?.conversationId || "").trim();
    const beforeTurnId = String(
      conversation?.turnPage?.beforeTurnId || ""
    ).trim();
    if (!conversationId || !beforeTurnId) return;
    setSelectedNeyviaConversation(current => (
      current?.conversationId === conversationId
        ? { ...current, conversationPageLoading: true }
        : current
    ));
    try {
      const response = await fetch("/api/backend", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          command: "get_neyvia_conversation_command",
          payload: {
            conversationId,
            turnLimit: 80,
            beforeTurnId,
          },
        }),
      });
      const result = await response.json();
      if (!response.ok || !result?.ok) {
        throw new Error(result?.error || "conversation history unavailable");
      }
      const older = result.data || {};
      setSelectedNeyviaConversation(current => {
        if (current?.conversationId !== conversationId) return current;
        const merged = new Map();
        [...asList(older.turns), ...asList(current.turns)].forEach(turn => {
          const key = String(turn?.turnId || "").trim();
          if (key) merged.set(key, turn);
        });
        return {
          ...current,
          turns: [...merged.values()],
          turnPage: older.turnPage || current.turnPage,
          conversationPageLoading: false,
          conversationError: "",
        };
      });
    } catch (error) {
      setSelectedNeyviaConversation(current => (
        current?.conversationId === conversationId
          ? {
              ...current,
              conversationPageLoading: false,
              conversationError: String(error?.message || error),
            }
          : current
      ));
      onRequestAction?.("conversation:error", {
        message: String(error?.message || error),
      });
    }
  };

  return (
    <div
      className={`fluxos-shell surface-${effectiveSurface}`}
      data-density={appearance?.density || densityForUiPreset(neyviaShellPreferences.uiPreset)}
      data-detail-level={neyviaShellPreferences.detailLevel || appearance?.detailLevel || "balanced"}
      data-theme={activeTheme}
      data-look={appearance?.stylePreset || "agent-os"}
      data-neyvia-shell="true"
      data-neyvia-surface={shellSurfaceToNeyviaId(effectiveSurface) || effectiveSurface}
      data-neyvia-preset={neyviaShellPreferences.uiPreset}
      data-neyvia-appearance={neyviaShellPreferences.appearanceTheme}
      data-neyvia-color-mode={neyviaShellPreferences.colorMode}
      data-neyvia-text-size={neyviaShellPreferences.textSize}
      data-neyvia-compact={neyviaShellPreferences.compactMode ? "true" : "false"}
      data-neyvia-show-labels={neyviaShellPreferences.showLabels ? "true" : "false"}
      data-neyvia-show-tool-names={neyviaShellPreferences.showToolNames ? "true" : "false"}
      data-neyvia-reduce-motion={neyviaShellPreferences.reduceMotion ? "true" : "false"}
      data-reduce-motion={neyviaShellPreferences.reduceMotion ? "true" : "false"}
      data-neyvia-effect-intensity={neyviaShellPreferences.effectIntensity || "balanced"}
      data-neyvia-transparency={neyviaShellPreferences.transparencyLevel || "soft"}
      data-neyvia-focus={neyviaShellPreferences.focusIndicators !== false ? "true" : "false"}
      data-neyvia-focus-indicators={neyviaShellPreferences.focusIndicators !== false ? "true" : "false"}
      style={neyviaShellStyle}
    >
      <a className="neyvia-skip-link" href="#neyvia-main-content">
        Skip to main content
      </a>
      {showContextSidebar ? (
        <NeyviaConversationSidebar
          activeConversationId={selectedNeyviaConversation?.conversationId || ""}
          activeKind={effectiveSurface === "builder" ? "orchestration" : "chat"}
          activeSurface={effectiveSurface}
          onOpenConversation={conversation => {
            setSelectedNeyviaConversation(conversation || null);
            const nextSurface = conversation?.kind === "orchestration" ? "builder" : "agent";
            onSetSurface?.(nextSurface);
          }}
          onRequestAction={requestNeyviaAction}
          onSetSurface={onSetSurface}
        />
      ) : null}

      <main className="fluxos-main" id="neyvia-main-content" tabIndex={-1}>
        <NeyviaMobileConversationPicker
          activeConversationId={selectedNeyviaConversation?.conversationId || ""}
          activeKind={effectiveSurface === "builder" ? "orchestration" : "chat"}
          activeSurface={effectiveSurface}
          onOpenConversation={conversation => {
            setSelectedNeyviaConversation(conversation || null);
            const nextSurface = conversation?.kind === "orchestration" ? "builder" : "agent";
            onSetSurface?.(nextSurface);
          }}
          onRequestAction={requestNeyviaAction}
          onSetSurface={onSetSurface}
        />
        {/*
          Mode one: when a runtime owns the session surface, the visible
          interface adapts to it rather than pretending every provider has the
          same experience. Neyvia's services stay around it, and returning does
          not discard the session.
        */}
        <NeyviaPrimaryRuntimeSurface
          sessionId={selectedNeyviaConversation?.conversationId || selectedRailMissionId || null}
        />
        {renderNeyviaShellChrome ? (
          <>
            <div className="neyvia-shell-chrome" data-neyvia-shell-chrome="true">
              <span className="neyvia-shell-mark">Neyvia</span>
              <NeyviaShellSurfaceTabs
                activeSurface={effectiveSurface}
                onSetSurface={onSetSurface}
                showLabels={neyviaShellPreferences.showLabels !== false}
              />
              <NeyviaModePivot
                activeSurface={effectiveSurface}
                onRequestAction={onRequestAction}
                onSetSurface={onSetSurface}
              />
              <button
                aria-label="Open Neyvia guided tour"
                className="neyvia-tutorial-trigger"
                onClick={() => setTutorialOpen(true)}
                type="button"
              >
                <CircleHelp aria-hidden="true" size={14} />
                <span>Tour</span>
              </button>
            </div>
            <NeyviaToolbarStrip
              onOpenPanel={openNeyviaPanel}
              onRequestAction={onRequestAction}
              onSetSurface={onSetSurface}
              showToolNames={neyviaShellPreferences.showToolNames !== false}
              toolbar={neyviaShellPreferences.toolbar}
            />
            <div className="neyvia-chrome-secondary" data-neyvia-chrome-secondary="true" role="toolbar" aria-label="Neyvia secondary tools">
              <button aria-label="Open command search" onClick={() => setNeyviaOverlayPanel("command")} type="button">
                <Search aria-hidden="true" size={13} /> ⌘K
              </button>
              <button aria-label="Open specialists roster" onClick={() => setNeyviaOverlayPanel("roster")} type="button">
                <Users aria-hidden="true" size={13} /> Specialists
              </button>
              <button aria-label="Open session templates" onClick={() => setNeyviaOverlayPanel("templates")} type="button">
                <LayoutTemplate aria-hidden="true" size={13} /> Templates
              </button>
              <button aria-label="Open judgment cards" onClick={() => setNeyviaOverlayPanel("judgment")} type="button">
                <Scale aria-hidden="true" size={13} /> Judgment
              </button>
              <button aria-label="Open sources and citations" onClick={() => openNeyviaPanel("sources")} type="button">
                <FileText aria-hidden="true" size={13} /> Sources
              </button>
              <button aria-label="Open 3D scene tools" onClick={() => setNeyviaOverlayPanel("scene")} type="button">
                <Boxes aria-hidden="true" size={13} /> 3D / Scene
              </button>
              <button aria-label="Open folders" onClick={() => setNeyviaOverlayPanel("folders")} type="button">
                <FolderOpen aria-hidden="true" size={13} /> Folders
              </button>
              <button aria-label="Open mobile progress surface" onClick={() => onSetSurface?.("phone")} type="button">
                <Smartphone aria-hidden="true" size={13} /> Mobile
              </button>
            </div>
          </>
        ) : null}

        {showSharedTopStrip ? (
          <header className="fluxos-top-strip">
            <div className="fluxos-project-switcher">
              <span>Workspace</span>
              <strong>{currentProjectLabel || "Neyvia control"}</strong>
              {isLiveBackend ? (
                <small>
                  {isLiveLoading
                    ? "connecting to NAS live summary"
                    : `${Number(liveDataStatus?.missionCount || 0)} live mission rows · ${liveDataStatus?.source || "summary"}`}
                </small>
              ) : null}
            </div>
            <div className="fluxos-run-config" aria-label="Execution configuration">
              <button onClick={() => fluxioAction(onRequestAction, "config:provider")} type="button">OpenAI</button>
              <button onClick={() => fluxioAction(onRequestAction, "config:model")} type="button">{modelLabel}</button>
              <button onClick={() => fluxioAction(onRequestAction, "config:effort")} type="button">{selectedEffortLabel || "High"}</button>
              <button onClick={() => fluxioAction(onRequestAction, "config:harness")} type="button">{harnessLabel}</button>
              <button onClick={() => fluxioAction(onRequestAction, "config:autonomy")} type="button">Auto scoped</button>
              <button className="fluxos-theme-cycle" onClick={cycleTheme} type="button">{activeThemeMeta.label}</button>
            </div>
            <div className="fluxos-top-actions">
              <button onClick={onHistory} type="button">History</button>
              <button onClick={() => onSetAgentScene?.(agentScene === "live" ? "run" : "live")} type="button">
                {agentScene === "live" ? "Thread" : "Preview"}
              </button>
              <button className="primary" onClick={onMore} type="button">Command</button>
            </div>
          </header>
        ) : null}

        {effectiveSurface !== "builder" && effectiveSurface !== "agent" ? (
          <FluxioProviderAdmissionTruth
            compact
            liveDataStatus={liveDataStatus}
            routeControls={routeControls}
            selectedHarnessMeta={selectedHarnessMeta}
          />
        ) : null}

        <FluxioSurfaceContent
          {...props}
          onRequestAction={requestNeyviaAction}
          surface={effectiveSurface}
          requestedSurface={surface}
          activeTheme={activeTheme}
          neyviaAvailabilityFilter={neyviaAvailabilityFilter}
          neyviaShellPreferences={neyviaShellPreferences}
          neyviaToolAvailability={neyviaToolAvailability}
          neyviaWorkflowAvailability={neyviaWorkflowAvailability}
          onClearNeyviaConversation={() => setSelectedNeyviaConversation(null)}
          onCreateNeyviaConversation={createNeyviaConversation}
          onLoadEarlierNeyviaConversation={loadEarlierNeyviaConversation}
          onNeyviaAvailabilityFilterChange={setNeyviaAvailabilityFilter}
          onNeyviaShellPreferencesChange={updateNeyviaShellPreferences}
          onOpenNeyviaPanel={openNeyviaPanel}
          onOpenNeyviaWorkflow={openNeyviaWorkflow}
          onSelectTheme={setActiveTheme}
          selectedNeyviaConversation={selectedNeyviaConversation}
          themes={FLUXIO_THEMES}
        />

        {showNeyviaShellChrome &&
        effectiveSurface !== "agent" &&
        !(effectiveSurface === "builder" && !selectedNeyviaConversation?.conversationId) &&
        neyviaShellPreferences.detailLevel !== "minimal" ? (
          <NeyviaProofPerformanceStrip
            budgets={neyviaProofState.budgets}
            connectionState={neyviaProofState.connectionState}
            onExpand={() => openNeyviaPanel("sources")}
            performance={neyviaProofState.performance}
            proofLabel={neyviaProofState.proofLabel}
            sources={neyviaProofState.sources}
            summary={neyviaProofState.summary}
          />
        ) : null}
      </main>

      <NeyviaShellOverlayHost
        availabilityFilter={neyviaAvailabilityFilter}
        judgmentPending={false}
        managedCliPane={neyviaManagedCliPane}
        onAvailabilityFilterChange={setNeyviaAvailabilityFilter}
        onClose={() => {
          setNeyviaOverlayPanel(null);
          setNeyviaPlanContext(null);
        }}
        onCloseSessionPane={closeNeyviaSessionPane}
        onExpandSessionPane={paneId => {
          setNeyviaSessionPaneLayoutOverrides(current => ({ ...current, [paneId]: "fullscreen" }));
          setNeyviaSessionToolPanes(current => ({ ...current, focusedPaneId: paneId }));
        }}
        onFocusSessionPane={paneId => {
          setNeyviaSessionToolPanes(current => ({ ...current, focusedPaneId: paneId }));
        }}
        onOpenPanel={openNeyviaPanel}
        onRequestAction={onRequestAction}
        onRestoreSessionPane={paneId => {
          setNeyviaSessionPaneLayoutOverrides(current => {
            const next = { ...current };
            delete next[paneId];
            return next;
          });
        }}
        onSetSurface={onSetSurface}
        panel={neyviaOverlayPanel}
        planContext={neyviaPlanContext}
        reduceMotion={Boolean(neyviaShellPreferences.reduceMotion)}
        sessionPaneLayout={neyviaShellPreferences.sessionToolPaneLayout || "dock-right"}
        sessionPaneLayoutOverrides={neyviaSessionPaneLayoutOverrides}
        sessionToolPanes={neyviaSessionToolPanes}
        sources={neyviaProofState.sources}
        toolAvailability={neyviaToolAvailability}
      />

      {/*
        One ecosystem host for the whole shell: embedded workspaces (runtime
        windows, PDF/Office readers, Image Playground, previews, marketplace
        apps) and the effective external-runtime composition. Surfaces reach it
        by dispatching neyvia:open-embedded-workspace / neyvia:runtime-invocation
        so a delivered artifact keeps its mission and session lineage wherever
        it is opened from.
      */}
      {/* The route back to the supervisory overview is never a dead end. */}
      {neyviaMissionHandoff ? (
        <div
          className="neyvia-mission-handoff-bar"
          data-neyvia-mission-handoff={neyviaMissionHandoff.missionId}
          role="status"
        >
          <span>
            <strong>{neyviaMissionHandoff.title || neyviaMissionHandoff.missionId}</strong>
            <small>
              {neyviaMissionHandoff.intent === "exercise"
                ? "Exercising a delivered result"
                : neyviaMissionHandoff.timelineEventAt
                  ? `From ${neyviaMissionHandoff.timelineEventAt}`
                  : "Opened from Builder"}
              {neyviaMissionHandoff.runtime?.runtime ? ` · ${neyviaMissionHandoff.runtime.runtime}` : ""}
            </small>
          </span>
          <button
            data-mission-handoff="return"
            onClick={() => {
              onSetSurface?.(neyviaMissionHandoff.returnTo?.surface || "builder");
              clearActiveMissionHandoff();
              setNeyviaMissionHandoff(null);
            }}
            type="button"
          >
            Back to Builder
          </button>
          <button
            aria-label="Dismiss mission context"
            onClick={() => {
              clearActiveMissionHandoff();
              setNeyviaMissionHandoff(null);
            }}
            type="button"
          >
            ×
          </button>
        </div>
      ) : null}

      <NeyviaEcosystemHost
        missionId={neyviaMissionHandoff?.missionId || selectedRailMissionId || null}
        sessionId={selectedNeyviaConversation?.conversationId || selectedRailMissionId || null}
      />

      <NeyviaTutorialCoach
        onComplete={dismissTutorial}
        onDismiss={dismissTutorial}
        open={tutorialOpen}
      />
    </div>
  );
}

export function FluxioReferenceShell(props) {
  return <FluxioAgentOS {...props} />;
}
