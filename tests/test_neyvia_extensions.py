from __future__ import annotations

import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.crashproof import CrashProofStore
from grant_agent.neyvia_coordinator import NeyviaCoordinator
from grant_agent.neyvia_extension_worker import run_extension_task


def test_coordinator_queues_one_idempotent_background_job(tmp_path: pathlib.Path) -> None:
    store = CrashProofStore(tmp_path)
    task = store.submit_task(
        mission_id="mission_extension",
        kind="extension.research",
        idempotency_key="research:1",
        payload={"query": "N-E-Y-V-I-A"},
    )
    coordinator = NeyviaCoordinator(tmp_path)

    first = coordinator.reconcile_once()
    second = coordinator.reconcile_once()
    updated = store.get_task(task["taskId"])
    jobs = coordinator.cluster.list_jobs(limit=20)

    assert first["queued"] == [task["taskId"]]
    assert second["queued"] == []
    assert updated["status"] == "waiting"
    assert updated["checkpoint"]["wakePolicy"] == "terminal_or_input_only"
    assert [job["jobId"] for job in jobs].count(f"neyvia_{task['taskId']}") == 1


def test_coordinator_completes_a_batch_when_children_finish_before_first_reconcile(tmp_path: pathlib.Path) -> None:
    store = CrashProofStore(tmp_path)
    parent = store.submit_task(
        mission_id="mission_fast_batch",
        kind="extension.model-training-batch",
        idempotency_key="batch:fast",
    )
    child = store.submit_task(
        mission_id="mission_fast_batch",
        kind="model.train",
        idempotency_key="batch:fast:model:000",
        parent_task_id=parent["taskId"],
    )
    store.transition_task(child["taskId"], "working")
    store.transition_task(child["taskId"], "completed", result={"improved": True})

    NeyviaCoordinator(tmp_path).reconcile_once()

    assert store.get_task(parent["taskId"])["status"] == "completed"


def test_research_worker_persists_real_workspace_evidence(tmp_path: pathlib.Path) -> None:
    source = tmp_path / "source.txt"
    source.write_text("N-E-Y-V-I-A durable research evidence\n", encoding="utf-8")
    store = CrashProofStore(tmp_path)
    task = store.submit_task(
        mission_id="mission_research",
        kind="extension.research",
        idempotency_key="research:workspace",
        payload={"query": "durable research evidence", "workspaceRoot": str(tmp_path)},
    )

    result = run_extension_task(tmp_path, task["taskId"])
    persisted = store.get_task(task["taskId"])

    assert persisted["status"] == "completed"
    assert result["summary"]["total"] == 1
    assert result["summary"]["samples"][0]["payload"]["path"] == "source.txt"


def test_computer_use_refuses_to_interrupt_active_desktop(tmp_path: pathlib.Path, monkeypatch) -> None:
    monkeypatch.delenv("NEYVIA_ISOLATED_DESKTOP", raising=False)
    store = CrashProofStore(tmp_path)
    task = store.submit_task(
        mission_id="mission_computer",
        kind="extension.computer-use",
        idempotency_key="computer:1",
        payload={"actions": [{"type": "click", "x": 1, "y": 1}]},
    )

    result = run_extension_task(tmp_path, task["taskId"])
    persisted = store.get_task(task["taskId"])

    assert result["reason"] == "isolated_desktop_required"
    assert persisted["status"] == "input_required"
    assert "will not be interrupted" in persisted["checkpoint"]["message"]


def test_real_torch_training_task_writes_model_and_improves_loss(tmp_path: pathlib.Path) -> None:
    store = CrashProofStore(tmp_path)
    task = store.submit_task(
        mission_id="mission_training",
        kind="model.train",
        idempotency_key="model:one",
        payload={
            "modelIndex": 0,
            "training": {"kind": "torch.linear.proof", "epochs": 40, "device": "cpu"},
        },
    )

    result = run_extension_task(tmp_path, task["taskId"])

    assert result["improved"] is True
    assert result["finalLoss"] < result["initialLoss"]
    assert pathlib.Path(result["modelPath"]).exists()
    assert store.get_task(task["taskId"])["status"] == "completed"


def test_browser_task_resumes_from_checkpoint_url_and_action_index(tmp_path: pathlib.Path) -> None:
    store = CrashProofStore(tmp_path)
    task = store.submit_task(
        mission_id="mission_browser_resume",
        kind="extension.browser",
        idempotency_key="browser:resume",
        payload={
            "objective": "Resume after a browser worker restart.",
            "actions": [
                {"id": "navigate", "type": "navigate", "url": "data:text/html,<main id='proof'>resumed</main>"},
                {"id": "read", "type": "read", "selector": "#proof"},
            ],
        },
    )
    store.transition_task(
        task["taskId"],
        "working",
        checkpoint={
            "actionIndex": 1,
            "url": "data:text/html,<main id='proof'>resumed</main>",
            "outputs": [],
            "screenshots": [],
        },
    )

    result = run_extension_task(tmp_path, task["taskId"])

    assert store.get_task(task["taskId"])["status"] == "completed"
    assert result["outputs"][0]["text"] == "resumed"
    assert store.get_task(task["taskId"])["checkpoint"]["actionIndex"] == 2


def test_headless_browser_task_captures_checkpointed_proof(tmp_path: pathlib.Path) -> None:
    store = CrashProofStore(tmp_path)
    task = store.submit_task(
        mission_id="mission_browser",
        kind="extension.browser",
        idempotency_key="browser:proof",
        payload={
            "startUrl": "data:text/html,<title>N-E-Y-V-I-A proof</title><main>Crash proof ready</main>"
        },
    )

    result = run_extension_task(tmp_path, task["taskId"])
    persisted = store.get_task(task["taskId"])

    assert result["title"] == "N-E-Y-V-I-A proof"
    assert "Crash proof ready" in result["outputs"][0]["text"]
    assert pathlib.Path(result["screenshots"][0]).exists()
    assert persisted["checkpoint"]["actionIndex"] == 3


def test_batch_parent_completes_only_after_all_children_are_terminal(tmp_path: pathlib.Path) -> None:
    store = CrashProofStore(tmp_path)
    parent = store.submit_task(
        mission_id="mission_batch",
        kind="extension.model-training-batch",
        idempotency_key="batch:2",
    )
    children = [
        store.submit_task(
            mission_id="mission_batch",
            kind="model.train",
            idempotency_key=f"batch:2:model:{index}",
            parent_task_id=parent["taskId"],
        )
        for index in range(2)
    ]
    coordinator = NeyviaCoordinator(tmp_path)
    coordinator.reconcile_once()
    assert store.get_task(parent["taskId"])["status"] == "waiting"

    for child in children:
        store.transition_task(child["taskId"], "working")
        store.transition_task(child["taskId"], "completed", result={"ok": True})
    coordinator.reconcile_once()

    completed = store.get_task(parent["taskId"])
    assert completed["status"] == "completed"
    assert completed["result"]["counts"] == {"completed": 2}
