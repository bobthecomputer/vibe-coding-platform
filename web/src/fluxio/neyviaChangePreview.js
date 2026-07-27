/**
 * Decide whether a set of file changes is worth previewing, and what to show.
 *
 * When a model edits a stylesheet or a component, the useful response is not a
 * paragraph describing the edit — it is the screen, before and after. But
 * offering a preview for every change is worse than offering none: a preview
 * button beside a change to a test file trains you to ignore preview buttons.
 *
 * So this classifies changes by whether they can produce a *visible*
 * difference, and only recommends a preview when at least one can. Two honest
 * constraints shape it:
 *
 *   * A file being visual does not mean the change was. Editing a comment in a
 *     stylesheet changes nothing on screen, and this module cannot know that
 *     without diffing. So it recommends a preview and says it is worth
 *     *checking*, never that something definitely changed visually.
 *   * Confidence is reported, not hidden. A change to a component is a stronger
 *     signal than a change to a config file that might affect theming.
 */

/** Extensions whose edits usually change what is on screen. */
const VISUAL_EXTENSIONS = Object.freeze({
  css: "high", scss: "high", sass: "high", less: "high",
  jsx: "high", tsx: "high", vue: "high", svelte: "high",
  html: "high", svg: "high",
  js: "medium", ts: "medium",
  json: "low", // tokens and theme files live here, but so does everything else
});

/* Exclusions are checked before anything else. Order matters: "docs/DESIGN.md"
   contains "design" and would otherwise be read as a styling file, and a
   stylesheet under tests/ is still a test. A file that cannot produce a visible
   change must be ruled out before any signal can promote it. */
const EXCLUDE_SIGNALS = Object.freeze([
  { pattern: /\.(test|spec)\.[a-z]+$/i, why: "a test file" },
  { pattern: /(^|\/)(__tests__|tests?)(\/|$)/i, why: "a test file" },
  { pattern: /(^|\/)(docs?)(\/|$)/i, why: "documentation" },
  { pattern: /(^|\/)README/i, why: "documentation" },
  { pattern: /(^|\/)(node_modules|dist|build|coverage)(\/|$)/i, why: "build output" },
]);

/** Fragments that raise confidence once a path has survived the exclusions. */
const BOOST_SIGNALS = Object.freeze([
  { pattern: /(^|\/)(styles?|theme|tokens|design)(\/|\.|$)/i, confidence: "high", why: "styling" },
  { pattern: /(^|\/)components?(\/|$)/i, confidence: "high", why: "a component" },
]);

const CONFIDENCE_ORDER = Object.freeze({ none: 0, low: 1, medium: 2, high: 3 });
const EXECUTABLE_EXTENSIONS = new Set(["exe", "msi", "app", "appimage", "dmg"]);

function extensionOf(path) {
  const match = String(path || "").toLowerCase().match(/\.([a-z0-9]+)$/);
  return match ? match[1] : "";
}

/**
 * Classify one changed path.
 * @returns {{path: string, confidence: "none"|"low"|"medium"|"high", why: string}}
 */
export function classifyChangedPath(path) {
  const clean = String(path || "").trim();
  if (!clean) return { path: "", confidence: "none", why: "no path" };

  for (const signal of EXCLUDE_SIGNALS) {
    if (signal.pattern.test(clean)) {
      return { path: clean, confidence: "none", why: signal.why };
    }
  }

  for (const signal of BOOST_SIGNALS) {
    if (signal.pattern.test(clean)) {
      return { path: clean, confidence: signal.confidence, why: signal.why };
    }
  }

  const extension = extensionOf(clean);
  const confidence = VISUAL_EXTENSIONS[extension];
  if (!confidence) return { path: clean, confidence: "none", why: "not a visual file" };
  return { path: clean, confidence, why: `a .${extension} file` };
}

/**
 * Classify a real thing Neyvia can preview. Desktop apps need either a window
 * identity for Computer Use or a capture receipt; an executable path alone is
 * launchable, but is not dishonestly presented as a captured screen.
 */
export function classifyPreviewTarget(target) {
  const item = typeof target === "string" ? { url: target } : target || {};
  const url = String(item.url || item.endpoint || "").trim();
  const captureUrl = String(
    item.captureUrl || item.screenshotUrl || item.imageUrl || item.capture_url || "",
  ).trim();
  const path = String(item.executablePath || item.executable_path || item.path || "").trim();
  const windowId = String(item.windowId || item.window_id || item.targetWindow || "").trim();
  const processId = Number(item.processId || item.process_id || item.pid || 0);
  const extension = extensionOf(path);

  if (captureUrl) {
    return { kind: "desktop-capture", ready: true, label: "Captured app window", captureUrl, path };
  }
  if (windowId || processId > 0) {
    return {
      kind: "desktop-window",
      ready: false,
      label: "Running app window",
      windowId,
      processId,
      path,
    };
  }
  if (url) return { kind: "web", ready: true, label: "Web preview", url };
  if (EXECUTABLE_EXTENSIONS.has(extension)) {
    return { kind: "executable", ready: false, label: "Built executable", path };
  }
  if (path && ["html", "htm", "svg", "png", "jpg", "jpeg", "webp"].includes(extension)) {
    return { kind: "artifact", ready: false, label: "Rendered artifact", path };
  }
  return { kind: "unknown", ready: false, label: "Preview target unavailable", path };
}

/**
 * Recommend a preview for a set of changes.
 *
 * @param {Array<string|{path?: string, file?: string}>} changes
 * @param {Array<string|object>} targets real preview targets produced by a build or runtime
 */
export function recommendPreview(changes = [], targets = []) {
  const paths = (Array.isArray(changes) ? changes : [])
    .map((change) => (typeof change === "string" ? change : change?.path || change?.file || ""))
    .filter(Boolean);

  const classified = paths.map(classifyChangedPath);
  const visual = classified.filter((row) => row.confidence !== "none");

  const best = visual.reduce(
    (top, row) => (CONFIDENCE_ORDER[row.confidence] > CONFIDENCE_ORDER[top] ? row.confidence : top),
    "none",
  );

  const previewTargets = (Array.isArray(targets) ? targets : [])
    .map(classifyPreviewTarget)
    .filter(target => target.kind !== "unknown");
  const targetReady = previewTargets.some(target => target.ready);
  const hasDesktopTarget = previewTargets.some(target =>
    ["desktop-capture", "desktop-window", "executable"].includes(target.kind),
  );

  return {
    recommended: visual.length > 0 || previewTargets.length > 0,
    confidence: best,
    visualPaths: visual.map((row) => row.path),
    ignoredPaths: classified.filter((row) => row.confidence === "none").map((row) => row.path),
    previewTargets,
    targetReady,
    supportsDesktop: hasDesktopTarget,
    // Carefully worded: this module knows a *file* can affect the screen, not
    // that this particular edit did. Claiming otherwise would need a diff.
    label: previewTargets.length
      ? describePreviewTarget(previewTargets, visual)
      : describePreview(visual, best),
  };
}

export function describePreviewTarget(targets, visual = []) {
  const ready = targets.filter(target => target.ready);
  const desktop = targets.some(target =>
    ["desktop-capture", "desktop-window", "executable"].includes(target.kind),
  );
  if (ready.length) {
    const first = ready[0];
    return `${first.label} ready to inspect${visual.length ? ` · ${visual.length} interface file${visual.length === 1 ? "" : "s"} changed` : ""}`;
  }
  if (desktop) {
    return "Desktop app target ready to launch; capture its window before claiming visual proof";
  }
  return "Preview target declared; waiting for a renderable source";
}

export function describePreview(visual, confidence) {
  if (!visual.length) return "No visible changes expected";
  const count = visual.length;
  const files = `${count} file${count === 1 ? "" : "s"}`;
  if (confidence === "high") return `${files} that affect the interface — worth checking the preview`;
  if (confidence === "medium") return `${files} that may affect the interface — preview to be sure`;
  return `${files} that could affect theming — preview if something looks off`;
}
