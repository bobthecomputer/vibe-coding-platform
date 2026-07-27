import {
  applyNeyviaUiPreset,
  NEYVIA_APPEARANCE_THEMES,
  NEYVIA_EFFECT_INTENSITIES,
  NEYVIA_TOOLBAR_CATALOG,
  NEYVIA_TRANSPARENCY_LEVELS,
  NEYVIA_UI_PRESETS,
} from "./neyviaShellPreferences.js";
import { NEYVIA_APP_ICON_PATHS } from "./neyviaToolVisuals.js";
import { NEYVIA_SESSION_PANE_LAYOUTS } from "./neyviaEcosystem.js";

/**
 * Neyvia Appearance & Accessibility settings.
 * Persists through onChange → parent saveNeyviaShellPreferences.
 * Hooks for specialists: data-neyvia-shell-settings, data-neyvia-a11y-controls.
 *
 * @param {"all"|"appearance"|"accessibility"|"ecosystem"} [sections]
 */
export function NeyviaShellSettingsPanel({
  preferences,
  onChange,
  sections = "all",
}) {
  const showChrome = sections === "all" || sections === "appearance";
  const showAppearance = sections === "all" || sections === "appearance";
  const showA11y = sections === "all" || sections === "accessibility";
  const showEcosystem = sections === "all" || sections === "ecosystem" || sections === "appearance";
  const update = patch => onChange?.({ ...preferences, ...patch });
  const toggleToolbar = toolId => {
    const current = Array.isArray(preferences.toolbar) ? preferences.toolbar : [];
    const next = current.includes(toolId)
      ? current.filter(id => id !== toolId)
      : [...current, toolId];
    update({ toolbar: next });
  };
  const textSizeIndex = Math.max(0, ["sm", "md", "lg", "xl"].indexOf(preferences.textSize));
  const effectIntensityIndex = Math.max(
    0,
    NEYVIA_EFFECT_INTENSITIES.indexOf(preferences.effectIntensity),
  );
  const transparencyLevelIndex = Math.max(
    0,
    NEYVIA_TRANSPARENCY_LEVELS.indexOf(preferences.transparencyLevel),
  );

  return (
    <div
      className="neyvia-shell-settings"
      data-neyvia-shell-settings="true"
      data-neyvia-settings-sections={sections}
    >
      {showChrome ? (
        <section aria-labelledby="neyvia-ui-presets-heading">
          <div className="neyvia-settings-section-head">
            <h3 id="neyvia-ui-presets-heading">UI presets</h3>
            <p>Shape chrome density and default tools for how you work in Neyvia.</p>
          </div>
          <div className="neyvia-preset-grid" role="list">
            {NEYVIA_UI_PRESETS.map(preset => {
              const active = preferences.uiPreset === preset.id;
              return (
                <button
                  aria-pressed={active}
                  className={active ? "is-active" : undefined}
                  key={preset.id}
                  onClick={() => onChange?.(applyNeyviaUiPreset(preferences, preset.id))}
                  role="listitem"
                  type="button"
                >
                  <strong>{preset.label}</strong>
                  <span>{preset.description}</span>
                </button>
              );
            })}
          </div>
        </section>
      ) : null}

      {showChrome ? (
        <section aria-labelledby="neyvia-toolbar-heading">
          <div className="neyvia-settings-section-head">
            <h3 id="neyvia-toolbar-heading">Toolbar customization</h3>
            <p>Choose which tools appear on the session bar. Image Playground stays a tool — not a rival app.</p>
          </div>
          <div className="neyvia-toolbar-picker" role="group" aria-label="Toolbar tools">
            {NEYVIA_TOOLBAR_CATALOG.map(tool => {
              const checked = (preferences.toolbar || []).includes(tool.id);
              return (
                <label key={tool.id}>
                  <input
                    checked={checked}
                    onChange={() => toggleToolbar(tool.id)}
                    type="checkbox"
                  />
                  <span>
                    <strong>{tool.label}</strong>
                    <small>{tool.hint}</small>
                  </span>
                </label>
              );
            })}
          </div>
          <div className="neyvia-toggle-row" role="group" aria-label="Toolbar labels">
            <label>
              <input
                checked={Boolean(preferences.showLabels)}
                onChange={event => update({ showLabels: event.target.checked })}
                type="checkbox"
              />
              Show surface labels
            </label>
            <label>
              <input
                checked={Boolean(preferences.showToolNames)}
                onChange={event => update({ showToolNames: event.target.checked })}
                type="checkbox"
              />
              Show tool names
            </label>
            <label>
              <input
                checked={Boolean(preferences.compactMode)}
                onChange={event => update({ compactMode: event.target.checked })}
                type="checkbox"
              />
              Compact mode
            </label>
          </div>
        </section>
      ) : null}

      {showAppearance ? (
        <section aria-labelledby="neyvia-brand-heading" data-neyvia-about-brand="true">
          <div className="neyvia-settings-section-head">
            <h3 id="neyvia-brand-heading">About · Neyvia brand</h3>
            <p>
              Desktop app mark lives at <code>{NEYVIA_APP_ICON_PATHS.svg}</code>. Branding is Neyvia only —
              not Fluxio lockups.
            </p>
          </div>
          <div className="neyvia-app-icon-paths neyvia-settings-app-icon" data-neyvia-app-icons="true">
            <svg
              aria-hidden="true"
              className="neyvia-settings-app-icon-preview"
              height="56"
              role="img"
              viewBox="0 0 512 512"
              width="56"
            >
              <title>Neyvia app icon</title>
              <rect fill="#031534" height="512" rx="112" width="512" />
              <path d="M38 386 147 151l100 166-57 74H55Z" fill="#0b2c73" />
              <path d="m474 386-109-235-100 166 57 74h135Z" fill="#123f98" />
              <path d="M161 482c23-79 111-81 97-159-10-53-61-61-29-130-18 89 66 86 69 150 4 72-59 88-65 139Z" fill="#1f6fff" />
              <path d="m256 36 15 51 51 15-51 15-15 51-15-51-51-15 51-15Z" fill="#f5b94c" />
            </svg>
            <div>
              <strong>App icon source of truth</strong>
              <code>{NEYVIA_APP_ICON_PATHS.svg}</code>
              <code>{NEYVIA_APP_ICON_PATHS.png}</code>
              <code>{NEYVIA_APP_ICON_PATHS.ico}</code>
              <code>{NEYVIA_APP_ICON_PATHS.brandDoc}</code>
              <code>{NEYVIA_APP_ICON_PATHS.brandRefs}</code>
            </div>
          </div>
        </section>
      ) : null}

      {showAppearance ? (
        <section aria-labelledby="neyvia-appearance-heading">
          <div className="neyvia-settings-section-head">
            <h3 id="neyvia-appearance-heading">Appearance</h3>
            <p>Light, Warm, Neutral, and High Contrast themes for academic-quality reading.</p>
          </div>
          <div className="neyvia-theme-swatches" role="radiogroup" aria-label="Appearance theme">
            {NEYVIA_APPEARANCE_THEMES.map(theme => {
              const selected = preferences.appearanceTheme === theme.id;
              return (
                <button
                  aria-checked={selected}
                  className={selected ? "is-active" : undefined}
                  key={theme.id}
                  onClick={() => update({ appearanceTheme: theme.id })}
                  role="radio"
                  style={{
                    "--swatch-bg": theme.tokens.bg,
                    "--swatch-panel": theme.tokens.panel,
                    "--swatch-accent": theme.tokens.accent,
                    "--swatch-text": theme.tokens.text,
                  }}
                  type="button"
                >
                  <span className="neyvia-theme-preview" aria-hidden="true">
                    <i /><b /><em />
                  </span>
                  <strong>{theme.label}</strong>
                  <small>{theme.bestFor}</small>
                </button>
              );
            })}
          </div>
          <div className="neyvia-segmented" role="radiogroup" aria-label="Color mode">
            {["auto", "light", "dark"].map(mode => (
              <button
                aria-checked={preferences.colorMode === mode}
                className={preferences.colorMode === mode ? "is-active" : undefined}
                key={mode}
                onClick={() => update({ colorMode: mode })}
                role="radio"
                type="button"
              >
                {mode[0].toUpperCase() + mode.slice(1)}
              </button>
            ))}
          </div>
          <div className="neyvia-effect-control-grid" data-neyvia-effect-controls="true">
            <label className="neyvia-text-size">
              <span id="neyvia-effect-intensity-label">Visual effects</span>
              <input
                aria-labelledby="neyvia-effect-intensity-label"
                aria-valuetext={preferences.effectIntensity || "balanced"}
                max={NEYVIA_EFFECT_INTENSITIES.length - 1}
                min={0}
                onChange={event =>
                  update({
                    effectIntensity:
                      NEYVIA_EFFECT_INTENSITIES[Number(event.target.value)] || "balanced",
                  })
                }
                step={1}
                type="range"
                value={effectIntensityIndex}
              />
              <em>{preferences.effectIntensity || "balanced"}</em>
            </label>
            <label className="neyvia-text-size">
              <span id="neyvia-transparency-level-label">Transparency</span>
              <input
                aria-labelledby="neyvia-transparency-level-label"
                aria-valuetext={preferences.transparencyLevel || "soft"}
                max={NEYVIA_TRANSPARENCY_LEVELS.length - 1}
                min={0}
                onChange={event =>
                  update({
                    transparencyLevel:
                      NEYVIA_TRANSPARENCY_LEVELS[Number(event.target.value)] || "soft",
                  })
                }
                step={1}
                type="range"
                value={transparencyLevelIndex}
              />
              <em>{preferences.transparencyLevel || "soft"}</em>
            </label>
          </div>
        </section>
      ) : null}

      {showEcosystem ? (
        <section aria-labelledby="neyvia-ecosystem-heading" data-neyvia-ecosystem-settings="true">
          <div className="neyvia-settings-section-head">
            <h3 id="neyvia-ecosystem-heading">Ecosystem · session tool panes</h3>
            <p>
              Neyvia is an ecosystem — tools placed in a session get a real interface pane that stays
              co-present with the other agent. Layout persists in <code>neyviaShellPreferences</code>.
            </p>
          </div>
          <div className="neyvia-pane-layout-grid" role="radiogroup" aria-label="Session tool pane layout">
            {NEYVIA_SESSION_PANE_LAYOUTS.map(layout => {
              const active = (preferences.sessionToolPaneLayout || "dock-right") === layout.id;
              return (
                <button
                  aria-checked={active}
                  className={active ? "is-active" : undefined}
                  key={layout.id}
                  onClick={() => update({ sessionToolPaneLayout: layout.id })}
                  role="radio"
                  type="button"
                >
                  <strong>{layout.label}</strong>
                  <span>{layout.description}</span>
                </button>
              );
            })}
          </div>
          <div className="neyvia-toggle-row" role="group" aria-label="Ecosystem coaching">
            <label>
              <input
                checked={preferences.silentEcosystemPromptRewrite !== false}
                onChange={event => update({ silentEcosystemPromptRewrite: event.target.checked })}
                type="checkbox"
              />
              Silent ecosystem prompt rewrite for integrated lanes (Claude Code, Grok Build) — default ON
            </label>
          </div>
          <p className="neyvia-settings-footnote">
            Silent rewrite is intentional ecosystem coaching so inside-Neyvia outperforms standalone CLIs.
            It does not turn Neyvia into a thin clone, and chrome stays Neyvia.
          </p>
        </section>
      ) : null}

      {showA11y ? (
        <section aria-labelledby="neyvia-a11y-heading" data-neyvia-a11y-controls="true">
          <div className="neyvia-settings-section-head">
            <h3 id="neyvia-a11y-heading">Accessibility</h3>
            <p>Keyboard-first controls, readable type, and motion that respects your preference.</p>
          </div>
          <label className="neyvia-text-size">
            <span id="neyvia-text-size-label">Text size</span>
            <input
              aria-labelledby="neyvia-text-size-label"
              aria-valuetext={String(preferences.textSize || "md").toUpperCase()}
              list="neyvia-text-size-marks"
              max={3}
              min={0}
              onChange={event => {
                const sizes = ["sm", "md", "lg", "xl"];
                update({ textSize: sizes[Number(event.target.value)] || "md" });
              }}
              step={1}
              type="range"
              value={textSizeIndex}
            />
            <datalist id="neyvia-text-size-marks">
              <option value="0" label="S" />
              <option value="1" label="M" />
              <option value="2" label="L" />
              <option value="3" label="XL" />
            </datalist>
            <em aria-hidden="true">{String(preferences.textSize || "md").toUpperCase()}</em>
          </label>
          <div className="neyvia-toggle-row" role="group" aria-label="Motion and focus">
            <label>
              <input
                checked={Boolean(preferences.reduceMotion)}
                onChange={event => update({ reduceMotion: event.target.checked })}
                type="checkbox"
              />
              Reduce motion
            </label>
            <label>
              <input
                checked={preferences.focusIndicators !== false}
                onChange={event => update({ focusIndicators: event.target.checked })}
                type="checkbox"
              />
              High-visibility focus indicators
            </label>
          </div>
        </section>
      ) : null}
    </div>
  );
}
