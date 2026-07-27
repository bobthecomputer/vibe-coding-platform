import json
from datetime import datetime, timedelta, timezone

import pytest

from grant_agent.runtime_wrapper import (
    RUNTIME_WRAPPER_SCHEMA,
    RUNTIME_WRAPPER_PHASE_EVENT_SCHEMA,
    RUNTIME_WRAPPER_REPLAY_SCHEMA,
    RUNTIME_WRAPPER_STATE_SCHEMA,
    build_runtime_wrapper_execution_receipt,
    build_runtime_wrapper_phase_event,
    SUPPORTED_RUNTIME_WRAPPERS,
    build_runtime_wrapper_state,
    build_runtime_wrapper_spec,
    runtime_wrapper_payload,
    replay_runtime_wrapper,
)


def test_runtime_wrapper_spec_supports_declared_external_runtimes(tmp_path) -> None:
    for runtime_id in SUPPORTED_RUNTIME_WRAPPERS:
        spec = build_runtime_wrapper_spec(
            runtime_id=runtime_id,
            command=[runtime_id, "--version"],
            cwd=tmp_path,
            environment={"SECRET_TOKEN": "not serialized", "PATH": "x"},
            stdout_tail_path="stdout.tail",
            stderr_tail_path="stderr.tail",
            event_stream_path="events.jsonl",
        )
        payload = runtime_wrapper_payload(spec)

        assert payload["schema"] == RUNTIME_WRAPPER_SCHEMA
        assert payload["runtime_id"] == runtime_id
        assert payload["command"] == [runtime_id, "--version"]
        assert payload["cwd"] == str(tmp_path)
        assert payload["environment_keys"] == ["PATH", "SECRET_TOKEN"]
        assert "not serialized" not in str(payload)
        assert payload["timeout_seconds"] == 3600


def test_runtime_wrapper_rejects_unknown_runtime_or_empty_command(tmp_path) -> None:
    with pytest.raises(ValueError):
        build_runtime_wrapper_spec(runtime_id="unknown", command=["unknown"], cwd=tmp_path)
    with pytest.raises(ValueError):
        build_runtime_wrapper_spec(runtime_id="codex", command=[], cwd=tmp_path)


def test_runtime_wrapper_state_tracks_process_and_bounded_tails(tmp_path) -> None:
    stdout = tmp_path / "stdout.tail"
    stderr = tmp_path / "stderr.tail"
    stdout.write_text("a" * 5000 + "done", encoding="utf-8")
    stderr.write_text("warning\n", encoding="utf-8")
    spec = build_runtime_wrapper_spec(
        runtime_id="codex",
        command=["codex", "exec"],
        cwd=tmp_path,
        stdout_tail_path=str(stdout),
        stderr_tail_path=str(stderr),
        timeout_seconds=120,
    )
    heartbeat_at = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()

    state = build_runtime_wrapper_state(
        spec,
        env_status={"OPENAI_API_KEY": "present_masked"},
        process_tree=[{"pid": 123, "ppid": 1, "status": "running"}],
        heartbeat_at=heartbeat_at,
        tail_bytes=16,
    )

    assert state.schema == RUNTIME_WRAPPER_STATE_SCHEMA
    assert state.runtime_id == "codex"
    assert state.cwd == str(tmp_path)
    assert state.env_status == {"OPENAI_API_KEY": "present_masked"}
    assert state.process_tree == [{"pid": 123, "ppid": 1, "status": "running"}]
    assert state.ttl_seconds == 120
    assert state.heartbeat_age_seconds is not None
    assert 0 <= state.heartbeat_age_seconds <= 30
    assert state.stdout_tail == "a" * 12 + "done"
    assert state.stderr_tail.replace("\r\n", "\n") == "warning\n"


def test_runtime_wrapper_emits_phase_event_and_execution_receipt(tmp_path) -> None:
    stdout = tmp_path / "stdout.tail"
    stderr = tmp_path / "stderr.tail"
    events = tmp_path / "events.jsonl"
    stdout.write_text("runtime completed\n", encoding="utf-8")
    stderr.write_text("", encoding="utf-8")
    spec = build_runtime_wrapper_spec(
        runtime_id="hermes",
        command=["hermes", "chat", "-q", "demo"],
        cwd=tmp_path,
        stdout_tail_path=str(stdout),
        stderr_tail_path=str(stderr),
        event_stream_path=str(events),
    )
    state = build_runtime_wrapper_state(spec, env_status={"OPENAI_API_KEY": "present_masked"})

    event = build_runtime_wrapper_phase_event(
        spec,
        mission_id="mission_2",
        mission_run_id="run_2",
        phase="executor",
        status="completed",
        message="Runtime phase completed.",
    )
    receipt = build_runtime_wrapper_execution_receipt(
        spec,
        state,
        receipt_id="receipt_exec_runtime",
        mission_id="mission_2",
        mission_run_id="run_2",
        host="Codex2",
        workspace=str(tmp_path),
        status="completed",
        summary="Runtime wrapper completed execution phase.",
        changed_files=["artifact.md"],
    )

    assert event["schema"] == RUNTIME_WRAPPER_PHASE_EVENT_SCHEMA
    assert event["phase"] == "executor"
    assert event["eventStreamPath"] == str(events)
    assert receipt.schema == "fluxio.execution_receipt.v1"
    assert receipt.phase == "executor"
    assert receipt.runtime == "hermes"
    assert receipt.changed_files == ["artifact.md"]
    assert receipt.commands_run[0]["command"] == "hermes chat -q demo"
    assert [item.replace("\r\n", "\n") for item in receipt.stdout_summaries] == ["runtime completed\n"]
    assert receipt.outputs["envStatus"] == {"OPENAI_API_KEY": "present_masked"}


def test_runtime_wrapper_replay_loads_events_and_receipts_without_fake_rows(tmp_path) -> None:
    event_stream = tmp_path / "events.jsonl"
    receipt_path = tmp_path / "execution_receipt.json"
    event_stream.write_text(
        "\n".join(
            [
                json.dumps({"schema": "fluxio.runtime_wrapper_phase_event.v1", "status": "running"}),
                "{bad json}",
                json.dumps({"schema": "fluxio.runtime_wrapper_phase_event.v1", "status": "completed"}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    receipt_path.write_text(
        json.dumps({"schema": "fluxio.execution_receipt.v1", "status": "completed"}),
        encoding="utf-8",
    )

    replay = replay_runtime_wrapper(
        event_stream_path=event_stream,
        receipt_paths=[receipt_path, tmp_path / "missing.json"],
        limit=10,
    )

    assert replay["schema"] == RUNTIME_WRAPPER_REPLAY_SCHEMA
    assert replay["eventCount"] == 2
    assert replay["receiptCount"] == 1
    assert replay["latestStatus"] == "completed"
    assert all(isinstance(item, dict) for item in replay["events"])
