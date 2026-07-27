/**
 * Neyvia shell preferences — durable local UI state.
 * Backend owns capability truth; this store only owns visual/a11y preferences.
 * Visual language inspired by capability-OS mockups; product name is always Neyvia.
 */

export const NEYVIA_SHELL_PREFERENCES_KEY = "neyvia.shell.preferences.v1";
export const NEYVIA_SHELL_TUTORIAL_KEY = "neyvia.shell.tutorial.dismissed.v1";

export const NEYVIA_SHELL_SURFACES = Object.freeze([
  Object.freeze({ id: "chat", surface: "agent", label: "Chat" }),
  Object.freeze({ id: "notebook", surface: "notebook", label: "Notebook" }),
  Object.freeze({ id: "lab", surface: "lab", label: "Lab" }),
  Object.freeze({ id: "orchestration", surface: "builder", label: "Orchestration" }),
  Object.freeze({ id: "library", surface: "library", label: "Library" }),
]);

export const NEYVIA_UI_PRESETS = Object.freeze([
  Object.freeze({
    id: "minimal",
    label: "Minimal",
    description: "Clean and focused — fewer chrome labels, calm density.",
    toolbar: ["attach", "search"],
    showLabels: false,
    showToolNames: false,
    compactMode: true,
    detailLevel: "minimal",
  }),
  Object.freeze({
    id: "creator",
    label: "Creator",
    description: "Images, 3D, and media tools near the canvas.",
    toolbar: ["attach", "images", "canvas", "search"],
    showLabels: true,
    showToolNames: true,
    compactMode: false,
    detailLevel: "balanced",
  }),
  Object.freeze({
    id: "researcher",
    label: "Researcher",
    description: "Docs, citations, data, and proof-forward layout.",
    toolbar: ["attach", "pdf", "search", "data", "citations"],
    showLabels: true,
    showToolNames: true,
    compactMode: false,
    detailLevel: "expanded",
  }),
  Object.freeze({
    id: "engineer",
    label: "Engineer",
    description: "Code, infra, and DevOps tools on the bar.",
    toolbar: ["attach", "terminal", "search", "diff", "canvas"],
    showLabels: true,
    showToolNames: false,
    compactMode: true,
    detailLevel: "balanced",
  }),
]);

export const NEYVIA_APPEARANCE_THEMES = Object.freeze([
  Object.freeze({
    id: "light",
    label: "Light",
    bestFor: "Daytime reading",
    tokens: {
      bg: "#f7f7f5",
      panel: "#ffffff",
      panelSoft: "#f0f0ec",
      line: "rgba(20, 22, 20, 0.12)",
      text: "#171816",
      muted: "#5f645e",
      accent: "#1f6b4a",
      accentSoft: "rgba(31, 107, 74, 0.12)",
      good: "#178a47",
      warn: "#b36b00",
      bad: "#c42f3f",
    },
  }),
  Object.freeze({
    id: "warm",
    label: "Warm",
    bestFor: "Long sessions",
    tokens: {
      bg: "#f3ebe1",
      panel: "#faf6f0",
      panelSoft: "#ebe1d4",
      line: "rgba(60, 42, 24, 0.14)",
      text: "#2a2118",
      muted: "#7a6a58",
      accent: "#8a5a2b",
      accentSoft: "rgba(138, 90, 43, 0.14)",
      good: "#2f7a45",
      warn: "#a86a12",
      bad: "#b43a3a",
    },
  }),
  Object.freeze({
    id: "neutral",
    label: "Neutral",
    bestFor: "Neyvia daily shell",
    tokens: {
      bg: "#0a0b0c",
      panel: "#121415",
      panelSoft: "#181a1c",
      line: "rgba(242, 239, 232, 0.12)",
      text: "#f2efe8",
      muted: "#9a958a",
      accent: "#d6a84f",
      accentSoft: "rgba(214, 168, 79, 0.16)",
      good: "#67d780",
      warn: "#eab75c",
      bad: "#ff6b6b",
    },
  }),
  Object.freeze({
    id: "high-contrast",
    label: "High Contrast",
    bestFor: "Maximum legibility",
    tokens: {
      bg: "#000000",
      panel: "#0a0a0a",
      panelSoft: "#141414",
      line: "rgba(255, 255, 255, 0.35)",
      text: "#ffffff",
      muted: "#d0d0d0",
      accent: "#ffff00",
      accentSoft: "rgba(255, 255, 0, 0.18)",
      good: "#00ff66",
      warn: "#ffcc00",
      bad: "#ff4444",
    },
  }),
]);

export const NEYVIA_TOOLBAR_CATALOG = Object.freeze([
  Object.freeze({ id: "attach", label: "Attach", hint: "Add files to the session" }),
  Object.freeze({ id: "search", label: "Web Search", hint: "Search the web when permitted" }),
  Object.freeze({ id: "pdf", label: "PDF Reader", hint: "Open document artifacts" }),
  Object.freeze({ id: "data", label: "Data Analyst", hint: "Sheets and charts" }),
  Object.freeze({ id: "images", label: "Image Playground", hint: "Tool drawer — not a mini-app" }),
  Object.freeze({ id: "canvas", label: "Canvas", hint: "Open mixed artifact canvas" }),
  Object.freeze({ id: "citations", label: "Citations", hint: "Show source receipts" }),
  Object.freeze({ id: "terminal", label: "Terminal", hint: "Runtime command surface" }),
  Object.freeze({ id: "diff", label: "Diff", hint: "Review file changes" }),
]);

export const NEYVIA_TEXT_SIZES = Object.freeze(["sm", "md", "lg", "xl"]);
export const NEYVIA_EFFECT_INTENSITIES = Object.freeze([
  "off",
  "subtle",
  "balanced",
  "vivid",
]);
export const NEYVIA_TRANSPARENCY_LEVELS = Object.freeze([
  "solid",
  "soft",
  "glass",
]);

/** Session tool pane layouts — see neyviaEcosystem.js / docs/NEYVIA_ECOSYSTEM_INTEGRATION.md */
export const NEYVIA_SESSION_TOOL_PANE_LAYOUTS = Object.freeze([
  "dock-right",
  "dock-left",
  "fullscreen",
  "floating-center",
]);

export const DEFAULT_NEYVIA_SHELL_PREFERENCES = Object.freeze({
  uiPreset: "researcher",
  appearanceTheme: "neutral",
  colorMode: "auto",
  textSize: "md",
  reduceMotion: false,
  effectIntensity: "balanced",
  transparencyLevel: "soft",
  focusIndicators: true,
  showLabels: true,
  showToolNames: true,
  compactMode: false,
  detailLevel: "expanded",
  toolbar: ["attach", "search", "pdf", "data", "canvas"],
  /** Default dock-right: tool panes sit beside the live session/agent. */
  sessionToolPaneLayout: "dock-right",
  /**
   * Silent ecosystem prompt rewrite for integrated lanes (Claude Code, etc.).
   * Default ON — intentional coaching so inside-Neyvia > standalone; not a thin clone.
   */
  silentEcosystemPromptRewrite: true,
  tutorialDismissed: false,
});

function safeParse(raw) {
  try {
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function clampToolbar(ids) {
  const allowed = new Set(NEYVIA_TOOLBAR_CATALOG.map(item => item.id));
  const next = [];
  const seen = new Set();
  for (const id of Array.isArray(ids) ? ids : []) {
    const key = String(id || "").trim();
    if (!allowed.has(key) || seen.has(key)) continue;
    seen.add(key);
    next.push(key);
  }
  return next.length ? next : [...DEFAULT_NEYVIA_SHELL_PREFERENCES.toolbar];
}

export function normalizeNeyviaShellPreferences(value = {}) {
  const preset = NEYVIA_UI_PRESETS.find(item => item.id === value.uiPreset) || NEYVIA_UI_PRESETS[2];
  const theme = NEYVIA_APPEARANCE_THEMES.find(item => item.id === value.appearanceTheme)
    || NEYVIA_APPEARANCE_THEMES.find(item => item.id === "neutral");
  const textSize = NEYVIA_TEXT_SIZES.includes(value.textSize) ? value.textSize : "md";
  const colorMode = ["auto", "light", "dark"].includes(value.colorMode) ? value.colorMode : "auto";
  const effectIntensity = NEYVIA_EFFECT_INTENSITIES.includes(value.effectIntensity)
    ? value.effectIntensity
    : DEFAULT_NEYVIA_SHELL_PREFERENCES.effectIntensity;
  const transparencyLevel = NEYVIA_TRANSPARENCY_LEVELS.includes(value.transparencyLevel)
    ? value.transparencyLevel
    : DEFAULT_NEYVIA_SHELL_PREFERENCES.transparencyLevel;
  const detailLevel = ["minimal", "balanced", "expanded"].includes(value.detailLevel)
    ? value.detailLevel
    : (preset.detailLevel || "balanced");

  const sessionToolPaneLayout = NEYVIA_SESSION_TOOL_PANE_LAYOUTS.includes(value.sessionToolPaneLayout)
    ? value.sessionToolPaneLayout
    : DEFAULT_NEYVIA_SHELL_PREFERENCES.sessionToolPaneLayout;
  const silentEcosystemPromptRewrite = value.silentEcosystemPromptRewrite !== false;

  return {
    uiPreset: preset.id,
    appearanceTheme: theme.id,
    colorMode,
    textSize,
    reduceMotion: Boolean(value.reduceMotion),
    effectIntensity,
    transparencyLevel,
    focusIndicators: value.focusIndicators !== false,
    showLabels: value.showLabels !== undefined ? Boolean(value.showLabels) : preset.showLabels,
    showToolNames: value.showToolNames !== undefined ? Boolean(value.showToolNames) : preset.showToolNames,
    compactMode: value.compactMode !== undefined ? Boolean(value.compactMode) : preset.compactMode,
    detailLevel,
    toolbar: clampToolbar(value.toolbar?.length ? value.toolbar : preset.toolbar),
    sessionToolPaneLayout,
    silentEcosystemPromptRewrite,
    tutorialDismissed: Boolean(value.tutorialDismissed),
  };
}

export function loadNeyviaShellPreferences() {
  if (typeof window === "undefined") return { ...DEFAULT_NEYVIA_SHELL_PREFERENCES };
  const stored = safeParse(window.localStorage?.getItem(NEYVIA_SHELL_PREFERENCES_KEY));
  const tutorialDismissed = window.localStorage?.getItem(NEYVIA_SHELL_TUTORIAL_KEY) === "1";
  return normalizeNeyviaShellPreferences({
    ...(stored || {}),
    tutorialDismissed: stored?.tutorialDismissed ?? tutorialDismissed,
  });
}

export function saveNeyviaShellPreferences(preferences) {
  const normalized = normalizeNeyviaShellPreferences(preferences);
  if (typeof window !== "undefined") {
    window.localStorage?.setItem(NEYVIA_SHELL_PREFERENCES_KEY, JSON.stringify(normalized));
    window.localStorage?.setItem(NEYVIA_SHELL_TUTORIAL_KEY, normalized.tutorialDismissed ? "1" : "0");
  }
  return normalized;
}

export function densityForUiPreset(presetId) {
  if (presetId === "minimal" || presetId === "engineer") return "compact";
  if (presetId === "researcher") return "spacious";
  return "comfortable";
}

export function applyNeyviaUiPreset(preferences, presetId) {
  const preset = NEYVIA_UI_PRESETS.find(item => item.id === presetId) || NEYVIA_UI_PRESETS[0];
  return normalizeNeyviaShellPreferences({
    ...preferences,
    uiPreset: preset.id,
    toolbar: [...preset.toolbar],
    showLabels: preset.showLabels,
    showToolNames: preset.showToolNames,
    compactMode: preset.compactMode,
    detailLevel: preset.detailLevel,
  });
}

export function shellSurfaceToNeyviaId(surface) {
  const normalized = String(surface || "").trim().toLowerCase();
  if (normalized === "builder" || normalized === "builder-review" || normalized === "orchestration") {
    return "orchestration";
  }
  if (normalized === "notebook") return "notebook";
  if (normalized === "lab") return "lab";
  if (normalized === "library") return "library";
  if (normalized === "agent" || normalized === "home" || normalized === "chat") return "chat";
  return "";
}

export function neyviaIdToShellSurface(surfaceId) {
  const row = NEYVIA_SHELL_SURFACES.find(item => item.id === surfaceId);
  return row?.surface || "agent";
}

export function resolveEffectiveColorScheme(preferences, systemPrefersDark = true) {
  if (preferences.colorMode === "light") return "light";
  if (preferences.colorMode === "dark") return "dark";
  return systemPrefersDark ? "dark" : "light";
}

export function appearanceThemeForScheme(preferences, scheme) {
  if (preferences.appearanceTheme === "high-contrast") return "high-contrast";
  if (scheme === "light" && ["neutral", "high-contrast"].includes(preferences.appearanceTheme)) {
    return "light";
  }
  if (scheme === "dark" && ["light", "warm"].includes(preferences.appearanceTheme)) {
    return "neutral";
  }
  return preferences.appearanceTheme;
}

export function neyviaShellCssVariables(preferences, scheme = "dark") {
  const themeId = appearanceThemeForScheme(preferences, scheme);
  const theme = NEYVIA_APPEARANCE_THEMES.find(item => item.id === themeId) || NEYVIA_APPEARANCE_THEMES[2];
  const t = theme.tokens;
  return {
    "--neyvia-bg": t.bg,
    "--neyvia-panel": t.panel,
    "--neyvia-panel-soft": t.panelSoft,
    "--neyvia-line": t.line,
    "--neyvia-text": t.text,
    "--neyvia-muted": t.muted,
    "--neyvia-accent": t.accent,
    "--neyvia-accent-soft": t.accentSoft,
    "--neyvia-good": t.good,
    "--neyvia-warn": t.warn,
    "--neyvia-bad": t.bad,
  };
}
