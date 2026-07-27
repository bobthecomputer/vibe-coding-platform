from __future__ import annotations

import contextlib
import http.server
import inspect
import io
import json
import os
import pathlib
import socket
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from unittest import mock
from datetime import datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from record_runtime_performance import (
    _fetch,
    _redact_error,
    _stop_process_tree,
    _validate_http_url,
    main as record_main,
    record,
)
from verify_performance_budget import evaluate


SERVER = """\
import http.server
import sys
import urllib.parse

PORT = int(sys.argv[1])

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        bodies = {
            "/health": (b'{"ok":true}', "application/json"),
            "/bootstrap": (b'{"runtime":"ready"}', "application/json"),
            "/": (b'<script src="/entry.js"></script><link rel="stylesheet" href="/entry.css">', "text/html"),
            "/entry.js": (b"console.log('ready')", "application/javascript"),
            "/entry.css": (b"body{color:white}", "text/css"),
        }
        body, content_type = bodies.get(path, (b"missing", "text/plain"))
        self.send_response(200 if path in bodies else 404)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, format, *args):
        pass

http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
"""

LAUNCHER = """\
import subprocess
import sys
import time

subprocess.Popen([sys.executable, sys.argv[1], sys.argv[2]])
time.sleep(3600)
"""


class RuntimePerformanceRecorderTests(unittest.TestCase):
    def _build(self, root: pathlib.Path) -> pathlib.Path:
        build = root / "dist"
        assets = build / "assets"
        assets.mkdir(parents=True)
        (assets / "entry.js").write_bytes(b"entry")
        (build / "index.html").write_text('<script src="/assets/entry.js"></script>', encoding="utf-8")
        return build

    def _config(self) -> dict:
        return {
            "schema": "neyvia.performance-budgets.v1",
            "maxEvidenceAgeHours": 24,
            "evidenceLimits": {
                "minStartupSamples": 2,
                "maxSamplesPerMetric": 12,
                "maxCaptureDurationSeconds": 30,
                "maxHttpRequestsPerSample": 5,
                "maxResponseBytes": 10000,
                "requestTimeoutSeconds": 2,
                "startupTimeoutSeconds": 5,
                "pollIntervalMs": 20,
            },
            "build": {
                "initialJavascriptBytes": 100,
                "initialCssBytes": 100,
                "lazyChunkMaxBytes": 100,
            },
            "runtime": {
                "bootstrapPayloadBytes": 100,
                "startupP95Ms": 5000,
                "memoryP95MiB": 1000,
                "cpuP95Percent": 1000,
                "networkInitialBytes": 1000,
                "batteryDrainPercentPerHour": 100,
            },
        }

    @staticmethod
    def _port() -> int:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            return int(sock.getsockname()[1])

    def test_records_real_bounded_http_and_process_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            server = root / "fixture_server.py"
            server.write_text(SERVER, encoding="utf-8")
            launcher = root / "launcher.py"
            launcher.write_text(LAUNCHER, encoding="utf-8")
            port = self._port()
            base = f"http://127.0.0.1:{port}"
            evidence = record(
                config=self._config(),
                build_dir=self._build(root),
                command=[sys.executable, str(launcher), str(server), str(port)],
                ready_url=f"{base}/health?token=never-store-this",
                app_url=f"{base}/",
                bootstrap_url=f"{base}/bootstrap?password=never-store-this",
                sample_count=2,
            )
            self.assertGreater(evidence["metrics"]["startupP95Ms"], 0)
            self.assertEqual(evidence["metrics"]["bootstrapPayloadBytes"], len(b'{"runtime":"ready"}'))
            self.assertEqual(
                evidence["metrics"]["networkInitialBytes"],
                len(b'<script src="/entry.js"></script><link rel="stylesheet" href="/entry.css">')
                + len(b"console.log('ready')")
                + len(b"body{color:white}"),
            )
            self.assertEqual(evidence["metricEvidence"]["batteryDrainPercentPerHour"]["status"], "unproven")
            self.assertIsNone(evidence["metrics"]["batteryDrainPercentPerHour"])
            self.assertEqual(evidence["metricEvidence"]["batteryDrainPercentPerHour"]["reasonCode"], "BATTERY_NOT_MEASURED")
            if os.name == "nt":
                self.assertEqual(
                    evidence["metricEvidence"]["memoryP95MiB"]["source"],
                    "windows-job-process-tree",
                )
                self.assertEqual(
                    evidence["metricEvidence"]["cpuP95Percent"]["source"],
                    "windows-job-process-tree",
                )
                self.assertGreater(evidence["metrics"]["memoryP95MiB"], 20)
            self.assertEqual(len(evidence["rawSamples"]["startupP95Ms"]), 2)
            self.assertIn("evidenceBinding", evidence)
            self.assertIn("budgetConfigFingerprint", evidence)
            encoded = json.dumps(evidence)
            self.assertNotIn(str(server), encoded)
            self.assertNotIn("never-store-this", encoded)
            self.assertNotIn(base, encoded)

            evidence_path = root / "runtime.json"
            evidence_path.write_text(json.dumps(evidence), encoding="utf-8")
            now = datetime.fromisoformat(evidence["capturedAt"].replace("Z", "+00:00"))
            report = evaluate(
                config=self._config(),
                build_dir=root / "dist",
                runtime_evidence_path=evidence_path,
                now=now,
            )
            self.assertEqual(report["status"], "unproven")
            self.assertEqual(report["summary"]["unproven"], 1)
            with socket.socket() as probe:
                self.assertNotEqual(probe.connect_ex(("127.0.0.1", port)), 0)

    def test_rejects_sample_count_outside_configured_bounds(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            with self.assertRaisesRegex(ValueError, "sample count"):
                record(
                    config=self._config(),
                    build_dir=self._build(root),
                    command=[sys.executable, "-c", "pass"],
                    ready_url="http://127.0.0.1:1/health",
                    app_url="http://127.0.0.1:1/",
                    bootstrap_url="http://127.0.0.1:1/bootstrap",
                    sample_count=13,
                )

    def test_rejects_capture_that_exceeds_duration_limit(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            config = self._config()
            config["evidenceLimits"]["maxCaptureDurationSeconds"] = 0.05
            config["evidenceLimits"]["startupTimeoutSeconds"] = 5
            with self.assertRaisesRegex(RuntimeError, "deadline|capture duration"):
                record(
                    config=config,
                    build_dir=self._build(root),
                    command=[sys.executable, "-c", "import time; time.sleep(1)"],
                    ready_url="http://127.0.0.1:1/health",
                    app_url="http://127.0.0.1:1/",
                    bootstrap_url="http://127.0.0.1:1/bootstrap",
                    sample_count=2,
                )

    def test_redacts_paths_urls_and_secret_assignments(self) -> None:
        redacted = _redact_error(
            r"C:\Users\paul\secret.txt C:/workspace/private.txt \\nas\share\private.txt "
            "/volume1/Saclay/private /mnt/data/private /workspace/repo /opt/app /srv/service "
            'https://user:pass@example.test/a?token=abc password=hunter2 '
            'secret="quoted value with spaces" Bearer abc.def'
        )
        self.assertNotIn("paul", redacted)
        self.assertNotIn("workspace/private", redacted)
        self.assertNotIn("nas", redacted)
        self.assertNotIn("Saclay", redacted)
        self.assertNotIn("/mnt/data", redacted)
        self.assertNotIn("/workspace/repo", redacted)
        self.assertNotIn("/opt/app", redacted)
        self.assertNotIn("/srv/service", redacted)
        self.assertNotIn("hunter2", redacted)
        self.assertNotIn("quoted value with spaces", redacted)
        self.assertNotIn("abc", redacted)
        self.assertNotIn("abc.def", redacted)
        self.assertNotIn("user:pass", redacted)

    def test_rejects_non_loopback_endpoints_by_default(self) -> None:
        with self.assertRaisesRegex(ValueError, "loopback"):
            _validate_http_url("http://169.254.169.254/latest/meta-data")

    def test_requires_all_endpoints_to_share_exact_loopback_origin(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            with self.assertRaisesRegex(ValueError, "exact same loopback origin"):
                record(
                    config=self._config(),
                    build_dir=self._build(root),
                    command=[sys.executable, "-c", "pass"],
                    ready_url="http://127.0.0.1:41001/health",
                    app_url="http://127.0.0.1:41002/",
                    bootstrap_url="http://127.0.0.1:41001/bootstrap",
                    sample_count=2,
                )

    def test_request_timeout_is_clamped_to_capture_deadline(self) -> None:
        class SlowHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(200)
                self.end_headers()
                for value in b"slow-drip-body":
                    try:
                        self.wfile.write(bytes([value]))
                        self.wfile.flush()
                    except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                        break
                    time.sleep(0.03)

            def log_message(self, format: str, *args: object) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), SlowHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        started = time.monotonic()
        try:
            with self.assertRaises(Exception):
                _fetch(
                    f"http://127.0.0.1:{server.server_port}/",
                    timeout=10,
                    max_bytes=100,
                    deadline=time.monotonic() + 0.05,
                    monotonic=time.monotonic,
                )
        finally:
            server.shutdown()
            server.server_close()
        self.assertLess(time.monotonic() - started, 0.8)

    def test_preflight_existing_listener_marks_startup_unproven_without_stopping_it(self) -> None:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), http.server.SimpleHTTPRequestHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as temp:
                root = pathlib.Path(temp)
                base = f"http://127.0.0.1:{server.server_port}"
                evidence = record(
                    config=self._config(),
                    build_dir=self._build(root),
                    command=[sys.executable, "-c", "import time; time.sleep(5)"],
                    ready_url=f"{base}/health",
                    app_url=f"{base}/",
                    bootstrap_url=f"{base}/bootstrap",
                    sample_count=2,
                )
                self.assertEqual(evidence["metricEvidence"]["startupP95Ms"]["status"], "unproven")
                self.assertEqual(
                    evidence["metricEvidence"]["startupP95Ms"]["reasonCode"],
                    "STARTUP_ENDPOINT_STATE_INVALID",
                )
                with socket.create_connection(("127.0.0.1", server.server_port), timeout=1):
                    pass
        finally:
            server.shutdown()
            server.server_close()

    def test_cross_origin_redirect_is_rejected(self) -> None:
        class RedirectHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.1:9/metadata")
                self.end_headers()

            def log_message(self, format: str, *args: object) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), RedirectHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with self.assertRaisesRegex(urllib.error.URLError, "cross-origin"):
                _fetch(
                    f"http://127.0.0.1:{server.server_port}/redirect",
                    timeout=1,
                    max_bytes=100,
                    deadline=time.monotonic() + 2,
                    monotonic=time.monotonic,
                )
        finally:
            server.shutdown()
            server.server_close()

    def test_windows_cleanup_has_no_pid_based_taskkill_fallback(self) -> None:
        source = inspect.getsource(_stop_process_tree)
        self.assertNotIn("taskkill", source.casefold())
        self.assertIn("process.kill()", source)

    @unittest.skipUnless(os.name == "nt", "Windows retained-handle cleanup contract")
    def test_windows_missing_job_handle_surfaces_cleanup_uncertainty(self) -> None:
        process = mock.Mock()
        process.wait.return_value = 0
        with self.assertRaisesRegex(RuntimeError, "could not be verified"):
            _stop_process_tree(
                process,
                deadline=time.monotonic() + 1,
                monotonic=time.monotonic,
                windows_job=None,
            )

    def test_cli_failure_uses_stable_code_without_local_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            missing = pathlib.Path(temp) / "private" / "missing-config.json"
            error = io.StringIO()
            with contextlib.redirect_stderr(error):
                result = record_main(
                    [
                        "--config",
                        str(missing),
                        "--ready-url",
                        "http://127.0.0.1:41001/health",
                        "--app-url",
                        "http://127.0.0.1:41001/",
                        "--bootstrap-url",
                        "http://127.0.0.1:41001/bootstrap",
                        "--",
                        sys.executable,
                        "-c",
                        "pass",
                    ]
                )
            self.assertEqual(result, 2)
            self.assertIn("RUNTIME_RECORDING_FAILED", error.getvalue())
            self.assertNotIn(str(missing), error.getvalue())


if __name__ == "__main__":
    unittest.main()
