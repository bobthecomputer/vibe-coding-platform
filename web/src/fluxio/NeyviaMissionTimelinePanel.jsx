import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { ArrowUpRight, Clock, History } from "lucide-react";

import {
  builderTimeline,
  getMissionStore,
  missionRecord,
  openMissionHandoff,
  subscribeMissionStore,
  watchMission,
} from "./neyviaMissionStore.js";
import { adapterForArtifact } from "./neyviaEmbeddedWorkspace.js";
import { openNeyviaEmbeddedWorkspace } from "./NeyviaEcosystemHost.jsx";

/**
 * Builder's per-mission projection: the complete dated sequence of events for
 * the selected task, plus what it delivered.
 *
 * Same records Agent Live reads — Builder is the supervisory and historical
 * view of them, Agent Live is the live room. The window is rendered in slices
 * so a long timeline stays cheap, and every row can hand off to Agent Live
 * carrying the mission, the timeline position and the artifact identity.
 */

export const NEYVIA_MISSION_HANDOFF_EVENT = "neyvia:mission-handoff";

/** Publish a Builder → Agent Live transition. */
export function emitMissionHandoff(handoff) {
  if (typeof window === "undefined" || !handoff) return;
  window.dispatchEvent(new CustomEvent(NEYVIA_MISSION_HANDOFF_EVENT, { detail: handoff }));
}

const PAGE_SIZE = 60;

function eventTime(value) {
  if (!value) return "—";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return String(value);
  return parsed.toLocaleString();
}

export function NeyviaMissionTimelinePanel({
  missionId = "",
  onOpenAgentLive,
  compact = false,
}) {
  const [extraPages, setExtraPages] = useState(0);
  // Subscribing to the shared store means Builder re-renders from the same
  // records the incremental event poller updates — no second fetch.
  const missionSnapshot = useSyncExternalStore(
    subscribeMissionStore,
    getMissionStore,
    getMissionStore,
  );

  const id = String(missionId || "").trim();

  useEffect(() => {
    if (!id) return undefined;
    return watchMission(id, "builder-timeline");
  }, [id]);

  const record = useMemo(
    () => (id ? missionRecord(id) : null),
    [id, extraPages, missionSnapshot],
  );
  const window_ = useMemo(
    () => (id ? builderTimeline(id, { limit: PAGE_SIZE * (extraPages + 1) }) : null),
    [id, extraPages, missionSnapshot],
  );

  const handoffTo = useCallback(
    (options = {}) => {
      // Publishing through the shared store is what makes Agent Live able to
      // act on how the user arrived; the event is only the navigation signal.
      const handoff = openMissionHandoff(id, { origin: "builder", intent: "inspect", ...options });
      if (!handoff) return;
      emitMissionHandoff(handoff);
      onOpenAgentLive?.(handoff);
    },
    [id, onOpenAgentLive],
  );

  if (!id) return null;

  const events = window_?.events || [];
  const artifacts = record?.artifacts || [];

  return (
    <section
      aria-label="Mission timeline"
      className={`neyvia-mission-timeline${compact ? " is-compact" : ""}`}
      data-mission-id={id}
      data-neyvia-mission-timeline="true"
      data-timeline-total={window_?.total ?? 0}
    >
      <header>
        <div>
          <span>
            <History aria-hidden="true" size={13} /> Dated sequence
          </span>
          <strong>
            {window_?.total ?? 0} recorded event{(window_?.total ?? 0) === 1 ? "" : "s"}
          </strong>
          <p>
            {record?.timelineLoadedAt
              ? "Loaded from the mission detail, then extended incrementally from the event log."
              : "Waiting for this mission's detail to load."}
          </p>
        </div>
        <button
          data-mission-handoff="open-agent-live"
          onClick={() => handoffTo({ intent: "work" })}
          type="button"
        >
          Open in Agent Live <ArrowUpRight aria-hidden="true" size={13} />
        </button>
      </header>

      {window_?.hasMore ? (
        <button
          className="neyvia-mission-timeline-more"
          data-mission-timeline-load-earlier="true"
          onClick={() => setExtraPages(current => current + 1)}
          type="button"
        >
          Load earlier events
        </button>
      ) : null}

      {events.length ? (
        <ol className="neyvia-mission-timeline-events">
          {events
            .slice()
            .reverse()
            .map(event => (
              <li key={event.eventId} data-event-kind={event.kind}>
                <time dateTime={event.at || undefined}>
                  <Clock aria-hidden="true" size={11} /> {eventTime(event.at)}
                </time>
                <div>
                  <strong>{event.kind}</strong>
                  {event.actor || event.runtime ? (
                    <em>{event.actor || event.runtime}</em>
                  ) : null}
                  {event.message ? <p>{event.message}</p> : null}
                </div>
                <button
                  aria-label={`Open Agent Live at ${event.kind}`}
                  onClick={() => handoffTo({ timelineEventId: event.eventId, intent: "inspect" })}
                  type="button"
                >
                  Open here
                </button>
              </li>
            ))}
        </ol>
      ) : (
        <p className="neyvia-mission-timeline-empty">
          No events recorded for this mission yet. Nothing is shown that the backend has
          not reported.
        </p>
      )}

      {artifacts.length ? (
        <div className="neyvia-mission-timeline-artifacts">
          <span>Delivered</span>
          <ul>
            {artifacts.map(artifact => (
              <li key={artifact.artifactId}>
                <div>
                  <strong>{artifact.label}</strong>
                  <small>{artifact.kind}</small>
                </div>
                <button
                  onClick={() =>
                    openNeyviaEmbeddedWorkspace({
                      adapterId: adapterForArtifact(artifact),
                      title: artifact.label,
                      subtitle: `Mission ${id}`,
                      parentMissionId: id,
                      contentRef: artifact.contentRef,
                      originEventId: artifact.producedByEventId,
                      context: { artifactId: artifact.artifactId },
                      presentation: "inline-card",
                    })
                  }
                  type="button"
                >
                  Open here
                </button>
                <button
                  onClick={() => handoffTo({ artifactId: artifact.artifactId, intent: "exercise" })}
                  type="button"
                >
                  Exercise in Agent Live
                </button>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}

export default NeyviaMissionTimelinePanel;
