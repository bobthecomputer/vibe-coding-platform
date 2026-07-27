from __future__ import annotations

from pathlib import Path

import pytest

from grant_agent.ecosystem_fabric import NeyviaEcosystemFabric


def test_communication_fabric_keeps_credentials_out_of_configuration(
    tmp_path: Path,
) -> None:
    fabric = NeyviaEcosystemFabric(tmp_path)
    account = fabric.register_communication_account(
        {
            "accountId": "account_personal",
            "label": "Personal mail",
            "addressHint": "p***@example.com",
            "route": "imap-smtp",
            "state": "connected",
            "credentialRef": "secret-broker://mail/personal",
            "permissions": ["read", "draft", "send"],
            "configuration": {"host": "mail.example.com", "port": 993},
        }
    )

    assert account["state"] == "connected"
    assert account["perActionApprovals"] == ["send"]
    assert fabric.communication_snapshot()["accounts"][0]["credentialRef"].startswith(
        "secret-broker://"
    )
    with pytest.raises(ValueError, match="secret broker"):
        fabric.register_communication_account(
            {
                "route": "imap-smtp",
                "state": "connected",
                "credentialRef": "secret-broker://mail/rejected",
                "configuration": {"password": "must-not-be-stored-here"},
            }
        )


def test_presentation_handoff_is_visible_and_share_capsules_block_secrets(
    tmp_path: Path,
) -> None:
    fabric = NeyviaEcosystemFabric(tmp_path)
    prompt = fabric.compile_presentation_prompt(
        {
            "profile": "research",
            "prompt": "Compare the two approaches.",
            "context": {"project": "Neyvia", "scope": "public notes"},
        }
    )
    capture = fabric.capture_presentation_content(
        {
            "userInitiated": True,
            "source": "https://chatgpt.com/c/example",
            "content": {"text": "User-selected response"},
            "projectId": "project_neyvia",
        }
    )
    scan = fabric.scan_share_capsule(
        {"content": {"result": "credential sk-exampleSecret123456789"}}
    )

    assert prompt["requiresExplicitInsert"] is True
    assert prompt["original"] != prompt["compiled"]
    assert capture["lineage"]["userInitiated"] is True
    assert scan["blocked"] is True
    with pytest.raises(RuntimeError, match="unresolved secret"):
        fabric.build_share_capsule(
            {"content": {"result": "credential sk-exampleSecret123456789"}}
        )
    safe = fabric.build_share_capsule(
        {"content": {"result": "Public release summary"}}
    )
    assert safe["transportState"] == "prepared-not-sent"
    assert Path(safe["recordPath"]).is_file()


def test_experiment_act_tier_and_benchmark_claims_enforce_fairness(
    tmp_path: Path,
) -> None:
    fabric = NeyviaEcosystemFabric(tmp_path)
    experiment = fabric.create_experiment(
        {
            "title": "USB latency probe",
            "hypothesis": "The buffered path reduces jitter.",
            "authorizationContext": "Owned lab device on isolated bench",
            "lifetime": {"kind": "disposable", "expiresAfter": "2h"},
        }
    )
    action = fabric.plan_experiment_action(
        {
            "experimentId": experiment["experimentId"],
            "tier": "act",
            "target": "usb-device-owned-01",
        }
    )
    benchmark = fabric.create_benchmark_run(
        {
            "taskContract": {"objective": "Produce the same parser"},
            "budget": {"tokens": 5000, "minutes": 10},
            "subjects": [{"subjectId": "codex"}, {"subjectId": "claude"}],
        }
    )
    fabric.record_benchmark_result(
        benchmark["runId"],
        {
            "subjectId": "codex",
            "taskSuccess": True,
            "comparableContext": True,
        },
    )
    result = fabric.record_benchmark_result(
        benchmark["runId"],
        {
            "subjectId": "claude",
            "taskSuccess": True,
            "budgetExceeded": True,
            "comparableContext": True,
        },
    )

    assert action["state"] == "approval-required"
    assert action["executable"] is False
    assert result["claim"]["eligible"] is False
    assert result["claim"]["exclusions"][0]["reason"] == "budget-exceeded"
