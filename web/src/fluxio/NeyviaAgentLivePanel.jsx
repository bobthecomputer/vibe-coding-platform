import { useCallback, useEffect, useMemo, useRef, useSyncExternalStore } from "react";
import { ArrowLeft, Clock, FlaskConical, ShieldCheck, Sparkles } from "lucide-react";

import {
  agentLiveView,
  clearActiveMissionHandoff,
  getActiveMissionHandoff,
  getMissionStore,
  missionRecord,
  subscribeMissionStore,
  watchMission,
} from "./neyviaMissionStore.js";
import { adapterForArtifact } from "./neyviaEmbeddedWorkspace.js";
import { openNeyviaEmbeddedWorkspace } from "./NeyviaEcosystemHost.jsx";

/**
 * Agent Live — the working room for one mission.
 *
 * Same records Builder reads, live emphasis: current activity, runtime state,
 * approvals, evidence, returned artifacts, and the ability to exercise a
 * delivered result in place. There is no second copy of mission state here; the
 * shared projection store is the only source.
 *
 * It also knows how the user arrived. A handoff from Builder carries the
 * mission, the dated event, the artifact and the intent, and this panel acts on
 * it: focusing the event that was clicked, or opening the artifact that was
 * meant to be exercised.
 */

function eventTime(value) {
  if (!value) return "—";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return String(value);
  return parsed.toLocaleString();
}

export function NeyviaAgentLivePanel({ missionId = "", onReturnToBuilder }) {
  const focusedEventRef = useRef(null);
  const exercisedRef = useRef("");
  useSyncExternalStore(subscribeMissionStore, getMissionStore, getMissionStore);

  const handoff = getActiveMissionHandoff();
  const id = String(missionId || handoff?.missionId || "").trim();

  const view = useMemo(
    () => (id ? agentLiveView(id) : null),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [id, getMissionStore()],
  );
  const record = useMemo(
    () => (id ? missionRecord(id) : null),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [id, getMissionStore()],
  );

  // Agent Live joins the same refcounted subscription Builder uses; watching a
  // mission from both surfaces still opens exactly one backend poll.
  useEffect(() => {
    if (!id) return undefined;
    return watchMission(id, "agent-live");
  }, [id]);

  const openArtifact = useCallback(
    (artifact, originEventId = null) => {
      if (!artifact) return;
      openNeyviaEmbeddedWorkspace({
        adapterId: adapterForArtifact(artifact),
        title: artifact.label || artifact.artifactId || "Delivered artifact",
        subtitle: `Mission ${id}`,
        parentMissionId: id,
        contentRef: artifact.contentRef,
        originEventId: originEventId || artifact.producedByEventId || null,
        context: {
          artifactId: artifact.artifactId,
          mediaType: artifact.mediaType || null,
        },
        presentation: "inline-card",
      });
    },
    [id],
  );

  // Arrived to exercise a delivered result: make it immediately available
  // through the embedded-workspace system, once per handoff.
  useEffect(() => {
    if (!handoff || handoff.intent !== "exercise" || !handoff.artifact) return;
    const key = `${handoff.missionId}:${handoff.artifact.artifactId}`;
    if (exercisedRef.current === key) return;
    exercisedRef.current = key;
    openArtifact(handoff.artifact, handoff.timelineEventId);
  }, [handoff, openArtifact]);

  // Arrived from a particular dated event: bring it into view.
  useEffect(() => {
    if (!handoff?.timelineEventId) return;
    focusedEventRef.current?.scrollIntoView?.({ block: "center", behavior: "smooth" });
  }, [handoff?.timelineEventId, view?.messages?.length]);

  if (!id || !view) return null;

  const artifacts = view.artifacts || [];
  const approvals = view.approvals || [];
  const evidence = view.evidence || [];

  return (
    <section
      aria-label="Agent Live"
      className="neyvia-agent-live"
      data-mission-id={id}
      data-mission-live={view.live ? "true" : "false"}
      data-neyvia-agent-live="true"
    >
      <header className="neyvia-agent-live-head">
        <div>
          <span>
            <Sparkles aria-hidden="true" size={13} /> Agent Live
          </span>
          <strong>{view.title}</strong>
          <p>
            {view.live ? "Working" : "Not running"} · {view.status}
            {view.runtime?.runtime ? ` · ${view.runtime.runtime}` : ""}
            {view.detailLoaded ? "" : " · detail still loading"}
          </p>
        </div>
        {handoff?.missionId === id ? (
          <button
            className="neyvia-agent-live-return"
            data-mission-handoff="return"
            onClick={() => {
              const target = handoff.returnTo?.surface || "builder";
              clearActiveMissionHandoff();
              onReturnToBuilder?.({ ...handoff, surface: target });
            }}
            type="button"
          >
            <ArrowLeft aria-hidden="true" size={13} /> Back to Builder
          </button>
        ) : null}
      </header>

      {handoff?.missionId === id ? (
        <p className="neyvia-agent-live-arrival" data-arrival-intent={handoff.intent}>
          {handoff.intent === "exercise"
            ? `Opened to exercise ${handoff.artifact?.label || "a delivered result"}.`
            : handoff.timelineEventId
              ? `Opened from a Builder event at ${eventTime(handoff.timelineEventAt)}.`
              : "Opened from the Builder mission row."}
        </p>
      ) : null}

      <div className="neyvia-agent-live-grid">
        <div className="neyvia-agent-live-stream">
          <h4>Activity</h4>
          {view.messages.length ? (
            <ol>
              {view.messages.map(event => {
                const focused = handoff?.timelineEventId === event.eventId;
                return (
                  <li
                    data-agent-live-event={event.eventId}
                    data-focused={focused ? "true" : "false"}
                    key={event.eventId}
                    ref={focused ? focusedEventRef : null}
                  >
                    <time dateTime={event.at || undefined}>
                      <Clock aria-hidden="true" size={11} /> {eventTime(event.at)}
                    </time>
                    <div>
                      <strong>{event.kind}</strong>
                      {event.actor || event.runtime ? <em>{event.actor || event.runtime}</em> : null}
                      {event.message ? <p>{event.message}</p> : null}
                    </div>
                  </li>
                );
              })}
            </ol>
          ) : (
            <p className="neyvia-agent-live-empty" role="status">
              No activity recorded for this mission yet. Nothing is shown that the backend
              has not reported.
            </p>
          )}
        </div>

        <aside className="neyvia-agent-live-side">
          <section>
            <h4>Delivered</h4>
            {artifacts.length ? (
              <ul>
                {artifacts.map(artifact => (
                  <li key={artifact.artifactId}>
                    <div>
                      <strong>{artifact.label}</strong>
                      <small>{artifact.kind}</small>
                    </div>
                    <button
                      data-agent-live-action="exercise"
                      onClick={() => openArtifact(artifact)}
                      type="button"
                    >
                      <FlaskConical aria-hidden="true" size={12} /> Open here
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="neyvia-agent-live-empty">Nothing delivered yet.</p>
            )}
          </section>

          <section>
            <h4>Approvals</h4>
            {approvals.length ? (
              <ul>
                {approvals.map((approval, index) => (
                  <li key={`approval-${index}`}>
                    {typeof approval === "string"
                      ? approval
                      : approval?.label || approval?.action || approval?.id || "approval"}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="neyvia-agent-live-empty">No approvals pending.</p>
            )}
          </section>

          <section>
            <h4>
              <ShieldCheck aria-hidden="true" size={12} /> Evidence
            </h4>
            {evidence.length ? (
              <ul>
                {evidence.map((item, index) => (
                  <li key={`evidence-${index}`}>
                    {typeof item === "string" ? item : item?.label || item?.kind || item?.id || "receipt"}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="neyvia-agent-live-empty">
                No evidence returned. Receipts appear here only when the backend records them.
              </p>
            )}
          </section>

          {record?.eventCursor != null ? (
            <p className="neyvia-agent-live-source">
              Shared mission records · {record.events.length} held · incremental from the
              mission event log.
            </p>
          ) : null}
        </aside>
      </div>
    </section>
  );
}

export default NeyviaAgentLivePanel;
