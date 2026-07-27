from __future__ import annotations

import importlib.util
import json
import tempfile
import threading
import unittest
from argparse import Namespace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = ROOT / "scripts" / "verify_authenticated_live_control.py"


def load_verifier():
    spec = importlib.util.spec_from_file_location("verify_authenticated_live_control_test_module", SCRIPT_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not load authenticated live-control verifier.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def live_summary() -> dict:
    return {
        "schema": "fluxio.control_room.summary.v1",
        "summaryMode": "full",
        "counts": {"missions": 1},
        "missions": [
            {
                "mission_id": "mission_live",
                "title": "Repair runtime lane",
                "status": "queued",
                "liveProgress": {
                    "displayAsCompletion": False,
                    "progressKind": "queued_progress",
                },
                "queueBlockerDiagnosis": {
                    "schema": "fluxio.queue_blocker_diagnosis.v1",
                    "status": "waiting_for_capacity",
                },
                "providerCapabilities": {"status": "ready"},
                "proofSummary": "Runtime receipt attached",
            }
        ],
        "notifications": [
            {
                "id": "mission:mission_live:queued",
                "status": "queued",
                "agentMessageSource": "runtime_transcript:session_1",
            }
        ],
        "projectProgressHistory": {
            "projects": [
                {
                    "syncAuthority": {
                        "baselineStatus": "aligned",
                        "baselineComparison": {"status": "aligned"},
                    }
                }
            ],
            "schedulingQueue": [],
        },
    }


def build_args(report_path: Path, *, with_browser: bool = False) -> Namespace:
    return Namespace(
        url="https://fluxio.example.test/control",
        username="operator",
        password="correct-horse-battery-staple",
        password_file=str(report_path.with_name("unused-password.txt")),
        report_path=str(report_path),
        screenshot_path="",
        timeout=2.0,
        with_browser=with_browser,
        browser_channel="",
        browser_path="",
        headed=False,
        declare_dom_checks=False,
        allow_incomplete=False,
    )


class AuthenticatedLiveControlVerifierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.verifier = load_verifier()

    def test_api_only_dom_claims_are_explicitly_skipped_and_never_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            args = build_args(Path(tmp) / "report.json")
            summary = live_summary()
            with (
                mock.patch.object(self.verifier, "_load_login", return_value=(args.username, args.password)),
                mock.patch.object(self.verifier, "_json_request", return_value=(200, {"ok": True})),
                mock.patch.object(
                    self.verifier,
                    "_backend_command",
                    side_effect=[
                        (200, {"data": summary}),
                        (200, {"data": {"schema": "fluxio.control_room.snapshot.v1"}}),
                    ],
                ),
            ):
                report = self.verifier.build_report(args)

        dom_checks = [item for item in report["checks"] if item["checkId"] in self.verifier.DOM_CHECK_IDS]
        self.assertEqual(len(dom_checks), len(self.verifier.DOM_CHECK_IDS))
        self.assertTrue(all(item["status"] == "skipped" for item in dom_checks))
        self.assertTrue(all(item["measured"] is False for item in dom_checks))
        self.assertTrue(all(item["passed"] is None for item in dom_checks))
        self.assertFalse(report["summary"]["browserProofRequested"])
        self.assertFalse(report["summary"]["browserProofComplete"])
        self.assertFalse(report["complete"])

    def test_requested_browser_results_replace_api_only_skips(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            args = build_args(Path(tmp) / "report.json", with_browser=True)
            summary = live_summary()
            measured_dom = [
                self.verifier._check(check_id, True, "measured in test browser")
                for check_id in self.verifier.DOM_CHECK_IDS
            ]
            with (
                mock.patch.object(self.verifier, "_load_login", return_value=(args.username, args.password)),
                mock.patch.object(self.verifier, "_json_request", return_value=(200, {"ok": True})),
                mock.patch.object(
                    self.verifier,
                    "_backend_command",
                    side_effect=[
                        (200, {"data": summary}),
                        (200, {"data": {"schema": "fluxio.control_room.snapshot.v1"}}),
                    ],
                ),
                mock.patch.object(self.verifier, "_run_browser_checks", return_value=(measured_dom, {"screenshotPath": "proof.png"})),
            ):
                report = self.verifier.build_report(args)

        browser_checks = [item for item in report["checks"] if item["checkId"] in self.verifier.DOM_CHECK_IDS]
        self.assertEqual(len(browser_checks), len(self.verifier.DOM_CHECK_IDS))
        self.assertTrue(all(item["status"] == "passed" for item in browser_checks))
        self.assertTrue(report["summary"]["browserProofRequested"])
        self.assertTrue(report["summary"]["browserProofComplete"])

    def test_real_playwright_dom_measurements_prove_hermes_and_minimax_truth(self) -> None:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:  # pragma: no cover - environment gate
            self.skipTest(str(exc))

        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                page = browser.new_page()
                page.set_content(
                    """
                    <main>
                      <section aria-label="Provider capability truth">
                        <div data-provider-admission-truth="true">
                          <span>Admission vs quota</span>
                          <strong>Auth decides whether the runtime can launch; quota is separate evidence.</strong>
                        </div>
                        <div data-task-fit-route-decision="true">
                          <article>Executor</article>
                          <article>minimax / MiniMax-M3</article>
                          <article>MiniMax · Authenticated</article>
                        </div>
                      </section>
                      <section
                        data-live-hermes-m3-runtime-proof="true"
                        data-live-hermes-m3-verified="true"
                      >
                        <span>Hermes/M3 runtime proof</span>
                        <strong>Backend route is proven</strong>
                        <p>Last live reply came from the authenticated backend receipt.</p>
                      </section>
                    </main>
                    """
                )
                provider_checks = self.verifier._measure_provider_admission(page, secrets=())
                hermes_checks = self.verifier._measure_hermes_runtime_proof(page, secrets=())
                browser.close()
        except Exception as exc:  # pragma: no cover - browser install gate
            self.skipTest(f"Playwright Chromium unavailable: {exc}")

        by_id = {item["checkId"]: item for item in [*provider_checks, *hermes_checks]}
        self.assertTrue(by_id["provider-admission-truth-visible"]["passed"])
        self.assertTrue(by_id["minimax-provider-admission-lane-measured"]["passed"])
        self.assertEqual(by_id["minimax-provider-admission-lane-measured"]["admissionState"], "admitted")
        self.assertTrue(by_id["live-builder-hermes-runtime-proof-visible"]["passed"])
        self.assertTrue(by_id["hermes-runtime-proof-verified"]["passed"])

    def test_pending_hermes_and_unclassified_minimax_do_not_become_proof(self) -> None:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:  # pragma: no cover - environment gate
            self.skipTest(str(exc))

        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                page = browser.new_page()
                page.set_content(
                    """
                    <section>
                      <div data-provider-admission-truth="true">Admission vs quota</div>
                      <p>MiniMax is used only when the executor lane is authenticated.</p>
                    </section>
                    <section data-live-hermes-m3-runtime-proof="true" data-live-hermes-m3-verified="false">
                      <span>Hermes/M3 runtime proof</span><strong>Backend route proof is pending</strong>
                    </section>
                    """
                )
                provider_checks = self.verifier._measure_provider_admission(page, secrets=())
                hermes_checks = self.verifier._measure_hermes_runtime_proof(page, secrets=())
                browser.close()
        except Exception as exc:  # pragma: no cover - browser install gate
            self.skipTest(f"Playwright Chromium unavailable: {exc}")

        by_id = {item["checkId"]: item for item in [*provider_checks, *hermes_checks]}
        self.assertFalse(by_id["minimax-provider-admission-lane-measured"]["passed"])
        self.assertEqual(by_id["minimax-provider-admission-lane-measured"]["admissionState"], "not-rendered")
        self.assertFalse(by_id["hermes-runtime-proof-verified"]["passed"])

    def test_secret_redaction_covers_explicit_and_labeled_credentials(self) -> None:
        secret = "super-secret-password"
        text = self.verifier._redact_text(
            f"request failed password={secret} Authorization: Bearer bearer-value api_key=key-value",
            (secret,),
        )
        self.assertNotIn(secret, text)
        self.assertNotIn("bearer-value", text)
        self.assertNotIn("key-value", text)
        self.assertIn("[REDACTED]", text)

    def test_builder_url_forces_live_builder_and_removes_fixture_flags(self) -> None:
        result = self.verifier._builder_url(
            "https://fluxio.example.test/control?preview-control=1&fixture=live_review&missionId=mission_1"
        )
        self.assertIn("mode=builder", result)
        self.assertIn("surface=builder", result)
        self.assertIn("missionId=mission_1", result)
        self.assertNotIn("preview-control", result)
        self.assertNotIn("fixture=", result)

    def test_with_browser_flow_authenticates_and_measures_real_page_dom(self) -> None:
        html = b"""<!doctype html>
        <html><head><style>
          body { min-height: 1200px; color: #eee; background: linear-gradient(135deg,#07111f,#22304d 40%,#101827); font-family: sans-serif; }
          section, article, div { margin: 8px; padding: 8px; border: 1px solid rgba(255,255,255,.18); }
        </style></head><body>
          <div class="toast-host"></div>
          <div class="fluxos-live-data-banner">Live data / control-room summary</div>
          <div data-notification-stack-compact="true">Notifications collapsed</div>
          <section data-live-builder-timeline="true">
            <div data-builder-timeline-gantt-semantics="true">Plan / Execute / Verify</div>
            <button data-builder-timeline-action="continue" onclick="openAgent()">Continue</button>
            <button data-builder-timeline-action="modify" onclick="openDraft('Modify mission')">Modify</button>
            <button data-builder-timeline-action="launch" onclick="openLauncher()">Launch</button>
            <button data-builder-timeline-action="verify" onclick="openProof()">Verify</button>
            <button data-builder-timeline-action="summarize" onclick="openDraft('Summarize mission')">Summarize</button>
            <button data-builder-timeline-action="agent" onclick="openAgent()">Agent</button>
          </section>
          <section data-live-beginner-guide="true">Beginner mission guide</section>
          <section data-live-advancement-digest="true">Advancement digest</section>
          <section data-live-operations-brief="true">Live operations brief</section>
          <section data-live-guided-next-steps="true">Guided next steps</section>
          <section data-live-tutorial-path="true">Operator tutorial path</section>
          <section data-live-hermes-m3-runtime-proof="true" data-live-hermes-m3-verified="true">
            <span>Hermes/M3 runtime proof</span><strong>Backend route is proven</strong>
          </section>
          <section aria-label="Provider capability truth">
            <div data-provider-admission-truth="true">Admission vs quota: authentication and quota are separate.</div>
            <div data-task-fit-route-decision="true">
              <article data-mission-route-role="executor">Executor / minimax / MiniMax-M3 / Authenticated</article>
            </div>
            <div class="fluxos-gap-radar-grid"><article>MiniMax / Authenticated / API key</article></div>
          </section>
          <section data-live-builder-command-band="true">Live command band</section>
          <section data-live-builder-command-rail="true">Live command rail</section>
          <section data-deployment-durability-summary="true">Deployment durability</section>
          <section data-goal-completion-audit="true">Goal completion audit</section>
          <section data-builder-focus-disclosure="true">Compact focus disclosure</section>
          <section data-live-builder-queue="missing">No queued projects</section>
          <div id="dynamic"></div>
          <script>
            function openAgent() { document.getElementById('dynamic').innerHTML = '<main data-agent-focus-contract="agent-live-dialogue-first">Agent thread</main>'; }
            function openProof() { document.getElementById('dynamic').innerHTML = '<section data-runtime-proof-actions="true">Proof drawer</section>'; }
            function openDraft(value) { document.getElementById('dynamic').innerHTML = '<textarea data-agent-composer-draft="true">'+value+'</textarea>'; }
            function openLauncher() {
              document.getElementById('dynamic').innerHTML = `
                <div data-mission-command-launcher="true">
                  <section data-mission-starter-templates="true">
                    <article data-mission-template-id="deep-research" data-mission-template-provider="minimax">
                      <button data-mission-template-action="configure" onclick="applyDefaults()">Configure</button>
                    </article>
                  </section>
                  <textarea data-mission-launch-objective="primary"></textarea>
                  <div data-task-fit-route-decision="true"><article data-mission-route-role="executor">minimax / MiniMax-M3</article></div>
                </div>`;
            }
            function applyDefaults() { document.querySelector('[data-mission-launch-objective="primary"]').value = 'Run measured deep research'; }
          </script>
        </body></html>"""

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, _format, *_args):
                return

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                self.rfile.read(length)
                payload = b'{"ok":true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Set-Cookie", "fluxio_test_session=ready; Path=/; HttpOnly; SameSite=Lax")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def do_GET(self):
                if "fluxio_test_session=ready" not in str(self.headers.get("Cookie") or ""):
                    self.send_response(401)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                report_path = Path(tmp) / "report.json"
                args = build_args(report_path, with_browser=True)
                args.url = f"http://127.0.0.1:{server.server_port}/control"
                args.timeout = 3.0
                checks, artifacts = self.verifier._run_browser_checks(
                    args,
                    username=args.username,
                    password=args.password,
                    summary={
                        "schema": "fluxio.control_room.summary.v1",
                        "counts": {"missions": 0},
                        "missions": [],
                        "notifications": [],
                        "projectProgressHistory": {"projects": [], "schedulingQueue": []},
                    },
                )
                screenshot_exists = Path(artifacts["screenshotPath"]).is_file()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        by_id = {item["checkId"]: item for item in checks}
        self.assertTrue(by_id["browser-account-login"]["passed"])
        self.assertTrue(by_id["provider-admission-truth-visible"]["passed"])
        self.assertTrue(by_id["minimax-provider-admission-lane-measured"]["passed"])
        self.assertTrue(by_id["hermes-runtime-proof-verified"]["passed"])
        self.assertTrue(by_id["live-builder-launch-opens-mission-launcher"]["passed"])
        self.assertTrue(by_id["mission-launch-template-applies-route-defaults"]["passed"])
        self.assertTrue(by_id["screenshot-nonblank"]["passed"])
        self.assertTrue(screenshot_exists)
        self.assertFalse(any(item["status"] == "skipped" for item in checks))
        self.assertFalse(any(item["status"] == "failed" for item in checks))

    def test_source_contains_real_browser_flow_not_synthetic_dom_passes(self) -> None:
        source = SCRIPT_PATH.read_text(encoding="utf-8")
        self.assertIn("from playwright.sync_api import sync_playwright", source)
        self.assertIn('parser.add_argument("--with-browser"', source)
        self.assertIn('[data-live-hermes-m3-runtime-proof="true"]', source)
        self.assertIn('[data-provider-admission-truth="true"]', source)
        self.assertNotIn("Declared DOM/browser check id", source)
        self.assertNotIn("declared_dom_checks = {", source)


if __name__ == "__main__":
    unittest.main()
