from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
import urllib.error
from dataclasses import asdict
from email.message import Message
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.delivery_receipt import (  # noqa: E402
    MAX_RECEIPTS_TO_KEEP,
    _append_receipt,
    _format_telegram_message,
    _receipts_path,
    _send_telegram_message,
    _update_last_receipt,
    acknowledge_delivery_receipt,
    delivery_receipt_from_event,
    load_receipts,
    record_browser_delivery_receipt,
    send_approval_escalation_receipt,
)
from grant_agent.models import Mission, MissionEvent  # noqa: E402
from grant_agent.mission_control import _maybe_send_approval_receipt  # noqa: E402
from grant_agent.web_backend import _parse_delivery_receipt_limit, _send_cors_headers, make_handler, FluxioWebBackend  # noqa: E402


class DeliveryReceiptTests(unittest.TestCase):
    def test_update_receipt_matches_id_without_clobbering_newer_receipts(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            path = _receipts_path(root)
            first = delivery_receipt_from_event(
                MissionEvent("mission_1", "approval.required", "approve first"),
                channel="telegram",
                destination="@ops",
            )
            second = delivery_receipt_from_event(
                MissionEvent("mission_2", "approval.required", "approve second"),
                channel="telegram",
                destination="@ops",
            )
            _append_receipt(path, first)
            _append_receipt(path, second)

            first.status = "delivered"
            _update_last_receipt(path, first)

            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(rows[0]["receipt_id"], first.receipt_id)
            self.assertEqual(rows[0]["status"], "delivered")
            self.assertEqual(rows[1]["receipt_id"], second.receipt_id)
            self.assertEqual(rows[1]["status"], "pending")

    def test_acknowledge_delivery_receipt_updates_browser_ack_and_preserves_bad_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            path = _receipts_path(root)
            receipt = delivery_receipt_from_event(
                MissionEvent("mission_1", "approval.required", "approve"),
                channel="telegram",
                destination="@ops",
            )
            receipt.status = "delivered"
            path.write_text("not-json\n" + json.dumps(asdict(receipt)) + "\n", encoding="utf-8")

            self.assertTrue(acknowledge_delivery_receipt(root, receipt.receipt_id))
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines[0], "not-json")
            self.assertEqual(json.loads(lines[1])["status"], "acknowledged")
            self.assertFalse(acknowledge_delivery_receipt(root, "rcpt_missing"))

    def test_acknowledge_delivery_receipt_does_not_clobber_error_status(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            path = _receipts_path(root)
            receipt = delivery_receipt_from_event(
                MissionEvent("mission_error", "approval.required", "approve"),
                channel="telegram",
                destination="@ops",
            )
            receipt.status = "error"
            receipt.error_message = "telegram_http_429: Too Many Requests"
            path.write_text(json.dumps(asdict(receipt)) + "\n", encoding="utf-8")

            self.assertFalse(acknowledge_delivery_receipt(root, receipt.receipt_id))
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(rows[-1]["status"], "error")
            self.assertEqual(rows[-1]["error_message"], "telegram_http_429: Too Many Requests")

    def test_record_browser_delivery_receipt_persists_delivered_progress_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            event = MissionEvent("mission_browser", "mission.runtime_cycle", "Hermes lane made progress")

            receipt = record_browser_delivery_receipt(event, root=root)

            self.assertEqual(receipt.channel, "browser")
            self.assertEqual(receipt.destination, "control-room")
            self.assertEqual(receipt.status, "delivered")
            self.assertNotIn("token", receipt.delivery_url.lower())
            rows = [json.loads(line) for line in _receipts_path(root).read_text(encoding="utf-8").splitlines()]
            self.assertEqual(rows[-1]["receipt_id"], receipt.receipt_id)
            self.assertEqual(rows[-1]["event_kind"], "mission.runtime_cycle")

    def test_skipped_approval_receipt_is_persisted_for_browser_audit(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            receipt = send_approval_escalation_receipt(
                mission_id="mission_skip",
                prompt="approval needed",
                risk_level="medium",
                escalation_policy={"enabled": False, "channel": "telegram", "destination": "@ops"},
                root=root,
                dry_run=True,
            )

            rows = [json.loads(line) for line in _receipts_path(root).read_text(encoding="utf-8").splitlines()]
            self.assertEqual(receipt.status, "skipped")
            self.assertEqual(rows[-1]["receipt_id"], receipt.receipt_id)
            self.assertEqual(rows[-1]["status"], "skipped")
            self.assertEqual(rows[-1]["error_message"], "escalation_disabled")

    def test_load_receipts_filters_by_mission_before_limit_for_browser_polling(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            path = _receipts_path(root)
            target = delivery_receipt_from_event(
                MissionEvent("mission_target", "approval.required", "target approval"),
                channel="telegram",
                destination="@ops",
            )
            _append_receipt(path, target)
            for index in range(25):
                other = delivery_receipt_from_event(
                    MissionEvent(f"mission_other_{index}", "approval.required", "other approval"),
                    channel="telegram",
                    destination="@ops",
                )
                _append_receipt(path, other)

            receipts = load_receipts(root, limit=20, mission_id="mission_target")

            self.assertEqual([receipt.receipt_id for receipt in receipts], [target.receipt_id])

    def test_append_receipt_caps_jsonl_retention_for_overnight_progress(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            path = _receipts_path(root)
            oldest_kept_id = ""
            newest_id = ""
            for index in range(MAX_RECEIPTS_TO_KEEP + 5):
                receipt = delivery_receipt_from_event(
                    MissionEvent(f"mission_{index}", "mission.progress", f"progress {index}"),
                    channel="browser",
                    destination="control-room",
                )
                if index == 5:
                    oldest_kept_id = receipt.receipt_id
                if index == MAX_RECEIPTS_TO_KEEP + 4:
                    newest_id = receipt.receipt_id
                _append_receipt(path, receipt)

            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(rows), MAX_RECEIPTS_TO_KEEP)
            self.assertEqual(rows[0]["receipt_id"], oldest_kept_id)
            self.assertEqual(rows[-1]["receipt_id"], newest_id)

    def test_update_missing_receipt_fallback_preserves_retention_cap(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            path = _receipts_path(root)
            for index in range(MAX_RECEIPTS_TO_KEEP):
                _append_receipt(
                    path,
                    delivery_receipt_from_event(
                        MissionEvent(f"mission_{index}", "mission.progress", f"progress {index}"),
                        channel="browser",
                        destination="control-room",
                    ),
                )
            delayed_phone_receipt = delivery_receipt_from_event(
                MissionEvent("mission_delayed", "approval.required", "phone delivery recovered late"),
                channel="telegram",
                destination="@ops",
            )
            delayed_phone_receipt.status = "delivered"

            _update_last_receipt(path, delayed_phone_receipt)

            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(rows), MAX_RECEIPTS_TO_KEEP)
            self.assertEqual(rows[-1]["receipt_id"], delayed_phone_receipt.receipt_id)
            self.assertNotEqual(rows[0]["mission_id"], "mission_0")

    def test_telegram_message_escapes_html_control_chars(self) -> None:
        event = MissionEvent(
            mission_id="mission_<danger>&\"",
            kind="approval.required",
            message="Approve <b>now</b> & keep 'quoted' values",
            metadata={"note": "5 < 6 & 7 > 3"},
        )

        message = _format_telegram_message(event)

        self.assertIn("mission_&lt;danger&gt;&amp;&quot;", message)
        self.assertIn("Approve &lt;b&gt;now&lt;/b&gt; &amp; keep &#x27;quoted&#x27; values", message)
        self.assertIn("5 &lt; 6 &amp; 7 &gt; 3", message)
        self.assertNotIn("<danger>", message)
        self.assertNotIn("<b>now</b>", message)

    def test_telegram_send_does_not_retry_non_transient_http_errors(self) -> None:
        http_error = urllib.error.HTTPError(
            url="https://api.telegram.org/botredacted/sendMessage",
            code=400,
            msg="Bad Request",
            hdrs=Message(),
            fp=None,
        )

        with mock.patch("grant_agent.delivery_receipt.urllib.request.urlopen", side_effect=http_error) as urlopen:
            with mock.patch("grant_agent.delivery_receipt.time.sleep") as sleep:
                status, error = _send_telegram_message("token", "@ops", "hello")

        self.assertEqual(status, "error")
        self.assertIn("telegram_http_400", error or "")
        self.assertEqual(urlopen.call_count, 1)
        sleep.assert_not_called()

    def test_telegram_receipt_persists_retry_count_after_transient_recovery(self) -> None:
        class OkResponse:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self) -> bytes:
                return b'{"ok": true}'

        transient = urllib.error.HTTPError(
            url="https://api.telegram.org/botredacted/sendMessage",
            code=429,
            msg="Too Many Requests",
            hdrs=Message(),
            fp=None,
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            event = MissionEvent("mission_retry", "approval.required", "approve retry")
            with mock.patch("grant_agent.delivery_receipt._read_token", return_value="test-token"):
                with mock.patch(
                    "grant_agent.delivery_receipt.urllib.request.urlopen",
                    side_effect=[transient, transient, OkResponse()],
                ):
                    with mock.patch("grant_agent.delivery_receipt.time.sleep"):
                        receipt = send_approval_escalation_receipt(
                            mission_id=event.mission_id,
                            prompt=event.message,
                            risk_level="medium",
                            escalation_policy={"enabled": True, "channel": "telegram", "destination": "-1001234567890"},
                            root=root,
                        )

            self.assertEqual(receipt.status, "delivered")
            self.assertEqual(receipt.retry_count, 2)
            self.assertNotIn("test-token", receipt.delivery_url)
            self.assertNotIn("-1001234567890", receipt.delivery_url)
            rows = [json.loads(line) for line in _receipts_path(root).read_text(encoding="utf-8").splitlines()]
            self.assertEqual(rows[-1]["retry_count"], 2)
            self.assertNotIn("test-token", rows[-1]["delivery_url"])
            self.assertNotIn("-1001234567890", rows[-1]["delivery_url"])


class MissionControlDeliveryReceiptTests(unittest.TestCase):
    def _approval_mission(self) -> Mission:
        mission = Mission(
            mission_id="mission_ready",
            workspace_id="workspace_1",
            runtime_id="hermes",
            objective="approval flow",
            success_checks=[],
        )
        mission.state.status = "awaiting-approval"
        mission.state.pending_approval_payload = {
            "prompt": "Approve phone progress notification",
            "risk_level": "medium",
        }
        mission.escalation_policy.enabled = True
        mission.escalation_policy.channel = "telegram"
        mission.escalation_policy.destination = "@ops"
        return mission

    def test_maybe_send_approval_receipt_requires_delivery_ready(self) -> None:
        mission = self._approval_mission()
        mission.escalation_policy.delivery_ready = False

        with mock.patch("grant_agent.mission_control.send_approval_escalation_receipt") as send_mock:
            _maybe_send_approval_receipt(mission, pathlib.Path("/tmp/workspace"))

        send_mock.assert_not_called()

    def test_maybe_send_approval_receipt_sends_when_delivery_ready(self) -> None:
        mission = self._approval_mission()
        mission.escalation_policy.delivery_ready = True

        with mock.patch("grant_agent.mission_control.send_approval_escalation_receipt") as send_mock:
            send_mock.return_value = None
            changed = _maybe_send_approval_receipt(mission, pathlib.Path("/tmp/workspace"))

        self.assertTrue(changed)
        send_mock.assert_called_once()
        kwargs = send_mock.call_args.kwargs
        self.assertEqual(kwargs["mission_id"], "mission_ready")
        self.assertEqual(kwargs["escalation_policy"]["destination"], "@ops")

    def test_maybe_send_approval_receipt_marks_attempt_consumed_to_prevent_refresh_spam(self) -> None:
        mission = self._approval_mission()
        mission.escalation_policy.delivery_ready = True

        with mock.patch("grant_agent.mission_control.send_approval_escalation_receipt") as send_mock:
            send_mock.return_value = None
            changed = _maybe_send_approval_receipt(mission, pathlib.Path("/tmp/workspace"))

        self.assertTrue(changed)
        self.assertFalse(mission.escalation_policy.delivery_ready)
        self.assertEqual(mission.escalation_policy.pending_count, 0)
        self.assertTrue(mission.escalation_policy.last_sent_at)
        self.assertEqual(mission.escalation_policy.last_error, "")
        send_mock.assert_called_once()


class DeliveryReceiptWebBackendTests(unittest.TestCase):
    def test_cors_allows_patch_for_delivery_receipt_ack_preflight(self) -> None:
        class Handler:
            headers = {"Origin": "http://localhost:5173"}

            def __init__(self) -> None:
                self.sent: list[tuple[str, str]] = []

            def send_header(self, name: str, value: str) -> None:
                self.sent.append((name, value))

        handler = Handler()
        _send_cors_headers(handler)  # type: ignore[arg-type]
        headers = dict(handler.sent)
        self.assertIn("PATCH", headers["Access-Control-Allow-Methods"])

    def test_delivery_receipt_ack_is_exposed_as_patch_not_get(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            handler_cls = make_handler(FluxioWebBackend(root, root))
            self.assertTrue(hasattr(handler_cls, "do_PATCH"))

    def test_delivery_receipt_limit_parser_rejects_unbounded_browser_queries(self) -> None:
        self.assertEqual(_parse_delivery_receipt_limit("20"), 20)
        self.assertEqual(_parse_delivery_receipt_limit("500"), 100)
        self.assertEqual(_parse_delivery_receipt_limit("0"), 20)
        self.assertEqual(_parse_delivery_receipt_limit("-7"), 20)
        self.assertEqual(_parse_delivery_receipt_limit("not-an-int"), 20)


if __name__ == "__main__":
    unittest.main()
