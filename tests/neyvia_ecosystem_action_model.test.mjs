import assert from "node:assert/strict";
import test from "node:test";

import {
  buildBenchmarkResultPayload,
  buildPresentationCapturePayload,
  canConcludeExperiment,
  canSubmitBenchmarkResult,
} from "../web/src/fluxio/neyviaEcosystemActionModel.js";

test("presentation capture assigns exactly one explicit lineage destination", () => {
  const payload = buildPresentationCapturePayload({
    source: "https://chatgpt.com/c/example",
    content: "Selected response",
    destinationKind: "mission",
    destinationId: "mission-7",
    userInitiated: true,
  });
  assert.equal(payload.userInitiated, true);
  assert.equal(payload.missionId, "mission-7");
  assert.equal(payload.projectId, "");
  assert.equal(payload.conversationId, "");
  assert.deepEqual(payload.content, { selectedText: "Selected response" });
});

test("benchmark result preserves non-comparability and unreported facts", () => {
  const result = buildBenchmarkResultPayload({
    subjectId: "codex",
    success: "not-reported",
    comparableContext: false,
    budgetExceeded: true,
  });
  assert.equal(result.success, "not-reported");
  assert.equal(result.comparableContext, false);
  assert.equal(result.budgetExceeded, true);
  assert.equal(result.measuredFacts, "not-reported");
  assert.equal(
    canSubmitBenchmarkResult(
      { runId: "run-1", subjects: [{ subjectId: "codex" }] },
      result,
    ),
    true,
  );
});

test("only active experiments with a real verdict can be concluded", () => {
  assert.equal(
    canConcludeExperiment({ experimentId: "experiment-1", state: "active" }, "failed"),
    true,
  );
  assert.equal(
    canConcludeExperiment({ experimentId: "experiment-1", state: "concluded" }, "again"),
    false,
  );
  assert.equal(canConcludeExperiment({ experimentId: "experiment-1", state: "active" }, " "), false);
});
