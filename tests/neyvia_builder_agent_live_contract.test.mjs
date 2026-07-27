import assert from "node:assert/strict";
import test from "node:test";

import {
  applyMissionEventDelta,
  createMissionProjectionStore,
  mergeMissionArtifacts,
  selectMissionRecord,
} from "../web/src/fluxio/neyviaMissionProjection.js";

test("rotated mission logs replace stale Builder and Agent Live events", () => {
  let store = createMissionProjectionStore();
  store = applyMissionEventDelta(
    store,
    "mission-1",
    [{ eventId: "old", at: "2026-07-25T10:00:00Z", message: "stale" }],
    100,
  );
  store = applyMissionEventDelta(
    store,
    "mission-1",
    [{ eventId: "new", at: "2026-07-25T10:01:00Z", message: "current" }],
    20,
    { reset: true },
  );

  const record = selectMissionRecord(store, "mission-1");
  assert.deepEqual(record.events.map(event => event.eventId), ["new"]);
  assert.equal(record.eventCursor, 20);
});

test("served mission artifacts retain the safe workspace endpoint", () => {
  let store = createMissionProjectionStore();
  store = mergeMissionArtifacts(store, "mission-1", [{
    artifactId: "report",
    path: "deliveries/report.pdf",
    servedUrl: "/api/artifact?id=opaque",
    safeEndpoint: "/api/artifact?id=opaque",
    mediaType: "application/pdf",
  }]);

  const [artifact] = selectMissionRecord(store, "mission-1").artifacts;
  assert.equal(artifact.contentRef.url, "/api/artifact?id=opaque");
  assert.equal(artifact.contentRef.endpoint, "/api/artifact?id=opaque");
  assert.equal(artifact.mediaType, "application/pdf");
});
