/**
 * Two things a transcript has to communicate that it currently does not:
 * what kind of thing just ran, and what it changed.
 *
 * ── Kind ────────────────────────────────────────────────────────────────
 * "Tool" is doing too much work as a word. Three different things wear it,
 * and they differ by *who drives them*, which is the distinction that
 * actually matters to a reader:
 *
 *   tool  — only the model uses it. You see the result, never the thing.
 *   app   — the model uses it, and it has a surface you can open yourself.
 *   cli   — you drive it. The model may work inside it, but it is your window.
 *
 * That ordering is also an importance ordering: a tool call is an
 * implementation detail, an app is a place, and a CLI is somewhere you go.
 *
 * ── Changes ─────────────────────────────────────────────────────────────
 * When a file is edited, the reader wants the shape of the edit before the
 * prose about it: which file, how much moved, in which direction.
 *
 * The hard rule here is that absent counts are never rendered as zeroes.
 * A backend that did not report line counts is not the same as an edit that
 * changed nothing, and "+0 −0" beside a file that was in fact rewritten is a
 * lie the reader has no way to detect.
 */

/* ------------------------------------------------------------------ kinds */

export const SURFACE_TOOL = "tool";
export const SURFACE_APP = "app";
export const SURFACE_CLI = "cli";

export const SURFACE_META = Object.freeze({
  [SURFACE_TOOL]: Object.freeze({
    label: "Tool",
    drivenBy: "model",
    detail: "The model uses this. You see what came back, not the thing itself.",
    openable: false,
  }),
  [SURFACE_APP]: Object.freeze({
    label: "App",
    drivenBy: "both",
    detail: "The model uses this, and you can open it yourself.",
    openable: true,
  }),
  [SURFACE_CLI]: Object.freeze({
    label: "CLI",
    drivenBy: "you",
    detail: "Yours to drive. The model can work inside it, but it is your window.",
    openable: true,
  }),
});

/** Ids that are unambiguous regardless of their registry category. */
const EXPLICIT_KIND = Object.freeze({
  "claude-code": SURFACE_CLI,
  "grok-build": SURFACE_CLI,
  "kimi-code": SURFACE_CLI,
  opencode: SURFACE_CLI,
  openclaw: SURFACE_CLI,
  hermes: SURFACE_CLI,
  cursor: SURFACE_CLI,
  terminal: SURFACE_CLI,
  shell: SURFACE_CLI,

  pdf: SURFACE_APP,
  image: SURFACE_APP,
  design: SURFACE_APP,
  notebook: SURFACE_APP,
  chart: SURFACE_APP,
  thunder: SURFACE_APP,
  "browser.connect": SURFACE_APP,
});

/** Registry categories that map cleanly onto a kind. */
const CATEGORY_KIND = Object.freeze({
  design: SURFACE_APP,
  media: SURFACE_APP,
  pdf: SURFACE_APP,
  data: SURFACE_APP,
  maker: SURFACE_APP,
  fashion: SURFACE_APP,
  latex: SURFACE_APP,
  orchestration: SURFACE_APP,
  device: SURFACE_APP,
  compute: SURFACE_APP,
});

/**
 * Classify a tool id into tool / app / cli.
 *
 * @param {string} toolId
 * @param {{category?: string}} [visual] registry entry, when the caller has it
 * @returns {"tool"|"app"|"cli"}
 */
export function classifyWorkSurface(toolId = "", visual = {}) {
  const id = String(toolId || "").trim().toLowerCase();
  if (EXPLICIT_KIND[id]) return EXPLICIT_KIND[id];

  // A managed CLI can arrive with a route prefix; the family still decides.
  for (const [known, kind] of Object.entries(EXPLICIT_KIND)) {
    if (kind === SURFACE_CLI && id.startsWith(`${known}.`)) return SURFACE_CLI;
  }

  const category = String(visual?.category || "").trim().toLowerCase();
  if (CATEGORY_KIND[category]) return CATEGORY_KIND[category];

  // Everything else is a tool. Defaulting to the least prominent kind means a
  // misclassification understates something rather than promoting a background
  // call into a surface the reader is invited to open.
  return SURFACE_TOOL;
}

/* ---------------------------------------------------------------- changes */

/** @typedef {{path: string, kind: string, added: number|null, removed: number|null, counted: boolean}} FileChange */

const CHANGE_KINDS = Object.freeze(["created", "edited", "deleted", "renamed"]);

function toCount(value) {
  if (typeof value === "number" && Number.isFinite(value) && value >= 0) {
    return Math.floor(value);
  }
  return null;
}

/**
 * Normalise one change record from a runtime return.
 *
 * Accepts the several shapes providers use, and reports `counted: false` when
 * no line counts were supplied — the caller must then render the edit without
 * numbers rather than inventing zeroes.
 *
 * @param {object|string} raw
 * @returns {FileChange|null}
 */
export function normalizeFileChange(raw) {
  if (!raw) return null;
  if (typeof raw === "string") {
    const path = raw.trim();
    return path ? { path, kind: "edited", added: null, removed: null, counted: false } : null;
  }
  if (typeof raw !== "object") return null;

  const path = String(raw.path || raw.file || raw.filename || raw.name || "").trim();
  if (!path) return null;

  const declared = String(raw.kind || raw.type || raw.status || "").trim().toLowerCase();
  const kind = CHANGE_KINDS.includes(declared) ? declared : "edited";

  const added = toCount(raw.added ?? raw.additions ?? raw.insertions ?? raw.linesAdded);
  const removed = toCount(raw.removed ?? raw.deletions ?? raw.linesRemoved);

  return {
    path,
    kind,
    added,
    removed,
    // A deletion with no counts is still a known-complete fact; an edit is not.
    counted: added !== null || removed !== null,
  };
}

/**
 * Summarise a set of changes for the one-line bar above a message.
 *
 * `partial` is true when at least one file arrived without counts, so the
 * summary can say "3 files changed" and decline to total lines it never saw.
 *
 * @param {Array<object|string>} rawChanges
 */
export function summarizeFileChanges(rawChanges = []) {
  const files = (Array.isArray(rawChanges) ? rawChanges : [])
    .map(normalizeFileChange)
    .filter(Boolean);

  let added = 0;
  let removed = 0;
  let counted = 0;

  for (const file of files) {
    if (!file.counted) continue;
    counted += 1;
    added += file.added ?? 0;
    removed += file.removed ?? 0;
  }

  const partial = counted < files.length;
  return {
    files,
    fileCount: files.length,
    added: counted > 0 ? added : null,
    removed: counted > 0 ? removed : null,
    partial,
    label: describeFileChanges(files.length, counted > 0 ? added : null, counted > 0 ? removed : null),
  };
}

/**
 * The text of the summary bar. Pluralised properly, and silent about numbers
 * it does not have.
 */
export function describeFileChanges(fileCount, added, removed) {
  if (!fileCount) return "No files changed";
  const files = `${fileCount} file${fileCount === 1 ? "" : "s"} changed`;
  if (added === null && removed === null) return files;
  const parts = [];
  if (added) parts.push(`+${added}`);
  if (removed) parts.push(`−${removed}`);
  if (parts.length === 0) return `${files}, no lines added or removed`;
  return `${files}, ${parts.join(" ")}`;
}
