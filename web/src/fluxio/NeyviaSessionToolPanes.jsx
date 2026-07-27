import { useEffect, useMemo, useRef } from "react";
import {
  Expand,
  Minimize2,
  PanelLeft,
  PanelRight,
  Square,
  X,
} from "lucide-react";

import {
  describeEcosystemBenefitsForTool,
  NEYVIA_SESSION_PANE_LAYOUTS,
  normalizeSessionPaneLayout,
  sessionToolPaneMeta,
  shouldKeepSessionPaneMounted,
} from "./neyviaEcosystem.js";
import { NeyviaToolIcon } from "./NeyviaToolVisuals.jsx";

/**
 * Session tool pane frame — dock / float / fullscreen.
 * Separate space: focus + interact without interrupting the other agent session.
 */
export function NeyviaSessionToolPaneFrame({
  paneId,
  title,
  subtitle,
  layout = "dock-right",
  focused = true,
  reduceMotion = false,
  onFocus,
  onClose,
  onExpandFullscreen,
  onRestoreLayout,
  children,
}) {
  const frameRef = useRef(null);
  const resolvedLayout = normalizeSessionPaneLayout(layout);
  const meta = sessionToolPaneMeta(paneId);
  const benefits = useMemo(() => describeEcosystemBenefitsForTool(paneId), [paneId]);

  useEffect(() => {
    if (!focused || !frameRef.current) return undefined;
    const focusable = frameRef.current.querySelector(
      'button:not(:disabled), [href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])',
    );
    focusable?.focus?.();
    return undefined;
  }, [focused, paneId, resolvedLayout]);

  return (
    <aside
      aria-label={`${title || meta?.label || paneId} session tool pane`}
      className={[
        "neyvia-session-tool-pane",
        `layout-${resolvedLayout}`,
        focused ? "is-focused" : "is-background",
        reduceMotion ? "reduce-motion" : "",
      ].filter(Boolean).join(" ")}
      data-focused={focused ? "true" : "false"}
      data-neyvia-session-tool-pane={paneId}
      data-pane-layout={resolvedLayout}
      onMouseDown={() => onFocus?.(paneId)}
      ref={frameRef}
      role="complementary"
    >
      <header className="neyvia-session-tool-pane-chrome">
        <button
          aria-label={`Focus ${title || paneId}`}
          className="neyvia-session-tool-pane-title"
          onClick={() => onFocus?.(paneId)}
          type="button"
        >
          <NeyviaToolIcon size={14} toolId={paneId === "managed-cli" ? "terminal" : paneId} />
          <span>
            <strong>{title || meta?.label || paneId}</strong>
            {subtitle ? <small>{subtitle}</small> : null}
          </span>
        </button>
        <div className="neyvia-session-tool-pane-actions" role="group" aria-label="Pane controls">
          {resolvedLayout === "fullscreen" ? (
            <button
              aria-label="Restore pane layout"
              onClick={() => onRestoreLayout?.(paneId)}
              title="Restore layout"
              type="button"
            >
              <Minimize2 aria-hidden="true" size={14} />
            </button>
          ) : (
            <button
              aria-label="Expand pane to fullscreen"
              onClick={() => onExpandFullscreen?.(paneId)}
              title="Fullscreen"
              type="button"
            >
              <Expand aria-hidden="true" size={14} />
            </button>
          )}
          <button aria-label={`Close ${title || paneId}`} onClick={() => onClose?.(paneId)} type="button">
            <X aria-hidden="true" size={14} />
          </button>
        </div>
      </header>
      {benefits.length ? (
        <div className="neyvia-session-tool-pane-benefits" data-neyvia-ecosystem-benefits="true">
          <em>Inside Neyvia</em>
          <ul>
            {benefits.slice(0, 3).map(item => (
              <li key={item.id}>{item.copy}</li>
            ))}
          </ul>
        </div>
      ) : null}
      <div className="neyvia-session-tool-pane-body">{children}</div>
    </aside>
  );
}

/**
 * Host for session tool panes. Lazy-mounts focused (+ one warm) pane bodies.
 * Tear down when closed. Respects reduce-motion via CSS data attributes.
 */
export function NeyviaSessionToolPaneHost({
  openPaneIds = [],
  focusedPaneId = null,
  layout = "dock-right",
  layoutOverrides = null,
  reduceMotion = false,
  onFocusPane,
  onClosePane,
  onExpandFullscreen,
  onRestoreLayout,
  renderPane,
}) {
  const resolvedLayout = normalizeSessionPaneLayout(layout);
  const ids = Array.isArray(openPaneIds) ? openPaneIds.filter(Boolean) : [];
  if (!ids.length) return null;

  const focused = focusedPaneId && ids.includes(focusedPaneId) ? focusedPaneId : ids[ids.length - 1];
  const effectiveLayoutFor = paneId => {
    const override = layoutOverrides && layoutOverrides[paneId];
    return normalizeSessionPaneLayout(override || resolvedLayout);
  };

  const primaryLayout = effectiveLayoutFor(focused);
  const layoutMeta = NEYVIA_SESSION_PANE_LAYOUTS.find(item => item.id === primaryLayout);

  return (
    <div
      aria-label="Session tool panes"
      className={`neyvia-session-tool-pane-host layout-${primaryLayout}`}
      data-focused-pane={focused || ""}
      data-neyvia-session-tool-pane-host="true"
      data-open-count={ids.length}
      data-pane-layout={primaryLayout}
      data-reduce-motion={reduceMotion ? "true" : "false"}
    >
      <div className="neyvia-session-tool-pane-tabs" role="tablist" aria-label="Open session tools">
        <span className="neyvia-session-tool-pane-layout-hint" title={layoutMeta?.description}>
          {primaryLayout === "dock-left" ? <PanelLeft aria-hidden="true" size={12} /> : null}
          {primaryLayout === "dock-right" ? <PanelRight aria-hidden="true" size={12} /> : null}
          {primaryLayout === "floating-center" ? <Square aria-hidden="true" size={12} /> : null}
          {primaryLayout === "fullscreen" ? <Expand aria-hidden="true" size={12} /> : null}
          <em>{layoutMeta?.label || primaryLayout}</em>
        </span>
        {ids.map(paneId => {
          const meta = sessionToolPaneMeta(paneId);
          const selected = paneId === focused;
          return (
            <button
              aria-selected={selected}
              className={selected ? "is-active" : undefined}
              key={paneId}
              onClick={() => onFocusPane?.(paneId)}
              role="tab"
              type="button"
            >
              <NeyviaToolIcon size={12} toolId={paneId === "managed-cli" ? "terminal" : paneId} />
              <span>{meta?.label || paneId}</span>
              <i
                aria-label={`Close ${meta?.label || paneId}`}
                onClick={event => {
                  event.stopPropagation();
                  onClosePane?.(paneId);
                }}
                onKeyDown={event => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    event.stopPropagation();
                    onClosePane?.(paneId);
                  }
                }}
                role="button"
                tabIndex={0}
              >
                <X aria-hidden="true" size={11} />
              </i>
            </button>
          );
        })}
      </div>

      {ids.map(paneId => {
        const mounted = shouldKeepSessionPaneMounted(paneId, ids, focused, 2);
        if (!mounted) return null;
        const isFocused = paneId === focused;
        const paneLayout = effectiveLayoutFor(paneId);
        const meta = sessionToolPaneMeta(paneId);
        return (
          <NeyviaSessionToolPaneFrame
            focused={isFocused}
            key={paneId}
            layout={paneLayout}
            onClose={onClosePane}
            onExpandFullscreen={onExpandFullscreen}
            onFocus={onFocusPane}
            onRestoreLayout={onRestoreLayout}
            paneId={paneId}
            reduceMotion={reduceMotion}
            subtitle="Ecosystem session surface — co-present with the other agent"
            title={meta?.label || paneId}
          >
            {typeof renderPane === "function" ? renderPane(paneId, { focused: isFocused, layout: paneLayout }) : null}
          </NeyviaSessionToolPaneFrame>
        );
      })}
    </div>
  );
}

export function openSessionToolPaneState(currentIds, paneId) {
  const id = String(paneId || "").trim();
  if (!id) return { openPaneIds: currentIds, focusedPaneId: null };
  const next = currentIds.includes(id) ? currentIds : [...currentIds, id];
  return { openPaneIds: next, focusedPaneId: id };
}

export function closeSessionToolPaneState(currentIds, focusedPaneId, paneId) {
  const id = String(paneId || "").trim();
  const next = currentIds.filter(item => item !== id);
  const focused = focusedPaneId === id ? (next[next.length - 1] || null) : focusedPaneId;
  return { openPaneIds: next, focusedPaneId: focused };
}
