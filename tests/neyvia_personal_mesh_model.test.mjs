import assert from "node:assert/strict";
import test from "node:test";

import {
  MESH_UNAVAILABLE,
  formatBooleanStatus,
  formatBytes,
  formatCount,
  formatDuration,
  formatValue,
  hasMeshSnapshot,
  shortHash,
} from "../web/src/fluxio/neyviaPersonalMeshModel.js";

test("missing values normalize to one truthful unavailable label", () => {
  assert.equal(formatValue(undefined), MESH_UNAVAILABLE);
  assert.equal(formatValue(null), MESH_UNAVAILABLE);
  assert.equal(formatValue("   "), MESH_UNAVAILABLE);
  assert.equal(formatBooleanStatus(undefined), MESH_UNAVAILABLE);
  assert.equal(formatCount(undefined), MESH_UNAVAILABLE);
  assert.equal(formatDuration(Number.NaN), MESH_UNAVAILABLE);
  assert.equal(formatBytes(-1), MESH_UNAVAILABLE);
  assert.equal(shortHash(undefined), MESH_UNAVAILABLE);
});

test("real false and zero values are not mistaken for missing data", () => {
  assert.equal(formatBooleanStatus(false), "Disabled");
  assert.equal(
    formatBooleanStatus(false, { trueLabel: "Installed", falseLabel: "Not installed" }),
    "Not installed",
  );
  assert.equal(formatCount(0), "0");
  assert.equal(formatDuration(0), "0 ms");
  assert.equal(formatBytes(0), "0 B");
});

test("snapshot readiness requires at least one real backend section", () => {
  assert.equal(hasMeshSnapshot(null), false);
  assert.equal(hasMeshSnapshot({ trust: null, history: undefined }), false);
  assert.equal(hasMeshSnapshot({ trust: { enrollment: { available: false } } }), true);
});

test("hash display is compact without fabricating a value", () => {
  assert.equal(shortHash("abc"), "abc");
  assert.equal(
    shortHash("1234567890abcdef1234567890abcdef"),
    "12345678…abcdef",
  );
});
