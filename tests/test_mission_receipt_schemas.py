from dataclasses import asdict
from datetime import datetime

from grant_agent.models import (
    EXECUTION_RECEIPT_SCHEMA_VERSION,
    FINAL_PROOF_RECEIPT_SCHEMA_VERSION,
    NIGHT_READINESS_RECEIPT_SCHEMA_VERSION,
    PLAN_RECEIPT_SCHEMA_VERSION,
    REPAIR_RECEIPT_SCHEMA_VERSION,
    VERIFICATION_RECEIPT_DECISIONS,
    VERIFICATION_RECEIPT_SCHEMA_VERSION,
    ExecutionReceipt,
    FinalProofReceipt,
    MissionRunReceiptRef,
    NightReadinessReceipt,
    PlanReceipt,
    RepairReceipt,
    VerificationReceipt,
)


def test_mission_receipt_schemas_cover_required_phase_contracts() -> None:
    readiness = NightReadinessReceipt(
        receipt_id="receipt_ready_1",
        mission_id="mission_2",
        host="Sysnology",
        runtime="hermes",
        workspace="/volume1/Saclay/projects/vibe-coding-platform",
        status="passed",
        summary="Night run can start.",
        checks={"nas_worker_alive": True, "workspace_path_exists": True},
        masked_keys={"OPENAI_API_KEY": "sk-...abcd"},
    )
    plan = PlanReceipt(
        receipt_id="receipt_plan_1",
        mission_id="mission_2",
        host="Sysnology",
        runtime="hermes",
        workspace="/volume1/Saclay/projects/vibe-coding-platform",
        status="planned",
        summary="Plan ready.",
        goal_restatement="Finish the queued NAS mission with proof.",
        tasks=[{"id": "task_1", "title": "Inspect current state"}],
        file_scope=["src/grant_agent/models.py"],
        selected_skills=["fluxio-workbench-studio"],
        verification_ladder=["py_compile", "focused pytest"],
    )
    execution = ExecutionReceipt(
        receipt_id="receipt_exec_1",
        mission_id="mission_2",
        host="Codex2",
        runtime="codex",
        workspace="C:/Users/paul/projects/vibe-coding-platform",
        status="completed",
        summary="Executor changed schema files.",
        tasks_attempted=["Add receipt dataclasses"],
        tasks_completed=["Add receipt dataclasses"],
        changed_files=["src/grant_agent/models.py"],
        commands_run=[{"command": "python -m py_compile src/grant_agent/models.py", "exit_code": 0}],
    )
    verification = VerificationReceipt(
        receipt_id="receipt_verify_1",
        mission_id="mission_2",
        host="Codex2",
        runtime="pytest",
        workspace="C:/Users/paul/projects/vibe-coding-platform",
        status="accepted",
        summary="Focused tests passed.",
        decision="accepted",
        passed=["schema contract test"],
        evidence_inspected=["tests/test_mission_receipt_schemas.py"],
        satisfies_original_goal=True,
    )
    repair = RepairReceipt(
        receipt_id="receipt_repair_1",
        mission_id="mission_2",
        host="Codex2",
        runtime="codex",
        workspace="C:/Users/paul/projects/vibe-coding-platform",
        status="not_needed",
        summary="No repair loop needed.",
    )
    final = FinalProofReceipt(
        receipt_id="receipt_final_1",
        mission_id="mission_2",
        host="Codex2",
        runtime="codex",
        workspace="C:/Users/paul/projects/vibe-coding-platform",
        status="completed",
        summary="Mission completed with receipt proof.",
        final_mission_status="completed",
        receipts_produced=[
            MissionRunReceiptRef(
                receipt_id="receipt_verify_1",
                kind="verification",
                status="accepted",
                path=".agent_control/mission_runs/mission_2/receipts/receipt_verify_1.json",
            )
        ],
        verification_result="accepted",
    )

    payloads = [asdict(item) for item in [readiness, plan, execution, verification, repair, final]]

    assert [payload["schema"] for payload in payloads] == [
        NIGHT_READINESS_RECEIPT_SCHEMA_VERSION,
        PLAN_RECEIPT_SCHEMA_VERSION,
        EXECUTION_RECEIPT_SCHEMA_VERSION,
        VERIFICATION_RECEIPT_SCHEMA_VERSION,
        REPAIR_RECEIPT_SCHEMA_VERSION,
        FINAL_PROOF_RECEIPT_SCHEMA_VERSION,
    ]
    assert [payload["phase"] for payload in payloads] == [
        "preflight",
        "planner",
        "executor",
        "verifier",
        "repair",
        "final_report",
    ]
    for payload in payloads:
        assert payload["receipt_id"]
        assert payload["mission_id"] == "mission_2"
        assert payload["host"]
        assert payload["runtime"]
        assert payload["workspace"]
        assert payload["status"]
        assert payload["summary"]
        assert isinstance(payload["inputs"], dict)
        assert isinstance(payload["outputs"], dict)
        assert isinstance(payload["proof_paths"], list)
        datetime.fromisoformat(payload["generated_at"])

    assert verification.decision in VERIFICATION_RECEIPT_DECISIONS
    assert final.receipts_produced[0].kind == "verification"


def test_receipt_mutable_defaults_are_independent_per_instance() -> None:
    first = ExecutionReceipt(
        receipt_id="receipt_exec_first",
        mission_id="mission_first",
        host="Codex2",
        runtime="codex",
        workspace="workspace",
        status="completed",
        summary="First.",
    )
    second = ExecutionReceipt(
        receipt_id="receipt_exec_second",
        mission_id="mission_second",
        host="Codex2",
        runtime="codex",
        workspace="workspace",
        status="completed",
        summary="Second.",
    )

    first.tasks_attempted.append("task")
    first.changed_files.append("src/grant_agent/models.py")
    first.commands_run.append({"command": "pytest", "exit_code": 0})
    first.inputs["plan_receipt"] = "receipt_plan_first"
    first.proof_paths.append(".agent_control/proof.json")

    assert second.tasks_attempted == []
    assert second.changed_files == []
    assert second.commands_run == []
    assert second.inputs == {}
    assert second.proof_paths == []


def test_verification_receipt_names_all_allowed_decisions() -> None:
    assert VERIFICATION_RECEIPT_DECISIONS == (
        "accepted",
        "repair_needed",
        "blocked",
        "operator_needed",
    )
