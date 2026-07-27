from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


CONVERSATION_KINDS = {"chat", "orchestration"}
TITLE_MODES = {"off", "suggest", "automatic"}
ATTENTION_STATES = {
    "needs-action",
    "active",
    "ready-for-review",
    "quiet",
    "settled",
}
TERMINAL_CONVERSATION_STATUSES = {
    "completed",
    "done",
    "failed",
    "stopped",
    "cancelled",
    "canceled",
}
QUESTION_BRANCH_ALLOWED_PREFIXES = (
    "artifact.read",
    "browser.read",
    "context.read",
    "conversation.read",
    "file.read",
    "git.read",
    "log.read",
    "mcp.resource.read",
    "search.",
    "shell.read",
)
AGENT_LIFECYCLE_STAGES = (
    "requested",
    "allocating",
    "packing_context",
    "isolating_workspace",
    "connecting_tools",
    "ready",
    "working",
    "waiting",
    "input_required",
    "completed",
    "failed",
    "cancelled",
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _decode(value: str | None, fallback: Any) -> Any:
    if not value:
        return fallback
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return fallback


def _tokens(value: object) -> list[str]:
    return list(dict.fromkeys(re.findall(r"[\w]+", str(value or "").casefold(), flags=re.UNICODE)))


def _fingerprint(*values: object) -> str:
    normalized = " ".join(sorted(set(token for value in values for token in _tokens(value))))
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:24] if normalized else ""


def generated_title(value: object, *, limit: int = 72) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    text = re.sub(r"^(please|could you|can you|i would like you to|i want you to)\s+", "", text, flags=re.I)
    if not text:
        return "New conversation"
    first = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)[0].strip(" .:-")
    if len(first.split()) < 3 and len(text.split()) >= 3:
        first = text
    if len(first) > limit:
        first = first[: limit - 1].rstrip(" ,.;:-") + "…"
    return first[:1].upper() + first[1:] if first else "New conversation"


class NeyviaConversationStore:
    """Crash-proof conversations, context, and dependency-aware agent graphs."""

    def __init__(self, root: str | Path, *, database_path: str | Path | None = None) -> None:
        self.root = Path(root).resolve()
        self.database_path = Path(database_path) if database_path else self.root / ".agent_control" / "crashproof.sqlite3"
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.fts_available = False
        self._ensure_schema()

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database_path, timeout=30.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=FULL")
        connection.execute("PRAGMA busy_timeout=30000")
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            yield connection
        finally:
            connection.close()

    def _ensure_schema(self) -> None:
        with self._connection() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    conversation_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL DEFAULT '',
                    kind TEXT NOT NULL CHECK(kind IN ('chat', 'orchestration')),
                    parent_conversation_id TEXT,
                    branch_kind TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL,
                    generated_title TEXT NOT NULL DEFAULT '',
                    title_mode TEXT NOT NULL DEFAULT 'automatic',
                    title_locked INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'active',
                    attention_state TEXT NOT NULL DEFAULT 'active',
                    lifecycle_state TEXT NOT NULL DEFAULT 'active',
                    settled_at TEXT,
                    settled_by TEXT,
                    settlement_reason TEXT,
                    snoozed_until TEXT,
                    snooze_reason TEXT,
                    next_wake_condition TEXT,
                    project_id TEXT NOT NULL DEFAULT '',
                    branch TEXT NOT NULL DEFAULT '',
                    pull_request_json TEXT NOT NULL DEFAULT '{}',
                    unread_meaningful_changes INTEGER NOT NULL DEFAULT 0,
                    capability_policy_json TEXT NOT NULL DEFAULT '{}',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    topic_fingerprint TEXT NOT NULL DEFAULT '',
                    revision INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_meaningful_activity_at TEXT NOT NULL,
                    deleted_at TEXT,
                    FOREIGN KEY(parent_conversation_id) REFERENCES conversations(conversation_id)
                );
                CREATE INDEX IF NOT EXISTS idx_conversations_recent
                    ON conversations(deleted_at, last_meaningful_activity_at DESC);
                CREATE INDEX IF NOT EXISTS idx_conversations_parent
                    ON conversations(parent_conversation_id, last_meaningful_activity_at DESC);

                CREATE TABLE IF NOT EXISTS conversation_turns (
                    turn_id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    detail TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT '',
                    turn_kind TEXT NOT NULL DEFAULT 'dialogue',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    meaningful INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(conversation_id) REFERENCES conversations(conversation_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_conversation_turns_order
                    ON conversation_turns(conversation_id, created_at, turn_id);

                CREATE TABLE IF NOT EXISTS conversation_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    meaningful INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(conversation_id) REFERENCES conversations(conversation_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS context_atoms (
                    atom_id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    content TEXT NOT NULL,
                    evidence_turn_id TEXT,
                    confidence REAL NOT NULL DEFAULT 1.0,
                    freshness_expires_at TEXT,
                    supersedes_atom_id TEXT,
                    permission_scope_json TEXT NOT NULL DEFAULT '{}',
                    topic_fingerprint TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    deleted_at TEXT,
                    FOREIGN KEY(conversation_id) REFERENCES conversations(conversation_id) ON DELETE CASCADE,
                    FOREIGN KEY(evidence_turn_id) REFERENCES conversation_turns(turn_id) ON DELETE SET NULL,
                    FOREIGN KEY(supersedes_atom_id) REFERENCES context_atoms(atom_id) ON DELETE SET NULL
                );
                CREATE INDEX IF NOT EXISTS idx_context_atoms_conversation
                    ON context_atoms(conversation_id, deleted_at, updated_at DESC);

                CREATE TABLE IF NOT EXISTS agent_nodes (
                    node_id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    parent_node_id TEXT,
                    durable_task_id TEXT,
                    title TEXT NOT NULL,
                    objective TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'queued',
                    lifecycle_stage TEXT NOT NULL DEFAULT 'requested',
                    runtime TEXT NOT NULL DEFAULT '',
                    assigned_scope_json TEXT NOT NULL DEFAULT '[]',
                    capabilities_json TEXT NOT NULL DEFAULT '[]',
                    progress_json TEXT NOT NULL DEFAULT '{}',
                    result_summary_json TEXT NOT NULL DEFAULT '{}',
                    wave INTEGER NOT NULL DEFAULT 0,
                    revision INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(conversation_id) REFERENCES conversations(conversation_id) ON DELETE CASCADE,
                    FOREIGN KEY(parent_node_id) REFERENCES agent_nodes(node_id) ON DELETE SET NULL
                );
                CREATE INDEX IF NOT EXISTS idx_agent_nodes_conversation
                    ON agent_nodes(conversation_id, wave, created_at);

                CREATE TABLE IF NOT EXISTS agent_dependencies (
                    conversation_id TEXT NOT NULL,
                    from_node_id TEXT NOT NULL,
                    to_node_id TEXT NOT NULL,
                    dependency_kind TEXT NOT NULL DEFAULT 'finish_to_start',
                    created_at TEXT NOT NULL,
                    PRIMARY KEY(conversation_id, from_node_id, to_node_id),
                    FOREIGN KEY(conversation_id) REFERENCES conversations(conversation_id) ON DELETE CASCADE,
                    FOREIGN KEY(from_node_id) REFERENCES agent_nodes(node_id) ON DELETE CASCADE,
                    FOREIGN KEY(to_node_id) REFERENCES agent_nodes(node_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS synthesis_runs (
                    synthesis_id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    recommendation TEXT NOT NULL DEFAULT '',
                    rationale TEXT NOT NULL DEFAULT '',
                    candidate_node_ids_json TEXT NOT NULL DEFAULT '[]',
                    evidence_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(conversation_id) REFERENCES conversations(conversation_id) ON DELETE CASCADE
                );
                """
            )
            existing_columns = {
                str(row["name"])
                for row in connection.execute("PRAGMA table_info(conversations)")
            }
            lifecycle_columns = {
                "attention_state": "TEXT NOT NULL DEFAULT 'active'",
                "lifecycle_state": "TEXT NOT NULL DEFAULT 'active'",
                "settled_at": "TEXT",
                "settled_by": "TEXT",
                "settlement_reason": "TEXT",
                "snoozed_until": "TEXT",
                "snooze_reason": "TEXT",
                "next_wake_condition": "TEXT",
                "project_id": "TEXT NOT NULL DEFAULT ''",
                "branch": "TEXT NOT NULL DEFAULT ''",
                "pull_request_json": "TEXT NOT NULL DEFAULT '{}'",
                "unread_meaningful_changes": "INTEGER NOT NULL DEFAULT 0",
            }
            for name, definition in lifecycle_columns.items():
                if name not in existing_columns:
                    connection.execute(
                        f"ALTER TABLE conversations ADD COLUMN {name} {definition}"
                    )
            try:
                connection.execute(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS conversation_search_fts USING fts5(
                        conversation_id UNINDEXED,
                        source_id UNINDEXED,
                        source_kind UNINDEXED,
                        title,
                        content,
                        tags,
                        tokenize='unicode61 remove_diacritics 2'
                    )
                    """
                )
                self.fts_available = True
            except sqlite3.OperationalError:
                self.fts_available = False
            connection.commit()

    def create_conversation(
        self,
        *,
        workspace_id: str = "",
        kind: str = "chat",
        parent_conversation_id: str | None = None,
        branch_kind: str = "",
        title: str = "",
        title_mode: str = "automatic",
        capability_policy: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        conversation_id: str | None = None,
        now: str | None = None,
    ) -> dict[str, Any]:
        normalized_kind = str(kind or "chat").strip().lower()
        normalized_title_mode = str(title_mode or "automatic").strip().lower()
        if normalized_kind not in CONVERSATION_KINDS:
            raise ValueError(f"unknown conversation kind: {kind}")
        if normalized_title_mode not in TITLE_MODES:
            raise ValueError(f"unknown title mode: {title_mode}")
        timestamp = now or utc_now_iso()
        conversation_id = conversation_id or f"conversation_{uuid.uuid4().hex}"
        if parent_conversation_id:
            self.get_conversation(parent_conversation_id)
        visible_title = generated_title(title) if title else "New conversation"
        generated = visible_title if title and normalized_title_mode != "off" else ""
        policy = capability_policy or {"mode": "standard", "readOnly": False}
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                INSERT INTO conversations (
                    conversation_id, workspace_id, kind, parent_conversation_id, branch_kind,
                    title, generated_title, title_mode, title_locked, status,
                    capability_policy_json, metadata_json, topic_fingerprint,
                    created_at, updated_at, last_meaningful_activity_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?)
                """,
                (
                    conversation_id,
                    str(workspace_id or "").strip(),
                    normalized_kind,
                    parent_conversation_id,
                    str(branch_kind or "").strip(),
                    visible_title,
                    generated,
                    normalized_title_mode,
                    int(bool(title and normalized_title_mode == "off")),
                    _json(policy),
                    _json(metadata or {}),
                    _fingerprint(title, metadata or {}),
                    timestamp,
                    timestamp,
                    timestamp,
                ),
            )
            self._append_event(connection, conversation_id, "conversation.created", {"kind": normalized_kind, "branchKind": branch_kind}, True, timestamp)
            self._index_row(connection, conversation_id, conversation_id, "conversation", visible_title, "", f"{normalized_kind} {branch_kind}")
            connection.commit()
        return self.get_conversation(conversation_id)

    def create_question_branch(
        self,
        parent_conversation_id: str,
        *,
        question: str,
        title_mode: str = "automatic",
        now: str | None = None,
    ) -> dict[str, Any]:
        parent = self.get_conversation(parent_conversation_id)
        branch = self.create_conversation(
            workspace_id=parent["workspaceId"],
            kind=parent["kind"],
            parent_conversation_id=parent_conversation_id,
            branch_kind="question",
            title=question,
            title_mode=title_mode,
            capability_policy={
                "mode": "ask",
                "readOnly": True,
                "allowedActionPrefixes": list(QUESTION_BRANCH_ALLOWED_PREFIXES),
                "mutationAllowed": False,
                "publicCommunicationAllowed": False,
                "spendAllowed": False,
            },
            metadata={"inheritsContextFrom": parent_conversation_id},
            now=now,
        )
        self.append_turn(branch["conversationId"], role="user", content=question, source="question-branch", now=now)
        return self.get_conversation(branch["conversationId"], include_turns=True)

    def get_conversation(self, conversation_id: str, *, include_turns: bool = False) -> dict[str, Any]:
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM conversations WHERE conversation_id = ?", (conversation_id,)).fetchone()
            if not row:
                raise KeyError(conversation_id)
            conversation = self._conversation_from_row(row)
            if include_turns:
                turns = connection.execute(
                    "SELECT * FROM conversation_turns WHERE conversation_id = ? ORDER BY created_at, turn_id",
                    (conversation_id,),
                ).fetchall()
                conversation["turns"] = [self._turn_from_row(turn) for turn in turns]
        return conversation

    def get_conversation_page(
        self,
        conversation_id: str,
        *,
        turn_limit: int = 80,
        before_turn_id: str = "",
    ) -> dict[str, Any]:
        """Return one newest-first query page, rendered in chronological order."""

        bounded_limit = max(1, min(int(turn_limit), 200))
        normalized_before = str(before_turn_id or "").strip()
        with self._connection() as connection:
            conversation_row = connection.execute(
                "SELECT * FROM conversations WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchone()
            if not conversation_row:
                raise KeyError(conversation_id)
            parameters: list[Any] = [conversation_id]
            boundary = ""
            if normalized_before:
                before = connection.execute(
                    "SELECT conversation_id, created_at FROM "
                    "conversation_turns WHERE turn_id = ?",
                    (normalized_before,),
                ).fetchone()
                if (
                    not before
                    or before["conversation_id"] != conversation_id
                ):
                    raise ValueError(
                        "beforeTurnId is not part of this conversation"
                    )
                boundary = str(before["created_at"])
                parameters.extend(
                    [boundary, boundary, normalized_before]
                )
            where_boundary = (
                "AND (created_at < ? OR "
                "(created_at = ? AND turn_id < ?))"
                if boundary
                else ""
            )
            parameters.append(bounded_limit + 1)
            rows = connection.execute(
                "SELECT * FROM conversation_turns "
                "WHERE conversation_id = ? "
                f"{where_boundary} "
                "ORDER BY created_at DESC, turn_id DESC LIMIT ?",
                tuple(parameters),
            ).fetchall()
            total_turns = int(
                connection.execute(
                    "SELECT COUNT(*) AS count FROM conversation_turns "
                    "WHERE conversation_id = ?",
                    (conversation_id,),
                ).fetchone()["count"]
            )
        has_earlier = len(rows) > bounded_limit
        selected = list(rows[:bounded_limit])
        selected.reverse()
        turns = [self._turn_from_row(row) for row in selected]
        conversation = self._conversation_from_row(conversation_row)
        conversation["turns"] = turns
        conversation["turnPage"] = {
            "schema": "neyvia.conversation-turn-page.v1",
            "returnedTurns": len(turns),
            "totalTurns": total_turns,
            "hasEarlierTurns": has_earlier,
            "beforeTurnId": (
                str(turns[0]["turnId"])
                if has_earlier and turns
                else ""
            ),
            "turnLimit": bounded_limit,
        }
        return conversation

    def get_turn(self, turn_id: str) -> dict[str, Any]:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM conversation_turns WHERE turn_id = ?",
                (str(turn_id or "").strip(),),
            ).fetchone()
        if not row:
            raise KeyError(turn_id)
        return self._turn_from_row(row)

    def list_conversations(
        self,
        *,
        workspace_id: str | None = None,
        kind: str | None = None,
        parent_conversation_id: str | None = None,
        include_deleted: bool = False,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if not include_deleted:
            clauses.append("deleted_at IS NULL")
        if workspace_id is not None:
            clauses.append("workspace_id = ?")
            params.append(workspace_id)
        if kind is not None:
            if kind not in CONVERSATION_KINDS:
                raise ValueError(f"unknown conversation kind: {kind}")
            clauses.append("kind = ?")
            params.append(kind)
        if parent_conversation_id is not None:
            clauses.append("parent_conversation_id = ?")
            params.append(parent_conversation_id)
        query = "SELECT * FROM conversations"
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY last_meaningful_activity_at DESC, conversation_id LIMIT ?"
        params.append(max(1, min(int(limit), 1000)))
        with self._connection() as connection:
            rows = connection.execute(query, tuple(params)).fetchall()
        return [self._conversation_from_row(row) for row in rows]

    def attention_inbox(
        self,
        *,
        query: str = "",
        filter_state: str = "",
        project_id: str = "",
        limit: int = 80,
    ) -> dict[str, Any]:
        normalized_filter = str(filter_state or "").strip().casefold()
        if normalized_filter and normalized_filter not in ATTENTION_STATES:
            raise ValueError(f"unknown attention filter: {filter_state}")
        normalized_query = str(query or "").strip().casefold()
        normalized_project = str(project_id or "").strip()
        rows = self.list_conversations(limit=max(1, min(int(limit or 80), 500)))
        threads = []
        for row in rows:
            thread = self._attention_thread(row)
            if normalized_filter and thread["attentionState"] != normalized_filter:
                continue
            if normalized_project and thread["projectId"] != normalized_project:
                continue
            if normalized_query:
                haystack = " ".join(
                    str(thread.get(key) or "")
                    for key in (
                        "title",
                        "conversationId",
                        "missionId",
                        "projectId",
                        "workspaceId",
                    )
                ).casefold()
                if normalized_query not in haystack:
                    continue
            threads.append(thread)
        counts = {state: 0 for state in ATTENTION_STATES}
        for thread in threads:
            counts[thread["attentionState"]] += 1
        return {
            "schema": "neyvia.attention.inbox.v1",
            "generatedAt": utc_now_iso(),
            "threads": threads,
            "counts": counts,
        }

    def settle_conversation(
        self,
        conversation_id: str,
        *,
        settlement_reason: str,
        settled_by: str = "user",
        now: str | None = None,
    ) -> dict[str, Any]:
        reason = str(settlement_reason or "").strip()
        if not reason:
            raise ValueError("settlementReason is required")
        timestamp = now or utc_now_iso()
        with self._connection() as connection:
            row = self._required_conversation_row(connection, conversation_id)
            blocking = self._blocking_attention_reasons(row)
            if blocking:
                raise RuntimeError(
                    "Conversation cannot be settled while blocking attention is open: "
                    + ", ".join(blocking)
                )
            connection.execute(
                """
                UPDATE conversations
                SET attention_state = 'settled', lifecycle_state = 'settled',
                    settled_at = ?, settled_by = ?, settlement_reason = ?,
                    snoozed_until = NULL, snooze_reason = NULL,
                    next_wake_condition = NULL, revision = revision + 1,
                    updated_at = ?
                WHERE conversation_id = ?
                """,
                (
                    timestamp,
                    str(settled_by or "user").strip() or "user",
                    reason,
                    timestamp,
                    conversation_id,
                ),
            )
            self._append_event(
                connection,
                conversation_id,
                "attention.settled",
                {"settlementReason": reason, "settledBy": settled_by or "user"},
                True,
                timestamp,
            )
            connection.commit()
        return self.get_conversation(conversation_id)

    def reopen_conversation(
        self,
        conversation_id: str,
        *,
        reason: str = "",
        now: str | None = None,
    ) -> dict[str, Any]:
        timestamp = now or utc_now_iso()
        with self._connection() as connection:
            row = self._required_conversation_row(connection, conversation_id)
            state = self._derived_attention_state(row, ignore_settlement=True)
            connection.execute(
                """
                UPDATE conversations
                SET attention_state = ?, lifecycle_state = 'active',
                    settled_at = NULL, settled_by = NULL, settlement_reason = NULL,
                    revision = revision + 1, updated_at = ?
                WHERE conversation_id = ?
                """,
                (state, timestamp, conversation_id),
            )
            self._append_event(
                connection,
                conversation_id,
                "attention.reopened",
                {"reason": str(reason or "").strip()},
                True,
                timestamp,
            )
            connection.commit()
        return self.get_conversation(conversation_id)

    def snooze_conversation(
        self,
        conversation_id: str,
        *,
        snoozed_until: str = "",
        until_event: str = "",
        snooze_reason: str = "",
        now: str | None = None,
    ) -> dict[str, Any]:
        wake_at = str(snoozed_until or "").strip()
        wake_event = str(until_event or "").strip()
        if not wake_at and not wake_event:
            raise ValueError("snoozedUntil or untilEvent is required")
        if wake_at:
            try:
                datetime.fromisoformat(wake_at.replace("Z", "+00:00"))
            except ValueError as exc:
                raise ValueError("snoozedUntil must be an ISO-8601 timestamp") from exc
        timestamp = now or utc_now_iso()
        with self._connection() as connection:
            row = self._required_conversation_row(connection, conversation_id)
            if row["settled_at"]:
                raise RuntimeError("A settled conversation must be reopened before snoozing")
            blocking = self._blocking_attention_reasons(row)
            if blocking:
                raise RuntimeError(
                    "Blocking attention cannot be snoozed: " + ", ".join(blocking)
                )
            connection.execute(
                """
                UPDATE conversations
                SET attention_state = 'quiet', lifecycle_state = 'snoozed',
                    snoozed_until = ?, snooze_reason = ?,
                    next_wake_condition = ?, revision = revision + 1,
                    updated_at = ?
                WHERE conversation_id = ?
                """,
                (
                    wake_at or None,
                    str(snooze_reason or "").strip() or None,
                    wake_event or None,
                    timestamp,
                    conversation_id,
                ),
            )
            self._append_event(
                connection,
                conversation_id,
                "attention.snoozed",
                {"snoozedUntil": wake_at or None, "untilEvent": wake_event or None},
                True,
                timestamp,
            )
            connection.commit()
        return self.get_conversation(conversation_id)

    def wake_conversation(
        self,
        conversation_id: str,
        *,
        now: str | None = None,
    ) -> dict[str, Any]:
        timestamp = now or utc_now_iso()
        with self._connection() as connection:
            row = self._required_conversation_row(connection, conversation_id)
            state = self._derived_attention_state(row, ignore_snooze=True)
            connection.execute(
                """
                UPDATE conversations
                SET attention_state = ?, lifecycle_state = 'active',
                    snoozed_until = NULL, snooze_reason = NULL,
                    next_wake_condition = NULL, revision = revision + 1,
                    updated_at = ?
                WHERE conversation_id = ?
                """,
                (state, timestamp, conversation_id),
            )
            self._append_event(
                connection,
                conversation_id,
                "attention.woken",
                {},
                True,
                timestamp,
            )
            connection.commit()
        return self.get_conversation(conversation_id)

    def set_conversation_project(
        self,
        conversation_id: str,
        *,
        project_id: str,
        now: str | None = None,
    ) -> dict[str, Any]:
        project = str(project_id or "").strip()
        if not project:
            raise ValueError("projectId is required")
        timestamp = now or utc_now_iso()
        with self._connection() as connection:
            self._required_conversation_row(connection, conversation_id)
            connection.execute(
                """
                UPDATE conversations
                SET project_id = ?, revision = revision + 1, updated_at = ?
                WHERE conversation_id = ?
                """,
                (project, timestamp, conversation_id),
            )
            self._append_event(
                connection,
                conversation_id,
                "attention.project-linked",
                {"projectId": project},
                True,
                timestamp,
            )
            connection.commit()
        return self.get_conversation(conversation_id)

    def append_turn(
        self,
        conversation_id: str,
        *,
        role: str,
        content: str,
        detail: str = "",
        source: str = "",
        turn_kind: str = "dialogue",
        metadata: dict[str, Any] | None = None,
        meaningful: bool = True,
        expected_revision: int | None = None,
        turn_id: str | None = None,
        idempotent: bool = False,
        now: str | None = None,
    ) -> dict[str, Any]:
        text = str(content or "").strip()
        if not text:
            raise ValueError("conversation turn content is required")
        timestamp = now or utc_now_iso()
        turn_id = turn_id or f"turn_{uuid.uuid4().hex}"
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT * FROM conversations WHERE conversation_id = ?", (conversation_id,)).fetchone()
            if not row or row["deleted_at"]:
                connection.rollback()
                raise KeyError(conversation_id)
            if idempotent and turn_id:
                existing = connection.execute(
                    "SELECT * FROM conversation_turns WHERE turn_id = ?",
                    (turn_id,),
                ).fetchone()
                if existing:
                    existing_turn = self._turn_from_row(existing)
                    expected_payload = {
                        "conversationId": conversation_id,
                        "role": str(role or ""),
                        "content": text,
                        "detail": str(detail or ""),
                        "source": str(source or ""),
                        "turnKind": str(turn_kind or "dialogue"),
                    }
                    actual_payload = {
                        key: existing_turn.get(key)
                        for key in expected_payload
                    }
                    if actual_payload != expected_payload:
                        connection.rollback()
                        raise RuntimeError(f"conversation turn id conflict: {turn_id}")
                    connection.rollback()
                    return existing_turn
            if expected_revision is not None and int(row["revision"]) != int(expected_revision):
                connection.rollback()
                raise RuntimeError(f"conversation revision conflict: expected {expected_revision}, found {row['revision']}")
            connection.execute(
                """
                INSERT INTO conversation_turns (
                    turn_id, conversation_id, role, content, detail, source, turn_kind,
                    metadata_json, meaningful, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (turn_id, conversation_id, role, text, str(detail or ""), str(source or ""), str(turn_kind or "dialogue"), _json(metadata or {}), int(meaningful), timestamp),
            )
            next_title = row["title"]
            next_generated = row["generated_title"]
            if row["title_mode"] in {"suggest", "automatic"} and not row["title_locked"] and row["title"] == "New conversation":
                next_generated = generated_title(text)
                if row["title_mode"] == "automatic":
                    next_title = next_generated
            next_fingerprint = _fingerprint(row["topic_fingerprint"], row["title"], text, metadata or {})
            updated_at = timestamp if meaningful else row["updated_at"]
            meaningful_at = timestamp if meaningful else row["last_meaningful_activity_at"]
            connection.execute(
                """
                UPDATE conversations SET title = ?, generated_title = ?, topic_fingerprint = ?,
                    revision = revision + 1, updated_at = ?, last_meaningful_activity_at = ?
                WHERE conversation_id = ?
                """,
                (next_title, next_generated, next_fingerprint, updated_at, meaningful_at, conversation_id),
            )
            self._append_event(connection, conversation_id, "turn.appended", {"turnId": turn_id, "role": role, "turnKind": turn_kind}, meaningful, timestamp)
            self._index_row(connection, conversation_id, turn_id, "turn", next_title, f"{text}\n{detail}".strip(), f"{role} {source} {turn_kind}")
            if next_title != row["title"]:
                self._replace_conversation_index(connection, conversation_id, next_title, row["kind"], row["branch_kind"])
            connection.commit()
            inserted = connection.execute("SELECT * FROM conversation_turns WHERE turn_id = ?", (turn_id,)).fetchone()
        return self._turn_from_row(inserted)

    def set_title(self, conversation_id: str, title: str, *, lock: bool = True, now: str | None = None) -> dict[str, Any]:
        visible = generated_title(title)
        if visible == "New conversation":
            raise ValueError("title is required")
        timestamp = now or utc_now_iso()
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            cursor = connection.execute(
                """
                UPDATE conversations SET title = ?, title_locked = ?, revision = revision + 1,
                    updated_at = ? WHERE conversation_id = ? AND deleted_at IS NULL
                """,
                (visible, int(lock), timestamp, conversation_id),
            )
            if cursor.rowcount != 1:
                connection.rollback()
                raise KeyError(conversation_id)
            row = connection.execute("SELECT kind, branch_kind FROM conversations WHERE conversation_id = ?", (conversation_id,)).fetchone()
            self._replace_conversation_index(connection, conversation_id, visible, row["kind"], row["branch_kind"])
            self._append_event(connection, conversation_id, "title.updated", {"locked": bool(lock)}, True, timestamp)
            connection.commit()
        return self.get_conversation(conversation_id)

    def delete_conversation(self, conversation_id: str, *, now: str | None = None) -> dict[str, Any]:
        timestamp = now or utc_now_iso()
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            cursor = connection.execute(
                "UPDATE conversations SET status = 'deleted', deleted_at = ?, updated_at = ?, revision = revision + 1 WHERE conversation_id = ? AND deleted_at IS NULL",
                (timestamp, timestamp, conversation_id),
            )
            if cursor.rowcount != 1:
                connection.rollback()
                raise KeyError(conversation_id)
            connection.execute("UPDATE context_atoms SET deleted_at = ?, updated_at = ? WHERE conversation_id = ? AND deleted_at IS NULL", (timestamp, timestamp, conversation_id))
            if self.fts_available:
                connection.execute("DELETE FROM conversation_search_fts WHERE conversation_id = ?", (conversation_id,))
            self._append_event(connection, conversation_id, "conversation.deleted", {}, True, timestamp)
            connection.commit()
        return {"conversationId": conversation_id, "deleted": True, "deletedAt": timestamp}

    def action_allowed(self, conversation_id: str, action: str) -> dict[str, Any]:
        conversation = self.get_conversation(conversation_id)
        policy = conversation["capabilityPolicy"]
        normalized = str(action or "").strip().lower()
        if not policy.get("readOnly"):
            return {"allowed": True, "reason": "standard_conversation", "action": normalized}
        prefixes = tuple(str(value).lower() for value in policy.get("allowedActionPrefixes") or QUESTION_BRANCH_ALLOWED_PREFIXES)
        allowed = bool(normalized) and any(normalized.startswith(prefix) for prefix in prefixes)
        return {
            "allowed": allowed,
            "reason": "question_branch_read_only" if not allowed else "read_only_action_allowed",
            "action": normalized,
            "conversationId": conversation_id,
            "policy": "ask",
        }

    def put_context_atom(
        self,
        conversation_id: str,
        *,
        kind: str,
        content: str,
        evidence_turn_id: str | None = None,
        confidence: float = 1.0,
        freshness_expires_at: str | None = None,
        supersedes_atom_id: str | None = None,
        permission_scope: dict[str, Any] | None = None,
        now: str | None = None,
    ) -> dict[str, Any]:
        self.get_conversation(conversation_id)
        text = str(content or "").strip()
        if not text:
            raise ValueError("context atom content is required")
        timestamp = now or utc_now_iso()
        atom_id = f"atom_{uuid.uuid4().hex}"
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                INSERT INTO context_atoms (
                    atom_id, conversation_id, kind, content, evidence_turn_id, confidence,
                    freshness_expires_at, supersedes_atom_id, permission_scope_json,
                    topic_fingerprint, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (atom_id, conversation_id, str(kind or "note"), text, evidence_turn_id, max(0.0, min(float(confidence), 1.0)), freshness_expires_at, supersedes_atom_id, _json(permission_scope or {}), _fingerprint(kind, text), timestamp, timestamp),
            )
            if supersedes_atom_id:
                connection.execute("UPDATE context_atoms SET updated_at = ? WHERE atom_id = ?", (timestamp, supersedes_atom_id))
            title = connection.execute("SELECT title FROM conversations WHERE conversation_id = ?", (conversation_id,)).fetchone()["title"]
            self._index_row(connection, conversation_id, atom_id, "context_atom", title, text, str(kind or "note"))
            self._append_event(connection, conversation_id, "context.atom.created", {"atomId": atom_id, "kind": kind}, False, timestamp)
            connection.commit()
            row = connection.execute("SELECT * FROM context_atoms WHERE atom_id = ?", (atom_id,)).fetchone()
        return self._context_atom_from_row(row)

    def retrieve_context(
        self,
        query: str,
        *,
        workspace_id: str | None = None,
        exclude_conversation_id: str | None = None,
        limit: int = 8,
        now: str | None = None,
    ) -> dict[str, Any]:
        timestamp = now or utc_now_iso()
        query_tokens = set(_tokens(query))
        clauses = ["a.deleted_at IS NULL", "c.deleted_at IS NULL", "(a.freshness_expires_at IS NULL OR a.freshness_expires_at > ?)"]
        params: list[Any] = [timestamp]
        if workspace_id is not None:
            clauses.append("c.workspace_id = ?")
            params.append(workspace_id)
        if exclude_conversation_id:
            clauses.append("a.conversation_id != ?")
            params.append(exclude_conversation_id)
        with self._connection() as connection:
            rows = connection.execute(
                f"""
                SELECT a.*, c.title AS conversation_title, c.kind AS conversation_kind
                FROM context_atoms a JOIN conversations c ON c.conversation_id = a.conversation_id
                WHERE {' AND '.join(clauses)} ORDER BY a.updated_at DESC LIMIT 500
                """,
                tuple(params),
            ).fetchall()
        scored: list[tuple[float, sqlite3.Row]] = []
        for row in rows:
            atom_tokens = set(_tokens(f"{row['kind']} {row['content']} {row['conversation_title']}"))
            overlap = len(query_tokens & atom_tokens)
            score = overlap * 10.0 + float(row["confidence"] or 0) + (0.25 if row["evidence_turn_id"] else 0)
            if not query_tokens or overlap:
                scored.append((score, row))
        scored.sort(key=lambda item: (item[0], item[1]["updated_at"]), reverse=True)
        items = []
        for score, row in scored[: max(1, min(int(limit), 50))]:
            item = self._context_atom_from_row(row)
            item.update({"score": score, "conversationTitle": row["conversation_title"], "conversationKind": row["conversation_kind"]})
            items.append(item)
        return {
            "schema": "neyvia.context-atlas.retrieval.v1",
            "query": str(query or ""),
            "items": items,
            "lease": {"maxTurns": 6, "maxItems": len(items), "expiresAfterUse": True},
            "provenanceRequired": True,
        }

    def search(
        self,
        query: str,
        *,
        workspace_id: str | None = None,
        kind: str | None = None,
        limit: int = 30,
    ) -> dict[str, Any]:
        query_text = str(query or "").strip()
        if not query_text:
            return {"schema": "neyvia.conversation-search.v1", "query": "", "mode": "recency", "results": self.list_conversations(workspace_id=workspace_id, kind=kind, limit=limit)}
        conversations = {row["conversationId"]: row for row in self.list_conversations(workspace_id=workspace_id, kind=kind, limit=1000)}
        hits: dict[str, dict[str, Any]] = {}
        tokens = _tokens(query_text)
        with self._connection() as connection:
            if self.fts_available and tokens:
                fts_query = " OR ".join(f'"{token.replace(chr(34), chr(34) * 2)}"' for token in tokens)
                try:
                    rows = connection.execute(
                        """
                        SELECT conversation_id, source_id, source_kind, title,
                               snippet(conversation_search_fts, 4, '<mark>', '</mark>', '…', 18) AS excerpt,
                               bm25(conversation_search_fts) AS rank
                        FROM conversation_search_fts WHERE conversation_search_fts MATCH ?
                        ORDER BY rank LIMIT 300
                        """,
                        (fts_query,),
                    ).fetchall()
                except sqlite3.OperationalError:
                    rows = []
                for row in rows:
                    conversation = conversations.get(row["conversation_id"])
                    if not conversation:
                        continue
                    score = 100.0 + max(0.0, -float(row["rank"] or 0))
                    current = hits.get(row["conversation_id"])
                    if not current or score > current["score"]:
                        hits[row["conversation_id"]] = {
                            **conversation,
                            "score": score,
                            "matchedSourceId": row["source_id"],
                            "matchedSourceKind": row["source_kind"],
                            "excerpt": row["excerpt"] or row["title"],
                            "whyMatched": f"Matched {row['source_kind']} content",
                        }
        query_set = set(tokens)
        for conversation in conversations.values():
            title_tokens = set(_tokens(conversation["title"]))
            overlap = len(query_set & title_tokens)
            if not overlap:
                continue
            score = 20.0 + overlap * 5.0
            current = hits.get(conversation["conversationId"])
            if not current or score > current["score"]:
                hits[conversation["conversationId"]] = {
                    **conversation,
                    "score": score,
                    "matchedSourceId": conversation["conversationId"],
                    "matchedSourceKind": "title",
                    "excerpt": conversation["title"],
                    "whyMatched": "Matched conversation title or topic fingerprint",
                }
        results = sorted(hits.values(), key=lambda item: (item["score"], item["lastMeaningfulActivityAt"]), reverse=True)[: max(1, min(int(limit), 100))]
        return {
            "schema": "neyvia.conversation-search.v1",
            "query": query_text,
            "mode": "fts5+topic_fingerprint" if self.fts_available else "topic_fingerprint",
            "results": results,
            "facets": {"kinds": sorted({item["kind"] for item in results}), "count": len(results)},
        }

    def create_concurrency_plan(
        self,
        conversation_id: str,
        *,
        tasks: list[dict[str, Any]],
        max_parallel: int = 4,
        now: str | None = None,
    ) -> dict[str, Any]:
        conversation = self.get_conversation(conversation_id)
        if conversation["kind"] != "orchestration":
            raise ValueError("concurrency plans require an orchestration conversation")
        if not tasks:
            raise ValueError("at least one orchestration task is required")
        timestamp = now or utc_now_iso()
        bounded_parallel = max(1, min(int(max_parallel), 16))
        normalized: dict[str, dict[str, Any]] = {}
        for index, raw in enumerate(tasks):
            node_id = str(raw.get("id") or raw.get("nodeId") or f"agent_{uuid.uuid4().hex}").strip()
            if not node_id or node_id in normalized:
                raise ValueError("agent node ids must be non-empty and unique")
            normalized[node_id] = {
                "nodeId": node_id,
                "parentNodeId": str(raw.get("parentNodeId") or "").strip() or None,
                "title": generated_title(raw.get("title") or raw.get("objective") or f"Agent {index + 1}"),
                "objective": str(raw.get("objective") or raw.get("title") or "").strip(),
                "dependencies": [str(value) for value in raw.get("dependencies") or []],
                "assignedScope": sorted(set(str(value).strip() for value in raw.get("assignedScope") or [] if str(value).strip())),
                "capabilities": sorted(set(str(value).strip() for value in raw.get("capabilities") or [] if str(value).strip())),
                "runtime": str(raw.get("runtime") or "").strip(),
                "estimatedSeconds": max(0, int(raw.get("estimatedSeconds") or 0)),
            }
        for node in normalized.values():
            unknown = [dependency for dependency in node["dependencies"] if dependency not in normalized]
            if unknown:
                raise ValueError(f"unknown dependencies for {node['nodeId']}: {', '.join(unknown)}")
            if node["nodeId"] in node["dependencies"]:
                raise ValueError(f"agent node cannot depend on itself: {node['nodeId']}")
        pending = dict(normalized)
        scheduled: set[str] = set()
        waves: list[list[str]] = []
        while pending:
            candidates = [node for node in pending.values() if set(node["dependencies"]).issubset(scheduled)]
            if not candidates:
                raise ValueError("orchestration dependency graph contains a cycle")
            selected: list[dict[str, Any]] = []
            occupied_scope: set[str] = set()
            for node in candidates:
                scope = set(node["assignedScope"])
                if selected and scope & occupied_scope:
                    continue
                selected.append(node)
                occupied_scope.update(scope)
                if len(selected) >= bounded_parallel:
                    break
            if not selected:
                selected = [candidates[0]]
            wave_ids = [node["nodeId"] for node in selected]
            waves.append(wave_ids)
            for node_id in wave_ids:
                scheduled.add(node_id)
                pending.pop(node_id)
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            for wave_index, wave in enumerate(waves):
                for node_id in wave:
                    node = normalized[node_id]
                    connection.execute(
                        """
                        INSERT INTO agent_nodes (
                            node_id, conversation_id, parent_node_id, title, objective, status,
                            lifecycle_stage, runtime, assigned_scope_json, capabilities_json,
                            progress_json, result_summary_json, wave, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, 'queued', 'requested', ?, ?, ?, ?, '{}', ?, ?, ?)
                        ON CONFLICT(node_id) DO UPDATE SET
                            title = excluded.title, objective = excluded.objective,
                            runtime = excluded.runtime, assigned_scope_json = excluded.assigned_scope_json,
                            capabilities_json = excluded.capabilities_json, wave = excluded.wave,
                            revision = agent_nodes.revision + 1, updated_at = excluded.updated_at
                        """,
                        (node_id, conversation_id, node["parentNodeId"], node["title"], node["objective"], node["runtime"], _json(node["assignedScope"]), _json(node["capabilities"]), _json({"current": 0, "total": 0, "estimatedSeconds": node["estimatedSeconds"]}), wave_index, timestamp, timestamp),
                    )
                    for dependency in node["dependencies"]:
                        connection.execute(
                            "INSERT OR REPLACE INTO agent_dependencies VALUES (?, ?, ?, 'finish_to_start', ?)",
                            (conversation_id, dependency, node_id, timestamp),
                        )
            self._append_event(connection, conversation_id, "orchestration.plan.created", {"waves": waves, "maxParallel": bounded_parallel}, True, timestamp)
            connection.execute("UPDATE conversations SET updated_at = ?, last_meaningful_activity_at = ?, revision = revision + 1 WHERE conversation_id = ?", (timestamp, timestamp, conversation_id))
            connection.commit()
        graph = self.agent_graph(conversation_id)
        graph["governor"] = {
            "maxParallel": bounded_parallel,
            "waveCount": len(waves),
            "strategy": "dependency_and_scope_aware",
            "reason": "Independent scopes run together; dependencies and overlapping scopes stay ordered.",
        }
        return graph

    def transition_agent_node(
        self,
        node_id: str,
        *,
        lifecycle_stage: str,
        status: str | None = None,
        durable_task_id: str | None = None,
        progress: dict[str, Any] | None = None,
        result_summary: dict[str, Any] | None = None,
        expected_revision: int | None = None,
        now: str | None = None,
    ) -> dict[str, Any]:
        if lifecycle_stage not in AGENT_LIFECYCLE_STAGES:
            raise ValueError(f"unknown agent lifecycle stage: {lifecycle_stage}")
        timestamp = now or utc_now_iso()
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT * FROM agent_nodes WHERE node_id = ?", (node_id,)).fetchone()
            if not row:
                connection.rollback()
                raise KeyError(node_id)
            if expected_revision is not None and int(row["revision"]) != int(expected_revision):
                connection.rollback()
                raise RuntimeError(f"agent node revision conflict: expected {expected_revision}, found {row['revision']}")
            current_index = AGENT_LIFECYCLE_STAGES.index(row["lifecycle_stage"]) if row["lifecycle_stage"] in AGENT_LIFECYCLE_STAGES else 0
            next_index = AGENT_LIFECYCLE_STAGES.index(lifecycle_stage)
            terminal_override = lifecycle_stage in {"failed", "cancelled", "input_required", "waiting"}
            if next_index < current_index and not terminal_override:
                connection.rollback()
                raise ValueError(f"agent lifecycle cannot move backwards: {row['lifecycle_stage']} -> {lifecycle_stage}")
            next_status = status or ("completed" if lifecycle_stage == "completed" else "failed" if lifecycle_stage == "failed" else "cancelled" if lifecycle_stage == "cancelled" else "input_required" if lifecycle_stage == "input_required" else "working" if lifecycle_stage in {"ready", "working", "allocating", "packing_context", "isolating_workspace", "connecting_tools"} else lifecycle_stage)
            connection.execute(
                """
                UPDATE agent_nodes SET lifecycle_stage = ?, status = ?, durable_task_id = COALESCE(?, durable_task_id),
                    progress_json = COALESCE(?, progress_json), result_summary_json = COALESCE(?, result_summary_json),
                    revision = revision + 1, updated_at = ? WHERE node_id = ?
                """,
                (lifecycle_stage, next_status, durable_task_id, _json(progress) if progress is not None else None, _json(result_summary) if result_summary is not None else None, timestamp, node_id),
            )
            self._append_event(connection, row["conversation_id"], "agent.lifecycle", {"nodeId": node_id, "stage": lifecycle_stage, "status": next_status}, lifecycle_stage in {"input_required", "completed", "failed"}, timestamp)
            connection.commit()
            updated = connection.execute("SELECT * FROM agent_nodes WHERE node_id = ?", (node_id,)).fetchone()
        return self._agent_node_from_row(updated)

    def agent_graph(self, conversation_id: str) -> dict[str, Any]:
        self.get_conversation(conversation_id)
        with self._connection() as connection:
            nodes = connection.execute("SELECT * FROM agent_nodes WHERE conversation_id = ? ORDER BY wave, created_at, node_id", (conversation_id,)).fetchall()
            edges = connection.execute("SELECT * FROM agent_dependencies WHERE conversation_id = ? ORDER BY from_node_id, to_node_id", (conversation_id,)).fetchall()
            synthesis = connection.execute("SELECT * FROM synthesis_runs WHERE conversation_id = ? ORDER BY updated_at DESC LIMIT 1", (conversation_id,)).fetchone()
        return {
            "schema": "neyvia.constellation.v1",
            "conversationId": conversation_id,
            "nodes": [self._agent_node_from_row(row) for row in nodes],
            "edges": [{"from": row["from_node_id"], "to": row["to_node_id"], "kind": row["dependency_kind"]} for row in edges],
            "synthesis": self._synthesis_from_row(synthesis) if synthesis else None,
            "lifecycleStages": list(AGENT_LIFECYCLE_STAGES),
        }

    def record_synthesis(
        self,
        conversation_id: str,
        *,
        candidate_node_ids: list[str],
        recommendation: str,
        rationale: str,
        evidence: dict[str, Any],
        status: str = "ready",
        now: str | None = None,
    ) -> dict[str, Any]:
        graph = self.agent_graph(conversation_id)
        known = {node["nodeId"] for node in graph["nodes"]}
        unknown = sorted(set(candidate_node_ids) - known)
        if unknown:
            raise ValueError(f"unknown synthesis candidates: {', '.join(unknown)}")
        timestamp = now or utc_now_iso()
        synthesis_id = f"synthesis_{uuid.uuid4().hex}"
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO synthesis_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (synthesis_id, conversation_id, status, str(recommendation or ""), str(rationale or ""), _json(candidate_node_ids), _json(evidence or {}), timestamp, timestamp),
            )
            self._append_event(connection, conversation_id, "synthesis.ready", {"synthesisId": synthesis_id, "candidates": candidate_node_ids}, True, timestamp)
            connection.commit()
            row = connection.execute("SELECT * FROM synthesis_runs WHERE synthesis_id = ?", (synthesis_id,)).fetchone()
        return self._synthesis_from_row(row)

    def import_legacy_state(self, payload: object) -> dict[str, Any]:
        """Idempotently preserve the former JSON conversation snapshots in SQLite.

        The JSON file remains readable as a rollback artifact, but it is no longer the
        concurrent source of truth once its sessions and turns have been imported.
        """
        state = payload if isinstance(payload, dict) else {}
        sessions = state.get("chatSessions") if isinstance(state.get("chatSessions"), list) else []
        transcripts = state.get("chatSessionTranscripts") if isinstance(state.get("chatSessionTranscripts"), dict) else {}
        imported_conversations = 0
        imported_turns = 0
        skipped_conversations = 0
        skipped_turns = 0
        for raw_session in sessions:
            if not isinstance(raw_session, dict):
                continue
            conversation_id = str(raw_session.get("id") or "").strip()
            if not conversation_id:
                continue
            try:
                self.get_conversation(conversation_id)
                skipped_conversations += 1
            except KeyError:
                self.create_conversation(
                    conversation_id=conversation_id,
                    workspace_id=str(raw_session.get("workspaceId") or ""),
                    kind="chat",
                    title=str(raw_session.get("title") or "New conversation"),
                    title_mode="automatic",
                    metadata={
                        "migratedFrom": "fluxio.conversation_state.v1",
                        "legacyLastPreview": str(raw_session.get("lastPreview") or ""),
                        "legacyUpdatedAt": str(raw_session.get("updatedAt") or ""),
                    },
                    now=str(raw_session.get("createdAt") or "") or None,
                )
                imported_conversations += 1
            for raw_turn in transcripts.get(conversation_id) or []:
                if not isinstance(raw_turn, dict):
                    continue
                turn_id = str(raw_turn.get("id") or "").strip() or None
                if turn_id:
                    with self._connection() as connection:
                        exists = connection.execute(
                            "SELECT 1 FROM conversation_turns WHERE turn_id = ?",
                            (turn_id,),
                        ).fetchone()
                    if exists:
                        skipped_turns += 1
                        continue
                content = str(raw_turn.get("title") or raw_turn.get("detail") or "").strip()
                if not content:
                    continue
                self.append_turn(
                    conversation_id,
                    turn_id=turn_id,
                    role=str(raw_turn.get("role") or "user"),
                    content=content,
                    detail=str(raw_turn.get("detail") or ""),
                    source=str(raw_turn.get("source") or "legacy-json"),
                    turn_kind=str(raw_turn.get("messageKind") or "dialogue"),
                    metadata={
                        "migratedFrom": "fluxio.conversation_state.v1",
                        "tone": str(raw_turn.get("tone") or "neutral"),
                        "turnReceipt": raw_turn.get("turnReceipt") if isinstance(raw_turn.get("turnReceipt"), dict) else None,
                        "chips": list(raw_turn.get("chips") or [])[:6],
                    },
                    meaningful=not bool(raw_turn.get("pending")),
                    now=str(raw_turn.get("createdAt") or "") or None,
                )
                imported_turns += 1
        return {
            "schema": "neyvia.conversation-migration.v1",
            "source": "fluxio.conversation_state.v1",
            "importedConversations": imported_conversations,
            "importedTurns": imported_turns,
            "skippedConversations": skipped_conversations,
            "skippedTurns": skipped_turns,
        }

    def snapshot(self, *, limit: int = 80) -> dict[str, Any]:
        conversations = self.list_conversations(limit=limit)
        question_branches = [row for row in conversations if row["branchKind"] == "question"]
        orchestrations = [row for row in conversations if row["kind"] == "orchestration" and not row["parentConversationId"]]
        active_graph = self.agent_graph(orchestrations[0]["conversationId"]) if orchestrations else None
        return {
            "schema": "neyvia.conversation-snapshot.v1",
            "generatedAt": utc_now_iso(),
            "conversations": conversations,
            "questionBranches": question_branches,
            "activeConstellation": active_graph,
            "search": {"available": True, "mode": "fts5+topic_fingerprint" if self.fts_available else "topic_fingerprint"},
            "titleModes": sorted(TITLE_MODES),
            "durability": {"database": str(self.database_path), "journalMode": "WAL", "optimisticRevisions": True, "tombstones": True},
        }

    @staticmethod
    def _required_conversation_row(
        connection: sqlite3.Connection,
        conversation_id: str,
    ) -> sqlite3.Row:
        row = connection.execute(
            "SELECT * FROM conversations WHERE conversation_id = ? AND deleted_at IS NULL",
            (str(conversation_id or "").strip(),),
        ).fetchone()
        if not row:
            raise KeyError(conversation_id)
        return row

    @staticmethod
    def _row_metadata(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
        if isinstance(row, dict):
            metadata = row.get("metadata")
            return metadata if isinstance(metadata, dict) else {}
        metadata = _decode(row["metadata_json"], {})
        return metadata if isinstance(metadata, dict) else {}

    @classmethod
    def _blocking_attention_reasons(
        cls,
        row: sqlite3.Row | dict[str, Any],
    ) -> list[str]:
        metadata = cls._row_metadata(row)
        reasons = []
        if bool(metadata.get("hasBlockingApproval")) or int(
            metadata.get("pendingApprovalCount") or 0
        ) > 0:
            reasons.append("approval-required")
        if bool(metadata.get("hasVerificationFailure")) or int(
            metadata.get("verificationFailureCount") or 0
        ) > 0:
            reasons.append("verification-failed")
        if bool(metadata.get("awaitingUserAnswer")):
            reasons.append("answer-required")
        if bool(metadata.get("securityDecisionPending")):
            reasons.append("security-decision")
        if bool(metadata.get("runtimeUnavailable")):
            reasons.append("runtime-unavailable")
        return reasons

    @classmethod
    def _derived_attention_state(
        cls,
        row: sqlite3.Row | dict[str, Any],
        *,
        ignore_settlement: bool = False,
        ignore_snooze: bool = False,
    ) -> str:
        def value(sql_name: str, api_name: str, default: object = "") -> object:
            if isinstance(row, dict):
                return row.get(api_name, default)
            return row[sql_name]

        if cls._blocking_attention_reasons(row):
            return "needs-action"
        if not ignore_settlement and value("settled_at", "settledAt"):
            return "settled"
        snoozed_until = str(value("snoozed_until", "snoozedUntil") or "").strip()
        wake_condition = str(
            value("next_wake_condition", "nextWakeCondition") or ""
        ).strip()
        snooze_active = bool(wake_condition)
        if snoozed_until:
            try:
                snooze_active = (
                    datetime.fromisoformat(snoozed_until.replace("Z", "+00:00"))
                    > datetime.now(timezone.utc)
                )
            except ValueError:
                snooze_active = False
        if not ignore_snooze and snooze_active:
            return "quiet"
        status = str(value("status", "status") or "").strip().casefold()
        if status in TERMINAL_CONVERSATION_STATUSES:
            return "ready-for-review"
        stored = str(
            value("attention_state", "attentionState", "active") or "active"
        ).strip().casefold()
        if stored in ATTENTION_STATES - {"quiet", "settled"}:
            return stored
        return "active"

    @classmethod
    def _attention_thread(cls, row: dict[str, Any]) -> dict[str, Any]:
        metadata = cls._row_metadata(row)
        blocking = cls._blocking_attention_reasons(row)
        state = cls._derived_attention_state(row)
        return {
            "conversationId": row["conversationId"],
            "kind": row["kind"],
            "title": row["title"],
            "missionId": str(metadata.get("missionId") or "") or None,
            "projectId": row.get("projectId") or None,
            "workspaceId": row.get("workspaceId") or None,
            "branch": row.get("branch") or None,
            "pullRequest": row.get("pullRequest") or None,
            "attentionState": state,
            "lifecycleState": row.get("lifecycleState") or "active",
            "settledAt": row.get("settledAt"),
            "settledBy": row.get("settledBy"),
            "settlementReason": row.get("settlementReason"),
            "snoozedUntil": row.get("snoozedUntil"),
            "snoozeReason": row.get("snoozeReason"),
            "nextWakeCondition": row.get("nextWakeCondition"),
            "hasBlockingApproval": "approval-required" in blocking,
            "hasVerificationFailure": "verification-failed" in blocking,
            "awaitingUserAnswer": "answer-required" in blocking,
            "securityDecisionPending": "security-decision" in blocking,
            "hasVerificationEvidence": bool(
                metadata.get("hasVerificationEvidence")
            ),
            "unreadMeaningfulChanges": int(
                row.get("unreadMeaningfulChanges") or 0
            ),
            "lastMeaningfulActivityAt": row.get("lastMeaningfulActivityAt"),
        }

    @staticmethod
    def _append_event(connection: sqlite3.Connection, conversation_id: str, kind: str, payload: dict[str, Any], meaningful: bool, timestamp: str) -> None:
        connection.execute(
            "INSERT INTO conversation_events (conversation_id, kind, payload_json, meaningful, created_at) VALUES (?, ?, ?, ?, ?)",
            (conversation_id, kind, _json(payload), int(meaningful), timestamp),
        )

    def _index_row(self, connection: sqlite3.Connection, conversation_id: str, source_id: str, source_kind: str, title: str, content: str, tags: str) -> None:
        if not self.fts_available:
            return
        connection.execute("DELETE FROM conversation_search_fts WHERE source_id = ?", (source_id,))
        connection.execute(
            "INSERT INTO conversation_search_fts (conversation_id, source_id, source_kind, title, content, tags) VALUES (?, ?, ?, ?, ?, ?)",
            (conversation_id, source_id, source_kind, title, content, tags),
        )

    def _replace_conversation_index(self, connection: sqlite3.Connection, conversation_id: str, title: str, kind: str, branch_kind: str) -> None:
        self._index_row(connection, conversation_id, conversation_id, "conversation", title, "", f"{kind} {branch_kind}")

    @staticmethod
    def _conversation_from_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "conversationId": row["conversation_id"],
            "workspaceId": row["workspace_id"],
            "kind": row["kind"],
            "parentConversationId": row["parent_conversation_id"],
            "branchKind": row["branch_kind"],
            "title": row["title"],
            "generatedTitle": row["generated_title"],
            "titleMode": row["title_mode"],
            "titleLocked": bool(row["title_locked"]),
            "status": row["status"],
            "attentionState": row["attention_state"],
            "lifecycleState": row["lifecycle_state"],
            "settledAt": row["settled_at"],
            "settledBy": row["settled_by"],
            "settlementReason": row["settlement_reason"],
            "snoozedUntil": row["snoozed_until"],
            "snoozeReason": row["snooze_reason"],
            "nextWakeCondition": row["next_wake_condition"],
            "projectId": row["project_id"],
            "branch": row["branch"],
            "pullRequest": _decode(row["pull_request_json"], {}),
            "unreadMeaningfulChanges": int(row["unread_meaningful_changes"]),
            "capabilityPolicy": _decode(row["capability_policy_json"], {}),
            "metadata": _decode(row["metadata_json"], {}),
            "topicFingerprint": row["topic_fingerprint"],
            "revision": int(row["revision"]),
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
            "lastMeaningfulActivityAt": row["last_meaningful_activity_at"],
            "deletedAt": row["deleted_at"],
        }

    @staticmethod
    def _turn_from_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "turnId": row["turn_id"],
            "conversationId": row["conversation_id"],
            "role": row["role"],
            "content": row["content"],
            "detail": row["detail"],
            "source": row["source"],
            "turnKind": row["turn_kind"],
            "metadata": _decode(row["metadata_json"], {}),
            "meaningful": bool(row["meaningful"]),
            "createdAt": row["created_at"],
        }

    @staticmethod
    def _context_atom_from_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "atomId": row["atom_id"],
            "conversationId": row["conversation_id"],
            "kind": row["kind"],
            "content": row["content"],
            "evidenceTurnId": row["evidence_turn_id"],
            "confidence": float(row["confidence"]),
            "freshnessExpiresAt": row["freshness_expires_at"],
            "supersedesAtomId": row["supersedes_atom_id"],
            "permissionScope": _decode(row["permission_scope_json"], {}),
            "topicFingerprint": row["topic_fingerprint"],
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    @staticmethod
    def _agent_node_from_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "nodeId": row["node_id"],
            "conversationId": row["conversation_id"],
            "parentNodeId": row["parent_node_id"],
            "durableTaskId": row["durable_task_id"],
            "title": row["title"],
            "objective": row["objective"],
            "status": row["status"],
            "lifecycleStage": row["lifecycle_stage"],
            "runtime": row["runtime"],
            "assignedScope": _decode(row["assigned_scope_json"], []),
            "capabilities": _decode(row["capabilities_json"], []),
            "progress": _decode(row["progress_json"], {}),
            "resultSummary": _decode(row["result_summary_json"], {}),
            "wave": int(row["wave"]),
            "revision": int(row["revision"]),
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    @staticmethod
    def _synthesis_from_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "synthesisId": row["synthesis_id"],
            "conversationId": row["conversation_id"],
            "status": row["status"],
            "recommendation": row["recommendation"],
            "rationale": row["rationale"],
            "candidateNodeIds": _decode(row["candidate_node_ids_json"], []),
            "evidence": _decode(row["evidence_json"], {}),
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }
