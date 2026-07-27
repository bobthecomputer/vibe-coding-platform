from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class _CaptureHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        body = b"<!doctype html><html><head><title>Worker proof</title></head><body><main>Warm browser proof</main></body></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


def _request(process: subprocess.Popen[str], payload: dict) -> dict:
    assert process.stdin is not None
    assert process.stdout is not None
    process.stdin.write(json.dumps(payload) + "\n")
    process.stdin.flush()
    response = process.stdout.readline()
    assert response, "native tool worker exited without a response"
    return json.loads(response)


def test_worker_reuses_chromium_with_fresh_contexts() -> None:
    if importlib.util.find_spec("playwright.sync_api") is None:
        return
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        server = ThreadingHTTPServer(("127.0.0.1", 0), _CaptureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join(
            item for item in (str(PROJECT_ROOT / "src"), env.get("PYTHONPATH", "")) if item
        )
        process = subprocess.Popen(
            [sys.executable, "-m", "grant_agent.native_tool_worker", "--root", str(root)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env=env,
        )
        try:
            url = f"http://127.0.0.1:{server.server_port}/preview"
            first = _request(
                process,
                {
                    "id": "first",
                    "tool": "preview.screenshot",
                    "arguments": {"url": url, "width": 800, "height": 600, "fullPage": False, "delayMs": 0},
                },
            )
            second = _request(
                process,
                {
                    "id": "second",
                    "tool": "preview.annotate",
                    "arguments": {
                        "url": url,
                        "rectangle": {"x": 10, "y": 10, "width": 25, "height": 20},
                        "comment": "Worker reuse proof",
                        "viewport": {"width": 800, "height": 600},
                        "delayMs": 0,
                    },
                },
            )
            stopped = _request(process, {"id": "stop", "command": "shutdown"})
            process.wait(timeout=10)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        assert first["protocol"] == "neyvia.native_tool_worker.v1"
        assert first["ok"] is True
        assert second["ok"] is True
        assert stopped["data"]["shutdown"] is True
        first_receipt = first["data"]
        second_receipt = second["data"]
        assert first_receipt["worker"]["requestIndex"] == 1
        assert second_receipt["worker"]["requestIndex"] == 2
        assert first_receipt["worker"]["pid"] == second_receipt["worker"]["pid"]
        assert first_receipt["result"]["browserRuntime"]["browserReused"] is False
        assert second_receipt["result"]["browserRuntime"]["browserReused"] is True
        assert second_receipt["worker"]["browserStarts"] == 1
        assert second_receipt["worker"]["contextsCreated"] == 2

