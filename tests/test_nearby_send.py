from __future__ import annotations

import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from grant_agent.capability_service import CapabilityService
from grant_agent.nearby_send import NearbySendService


ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "config" / "capability_packs.json"


class _LocalSendReceiver(BaseHTTPRequestHandler):
    files: dict[str, dict[str, object]] = {}
    uploads: dict[str, bytes] = {}

    def log_message(self, _format: str, *_args: object) -> None:
        return

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path.endswith("/prepare-upload"):
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length))
            type(self).files = payload["files"]
            response = {
                "sessionId": "ephemeral-session",
                "files": {
                    file_id: "ephemeral-token-" + file_id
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
            assert query["sessionId"] == ["ephemeral-session"]
            assert query["token"] == ["ephemeral-token-" + file_id]
            length = int(self.headers.get("Content-Length") or 0)
            type(self).uploads[file_id] = self.rfile.read(length)
            self.send_response(204)
            self.end_headers()
            return
        if parsed.path.endswith("/cancel"):
            self.send_response(204)
            self.end_headers()
            return
        self.send_response(404)
        self.end_headers()


@pytest.fixture
def receiver() -> tuple[str, type[_LocalSendReceiver]]:
    _LocalSendReceiver.files = {}
    _LocalSendReceiver.uploads = {}
    server = ThreadingHTTPServer(("127.0.0.1", 0), _LocalSendReceiver)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", _LocalSendReceiver
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_nearby_send_plan_is_workspace_scoped_hash_bound_and_approval_gated(
    tmp_path: Path,
    receiver: tuple[str, type[_LocalSendReceiver]],
) -> None:
    endpoint, handler = receiver
    first = tmp_path / "first.txt"
    second = tmp_path / "second.bin"
    first.write_text("nearby text proof", encoding="utf-8")
    second.write_bytes(bytes(range(256)) * 8)
    service = NearbySendService(tmp_path)

    plan = service.build_plan(
        [first, second],
        recipient_endpoint=endpoint,
    )
    blocked = service.send(plan, approved=False)
    result = service.send(plan, approved=True)

    assert plan["summary"]["fileCount"] == 2
    assert blocked["status"] == "approval_required"
    assert result["ok"] is True, result
    assert result["summary"]["transportAccepted"] == 2
    assert result["summary"]["remoteHashVerified"] == 0
    assert result["tokensRetained"] is False
    assert not Path(result["receiptPath"]).is_absolute()
    assert (tmp_path / result["receiptPath"]).is_file()
    assert "ephemeral-token" not in json.dumps(result)
    for file_id, metadata in handler.files.items():
        received = handler.uploads[file_id]
        assert hashlib.sha256(received).hexdigest() == metadata["sha256"]


def test_nearby_send_rejects_source_changes_after_preview(
    tmp_path: Path,
    receiver: tuple[str, type[_LocalSendReceiver]],
) -> None:
    endpoint, _handler = receiver
    source = tmp_path / "changing.txt"
    source.write_text("before", encoding="utf-8")
    service = NearbySendService(tmp_path)
    plan = service.build_plan([source], recipient_endpoint=endpoint)
    source.write_text("after", encoding="utf-8")

    with pytest.raises(ValueError, match="changed after transfer preview"):
        service.send(plan, approved=True)


def test_nearby_tool_operation_is_typed_and_external_send_requires_approval(
    tmp_path: Path,
    receiver: tuple[str, type[_LocalSendReceiver]],
) -> None:
    endpoint, handler = receiver
    source = tmp_path / "typed.txt"
    source.write_text("typed nearby operation", encoding="utf-8")
    service = CapabilityService(tmp_path, catalog_path=CATALOG)

    planned = service.execute_tool_operation(
        {
            "toolId": "tool.neyvia-nearby-send",
            "operationId": "nearby.plan-send",
            "arguments": {
                "paths": [str(source)],
                "recipientEndpoint": endpoint,
            },
        }
    )
    blocked = service.execute_tool_operation(
        {
            "toolId": "tool.neyvia-nearby-send",
            "operationId": "nearby.send",
            "arguments": {
                "plan": planned["result"],
                "approved": True,
            },
        }
    )
    sent = service.execute_tool_operation(
        {
            "toolId": "tool.neyvia-nearby-send",
            "operationId": "nearby.send",
            "approvedPermissions": [
                "network.write",
                "external.side_effect",
            ],
            "arguments": {
                "plan": planned["result"],
                "approved": True,
            },
        }
    )

    assert planned["ok"] is True, planned
    assert planned["outputValidation"]["valid"] is True
    assert blocked["status"] == "approval_required"
    assert sent["ok"] is True, sent
    assert sent["outputValidation"]["valid"] is True
    assert len(handler.uploads) == 1
    assert sent["artifactReceipt"]["artifacts"]


def test_nearby_send_rejects_unpinned_https_and_non_loopback_plain_http(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.txt"
    source.write_text("proof", encoding="utf-8")
    service = NearbySendService(tmp_path)

    with pytest.raises(ValueError, match="fingerprint"):
        service.build_plan(
            [source],
            recipient_endpoint="https://100.64.0.2:53317",
        )
    with pytest.raises(ValueError, match="loopback"):
        service.build_plan(
            [source],
            recipient_endpoint="http://192.168.1.2:53317",
        )


def test_nearby_send_rejects_files_outside_workspace(
    tmp_path: Path,
    receiver: tuple[str, type[_LocalSendReceiver]],
) -> None:
    endpoint, _handler = receiver
    outside = tmp_path.parent / "outside-nearby-proof.txt"
    outside.write_text("outside", encoding="utf-8")
    service = NearbySendService(tmp_path)
    try:
        with pytest.raises(PermissionError, match="active-workspace"):
            service.build_plan([outside], recipient_endpoint=endpoint)
    finally:
        outside.unlink(missing_ok=True)


def test_discovered_device_contract_preserves_certificate_fingerprint() -> None:
    row = NearbySendService._discovered_device(
        {
            "alias": "Phone",
            "version": "2.1",
            "deviceModel": "Android",
            "deviceType": "mobile",
            "fingerprint": "ab" * 32,
            "port": 53317,
            "protocol": "https",
            "download": True,
            "announce": False,
        },
        "192.168.1.50",
    )

    assert row is not None
    assert row["endpoint"] == "https://192.168.1.50:53317"
    assert row["certificateFingerprint"] == "ab" * 32
