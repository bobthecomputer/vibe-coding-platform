from __future__ import annotations

import pathlib
import sys

import pytest


sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.neyvia_conversations import NeyviaConversationStore


def test_unified_history_uses_meaningful_activity_and_auto_titles(tmp_path: pathlib.Path) -> None:
    store = NeyviaConversationStore(tmp_path)
    chat = store.create_conversation(
        conversation_id="conversation_chat",
        kind="chat",
        now="2026-07-21T10:00:00Z",
    )
    orchestration = store.create_conversation(
        conversation_id="conversation_orchestration",
        kind="orchestration",
        title_mode="suggest",
        now="2026-07-21T10:01:00Z",
    )

    store.append_turn(
        chat["conversationId"],
        role="user",
        content="Please design the durable conversation search and memory system.",
        now="2026-07-21T10:02:00Z",
    )
    store.append_turn(
        orchestration["conversationId"],
        role="assistant",
        content="Background runtime heartbeat",
        meaningful=False,
        turn_kind="heartbeat",
        now="2026-07-21T10:03:00Z",
    )

    history = store.list_conversations()
    updated_chat = store.get_conversation(chat["conversationId"])
    updated_orchestration = store.get_conversation(orchestration["conversationId"])

    assert [row["conversationId"] for row in history] == [chat["conversationId"], orchestration["conversationId"]]
    assert updated_chat["title"] == "Design the durable conversation search and memory system"
    assert updated_orchestration["title"] == "New conversation"
    assert updated_orchestration["generatedTitle"] == "Background runtime heartbeat"
    assert updated_orchestration["lastMeaningfulActivityAt"] == "2026-07-21T10:01:00Z"


def test_attention_completion_requires_explicit_settlement_and_remains_openable(
    tmp_path: pathlib.Path,
) -> None:
    store = NeyviaConversationStore(tmp_path)
    conversation = store.create_conversation(
        conversation_id="conversation_review",
        kind="orchestration",
        title="Review release evidence",
    )
    with store._connection() as connection:
        connection.execute(
            "UPDATE conversations SET status = 'completed' WHERE conversation_id = ?",
            (conversation["conversationId"],),
        )
        connection.commit()

    before = store.attention_inbox()
    assert before["schema"] == "neyvia.attention.inbox.v1"
    assert before["threads"][0]["attentionState"] == "ready-for-review"
    assert before["threads"][0]["settledAt"] is None

    settled = store.settle_conversation(
        conversation["conversationId"],
        settlement_reason="accepted",
        settled_by="paul",
        now="2026-07-25T02:00:00Z",
    )
    assert settled["attentionState"] == "settled"
    assert store.get_conversation(conversation["conversationId"])["settledBy"] == "paul"

    reopened = store.reopen_conversation(
        conversation["conversationId"],
        reason="revision requested",
    )
    assert reopened["attentionState"] == "ready-for-review"
    assert reopened["settledAt"] is None


def test_attention_snooze_is_durable_but_blocking_obligations_escape_it(
    tmp_path: pathlib.Path,
) -> None:
    store = NeyviaConversationStore(tmp_path)
    conversation = store.create_conversation(
        conversation_id="conversation_snooze",
        title="Wait for provider",
    )
    store.snooze_conversation(
        conversation["conversationId"],
        until_event="provider-ready",
        snooze_reason="Waiting on provider",
    )
    assert store.attention_inbox()["threads"][0]["attentionState"] == "quiet"

    with store._connection() as connection:
        connection.execute(
            """
            UPDATE conversations
            SET metadata_json = ?
            WHERE conversation_id = ?
            """,
            (
                '{"hasVerificationFailure":true}',
                conversation["conversationId"],
            ),
        )
        connection.commit()
    escaped = store.attention_inbox()["threads"][0]
    assert escaped["attentionState"] == "needs-action"
    assert escaped["hasVerificationFailure"] is True
    with pytest.raises(RuntimeError, match="Blocking attention cannot be snoozed"):
        store.snooze_conversation(
            conversation["conversationId"],
            until_event="later",
        )


def test_search_matches_title_turn_and_context_with_provenance(tmp_path: pathlib.Path) -> None:
    store = NeyviaConversationStore(tmp_path)
    conversation = store.create_conversation(kind="chat", title="N-E-Y-V-I-A search architecture")
    turn = store.append_turn(
        conversation["conversationId"],
        role="assistant",
        content="Use optimistic revisions to prevent cross-device transcript loss.",
    )
    atom = store.put_context_atom(
        conversation["conversationId"],
        kind="decision",
        content="Question Branches must remain read-only at the host capability boundary.",
        evidence_turn_id=turn["turnId"],
    )

    title_results = store.search("search architecture")["results"]
    turn_results = store.search("optimistic revisions")["results"]
    atom_results = store.search("host capability boundary")["results"]
    context = store.retrieve_context("read-only capability")

    assert title_results[0]["conversationId"] == conversation["conversationId"]
    assert turn_results[0]["matchedSourceKind"] == "turn"
    assert atom_results[0]["matchedSourceId"] == atom["atomId"]
    assert context["items"][0]["evidenceTurnId"] == turn["turnId"]
    assert context["provenanceRequired"] is True
    assert context["lease"]["expiresAfterUse"] is True


def test_question_branch_is_durable_and_host_enforced_read_only(tmp_path: pathlib.Path) -> None:
    store = NeyviaConversationStore(tmp_path)
    parent = store.create_conversation(kind="orchestration", title="Ship the conversation fabric")
    branch = store.create_question_branch(
        parent["conversationId"],
        question="Which files currently own conversation persistence?",
    )

    read = store.action_allowed(branch["conversationId"], "file.read")
    write = store.action_allowed(branch["conversationId"], "file.write")
    public_message = store.action_allowed(branch["conversationId"], "email.send")

    assert branch["parentConversationId"] == parent["conversationId"]
    assert branch["branchKind"] == "question"
    assert branch["capabilityPolicy"]["readOnly"] is True
    assert branch["turns"][0]["role"] == "user"
    assert read["allowed"] is True
    assert write == {
        "allowed": False,
        "reason": "question_branch_read_only",
        "action": "file.write",
        "conversationId": branch["conversationId"],
        "policy": "ask",
    }
    assert public_message["allowed"] is False


def test_concurrent_revision_conflict_does_not_drop_existing_turn(tmp_path: pathlib.Path) -> None:
    store = NeyviaConversationStore(tmp_path)
    conversation = store.create_conversation(kind="chat")
    first_revision = conversation["revision"]
    store.append_turn(
        conversation["conversationId"],
        role="user",
        content="First desktop turn",
        expected_revision=first_revision,
    )

    with pytest.raises(RuntimeError, match="revision conflict"):
        store.append_turn(
            conversation["conversationId"],
            role="user",
            content="Stale browser turn",
            expected_revision=first_revision,
        )

    persisted = store.get_conversation(conversation["conversationId"], include_turns=True)
    assert [turn["content"] for turn in persisted["turns"]] == ["First desktop turn"]


def test_idempotent_legacy_turn_id_replays_without_revision_or_duplicate(tmp_path: pathlib.Path) -> None:
    store = NeyviaConversationStore(tmp_path)
    conversation = store.create_conversation(kind="chat")
    turn = store.append_turn(
        conversation["conversationId"],
        role="user",
        content="Persist this live turn once.",
        source="operator-submitted",
        expected_revision=conversation["revision"],
        turn_id="chat-turn-live-user",
        idempotent=True,
    )

    replayed = store.append_turn(
        conversation["conversationId"],
        role="user",
        content="Persist this live turn once.",
        source="operator-submitted",
        expected_revision=conversation["revision"],
        turn_id="chat-turn-live-user",
        idempotent=True,
    )

    persisted = store.get_conversation(conversation["conversationId"], include_turns=True)
    assert replayed == turn
    assert persisted["revision"] == conversation["revision"] + 1
    assert [row["turnId"] for row in persisted["turns"]] == ["chat-turn-live-user"]
    with pytest.raises(RuntimeError, match="turn id conflict"):
        store.append_turn(
            conversation["conversationId"],
            role="user",
            content="A different payload must not reuse the same id.",
            source="operator-submitted",
            turn_id="chat-turn-live-user",
            idempotent=True,
        )


def test_turn_pages_return_a_bounded_tail_without_overlap(
    tmp_path: pathlib.Path,
) -> None:
    store = NeyviaConversationStore(tmp_path)
    conversation = store.create_conversation(kind="chat")
    for index in range(10):
        store.append_turn(
            conversation["conversationId"],
            role="user" if index % 2 == 0 else "assistant",
            content=f"Turn {index}",
            turn_id=f"turn-{index:02d}",
            now=f"2026-07-24T05:00:{index:02d}Z",
        )

    newest = store.get_conversation_page(
        conversation["conversationId"],
        turn_limit=4,
    )
    older = store.get_conversation_page(
        conversation["conversationId"],
        turn_limit=4,
        before_turn_id=newest["turnPage"]["beforeTurnId"],
    )
    oldest = store.get_conversation_page(
        conversation["conversationId"],
        turn_limit=4,
        before_turn_id=older["turnPage"]["beforeTurnId"],
    )

    assert [turn["turnId"] for turn in newest["turns"]] == [
        "turn-06",
        "turn-07",
        "turn-08",
        "turn-09",
    ]
    assert [turn["turnId"] for turn in older["turns"]] == [
        "turn-02",
        "turn-03",
        "turn-04",
        "turn-05",
    ]
    assert [turn["turnId"] for turn in oldest["turns"]] == [
        "turn-00",
        "turn-01",
    ]
    assert newest["turnPage"]["totalTurns"] == 10
    assert newest["turnPage"]["hasEarlierTurns"] is True
    assert oldest["turnPage"]["hasEarlierTurns"] is False

    with pytest.raises(ValueError, match="not part"):
        store.get_conversation_page(
            conversation["conversationId"],
            before_turn_id="missing-turn",
        )


def test_concurrency_governor_respects_dependencies_and_scope_collisions(tmp_path: pathlib.Path) -> None:
    store = NeyviaConversationStore(tmp_path)
    conversation = store.create_conversation(kind="orchestration", title="Build Constellation")
    graph = store.create_concurrency_plan(
        conversation["conversationId"],
        max_parallel=4,
        tasks=[
            {"id": "research", "title": "Research", "assignedScope": ["docs"]},
            {"id": "backend", "title": "Backend", "assignedScope": ["src/api.py"]},
            {"id": "conflicting", "title": "Backend review", "assignedScope": ["src/api.py"]},
            {"id": "frontend", "title": "Frontend", "dependencies": ["research"], "assignedScope": ["web/ui.jsx"]},
            {"id": "verify", "title": "Verify", "dependencies": ["backend", "conflicting", "frontend"]},
        ],
    )
    waves = {node["nodeId"]: node["wave"] for node in graph["nodes"]}

    assert waves["research"] == waves["backend"] == 0
    assert waves["conflicting"] > waves["backend"]
    assert waves["frontend"] > waves["research"]
    assert waves["verify"] > max(waves["backend"], waves["conflicting"], waves["frontend"])
    assert graph["governor"]["strategy"] == "dependency_and_scope_aware"


def test_lifecycle_and_synthesis_are_persisted_without_fake_progress(tmp_path: pathlib.Path) -> None:
    store = NeyviaConversationStore(tmp_path)
    conversation = store.create_conversation(kind="orchestration", title="Compare implementations")
    store.create_concurrency_plan(
        conversation["conversationId"],
        tasks=[
            {"id": "candidate_a", "title": "Candidate A"},
            {"id": "candidate_b", "title": "Candidate B"},
        ],
    )
    ready = store.transition_agent_node("candidate_a", lifecycle_stage="ready", progress={"current": 0, "total": 0})
    completed = store.transition_agent_node(
        "candidate_a",
        lifecycle_stage="completed",
        result_summary={"tests": "passed"},
    )
    synthesis = store.record_synthesis(
        conversation["conversationId"],
        candidate_node_ids=["candidate_a", "candidate_b"],
        recommendation="Adopt candidate A",
        rationale="It passed the required behavior checks.",
        evidence={"candidate_a": {"tests": "passed"}},
    )
    restarted = NeyviaConversationStore(tmp_path)
    graph = restarted.agent_graph(conversation["conversationId"])

    assert ready["progress"] == {"current": 0, "total": 0}
    assert completed["lifecycleStage"] == "completed"
    assert synthesis["recommendation"] == "Adopt candidate A"
    assert graph["synthesis"]["evidence"]["candidate_a"]["tests"] == "passed"


def test_delete_removes_search_and_context_but_keeps_tombstone(tmp_path: pathlib.Path) -> None:
    store = NeyviaConversationStore(tmp_path)
    conversation = store.create_conversation(kind="chat", title="Delete this indexed thread")
    store.put_context_atom(conversation["conversationId"], kind="decision", content="Indexed secret decision")
    assert store.search("indexed secret")["results"]

    deleted = store.delete_conversation(conversation["conversationId"], now="2026-07-21T14:00:00Z")

    assert deleted["deleted"] is True
    assert store.search("indexed secret")["results"] == []
    assert store.retrieve_context("indexed secret")["items"] == []
    assert store.get_conversation(conversation["conversationId"])["deletedAt"] == "2026-07-21T14:00:00Z"


def test_legacy_json_import_is_idempotent_and_searchable(tmp_path: pathlib.Path) -> None:
    store = NeyviaConversationStore(tmp_path)
    legacy = {
        "chatSessions": [
            {
                "id": "chat-legacy",
                "workspaceId": "workspace_primary",
                "title": "Recovered model training notes",
                "createdAt": "2026-07-09T10:00:00Z",
                "updatedAt": "2026-07-09T10:02:00Z",
            }
        ],
        "chatSessionTranscripts": {
            "chat-legacy": [
                {
                    "id": "turn-legacy",
                    "role": "user",
                    "title": "Preserve the fine-tuning recipe across crashes.",
                    "source": "operator-submitted",
                    "createdAt": "2026-07-09T10:01:00Z",
                }
            ]
        },
    }

    first = store.import_legacy_state(legacy)
    second = store.import_legacy_state(legacy)

    assert first["importedConversations"] == 1
    assert first["importedTurns"] == 1
    assert second["importedConversations"] == 0
    assert second["importedTurns"] == 0
    assert second["skippedConversations"] == 1
    assert second["skippedTurns"] == 1
    assert store.search("fine-tuning recipe")["results"][0]["conversationId"] == "chat-legacy"
