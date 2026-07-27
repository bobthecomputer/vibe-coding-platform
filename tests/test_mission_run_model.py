from dataclasses import asdict
from datetime import datetime

from grant_agent.models import (
    MISSION_RUN_PHASES,
    MISSION_RUN_SCHEMA_VERSION,
    MISSION_RUN_STATUSES,
    MISSION_RUN_TERMINAL_STATUSES,
    MissionRun,
    MissionRunPhaseState,
    MissionRunProcessRef,
    MissionRunReceiptRef,
)


def test_mission_run_envelope_serializes_core_lifecycle_truth() -> None:
    run = MissionRun(
        mission_run_id="run_mission_2_001",
        mission_id="mission_2",
        workspace_id="fluxio",
        objective="Finish the queued NAS mission.",
        runtime_id="hermes",
        run_profile="night",
        preferred_host="Sysnology",
        assigned_host="Sysnology",
        lease_id="lease_123",
        lease_status="active",
        file_scope=["src/grant_agent/models.py"],
        selected_skills=["fluxio-workbench-studio"],
    )
    run.phases.append(
        MissionRunPhaseState(
            phase="planner",
            status="completed",
            host_id="Sysnology",
            runtime_id="hermes",
            lease_id="lease_123",
            receipt_id="receipt_plan_1",
            receipt_path=".agent_control/mission_runs/mission_2/receipts/plan.json",
        )
    )
    run.process_tree.append(
        MissionRunProcessRef(
            process_key="proc_runtime_1",
            kind="runtime",
            command="hermes --run mission_2",
            cwd="/volume1/Fluxio",
            host_id="Sysnology",
            pid=4242,
            ttl_seconds=3600,
        )
    )
    run.receipts.append(
        MissionRunReceiptRef(
            receipt_id="receipt_plan_1",
            kind="plan",
            status="accepted",
            path=".agent_control/mission_runs/mission_2/receipts/plan.json",
            producer_phase="planner",
        )
    )

    payload = asdict(run)

    assert payload["schema_version"] == MISSION_RUN_SCHEMA_VERSION
    assert payload["status"] == "draft"
    assert payload["current_phase"] == "preflight"
    assert payload["preferred_host"] == "Sysnology"
    assert payload["assigned_host"] == "Sysnology"
    assert payload["lease_id"] == "lease_123"
    assert payload["lease_status"] == "active"
    assert payload["file_scope"] == ["src/grant_agent/models.py"]
    assert payload["selected_skills"] == ["fluxio-workbench-studio"]
    assert payload["phases"][0]["phase"] == "planner"
    assert payload["phases"][0]["receipt_id"] == "receipt_plan_1"
    assert payload["process_tree"][0]["pid"] == 4242
    assert payload["process_tree"][0]["ttl_seconds"] == 3600
    assert payload["receipts"][0]["kind"] == "plan"
    datetime.fromisoformat(payload["created_at"])
    datetime.fromisoformat(payload["updated_at"])


def test_mission_run_defaults_are_independent_per_instance() -> None:
    first = MissionRun(
        mission_run_id="run_first",
        mission_id="mission_first",
        workspace_id="fluxio",
        objective="First mission.",
    )
    second = MissionRun(
        mission_run_id="run_second",
        mission_id="mission_second",
        workspace_id="fluxio",
        objective="Second mission.",
    )

    first.file_scope.append("src/only-first.py")
    first.selected_skills.append("skill-one")
    first.phases.append(MissionRunPhaseState(phase="preflight"))
    first.receipts.append(MissionRunReceiptRef("receipt_1", "readiness", "passed"))
    first.process_tree.append(
        MissionRunProcessRef("proc_1", "command", "python -V", "/workspace", "Sysnology")
    )
    first.metadata["owner"] = "first"

    assert second.file_scope == []
    assert second.selected_skills == []
    assert second.phases == []
    assert second.receipts == []
    assert second.process_tree == []
    assert second.metadata == {}


def test_mission_run_contract_names_expected_phases_and_statuses() -> None:
    assert MISSION_RUN_PHASES == (
        "preflight",
        "planner",
        "executor",
        "verifier",
        "repair",
        "final_report",
    )
    assert "queued" in MISSION_RUN_STATUSES
    assert "repair_needed" in MISSION_RUN_STATUSES
    assert MISSION_RUN_TERMINAL_STATUSES == (
        "blocked",
        "failed",
        "completed",
        "cancelled",
    )
