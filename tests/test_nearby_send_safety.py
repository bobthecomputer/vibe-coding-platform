from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from grant_agent.nearby_send import (
    NEARBY_TRANSFER_RECEIPT_SCHEMA,
    NEARBY_TRANSFER_STATE_SCHEMA,
    NearbySendService,
)
from grant_agent.sdk import (
    cancel_nearby_active_transfer,
    get_nearby_active_transfer,
    get_nearby_transfer_history,
    plan_nearby_send,
    send_nearby_files,
)

ROOT = Path(__file__).resolve().parents[1]


def _cancel_from_subprocess(workspace_root: Path) -> dict[str, object]:
    script = (
        "import json,sys;"
        "from grant_agent.sdk import cancel_nearby_active_transfer;"
        "print(json.dumps(cancel_nearby_active_transfer("
        "workspace_root=sys.argv[1])))"
    )
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(ROOT / "src")
    completed = subprocess.run(
        [sys.executable, "-c", script, str(workspace_root)],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
        env=environment,
    )
    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert isinstance(payload, dict)
    return payload


class _ControlledReceiver(BaseHTTPRequestHandler):
    upload_started = threading.Event()
    cancel_seen = threading.Event()
    uploads: dict[str, int] = {}
    cancel_calls = 0
    cancel_status = 204
    upload_status = 204
    slow_upload = False

    def log_message(self, _format: str, *_args: object) -> None:
        return

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path.endswith("/prepare-upload"):
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length))
            response = {
                "sessionId": "private-session-id",
                "files": {
                    file_id: "private-token-" + file_id
                    for file_id in payload["files"]
                },
            }
            body = json.dumps(response).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path.endswith("/upload"):
            query = parse_qs(parsed.query)
            file_id = query["fileId"][0]
            remaining = int(self.headers.get("Content-Length") or 0)
            received = 0
            type(self).upload_started.set()
            while remaining > 0:
                chunk = self.rfile.read(min(64 * 1024, remaining))
                if not chunk:
                    break
                received += len(chunk)
                remaining -= len(chunk)
                if type(self).slow_upload:
                    time.sleep(0.004)
            type(self).uploads[file_id] = received
            self.send_response(type(self).upload_status)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if parsed.path.endswith("/cancel"):
            type(self).cancel_calls += 1
            type(self).cancel_seen.set()
            self.send_response(type(self).cancel_status)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(404)
        self.end_headers()


@pytest.fixture
def controlled_receiver() -> tuple[str, type[_ControlledReceiver]]:
    _ControlledReceiver.upload_started = threading.Event()
    _ControlledReceiver.cancel_seen = threading.Event()
    _ControlledReceiver.uploads = {}
    _ControlledReceiver.cancel_calls = 0
    _ControlledReceiver.cancel_status = 204
    _ControlledReceiver.upload_status = 204
    _ControlledReceiver.slow_upload = False
    server = ThreadingHTTPServer(("127.0.0.1", 0), _ControlledReceiver)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", _ControlledReceiver
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_in_flight_cancel_is_shared_across_sdk_instances_and_truthful(
    tmp_path: Path,
    controlled_receiver: tuple[str, type[_ControlledReceiver]],
) -> None:
    endpoint, receiver = controlled_receiver
    receiver.slow_upload = True
    source = tmp_path / "large.bin"
    source.write_bytes(b"x" * (24 * 1024 * 1024))
    plan = plan_nearby_send(
        [source],
        recipient_endpoint=endpoint,
        workspace_root=tmp_path,
    )
    outcome: dict[str, object] = {}

    def run_send() -> None:
        outcome.update(
            send_nearby_files(
                plan,
                approved=True,
                workspace_root=tmp_path,
            )
        )

    sender = threading.Thread(target=run_send)
    sender.start()
    assert receiver.upload_started.wait(timeout=5)

    cancel = _cancel_from_subprocess(tmp_path)
    sender.join(timeout=10)

    assert not sender.is_alive()
    assert cancel["accepted"] is True
    assert cancel["cancelled"] is False
    assert cancel["finalState"] == "pending"
    assert cancel["remoteCancelAttempted"] is True
    assert cancel["remoteCancelAcknowledged"] is True
    assert outcome["status"] == "cancelled"
    assert outcome["cancelled"] is True
    assert outcome["ok"] is False
    assert outcome["cancellation"]["remoteAcknowledged"] is True
    assert receiver.cancel_calls >= 1
    assert sum(receiver.uploads.values()) < source.stat().st_size
    serialized = json.dumps(outcome)
    assert str(tmp_path.resolve()) not in serialized
    assert endpoint not in serialized
    assert "private-session-id" not in serialized


def test_remote_upload_failure_returns_failed_receipt_and_cancel_ack(
    tmp_path: Path,
    controlled_receiver: tuple[str, type[_ControlledReceiver]],
) -> None:
    endpoint, receiver = controlled_receiver
    receiver.upload_status = 500
    source = tmp_path / "failure.bin"
    source.write_bytes(b"remote failure")
    service = NearbySendService(tmp_path)
    plan = service.build_plan([source], recipient_endpoint=endpoint)

    result = service.send(plan, approved=True)

    assert result["ok"] is False
    assert result["status"] == "failed"
    assert result["error"] == {
        "code": "recipient_upload_rejected",
        "remoteHttpStatus": 500,
    }
    assert result["cancellation"]["remoteAttempted"] is True
    assert result["cancellation"]["remoteAcknowledged"] is True
    assert receiver.cancel_calls == 1
    assert (tmp_path / result["receiptPath"]).is_file()
    serialized = json.dumps(result)
    assert str(tmp_path.resolve()) not in serialized
    assert endpoint not in serialized
    assert "private-session-id" not in serialized


def test_cancel_rejection_never_claims_remote_acknowledgement(
    tmp_path: Path,
    controlled_receiver: tuple[str, type[_ControlledReceiver]],
) -> None:
    endpoint, receiver = controlled_receiver
    receiver.slow_upload = True
    receiver.cancel_status = 500
    source = tmp_path / "cancel-rejected.bin"
    source.write_bytes(b"y" * (24 * 1024 * 1024))
    plan = plan_nearby_send(
        [source],
        recipient_endpoint=endpoint,
        workspace_root=tmp_path,
    )
    outcome: dict[str, object] = {}

    sender = threading.Thread(
        target=lambda: outcome.update(
            send_nearby_files(
                plan,
                approved=True,
                workspace_root=tmp_path,
            )
        )
    )
    sender.start()
    assert receiver.upload_started.wait(timeout=5)
    cancel = cancel_nearby_active_transfer(workspace_root=tmp_path)
    sender.join(timeout=10)

    assert not sender.is_alive()
    assert cancel["accepted"] is True
    assert cancel["cancelled"] is False
    assert cancel["remoteCancelAttempted"] is True
    assert cancel["remoteCancelAcknowledged"] is False
    assert cancel["remoteCancelHttpStatus"] == 500
    assert outcome["status"] == "cancelled"
    assert outcome["cancellation"]["remoteAcknowledged"] is False
    assert outcome["cancellation"]["errorCode"] == (
        "recipient_cancel_rejected"
    )


def test_restart_recovers_dead_owner_and_corrupt_state_does_not_block(
    tmp_path: Path,
) -> None:
    service = NearbySendService(tmp_path)
    service.nearby_root.mkdir(parents=True)
    stale = {
        "schema": NEARBY_TRANSFER_STATE_SCHEMA,
        "transferId": "stale-transfer",
        "status": "uploading",
        "active": True,
        "ownerPid": 2_000_000_000,
        "recipient": {
            "endpoint": "https://private.example.invalid",
            "certificateFingerprint": "ab" * 32,
        },
        "sessionId": "private-session-id",
        "files": [],
        "summary": {},
    }
    service.active_state_path.write_text(json.dumps(stale), encoding="utf-8")
    service.transfer_claim_path.write_text(
        json.dumps(
            {
                "transferId": "stale-transfer",
                "ownerPid": 2_000_000_000,
            }
        ),
        encoding="utf-8",
    )

    recovered = NearbySendService(tmp_path).get_active_transfer()

    assert recovered["active"] is False
    assert recovered["recovery"] == "stale_transfer_recovered"
    assert recovered["progress"]["status"] == "interrupted"
    assert "private.example.invalid" not in json.dumps(recovered)
    assert "private-session-id" not in json.dumps(recovered)
    assert not service.transfer_claim_path.exists()

    service.active_state_path.write_text("{not-json", encoding="utf-8")
    corrupt = NearbySendService(tmp_path).get_active_transfer()
    assert corrupt["active"] is False
    assert corrupt["progress"] is None
    assert corrupt["recovery"] == "corrupt_state_discarded"


def test_progress_and_history_are_bounded_and_redacted(
    tmp_path: Path,
) -> None:
    service = NearbySendService(tmp_path)
    service.receipt_root.mkdir(parents=True)
    absolute_source = str((tmp_path / "secret.txt").resolve())
    for index in range(105):
        receipt = {
            "schema": NEARBY_TRANSFER_RECEIPT_SCHEMA,
            "receiptId": f"nearby_receipt_{index:03d}",
            "transferId": f"transfer-{index}",
            "planId": f"plan-{index}",
            "ok": True,
            "cancelled": False,
            "status": "completed",
            "protocol": "localsend-v2.1",
            "recipient": {
                "endpoint": "https://private.example.invalid",
                "certificateFingerprint": "cd" * 32,
            },
            "sessionId": "private-session-id",
            "files": [
                {
                    "fileId": f"file-{file_index}",
                    "fileName": f"file-{file_index}.txt",
                    "path": absolute_source,
                    "sourceRef": (
                        "safe/file.txt"
                        if file_index == 0
                        else "../unsafe/file.txt"
                    ),
                    "size": 1,
                    "sha256": "ef" * 32,
                    "transportAccepted": True,
                    "remoteHashVerified": False,
                }
                for file_index in range(105)
            ],
            "summary": {
                "fileCount": 105,
                "totalBytes": 105,
                "transportAccepted": 105,
                "remoteHashVerified": 0,
            },
            "cancellation": {},
            "tokensRetained": False,
            "completedAt": "2026-07-24T00:00:00Z",
        }
        (service.receipt_root / f"nearby_receipt_{index:03d}.json").write_text(
            json.dumps(receipt),
            encoding="utf-8",
        )

    history = get_nearby_transfer_history(
        workspace_root=tmp_path,
        limit=999,
    )
    serialized = json.dumps(history)

    assert history["summary"]["effectiveLimit"] == 100
    assert len(history["transfers"]) == 100
    assert len(history["transfers"][0]["files"]) == 100
    assert (
        history["transfers"][0]["summary"]["filesTruncated"] == 5
    )
    assert history["transfers"][0]["files"][0]["sourceRef"] == "safe/file.txt"
    assert history["transfers"][0]["files"][1]["sourceRef"] == ""
    assert absolute_source not in serialized
    assert "private.example.invalid" not in serialized
    assert "private-session-id" not in serialized
    assert "certificateFingerprint" not in serialized

    state = {
        "schema": NEARBY_TRANSFER_STATE_SCHEMA,
        "transferId": "active-transfer",
        "planId": "active-plan",
        "status": "uploading",
        "active": True,
        "ownerPid": os.getpid(),
        "startedAt": "2026-07-24T00:00:00Z",
        "updatedAt": "2026-07-24T00:00:00Z",
        "recipient": {
            "endpoint": "https://private.example.invalid",
            "certificateFingerprint": "cd" * 32,
        },
        "sessionId": "private-session-id",
        "files": [
            {
                "fileId": f"active-{index}",
                "fileName": f"active-{index}.txt",
                "sourceRef": "safe/active.txt",
                "size": 1,
                "state": "queued",
                "bytesSent": 0,
            }
            for index in range(105)
        ],
        "summary": {
            "fileCount": 105,
            "totalBytes": 105,
            "completedFiles": 0,
            "failedFiles": 0,
            "bytesSent": 0,
        },
        "cancellation": {},
    }
    service.active_state_path.write_text(json.dumps(state), encoding="utf-8")

    progress = get_nearby_active_transfer(workspace_root=tmp_path)
    progress_serialized = json.dumps(progress)
    assert progress["active"] is True
    assert len(progress["progress"]["files"]) == 100
    assert progress["progress"]["summary"]["filesTruncated"] == 5
    assert "private.example.invalid" not in progress_serialized
    assert "private-session-id" not in progress_serialized
    assert "certificateFingerprint" not in progress_serialized


def test_history_rejects_non_integer_limit_and_skips_corrupt_receipts(
    tmp_path: Path,
) -> None:
    service = NearbySendService(tmp_path)
    service.receipt_root.mkdir(parents=True)
    (service.receipt_root / "nearby_receipt_corrupt.json").write_text(
        "{broken",
        encoding="utf-8",
    )

    history = service.list_transfer_history(limit=10)

    assert history["transfers"] == []
    assert history["summary"]["skippedInvalidReceipts"] == 1
    with pytest.raises(ValueError, match="integer"):
        service.list_transfer_history(limit="many")  # type: ignore[arg-type]
