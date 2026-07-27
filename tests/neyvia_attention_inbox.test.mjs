import assert from "node:assert/strict";
import test from "node:test";

import {
  buildAttentionInbox,
  groupThreadsByProject,
  probeAttentionLifecycle,
  projectAttentionThread,
} from "../web/src/fluxio/neyviaAttentionInbox.js";

/**
 * Three behaviours that carry the attention inbox:
 *   1. the two invariants — completion is not settlement, blocking escapes snooze;
 *   2. grouping, ordering and project grouping over real signals;
 *   3. derived vs durable mode is truthful about what can be stored.
 */

const NOW = Date.parse("2026-07-25T12:00:00Z");

test("completion is not settlement, and blocking obligations escape a snooze", () => {
  // A runtime saying "completed" is a review request, never an acceptance.
  const completed = projectAttentionThread({
    conversation: { conversationId: "c1", title: "Ship reader", kind: "orchestration" },
    mission: { missionId: "m1", status: "completed", terminal: true, artifactCount: 2 },
    now: NOW,
  });
  assert.equal(completed.attentionState, "ready-for-review");
  assert.ok(completed.reasons.includes("work-complete-unaccepted"));
  assert.ok(completed.reasons.includes("artifact-delivered"));
  assert.equal(completed.settledAt, null);

  // Only an explicit backend-recorded acceptance settles it.
  const accepted = projectAttentionThread({
    conversation: {
      conversationId: "c1",
      title: "Ship reader",
      settledAt: "2026-07-25T11:00:00Z",
      settledBy: "operator",
      settlementReason: "accepted",
    },
    mission: { missionId: "m1", status: "completed", terminal: true, artifactCount: 2 },
    now: NOW,
  });
  assert.equal(accepted.attentionState, "settled");
  assert.ok(accepted.reasons.includes("accepted"));

  // A snoozed thread is quiet...
  const snoozed = projectAttentionThread({
    conversation: {
      conversationId: "c2",
      title: "Quiet work",
      snoozedUntil: "2026-07-26T12:00:00Z",
    },
    mission: { missionId: "m2", status: "running" },
    now: NOW,
  });
  assert.equal(snoozed.attentionState, "quiet");

  // ...until something blocks the user, which a snooze must never hide.
  const snoozedButBlocked = projectAttentionThread({
    conversation: {
      conversationId: "c3",
      title: "Needs approval",
      snoozedUntil: "2026-07-26T12:00:00Z",
    },
    mission: { missionId: "m3", status: "running", approvals: 1 },
    now: NOW,
  });
  assert.equal(snoozedButBlocked.attentionState, "needs-action");
  assert.ok(snoozedButBlocked.blockingReasons.includes("approval-required"));
  assert.equal(snoozedButBlocked.escapedSnooze, true);

  // A runtime the backend reports unavailable blocks the user rather than
  // looking like healthy activity.
  const unavailable = projectAttentionThread({
    conversation: { conversationId: "c4", title: "Grok run" },
    mission: { missionId: "m4", status: "running", responsible: "grok-build" },
    runtimeStatus: { "grok-build": { available: false, detail: "No launcher on PATH." } },
    now: NOW,
  });
  assert.equal(unavailable.attentionState, "needs-action");
  assert.ok(unavailable.blockingReasons.includes("runtime-unavailable"));
});

test("inbox groups, orders and project-groups over real signals", () => {
  const inbox = buildAttentionInbox({
    conversations: [
      { conversationId: "c-idle", title: "Old notes", workspaceId: "ws-a", lastMeaningfulActivityAt: "2026-07-20T10:00:00Z" },
      { conversationId: "c-run", title: "Running", workspaceId: "ws-a", missionId: "m-run" },
      { conversationId: "c-block", title: "Blocked", workspaceId: "ws-b", missionId: "m-block" },
      { conversationId: "c-done", title: "Delivered", workspaceId: "ws-b", missionId: "m-done" },
    ],
    missions: [
      { missionId: "m-run", status: "running", lastEventAt: "2026-07-25T11:00:00Z" },
      { missionId: "m-block", status: "running", blockers: 2, lastEventAt: "2026-07-25T09:00:00Z" },
      { missionId: "m-done", status: "completed", terminal: true, artifactCount: 1 },
      // A mission with no conversation is still an obligation.
      { missionId: "m-orphan", title: "Orphan mission", status: "running", approvals: 1 },
    ],
    now: NOW,
  });

  assert.equal(inbox.counts["needs-action"], 2, "blocked mission + orphan approval");
  assert.equal(inbox.counts.active, 1);
  assert.equal(inbox.counts["ready-for-review"], 1);
  assert.equal(inbox.counts.quiet, 1, "a conversation nobody waits on is quiet, not active");
  assert.equal(inbox.needsActionCount, 2);

  // Groups are emitted in attention order.
  assert.deepEqual(
    inbox.groups.map(group => group.id),
    ["needs-action", "active", "ready-for-review", "quiet", "settled"],
  );

  // Within needs-action, more blocking reasons sort first.
  const needsAction = inbox.groups.find(group => group.id === "needs-action");
  assert.equal(needsAction.threads.length, 2);
  assert.ok(needsAction.threads.every(thread => thread.blockingReasons.length > 0));

  // Project grouping falls back to workspaceId, which is real today.
  const projects = groupThreadsByProject(inbox.threads, { labels: { "ws-a": "Reader" } });
  const reader = projects.find(group => group.id === "ws-a");
  assert.equal(reader.label, "Reader");
  assert.equal(reader.threads.length, 2);
  const unassigned = projects.find(group => group.id === "unassigned");
  assert.equal(unassigned.threads.length, 1, "the orphan mission has no workspace yet");
  assert.equal(unassigned.assigned, false);
});

test("derived mode is truthful: no durable lifecycle is claimed until the backend answers", async () => {
  // The command does not exist yet.
  const missing = await probeAttentionLifecycle(async () => {
    throw new Error("Unknown API route");
  });
  assert.equal(missing.available, false);
  assert.match(missing.reason, /Unknown API route/);

  const derived = buildAttentionInbox({
    conversations: [{ conversationId: "c1", title: "Work", missionId: "m1" }],
    missions: [{ missionId: "m1", status: "running" }],
    durableLifecycle: missing.available,
    now: NOW,
  });
  assert.equal(derived.durableLifecycle, false);
  assert.equal(derived.derivedCount, 1, "threads report that their state was inferred");
  assert.equal(derived.threads[0].derivation, "derived");
  assert.match(derived.disclosure, /derived from live mission and conversation signals/);

  // A backend that answers with the right schema flips the mode.
  const present = await probeAttentionLifecycle(async () => ({
    schema: "neyvia.attention.inbox.v1",
    threads: [],
  }));
  assert.equal(present.available, true);

  const durable = buildAttentionInbox({
    conversations: [
      {
        conversationId: "c1",
        title: "Work",
        attentionState: "active",
        snoozedUntil: "",
        settledAt: "",
      },
    ],
    durableLifecycle: present.available,
    now: NOW,
  });
  assert.equal(durable.durableLifecycle, true);
  assert.equal(durable.threads[0].derivation, "durable");
  assert.match(durable.disclosure, /durable conversation lifecycle/);
});
