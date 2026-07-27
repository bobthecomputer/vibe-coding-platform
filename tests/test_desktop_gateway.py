from datetime import datetime, timedelta, timezone

from grant_agent.cluster import ClusterRegistry
from grant_agent.desktop_gateway import (
    DESKTOP_GATEWAY_HEARTBEAT_SCHEMA,
    DESKTOP_GATEWAY_EVENT_SCHEMA,
    DESKTOP_GATEWAY_ROUTE_SCHEMA,
    DESKTOP_GATEWAY_RECONCILE_SCHEMA,
    load_gateway_events,
    load_desktop_gateway_heartbeats,
    reconcile_disappeared_gateway_jobs,
    record_desktop_gateway_heartbeat,
    record_gateway_event,
    route_gateway_job,
)


def test_desktop_gateway_heartbeat_updates_cluster_and_receipt_log(tmp_path) -> None:
    receipt = record_desktop_gateway_heartbeat(
        tmp_path,
        host_id="CodexPC",
        label="Codex PC",
        tailscale_ip="100.88.38.20",
        local_workspace="C:/Users/paul/projects/vibe-coding-platform",
        nas_workspace="/volume1/Saclay/projects/vibe-coding-platform",
    )

    registry = ClusterRegistry(tmp_path)
    host = registry.get_host("CodexPC")
    heartbeats = load_desktop_gateway_heartbeats(tmp_path)

    assert receipt["schema"] == DESKTOP_GATEWAY_HEARTBEAT_SCHEMA
    assert receipt["status"] == "online"
    assert "browser.verify" in receipt["capabilities"]
    assert "frontend.build" in receipt["capabilities"]
    assert host["hostType"] == "pc_gateway"
    assert host["role"] == "accelerator"
    assert host["online"] is True
    assert "pc.gateway" in host["capabilities"]
    assert host["workspaceMappings"] == {
        "/volume1/Saclay/projects/vibe-coding-platform": "C:/Users/paul/projects/vibe-coding-platform"
    }
    assert heartbeats[-1]["hostId"] == "CodexPC"


def test_desktop_gateway_heartbeat_loader_skips_corrupt_rows(tmp_path) -> None:
    record_desktop_gateway_heartbeat(tmp_path, host_id="CodexPC")
    path = tmp_path / ".agent_control" / "desktop_gateway" / "heartbeats.jsonl"
    path.write_text(path.read_text(encoding="utf-8") + "{bad json}\n", encoding="utf-8")

    rows = load_desktop_gateway_heartbeats(tmp_path, limit=5)

    assert len(rows) == 1
    assert rows[0]["hostId"] == "CodexPC"


def test_gateway_jobs_route_to_online_pc_gateway_with_required_capabilities(tmp_path) -> None:
    record_desktop_gateway_heartbeat(tmp_path, host_id="CodexPC")

    decision = route_gateway_job(
        tmp_path,
        job_kind="verification.browser",
        required_capabilities=["browser.verify"],
    )

    assert decision["schema"] == DESKTOP_GATEWAY_ROUTE_SCHEMA
    assert decision["decision"] == "pc_gateway"
    assert decision["assignedHost"] == "CodexPC"


def test_non_gateway_jobs_stay_on_controller_and_missing_gateway_queues_gap(tmp_path) -> None:
    controller = route_gateway_job(
        tmp_path,
        job_kind="proof.compaction",
        required_capabilities=["artifact.write"],
    )
    queued = route_gateway_job(
        tmp_path,
        job_kind="verification.browser",
        required_capabilities=["browser.verify"],
    )

    assert controller["decision"] == "controller"
    assert queued["decision"] == "queued_proof_gap"
    assert queued["assignedHost"] == ""


def test_disappeared_gateway_job_becomes_queued_proof_gap_not_failed(tmp_path) -> None:
    record_desktop_gateway_heartbeat(tmp_path, host_id="CodexPC")
    registry = ClusterRegistry(tmp_path)
    job = registry.upsert_job(
        job_id="job_browser",
        mission_id="mission_2",
        workspace_id="workspace",
        job_kind="verification.browser",
        preferred_host="CodexPC",
        required_capabilities=["browser.verify"],
    )
    old = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    with registry._connect() as db:
        db.execute(
            "UPDATE jobs SET status = 'running', assigned_host = ? WHERE job_id = ?",
            ("CodexPC", job["jobId"]),
        )
        db.execute(
            "UPDATE hosts SET last_heartbeat_at = ? WHERE host_id = ?",
            (old, "CodexPC"),
        )

    result = reconcile_disappeared_gateway_jobs(tmp_path)
    updated = registry.get_job("job_browser")
    events = registry.list_events(job_id="job_browser", limit=10)

    assert result["schema"] == DESKTOP_GATEWAY_RECONCILE_SCHEMA
    assert result["convertedCount"] == 1
    assert updated["status"] == "queued"
    assert "proof gap" in updated["statusDetail"].lower()
    assert updated["status"] != "failed"
    assert any(event["kind"] == "gateway.proof_gap_queued" for event in events)


def test_gateway_events_stream_to_jsonl_and_cluster_events(tmp_path) -> None:
    registry = ClusterRegistry(tmp_path)
    registry.upsert_job(
        job_id="job_browser",
        mission_id="mission_2",
        workspace_id="workspace",
        job_kind="verification.browser",
        required_capabilities=["browser.verify"],
    )

    event = record_gateway_event(
        tmp_path,
        host_id="CodexPC",
        job_id="job_browser",
        event_kind="browser_screenshot",
        message="Captured browser proof.",
        payload={"artifactPath": "proof/browser.png"},
    )
    record_gateway_event(
        tmp_path,
        host_id="CodexPC",
        job_id="other_job",
        event_kind="other",
    )

    rows = load_gateway_events(tmp_path, job_id="job_browser")
    cluster_events = registry.list_events(job_id="job_browser", limit=10)

    assert event["schema"] == DESKTOP_GATEWAY_EVENT_SCHEMA
    assert rows == [event]
    assert any(item["kind"] == "gateway.browser_screenshot" for item in cluster_events)
    assert any(item["payload"].get("artifactPath") == "proof/browser.png" for item in cluster_events)
    record_gateway_event,
