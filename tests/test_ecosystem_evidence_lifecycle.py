from __future__ import annotations

import tempfile
from pathlib import Path

from grant_agent.ecosystem_fabric import NeyviaEcosystemFabric


def service_for(root: Path) -> NeyviaEcosystemFabric:
    return NeyviaEcosystemFabric(root, database_path=root / "ecosystem.sqlite3")


def test_experiment_snapshot_retains_observations_and_failed_verdicts() -> None:
    with tempfile.TemporaryDirectory() as directory:
        service = service_for(Path(directory))
        experiment = service.create_experiment(
            {
                "title": "Disposable device probe",
                "hypothesis": "The recorded signal is stable",
                "lifetime": {"kind": "session"},
            }
        )
        service.record_experiment_observation(
            {
                "experimentId": experiment["experimentId"],
                "observation": "Signal drifted after five minutes",
                "evidence": {"sample": 5},
            }
        )
        concluded = service.conclude_experiment(
            {
                "experimentId": experiment["experimentId"],
                "verdict": "failed: drift exceeded the baseline",
            }
        )
        snapshot = service.experiment_snapshot()
        assert concluded["state"] == "concluded"
        assert concluded["journal"][0]["evidence"] == {"sample": 5}
        assert snapshot["experiments"][0]["verdict"].startswith("failed:")


def test_act_plan_requires_named_target_and_recorded_authorization() -> None:
    with tempfile.TemporaryDirectory() as directory:
        service = service_for(Path(directory))
        unscoped = service.create_experiment(
            {"title": "Probe", "hypothesis": "It responds"}
        )
        try:
            service.plan_experiment_action(
                {
                    "experimentId": unscoped["experimentId"],
                    "tier": "act",
                    "target": "owned-device",
                }
            )
        except ValueError as error:
            assert "authorization context" in str(error)
        else:
            raise AssertionError("Act tier accepted an experiment without authorization")

        scoped = service.create_experiment(
            {
                "title": "Authorized probe",
                "hypothesis": "It responds",
                "authorizationContext": "Owned device in isolated lab",
            }
        )
        plan = service.plan_experiment_action(
            {
                "experimentId": scoped["experimentId"],
                "tier": "act",
                "target": "owned-device",
            }
        )
        assert plan["state"] == "approval-required"
        assert plan["executable"] is False


def test_benchmark_snapshot_excludes_non_comparable_results_from_claim() -> None:
    with tempfile.TemporaryDirectory() as directory:
        service = service_for(Path(directory))
        run = service.create_benchmark_run(
            {
                "subjects": [{"subjectId": "neyvia"}, {"subjectId": "codex"}],
                "taskContract": {"task": "Repair the same defect"},
                "budget": {"maxTurns": 10},
            }
        )
        service.record_benchmark_result(
            run["runId"],
            {"subjectId": "neyvia", "success": True, "comparableContext": True},
        )
        service.record_benchmark_result(
            run["runId"],
            {"subjectId": "codex", "success": True, "comparableContext": False},
        )
        snapshot = service.benchmark_snapshot()
        claim = snapshot["runs"][0]["claim"]
        assert claim["eligible"] is False
        assert claim["interpretation"] == "not-reported"
        assert claim["exclusions"] == [
            {"subjectId": "codex", "reason": "context-not-comparable"}
        ]
