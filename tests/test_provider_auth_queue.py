from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from grant_agent.provider_auth_queue import AUTH_QUEUE_SCHEMA, ProviderAuthQueue
from grant_agent.web_backend import FluxioWebBackend


class ProviderAuthQueueTests(unittest.TestCase):
    def test_queue_connects_existing_provider_and_activates_next(self) -> None:
        connected = {"openai-codex": True, "openrouter": False}
        with tempfile.TemporaryDirectory() as directory:
            queue = ProviderAuthQueue(
                Path(directory),
                presence=lambda provider_ids: {
                    provider_id: connected.get(provider_id, False)
                    for provider_id in provider_ids
                },
            )
            state = queue.start(["openai-codex", "openrouter"])

            self.assertEqual(state["schema"], AUTH_QUEUE_SCHEMA)
            self.assertEqual(state["activeProviderId"], "openrouter")
            self.assertEqual(state["items"][0]["state"], "connected")
            self.assertEqual(state["items"][1]["state"], "active")
            self.assertTrue(state["automaticAdvance"])

    def test_detected_connection_advances_without_another_start(self) -> None:
        connected: set[str] = set()
        with tempfile.TemporaryDirectory() as directory:
            queue = ProviderAuthQueue(
                Path(directory),
                presence=lambda provider_ids: {
                    provider_id: provider_id in connected
                    for provider_id in provider_ids
                },
            )
            queue.start(["openai-codex", "minimax-portal"])
            connected.add("openai-codex")

            state = queue.status()

            self.assertEqual(state["items"][0]["state"], "connected")
            self.assertEqual(state["activeProviderId"], "minimax-portal")
            self.assertEqual(state["nextAction"]["startCommand"], "start_minimax_openclaw_auth_command")

    def test_flow_receipt_never_persists_tokens_or_helper_secret(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            queue = ProviderAuthQueue(root)
            queue.start(["openai-codex"])
            state = queue.record_flow(
                "openai-codex",
                {
                    "sessionId": "session",
                    "authUrl": "https://auth.openai.com/oauth/authorize",
                    "relayToken": "must-not-survive",
                    "helperPayload": {"relayToken": "must-not-survive"},
                },
            )

            persisted = (root / ".agent_control" / "provider_auth_queue.json").read_text(
                encoding="utf-8"
            )
            self.assertNotIn("must-not-survive", persisted)
            self.assertEqual(state["nextAction"]["flow"]["sessionId"], "session")
            self.assertFalse(state["secretMaterialStored"])

    def test_anthropic_policy_never_offers_codex_proxy_binding(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state = ProviderAuthQueue(Path(directory)).start(["anthropic"])

            item = state["items"][0]
            bindings = {consumer["binding"] for consumer in item["consumers"]}
            self.assertEqual(item["credentialPolicy"], "official-only")
            self.assertNotIn("loopback-openai-broker", bindings)
            self.assertTrue(state["nextAction"]["manualRequired"])

    def test_cancel_is_durable_and_terminal(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            queue = ProviderAuthQueue(root)
            queue.start(["openai-codex", "openrouter"])
            queue.cancel()

            loaded = json.loads(
                (root / ".agent_control" / "provider_auth_queue.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(loaded["status"], "cancelled")
            self.assertTrue(all(item["state"] == "cancelled" for item in loaded["items"]))

    def test_backend_starts_only_active_flow_without_persisting_relay_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            backend = FluxioWebBackend(root, root)
            with (
                mock.patch(
                    "grant_agent.web_backend._provider_presence",
                    return_value={"openai-codex": False},
                ),
                mock.patch(
                    "grant_agent.web_backend._start_codex_device_auth",
                    return_value={
                        "providerId": "openai-codex",
                        "method": "device-auth",
                        "status": "waiting",
                        "sessionId": "session",
                        "verificationUrl": "https://auth.openai.com/codex/device",
                        "userCode": "ABCD-EFGH",
                        "relayToken": "must-not-survive",
                    },
                ) as start_mock,
            ):
                state = backend.dispatch(
                    "start_provider_auth_queue_command",
                    {"providerIds": ["openai-codex"]},
                )

            start_mock.assert_called_once_with(root)
            self.assertEqual(state["nextAction"]["flow"]["userCode"], "ABCD-EFGH")
            persisted = (
                root / ".agent_control" / "provider_auth_queue.json"
            ).read_text(encoding="utf-8")
            self.assertNotIn("must-not-survive", persisted)

    def test_backend_detection_advances_and_starts_the_next_provider(self) -> None:
        connected = {"openai-codex": False, "openrouter": False}

        def presence(provider_ids: list[str], **_kwargs: object) -> dict[str, bool]:
            return {
                provider_id: connected.get(provider_id, False)
                for provider_id in provider_ids
            }

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            backend = FluxioWebBackend(root, root)
            with (
                mock.patch(
                    "grant_agent.web_backend._provider_presence",
                    side_effect=presence,
                ),
                mock.patch(
                    "grant_agent.web_backend._start_codex_device_auth",
                    return_value={
                        "providerId": "openai-codex",
                        "method": "device-auth",
                        "status": "waiting",
                        "sessionId": "session",
                        "verificationUrl": "https://auth.openai.com/codex/device",
                        "userCode": "ABCD-EFGH",
                    },
                ),
                mock.patch(
                    "grant_agent.web_backend._codex_device_auth_session_status",
                    return_value={
                        "providerId": "openai-codex",
                        "method": "device-auth",
                        "status": "waiting",
                        "sessionId": "session",
                    },
                ),
                mock.patch(
                    "grant_agent.web_backend._start_openrouter_oauth",
                    return_value={
                        "providerId": "openrouter",
                        "method": "oauth-pkce",
                        "status": "waiting",
                        "sessionId": "router-session",
                        "authUrl": "https://openrouter.ai/auth",
                    },
                ) as router_start,
            ):
                backend.dispatch(
                    "start_provider_auth_queue_command",
                    {"providerIds": ["openai-codex", "openrouter"]},
                )
                connected["openai-codex"] = True
                state = backend.dispatch(
                    "advance_provider_auth_queue_command",
                    {"callbackBaseUrl": "http://127.0.0.1:5173"},
                )

            self.assertEqual(state["activeProviderId"], "openrouter")
            self.assertEqual(state["items"][0]["state"], "connected")
            router_start.assert_called_once()


if __name__ == "__main__":
    unittest.main()
