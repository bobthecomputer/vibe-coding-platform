/**
 * Shared Neyvia mission store.
 *
 * One process-wide projection store plus one poller per mission. Builder and
 * Agent Live both attach here: when both watch the same mission there is a
 * single backend subscription and a single copy of its events, and refreshes
 * fetch only what was appended since the last cursor instead of reloading the
 * whole timeline.
 */

import {
  NEYVIA_MISSION_PROJECTION_COMMANDS,
  applyMissionEventDelta,
  buildMissionHandoff,
  createMissionProjectionStore,
  mergeMissionArtifacts,
  mergeMissionDetail,
  mergeMissionSummaries,
  missionEventCursor,
  projectAgentLiveView,
  projectBuilderRows,
  projectMissionTimeline,
  selectMissionRecord,
} from "./neyviaMissionProjection.js";

let store = createMissionProjectionStore();
const listeners = new Set();
/** missionId → { subscribers:Set, timer, inFlight, intervalMs } */
const pollers = new Map();

function emit() {
  for (const listener of listeners) {
    try {
      listener(store);
    } catch {
      // A failing consumer must not stop the others from updating.
    }
  }
}

function setStore(next) {
  if (next === store) return;
  store = next;
  emit();
}

export function getMissionStore() {
  return store;
}

export function subscribeMissionStore(listener) {
  if (typeof listener !== "function") return () => {};
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/* --------------------------------------------------------------- ingestion */

/** Feed a control-room snapshot/summary in. Loaded details are preserved. */
export function ingestMissionSummaries(summaries) {
  setStore(mergeMissionSummaries(store, summaries));
}

/** Feed a `get_control_room_mission_detail_command` payload in. */
export function ingestMissionDetail(missionId, detail) {
  if (!missionId || !detail || typeof detail !== "object") return;
  setStore(mergeMissionDetail(store, missionId, detail));
}

export function ingestMissionArtifacts(missionId, artifacts) {
  if (!missionId) return;
  setStore(mergeMissionArtifacts(store, missionId, artifacts));
}

/* ---------------------------------------------------------------- polling */

async function callBackend(command, payload = {}) {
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

/** Pull only what was appended since the cursor we already hold. */
export async function pullMissionEvents(missionId, { limit = 200 } = {}) {
  const id = String(missionId || "").trim();
  if (!id) return null;
  const cursor = missionEventCursor(store, id);
  const delta = await callBackend(NEYVIA_MISSION_PROJECTION_COMMANDS.events, {
    missionId: id,
    cursor: cursor ?? undefined,
    limit,
  });
  if (!delta || typeof delta !== "object") return null;
  if (Array.isArray(delta.events) && (delta.events.length || delta.cursor != null)) {
    setStore(
      applyMissionEventDelta(
        store,
        id,
        delta.events,
        delta.cursor,
        { reset: delta.reset === true },
      ),
    );
  }
  return delta;
}

/**
 * Refcounted watcher. The first subscriber starts the poll; the last one to
 * leave stops it. Two surfaces watching one mission never open two.
 */
export function watchMission(missionId, subscriberId, { intervalMs = 6000 } = {}) {
  const id = String(missionId || "").trim();
  if (!id || typeof window === "undefined") return () => {};
  const subscriber = String(subscriberId || "anonymous");

  let entry = pollers.get(id);
  if (!entry) {
    entry = { subscribers: new Set(), timer: null, inFlight: false, intervalMs };
    pollers.set(id, entry);
  }
  entry.intervalMs = Math.min(entry.intervalMs, intervalMs);
  entry.subscribers.add(subscriber);

  const tick = async () => {
    if (entry.inFlight) return;
    entry.inFlight = true;
    try {
      await pullMissionEvents(id);
    } catch {
      // Transient backend errors keep the cursor: the next tick retries the
      // same delta rather than silently skipping events.
    } finally {
      entry.inFlight = false;
    }
  };

  if (entry.timer == null) {
    void tick();
    entry.timer = window.setInterval(tick, entry.intervalMs);
  }

  return () => {
    entry.subscribers.delete(subscriber);
    if (entry.subscribers.size === 0) {
      if (entry.timer != null) window.clearInterval(entry.timer);
      pollers.delete(id);
    }
  };
}

export function missionWatcherCount(missionId) {
  return pollers.get(String(missionId || "").trim())?.subscribers.size || 0;
}

/* ------------------------------------------------------------ projections */

export function builderRows() {
  return projectBuilderRows(store);
}

export function builderTimeline(missionId, options) {
  return projectMissionTimeline(store, missionId, options);
}

export function agentLiveView(missionId) {
  return projectAgentLiveView(store, missionId);
}

export function missionRecord(missionId) {
  return selectMissionRecord(store, missionId);
}

/** Builder → Agent Live, carrying mission, timeline position and artifact. */
export function missionHandoff(missionId, options) {
  return buildMissionHandoff(store, missionId, options);
}

/* --------------------------------------------------------------- handoff */

/**
 * The active Builder → Agent Live handoff.
 *
 * Held here rather than inside either surface, so Agent Live knows how the user
 * arrived (which mission, which dated event, which artifact, what intent) and
 * Builder knows what to restore when they come back — without a second copy of
 * mission state on either side.
 */
let handoff = null;

export function setActiveMissionHandoff(next) {
  handoff = next && typeof next === "object" ? Object.freeze({ ...next }) : null;
  emit();
  return handoff;
}

export function getActiveMissionHandoff() {
  return handoff;
}

export function clearActiveMissionHandoff() {
  if (!handoff) return null;
  handoff = null;
  emit();
  return null;
}

/**
 * Publish a handoff and make it the active one in a single step, so callers
 * cannot set one without the other seeing it.
 */
export function openMissionHandoff(missionId, options = {}) {
  const next = buildMissionHandoff(store, missionId, options);
  if (!next) return null;
  return setActiveMissionHandoff(next);
}

/** Test/reset seam — drops every record and stops every poller. */
export function resetMissionStore() {
  for (const [, entry] of pollers) {
    if (entry.timer != null && typeof window !== "undefined") window.clearInterval(entry.timer);
  }
  pollers.clear();
  store = createMissionProjectionStore();
  handoff = null;
  emit();
}
