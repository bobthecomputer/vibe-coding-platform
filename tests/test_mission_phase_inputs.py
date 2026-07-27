import pytest

from grant_agent.mission_phase_inputs import (
    EXECUTOR_PHASE_INPUT_SCHEMA,
    SKILL_RELEVANCE_CHECK_SCHEMA,
    VERIFIER_PHASE_INPUT_SCHEMA,
    build_executor_phase_input,
    build_verifier_phase_input,
    check_selected_skill_relevance,
)
from grant_agent.models import ExecutionReceipt
from grant_agent.planner import build_docs_first_plan_receipt


def test_executor_phase_input_contains_only_goal_plan_skills_and_file_scope() -> None:
    plan = build_docs_first_plan_receipt(
        objective="Implement the executor capsule.",
        docs=["large doc body" * 100],
        mission_id="mission_2",
        mission_run_id="run_mission_2_001",
        host="Codex2",
        runtime="codex",
        workspace="C:/Users/paul/projects/vibe-coding-platform",
        file_scope=["src/grant_agent/mission_phase_inputs.py"],
        selected_skills=["fluxio-workbench-studio"],
    )
    plan.metadata["fullMissionHistory"] = ["must not leak"]
    plan.inputs["rawDocs"] = "must not leak"

    capsule = build_executor_phase_input(
        original_goal="Implement the executor capsule.",
        plan_receipt=plan,
    )
    payload = capsule.plan_receipt

    assert capsule.schema == EXECUTOR_PHASE_INPUT_SCHEMA
    assert capsule.original_goal == "Implement the executor capsule."
    assert capsule.selected_skills == ["fluxio-workbench-studio"]
    assert capsule.file_scope == ["src/grant_agent/mission_phase_inputs.py"]
    assert payload["schema"] == "fluxio.plan_receipt.v1"
    assert payload["mission_id"] == "mission_2"
    assert payload["mission_run_id"] == "run_mission_2_001"
    assert "inputs" not in payload
    assert "outputs" not in payload
    assert "metadata" not in payload
    assert "fullMissionHistory" not in str(payload)
    assert "rawDocs" not in str(payload)


def test_executor_phase_input_caps_plan_lists_for_executor_context() -> None:
    plan = build_docs_first_plan_receipt(
        objective="Change many files.",
        docs=[],
        mission_id="mission_3",
        host="Sysnology",
        runtime="hermes",
        workspace="/volume1/Saclay/projects/vibe-coding-platform",
        file_scope=[f"file_{index}.py" for index in range(120)],
        selected_skills=[f"skill_{index}" for index in range(50)],
        forbidden_paths=[f"forbidden_{index}" for index in range(60)],
    )
    plan.tasks = [{"id": f"task_{index}", "title": "x" * 300, "status": "pending"} for index in range(60)]

    capsule = build_executor_phase_input(original_goal="x" * 1200, plan_receipt=plan)

    assert len(capsule.original_goal) == 1000
    assert len(capsule.file_scope) == 80
    assert len(capsule.selected_skills) == 24
    assert len(capsule.plan_receipt["tasks"]) == 40
    assert max(len(task["title"]) for task in capsule.plan_receipt["tasks"]) <= 160
    assert len(capsule.plan_receipt["forbidden_paths"]) == 40


def test_executor_phase_input_receives_only_selected_skill_ids_from_skill_brief_plan() -> None:
    plan = build_docs_first_plan_receipt(
        objective="Run verification from a skill brief.",
        docs=[],
        mission_id="mission_executor_boundary",
        host="Codex2",
        runtime="codex",
        workspace="C:/workspace",
        skill_brief={
            "schema": "fluxio.skill_brief.v1",
            "brief_id": "brief_executor",
            "selected_skills": [
                {
                    "skillId": "run_verification_suite",
                    "description": "This full description must stay in planner-only context.",
                    "permissions": ["shell"],
                },
                {"skillId": "workspace_search", "description": "Search full catalog."},
            ],
            "repo_specific_skills": [{"skillId": "workspace_secret_skill"}],
            "known_failures": [{"skillId": "run_verification_suite", "reason": "must not leak"}],
        },
    )

    capsule = build_executor_phase_input(
        original_goal="Run verification from a skill brief.",
        plan_receipt=plan,
    )

    assert capsule.selected_skills == ["run_verification_suite", "workspace_search"]
    assert capsule.plan_receipt["selected_skills"] == ["run_verification_suite", "workspace_search"]
    assert "brief_executor" not in str(capsule.plan_receipt)
    assert "repo_specific_skills" not in str(capsule.plan_receipt)
    assert "workspace_secret_skill" not in str(capsule.plan_receipt)
    assert "must not leak" not in str(capsule.plan_receipt)


def test_executor_phase_input_rejects_non_plan_receipts() -> None:
    with pytest.raises(ValueError):
        build_executor_phase_input(
            original_goal="Run executor.",
            plan_receipt={"schema": "fluxio.execution_receipt.v1"},
        )


def test_verifier_phase_input_contains_goal_plan_execution_changed_files_and_artifacts() -> None:
    plan = build_docs_first_plan_receipt(
        objective="Verify the executor capsule.",
        docs=["raw doc should not leak" * 100],
        mission_id="mission_4",
        host="Codex2",
        runtime="codex",
        workspace="C:/Users/paul/projects/vibe-coding-platform",
        file_scope=["src/grant_agent/mission_phase_inputs.py"],
        selected_skills=["fluxio-workbench-studio"],
    )
    execution = ExecutionReceipt(
        receipt_id="receipt_exec_1",
        mission_id="mission_4",
        host="Codex2",
        runtime="codex",
        workspace="C:/Users/paul/projects/vibe-coding-platform",
        status="completed",
        summary="Executor completed targeted files.",
        changed_files=["src/grant_agent/mission_phase_inputs.py"],
        commands_run=[{"command": "python -m pytest tests/test_mission_phase_inputs.py -q", "exit_code": 0}],
        stdout_summaries=["passed" * 100],
        proof_paths=[".agent_control/mission_runs/mission_4/proof/pytest.txt"],
    )
    execution.metadata["fullRuntimeTranscript"] = "must not leak"

    capsule = build_verifier_phase_input(
        original_goal="Verify the executor capsule.",
        plan_receipt=plan,
        execution_receipt=execution,
        changed_files=["src/grant_agent/mission_phase_inputs.py", "tests/test_mission_phase_inputs.py"],
        proof_artifacts=[".agent_control/mission_runs/mission_4/proof/pytest.txt"],
    )

    assert capsule.schema == VERIFIER_PHASE_INPUT_SCHEMA
    assert capsule.original_goal == "Verify the executor capsule."
    assert capsule.changed_files == [
        "src/grant_agent/mission_phase_inputs.py",
        "tests/test_mission_phase_inputs.py",
    ]
    assert capsule.proof_artifacts == [".agent_control/mission_runs/mission_4/proof/pytest.txt"]
    assert capsule.plan_receipt["schema"] == "fluxio.plan_receipt.v1"
    assert capsule.execution_receipt["schema"] == "fluxio.execution_receipt.v1"
    assert capsule.execution_receipt["commands_run"][0]["exit_code"] == 0
    assert "metadata" not in capsule.execution_receipt
    assert "fullRuntimeTranscript" not in str(capsule.execution_receipt)
    assert "raw doc should not leak" not in str(capsule.plan_receipt)


def test_verifier_phase_input_rejects_wrong_receipt_schemas() -> None:
    plan = build_docs_first_plan_receipt(
        objective="Verify.",
        docs=[],
        mission_id="mission_5",
        host="Codex2",
        runtime="codex",
        workspace="workspace",
    )
    execution = ExecutionReceipt(
        receipt_id="receipt_exec_1",
        mission_id="mission_5",
        host="Codex2",
        runtime="codex",
        workspace="workspace",
        status="completed",
        summary="Done.",
    )

    with pytest.raises(ValueError):
        build_verifier_phase_input(
            original_goal="Verify.",
            plan_receipt={"schema": "fluxio.execution_receipt.v1"},
            execution_receipt=execution,
        )
    with pytest.raises(ValueError):
        build_verifier_phase_input(
            original_goal="Verify.",
            plan_receipt=plan,
            execution_receipt={"schema": "fluxio.plan_receipt.v1"},
        )


def test_skill_relevance_check_accepts_selected_skill_with_brief_context() -> None:
    plan = build_docs_first_plan_receipt(
        objective="Run verification for changed Python files.",
        docs=[],
        mission_id="mission_skill_relevance",
        host="Codex2",
        runtime="codex",
        workspace="workspace",
        selected_skills=["run_verification_suite"],
    )

    receipt = check_selected_skill_relevance(
        original_goal="Run verification for changed Python files.",
        plan_receipt=plan,
        skill_brief={
            "schema": "fluxio.skill_brief.v1",
            "selected_skills": [
                {
                    "skillId": "run_verification_suite",
                    "description": "Run lint, typecheck, tests, and build commands after code changes.",
                    "actionKinds": ["test", "build"],
                }
            ],
        },
    )

    assert receipt["schema"] == SKILL_RELEVANCE_CHECK_SCHEMA
    assert receipt["status"] == "passed"
    assert receipt["irrelevantSkillCount"] == 0


def test_skill_relevance_check_flags_irrelevant_selected_skill() -> None:
    plan = build_docs_first_plan_receipt(
        objective="Run backend verification.",
        docs=[],
        mission_id="mission_bad_skill",
        host="Codex2",
        runtime="codex",
        workspace="workspace",
        selected_skills=["frontend_image_direction"],
    )

    receipt = check_selected_skill_relevance(
        original_goal="Run backend verification.",
        plan_receipt=plan,
        skill_brief={
            "schema": "fluxio.skill_brief.v1",
            "selected_skills": [
                {
                    "skillId": "frontend_image_direction",
                    "description": "Choose visual image direction for hero media and landing page art.",
                }
            ],
        },
    )

    assert receipt["status"] == "review"
    assert receipt["irrelevantSkillCount"] == 1
    assert receipt["checks"][0]["skillId"] == "frontend_image_direction"


def test_skill_relevance_check_blocks_empty_selected_skills() -> None:
    plan = build_docs_first_plan_receipt(
        objective="Run backend verification.",
        docs=[],
        mission_id="mission_no_skills",
        host="Codex2",
        runtime="codex",
        workspace="workspace",
    )

    receipt = check_selected_skill_relevance(
        original_goal="Run backend verification.",
        plan_receipt=plan,
    )

    assert receipt["status"] == "blocked"
    assert receipt["selectedSkillCount"] == 0
