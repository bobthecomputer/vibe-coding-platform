/**
 * Neyvia attention inbox.
 *
 * The sidebar is not a list of chats. It is the user's set of open mental
 * obligations, ordered so that what needs them rises and what has been accepted
 * visibly leaves without being lost.
 *
 * Five states, in attention order:
 *
 *   needs-action     Something is blocked on this person: an approval, an
 *                    answer, a failed verification, an unavailable runtime, a
 *                    security or policy decision.
 *   active           Work is genuinely moving: running, delegated, waiting on a
 *                    runtime or an external system, or paused but resumable.
 *   ready-for-review Work finished but has not been accepted: a delivered
 *                    artifact, a ready PR, verification evidence to look at.
 *   quiet            Deliberately not asking for attention: snoozed until a time
 *                    or an event, or waiting without needing anyone.
 *   settled          Accepted or intentionally closed. Collapsed toward the
 *                    bottom, still searchable, still openable by durable link.
 *
 * Two rules this module exists to enforce:
 *
 *   1. A runtime reporting "completed" never settles a thread. Completion is
 *      `ready-for-review`. Settlement requires an explicit acceptance recorded
 *      by the backend (`settledAt` / `settledBy`).
 *   2. Blocking approvals, security decisions and verification failures are
 *      never hidden by a snooze. They escape `quiet` and return to
 *      `needs-action`.
 *
 * Truthfulness: every thread records how its state was decided. `durable` means
 * the backend supplied the lifecycle fields. `derived` means this projection
 * inferred a state from real mission/conversation signals because the durable
 * attention fields do not exist yet. Nothing is invented in either mode, and
 * controls that would require durable persistence stay unavailable while the
 * inbox is `derived`.
 */

export const NEYVIA_ATTENTION_INBOX_SCHEMA = "neyvia.attention.inbox.v1";

/* ------------------------------------------------------------------ states */

export const NEYVIA_ATTENTION_STATES = Object.freeze([
  Object.freeze({
    id: "needs-action",
    label: "Needs action",
    order: 0,
    tone: "blocked",
    detail: "Blocked on you. Nothing moves until you decide.",
  }),
  Object.freeze({
    id: "active",
    label: "Active",
    order: 1,
    tone: "running",
    detail: "Work is moving. No decision required right now.",
  }),
  Object.freeze({
    id: "ready-for-review",
    label: "Ready for review",
    order: 2,
    tone: "review",
    detail: "Finished but not accepted. Accepting it settles the thread.",
  }),
  Object.freeze({
    id: "quiet",
    label: "Quiet",
    order: 3,
    tone: "quiet",
    detail: "Deliberately not asking for attention.",
  }),
  Object.freeze({
    id: "settled",
    label: "Settled",
    order: 4,
    tone: "settled",
    detail: "Accepted or closed. Still searchable and recoverable.",
  }),
]);

const STATE_BY_ID = new Map(NEYVIA_ATTENTION_STATES.map(item => [item.id, item]));

export function attentionStateMeta(id) {
  return STATE_BY_ID.get(String(id || "")) || null;
}

export function normalizeAttentionState(value) {
  const id = String(value || "").trim();
  return STATE_BY_ID.has(id) ? id : "active";
}

/* ----------------------------------------------------------------- reasons */

/**
 * Why a thread sits where it does. `blocking` reasons are the ones that
 * outrank a snooze — they are the user's responsibility, not a notification.
 */
export const NEYVIA_ATTENTION_REASONS = Object.freeze({
  "approval-required": Object.freeze({
    id: "approval-required",
    state: "needs-action",
    label: "Approval required",
    blocking: true,
  }),
  "answer-required": Object.freeze({
    id: "answer-required",
    state: "needs-action",
    label: "Answer required",
    blocking: true,
  }),
  "verification-failed": Object.freeze({
    id: "verification-failed",
    state: "needs-action",
    label: "Verification failed",
    blocking: true,
  }),
  "runtime-unavailable": Object.freeze({
    id: "runtime-unavailable",
    state: "needs-action",
    label: "Runtime unavailable",
    blocking: true,
  }),
  "security-decision": Object.freeze({
    id: "security-decision",
    state: "needs-action",
    label: "Security or policy decision",
    blocking: true,
  }),
  running: Object.freeze({ id: "running", state: "active", label: "Running", blocking: false }),
  delegated: Object.freeze({ id: "delegated", state: "active", label: "Delegated", blocking: false }),
  "waiting-runtime": Object.freeze({
    id: "waiting-runtime",
    state: "active",
    label: "Waiting on a runtime",
    blocking: false,
  }),
  "waiting-external": Object.freeze({
    id: "waiting-external",
    state: "active",
    label: "Waiting on an external system",
    blocking: false,
  }),
  "paused-resumable": Object.freeze({
    id: "paused-resumable",
    state: "active",
    label: "Paused but resumable",
    blocking: false,
  }),
  "work-complete-unaccepted": Object.freeze({
    id: "work-complete-unaccepted",
    state: "ready-for-review",
    label: "Completed, not accepted",
    blocking: false,
  }),
  "artifact-delivered": Object.freeze({
    id: "artifact-delivered",
    state: "ready-for-review",
    label: "Artifact delivered",
    blocking: false,
  }),
  "pr-ready": Object.freeze({
    id: "pr-ready",
    state: "ready-for-review",
    label: "PR ready",
    blocking: false,
  }),
  "evidence-ready": Object.freeze({
    id: "evidence-ready",
    state: "ready-for-review",
    label: "Evidence ready",
    blocking: false,
  }),
  snoozed: Object.freeze({ id: "snoozed", state: "quiet", label: "Snoozed", blocking: false }),
  "waiting-no-attention": Object.freeze({
    id: "waiting-no-attention",
    state: "quiet",
    label: "Waiting, no attention needed",
    blocking: false,
  }),
  accepted: Object.freeze({ id: "accepted", state: "settled", label: "Accepted", blocking: false }),
  closed: Object.freeze({ id: "closed", state: "settled", label: "Closed", blocking: false }),
});

export function attentionReasonMeta(id) {
  return NEYVIA_ATTENTION_REASONS[String(id || "")] || null;
}

export function isBlockingReason(id) {
  return attentionReasonMeta(id)?.blocking === true;
}

/* ------------------------------------------------------------------ helpers */

function asList(value) {
  return Array.isArray(value) ? value : [];
}

function asRecord(value) {
  return value && typeof value === "object" && !Array.isArray(value) ? value : {};
}

function text(value, fallback = "") {
  const out = String(value ?? "").trim();
  return out || fallback;
}

function timeValue(value) {
  if (!value) return 0;
  const parsed = new Date(value).getTime();
  return Number.isNaN(parsed) ? 0 : parsed;
}

const TERMINAL_STATUSES = new Set(["completed", "done", "failed", "stopped", "cancelled", "canceled"]);
const RUNNING_STATUSES = new Set(["running", "active", "launching", "executing"]);
const BLOCKED_STATUSES = new Set(["blocked", "needs_approval", "verification_failed", "awaiting_input"]);

/* -------------------------------------------------------------- projection */

/**
 * Project one thread.
 *
 * `conversation` is the durable conversation row. `mission` is the shared
 * Builder projection for the same work when there is one — that is where the
 * real approval, blocker and artifact counts live today. `runtimeStatus` is the
 * readiness map, used only to report a runtime the backend says is unavailable.
 */
export function projectAttentionThread({
  conversation = null,
  mission = null,
  runtimeStatus = null,
  now = Date.now(),
} = {}) {
  const row = asRecord(conversation);
  const task = asRecord(mission);
  const threadId = text(row.conversationId || task.missionId);
  if (!threadId) return null;

  // Durable lifecycle fields, when the backend provides them.
  const durableState = text(row.attentionState);
  const settledAt = text(row.settledAt);
  const snoozedUntil = text(row.snoozedUntil);
  const hasDurableLifecycle = Boolean(durableState || settledAt || snoozedUntil);

  const reasons = [];
  const add = id => {
    if (attentionReasonMeta(id) && !reasons.includes(id)) reasons.push(id);
  };

  /* --- signals that block the user ------------------------------------- */

  const approvals = Number(task.approvals || row.pendingApprovalCount || 0);
  const blockers = Number(task.blockers || row.verificationFailureCount || 0);
  if (approvals > 0 || row.hasBlockingApproval === true) add("approval-required");
  if (blockers > 0 || row.hasVerificationFailure === true) add("verification-failed");
  if (row.awaitingUserAnswer === true) add("answer-required");
  if (row.securityDecisionPending === true) add("security-decision");

  const runtimeId = text(task.responsible || row.runtime).toLowerCase();
  if (runtimeId && runtimeStatus && runtimeStatus[runtimeId]?.available === false) {
    add("runtime-unavailable");
  }

  /* --- movement --------------------------------------------------------- */

  const status = text(task.status || row.status).toLowerCase();
  const terminal = task.terminal === true || TERMINAL_STATUSES.has(status);
  if (!terminal) {
    if (RUNNING_STATUSES.has(status)) add("running");
    if (text(task.responsible)) add("delegated");
    if (status === "queued" || status === "waiting") add("waiting-runtime");
    if (status === "paused" || status === "suspended") add("paused-resumable");
  }

  /* --- finished but not accepted ---------------------------------------- */

  const artifactCount = Number(task.artifactCount || 0);
  if (terminal && !settledAt) {
    // A runtime saying "completed" is not acceptance. It is a review request.
    add("work-complete-unaccepted");
    if (artifactCount > 0) add("artifact-delivered");
  }
  if (text(row.pullRequest?.state || row.pullRequest?.url)) add("pr-ready");
  if (row.hasVerificationEvidence === true) add("evidence-ready");

  /* --- resolution ------------------------------------------------------- */

  const blockingReasons = reasons.filter(isBlockingReason);
  const snoozeActive = Boolean(snoozedUntil) && timeValue(snoozedUntil) > now;

  let state;
  let settlementBlockedBySnooze = false;
  if (blockingReasons.length) {
    // Blocking obligations escape a snooze. They are never hidden.
    state = "needs-action";
    settlementBlockedBySnooze = snoozeActive;
  } else if (settledAt) {
    state = "settled";
    add(text(row.settlementReason) === "closed" ? "closed" : "accepted");
  } else if (snoozeActive) {
    state = "quiet";
    add("snoozed");
  } else if (durableState) {
    state = normalizeAttentionState(durableState);
  } else if (reasons.some(id => attentionReasonMeta(id)?.state === "ready-for-review")) {
    state = "ready-for-review";
  } else if (reasons.some(id => attentionReasonMeta(id)?.state === "active")) {
    state = "active";
  } else if (BLOCKED_STATUSES.has(status)) {
    state = "needs-action";
    add("approval-required");
  } else {
    // No signal at all: a conversation nobody is waiting on.
    state = "quiet";
    add("waiting-no-attention");
  }

  const lastActivityAt = text(
    row.lastMeaningfulActivityAt || task.lastEventAt || row.updatedAt || row.createdAt,
  );

  return Object.freeze({
    schema: NEYVIA_ATTENTION_INBOX_SCHEMA,
    threadId,
    conversationId: text(row.conversationId) || null,
    missionId: text(task.missionId || row.missionId) || null,
    kind: text(row.kind, task.missionId ? "orchestration" : "chat"),
    title: text(row.title || task.title, "New conversation"),
    attentionState: state,
    reasons: Object.freeze(reasons),
    blockingReasons: Object.freeze(blockingReasons),
    /** True when a blocking obligation overrode an active snooze. */
    escapedSnooze: settlementBlockedBySnooze,
    snoozedUntil: snoozedUntil || null,
    snoozeReason: text(row.snoozeReason) || null,
    settledAt: settledAt || null,
    settledBy: text(row.settledBy) || null,
    settlementReason: text(row.settlementReason) || null,
    /** workspaceId is the real grouping key today; projectId when supplied. */
    projectId: text(row.projectId) || null,
    workspaceId: text(row.workspaceId || task.workspaceId) || null,
    branch: text(row.branch) || null,
    pullRequest: row.pullRequest && typeof row.pullRequest === "object" ? row.pullRequest : null,
    unreadMeaningfulChanges: Number(row.unreadMeaningfulChanges || 0),
    lastMeaningfulActivityAt: lastActivityAt || null,
    lastActivitySummary: text(task.lastEventSummary || row.lastActivitySummary) || null,
    nextWakeCondition: text(row.nextWakeCondition) || null,
    artifactCount,
    approvals,
    blockers,
    progress: Number.isFinite(Number(task.progress)) ? Number(task.progress) : null,
    /** How this classification was reached. */
    derivation: hasDurableLifecycle ? "durable" : "derived",
  });
}

/* ----------------------------------------------------------------- ordering */

/**
 * Within a group: blocking first, then most recently meaningful. Settled sorts
 * newest-accepted first so the most recent completion is the easiest to recover.
 */
export function compareAttentionThreads(left, right) {
  const blockingDelta = right.blockingReasons.length - left.blockingReasons.length;
  if (blockingDelta) return blockingDelta;
  const unreadDelta = right.unreadMeaningfulChanges - left.unreadMeaningfulChanges;
  if (unreadDelta) return unreadDelta;
  const leftAt = timeValue(left.settledAt || left.lastMeaningfulActivityAt);
  const rightAt = timeValue(right.settledAt || right.lastMeaningfulActivityAt);
  if (leftAt !== rightAt) return rightAt - leftAt;
  return String(left.title).localeCompare(String(right.title));
}

/* -------------------------------------------------------------------- inbox */

/**
 * Build the whole inbox.
 *
 * `capabilities.durableLifecycle` tells the UI whether settle/snooze can be
 * offered at all. When false, the grouping is still real — it is derived from
 * live mission and conversation signals — but nothing pretends the user's
 * decisions can be stored yet.
 */
export function buildAttentionInbox({
  conversations = [],
  missions = [],
  runtimeStatus = null,
  now = Date.now(),
  durableLifecycle = false,
} = {}) {
  const missionById = new Map(
    asList(missions)
      .map(item => [text(asRecord(item).missionId), asRecord(item)])
      .filter(([id]) => id),
  );

  const threads = [];
  const claimedMissionIds = new Set();

  for (const conversation of asList(conversations)) {
    const row = asRecord(conversation);
    const linkedMissionId = text(row.missionId || asRecord(row.metadata).missionId);
    const mission = linkedMissionId ? missionById.get(linkedMissionId) : null;
    if (mission) claimedMissionIds.add(linkedMissionId);
    const thread = projectAttentionThread({ conversation: row, mission, runtimeStatus, now });
    if (thread) threads.push(thread);
  }

  // Missions with no conversation of their own are still obligations.
  for (const [missionId, mission] of missionById) {
    if (claimedMissionIds.has(missionId)) continue;
    const thread = projectAttentionThread({ mission, runtimeStatus, now });
    if (thread) threads.push(thread);
  }

  const groups = NEYVIA_ATTENTION_STATES.map(state => ({
    ...state,
    threads: threads.filter(item => item.attentionState === state.id).sort(compareAttentionThreads),
  }));

  const needsActionCount = groups.find(group => group.id === "needs-action")?.threads.length || 0;
  const derivedCount = threads.filter(item => item.derivation === "derived").length;

  return Object.freeze({
    schema: NEYVIA_ATTENTION_INBOX_SCHEMA,
    generatedAt: new Date(now).toISOString(),
    groups: Object.freeze(groups.map(group => Object.freeze({ ...group, threads: Object.freeze(group.threads) }))),
    threads: Object.freeze(threads),
    counts: Object.freeze(
      Object.fromEntries(groups.map(group => [group.id, group.threads.length])),
    ),
    needsActionCount,
    /** Lifecycle controls are only real when the backend can persist them. */
    durableLifecycle: Boolean(durableLifecycle),
    derivedCount,
    disclosure: durableLifecycle
      ? "Attention states are read from the durable conversation lifecycle."
      : "Attention states are derived from live mission and conversation signals. Settle and snooze need the durable lifecycle commands before they can be offered.",
  });
}

/* -------------------------------------------------------------- grouping */

/**
 * Project grouping for pickers, filters and mobile lists. Uses `projectId` when
 * the backend supplies one and falls back to `workspaceId`, which is real today.
 */
export function groupThreadsByProject(threads = [], { labels = {} } = {}) {
  const groups = new Map();
  for (const thread of asList(threads)) {
    const key = thread.projectId || thread.workspaceId || "";
    const id = key || "unassigned";
    if (!groups.has(id)) {
      groups.set(id, {
        id,
        label: labels[id] || (key ? key : "No project"),
        assigned: Boolean(key),
        threads: [],
      });
    }
    groups.get(id).threads.push(thread);
  }
  return [...groups.values()]
    .map(group => ({ ...group, threads: group.threads.sort(compareAttentionThreads) }))
    .sort((left, right) => {
      if (left.assigned !== right.assigned) return left.assigned ? -1 : 1;
      return String(left.label).localeCompare(String(right.label));
    });
}

/* -------------------------------------------------------------- filtering */

export const NEYVIA_ATTENTION_FILTERS = Object.freeze([
  Object.freeze({ id: "open", label: "Open", states: ["needs-action", "active", "ready-for-review"] }),
  Object.freeze({ id: "needs-action", label: "Needs you", states: ["needs-action"] }),
  Object.freeze({ id: "review", label: "Review", states: ["ready-for-review"] }),
  Object.freeze({ id: "quiet", label: "Quiet", states: ["quiet"] }),
  Object.freeze({ id: "settled", label: "Settled", states: ["settled"] }),
  Object.freeze({
    id: "all",
    label: "All",
    states: ["needs-action", "active", "ready-for-review", "quiet", "settled"],
  }),
]);

export function attentionFilterMeta(id) {
  return NEYVIA_ATTENTION_FILTERS.find(item => item.id === String(id || "")) || NEYVIA_ATTENTION_FILTERS[0];
}

export function filterInboxGroups(inbox, filterId) {
  const filter = attentionFilterMeta(filterId);
  return asList(inbox?.groups).filter(group => filter.states.includes(group.id));
}

/* --------------------------------------------------------------- commands */

/**
 * The durable lifecycle commands this projection needs. They do not exist yet;
 * `probeAttentionLifecycle` reports that truthfully instead of the UI assuming.
 */
export const NEYVIA_ATTENTION_COMMANDS = Object.freeze({
  inbox: "get_neyvia_attention_inbox_command",
  settle: "settle_neyvia_conversation_command",
  reopen: "reopen_neyvia_conversation_command",
  snooze: "snooze_neyvia_conversation_command",
  wake: "wake_neyvia_conversation_command",
  setProject: "set_neyvia_conversation_project_command",
});

/**
 * Ask the backend whether the durable attention lifecycle exists.
 *
 * A failure is not an error state for the user — it means the sidebar runs in
 * derived mode with lifecycle controls unavailable and says so.
 */
export async function probeAttentionLifecycle(callBackend) {
  if (typeof callBackend !== "function") return { available: false, reason: "No backend bridge." };
  try {
    const data = await callBackend(NEYVIA_ATTENTION_COMMANDS.inbox, { probe: true });
    if (data && typeof data === "object" && data.schema === NEYVIA_ATTENTION_INBOX_SCHEMA) {
      return { available: true, inbox: data };
    }
    return {
      available: false,
      reason: "The attention inbox command answered with an unexpected schema.",
    };
  } catch (error) {
    return {
      available: false,
      reason: String(error?.message || error || "Attention lifecycle command is not available."),
    };
  }
}
