const COMPLETED_STATES = new Set([
  "complete",
  "completed",
  "delivered",
  "done",
  "passed",
  "verified",
]);

const LOW_SIGNAL_TITLES = new Set([
  "new mission",
  "new orchestration",
  "untitled",
  "task",
  "test",
]);

function clean(value) {
  return String(value || "").trim();
}

function normalizedTitle(row) {
  return clean(row?.name || row?.title || row?.objective)
    .toLowerCase()
    .replace(/\b\d+\b/g, "#")
    .replace(/[^a-z0-9#]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function completed(row) {
  const state = clean(row?.status || row?.state || row?.resultStatus).toLowerCase();
  const proof = clean(row?.verificationStatus || row?.proofStatus).toLowerCase();
  return COMPLETED_STATES.has(state) || COMPLETED_STATES.has(proof) || row?.verified === true;
}

function repetitionKey(row) {
  const explicit = clean(
    row?.repeatKey ||
      row?.workflowId ||
      row?.workflow_id ||
      row?.recipeId ||
      row?.recipe_id ||
      row?.taskType ||
      row?.task_type ||
      row?.category,
  ).toLowerCase();
  if (explicit) return `explicit:${explicit}`;

  const title = normalizedTitle(row);
  if (!title || title.length < 12 || LOW_SIGNAL_TITLES.has(title)) return "";
  return `title:${title}`;
}

/**
 * Finds a repeated, successfully delivered use case that is worth packaging as
 * an optional Neyvia app. It never guesses from failed or unfinished work.
 */
export function suggestReusableApp(rows = [], { minimumRuns = 3 } = {}) {
  const groups = new Map();
  (Array.isArray(rows) ? rows : []).filter(completed).forEach(row => {
    const key = repetitionKey(row);
    if (!key) return;
    const group = groups.get(key) || [];
    group.push(row);
    groups.set(key, group);
  });

  const candidates = [...groups.entries()]
    .filter(([, group]) => group.length >= Math.max(2, Number(minimumRuns) || 3))
    .sort((left, right) => right[1].length - left[1].length);
  if (!candidates.length) return null;

  const [key, group] = candidates[0];
  const latest = group[group.length - 1] || {};
  const title = clean(latest?.name || latest?.title || latest?.objective) || "this workflow";
  const sourceMissionIds = group
    .map(row => clean(row?.id || row?.missionId || row?.mission_id))
    .filter(Boolean);
  return {
    key,
    title,
    evidenceCount: group.length,
    sourceMissionIds,
    summary: `You completed “${title}” ${group.length} times. Neyvia can turn the proven pattern into an optional app.`,
    prompt: [
      `Build an optional Neyvia ecosystem app for this repeated use case: ${title}.`,
      `Use the ${group.length} completed missions as evidence, preserve their successful workflow,`,
      "make setup automatic where safe, keep provider choices editable, and require review before installation.",
      sourceMissionIds.length ? `Source missions: ${sourceMissionIds.join(", ")}.` : "",
    ].filter(Boolean).join(" "),
  };
}
