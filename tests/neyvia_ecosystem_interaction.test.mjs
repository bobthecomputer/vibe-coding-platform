import assert from "node:assert/strict";
import test from "node:test";

/**
 * Three behaviours that carry the ecosystem interaction slice:
 *   1. the runtime modes are distinct lifecycles (suspend is not close);
 *   2. an embedded workspace keeps retained content mounted while collapsed;
 *   3. Builder hands off to Agent Live over shared mission records.
 *
 * These exercise the real modules, not their source text.
 */

/** The runtime store talks to /api/backend; give it a recording double. */
function installBackendDouble({ available = true } = {}) {
  const calls = [];
  globalThis.fetch = async (_url, init) => {
    const { command, payload } = JSON.parse(init.body);
    calls.push({ command, payload });
    if (command === "get_runtime_invocation_readiness_command") {
      return {
        ok: true,
        json: async () => ({
          ok: true,
          data: {
            runtimeStatus: {
              "claude-code": { available, detail: available ? "Launcher resolved." : "No launcher on PATH." },
            },
          },
        }),
      };
    }
    if (command === "get_runtime_invocation_registry_command") {
      return { ok: true, json: async () => ({ ok: true, data: { invocations: [] } }) };
    }
    return { ok: true, json: async () => ({ ok: true, data: { invocationId: "durable-1" } }) };
  };
  return calls;
}

test("runtime modes are distinct lifecycles: suspend keeps the session, close ends it", async () => {
  const calls = installBackendDouble();
  const store = await import("../web/src/fluxio/neyviaRuntimeStore.js");
  store.resetRuntimeStore();

  // An override may not take a Neyvia-reserved responsibility.
  const override = await store.openRuntimeInvocation({
    mode: "ecosystem-override",
    runtime: "claude-code",
    delegate: ["coding-loop", "permissions"],
  });
  assert.deepEqual([...override.delegated], ["coding-loop"]);
  assert.deepEqual(
    override.refusedDelegation.map(item => item.id),
    ["permissions"],
    "permissions is reserved and must be refused, not silently granted",
  );
  assert.equal(store.delegatedRuntimeFor("coding-loop")?.runtime, "claude-code");

  const primary = await store.openRuntimeInvocation({
    mode: "primary-session",
    runtime: "claude-code",
    parentSessionId: "session-1",
  });
  assert.equal(store.sessionSurfaceRuntime("session-1")?.runtime, "claude-code");

  // Suspend: still owned by the session, still resumable.
  await store.suspendRuntimeInvocation(primary.invocationId);
  const suspended = store.findRuntimeInvocation(primary.invocationId);
  assert.equal(suspended.state, "suspended");
  assert.ok(
    store.sessionSurfaceRuntime("session-1"),
    "a suspended primary runtime still belongs to its session",
  );

  // Resume returns to the same invocation, not a new one.
  await store.resumeRuntimeInvocation(primary.invocationId);
  const resumed = store.findRuntimeInvocation(primary.invocationId);
  assert.equal(resumed.state, "active");
  assert.equal(resumed.invocationId, primary.invocationId);

  // Close is terminal and releases the surface.
  await store.closeRuntimeInvocationById(primary.invocationId, "test");
  assert.equal(store.findRuntimeInvocation(primary.invocationId).state, "closed");
  assert.equal(store.sessionSurfaceRuntime("session-1"), null);

  // An unavailable runtime is never allowed to power a responsibility.
  store.resetRuntimeStore();
  installBackendDouble({ available: false });
  await store.loadRuntimeReadiness({ force: true });
  await store.openRuntimeInvocation({
    mode: "ecosystem-override",
    runtime: "claude-code",
    delegate: ["conversation-loop"],
  });
  assert.equal(
    store.delegatedRuntimeFor("conversation-loop"),
    null,
    "an unavailable runtime must not silently take over real work",
  );
  assert.ok(calls.length > 0);
});

test("embedded workspace: collapse keeps retained content mounted, close releases it", async () => {
  const embed = await import("../web/src/fluxio/neyviaEmbeddedWorkspace.js");

  let host = embed.createEmbeddedWorkspaceHost({ retainedLimit: 2 });

  // runtime-window declares retained state; pdf-reader does not.
  const runtime = embed.createEmbeddedWorkspace({
    adapterId: "runtime-window",
    title: "Claude Code",
    parentSessionId: "session-1",
    originInvocationId: "inv-1",
  });
  const pdf = embed.createEmbeddedWorkspace({
    adapterId: "pdf-reader",
    title: "Report",
    parentMissionId: "m1",
    contentRef: { url: "/api/artifact?id=a1" },
    context: { artifactId: "a1" },
  });

  host = embed.openEmbeddedWorkspace(host, runtime);
  host = embed.openEmbeddedWorkspace(host, pdf);

  // An open workspace is mounted even when another one has focus.
  assert.equal(host.focusedId, pdf.workspaceId);
  assert.equal(embed.shouldMountEmbeddedWorkspace(host, runtime.workspaceId), true);
  assert.equal(embed.shouldMountEmbeddedWorkspace(host, pdf.workspaceId), true);

  // Collapse: retained content stays mounted so nothing restarts on reopen;
  // non-retaining content is released and reloads.
  host = embed.collapseEmbeddedWorkspace(host, runtime.workspaceId);
  host = embed.collapseEmbeddedWorkspace(host, pdf.workspaceId);
  assert.equal(embed.shouldMountEmbeddedWorkspace(host, runtime.workspaceId), true);
  assert.equal(embed.shouldMountEmbeddedWorkspace(host, pdf.workspaceId), false);

  // Expand then restore returns to the pre-expansion presentation.
  host = embed.focusEmbeddedWorkspace(host, pdf.workspaceId);
  host = embed.expandEmbeddedWorkspace(host, pdf.workspaceId, "fullscreen");
  assert.equal(embed.fullscreenEmbeddedWorkspace(host)?.workspaceId, pdf.workspaceId);
  host = embed.restoreEmbeddedWorkspace(host, pdf.workspaceId);
  assert.equal(embed.fullscreenEmbeddedWorkspace(host), null);
  assert.equal(
    host.workspaces.find(item => item.workspaceId === pdf.workspaceId).presentation,
    "inline-card",
  );

  // Opening the same artifact again focuses the existing window rather than
  // stacking a duplicate of the same content in the session.
  const sameAgain = embed.createEmbeddedWorkspace({
    adapterId: "pdf-reader",
    title: "Report",
    parentMissionId: "m1",
    contentRef: { url: "/api/artifact?id=a1" },
    context: { artifactId: "a1" },
  });
  host = embed.openEmbeddedWorkspace(host, sameAgain);
  assert.equal(
    host.workspaces.filter(item => embed.isEmbedRetained(item.state)).length,
    2,
    "reopening the same artifact must not create a second window",
  );

  // Close releases the workspace and removes it from the visible session.
  host = embed.closeEmbeddedWorkspace(host, pdf.workspaceId, "done");
  assert.equal(embed.shouldMountEmbeddedWorkspace(host, pdf.workspaceId), false);
  assert.equal(
    embed.visibleEmbeddedWorkspaces(host, {}).some(item => item.workspaceId === pdf.workspaceId),
    false,
  );

  // Retention stays bounded.
  for (let index = 0; index < 4; index += 1) {
    host = embed.openEmbeddedWorkspace(
      host,
      embed.createEmbeddedWorkspace({
        adapterId: "app-preview",
        title: `Preview ${index}`,
        contentRef: { url: `/preview/${index}` },
      }),
    );
  }
  assert.ok(
    embed.visibleEmbeddedWorkspaces(host, {}).length <= host.retainedLimit,
    "retained workspaces must stay within the bound",
  );
});

test("Builder hands off to Agent Live over shared mission records", async () => {
  globalThis.fetch = async () => ({
    ok: true,
    json: async () => ({ ok: true, data: { events: [], cursor: 0 } }),
  });
  const missions = await import("../web/src/fluxio/neyviaMissionStore.js");
  missions.resetMissionStore();

  missions.ingestMissionSummaries([
    { mission_id: "m1", title: "Ship the reader", state: { status: "running" } },
  ]);
  missions.ingestMissionDetail("m1", {
    events: [
      { timestamp: "2026-07-25T10:00:01Z", kind: "mission.start", mission_id: "m1", message: "started" },
      { timestamp: "2026-07-25T10:05:00Z", kind: "mission.deliver", mission_id: "m1", message: "delivered" },
    ],
    artifacts: [{ id: "a1", kind: "preview", label: "App preview", path: "out/index.html" }],
  });

  const [row] = missions.builderRows();
  assert.equal(row.missionId, "m1");
  assert.equal(row.eventCount, 2);
  assert.equal(row.artifactCount, 1);
  assert.equal(row.usage, null, "usage must stay null until the backend reports it");

  const timeline = missions.builderTimeline("m1", { limit: 10 });
  const deliverEvent = timeline.events.find(event => event.kind === "mission.deliver");
  assert.ok(deliverEvent);

  // Handoff from a particular dated event, to exercise a particular artifact.
  const handoff = missions.openMissionHandoff("m1", {
    timelineEventId: deliverEvent.eventId,
    artifactId: "a1",
    intent: "exercise",
  });
  assert.equal(handoff.missionId, "m1");
  assert.equal(handoff.intent, "exercise");
  assert.equal(handoff.timelineEventId, deliverEvent.eventId);
  assert.equal(handoff.artifact.artifactId, "a1");
  assert.equal(handoff.returnTo.surface, "builder", "the route back must be preserved");
  assert.equal(missions.getActiveMissionHandoff()?.missionId, "m1");

  // Agent Live reads the same records Builder projected — not a second copy.
  const live = missions.agentLiveView("m1");
  assert.equal(live.missionId, "m1");
  assert.equal(live.live, true);
  assert.equal(live.artifacts.length, 1);
  assert.deepEqual(
    live.messages.map(event => event.eventId),
    timeline.events.map(event => event.eventId),
    "Agent Live and Builder must project identical event identities",
  );
  assert.ok(
    live.messages.some(event => event.eventId === handoff.timelineEventId),
    "the handed-off event must be present in Agent Live so it can be focused",
  );

  missions.clearActiveMissionHandoff();
  assert.equal(missions.getActiveMissionHandoff(), null);
});
