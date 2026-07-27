import { useMemo, useState } from "react";
import {
  AlertTriangle,
  BellOff,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  CircleDot,
  Clock,
  GitBranch,
  MessageSquare,
  Network,
  ShieldAlert,
} from "lucide-react";

import {
  NEYVIA_ATTENTION_FILTERS,
  attentionReasonMeta,
  filterInboxGroups,
  groupThreadsByProject,
} from "./neyviaAttentionInbox.js";

/**
 * The attention inbox view.
 *
 * Calm hierarchy: obligations at the top with the strongest weight, accepted
 * work collapsed at the bottom. Group headers carry counts so the shape of the
 * user's attention is readable before any row is.
 *
 * Lifecycle controls (settle, snooze, reopen) render only when the backend can
 * actually persist the decision. In derived mode the grouping is still real —
 * it comes from live mission and conversation signals — and the panel says
 * plainly that decisions cannot be stored yet, rather than offering a control
 * that would forget.
 */

const REASON_ICONS = {
  "approval-required": ShieldAlert,
  "security-decision": ShieldAlert,
  "verification-failed": AlertTriangle,
  "runtime-unavailable": AlertTriangle,
  "answer-required": MessageSquare,
  snoozed: BellOff,
  accepted: CheckCircle2,
  closed: CheckCircle2,
};

const SNOOZE_CHOICES = Object.freeze([
  { id: "1h", label: "1 hour", ms: 60 * 60 * 1000 },
  { id: "tomorrow", label: "Tomorrow", ms: 24 * 60 * 60 * 1000 },
  { id: "week", label: "Next week", ms: 7 * 24 * 60 * 60 * 1000 },
]);

function shortTime(value) {
  if (!value) return "";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "";
  const delta = Date.now() - parsed.getTime();
  const minutes = Math.round(delta / 60000);
  if (minutes < 1) return "now";
  if (minutes < 60) return `${minutes}m`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h`;
  const days = Math.round(hours / 24);
  if (days < 7) return `${days}d`;
  return parsed.toLocaleDateString();
}

function ThreadRow({
  thread,
  selected,
  opening,
  durableLifecycle,
  onOpen,
  onSettle,
  onReopen,
  onSnooze,
}) {
  const [snoozeOpen, setSnoozeOpen] = useState(false);
  const Icon =
    thread.kind === "orchestration" ? Network : thread.branchKind === "question" ? GitBranch : MessageSquare;
  const primaryReason = thread.blockingReasons[0] || thread.reasons[0] || "";
  const ReasonIcon = REASON_ICONS[primaryReason] || CircleDot;
  const reasonLabel = attentionReasonMeta(primaryReason)?.label || "";

  return (
    <li
      className="neyvia-attention-row"
      data-attention-derivation={thread.derivation}
      data-attention-state={thread.attentionState}
      data-conversation-id={thread.conversationId || ""}
      data-mission-id={thread.missionId || ""}
      data-thread-blocking={thread.blockingReasons.length ? "true" : "false"}
    >
      <button
        aria-current={selected ? "true" : undefined}
        className={`neyvia-attention-open${selected ? " is-selected" : ""}`}
        data-conversation-opening={opening ? "true" : "false"}
        onClick={() => onOpen(thread)}
        title={thread.title}
        type="button"
      >
        <Icon aria-hidden="true" size={13} />
        <span className="neyvia-attention-title">{thread.title}</span>
        <span className="neyvia-attention-meta">
          {thread.unreadMeaningfulChanges > 0 ? (
            <em className="neyvia-attention-unread">{thread.unreadMeaningfulChanges}</em>
          ) : null}
          <small>{shortTime(thread.settledAt || thread.lastMeaningfulActivityAt)}</small>
        </span>
        {reasonLabel ? (
          <span className="neyvia-attention-reason" data-blocking={thread.blockingReasons.length ? "true" : "false"}>
            <ReasonIcon aria-hidden="true" size={11} />
            {reasonLabel}
            {thread.escapedSnooze ? " · snoozed, but still blocking" : ""}
          </span>
        ) : null}
        {thread.branch ? <code className="neyvia-attention-branch">{thread.branch}</code> : null}
      </button>

      {durableLifecycle ? (
        <span className="neyvia-attention-actions">
          {thread.attentionState === "settled" ? (
            <button
              data-attention-action="reopen"
              onClick={() => onReopen(thread)}
              title="Bring this back into your attention"
              type="button"
            >
              Reopen
            </button>
          ) : (
            <>
              {thread.attentionState === "ready-for-review" ? (
                <button
                  data-attention-action="settle"
                  onClick={() => onSettle(thread)}
                  title="Accept this work — it leaves your attention but stays searchable"
                  type="button"
                >
                  Accept
                </button>
              ) : null}
              <button
                aria-expanded={snoozeOpen}
                data-attention-action="snooze"
                disabled={thread.blockingReasons.length > 0}
                onClick={() => setSnoozeOpen(current => !current)}
                title={
                  thread.blockingReasons.length
                    ? "Blocking decisions cannot be snoozed"
                    : "Stop asking for attention until later"
                }
                type="button"
              >
                <BellOff aria-hidden="true" size={12} />
              </button>
              {snoozeOpen ? (
                <span className="neyvia-attention-snooze-menu" role="menu">
                  {SNOOZE_CHOICES.map(choice => (
                    <button
                      key={choice.id}
                      onClick={() => {
                        onSnooze(thread, new Date(Date.now() + choice.ms).toISOString());
                        setSnoozeOpen(false);
                      }}
                      role="menuitem"
                      type="button"
                    >
                      {choice.label}
                    </button>
                  ))}
                </span>
              ) : null}
            </>
          )}
        </span>
      ) : null}
    </li>
  );
}

export function NeyviaAttentionInbox({
  inbox,
  activeConversationId = "",
  openingId = "",
  projectLabels = {},
  groupByProject = false,
  onOpenThread,
  onSettle,
  onReopen,
  onSnooze,
}) {
  const [filterId, setFilterId] = useState("open");
  // Settled stays collapsed by default: accepted work should leave the field of
  // view without being deleted.
  const [collapsed, setCollapsed] = useState(() => ({ settled: true }));

  const groups = useMemo(() => filterInboxGroups(inbox, filterId), [inbox, filterId]);
  const projectGroups = useMemo(
    () =>
      groupByProject
        ? groupThreadsByProject(
            groups.flatMap(group => group.threads),
            { labels: projectLabels },
          )
        : [],
    [groupByProject, groups, projectLabels],
  );

  if (!inbox) return null;

  const durable = inbox.durableLifecycle === true;

  const renderThread = thread => (
    <ThreadRow
      durableLifecycle={durable}
      key={thread.threadId}
      onOpen={onOpenThread}
      onReopen={onReopen}
      onSettle={onSettle}
      onSnooze={onSnooze}
      opening={openingId === thread.conversationId}
      selected={thread.conversationId === activeConversationId}
      thread={thread}
    />
  );

  return (
    <div
      className="neyvia-attention-inbox"
      data-attention-derived={durable ? "false" : "true"}
      data-attention-needs-action={inbox.needsActionCount}
      data-neyvia-attention-inbox="true"
    >
      <div className="neyvia-attention-filters" role="tablist" aria-label="Attention filter">
        {NEYVIA_ATTENTION_FILTERS.map(filter => {
          const count = filter.states.reduce((total, id) => total + (inbox.counts[id] || 0), 0);
          return (
            <button
              aria-selected={filterId === filter.id}
              className={filterId === filter.id ? "is-active" : undefined}
              data-attention-filter={filter.id}
              key={filter.id}
              onClick={() => setFilterId(filter.id)}
              role="tab"
              type="button"
            >
              {filter.label}
              {count ? <em>{count}</em> : null}
            </button>
          );
        })}
      </div>

      {groupByProject ? (
        <div className="neyvia-attention-groups" role="list">
          {projectGroups.map(group => (
            <section className="neyvia-attention-group" data-project-id={group.id} key={group.id}>
              <header>
                <strong>{group.label}</strong>
                <span>{group.threads.length}</span>
              </header>
              <ul>{group.threads.map(renderThread)}</ul>
            </section>
          ))}
        </div>
      ) : (
        <div className="neyvia-attention-groups" role="list">
          {groups.map(group => {
            if (!group.threads.length) return null;
            const isCollapsed = collapsed[group.id] === true;
            return (
              <section
                className="neyvia-attention-group"
                data-attention-group={group.id}
                data-attention-tone={group.tone}
                key={group.id}
              >
                <header>
                  <button
                    aria-expanded={!isCollapsed}
                    onClick={() =>
                      setCollapsed(current => ({ ...current, [group.id]: !isCollapsed }))
                    }
                    type="button"
                  >
                    {isCollapsed ? (
                      <ChevronRight aria-hidden="true" size={12} />
                    ) : (
                      <ChevronDown aria-hidden="true" size={12} />
                    )}
                    <strong>{group.label}</strong>
                    <span>{group.threads.length}</span>
                  </button>
                  <p>{group.detail}</p>
                </header>
                {!isCollapsed ? <ul>{group.threads.map(renderThread)}</ul> : null}
              </section>
            );
          })}
        </div>
      )}

      {!groups.some(group => group.threads.length) ? (
        <p className="neyvia-attention-empty" role="status">
          Nothing here. {filterId === "open" ? "No open obligations." : "No threads match this filter."}
        </p>
      ) : null}

      {/*
        Truthful mode disclosure. In derived mode the grouping is real but the
        user's settle/snooze decisions cannot be stored, so those controls are
        not offered at all rather than offered and forgotten.
      */}
      <p className="neyvia-attention-disclosure" data-attention-mode={durable ? "durable" : "derived"}>
        <Clock aria-hidden="true" size={11} />
        {inbox.disclosure}
      </p>
    </div>
  );
}

export default NeyviaAttentionInbox;
