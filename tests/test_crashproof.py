from __future__ import annotations

import pathlib
import sys
from datetime import datetime, timedelta, timezone

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.crashproof import CrashProofStore


def _later(base: str, seconds: int) -> str:
    value = datetime.fromisoformat(base.replace("Z", "+00:00")) + timedelta(seconds=seconds)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def test_submit_is_idempotent_and_persists_across_restart(tmp_path: pathlib.Path) -> None:
    store = CrashProofStore(tmp_path)
    first = store.submit_task(
        mission_id="mission_new_1",
        kind="research",
        idempotency_key="query:stable",
        payload={"query": "N-E-Y-V-I-A durability"},
    )
    duplicate = store.submit_task(
        mission_id="mission_new_1",
        kind="research",
        idempotency_key="query:stable",
        payload={"query": "would otherwise duplicate"},
    )

    restarted = CrashProofStore(tmp_path)
    persisted = restarted.get_task(first["taskId"])

    assert duplicate["taskId"] == first["taskId"]
    assert duplicate["deduplicated"] is True
    assert persisted["payload"] == {"query": "N-E-Y-V-I-A durability"}
    assert len(restarted.list_tasks(mission_id="mission_new_1")) == 1


def test_expired_work_is_requeued_after_coordinator_loss(tmp_path: pathlib.Path) -> None:
    now = "2026-07-21T10:00:00Z"
    store = CrashProofStore(tmp_path)
    submitted = store.submit_task(
        mission_id="mission_new_2",
        kind="model.train",
        idempotency_key="model:01",
        now=now,
    )
    claimed = store.claim_next(worker_id="gpu-worker", lease_seconds=30, now=now)

    recovered = CrashProofStore(tmp_path).recover_interrupted(now=_later(now, 31))
    task = store.get_task(submitted["taskId"])

    assert claimed and claimed["status"] == "working"
    assert recovered == [submitted["taskId"]]
    assert task["status"] == "queued"
    assert [event["kind"] for event in store.task_events(task["taskId"])] == [
        "submitted",
        "claimed",
        "recovered.interrupted",
    ]


def test_transition_checkpoints_and_invalid_terminal_rewrite(tmp_path: pathlib.Path) -> None:
    store = CrashProofStore(tmp_path)
    task = store.submit_task(mission_id="mission_new_3", kind="browser", idempotency_key="browser:1")
    store.claim_next(worker_id="browser-worker")
    waiting = store.transition_task(
        task["taskId"],
        "waiting",
        checkpoint={"url": "https://example.test", "step": 4},
        next_wakeup_at="2026-07-21T15:00:00Z",
    )
    completed = store.transition_task(waiting["taskId"], "completed", result={"title": "Ready"})

    assert waiting["checkpoint"]["step"] == 4
    assert completed["result"] == {"title": "Ready"}
    with pytest.raises(ValueError, match="invalid task transition"):
        store.transition_task(completed["taskId"], "working")


def test_result_sets_deduplicate_and_return_compact_summary(tmp_path: pathlib.Path) -> None:
    store = CrashProofStore(tmp_path)
    result_set_id = store.create_result_set(
        mission_id="mission_new_4", kind="research.sources"
    )["resultSetId"]
    first = store.add_result_item(
        result_set_id,
        payload={"title": "Primary evidence"},
        source="https://example.test/source",
    )
    duplicate = store.add_result_item(
        result_set_id,
        payload={"title": "Primary evidence"},
        source="https://example.test/source",
    )
    for index in range(99):
        store.add_result_item(
            result_set_id,
            payload={"index": index},
            source=f"https://example.test/{index}",
            status="failed" if index == 3 else "completed",
        )

    summary = store.summarize_result_set(result_set_id, sample_limit=3)

    assert duplicate["itemId"] == first["itemId"]
    assert duplicate["deduplicated"] is True
    assert summary["total"] == 100
    assert summary["byStatus"] == {"completed": 99, "failed": 1}
    assert len(summary["samples"]) == 3


def test_time_snapshot_skips_optional_work_and_reserves_verification(tmp_path: pathlib.Path) -> None:
    store = CrashProofStore(tmp_path)
    now = "2026-07-21T12:00:00Z"
    optional = store.time_snapshot(
        now=now,
        deadline_at=_later(now, 90),
        estimated_next_seconds=60,
        verification_reserve_seconds=45,
        optional=True,
    )
    required = store.time_snapshot(
        now=now,
        deadline_at=_later(now, 90),
        estimated_next_seconds=60,
        verification_reserve_seconds=45,
        optional=False,
    )

    assert optional["skipOptional"] is True
    assert optional["shouldContinue"] is False
    assert required["shouldContinue"] is True
    assert required["deadlineRisk"] is True


def test_autonomy_lease_is_scoped_expiring_revocable_and_inherited(tmp_path: pathlib.Path) -> None:
    store = CrashProofStore(tmp_path)
    now = "2026-07-21T12:00:00Z"
    root = tmp_path / "workspace"
    root.mkdir()
    parent = store.create_autonomy_lease(
        mission_id="mission_new_5",
        duration_seconds=600,
        now=now,
        policy={
            "allowedActions": ["*"],
            "allowedRoots": [str(root)],
            "allowedDomains": ["docs.example.test"],
            "maxSpend": 0,
            "destructiveAllowed": False,
            "publicCommunicationAllowed": False,
        },
    )
    child = store.create_autonomy_lease(
        mission_id="mission_new_5",
        parent_lease_id=parent["leaseId"],
        duration_seconds=300,
        now=now,
        policy={
            "allowedActions": ["file.write"],
            "allowedRoots": [str(root)],
            "maxSpend": 0,
        },
    )

    granted = store.autonomy_allows(
        child["leaseId"],
        action="file.write",
        context={"path": root / "result.json"},
        now=_later(now, 10),
    )
    outside = store.autonomy_allows(
        child["leaseId"],
        action="file.write",
        context={"path": tmp_path / "outside.json"},
        now=_later(now, 10),
    )
    destructive = store.autonomy_allows(
        child["leaseId"],
        action="file.write",
        context={"path": root / "result.json", "destructive": True},
        now=_later(now, 10),
    )
    expired = store.autonomy_allows(
        child["leaseId"],
        action="file.write",
        context={"path": root / "result.json"},
        now=_later(now, 301),
    )

    assert granted["allowed"] is True
    assert outside["reason"] == "path_out_of_scope"
    assert destructive["reason"] in {"destructive_not_granted", "parent_denied"}
    assert expired["reason"] == "lease_inactive"
    assert store.revoke_autonomy_lease(parent["leaseId"], now=_later(now, 20))["active"] is False


def test_sparse_28_model_batch_needs_no_model_wake_while_work_is_running(tmp_path: pathlib.Path) -> None:
    store = CrashProofStore(tmp_path)
    mission_id = "mission_new_28_models"
    task_ids = []
    for index in range(28):
        task = store.submit_task(
            mission_id=mission_id,
            kind="model.train",
            idempotency_key=f"model:{index:02d}",
            payload={"modelIndex": index, "wakePolicy": "terminal_or_input_only"},
        )
        task_ids.append(task["taskId"])

    restarted = CrashProofStore(tmp_path)
    running = restarted.list_tasks(mission_id=mission_id)

    assert len(task_ids) == len(set(task_ids)) == 28
    assert len(running) == 28
    assert all(task["status"] == "queued" for task in running)
    assert all(task["payload"]["wakePolicy"] == "terminal_or_input_only" for task in running)
