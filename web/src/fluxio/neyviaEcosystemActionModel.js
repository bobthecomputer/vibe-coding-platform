export function buildPresentationCapturePayload(form = {}) {
  const destinationKind = String(form.destinationKind || "project").trim();
  const destinationId = String(form.destinationId || "").trim();
  return {
    source: String(form.source || "").trim(),
    direction: "chatgpt-to-neyvia",
    content: { selectedText: String(form.content || "").trim() },
    userInitiated: form.userInitiated === true,
    projectId: destinationKind === "project" ? destinationId : "",
    conversationId: destinationKind === "conversation" ? destinationId : "",
    missionId: destinationKind === "mission" ? destinationId : "",
  };
}

export function buildBenchmarkResultPayload(form = {}) {
  return {
    subjectId: String(form.subjectId || "").trim(),
    success: String(form.success || "not-reported") === "true"
      ? true
      : String(form.success || "") === "false"
        ? false
        : "not-reported",
    comparableContext: form.comparableContext === true,
    budgetExceeded: form.budgetExceeded === true,
    measuredFacts: String(form.measuredFacts || "").trim() || "not-reported",
  };
}

export function canSubmitBenchmarkResult(run, form = {}) {
  const subjects = Array.isArray(run?.subjects) ? run.subjects : [];
  const subjectId = String(form.subjectId || "").trim();
  return Boolean(
    run?.runId &&
      subjectId &&
      subjects.some(subject =>
        String(typeof subject === "object" ? subject.subjectId : subject) === subjectId,
      ),
  );
}

export function canConcludeExperiment(experiment, verdict) {
  return Boolean(
    experiment?.experimentId &&
      experiment?.state !== "concluded" &&
      String(verdict || "").trim(),
  );
}
