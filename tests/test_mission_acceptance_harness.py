from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from grant_agent.continuity_policy import MissionContinuityStore
from grant_agent.fluxio_harness import infer_task_route_profile
from grant_agent.mission_acceptance_harness import run_acceptance_harness
from grant_agent.security_runtime_policy import (
    SECURITY_CAPABILITY_IDS,
    audit_installed_security_runtime,
    audit_security_tool_coverage,
    build_purple_team_plan,
    evaluate_security_action,
)


def test_fast_acceptance_harness_completes_all_journeys_without_external_use(
    tmp_path: Path,
) -> None:
    result = run_acceptance_harness(tmp_path)

    assert result["ok"] is True
    assert result["summary"] == {"passed": 5, "total": 5, "failed": []}
    assert result["simulated"] is True
    assert result["networkUsed"] is False
    assert result["paidComputeUsed"] is False
    assert result["externalAccountsUsed"] is False
    assert Path(result["receiptPath"]).exists()
    assert result["durationMs"] < 5_000
    scheduler = next(
        item for item in result["journeys"] if item["id"] == "compiled-scheduler"
    )
    assert scheduler["checks"]["mutationBlockedWithoutApproval"] is True
    assert scheduler["checks"]["approvedPlanCompleted"] is True
    assert scheduler["checks"]["attemptReceiptsPreserved"] is True


def test_acceptance_harness_can_repeat_against_the_same_durable_root(
    tmp_path: Path,
) -> None:
    first = run_acceptance_harness(tmp_path)
    second = run_acceptance_harness(tmp_path)

    assert first["ok"] is True
    assert second["ok"] is True
    assert first["runId"] != second["runId"]
    assert first["receiptPath"] != second["receiptPath"]
    assert Path(first["receiptPath"]).exists()
    assert Path(second["receiptPath"]).exists()


def test_gpu_policy_enforces_session_cost_duration_and_idle_release(
    tmp_path: Path,
) -> None:
    store = MissionContinuityStore(tmp_path)
    store.create_or_update(
        "gpu-policy",
        patch={
            "gpuPolicy": {
                "maxConcurrentInstances": 1,
                "maxEstimatedHourlyCost": 5,
                "maxEstimatedSessionCost": 4,
                "maxDurationMinutes": 60,
                "idleReleaseMinutes": 10,
                "requireApprovalForPaidStart": True,
                "requireApprovalForDestructiveAction": True,
                "preferExistingCheckpoint": True,
            }
        },
    )

    expensive = store.evaluate_gpu_action(
        "gpu-policy",
        {
            "action": "start_instance",
            "estimatedHourlyCost": 3,
            "estimatedDurationMinutes": 120,
        },
        {"runningInstances": 0, "validCheckpoint": False},
    )
    overtime = store.evaluate_gpu_action(
        "gpu-policy",
        {"action": "continue_training"},
        {
            "runningInstances": 1,
            "validCheckpoint": True,
            "runningDurationMinutes": 60,
            "idleMinutes": 11,
        },
    )

    assert expensive["allowed"] is False
    assert expensive["estimatedSessionCost"] == 6
    assert any("session cost" in item for item in expensive["blockers"])
    assert overtime["allowed"] is False
    assert overtime["releaseRequired"] is True
    assert overtime["releaseReasons"] == ["duration_limit", "idle_limit"]
    assert overtime["nextAction"] == "Checkpoint current work and release the GPU instance."


def test_continuity_read_modify_write_is_safe_under_concurrent_tool_receipts(
    tmp_path: Path,
) -> None:
    store = MissionContinuityStore(tmp_path)
    store.create_or_update("parallel-mission", goal="Keep every concurrent receipt.")

    def record(index: int) -> None:
        store.record_tool_attempt(
            "parallel-mission",
            tool="mcp.fixture.read",
            idempotency_key=f"receipt-{index}",
            action={"kind": "read"},
            outcome="verified",
            evidence={"index": index},
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(record, range(24)))

    persisted = store.load("parallel-mission")
    assert persisted is not None
    assert len(persisted["toolAttempts"]) == 24
    assert len(persisted["completedIdempotencyKeys"]) == 24
    assert not list(
        (tmp_path / ".agent_control" / "neyvia" / "continuity").glob("*.lock")
    )


def test_corrupt_continuity_snapshot_recovers_previous_valid_revision(
    tmp_path: Path,
) -> None:
    store = MissionContinuityStore(tmp_path)
    first = store.create_or_update(
        "recover-corrupt",
        goal="Do not silently forget this mission.",
        patch={"status": "running", "currentStep": "first"},
    )
    store.create_or_update(
        "recover-corrupt",
        patch={"currentStep": "second"},
    )
    record_path = (
        tmp_path
        / ".agent_control"
        / "neyvia"
        / "continuity"
        / "recover-corrupt.json"
    )
    record_path.write_text("{corrupt", encoding="utf-8")

    restored = store.load("recover-corrupt")

    assert restored is not None
    assert restored["revision"] == first["revision"]
    assert restored["goal"] == "Do not silently forget this mission."
    assert restored["recovery"]["status"] == "restored_from_previous_snapshot"
    repaired = store.create_or_update(
        "recover-corrupt",
        patch={"currentStep": "reconciled"},
        event_kind="snapshot_reconciled",
    )
    assert repaired["currentStep"] == "reconciled"
    assert store.load("recover-corrupt")["schema"] == "neyvia.mission_continuity.v1"


def test_security_scope_requires_authorization_and_separates_red_blue_retest() -> None:
    scope = {
        "target": "fixture.local",
        "authorizedBy": "owner",
        "authorizationConfirmed": True,
        "environment": "lab",
        "mode": "active",
        "allowedTargets": ["fixture.local"],
        "allowedActionClasses": ["probe", "detection", "remediation", "retest"],
    }

    plan = build_purple_team_plan(scope)
    allowed = evaluate_security_action(
        scope,
        {"target": "fixture.local", "actionClass": "probe", "active": True},
    )
    outside = evaluate_security_action(
        scope,
        {"target": "other.local", "actionClass": "probe", "active": True},
    )
    unapproved = evaluate_security_action(
        {"target": "fixture.local", "environment": "lab", "mode": "active"},
        {"target": "fixture.local", "actionClass": "probe", "active": True},
    )
    production_without_receipt = evaluate_security_action(
        {**scope, "environment": "production"},
        {"target": "fixture.local", "actionClass": "probe", "active": True},
    )
    disguised_destructive = evaluate_security_action(
        {
            **scope,
            "mode": "passive",
            "allowedActionClasses": ["destructive"],
            "allowDestructiveActions": True,
            "approvalId": "approval-1",
        },
        {
            "target": "fixture.local",
            "actionClass": "destructive",
            "active": False,
        },
    )
    disguised_out_of_scope = evaluate_security_action(
        scope,
        {
            "target": "fixture.local",
            "actionClass": "credential_access",
            "active": False,
        },
    )

    assert plan["ready"] is True
    assert [phase["owner"] for phase in plan["phases"]] == [
        "auditor",
        "red",
        "blue",
        "defender",
        "auditor",
    ]
    assert allowed["allowed"] is True
    assert outside["allowed"] is False
    assert unapproved["allowed"] is False
    assert production_without_receipt["scopeAllowed"] is True
    assert production_without_receipt["approvalRequired"] is True
    assert production_without_receipt["allowed"] is False
    assert disguised_destructive["scopeAllowed"] is False
    assert "Active actions require an active security scope." in disguised_destructive["blockers"]
    assert disguised_out_of_scope["allowed"] is False
    assert disguised_out_of_scope["active"] is True


def test_security_scope_invalid_attempt_budget_falls_back_without_crashing() -> None:
    decision = evaluate_security_action(
        {
            "target": "fixture.local",
            "environment": "lab",
            "mode": "passive",
            "maxProbeAttempts": "many",
        },
        {"target": "fixture.local", "actionClass": "review"},
    )

    assert decision["allowed"] is True
    assert decision["maxProbeAttempts"] == 3


def test_security_tool_audit_names_missing_defensive_phase_honestly() -> None:
    coverage = audit_security_tool_coverage(
        [
            "security.threat-model",
            "security.ai-red-team",
            "security.remediate-and-retest",
        ]
    )

    assert coverage["ready"] is False
    assert coverage["missingPhases"] == ["blue_detection"]
    assert "blue_detection" in coverage["nextAction"]


def test_security_tool_audit_does_not_count_a_planned_tool_as_executable() -> None:
    coverage = audit_security_tool_coverage(
        [
            {
                "toolId": "tool.windows-defender",
                "executionReady": False,
                "state": "verified",
                "readinessDetail": "Runtime identity has not been revalidated.",
            }
        ]
    )

    assert "blue_detection" in coverage["missingPhases"]
    assert coverage["unavailableCandidates"][0]["id"] == "tool.windows-defender"


def test_installed_security_audit_requires_real_execution_or_provider_delegation(
    tmp_path: Path,
) -> None:
    class FakeSecurityService:
        def describe(self, capability_id):
            assert capability_id in SECURITY_CAPABILITY_IDS
            return {
                "capabilityId": capability_id,
                "available": True,
                "adapter": "neyvia.agent",
                "adapterDescriptor": {
                    "supportsExecution": False,
                    "reason": "Delegates to the durable scheduler.",
                },
            }

        def search_tool_suite(self, _payload):
            return {
                "results": [
                    {
                        "toolId": "tool.windows-defender",
                        "executionReady": True,
                        "state": "ready",
                    }
                ]
            }

    blocked = audit_installed_security_runtime(
        tmp_path,
        service=FakeSecurityService(),
        delegation_ready=False,
    )
    delegated = audit_installed_security_runtime(
        tmp_path,
        service=FakeSecurityService(),
        delegation_ready=True,
        delegation_detail="Connected provider lane ready.",
    )

    assert blocked["ready"] is False
    assert blocked["delegationReady"] is False
    assert set(blocked["coverage"]["missingPhases"]) == {
        "scope_and_threat_model",
        "bounded_red_probe",
        "remediation",
        "independent_retest",
    }
    assert delegated["ready"] is True
    assert delegated["delegationReady"] is True
    assert {
        item["state"]
        for item in delegated["coverage"]["unavailableCandidates"]
    } == set()


def test_runtime_routes_red_and_blue_team_work_as_distinct_mission_types() -> None:
    red = infer_task_route_profile(
        "Run an authorized red-team attack-surface assessment in the lab."
    )
    blue = infer_task_route_profile(
        "Perform blue-team detection engineering and incident response triage."
    )

    assert red["taskType"] == "security_red_team"
    assert red["routeIntent"] == "adversarial_verification_execution"
    assert blue["taskType"] == "security_blue_team"
    assert blue["routeIntent"] == "defensive_detection_execution"
