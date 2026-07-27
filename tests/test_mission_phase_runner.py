import pytest

from grant_agent.mission_phase_runner import (
    MISSION_PHASE_RUNNER_SCHEMA,
    MissionPhaseTransitionError,
    complete_current_phase,
    start_current_phase,
)
from grant_agent.models import MissionRun, MissionRunReceiptRef


def _run() -> MissionRun:
    return MissionRun(
        mission_run_id="run_mission_2_001",
        mission_id="mission_2",
        workspace_id="fluxio",
        objective="Run a mission through phase control.",
        runtime_id="codex",
        assigned_host="Codex2",
        lease_id="lease_1",
    )


def test_phase_runner_advances_normal_flow_without_executing_fake_work() -> None:
    run = _run()

    for phase, receipt_kind, next_phase in [
        ("preflight", "readiness", "planner"),
        ("planner", "plan", "executor"),
        ("executor", "execution", "verifier"),
        ("verifier", "verification", "final_report"),
    ]:
        state = start_current_phase(run)
        assert state.phase == phase
        assert state.status == "running"
        transition = complete_current_phase(
            run,
            outcome="accepted" if phase == "verifier" else "completed",
            receipt_ref=MissionRunReceiptRef(
                receipt_id=f"receipt_{receipt_kind}",
                kind=receipt_kind,
                status="accepted" if phase == "verifier" else "completed",
                path=f".agent_control/mission_runs/mission_2/receipts/{receipt_kind}.json",
                summary=f"{receipt_kind} receipt recorded.",
            ),
        )
        assert transition.schema == MISSION_PHASE_RUNNER_SCHEMA
        assert transition.from_phase == phase
        assert transition.to_phase == next_phase
        assert run.current_phase == next_phase
        assert run.status == "running"

    start_current_phase(run)
    transition = complete_current_phase(run, outcome="completed", summary="Final report complete.")

    assert transition.terminal is True
    assert run.status == "completed"
    assert run.current_phase == "final_report"
    assert run.completed_at
    assert [state.phase for state in run.phases] == [
        "preflight",
        "planner",
        "executor",
        "verifier",
        "final_report",
    ]
    assert [receipt.kind for receipt in run.receipts] == ["readiness", "plan", "execution", "verification"]


def test_verifier_repair_needed_routes_to_single_repair_phase_then_back_to_verifier() -> None:
    run = _run()
    for _phase in ["preflight", "planner", "executor"]:
        start_current_phase(run)
        complete_current_phase(run)

    start_current_phase(run)
    transition = complete_current_phase(run, outcome="repair_needed", summary="Verifier found a fixable issue.")

    assert transition.to_phase == "repair"
    assert run.status == "repair_needed"
    assert run.current_phase == "repair"
    assert run.metadata["repair_loop_count"] == 1
    assert run.metadata["maximum_repair_loops"] == 1

    start_current_phase(run)
    transition = complete_current_phase(run, outcome="completed", summary="Repair attempted.")

    assert transition.to_phase == "verifier"
    assert run.status == "running"
    assert run.current_phase == "verifier"
    assert [state.phase for state in run.phases].count("verifier") == 1
    assert [state.phase for state in run.phases].count("repair") == 1


def test_second_repair_needed_blocks_instead_of_looping_forever() -> None:
    run = _run()
    for _phase in ["preflight", "planner", "executor"]:
        start_current_phase(run)
        complete_current_phase(run)

    start_current_phase(run)
    complete_current_phase(run, outcome="repair_needed")
    start_current_phase(run)
    complete_current_phase(run, outcome="completed")
    start_current_phase(run)
    transition = complete_current_phase(run, outcome="repair_needed")

    assert transition.terminal is True
    assert transition.to_phase == "verifier"
    assert run.status == "blocked"
    assert run.current_phase == "verifier"
    assert run.metadata["repair_loop_count"] == 1
    assert run.metadata["repair_loop_limit_exhausted"] is True
    verifier_state = next(state for state in run.phases if state.phase == "verifier")
    assert verifier_state.status == "blocked"
    assert "repair loop limit is exhausted" in verifier_state.error


def test_blocked_phase_stops_without_advancing_or_claiming_completion() -> None:
    run = _run()
    start_current_phase(run)

    transition = complete_current_phase(run, outcome="blocked", error="runtime auth missing")

    assert transition.terminal is True
    assert run.status == "blocked"
    assert run.current_phase == "preflight"
    assert run.phases[0].status == "blocked"
    assert run.completed_at


def test_runner_rejects_restarting_completed_or_terminal_runs() -> None:
    run = _run()
    start_current_phase(run)
    complete_current_phase(run)
    run.current_phase = "preflight"
    with pytest.raises(MissionPhaseTransitionError):
        start_current_phase(run)

    terminal = _run()
    terminal.status = "completed"
    with pytest.raises(MissionPhaseTransitionError):
        start_current_phase(terminal)
