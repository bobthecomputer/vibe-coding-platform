import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import {
  ArrowLeft,
  CircleDashed,
  PauseCircle,
  PlayCircle,
  PlugZap,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from "lucide-react";

import { NEYVIA_RESERVED_RESPONSIBILITIES } from "./neyviaRuntimeInvocation.js";
import {
  closeRuntimeInvocationById,
  findRuntimeInvocation,
  getRuntimeRegistry,
  refreshRuntimeInvocations,
  resumeRuntimeInvocation,
  sessionSurfaceRuntime,
  subscribeRuntimeRegistry,
  suspendRuntimeInvocation,
} from "./neyviaRuntimeStore.js";
import { runtimePresentation, runtimeSurfacePanes } from "./neyviaRuntimePresentation.js";
import { NeyviaRuntimeComposer } from "./NeyviaRuntimeComposer.jsx";

/**
 * `primary-session` surface.
 *
 * The runtime owns the central working area — the ordinary Neyvia chat does not
 * keep running underneath it as if both owned the same space. Neyvia remains the
 * surrounding ecosystem and keeps session identity, durable context, memory,
 * files and artifact custody, permissions, evidence, navigation, runtime status
 * and the route back.
 *
 * Four distinct operations, never conflated:
 *   Suspend  — stop working in it; session, transcript, artifacts and lineage
 *              are kept and it can be resumed without a restart.
 *   Resume   — return to the same invocation and its surrounding session.
 *   Return   — go back to the previous Neyvia surface; the runtime is suspended,
 *              not destroyed.
 *   Close    — end the invocation permanently. It will not resume.
 */

/** Ecosystem services that remain Neyvia's while a runtime owns the surface. */
const RETAINED_SERVICES = Object.freeze([
  ["Session identity", "The Neyvia session owns this runtime, not the other way round."],
  ["Durable context", "Session and constellation context follow you into the runtime."],
  ["Memory", "Memory and context budgets stay coordinated by the shell."],
  ["Files and artifacts", "Custody stays with Neyvia; produced files enter the normal artifact flow."],
  ["Permissions", "Plan → approve gates stay Neyvia-owned."],
  ["Evidence and receipts", "Proof is recorded by Neyvia, never claimed by the runtime."],
  ["Navigation", "Every other Neyvia surface stays one step away."],
]);

function paneItems(invocation, paneId) {
  const returns = invocation?.returns || {};
  if (paneId === "transcript") return returns.messages || [];
  if (paneId === "toolTimeline") {
    return (returns.messages || []).filter(
      item => item && typeof item === "object" && (item.tool || item.kind === "tool"),
    );
  }
  if (paneId === "changes") return returns.changes || [];
  if (paneId === "artifacts") return returns.artifacts || [];
  if (paneId === "receipts") return returns.receipts || [];
  return [];
}

function itemText(item) {
  if (typeof item === "string") return item;
  if (!item || typeof item !== "object") return String(item ?? "");
  return (
    item.text
    || item.message
    || item.label
    || item.path
    || item.artifactId
    || item.id
    || item.kind
    || JSON.stringify(item)
  );
}

export function NeyviaPrimaryRuntimeSurface({ sessionId = null, onReturn }) {
  const [activePaneId, setActivePaneId] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  // The registry lives outside this component, so the surface, the ecosystem
  // host and the chat send path all read the same invocations.
  useSyncExternalStore(subscribeRuntimeRegistry, getRuntimeRegistry, getRuntimeRegistry);

  const surface = useMemo(
    () => sessionSurfaceRuntime(sessionId),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [sessionId, getRuntimeRegistry()],
  );
  const invocation = useMemo(
    () => (surface ? findRuntimeInvocation(surface.invocationId) : null),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [surface, getRuntimeRegistry()],
  );

  const refresh = useCallback(async () => {
    setRefreshing(true);
    try {
      await refreshRuntimeInvocations({ parentSessionId: sessionId });
    } finally {
      setRefreshing(false);
    }
  }, [sessionId]);

  // Reconcile once when the surface takes over, so a resumed runtime shows what
  // the backend recorded while the user was elsewhere.
  useEffect(() => {
    if (!surface?.invocationId) return;
    void refresh();
  }, [surface?.invocationId, refresh]);

  const presentation = runtimePresentation(surface?.runtime);
  const panes = useMemo(() => (invocation ? runtimeSurfacePanes(invocation) : []), [invocation]);
  const activePane =
    panes.find(pane => pane.id === activePaneId) || panes.find(pane => pane.primary) || panes[0] || null;

  if (!surface || !invocation) return null;

  const suspended = invocation.state === "suspended";
  const blocked = invocation.state === "blocked" || !surface.ready;

  // Suspended is a compact resume affordance, not a takeover: the operator has
  // stepped out of the runtime and Neyvia's own surface is visible again.
  if (suspended) {
    return (
      <div
        className="neyvia-primary-runtime-resume"
        data-neyvia-primary-runtime-suspended={surface.runtime}
        role="status"
      >
        <PauseCircle aria-hidden="true" size={14} />
        <span>
          <strong>{presentation.label || surface.runtime} is suspended</strong>
          <small>Its session, transcript, artifacts and lineage are kept. Resuming does not restart it.</small>
        </span>
        <button
          data-runtime-action="resume"
          onClick={() => void resumeRuntimeInvocation(invocation.invocationId)}
          type="button"
        >
          <PlayCircle aria-hidden="true" size={13} /> Resume
        </button>
        <button
          data-runtime-action="close"
          onClick={() =>
            void closeRuntimeInvocationById(invocation.invocationId, "Ended from the suspended state.")
          }
          title="End permanently — this invocation will not resume"
          type="button"
        >
          End session
        </button>
      </div>
    );
  }

  return (
    <section
      aria-label={`${surface.runtime} session surface`}
      className="neyvia-primary-runtime-surface"
      data-neyvia-primary-runtime={surface.runtime}
      data-runtime-accent={presentation.accent}
      data-runtime-kind={presentation.kind}
      data-runtime-ready={surface.ready ? "true" : "false"}
      data-runtime-state={invocation.state}
    >
      <header className="neyvia-primary-runtime-chrome">
        <button
          className="neyvia-primary-runtime-return"
          data-runtime-action="return"
          onClick={() => {
            // Return is a suspension, never a teardown.
            void suspendRuntimeInvocation(
              invocation.invocationId,
              "Operator returned to the Neyvia surface.",
            );
            onReturn?.(surface);
          }}
          title="Go back to Neyvia — this runtime is suspended, not destroyed"
          type="button"
        >
          <ArrowLeft aria-hidden="true" size={14} />
          <span>Back to Neyvia</span>
        </button>
        <div className="neyvia-primary-runtime-identity">
          <PlugZap aria-hidden="true" size={14} />
          <strong>{presentation.label || surface.runtime}</strong>
          {surface.model ? <code>{surface.model}</code> : null}
          <em>session surface</em>
        </div>
        <span className="neyvia-primary-runtime-owner">
          <ShieldCheck aria-hidden="true" size={13} />
          Neyvia ecosystem
        </span>
      </header>

      <p className="neyvia-primary-runtime-summary">{presentation.summary}</p>

      {blocked ? (
        <div className="neyvia-primary-runtime-blocked" role="status">
          <CircleDashed aria-hidden="true" size={18} />
          <strong>This runtime is not available yet</strong>
          <p>{surface.readinessDetail || "The backend has not reported this runtime as ready."}</p>
          {surface.problems?.length ? (
            <ul>
              {surface.problems.map(problem => (
                <li key={problem}>{problem}</li>
              ))}
            </ul>
          ) : null}
          <p className="neyvia-primary-runtime-truth">
            The session surface is reserved for it, but nothing has been started and no
            output has been produced. Connect the runtime, or go back to Neyvia — the
            surrounding session is intact either way.
          </p>
        </div>
      ) : (
        <div className="neyvia-primary-runtime-body">
          <nav aria-label={`${presentation.label} panes`} className="neyvia-primary-runtime-panes">
            {panes.map(pane => (
              <button
                aria-pressed={activePane?.id === pane.id}
                className={activePane?.id === pane.id ? "is-active" : undefined}
                data-runtime-pane={pane.id}
                key={pane.id}
                onClick={() => setActivePaneId(pane.id)}
                title={pane.detail}
                type="button"
              >
                {pane.label}
                {pane.count ? <em>{pane.count}</em> : null}
              </button>
            ))}
          </nav>

          <div className="neyvia-primary-runtime-pane" data-runtime-pane-active={activePane?.id || ""}>
            {activePane && paneItems(invocation, activePane.id).length ? (
              <ol>
                {paneItems(invocation, activePane.id).map((item, index) => (
                  <li key={`${activePane.id}-${index}`}>{itemText(item)}</li>
                ))}
              </ol>
            ) : (
              <p className="neyvia-primary-runtime-empty" role="status">
                {activePane
                  ? `${presentation.label || surface.runtime} supports ${activePane.label.toLowerCase()}, but the backend has not returned any for this invocation yet. Nothing is simulated here.`
                  : "This runtime declares no panes."}
              </p>
            )}
          </div>
          <NeyviaRuntimeComposer invocation={invocation} />
        </div>
      )}

      <div className="neyvia-primary-runtime-actions" role="group" aria-label="Runtime lifecycle">
        <button disabled={refreshing} onClick={() => void refresh()} type="button">
          <RefreshCw aria-hidden="true" size={13} />
          {refreshing ? "Checking…" : "Check for output"}
        </button>
        <button
          data-runtime-action="suspend"
          onClick={() => void suspendRuntimeInvocation(invocation.invocationId)}
          title="Pause without leaving — resumable, nothing restarts"
          type="button"
        >
          <PauseCircle aria-hidden="true" size={13} /> Suspend
        </button>
        <button
          className="is-destructive"
          data-runtime-action="close"
          onClick={() =>
            void closeRuntimeInvocationById(invocation.invocationId, "Ended from the runtime surface.")
          }
          title="End this runtime session permanently — it will not resume"
          type="button"
        >
          <XCircle aria-hidden="true" size={13} /> End session (cannot resume)
        </button>
      </div>

      <footer className="neyvia-primary-runtime-services" aria-label="Neyvia services around this runtime">
        <span>Still Neyvia while {presentation.label || surface.runtime} drives the session</span>
        <dl>
          {RETAINED_SERVICES.map(([label, detail]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{detail}</dd>
            </div>
          ))}
        </dl>
        <small>Never delegated: {NEYVIA_RESERVED_RESPONSIBILITIES.join(", ")}.</small>
      </footer>
    </section>
  );
}

export default NeyviaPrimaryRuntimeSurface;
