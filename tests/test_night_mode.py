from grant_agent.night_mode import (
    NIGHT_PRODUCTION_PROFILE_SCHEMA,
    build_night_readiness_receipt,
    build_readiness_failure_message,
    classify_night_work,
    production_night_profile_payload,
    rank_night_queue,
    write_morning_digest,
)


def test_production_night_profile_allows_real_mission_work_with_receipts() -> None:
    profile = production_night_profile_payload()

    assert profile["schema"] == NIGHT_PRODUCTION_PROFILE_SCHEMA
    assert profile["profile_id"] == "production_night"
    assert profile["autopilot"] is True
    assert profile["mission_execution_allowed"] is True
    assert profile["default_runtime"] == "hermes"
    assert profile["controller_host_role"] == "nas"
    assert profile["accelerator_host_role"] == "pc_gateway"
    assert "headless_executor_work" in profile["allowed_work"]
    assert "headless_verifier_work" in profile["allowed_work"]
    assert "readiness_receipt" in profile["proof_requirements"]
    assert "verification_receipt" in profile["proof_requirements"]
    assert "browser_verification_without_pc_gateway" in profile["deferred_work"]


def test_night_work_classifier_defers_capacity_and_approval_sensitive_work() -> None:
    assert classify_night_work("headless_executor_work")["decision"] == "allow"
    assert classify_night_work("browser_verification", pc_gateway_online=False)["decision"] == "defer"
    assert classify_night_work("browser_verification", pc_gateway_online=True)["decision"] == "allow"
    assert classify_night_work("full_frontend_build", nas_pressure_high=True)["decision"] == "defer"
    assert classify_night_work("destructive_git_action")["decision"] == "defer"
    assert classify_night_work("unknown_thing")["decision"] == "hold"


def test_night_mode_doc_no_longer_describes_safe_maintenance_only() -> None:
    text = open("docs/NIGHT_MODE.md", encoding="utf-8").read()

    assert "production mission profile" in text
    assert "safe-maintenance-only" in text
    assert "Autopilot: `true`" in text
    assert "Headless executor work" in text


def test_night_readiness_receipt_passes_only_when_required_checks_pass(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-123456789")

    receipt = build_night_readiness_receipt(
        root=tmp_path,
        mission_id="night_1",
        host="Codex2",
        runtime="hermes",
        runtime_auth_available=True,
        runtime_available=True,
        selected_skills_available=True,
        nas_worker_alive=True,
        desktop_gateway_status="online",
        notification_channel="browser",
        model_key_names=["OPENAI_API_KEY", "MISSING_KEY"],
    )

    assert receipt.schema == "fluxio.night_readiness_receipt.v1"
    assert receipt.status == "passed"
    assert receipt.phase == "preflight"
    assert receipt.checks["nas_worker_alive"] is True
    assert receipt.checks["selected_runtime_exists"] is True
    assert receipt.checks["mission_queue_can_run"] is True
    assert receipt.masked_keys["OPENAI_API_KEY"] == "sk-...6789"
    assert receipt.masked_keys["MISSING_KEY"] == "missing"
    assert receipt.failures == []
    assert receipt.next_action == "Claim production night queue work."


def test_night_readiness_receipt_blocks_without_worker_runtime_or_auth(tmp_path) -> None:
    receipt = build_night_readiness_receipt(
        root=tmp_path,
        mission_id="night_blocked",
        host="Codex2",
        runtime="hermes",
        runtime_auth_available=False,
        runtime_available=False,
        nas_worker_alive=False,
        desktop_gateway_status="unknown",
    )

    assert receipt.status == "blocked"
    assert "nas_worker_alive" in receipt.failures
    assert "runtime_auth_available" in receipt.failures
    assert "selected_runtime_exists" in receipt.failures
    assert "Night run did not start because:" in receipt.summary
    assert receipt.notification_channel == "skipped"


def test_night_queue_policy_ranks_allowed_work_in_production_order() -> None:
    policy = rank_night_queue(
        [
            {"id": "digest", "kind": "morning_digest_generation"},
            {"id": "verify", "kind": "headless_verifier_work"},
            {"id": "repair", "kind": "small_repair_loops"},
            {"id": "execute", "kind": "headless_executor_work"},
            {"id": "reconcile", "kind": "blocked_mission_reconciliation"},
            {"id": "compact", "kind": "proof_compaction"},
        ]
    )

    assert policy["schema"] == "fluxio.night_queue_policy.v1"
    assert [item["id"] for item in policy["ranked"]] == [
        "reconcile",
        "repair",
        "execute",
        "verify",
        "compact",
        "digest",
    ]
    assert policy["deferred"] == []
    assert policy["held"] == []
    assert policy["nextAction"] == "Claim the first ranked night queue item."


def test_night_queue_policy_defers_capacity_sensitive_work_and_holds_unknowns() -> None:
    policy = rank_night_queue(
        [
            {"id": "browser", "kind": "browser_verification"},
            {"id": "build", "kind": "full_frontend_build"},
            {"id": "unknown", "kind": "custom_gpu_job"},
        ],
        pc_gateway_online=False,
        nas_pressure_high=True,
    )

    assert [item["id"] for item in policy["deferred"]] == ["browser", "build"]
    assert policy["held"][0]["id"] == "unknown"
    assert policy["ranked"] == []
    assert "deferred and held" in policy["nextAction"]


def test_readiness_failure_message_links_to_blocked_receipt(tmp_path) -> None:
    receipt = build_night_readiness_receipt(
        root=tmp_path,
        mission_id="night_blocked",
        host="Codex2",
        runtime="hermes",
        runtime_auth_available=False,
        runtime_available=False,
        nas_worker_alive=False,
    )

    message = build_readiness_failure_message(
        receipt,
        receipt_path=".agent_control/mission_runs/night_blocked/receipts/readiness.json",
    )

    assert message["schema"] == "fluxio.night_readiness_failure_message.v1"
    assert message["status"] == "action"
    assert message["title"] == "Night run did not start"
    assert "nas_worker_alive" in message["body"]
    assert message["receiptPath"].endswith("readiness.json")
    assert message["failureCount"] == len(receipt.failures)
    assert message["nextAction"].startswith("Open the readiness receipt")


def test_readiness_failure_message_skips_when_readiness_passes(tmp_path) -> None:
    receipt = build_night_readiness_receipt(
        root=tmp_path,
        mission_id="night_ready",
        host="Codex2",
        runtime="hermes",
        runtime_auth_available=True,
        runtime_available=True,
        nas_worker_alive=True,
    )

    message = build_readiness_failure_message(receipt, receipt_path="readiness.json")

    assert message["status"] == "skipped"
    assert message["reason"] == "readiness_passed"


def test_write_morning_digest_creates_json_and_markdown_receipts(tmp_path) -> None:
    digest = write_morning_digest(
        tmp_path,
        completed_items=["OP-020"],
        blocked_items=["NAS sync"],
        proof_commands=["pytest tests/test_night_mode.py -q"],
        changed_files=["src/grant_agent/night_mode.py"],
        nas_sync_status="blocked: auth unavailable",
        first_unchecked_item="OP-021",
        proof_gaps=["mission_3 browser proof waits for PC gateway"],
        risks=["NAS still needs sync"],
    )

    assert digest["schema"] == "fluxio.morning_digest.v1"
    assert digest["summary"] == "1 completed, 1 blocked, 1 proof gaps; next item: OP-021."
    assert digest["completedCount"] == 1
    assert digest["blockedCount"] == 1
    assert digest["proofGapCount"] == 1
    assert digest["proofGaps"] == ["mission_3 browser proof waits for PC gateway"]
    json_path = tmp_path / ".agent_control" / "overnight" / "morning_digest_latest.json"
    md_path = tmp_path / ".agent_control" / "overnight" / "morning_digest_latest.md"
    assert digest["jsonPath"] == str(json_path)
    assert digest["markdownPath"] == str(md_path)
    assert json_path.exists()
    assert md_path.exists()
    assert "OP-020" in md_path.read_text(encoding="utf-8")
    assert "blocked: auth unavailable" in md_path.read_text(encoding="utf-8")
    assert "mission_3 browser proof waits for PC gateway" in md_path.read_text(encoding="utf-8")
