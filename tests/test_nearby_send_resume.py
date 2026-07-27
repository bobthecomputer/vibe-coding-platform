from __future__ import annotations

import hashlib
import json
import os
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from grant_agent.nearby_send import (
    NEARBY_CHUNK_TRANSFER_SCHEMA,
    NearbySendService,
)


ROOT = Path(__file__).resolve().parents[1]


def _cancel_from_subprocess(workspace: Path) -> dict[str, object]:
    script = (
        "import json,sys;"
        "from grant_agent.sdk import cancel_nearby_active_transfer;"
        "print(json.dumps(cancel_nearby_active_transfer("
        "workspace_root=sys.argv[1])))"
    )
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(ROOT / "src")
    completed = subprocess.run(
        [sys.executable, "-c", script, str(workspace)],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
        env=environment,
    )
    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout)
    assert isinstance(result, dict)
    return result


def _config(
    workspace: Path,
    *,
    chunk_bytes: int = 4,
    max_parts: int = 8,
) -> Path:
    payload = json.loads(
        (ROOT / "config" / "neyvia_nearby_send.json").read_text(
            encoding="utf-8"
        )
    )
    payload["limits"]["chunkBytes"] = chunk_bytes
    payload["limits"]["maxParts"] = max_parts
    path = workspace / "nearby-config.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


class _ChunkReceiver(BaseHTTPRequestHandler):
    manifests: dict[str, list[dict[str, object]]] = {}
    manifest_migrated: dict[str, bool] = {}
    acknowledged: dict[str, list[dict[str, object]]] = {}
    accepted_offsets: list[int] = []
    attempted_offsets: list[int] = []
    attempted_parts: list[int] = []
    received_by_part: dict[int, int] = {}
    invalid_resume_offset = False
    invalid_resume_receipt = False
    invalid_upload_ack = False
    stream_uploads = False
    pause_stream_until_cancel = False
    upload_started = threading.Event()
    cancel_seen = threading.Event()
    cancel_calls = 0
    block_part: int | None = None
    blocked = threading.Event()
    release = threading.Event()
    abort_blocked = False

    def log_message(self, _format: str, *_args: object) -> None:
        return

    @classmethod
    def reset(cls) -> None:
        cls.manifests = {}
        cls.manifest_migrated = {}
        cls.acknowledged = {}
        cls.accepted_offsets = []
        cls.attempted_offsets = []
        cls.attempted_parts = []
        cls.received_by_part = {}
        cls.invalid_resume_offset = False
        cls.invalid_resume_receipt = False
        cls.invalid_upload_ack = False
        cls.stream_uploads = False
        cls.pause_stream_until_cancel = False
        cls.upload_started = threading.Event()
        cls.cancel_seen = threading.Event()
        cls.cancel_calls = 0
        cls.block_part = None
        cls.blocked = threading.Event()
        cls.release = threading.Event()
        cls.abort_blocked = False

    def _json_response(
        self,
        status: int,
        payload: dict[str, object],
    ) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        receiver = type(self)
        if parsed.path.endswith("/prepare-upload"):
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length))
            authorizations: dict[str, object] = {}
            for file_id, metadata in payload["files"].items():
                contract = metadata["chunkTransfer"]
                assert contract["schema"] == NEARBY_CHUNK_TRANSFER_SCHEMA
                chunks = contract["chunks"]
                receiver.manifests[file_id] = chunks
                receiver.manifest_migrated[file_id] = bool(
                    contract["manifestMigrated"]
                )
                receipts = receiver.acknowledged.setdefault(file_id, [])
                offset = sum(int(row["size"]) for row in receipts)
                response_receipts = receipts
                if receiver.invalid_resume_receipt and chunks:
                    offset = int(chunks[0]["size"])
                    response_receipts = [
                        {
                            **chunks[0],
                            "sha256": "00" * 32,
                        }
                    ]
                if receiver.invalid_resume_offset:
                    offset += 1
                authorizations[file_id] = {
                    "token": "private-token-" + file_id,
                    "chunkTransfer": {
                        "schema": NEARBY_CHUNK_TRANSFER_SCHEMA,
                        "offset": offset,
                        "acknowledgedChunks": [
                            {
                                **row,
                                "integrityVerified": True,
                            }
                            for row in response_receipts
                        ],
                    },
                }
            self._json_response(
                200,
                {
                    "sessionId": "private-resume-session",
                    "files": authorizations,
                },
            )
            return
        if parsed.path.endswith("/upload"):
            query = parse_qs(parsed.query)
            file_id = query["fileId"][0]
            part = int(query["part"][0])
            offset = int(query["offset"][0])
            receiver.attempted_offsets.append(offset)
            receiver.attempted_parts.append(part)
            length = int(self.headers.get("Content-Length") or 0)
            expected = receiver.manifests[file_id][part]
            assert offset == expected["offset"]
            assert query["chunkId"] == [expected["sha256"]]
            if receiver.stream_uploads:
                self.connection.setsockopt(
                    socket.SOL_SOCKET,
                    socket.SO_RCVBUF,
                    64 * 1024,
                )
                remaining = length
                received = 0
                digest = hashlib.sha256()
                while remaining:
                    piece = self.rfile.read(min(64 * 1024, remaining))
                    if not piece:
                        break
                    receiver.upload_started.set()
                    if (
                        receiver.pause_stream_until_cancel
                        and received == 0
                    ):
                        receiver.cancel_seen.wait(timeout=10)
                    received += len(piece)
                    remaining -= len(piece)
                    digest.update(piece)
                    time.sleep(0.002)
                receiver.received_by_part[part] = received
                if remaining:
                    return
                assert digest.hexdigest() == expected["sha256"]
            else:
                body = self.rfile.read(length)
                assert len(body) == expected["size"]
                assert hashlib.sha256(body).hexdigest() == expected["sha256"]
            if receiver.block_part == part:
                receiver.blocked.set()
                receiver.release.wait(timeout=10)
                if receiver.abort_blocked:
                    self.send_response(503)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
            receiver.acknowledged[file_id].append(expected)
            receiver.accepted_offsets.append(offset)
            digest = (
                "00" * 32
                if receiver.invalid_upload_ack
                else str(expected["sha256"])
            )
            self._json_response(
                200,
                {
                    "acknowledged": True,
                    "nextOffset": offset + int(expected["size"]),
                    "sha256": digest,
                    "integrityVerified": True,
                },
            )
            return
        if parsed.path.endswith("/cancel"):
            receiver.cancel_calls += 1
            receiver.cancel_seen.set()
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(404)
        self.end_headers()


@pytest.fixture
def chunk_receiver() -> tuple[str, type[_ChunkReceiver]]:
    _ChunkReceiver.reset()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _ChunkReceiver)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", _ChunkReceiver
    finally:
        _ChunkReceiver.release.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_chunk_plan_enforces_part_limit_before_network(
    tmp_path: Path,
) -> None:
    source = tmp_path / "too-many-parts.bin"
    source.write_bytes(b"123456789")
    service = NearbySendService(
        tmp_path,
        config_path=_config(tmp_path, chunk_bytes=4, max_parts=2),
    )

    with pytest.raises(ValueError, match="chunk part limit"):
        service.build_plan(
            [source],
            recipient_endpoint="http://127.0.0.1:9",
        )


def test_pre_upgrade_plan_is_verified_then_enriched_with_chunks(
    tmp_path: Path,
    chunk_receiver: tuple[str, type[_ChunkReceiver]],
) -> None:
    endpoint, receiver = chunk_receiver
    source = tmp_path / "legacy-plan.bin"
    source.write_bytes(b"legacy-plan")
    service = NearbySendService(
        tmp_path,
        config_path=_config(tmp_path),
    )
    plan = service.build_plan([source], recipient_endpoint=endpoint)
    plan["files"][0].pop("chunks")
    for field in ("chunkBytes", "partCount", "maxParts"):
        plan["summary"].pop(field)
    unsigned = dict(plan)
    unsigned.pop("planHash")
    plan["planHash"] = hashlib.sha256(
        json.dumps(
            unsigned,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()

    result = service.send(plan, approved=True)

    file_id = result["files"][0]["fileId"]
    assert result["ok"] is True, result
    assert result["files"][0]["chunkManifestMigrated"] is True
    assert result["summary"]["migratedChunkManifests"] == 1
    assert receiver.manifest_migrated[file_id] is True
    assert len(receiver.manifests[file_id]) == 3


def test_mid_chunk_cross_process_cancel_stops_streaming(
    tmp_path: Path,
    chunk_receiver: tuple[str, type[_ChunkReceiver]],
) -> None:
    endpoint, receiver = chunk_receiver
    receiver.stream_uploads = True
    receiver.pause_stream_until_cancel = True
    chunk_bytes = 16 * 1024 * 1024
    source = tmp_path / "cancel-stream.bin"
    source.write_bytes(b"x" * (chunk_bytes * 2))
    service = NearbySendService(
        tmp_path,
        config_path=_config(
            tmp_path,
            chunk_bytes=chunk_bytes,
            max_parts=2,
        ),
    )
    plan = service.build_plan([source], recipient_endpoint=endpoint)
    outcome: dict[str, object] = {}
    sender = threading.Thread(
        target=lambda: outcome.update(service.send(plan, approved=True))
    )
    sender.start()
    assert receiver.upload_started.wait(timeout=10)

    cancel = _cancel_from_subprocess(tmp_path)
    sender.join(timeout=15)

    assert not sender.is_alive()
    assert cancel["accepted"] is True
    assert cancel["remoteCancelAcknowledged"] is True
    assert outcome["status"] == "cancelled"
    assert outcome["cancellation"]["remoteAcknowledged"] is True
    assert receiver.cancel_seen.is_set()
    assert receiver.cancel_calls >= 1
    assert receiver.attempted_parts == [0]
    assert 0 < receiver.received_by_part[0] < chunk_bytes
    assert outcome["summary"]["uploadedParts"] == 0
    assert outcome["summary"]["remoteHashVerified"] == 0


@pytest.mark.parametrize(
    (
        "invalid_resume",
        "invalid_resume_receipt",
        "invalid_ack",
        "error_code",
    ),
    [
        (True, False, False, "invalid_resume_offset"),
        (False, True, False, "invalid_resume_receipts"),
        (False, False, True, "invalid_chunk_acknowledgement"),
    ],
)
def test_invalid_resume_or_integrity_ack_is_never_claimed(
    tmp_path: Path,
    chunk_receiver: tuple[str, type[_ChunkReceiver]],
    invalid_resume: bool,
    invalid_resume_receipt: bool,
    invalid_ack: bool,
    error_code: str,
) -> None:
    endpoint, receiver = chunk_receiver
    receiver.invalid_resume_offset = invalid_resume
    receiver.invalid_resume_receipt = invalid_resume_receipt
    receiver.invalid_upload_ack = invalid_ack
    source = tmp_path / "integrity.bin"
    source.write_bytes(b"abcdefgh")
    service = NearbySendService(
        tmp_path,
        config_path=_config(tmp_path),
    )
    plan = service.build_plan([source], recipient_endpoint=endpoint)

    result = service.send(plan, approved=True)

    assert result["ok"] is False
    assert result["status"] == "failed"
    assert result["error"]["code"] == error_code
    assert result["summary"]["remoteHashVerified"] == 0
    assert result["files"][0]["remoteHashVerified"] is False
    serialized = json.dumps(result)
    assert endpoint not in serialized
    assert "private-token" not in serialized
    assert "private-resume-session" not in serialized


def test_killed_sender_persists_receipt_and_retry_resumes(
    tmp_path: Path,
    chunk_receiver: tuple[str, type[_ChunkReceiver]],
) -> None:
    endpoint, receiver = chunk_receiver
    receiver.block_part = 1
    source = tmp_path / "resume.bin"
    source.write_bytes(b"abcdefghijkl")
    config_path = _config(tmp_path)
    service = NearbySendService(tmp_path, config_path=config_path)
    plan = service.build_plan([source], recipient_endpoint=endpoint)
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    script = (
        "import json,sys;"
        "from grant_agent.nearby_send import NearbySendService;"
        "plan=json.load(open(sys.argv[3],encoding='utf-8'));"
        "NearbySendService(sys.argv[1],config_path=sys.argv[2]).send("
        "plan,approved=True)"
    )
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(ROOT / "src")
    sender = subprocess.Popen(
        [
            sys.executable,
            "-c",
            script,
            str(tmp_path),
            str(config_path),
            str(plan_path),
        ],
        env=environment,
    )
    try:
        assert receiver.blocked.wait(timeout=10)
        sender.terminate()
        sender.wait(timeout=10)
        receiver.abort_blocked = True
        receiver.release.set()

        recovered = service.get_active_transfer()

        assert recovered["active"] is False
        assert recovered["recovery"] == "stale_transfer_recovered"
        assert recovered["progress"]["status"] == "interrupted"
        progress_file = recovered["progress"]["files"][0]
        assert progress_file["acknowledgedOffset"] == 4
        assert progress_file["acknowledgedParts"] == 1
        assert progress_file["chunkReceipts"][0]["integrityVerified"] is True

        receiver.block_part = None
        result = NearbySendService(
            tmp_path,
            config_path=config_path,
        ).send(plan, approved=True)
    finally:
        if sender.poll() is None:
            sender.kill()
            sender.wait(timeout=5)
        receiver.release.set()

    assert result["ok"] is True, result
    assert result["summary"]["partCount"] == 3
    assert result["summary"]["acknowledgedParts"] == 3
    assert result["summary"]["resumedParts"] == 1
    assert result["summary"]["uploadedParts"] == 2
    assert result["summary"]["remoteHashVerified"] == 1
    assert result["files"][0]["resumeOffset"] == 4
    assert result["files"][0]["acknowledgedOffset"] == 12
    assert result["files"][0]["remoteHashVerified"] is True
    assert [row["source"] for row in result["files"][0]["chunkReceipts"]] == [
        "resume",
        "upload",
        "upload",
    ]
    assert receiver.accepted_offsets == [0, 4, 8]
    serialized = json.dumps(result)
    assert endpoint not in serialized
    assert "private-token" not in serialized
    assert "private-resume-session" not in serialized
    assert result["physicalDeviceVerified"] is False
    assert result["multiRecipientVerified"] is False
