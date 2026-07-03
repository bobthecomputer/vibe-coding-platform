from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .app_capability_standard import SCHEMA_VERSION
from .models import (
    AppActionHook,
    AppCapabilityManifest,
    AppContextSurface,
    AppTaskDescriptor,
)


SOLANTIR_ROUTE_OVERRIDES: list[dict[str, Any]] = [
    {
        "role": "planner",
        "runtimeId": "hermes",
        "provider": "openai-codex",
        "model": "gpt-5.5",
        "effort": "xhigh",
        "budgetClass": "deep",
        "routeIntent": "plan Solantir feed, DR, and UI work before execution",
    },
    {
        "role": "executor",
        "runtimeId": "opencode",
        "provider": "openrouter",
        "model": "glm-5.2",
        "effort": "high",
        "budgetClass": "frontend",
        "routeIntent": "execute bounded UI and integration changes",
    },
    {
        "role": "verifier",
        "runtimeId": "hermes",
        "provider": "openai-codex",
        "model": "gpt-5.5",
        "effort": "high",
        "budgetClass": "verification",
        "routeIntent": "verify browser preview, computerless behavior, and receipts",
    },
]


class FluxioClient:
    """Small HTTP client for projects that want to use the Fluxio runtime loop."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:47880",
        *,
        username: str = "",
        password: str = "",
        timeout_seconds: float = 120.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self.timeout_seconds = timeout_seconds
        self._cookie = ""

    def login(self) -> dict[str, Any]:
        if not self.username or not self.password:
            raise ValueError("username and password are required for login().")
        response, headers = self._post(
            "/api/auth/login",
            {"username": self.username, "password": self.password},
            include_cookie=False,
            return_headers=True,
        )
        cookie = headers.get("Set-Cookie") or headers.get("set-cookie") or ""
        if cookie:
            self._cookie = cookie.split(";", 1)[0]
        return response.get("data", response)

    def dispatch(self, command: str, payload: dict[str, Any] | None = None) -> Any:
        if not self._cookie and self.username and self.password:
            self.login()
        response = self._post(
            "/api/backend",
            {"command": command, "payload": payload or {}},
            include_cookie=True,
        )
        if not response.get("ok"):
            raise RuntimeError(str(response.get("error") or "Fluxio backend command failed."))
        return response.get("data")

    def agent_chat(
        self,
        message: str,
        *,
        runtime: str = "hermes",
        provider: str = "openai-codex",
        model: str = "gpt-5.5",
        effort: str = "high",
        workspace_path: str = "",
        session_id: str = "",
    ) -> dict[str, Any]:
        return self.dispatch(
            "send_agent_chat_command",
            {
                "message": message,
                "runtime": runtime,
                "provider": provider,
                "model": model,
                "effort": effort,
                "workspacePath": workspace_path,
                "sessionId": session_id,
            },
        )

    def runtime_lane_cycle(
        self,
        objective: str,
        *,
        route_overrides: list[dict[str, Any]] | None = None,
        default_runtime: str = "hermes",
        workspace_path: str = "",
        mission_id: str = "",
        app_context: dict[str, Any] | None = None,
        instructions: str = "",
    ) -> dict[str, Any]:
        return self.dispatch(
            "run_runtime_lane_cycle_command",
            {
                "objective": objective,
                "routeOverrides": route_overrides or [],
                "defaultRuntime": default_runtime,
                "workspacePath": workspace_path,
                "missionId": mission_id,
                "appContext": app_context or {},
                "instructions": instructions,
            },
        )

    def runtime_auto_update(self, *, force: bool = False, dry_run: bool = False) -> dict[str, Any]:
        return self.dispatch(
            "run_runtime_auto_update_command",
            {"force": force, "dryRun": dry_run},
        )

    def connected_apps(self) -> dict[str, Any]:
        return self.dispatch("get_connected_apps_snapshot_command", {})

    def solantir_intelligence_cycle(
        self,
        objective: str,
        *,
        workspace_path: str = "Y:/projects/solantir-mindtower-fusion/Solantir",
        mission_id: str = "",
        route_overrides: list[dict[str, Any]] | None = None,
        include_delivery_receipts: bool = True,
        instructions: str = "",
    ) -> dict[str, Any]:
        merged_instructions = "\n".join(
            item
            for item in (
                "Use Solantir as a connected intelligence terminal. Verify RSS, camera/live-news, briefing, browser preview, and DR surfaces before marking work complete.",
                "Do not store raw social credentials in code, manifests, proof files, or browser-visible UI.",
                instructions.strip(),
            )
            if item
        )
        return self.runtime_lane_cycle(
            objective,
            route_overrides=route_overrides or SOLANTIR_ROUTE_OVERRIDES,
            default_runtime="hermes",
            workspace_path=workspace_path,
            mission_id=mission_id,
            app_context={
                "apps": [
                    {
                        "appId": "solantir-terminal",
                        "workspaceRoot": workspace_path,
                        "surfaces": [
                            "intelligence-feeds",
                            "runtime-readiness",
                            "watchlist",
                            "delivery-receipts",
                        ],
                    }
                ],
                "deliveryReceipts": {"requested": include_delivery_receipts},
            },
            instructions=merged_instructions,
        )

    def record_delivery_receipt(
        self,
        *,
        mission_id: str,
        event_kind: str,
        event_message: str,
        channel: str = "browser_notification",
        destination: str = "current_browser",
        status: str = "delivered",
        delivery_url: str = "",
        origin_runtime: str = "",
        origin_provider: str = "",
        origin_model: str = "",
    ) -> dict[str, Any]:
        return self.dispatch(
            "record_delivery_receipt_command",
            {
                "missionId": mission_id,
                "eventKind": event_kind,
                "eventMessage": event_message,
                "channel": channel,
                "destination": destination,
                "status": status,
                "deliveryUrl": delivery_url,
                "originRuntime": origin_runtime,
                "originProvider": origin_provider,
                "originModel": origin_model,
            },
        )

    def _post(
        self,
        path: str,
        payload: dict[str, Any],
        *,
        include_cookie: bool,
        return_headers: bool = False,
    ) -> Any:
        body = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json; charset=utf-8"}
        if include_cookie and self._cookie:
            headers["Cookie"] = self._cookie
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            data=body,
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                text = response.read().decode("utf-8")
                parsed = json.loads(text) if text else {}
                if return_headers:
                    return parsed, response.headers
                return parsed
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(detail or f"Fluxio HTTP error {exc.code}") from exc


def build_app_manifest(
    *,
    app_id: str,
    name: str,
    description: str,
    endpoint: str,
    tasks: list[dict[str, Any]],
    context_surfaces: list[dict[str, Any]],
    action_hooks: list[dict[str, Any]],
    permissions: list[str] | None = None,
    transport: str = "http",
    auth_mode: str = "local_token",
) -> dict[str, Any]:
    manifest = AppCapabilityManifest(
        manifest_id=f"manifest_{app_id.replace('-', '_')}",
        schema_version=SCHEMA_VERSION,
        app_id=app_id,
        name=name,
        description=description,
        bridge={
            "transport": transport,
            "endpoint": endpoint.rstrip("/"),
            "healthcheck": "/health",
            "event_stream": "/events",
        },
        auth={"mode": auth_mode, "scopes": permissions or ["task.run", "context.read"]},
        permissions=permissions or ["task.run", "context.read", "action.invoke"],
        tasks=[AppTaskDescriptor(**item) for item in tasks],
        context_surfaces=[AppContextSurface(**item) for item in context_surfaces],
        action_hooks=[AppActionHook(**item) for item in action_hooks],
        ui_hints={"category": "project", "requiresUserPresent": False},
    )
    return asdict(manifest)


def build_solantir_manifest(
    *,
    workspace_root: str = "Y:/projects/solantir-mindtower-fusion/Solantir",
    endpoint: str = "local://solantir-terminal",
) -> dict[str, Any]:
    return build_app_manifest(
        app_id="solantir-terminal",
        name="Solantir Terminal",
        description="Solantir intelligence, audience, RSS, camera, briefing, and watchlist surfaces exposed to Fluxio.",
        endpoint=endpoint,
        tasks=[
            {
                "task_id": "verify-intelligence-feeds",
                "label": "Verify intelligence feeds",
                "description": "Run non-mutating Solantir checks for RSS, live news, camera, briefing, and data readiness.",
                "requires_approval": False,
            },
            {
                "task_id": "refresh-watchlist",
                "label": "Refresh watchlist",
                "description": "Run Solantir's watchlist refresh workflow after read-only feed health is visible.",
                "requires_approval": True,
            },
        ],
        context_surfaces=[
            {
                "surface_id": "intelligence-feeds",
                "label": "Intelligence Feeds",
                "description": "RSS, news, market, social, camera, and briefing pipeline readiness.",
                "access": "read",
            },
            {
                "surface_id": "runtime-readiness",
                "label": "Runtime Readiness",
                "description": "Solantir scripts, contracts, terminal package, and verification commands.",
                "access": "read",
            },
            {
                "surface_id": "watchlist",
                "label": "Watchlist",
                "description": "Current analyst watchlist state.",
                "access": "read",
            },
        ],
        action_hooks=[
            {
                "hook_id": "verify-feeds",
                "label": "Verify feeds",
                "description": "Run Solantir's non-mutating feed and readiness checks from the NAS workspace.",
                "mutability": "read",
                "risk_level": "low",
                "requires_approval": False,
                "execution_kind": "command",
                "execution_command": "npm run typecheck && npm run test:data",
            },
            {
                "hook_id": "ack-alert",
                "label": "Acknowledge alert",
                "description": "Mark a surfaced alert as acknowledged inside Solantir.",
                "mutability": "write",
                "risk_level": "medium",
                "requires_approval": True,
            },
        ],
        permissions=[
            "task.run",
            "context.read",
            "approval.request",
            "feed.read",
            "delivery.receipt",
        ],
        transport="workspace_bridge",
        auth_mode="local_session",
    ) | {
        "bridge": {
            "transport": "workspace_bridge",
            "endpoint": endpoint.rstrip("/"),
            "healthcheck": "npm run typecheck",
            "event_stream": "local-events",
            "workspace_root": workspace_root,
            "app_subdir": "apps/terminal",
            "verification_commands": [
                "npm run typecheck",
                "npm run test:data",
                "npm run test:sidecar",
                "npm run build",
            ],
        },
        "ui_hints": {
            "category": "operations",
            "bridgeRole": "intelligence_terminal",
            "workspaceRoot": workspace_root,
            "runtimeManager": "solantir-feed-and-briefing-manager",
            "requiresUserPresent": True,
            "verificationLoop": True,
            "primarySurfaces": ["RSS", "Live news", "Camera feeds", "Briefing studio", "Watchlists"],
        },
    }


def write_app_manifest(path: str | Path, manifest: dict[str, Any]) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return target
