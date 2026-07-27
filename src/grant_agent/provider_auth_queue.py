from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any


AUTH_QUEUE_SCHEMA = "neyvia.provider-auth-queue.v1"
TERMINAL_STATES = frozenset({"connected", "skipped", "cancelled"})
FLOW_FIELDS = frozenset(
    {
        "authUrl",
        "callbackUrl",
        "command",
        "expiresInSeconds",
        "manualRequired",
        "message",
        "method",
        "region",
        "sessionId",
        "status",
        "userCode",
        "verificationUrl",
    }
)


PROVIDER_SPECS: dict[str, dict[str, Any]] = {
    "openai-codex": {
        "label": "OpenAI / Codex",
        "method": "oauth",
        "statusCommand": "get_openai_codex_oauth_status_command",
        "startCommand": "start_codex_device_auth_command",
        "credentialPolicy": "one-refresh-owner",
        "consumers": [
            {"id": "neyvia-own", "binding": "native-owner-or-loopback-broker"},
            {"id": "codex", "binding": "native-owner-or-loopback-broker"},
            {"id": "hermes", "binding": "loopback-openai-broker"},
            {"id": "openclaw", "binding": "loopback-openai-broker"},
            {"id": "opencode", "binding": "loopback-openai-broker"},
        ],
        "warning": "",
    },
    "openrouter": {
        "label": "OpenRouter",
        "method": "oauth-pkce",
        "statusCommand": "get_openrouter_oauth_status_command",
        "startCommand": "start_openrouter_oauth_command",
        "credentialPolicy": "provider-owned-api-key",
        "consumers": [
            {"id": "neyvia-own", "binding": "secret-broker"},
            {"id": "opencode", "binding": "secret-broker"},
            {"id": "hermes", "binding": "secret-broker"},
        ],
        "warning": "",
    },
    "minimax-portal": {
        "label": "MiniMax",
        "method": "oauth-device",
        "statusCommand": "get_minimax_openclaw_auth_status_command",
        "startCommand": "start_minimax_openclaw_auth_command",
        "credentialPolicy": "provider-scoped-oauth",
        "consumers": [
            {"id": "neyvia-own", "binding": "provider-adapter"},
            {"id": "openclaw", "binding": "native-provider"},
            {"id": "hermes", "binding": "provider-adapter"},
        ],
        "warning": "",
    },
    "anthropic": {
        "label": "Anthropic / Claude Code",
        "method": "official-interactive-or-enterprise",
        "statusCommand": "get_provider_secret_presence_command",
        "startCommand": "",
        "credentialPolicy": "official-only",
        "consumers": [
            {"id": "claude-code", "binding": "official-login-api-bedrock-vertex-or-gateway"},
            {"id": "neyvia-own", "binding": "anthropic-api-or-approved-gateway"},
        ],
        "warning": (
            "Claude Free, Pro, and Max credentials must not be relayed through "
            "Neyvia's third-party compatibility proxy."
        ),
    },
}


def _utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _clean_provider_ids(values: Iterable[object]) -> list[str]:
    output: list[str] = []
    seen: set[str] = set()
    for value in values:
        provider_id = str(value or "").strip().lower()
        if not provider_id or provider_id in seen:
            continue
        if provider_id not in PROVIDER_SPECS:
            raise ValueError(f"Unsupported provider authentication flow: {provider_id}")
        seen.add(provider_id)
        output.append(provider_id)
    if not output:
        raise ValueError("Choose at least one provider to connect.")
    return output


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.tmp.{os.getpid()}.{time.time_ns()}")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


class ProviderAuthQueue:
    """Durable, secret-free coordinator for sequential provider sign-in."""

    def __init__(
        self,
        root: Path,
        *,
        presence: Callable[[list[str]], dict[str, bool]] | None = None,
    ) -> None:
        self.root = Path(root).resolve()
        self.path = self.root / ".agent_control" / "provider_auth_queue.json"
        self._presence = presence or (lambda provider_ids: {item: False for item in provider_ids})
        self._lock = threading.RLock()

    def _empty(self) -> dict[str, Any]:
        now = _utc_now()
        return {
            "schema": AUTH_QUEUE_SCHEMA,
            "status": "idle",
            "createdAt": now,
            "updatedAt": now,
            "activeProviderId": "",
            "items": [],
        }

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return self._empty()
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return self._empty()
        if not isinstance(payload, dict) or payload.get("schema") != AUTH_QUEUE_SCHEMA:
            return self._empty()
        if not isinstance(payload.get("items"), list):
            payload["items"] = []
        return payload

    def _save(self, payload: dict[str, Any]) -> dict[str, Any]:
        payload["schema"] = AUTH_QUEUE_SCHEMA
        payload["updatedAt"] = _utc_now()
        _atomic_json(self.path, payload)
        return payload

    @staticmethod
    def _new_item(provider_id: str, *, connected: bool) -> dict[str, Any]:
        spec = PROVIDER_SPECS[provider_id]
        now = _utc_now()
        return {
            "providerId": provider_id,
            "label": spec["label"],
            "method": spec["method"],
            "state": "connected" if connected else "pending",
            "createdAt": now,
            "startedAt": "",
            "completedAt": now if connected else "",
            "lastCheckedAt": now,
            "message": "Already connected." if connected else "Waiting in the connection queue.",
            "flow": {},
        }

    def _presence_for(self, provider_ids: list[str]) -> dict[str, bool]:
        observed = self._presence(provider_ids)
        return {
            provider_id: bool(observed.get(provider_id, False))
            for provider_id in provider_ids
        }

    @staticmethod
    def _activate_next(payload: dict[str, Any]) -> None:
        active = next(
            (item for item in payload["items"] if item.get("state") == "active"),
            None,
        )
        if active:
            payload["status"] = "running"
            payload["activeProviderId"] = active["providerId"]
            return
        pending = next(
            (item for item in payload["items"] if item.get("state") == "pending"),
            None,
        )
        if pending:
            pending["state"] = "active"
            pending["startedAt"] = pending.get("startedAt") or _utc_now()
            pending["message"] = "Ready to connect."
            payload["status"] = "running"
            payload["activeProviderId"] = pending["providerId"]
            return
        payload["activeProviderId"] = ""
        if payload["items"] and all(
            item.get("state") in TERMINAL_STATES for item in payload["items"]
        ):
            payload["status"] = (
                "completed"
                if any(item.get("state") == "connected" for item in payload["items"])
                else "cancelled"
            )
        else:
            payload["status"] = "idle"

    def start(self, provider_ids: Iterable[object]) -> dict[str, Any]:
        clean_ids = _clean_provider_ids(provider_ids)
        with self._lock:
            presence = self._presence_for(clean_ids)
            payload = self._empty()
            payload["items"] = [
                self._new_item(provider_id, connected=presence[provider_id])
                for provider_id in clean_ids
            ]
            self._activate_next(payload)
            return self._present(self._save(payload))

    def status(self, *, refresh_presence: bool = True) -> dict[str, Any]:
        with self._lock:
            payload = self._load()
            if refresh_presence and payload["items"]:
                provider_ids = [
                    str(item.get("providerId") or "")
                    for item in payload["items"]
                    if item.get("state") not in TERMINAL_STATES
                ]
                presence = self._presence_for(provider_ids)
                now = _utc_now()
                for item in payload["items"]:
                    provider_id = str(item.get("providerId") or "")
                    if provider_id not in presence:
                        continue
                    item["lastCheckedAt"] = now
                    if presence[provider_id]:
                        item["state"] = "connected"
                        item["completedAt"] = now
                        item["message"] = "Connection detected."
                        item["flow"] = {}
                self._activate_next(payload)
                self._save(payload)
            return self._present(payload)

    def record_flow(self, provider_id: str, flow: dict[str, Any]) -> dict[str, Any]:
        clean_id = str(provider_id or "").strip().lower()
        with self._lock:
            payload = self._load()
            item = next(
                (
                    row
                    for row in payload["items"]
                    if row.get("providerId") == clean_id and row.get("state") == "active"
                ),
                None,
            )
            if not item:
                raise ValueError(f"{clean_id or 'Provider'} is not the active connection.")
            safe_flow = {
                key: value
                for key, value in flow.items()
                if key in FLOW_FIELDS and value not in (None, "")
            }
            item["flow"] = safe_flow
            item["message"] = str(
                safe_flow.get("message") or "Connection request started."
            )
            return self._present(self._save(payload))

    def mark_connected(self, provider_id: str, message: str = "") -> dict[str, Any]:
        clean_id = str(provider_id or "").strip().lower()
        with self._lock:
            payload = self._load()
            item = next(
                (row for row in payload["items"] if row.get("providerId") == clean_id),
                None,
            )
            if not item:
                return self._present(payload)
            item["state"] = "connected"
            item["completedAt"] = _utc_now()
            item["message"] = message or "Connection detected."
            item["flow"] = {}
            self._activate_next(payload)
            return self._present(self._save(payload))

    def skip(self, provider_id: str) -> dict[str, Any]:
        clean_id = str(provider_id or "").strip().lower()
        with self._lock:
            payload = self._load()
            item = next(
                (
                    row
                    for row in payload["items"]
                    if row.get("providerId") == clean_id
                    and row.get("state") in {"active", "pending", "blocked"}
                ),
                None,
            )
            if not item:
                raise ValueError(f"{clean_id or 'Provider'} cannot be skipped.")
            item["state"] = "skipped"
            item["completedAt"] = _utc_now()
            item["message"] = "Skipped by the operator."
            item["flow"] = {}
            self._activate_next(payload)
            return self._present(self._save(payload))

    def cancel(self) -> dict[str, Any]:
        with self._lock:
            payload = self._load()
            now = _utc_now()
            for item in payload["items"]:
                if item.get("state") in {"active", "pending", "blocked"}:
                    item["state"] = "cancelled"
                    item["completedAt"] = now
                    item["message"] = "Connection queue cancelled."
                    item["flow"] = {}
            payload["status"] = "cancelled"
            payload["activeProviderId"] = ""
            return self._present(self._save(payload))

    @staticmethod
    def _present(payload: dict[str, Any]) -> dict[str, Any]:
        active_id = str(payload.get("activeProviderId") or "")
        active_spec = PROVIDER_SPECS.get(active_id)
        active_item = next(
            (
                item
                for item in payload.get("items", [])
                if item.get("providerId") == active_id
            ),
            None,
        )
        providers = []
        for item in payload.get("items", []):
            spec = PROVIDER_SPECS.get(str(item.get("providerId") or ""), {})
            providers.append(
                {
                    **item,
                    "credentialPolicy": spec.get("credentialPolicy", ""),
                    "consumers": spec.get("consumers", []),
                    "warning": spec.get("warning", ""),
                }
            )
        next_action = None
        if active_spec and active_item:
            next_action = {
                "providerId": active_id,
                "label": active_spec["label"],
                "method": active_spec["method"],
                "startCommand": active_spec["startCommand"],
                "statusCommand": active_spec["statusCommand"],
                "manualRequired": not bool(active_spec["startCommand"]),
                "flow": active_item.get("flow") or {},
            }
        return {
            **payload,
            "items": providers,
            "nextAction": next_action,
            "secretMaterialStored": False,
            "automaticAdvance": True,
        }
