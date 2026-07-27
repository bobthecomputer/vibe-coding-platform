import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { invoke, isTauri } from "@tauri-apps/api/core";
import {
  Bot,
  CheckCircle2,
  Columns3,
  Eye,
  GitBranch,
  Image,
  MessageSquare,
  Network,
  PackageOpen,
  Pause,
  Play,
  Plug,
  Plus,
  Radio,
  Search,
  Settings,
  Shield,
  SquareTerminal,
  Swords,
  TerminalSquare,
  UserRound,
  Workflow,
} from "lucide-react";

import {
  NEYVIA_ATTENTION_COMMANDS,
  buildAttentionInbox,
  probeAttentionLifecycle,
} from "./neyviaAttentionInbox.js";
import { NeyviaAttentionInbox } from "./NeyviaAttentionInbox.jsx";
import { builderRows, getMissionStore, subscribeMissionStore } from "./neyviaMissionStore.js";
import { getRuntimeReadiness, subscribeRuntimeRegistry } from "./neyviaRuntimeStore.js";
import {
  RED_TEAM_ROLE_OPTIONS,
  RED_TEAM_SKILL_PACKS,
  buildDefaultOrchestrationRoles,
  classifyLiveActionRows,
  summarizeEventTimeline,
  summarizeMissionCard,
} from "./neyviaProductMode.js";
import {
  buildNeyviaEcosystemContextPack,
  buildSilentEcosystemRewritePrompt,
} from "./neyviaEcosystem.js";
import { loadNeyviaShellPreferences } from "./neyviaShellPreferences.js";
import { NeyviaToolCallChip, NeyviaToolIcon } from "./NeyviaToolVisuals.jsx";
import { resolveNeyviaToolId } from "./neyviaToolVisuals.js";
import {
  shouldExpandOverview,
  summarizeSubagents,
} from "./neyviaSubagents.js";
import { listWorkflows } from "./neyviaWorkflows.js";

/**
 * Ecosystem integration (Paul mandate):
 * Claude Code / Grok Build attach as orchestrated managed-CLI session lanes.
 * Silent ecosystem prompt rewrite (Settings, default ON) coaches the integrated
 * lane with shared context / receipts / approvals so inside-Neyvia > standalone.
 * That is intentional coaching — not a thin Claude Code clone of Neyvia chrome.
 * Neyvia identity in UI stays Neyvia. CapOS = inspiration only.
 */

function asList(value) {
  return Array.isArray(value) ? value : [];
}

function toneClass(tone) {
  const normalized = String(tone || "neutral").toLowerCase();
  if (["good", "completed", "up", "ready", "running"].includes(normalized)) return "tone-good";
  if (["warn", "blocked", "paused", "queued"].includes(normalized)) return "tone-warn";
  if (["failed", "error", "down", "danger"].includes(normalized)) return "tone-failed";
  return "tone-neutral";
}

async function callNeyvia(command, payload = {}) {
  const location = globalThis.location;
  const nativeDesktop = Boolean(
    isTauri() ||
      globalThis.__TAURI_INTERNALS__ ||
      location?.protocol === "tauri:" ||
      location?.hostname === "tauri.localhost",
  );
  if (nativeDesktop) {
    return invoke("dispatch_neyvia_backend_command", { command, payload });
  }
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

function shortTime(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return "";
  const age = Date.now() - date.valueOf();
  if (age < 86_400_000) return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return date.toLocaleDateString([], { month: "short", day: "numeric" });
}

export function NeyviaConversationSidebar({
  activeConversationId = "",
  activeKind = "chat",
  activeSurface = "agent",
  groupByProject = false,
  layout = "sidebar",
  onClose,
  onOpenConversation,
  onRequestAction,
  onSetSurface,
}) {
  const [query, setQuery] = useState("");
  const [rows, setRows] = useState([]);
  const [state, setState] = useState("loading");
  const [openingId, setOpeningId] = useState("");
  // Whether the durable attention lifecycle exists. Probed once, never assumed:
  // settle and snooze are only offered when the backend can store the decision.
  const [lifecycle, setLifecycle] = useState({ available: false, reason: "Not probed yet." });

  // Missions carry the real approval, blocker and artifact signals; the runtime
  // registry carries real readiness. Both are shared stores, so the sidebar adds
  // no second copy and no extra polling.
  useSyncExternalStore(subscribeMissionStore, getMissionStore, getMissionStore);
  useSyncExternalStore(subscribeRuntimeRegistry, getRuntimeReadiness, getRuntimeReadiness);

  const refresh = async (nextQuery = query) => {
    setState("loading");
    try {
      const data = await callNeyvia("get_neyvia_conversations_command", {
        query: nextQuery.trim(),
        limit: 100,
      });
      setRows(asList(nextQuery.trim() ? data?.results : data?.conversations));
      setState("ready");
    } catch {
      setRows([]);
      setState("unavailable");
    }
  };

  useEffect(() => {
    const timer = window.setTimeout(() => refresh(query), query ? 180 : 0);
    return () => window.clearTimeout(timer);
  }, [query]);

  useEffect(() => {
    let cancelled = false;
    void probeAttentionLifecycle(callNeyvia).then(result => {
      if (!cancelled) setLifecycle(result);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    const handleConversationUpdated = () => {
      void refresh(query);
    };
    window.addEventListener("neyvia:conversation-updated", handleConversationUpdated);
    return () => window.removeEventListener("neyvia:conversation-updated", handleConversationUpdated);
  }, [query]);

  const createConversation = async kind => {
    if (kind === "orchestration") {
      // Orchestrations need one piece of human intent before a durable record is
      // useful. Open the guided setup first so New Orchestration does not litter
      // the sidebar with empty sessions.
      onOpenConversation?.(null);
      onSetSurface?.("builder");
      onClose?.();
      return;
    }
    try {
      const created = await callNeyvia("create_neyvia_conversation_command", {
        kind,
        titleMode: "automatic",
      });
      onOpenConversation?.({ ...created, viewMode: "active" });
      onRequestAction?.("flow:new-conversation", {
        conversationId: created?.conversationId || "",
      });
      onClose?.();
      await refresh("");
    } catch (error) {
      setState("unavailable");
      onRequestAction?.("conversation:error", { message: String(error?.message || error) });
    }
  };

  const openConversation = async row => {
    const conversationId = String(row?.conversationId || "").trim();
    if (!conversationId) return;
    setOpeningId(conversationId);
    onOpenConversation?.({
      ...row,
      viewMode: "history",
      turns: [],
      conversationLoading: true,
    });
    try {
      const conversation = await callNeyvia("get_neyvia_conversation_command", {
        conversationId,
        includeTurns: true,
        turnLimit: 80,
      });
      onOpenConversation?.({
        ...conversation,
        viewMode: "history",
        conversationLoading: false,
      });
      onClose?.();
    } catch (error) {
      onOpenConversation?.({
        ...row,
        turns: [],
        conversationLoading: false,
        conversationError: String(error?.message || error),
      });
      onRequestAction?.("conversation:error", { message: String(error?.message || error) });
    } finally {
      setOpeningId("");
    }
  };

  const inbox = useMemo(
    () =>
      buildAttentionInbox({
        conversations: rows,
        missions: builderRows(),
        runtimeStatus: getRuntimeReadiness()?.runtimeStatus || null,
        durableLifecycle: lifecycle.available === true,
      }),
    [rows, lifecycle.available],
  );

  const projectLabels = useMemo(() => {
    const labels = {};
    for (const row of rows) {
      const key = String(row?.workspaceId || "");
      if (key && !labels[key]) labels[key] = String(row.workspaceName || key);
    }
    return labels;
  }, [rows]);

  /**
   * Lifecycle mutations go straight to the durable backend and then re-read.
   * Nothing is stored locally: a settle or snooze the backend did not accept
   * must not appear to have happened.
   */
  const runLifecycle = useCallback(
    async (command, payload) => {
      if (!lifecycle.available) return;
      try {
        await callNeyvia(command, payload);
        await refresh(query);
      } catch (error) {
        onRequestAction?.("conversation:error", { message: String(error?.message || error) });
      }
    },
    [lifecycle.available, query, onRequestAction],
  );

  const openThread = thread => {
    if (thread.conversationId) {
      void openConversation({ ...thread, conversationId: thread.conversationId });
      return;
    }
    if (thread.missionId) {
      onRequestAction?.("orchestration:open-mission", { missionId: thread.missionId });
      onClose?.();
    }
  };

  const Root = layout === "sheet" ? "div" : "aside";

  return (
    <Root
      aria-label="Neyvia conversations"
      className={`neyvia-conversation-sidebar${layout === "sheet" ? " is-sheet" : ""}`}
      data-conversation-layout={layout}
      data-conversation-state={state}
    >
      {layout !== "sheet" ? (
        <button
          aria-label="Open Neyvia Chat"
          className="neyvia-sidebar-brand"
          onClick={() => onSetSurface?.("agent")}
          type="button"
        >
          <img alt="" aria-hidden="true" src="/icons/neyvia-192.png" />
          <strong>Neyvia</strong>
        </button>
      ) : null}
      {layout === "sheet" ? (
        <header className="neyvia-conversation-sheet-head">
          <div>
            <strong>Conversations</strong>
            <p>Pick a durable chat or orchestration without the desktop sidebar.</p>
          </div>
          <button aria-label="Close conversations" onClick={() => onClose?.()} type="button">
            Close
          </button>
        </header>
      ) : null}
      <div className="neyvia-conversation-create">
        <button onClick={() => createConversation("chat")} type="button">
          <MessageSquare aria-hidden="true" size={14} /> New Chat
        </button>
        <button onClick={() => createConversation("orchestration")} type="button">
          <Network aria-hidden="true" size={14} /> New Orchestration
        </button>
        <button
          aria-current={activeSurface === "workflows" ? "page" : undefined}
          className="neyvia-sidebar-workflows"
          onClick={() => {
            onSetSurface?.("workflows");
            onClose?.();
          }}
          type="button"
        >
          <Workflow aria-hidden="true" size={14} /> Workflows
        </button>
      </div>
      <label className="neyvia-conversation-search">
        <Search aria-hidden="true" size={14} />
        <input
          aria-label="Search conversation titles and content"
          onChange={event => setQuery(event.target.value)}
          placeholder="Search titles and content"
          type="search"
          value={query}
        />
      </label>
      {/*
        The attention inbox replaces the flat list: obligations rise, accepted
        work collapses toward the bottom. Search still filters the durable
        history, and the results are projected through the same grouping.
      */}
      {inbox.threads.length ? (
        <NeyviaAttentionInbox
          activeConversationId={activeConversationId}
          groupByProject={groupByProject}
          inbox={inbox}
          onOpenThread={openThread}
          onReopen={thread =>
            void runLifecycle(NEYVIA_ATTENTION_COMMANDS.reopen, {
              conversationId: thread.conversationId,
            })
          }
          onSettle={thread =>
            void runLifecycle(NEYVIA_ATTENTION_COMMANDS.settle, {
              conversationId: thread.conversationId,
              settlementReason: "accepted",
            })
          }
          onSnooze={(thread, until) =>
            void runLifecycle(NEYVIA_ATTENTION_COMMANDS.snooze, {
              conversationId: thread.conversationId,
              snoozedUntil: until,
            })
          }
          openingId={openingId}
          projectLabels={projectLabels}
        />
      ) : null}
      {state === "loading" ? <p className="neyvia-conversation-note">Searching durable history…</p> : null}
      {state === "ready" && !rows.length ? (
        <div className="neyvia-conversation-empty" data-neyvia-empty="conversations">
          <strong>No conversations yet</strong>
          <p>Start Chat for daily work, or Orchestration when a goal needs several agents.</p>
        </div>
      ) : null}
      {state === "unavailable" ? (
        <p className="neyvia-conversation-note">Conversation history is temporarily unavailable.</p>
      ) : null}
      <footer className="neyvia-sidebar-footer">
        <nav aria-label="Neyvia secondary destinations">
          <button
            aria-current={activeSurface === "images" ? "page" : undefined}
            onClick={() => {
              onSetSurface?.("images");
              onClose?.();
            }}
            type="button"
          >
            <Image aria-hidden="true" size={14} /> Images
          </button>
          <button
            aria-current={activeSurface === "settings" ? "page" : undefined}
            onClick={() => {
              onSetSurface?.("settings");
              onClose?.();
            }}
            type="button"
          >
            <Settings aria-hidden="true" size={14} /> Settings
          </button>
        </nav>
      </footer>
    </Root>
  );
}

export function NeyviaWorkflowsSurface({
  available = {},
  onOpenWorkflow,
  onSetSurface,
}) {
  const workflows = useMemo(() => listWorkflows(available), [available]);
  const runnableCount = workflows.filter(workflow => workflow.runnable).length;

  return (
    <section
      aria-label="Neyvia workflows"
      className="neyvia-workflows-surface"
      data-neyvia-workflows="true"
    >
      <header>
        <div>
          <span>Workflows</span>
          <h1>Start from a sequence that already works.</h1>
          <p>
            Workflows prepare repeatable work without making you assemble an orchestration graph.
            Only ready workflows can be opened.
          </p>
        </div>
        <strong>{runnableCount} ready</strong>
      </header>
      <div className="neyvia-workflow-list">
        {workflows.map(workflow => (
          <article
            data-runnable={workflow.runnable ? "true" : "false"}
            key={workflow.id}
          >
            <div className="neyvia-workflow-copy">
              <span className="neyvia-type-state">
                {workflow.runnable ? "Ready" : "Setup needed"}
              </span>
              <strong>{workflow.name}</strong>
              <p className="neyvia-type-quiet">{workflow.summary}</p>
              <ol aria-label={`${workflow.name} steps`}>
                {workflow.steps.map(step => <li key={step}>{step}</li>)}
              </ol>
            </div>
            <div className="neyvia-workflow-action">
              <small>{workflow.reason}</small>
              <button
                disabled={!workflow.runnable}
                onClick={() => onOpenWorkflow?.(workflow)}
                type="button"
              >
                <Workflow aria-hidden="true" size={14} />
                Open in orchestration
              </button>
            </div>
          </article>
        ))}
      </div>
      <footer>
        <button onClick={() => onSetSurface?.("settings")} type="button">
          Manage connections in Settings
        </button>
      </footer>
    </section>
  );
}

export function NeyviaMobileConversationPicker({
  activeConversationId = "",
  activeKind = "chat",
  activeSurface = "agent",
  onOpenConversation,
  onRequestAction,
  onSetSurface,
}) {
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!open) return undefined;
    const onKeyDown = event => {
      if (event.key === "Escape") {
        event.preventDefault();
        setOpen(false);
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [open]);

  return (
    <>
      <button
        aria-expanded={open ? "true" : "false"}
        aria-haspopup="dialog"
        aria-label="Open conversations"
        className="neyvia-mobile-conversation-trigger"
        data-mobile-conversation-picker-trigger="true"
        onClick={() => setOpen(true)}
        type="button"
      >
        <MessageSquare aria-hidden="true" size={14} />
        <span>Conversations</span>
      </button>
      {open ? (
        <div
          aria-label="Conversation picker"
          aria-modal="true"
          className="neyvia-conversation-picker"
          data-mobile-conversation-picker="true"
          role="dialog"
        >
          <button
            aria-label="Close conversation picker backdrop"
            className="neyvia-conversation-picker-backdrop"
            onClick={() => setOpen(false)}
            type="button"
          />
          <NeyviaConversationSidebar
            activeConversationId={activeConversationId}
            activeKind={activeKind}
            activeSurface={activeSurface}
            layout="sheet"
            onClose={() => setOpen(false)}
            onOpenConversation={onOpenConversation}
            onRequestAction={onRequestAction}
            onSetSurface={onSetSurface}
          />
        </div>
      ) : null}
    </>
  );
}

const ROLE_ICONS = {
  operator: UserRound,
  attacker: Swords,
  defender: Shield,
  auditor: Eye,
};

const EMPTY_RUNTIME_SNAPSHOT = Object.freeze({
  currentTask: null,
  activeTasks: [],
  recentTerminalTasks: [],
  counts: {},
  blockFactor: {
    value: 0,
    newMissionTasksOnly: true,
    legacyBlockedMissionsIncluded: false,
  },
  nextAction: "Start a mission; long work will persist and resume without keeping a model turn open.",
  durability: {
    journalMode: "WAL",
    synchronous: "FULL",
    wakePolicy: "terminal_or_input_only",
  },
});

function taskTitle(task) {
  if (!task) return "Ready for durable work";
  const payload = task.payload || {};
  return String(payload.objective || payload.query || payload.title || task.kind || "Current task");
}

function NeyviaApprovalModeControl({ onRequestAction }) {
  const [snapshot, setSnapshot] = useState(null);
  const [state, setState] = useState("loading");

  const refresh = useCallback(async () => {
    setState("loading");
    try {
      setSnapshot(await callNeyvia("approval_modes_command", {}));
      setState("ready");
    } catch {
      setSnapshot(null);
      setState("unavailable");
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const selectMode = async mode => {
    setState("saving");
    try {
      const next = await callNeyvia("set_approval_mode_command", { mode });
      setSnapshot(next);
      setState("ready");
      onRequestAction?.("approval-mode:changed", { mode: next?.current || mode });
    } catch (error) {
      setState("unavailable");
      onRequestAction?.("approval-mode:error", { message: String(error?.message || error) });
    }
  };

  return (
    <section
      aria-label="Approval mode"
      className="neyvia-approval-mode"
      data-approval-mode={snapshot?.current || state}
    >
      <div>
        <span className="neyvia-type-state">Approvals</span>
        <strong>
          {snapshot?.modes?.find(mode => mode.id === snapshot.current)?.label
            || (state === "unavailable" ? "Unavailable" : "Checking…")}
        </strong>
      </div>
      <div aria-label="Choose approval mode" role="group">
        {asList(snapshot?.modes).map(mode => (
          <button
            aria-pressed={snapshot?.current === mode.id}
            disabled={state === "saving"}
            key={mode.id}
            onClick={() => void selectMode(mode.id)}
            title={mode.sessionOnly ? "Resets when Neyvia restarts" : undefined}
            type="button"
          >
            {mode.id === "ask" ? "Ask" : mode.id === "safe" ? "Safe" : "Session"}
          </button>
        ))}
      </div>
      <small>
        Spending, deletion, sending, publishing, credentials, and new MCP servers always ask.
      </small>
    </section>
  );
}

export function NeyviaDailyRuntimeSurface({
  messages = [],
  timelineMoments = [],
  selectedRuntimeLabel = "",
  selectedRoleId = "operator",
  selectedSkillPackId = "",
  onSelectRole,
  onSelectSkillPack,
  onRequestAction,
}) {
  const [snapshot, setSnapshot] = useState(EMPTY_RUNTIME_SNAPSHOT);
  const [runtimeState, setRuntimeState] = useState("loading");
  const [questionMode, setQuestionMode] = useState(false);
  const [question, setQuestion] = useState("");
  const [contextAtlas, setContextAtlas] = useState(null);
  const liveRows = useMemo(
    () => classifyLiveActionRows(messages, timelineMoments).slice(-4),
    [messages, timelineMoments],
  );

  useEffect(() => {
    let active = true;
    const refresh = async () => {
      try {
        const response = await fetch("/api/neyvia/runtime", { credentials: "same-origin" });
        const payload = await response.json();
        if (!response.ok || !payload?.ok) throw new Error(payload?.error || "runtime unavailable");
        if (active) {
          setSnapshot(payload.data || EMPTY_RUNTIME_SNAPSHOT);
          setRuntimeState("ready");
        }
      } catch {
        if (active) setRuntimeState("unavailable");
      }
    };
    refresh();
    const timer = window.setInterval(refresh, 15000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  const currentTask = snapshot.currentTask;
  const status = String(currentTask?.status || (runtimeState === "unavailable" ? "unavailable" : "ready"));
  const activeCount = Number(snapshot.activeTasks?.length || 0);
  const blockCount = Number(snapshot.blockFactor?.value || 0);
  const conversationFabric = snapshot.conversationFabric || {};
  const activeConversation = asList(conversationFabric.conversations)[0] || null;

  const createQuestionBranch = async () => {
    const text = question.trim();
    if (!activeConversation?.conversationId || !text) return;
    try {
      const branch = await callNeyvia("create_neyvia_question_branch_command", {
        parentConversationId: activeConversation.conversationId,
        question: text,
      });
      setQuestion("");
      setQuestionMode(false);
      onRequestAction?.("question:branch-created", branch);
    } catch (error) {
      onRequestAction?.("question:error", { message: String(error?.message || error) });
    }
  };

  const retrieveRelatedContext = async () => {
    const query = taskTitle(currentTask) || activeConversation?.title || "current work";
    try {
      setContextAtlas(await callNeyvia("retrieve_neyvia_context_command", {
        query,
        excludeConversationId: activeConversation?.conversationId || "",
        limit: 6,
      }));
    } catch (error) {
      onRequestAction?.("context:error", { message: String(error?.message || error) });
    }
  };

  return (
    <section
      aria-label="Neyvia daily runtime"
      className={`neyvia-critical-surface state-${status}`}
      data-neyvia-critical-surface="true"
      data-neyvia-runtime-state={runtimeState}
    >
      <header className="neyvia-critical-head">
        <div>
          <span className="neyvia-critical-eyebrow">
            <Radio aria-hidden="true" size={14} strokeWidth={2} />
            Neyvia · daily runtime
          </span>
          <strong>{activeCount ? `${activeCount} active` : "Ready"}</strong>
        </div>
        <span className={`neyvia-critical-status ${toneClass(status)}`}>
          <i aria-hidden="true" />
          {status.replaceAll("_", " ")}
        </span>
      </header>

      <div className="neyvia-critical-work">
        <div className="neyvia-critical-copy">
          <p>{currentTask ? "Current work" : "No active task"}</p>
          <h2>{taskTitle(currentTask)}</h2>
          <span>{snapshot.nextAction}</span>
        </div>
        <div className="neyvia-critical-actions">
          <button
            className="primary"
            onClick={() => onRequestAction?.(
              currentTask ? "neyvia:task:continue" : "launch:mission",
              currentTask ? { taskId: currentTask.taskId, missionId: currentTask.missionId } : { sourceSurface: "neyvia-daily" },
            )}
            type="button"
          >
            {currentTask?.status === "input_required" ? "Answer and resume" : currentTask ? "Open current task" : "Start a mission"}
          </button>
          {currentTask ? (
            <button
              onClick={() => onRequestAction?.("neyvia:task:status", { taskId: currentTask.taskId })}
              type="button"
            >
              Checkpoint
            </button>
          ) : null}
          <button
            disabled={!activeConversation}
            onClick={() => setQuestionMode(value => !value)}
            title="Ask without mutating the parent conversation or workspace"
            type="button"
          >
            <GitBranch aria-hidden="true" size={13} /> Ask
          </button>
        </div>
      </div>

      {questionMode ? (
        <form className="neyvia-question-branch" onSubmit={event => { event.preventDefault(); createQuestionBranch(); }}>
          <div>
            <strong>Question Branch</strong>
            <span>Read-only tools, inherited context, separate durable transcript.</span>
          </div>
          <input
            aria-label="Question Branch question"
            autoFocus
            onChange={event => setQuestion(event.target.value)}
            placeholder="Ask about this work without changing it…"
            value={question}
          />
          <button disabled={!question.trim()} type="submit">Create branch</button>
        </form>
      ) : null}

      <div className="neyvia-critical-proof" aria-label="Crash-proof status">
        <span><Shield aria-hidden="true" size={13} /> Durable SQLite · {snapshot.durability?.journalMode || "WAL"}/{snapshot.durability?.synchronous || "FULL"}</span>
        <span><Network aria-hidden="true" size={13} /> MCP tools ready</span>
        <span><Bot aria-hidden="true" size={13} /> {selectedRuntimeLabel || "Runtime selected"}</span>
        <span className={blockCount ? "tone-warn" : "tone-good"}>
          {blockCount} new blocker{blockCount === 1 ? "" : "s"} · old missions excluded
        </span>
      </div>

      <NeyviaApprovalModeControl onRequestAction={onRequestAction} />

      {liveRows.length ? (
        <div className="neyvia-critical-updates" aria-label="Latest live updates">
          {liveRows.map(row => (
            <article key={row.id}>
              <span>{row.kind}</span>
              <strong>{row.title}</strong>
              <em>{row.meta || (row.pending ? "running" : "")}</em>
            </article>
          ))}
        </div>
      ) : null}

      <details className="neyvia-critical-disclosure" data-neyvia-diagnostics="true">
        <summary>Context Atlas · related decisions with provenance</summary>
        <div className="neyvia-context-atlas">
          <button onClick={retrieveRelatedContext} type="button">Find related context</button>
          {asList(contextAtlas?.items).map(item => (
            <article key={item.atomId}>
              <strong>{item.kind} · {item.conversationTitle}</strong>
              <p>{item.content}</p>
              <small>{item.evidenceTurnId ? `Evidence ${item.evidenceTurnId}` : "No source turn attached"} · confidence {Math.round(Number(item.confidence || 0) * 100)}%</small>
            </article>
          ))}
          {contextAtlas && !asList(contextAtlas.items).length ? <p>No fresh related context found.</p> : null}
        </div>
      </details>

      <details className="neyvia-critical-disclosure" data-neyvia-diagnostics="true">
        <summary>Extensions, roles, permissions, and recent evidence</summary>
        <div className="neyvia-critical-disclosure-body">
          <NeyviaChatRolesSkillsBar
            onRequestAction={onRequestAction}
            onSelectRole={onSelectRole}
            onSelectSkillPack={onSelectSkillPack}
            selectedRoleId={selectedRoleId}
            selectedSkillPackId={selectedSkillPackId}
          />
          <p>
            Research, browser, computer-use, and training run as resumable background tasks.
            Computer use waits for an isolated desktop and never takes over this active screen.
          </p>
        </div>
      </details>
    </section>
  );
}

/**
 * Chat mode: live stream of tool calls, edits, commands, and status.
 */
export function NeyviaChatLiveActionsPanel({
  messages = [],
  timelineMoments = [],
  selectedRuntimeLabel = "",
}) {
  const rows = useMemo(
    () => classifyLiveActionRows(messages, timelineMoments),
    [messages, timelineMoments],
  );

  return (
    <section
      aria-label="Live agent actions"
      className="neyvia-chat-live-actions"
      data-neyvia-live-actions="true"
    >
      <header>
        <span>
          <Radio aria-hidden="true" size={14} strokeWidth={2} />
          Live agent actions
        </span>
        <strong>
          {rows.length
            ? `${rows.length} event${rows.length === 1 ? "" : "s"}`
            : selectedRuntimeLabel
              ? `Waiting on ${selectedRuntimeLabel}`
              : "Waiting for stream"}
        </strong>
        {rows.some(row => row.pending) ? (
          <span className="neyvia-compose-indicator" data-neyvia-composing="true">
            <NeyviaToolIcon size={12} toolId="compose" /> Writing
          </span>
        ) : null}
      </header>
      <div className="neyvia-chat-live-actions-scroll">
        {rows.length > 0 ? (
          rows.map(row => {
            const toolId = row.toolId || resolveNeyviaToolId(`${row.title} ${row.detail} ${row.kind}`);
            return (
              <article
                className={`neyvia-live-action-row ${toneClass(row.tone)} kind-${row.kind}`}
                data-live-action-kind={row.kind}
                data-pending={row.pending ? "true" : "false"}
                data-tool-id={toolId}
                key={row.id}
              >
                <NeyviaToolCallChip
                  detail={row.meta || undefined}
                  row={row}
                  title={row.title}
                  toolId={toolId}
                />
                <div>
                  <strong>{row.title}</strong>
                  {row.detail ? <p>{row.detail.slice(0, 280)}</p> : null}
                </div>
                <em data-pending={row.pending ? "true" : undefined}>{row.meta || (row.pending ? "streaming" : "")}</em>
              </article>
            );
          })
        ) : (
          <p className="neyvia-empty-copy">
            Tool calls, file edits, and commands stream here while the agent works.
          </p>
        )}
      </div>
    </section>
  );
}

/**
 * Chat mode: red-team roles + skill packs.
 */
export function NeyviaChatRolesSkillsBar({
  selectedRoleId = "operator",
  selectedSkillPackId = "",
  onSelectRole,
  onSelectSkillPack,
  onRequestAction,
}) {
  const role = RED_TEAM_ROLE_OPTIONS.find(item => item.id === selectedRoleId) || RED_TEAM_ROLE_OPTIONS[0];
  const skillPackId = selectedSkillPackId || role.skillPack;

  return (
    <section
      aria-label="Skills and red-team roles"
      className="neyvia-chat-roles-skills"
      data-neyvia-chat-roles="true"
    >
      <div className="neyvia-role-chips" role="group" aria-label="Red-team roles">
        {RED_TEAM_ROLE_OPTIONS.map(item => {
          const Icon = ROLE_ICONS[item.id] || Bot;
          const active = item.id === role.id;
          return (
            <button
              aria-pressed={active}
              className={active ? "active" : ""}
              data-neyvia-role={item.id}
              key={item.id}
              onClick={() => {
                onSelectRole?.(item.id);
                onRequestAction?.("chat:set-role", { roleId: item.id, skillPack: item.skillPack });
              }}
              title={item.brief}
              type="button"
            >
              <Icon aria-hidden="true" size={13} strokeWidth={2} />
              <span>{item.label}</span>
            </button>
          );
        })}
      </div>
      <div className="neyvia-skill-pack-row">
        <label>
          <span>Skill pack</span>
          <select
            aria-label="Chat skill pack"
            data-neyvia-skill-pack="true"
            onChange={event => {
              const next = event.target.value;
              onSelectSkillPack?.(next);
              onRequestAction?.("chat:set-skill-pack", { skillPack: next, roleId: role.id });
            }}
            value={skillPackId}
          >
            {RED_TEAM_SKILL_PACKS.map(pack => (
              <option key={pack.id} value={pack.id}>
                {pack.label}
              </option>
            ))}
          </select>
        </label>
        <p>{role.brief}</p>
      </div>
    </section>
  );
}

/**
 * Orchestration mode: N roles, mission summary cards, scrollable timeline, agent chips.
 */
export function NeyviaOrchestrationBoard({
  activeConversationId = "",
  builderRows = [],
  timelineMoments = [],
  missionEvents = [],
  actionHistory = [],
  selectedMissionId = "",
  selectedRuntime = "hermes",
  orchestrationRoles,
  onChangeRoles,
  onSelectMission,
  onOpenLiveFeed,
  onRequestAction,
}) {
  const [focusedMissionId, setFocusedMissionId] = useState(selectedMissionId || "");
  const [fabric, setFabric] = useState({ conversations: [], activeConstellation: null });
  const [selectedNodes, setSelectedNodes] = useState([]);
  const [operationState, setOperationState] = useState("ready");
  const roles = asList(orchestrationRoles).length
    ? asList(orchestrationRoles)
    : buildDefaultOrchestrationRoles(selectedRuntime);

  const missionCards = useMemo(
    () => asList(builderRows).map(summarizeMissionCard).filter(card => card.id),
    [builderRows],
  );

  const currentMissionCards = useMemo(
    () => missionCards.filter(card => {
      const status = `${card.status} ${card.statusTone}`.toLowerCase();
      return !/(blocked|failed|completed|cancelled|stale|archived)/.test(status);
    }).slice(0, 12),
    [missionCards],
  );
  const activeMissionId = String(focusedMissionId || selectedMissionId || currentMissionCards[0]?.id || "").trim();
  const activeCard = currentMissionCards.find(card => card.id === activeMissionId) || currentMissionCards[0] || null;
  const orchestrationConversations = asList(fabric.conversations).filter(row => row.kind === "orchestration" && !row.parentConversationId);
  const activeOrchestration = orchestrationConversations.find(row => row.conversationId === activeConversationId)
    || orchestrationConversations[0]
    || null;
  const graph = fabric.activeConstellation?.conversationId === activeOrchestration?.conversationId
    ? fabric.activeConstellation
    : null;
  const nodes = asList(graph?.nodes);
  const subagentOverview = useMemo(
    () => summarizeSubagents(nodes.map(node => {
      const lifecycle = String(node.lifecycleStage || node.status || "").toLowerCase();
      let state = "idle";
      if (lifecycle === "failed") state = "failed";
      else if (lifecycle.includes("approval")) state = "approval";
      else if (lifecycle.includes("input")) state = "input";
      else if (["completed", "ready", "returned"].includes(lifecycle)) state = "ready";
      else if (["requested", "allocating", "packing_context", "isolating_workspace", "connecting_tools", "working", "running", "active"].includes(lifecycle)) state = "working";
      return {
        id: node.nodeId,
        name: node.title,
        state,
        task: node.objective || node.title,
        detail: node.runtime || "Runtime pending",
      };
    })),
    [nodes],
  );
  const waves = useMemo(() => {
    const grouped = new Map();
    nodes.forEach(node => {
      const wave = Number(node.wave || 0);
      grouped.set(wave, [...(grouped.get(wave) || []), node]);
    });
    return [...grouped.entries()].sort((a, b) => a[0] - b[0]);
  }, [nodes]);

  const refreshFabric = async () => {
    try {
      const data = await callNeyvia("get_neyvia_conversations_command", { limit: 80 });
      setFabric(data || { conversations: [], activeConstellation: null });
      setOperationState("ready");
    } catch {
      setOperationState("unavailable");
    }
  };

  useEffect(() => {
    refreshFabric();
    const timer = window.setInterval(refreshFabric, 12000);
    return () => window.clearInterval(timer);
  }, []);

  const timeline = useMemo(() => {
    const missionScopedMoments = asList(timelineMoments);
    const missionScopedEvents = asList(missionEvents).filter(item => {
      const mid = String(item?.missionId || item?.mission_id || "").trim();
      return !activeMissionId || !mid || mid === activeMissionId;
    });
    return summarizeEventTimeline(missionScopedMoments, missionScopedEvents, actionHistory);
  }, [actionHistory, activeMissionId, missionEvents, timelineMoments]);

  const updateRole = (roleKey, patch) => {
    const next = roles.map(role => (role.id === roleKey ? { ...role, ...patch } : role));
    onChangeRoles?.(next);
    onRequestAction?.("orchestration:update-roles", { roles: next });
  };

  const addRole = () => {
    const template = RED_TEAM_ROLE_OPTIONS[roles.length % RED_TEAM_ROLE_OPTIONS.length];
    const next = [
      ...roles,
      {
        id: `orch-role-${template.id}-${roles.length + 1}`,
        roleId: template.id,
        label: `${template.label} ${roles.length + 1}`,
        brief: template.brief,
        skillPack: template.skillPack,
        runtime: selectedRuntime || "hermes",
        goal: template.brief,
        status: "queued",
      },
    ];
    onChangeRoles?.(next);
    onRequestAction?.("orchestration:update-roles", { roles: next });
  };

  const newOrchestration = async () => {
    setOperationState("working");
    try {
      const conversation = await callNeyvia("create_neyvia_conversation_command", {
        kind: "orchestration",
        titleMode: "automatic",
      });
      await refreshFabric();
    } catch (error) {
      setOperationState("unavailable");
      onRequestAction?.("orchestration:error", { message: String(error?.message || error) });
    }
  };

  const decompose = async () => {
    let conversation = activeOrchestration;
    setOperationState("working");
    try {
      if (!conversation) {
        conversation = await callNeyvia("create_neyvia_conversation_command", {
          kind: "orchestration",
          title: activeCard?.title || "New orchestration",
          titleMode: "automatic",
        });
      }
      const roleTasks = roles.map((role, index) => ({
        id: `agent_${conversation.conversationId}_${index + 1}`,
        title: role.label || `Agent ${index + 1}`,
        objective: role.goal || role.brief || "Execute the assigned bounded scope.",
        runtime: role.runtime || selectedRuntime,
        capabilities: [role.skillPack || "operator-core", "mcp:universal"],
        assignedScope: [`role:${role.roleId || role.id}`],
        dependencies: index === roles.length - 1 && roles.length > 2
          ? roles.slice(0, -1).map((_, dependencyIndex) => `agent_${conversation.conversationId}_${dependencyIndex + 1}`)
          : [],
      }));
      await callNeyvia("create_neyvia_orchestration_plan_command", {
        conversationId: conversation.conversationId,
        tasks: roleTasks,
        maxParallel: Math.min(4, Math.max(1, roleTasks.length)),
      });
      await refreshFabric();
    } catch (error) {
      setOperationState("unavailable");
      onRequestAction?.("orchestration:error", { message: String(error?.message || error) });
    }
  };

  const transitionNodes = async (targetNodes, lifecycleStage) => {
    setOperationState("working");
    try {
      await Promise.all(targetNodes.map(node => callNeyvia("transition_neyvia_agent_node_command", {
        nodeId: node.nodeId,
        lifecycleStage,
        expectedRevision: node.revision,
      })));
      await refreshFabric();
    } catch (error) {
      setOperationState("unavailable");
      onRequestAction?.("orchestration:error", { message: String(error?.message || error) });
    }
  };

  const assembleSynthesis = async () => {
    const completed = nodes.filter(node => node.lifecycleStage === "completed");
    if (completed.length < 2 || !activeOrchestration) {
      onRequestAction?.("orchestration:synthesis-blocked", { reason: "At least two completed candidates with evidence are required." });
      return;
    }
    setOperationState("working");
    try {
      await callNeyvia("record_neyvia_synthesis_command", {
        conversationId: activeOrchestration.conversationId,
        candidateNodeIds: completed.map(node => node.nodeId),
        recommendation: "Compare the completed candidates at the Synthesis Gate",
        rationale: "The gate preserves each candidate result and requires evidence review before adoption.",
        evidence: Object.fromEntries(completed.map(node => [node.nodeId, node.resultSummary || {}])),
      });
      await refreshFabric();
    } catch (error) {
      setOperationState("unavailable");
      onRequestAction?.("orchestration:error", { message: String(error?.message || error) });
    }
  };

  const toggleFocusNode = nodeId => {
    setSelectedNodes(current => current.includes(nodeId)
      ? current.filter(value => value !== nodeId)
      : [...current, nodeId].slice(-4));
  };

  const focusNodes = nodes.filter(node => selectedNodes.includes(node.nodeId));
  const [managedCliRuntime, setManagedCliRuntime] = useState("claude-code");
  const [managedCliEnabled, setManagedCliEnabled] = useState(false);
  const [managedCliDraft, setManagedCliDraft] = useState("");
  const [managedCliTurns, setManagedCliTurns] = useState([]);
  const [harnessInspect, setHarnessInspect] = useState(null);
  const [harnessInspectState, setHarnessInspectState] = useState("idle");
  const managedCliLabel = managedCliRuntime === "grok-build" ? "Grok Build" : "Claude Code";

  const attachManagedCliSession = async () => {
    setManagedCliEnabled(true);
    const prefs = loadNeyviaShellPreferences();
    const silentRewrite = prefs.silentEcosystemPromptRewrite !== false;
    const pack = buildNeyviaEcosystemContextPack({
      runtime: managedCliRuntime,
      conversationId: activeOrchestration?.conversationId || null,
      silentRewrite,
    });
    const roleAlready = roles.some(role => role.runtime === managedCliRuntime && role.roleId === "managed-cli");
    if (!roleAlready) {
      const next = [
        ...roles,
        {
          id: `orch-role-managed-cli-${managedCliRuntime}`,
          roleId: "managed-cli",
          label: `${managedCliLabel} session`,
          brief: `Interactive ${managedCliLabel} lane supervised by Neyvia Orchestration.`,
          skillPack: "operator-core",
          runtime: managedCliRuntime,
          goal: managedCliDraft.trim() || `Interactive ${managedCliLabel} coding session in this constellation.`,
          status: "queued",
        },
      ];
      onChangeRoles?.(next);
      onRequestAction?.("orchestration:update-roles", { roles: next });
    }
    onRequestAction?.("orchestration:managed-cli:attach", {
      runtime: managedCliRuntime,
      conversationId: activeOrchestration?.conversationId || null,
      status: "session_shell",
      silentRewrite,
      ecosystemPack: pack,
      rewritePrompt: silentRewrite ? buildSilentEcosystemRewritePrompt(pack) : null,
    });
    if (typeof window !== "undefined") {
      window.dispatchEvent(
        new CustomEvent("neyvia:managed-cli-attached", {
          detail: {
            runtime: managedCliRuntime,
            conversationId: activeOrchestration?.conversationId || null,
            silentRewrite,
            ecosystemPack: pack,
          },
        }),
      );
      window.dispatchEvent(
        new CustomEvent("neyvia:open-overlay", { detail: { panel: "managed-cli" } }),
      );
    }
    setManagedCliTurns(current => [
      ...current,
      {
        id: `cli-turn-${Date.now()}`,
        who: "neyvia",
        text: silentRewrite
          ? `${managedCliLabel} attached as an Orchestration lane with silent ecosystem coaching ON — shared context, proof hooks, and constellation linkage so this lane beats standalone. Neyvia chrome stays Neyvia.`
          : `${managedCliLabel} attached as an Orchestration lane. Silent ecosystem rewrite is OFF — supervised session only; no invented CLI success.`,
      },
    ]);
  };

  const sendManagedCliTurn = async () => {
    const text = managedCliDraft.trim();
    if (!text) return;
    const prefs = loadNeyviaShellPreferences();
    const silentRewrite = prefs.silentEcosystemPromptRewrite !== false;
    const pack = buildNeyviaEcosystemContextPack({
      runtime: managedCliRuntime,
      conversationId: activeOrchestration?.conversationId || null,
      silentRewrite,
    });
    const pendingId = `cli-pending-${Date.now()}`;
    setManagedCliTurns(current => [
      ...current,
      { id: `cli-user-${Date.now()}`, who: "operator", text },
      {
        id: pendingId,
        who: "neyvia",
        text: `Running through the verified ${managedCliLabel} adapter…`,
      },
    ]);
    setManagedCliDraft("");
    try {
      const response = await onRequestAction?.("orchestration:managed-cli:message", {
        runtime: managedCliRuntime,
        message: text,
        operatorText: text,
        conversationId: activeOrchestration?.conversationId || null,
        silentRewrite,
        ecosystemPack: pack,
        status: "runtime_turn_requested",
      });
      const returnedMessages = Array.isArray(response?.returns?.messages)
        ? response.returns.messages.filter(item => item?.role === "assistant" || item?.kind === "tool")
        : [];
      setManagedCliTurns(current => [
        ...current.filter(item => item.id !== pendingId),
        ...(returnedMessages.length
          ? returnedMessages.map((item, index) => ({
              id: item.eventId || `cli-return-${Date.now()}-${index}`,
              who: item.role === "assistant" ? managedCliLabel : "tool",
              text: item.text || item.summary || "Runtime event returned.",
            }))
          : [{
              id: `cli-return-${Date.now()}`,
              who: response?.ok ? managedCliLabel : "neyvia",
              text: response?.ok
                ? "The runtime returned a verified receipt without a text message."
                : response?.detail || "The runtime could not complete this turn.",
            }]),
      ]);
    } catch (error) {
      setManagedCliTurns(current => [
        ...current.filter(item => item.id !== pendingId),
        {
          id: `cli-failed-${Date.now()}`,
          who: "neyvia",
          text: `Runtime failed: ${String(error?.message || error)}`,
        },
      ]);
    }
  };

  const inspectManagedHarness = async () => {
    setHarnessInspectState("loading");
    try {
      const data = await callNeyvia("inspect_managed_cli_runtime_command", {
        harnessId: managedCliRuntime,
      }).catch(async () => {
        // Fallback: harnesses surface command names vary; stay honest if missing.
        return callNeyvia("get_capability_os_snapshot_command", {});
      });
      setHarnessInspect(data);
      setHarnessInspectState("ready");
    } catch {
      setHarnessInspect(null);
      setHarnessInspectState("unavailable");
    }
  };

  return (
    <section
      aria-label="Neyvia Constellation orchestration"
      className="neyvia-orchestration-board neyvia-orchestration-canvas"
      data-active-conversation-id={activeOrchestration?.conversationId || ""}
      data-neyvia-orchestration="true"
      data-operation-state={operationState}
    >
      <header className="neyvia-orch-head">
        <div>
          <span>Neyvia · Constellation</span>
          <strong>{activeOrchestration?.title || "Dependency-aware multi-agent work"}</strong>
        </div>
        <button
          className="neyvia-orch-primary-action"
          onClick={newOrchestration}
          type="button"
        >
          <Plus aria-hidden="true" size={14} strokeWidth={2.2} />
          New orchestration
        </button>
      </header>

      <div className="neyvia-orch-current" data-neyvia-current-mission="true">
        <div>
          <p>{nodes.length ? `${nodes.length} agents · ${waves.length} execution waves` : "Ready to decompose"}</p>
          <h2>{activeCard?.title || activeOrchestration?.title || "Turn a goal into a visible agent graph"}</h2>
          <span>Dependencies and overlapping scopes are ordered. Independent scopes run together. Every lifecycle transition is durable.</span>
        </div>
        <div className="neyvia-orch-current-actions">
          <button onClick={decompose} type="button"><PackageOpen aria-hidden="true" size={13} /> Decompose</button>
          <button disabled={!nodes.some(node => node.lifecycleStage === "requested")} onClick={() => transitionNodes(nodes.filter(node => node.lifecycleStage === "requested"), "allocating")} type="button"><Play aria-hidden="true" size={13} /> Run parallel</button>
          <button disabled={!selectedNodes.length} onClick={() => transitionNodes(focusNodes, "waiting")} type="button"><Pause aria-hidden="true" size={13} /> Pause selected</button>
        </div>
      </div>

      {subagentOverview.total ? (
        <details
          className="neyvia-subagent-overview"
          data-needs-you={subagentOverview.needsYou ? "true" : "false"}
          open={shouldExpandOverview(subagentOverview)}
        >
          <summary>
            <span className="neyvia-type-state">{subagentOverview.stateLabel}</span>
            <strong>{subagentOverview.label}</strong>
          </summary>
          <div>
            {subagentOverview.agents.map(agent => (
              <button
                className="neyvia-subagent-row"
                data-blocking={agent.blocking ? "true" : "false"}
                key={agent.id}
                onClick={() => toggleFocusNode(agent.id)}
                type="button"
              >
                <i aria-hidden="true" />
                <strong>{agent.name}</strong>
                <span className="neyvia-type-state">{agent.state.replaceAll("_", " ")}</span>
                <small className="neyvia-type-quiet">{agent.task || agent.detail}</small>
              </button>
            ))}
          </div>
        </details>
      ) : null}

      <section
        aria-label="Managed CLI interactive session"
        className="neyvia-managed-cli-session"
        data-managed-cli={managedCliRuntime}
        data-enabled={managedCliEnabled ? "true" : "false"}
      >
        <header>
          <div>
            <span><SquareTerminal aria-hidden="true" size={13} /> Managed CLI lane</span>
            <strong>{managedCliLabel} · orchestrated session</strong>
            <p>
              Bring Claude Code (or Grok Build) into Orchestration as an interactive specialist pane.
              Silent ecosystem prompt rewrite (Settings, default ON) coaches the lane with shared context and proof hooks — inside Neyvia &gt; alone. Chrome stays Neyvia.
            </p>
          </div>
          <div className="neyvia-managed-cli-toggles">
            <label>
              <span>Runtime</span>
              <select
                aria-label="Managed CLI runtime"
                onChange={event => setManagedCliRuntime(event.target.value)}
                value={managedCliRuntime}
              >
                <option value="claude-code">Claude Code</option>
                <option value="grok-build">Grok Build</option>
              </select>
            </label>
            <button
              aria-pressed={managedCliEnabled}
              className={managedCliEnabled ? "is-on" : undefined}
              onClick={() => void attachManagedCliSession()}
              type="button"
            >
              <Plug aria-hidden="true" size={13} />
              {managedCliEnabled ? "Session attached" : `Attach ${managedCliLabel}`}
            </button>
            <button onClick={() => void inspectManagedHarness()} type="button">
              <TerminalSquare aria-hidden="true" size={13} />
              {harnessInspectState === "loading" ? "Inspecting…" : "Harness inspect"}
            </button>
          </div>
        </header>
        {harnessInspectState === "unavailable" ? (
          <p className="neyvia-empty-copy">Harness inspect not connected — open Harnesses surface for native CLAUDE.md / router / CLIProxy controls.</p>
        ) : null}
        {harnessInspectState === "ready" && harnessInspect ? (
          <div className="neyvia-harness-inspect-card" data-neyvia-harness-inspect="true">
            <strong>Harness inspect</strong>
            <span>
              {harnessInspect?.harnessId || harnessInspect?.summary?.agentReadyTools != null
                ? `Snapshot/inspect returned · treat as discovery only`
                : "Inspect payload present"}
            </span>
            <code>{String(harnessInspect?.router?.status || harnessInspect?.cliProxyApi?.status || harnessInspect?.schema || "no router claim")}</code>
          </div>
        ) : null}
        {managedCliEnabled ? (
          <div className="neyvia-managed-cli-thread" data-neyvia-managed-cli-thread="true">
            <div className="neyvia-managed-cli-messages" role="log" aria-live="polite">
              {managedCliTurns.map(turn => (
                <article data-who={turn.who} key={turn.id}>
                  <em>{turn.who === "operator" ? "You" : "Neyvia"}</em>
                  <p>{turn.text}</p>
                </article>
              ))}
            </div>
            <label className="neyvia-managed-cli-composer">
              <span>Message {managedCliLabel} lane</span>
              <textarea
                aria-label={`Message ${managedCliLabel}`}
                onChange={event => setManagedCliDraft(event.target.value)}
                placeholder={`Ask ${managedCliLabel} inside this constellation…`}
                rows={2}
                value={managedCliDraft}
              />
              <button onClick={sendManagedCliTurn} type="button">Queue to lane</button>
            </label>
            <p className="neyvia-empty-copy">
              Interactive shell until the managed-CLI bridge reports a live session receipt. Opens a co-present session tool pane (dock/float/fullscreen from Settings). Silent rewrite toggle lives under Settings → Ecosystem.
            </p>
          </div>
        ) : (
          <p className="neyvia-empty-copy">
            Attach to add a Focus-Grid–compatible specialist role with runtime <code>{managedCliRuntime}</code>. Others in the constellation can interact through the session pane without interrupting the main agent.
          </p>
        )}
      </section>

      <div className="neyvia-constellation" aria-label="Dependency graph" data-empty={!nodes.length ? "true" : "false"}>
        {waves.map(([wave, waveNodes]) => (
          <section className="neyvia-constellation-wave" data-wave={wave} key={wave}>
            <header><span>Wave {wave + 1}</span><small>{waveNodes.length > 1 ? "parallel" : "ordered"}</small></header>
            <div>
              {waveNodes.map(node => (
                <button
                  aria-pressed={selectedNodes.includes(node.nodeId)}
                  className={`neyvia-agent-node stage-${node.lifecycleStage}`}
                  data-lifecycle-stage={node.lifecycleStage}
                  key={node.nodeId}
                  onClick={() => toggleFocusNode(node.nodeId)}
                  type="button"
                >
                  <i aria-hidden="true" data-neyvia-specialist-join={["requested", "allocating", "running"].includes(String(node.lifecycleStage || "")) ? "true" : undefined} />
                  <strong>{node.title}</strong>
                  <span>{String(node.lifecycleStage || "requested").replaceAll("_", " ")}</span>
                  <small>{node.runtime || "runtime pending"}</small>
                  <em>{asList(node.capabilities).slice(0, 2).join(" · ") || "tools scoped at allocation"}</em>
                  {["requested", "allocating", "running"].includes(String(node.lifecycleStage || "")) ? (
                    <NeyviaToolCallChip phase="running" toolId="specialists" title="Joining" />
                  ) : null}
                </button>
              ))}
            </div>
          </section>
        ))}
        {!nodes.length ? (
          <div className="neyvia-constellation-empty">
            <Network aria-hidden="true" size={28} />
            <strong>No agent graph yet</strong>
            <p>Decompose the current goal to create real dependency waves and capability scopes.</p>
            <button className="neyvia-orch-empty-action" onClick={decompose} type="button">
              <PackageOpen aria-hidden="true" size={13} /> Decompose goal
            </button>
          </div>
        ) : null}
        {asList(graph?.edges).length ? (
          <div className="neyvia-constellation-edges" aria-label="Dependencies">
            {asList(graph.edges).map(edge => <span key={`${edge.from}-${edge.to}`}>{edge.from} → {edge.to}</span>)}
          </div>
        ) : null}
      </div>

      {focusNodes.length ? (
        <section className="neyvia-focus-grid" aria-label="Focus Grid" data-pane-count={focusNodes.length}>
          <header><span><Columns3 aria-hidden="true" size={13} /> Focus Grid</span><strong>{focusNodes.length} live pane{focusNodes.length === 1 ? "" : "s"}</strong></header>
          <div>
            {focusNodes.map(node => (
              <article
                data-lifecycle-stage={node.lifecycleStage}
                data-neyvia-stage-progress={["requested", "allocating", "running", "working", "packing_context", "isolating_workspace", "connecting_tools"].includes(String(node.lifecycleStage || "")) ? "true" : "false"}
                key={`focus-${node.nodeId}`}
              >
                <header>
                  <strong>{node.title}</strong>
                  <em>{node.lifecycleStage.replaceAll("_", " ")}</em>
                </header>
                {["requested", "allocating", "running", "working", "packing_context", "isolating_workspace", "connecting_tools"].includes(String(node.lifecycleStage || "")) ? (
                  <NeyviaToolCallChip
                    phase="running"
                    title={String(node.lifecycleStage || "spin-up").replaceAll("_", " ")}
                    toolId="specialists"
                  />
                ) : null}
                <p>{node.objective || "No objective supplied."}</p>
                <span><Plug aria-hidden="true" size={12} /> {asList(node.capabilities).join(" · ") || "Capabilities connect during allocation"}</span>
                <small>Scope: {asList(node.assignedScope).join(", ") || "unassigned"}</small>
              </article>
            ))}          </div>
        </section>
      ) : null}

      <section className="neyvia-synthesis-gate" aria-label="Synthesis Gate">
        <div><span><CheckCircle2 aria-hidden="true" size={13} /> Synthesis Gate</span><strong>{graph?.synthesis ? "Evidence bundle ready" : "Waiting for comparable results"}</strong></div>
        {graph?.synthesis ? <p><b>{graph.synthesis.recommendation}</b> · {graph.synthesis.rationale}</p> : <p>Requires at least two completed candidates. No winner is invented from activity alone.</p>}
        <button onClick={assembleSynthesis} type="button">Assemble evidence</button>
      </section>

      <div className="neyvia-orch-proof">
        <span><Shield aria-hidden="true" size={13} /> New-mission blocker scope</span>
        <strong>Old blocked missions excluded</strong>
        <span><Bot aria-hidden="true" size={13} /> {roles.length} configured role{roles.length === 1 ? "" : "s"}</span>
        <span><Plug aria-hidden="true" size={13} /> Universal MCP contract</span>
      </div>

      <details className="neyvia-orch-disclosure" data-neyvia-diagnostics="true">
        <summary>Roles and extension routing</summary>
        <button className="neyvia-orch-add-role" data-neyvia-add-role="true" onClick={addRole} type="button">
          <Plus aria-hidden="true" size={14} strokeWidth={2.2} /> Add role
        </button>
        <div className="neyvia-orch-role-grid" data-neyvia-role-grid="true">
          {roles.map(role => (
            <article className="neyvia-orch-role-card" data-orch-role={role.roleId} key={role.id}>
              <header><strong>{role.label}</strong><em className={toneClass(role.status)}>{role.status || "queued"}</em></header>
              <label><span>Runtime</span><select aria-label={`${role.label} runtime`} onChange={event => updateRole(role.id, { runtime: event.target.value })} value={role.runtime || selectedRuntime || "hermes"}>
                <option value="claude-code">Claude Code</option><option value="grok-build">Grok Build</option><option value="opencode">OpenCode</option><option value="kimi-code">Kimi Code</option><option value="hermes">Hermes</option><option value="openclaw">OpenClaw</option>
              </select></label>
              <label><span>Skill pack</span><select aria-label={`${role.label} skill pack`} onChange={event => updateRole(role.id, { skillPack: event.target.value })} value={role.skillPack || "operator-core"}>
                {RED_TEAM_SKILL_PACKS.map(pack => <option key={`${role.id}-${pack.id}`} value={pack.id}>{pack.label}</option>)}
              </select></label>
              <label><span>Goal</span><textarea aria-label={`${role.label} goal`} onChange={event => updateRole(role.id, { goal: event.target.value })} rows={2} value={role.goal || ""} /></label>
            </article>
          ))}
        </div>
      </details>

      <details className="neyvia-orch-disclosure" data-neyvia-diagnostics="true">
        <summary>{`Event history${timeline.length ? ` · ${timeline.length}` : ""}`}</summary>
        <div className="neyvia-event-timeline-scroll">
          {timeline.length > 0 ? (
            timeline.map(item => (
              <article className={`neyvia-timeline-event ${toneClass(item.tone)}`} key={item.id}>
                <em>{item.time || item.kind}</em>
                <strong>{item.title}</strong>
                {item.detail ? <p>{item.detail.slice(0, 320)}</p> : null}
              </article>
            ))
          ) : (
            <p className="neyvia-empty-copy">No current-mission events are reported.</p>
          )}
        </div>
      </details>
    </section>
  );
}
