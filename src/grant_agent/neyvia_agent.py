"""Neyvia's native model loop with progressive tools and durable sessions."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agents import (
    Agent,
    ModelSettings,
    OpenAIProvider,
    RunConfig,
    Runner,
    SQLiteSession,
    function_tool,
)
from openai import AsyncOpenAI

from .capability_service import CapabilityService
from .durability import atomic_write_json
from .native_tools import NativeToolRegistry


NEYVIA_AGENT_RECEIPT_SCHEMA = "neyvia.agent-run-receipt/v1"
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


@dataclass(frozen=True)
class NeyviaAgentConfig:
    root: Path
    session_id: str
    model: str = "gpt-5.6-sol"
    base_url: str = ""
    api_key_env: str = ""
    max_turns: int = 12
    allow_mutations: bool = False
    enable_specialists: bool = True

    def validated(self) -> "NeyviaAgentConfig":
        root = self.root.expanduser().resolve()
        if not root.is_dir():
            raise ValueError(f"Neyvia workspace is not a directory: {root}")
        if not _SAFE_ID.fullmatch(self.session_id):
            raise ValueError("session_id must be a safe 1-128 character identifier.")
        if not self.model.strip():
            raise ValueError("A concrete model identifier is required.")
        if self.max_turns < 1 or self.max_turns > 64:
            raise ValueError("max_turns must be between 1 and 64.")
        return NeyviaAgentConfig(
            root=root,
            session_id=self.session_id,
            model=self.model.strip(),
            base_url=self.base_url.strip(),
            api_key_env=self.api_key_env.strip(),
            max_turns=self.max_turns,
            allow_mutations=self.allow_mutations,
            enable_specialists=self.enable_specialists,
        )


class NeyviaToolGateway:
    """Compact bridge over native and verified managed tool surfaces."""

    def __init__(self, root: Path, *, allow_mutations: bool = False) -> None:
        self.root = root.resolve()
        self.native = NativeToolRegistry(self.root)
        self.capabilities: CapabilityService | None
        try:
            self.capabilities = CapabilityService(self.root)
        except FileNotFoundError:
            self.capabilities = None
        self.allow_mutations = allow_mutations

    def search(self, query: str, limit: int = 10) -> dict[str, Any]:
        bounded = max(1, min(int(limit), 20))
        managed = (
            self.capabilities.search_tool_suite(
                {
                    "query": query,
                    "limit": bounded,
                    "agentReadyOnly": True,
                    "executionReadyOnly": True,
                }
            )
            if self.capabilities is not None
            else {
                "schema": "neyvia.tool_suite_lock.v1",
                "query": query,
                "results": [],
                "summary": {
                    "matches": 0,
                    "returned": 0,
                    "agentReadyOnly": True,
                    "executionReadyOnly": True,
                    "operationsDeferred": True,
                    "status": "not_configured",
                },
            }
        )
        return {
            "schema": "neyvia.agent-tool-search/v1",
            "query": query,
            "native": self.native.search(query, limit=bounded),
            "managed": managed,
            "flow": ["search", "describe", "call", "receipt"],
        }

    def describe(self, tool_id: str) -> dict[str, Any]:
        try:
            return {"kind": "native", "tool": self.native.describe(tool_id)}
        except KeyError:
            if self.capabilities is None:
                raise KeyError(
                    "Managed tool catalog is not configured for this workspace."
                )
            return {
                "kind": "managed",
                "tool": self.capabilities.describe_tool_suite({"toolId": tool_id}),
            }

    def call_native(
        self,
        tool_id: str,
        arguments: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        description = self.native.describe(tool_id)
        mutability = str(description.get("mutability_class") or "read")
        if not self.allow_mutations and mutability not in {"read", "none"}:
            return {
                "ok": False,
                "status": "approval_required",
                "toolId": tool_id,
                "mutability": mutability,
                "message": (
                    "This Neyvia Agent run is read-only. Resume with an "
                    "operator-approved mutation grant to execute this tool."
                ),
            }
        return self.native.call(tool_id, arguments or {})

    def call_managed(
        self,
        tool_id: str,
        operation_id: str,
        arguments: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if self.capabilities is None:
            return {
                "ok": False,
                "status": "managed_catalog_not_configured",
                "toolId": tool_id,
                "operationId": operation_id,
            }
        description = self.capabilities.describe_tool_suite({"toolId": tool_id})
        if not description.get("executionReady"):
            return {
                "ok": False,
                "status": "tool_execution_not_ready",
                "toolId": tool_id,
                "operationId": operation_id,
                "blockedPrerequisites": description.get("blockedPrerequisites") or [],
                "message": (
                    "This package is catalogued but has no verified executable "
                    "adapter on the current host."
                ),
            }
        operations = description.get("operations") or []
        selected = next(
            (
                row
                for row in operations
                if isinstance(row, dict)
                and str(row.get("operationId") or "") == operation_id
            ),
            None,
        )
        if selected is None:
            raise KeyError(f"{tool_id} does not expose {operation_id}.")
        permissions = [str(item) for item in selected.get("permissions") or ()]
        mutating = any(
            token in permission
            for permission in permissions
            for token in ("write", "delete", "execute", "network")
        )
        if mutating and not self.allow_mutations:
            return {
                "ok": False,
                "status": "approval_required",
                "toolId": tool_id,
                "operationId": operation_id,
                "permissions": permissions,
            }
        return self.capabilities.execute_tool_operation(
            {
                "toolId": tool_id,
                "operationId": operation_id,
                "arguments": arguments or {},
                "permissionMode": (
                    "operator_approved" if self.allow_mutations else "workspace_safe"
                ),
                "approvedPermissions": permissions if self.allow_mutations else [],
            }
        )


def _json_tool_result(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def build_neyvia_agent(
    config: NeyviaAgentConfig,
    *,
    provider: OpenAIProvider,
) -> tuple[Agent[Any], RunConfig, NeyviaToolGateway]:
    selected = config.validated()
    gateway = NeyviaToolGateway(
        selected.root,
        allow_mutations=selected.allow_mutations,
    )

    @function_tool(
        name_override="neyvia_tools_search",
        description_override=(
            "Search Neyvia native and verified managed tools. Search before "
            "describing or calling; full schemas are intentionally deferred."
        ),
    )
    def tools_search(query: str, limit: int = 10) -> str:
        return _json_tool_result(gateway.search(query, limit))

    @function_tool(
        name_override="neyvia_tools_describe",
        description_override="Load exactly one Neyvia tool or managed package schema.",
    )
    def tools_describe(tool_id: str) -> str:
        return _json_tool_result(gateway.describe(tool_id))

    @function_tool(
        name_override="neyvia_native_call",
        description_override=(
            "Call one native tool by exact ID. arguments_json must be a JSON "
            "object. Neyvia enforces schemas, mutation policy, and receipts."
        ),
    )
    def native_call(tool_id: str, arguments_json: str = "{}") -> str:
        arguments = json.loads(arguments_json or "{}")
        if not isinstance(arguments, dict):
            raise ValueError("arguments_json must decode to an object.")
        return _json_tool_result(gateway.call_native(tool_id, arguments))

    @function_tool(
        name_override="neyvia_managed_call",
        description_override=(
            "Call a verified operation from one managed tool package. Unverified "
            "or non-executable tools and unapproved mutations remain blocked."
        ),
    )
    def managed_call(
        tool_id: str,
        operation_id: str,
        arguments_json: str = "{}",
    ) -> str:
        arguments = json.loads(arguments_json or "{}")
        if not isinstance(arguments, dict):
            raise ValueError("arguments_json must decode to an object.")
        return _json_tool_result(
            gateway.call_managed(tool_id, operation_id, arguments)
        )

    run_config = RunConfig(
        model_provider=provider,
        tracing_disabled=True,
        workflow_name="Neyvia native agent",
        trace_include_sensitive_data=False,
    )
    tools = [tools_search, tools_describe, native_call, managed_call]
    if selected.enable_specialists:
        planner = Agent(
            name="Neyvia Planner",
            instructions=(
                "Produce a compact dependency-aware plan. Do not claim "
                "execution. Identify proof gates and risky mutations."
            ),
            model=selected.model,
            model_settings=ModelSettings(reasoning={"effort": "high"}),
        )
        verifier = Agent(
            name="Neyvia Verifier",
            instructions=(
                "Review concrete outputs and receipts. Reject narrative success "
                "when executable, artifact, or user-flow evidence is absent."
            ),
            model=selected.model,
            model_settings=ModelSettings(reasoning={"effort": "high"}),
        )
        tools.extend(
            [
                planner.as_tool(
                    "delegate_to_neyvia_planner",
                    "Ask the Neyvia planning specialist for a bounded plan.",
                    run_config=run_config,
                    max_turns=4,
                ),
                verifier.as_tool(
                    "delegate_to_neyvia_verifier",
                    "Ask the Neyvia verification specialist to audit evidence.",
                    run_config=run_config,
                    max_turns=4,
                ),
            ]
        )
    agent = Agent(
        name="Neyvia",
        instructions=(
            "You are the native Neyvia agent, not a renamed external CLI. "
            "Work plan-first. Search tools progressively, load one schema at a "
            "time, execute through Neyvia gateways, and treat receipts as "
            "stronger evidence than prose. Never claim catalog-only tools ran. "
            "Mutating calls require operator-approved run mode."
        ),
        model=selected.model,
        model_settings=ModelSettings(reasoning={"effort": "high"}),
        tools=tools,
    )
    return agent, run_config, gateway


def _provider_from_config(config: NeyviaAgentConfig) -> tuple[OpenAIProvider, str]:
    env_name = config.api_key_env or (
        "CLIPROXY_API_KEY" if config.base_url else "OPENAI_API_KEY"
    )
    key = os.environ.get(env_name, "").strip()
    if not key:
        raise RuntimeError(f"Provider credential is missing from {env_name}.")
    base_url = config.base_url or os.environ.get("OPENAI_BASE_URL", "").strip() or None
    client = AsyncOpenAI(api_key=key, base_url=base_url)
    return OpenAIProvider(openai_client=client, use_responses=True), env_name


async def run_neyvia_agent(
    config: NeyviaAgentConfig,
    prompt: str,
    *,
    provider: OpenAIProvider | None = None,
) -> dict[str, Any]:
    selected = config.validated()
    if not prompt.strip():
        raise ValueError("Neyvia Agent prompt cannot be empty.")
    credential_env = selected.api_key_env or "provider-object"
    if provider is None:
        provider, credential_env = _provider_from_config(selected)
    agent, run_config, gateway = build_neyvia_agent(selected, provider=provider)
    state_root = selected.root / ".agent_control" / "neyvia_agent"
    state_root.mkdir(parents=True, exist_ok=True)
    session = SQLiteSession(selected.session_id, state_root / "sessions.sqlite3")
    started = datetime.now(timezone.utc)
    result = await Runner.run(
        agent,
        prompt,
        max_turns=selected.max_turns,
        run_config=run_config,
        session=session,
    )
    finished = datetime.now(timezone.utc)
    usage = result.context_wrapper.usage
    receipt = {
        "schema": NEYVIA_AGENT_RECEIPT_SCHEMA,
        "runId": f"neyvia_{uuid.uuid4().hex}",
        "sessionId": selected.session_id,
        "status": "completed",
        "model": selected.model,
        "provider": {
            "kind": "openai-responses-compatible",
            "baseUrlConfigured": bool(
                selected.base_url or os.environ.get("OPENAI_BASE_URL")
            ),
            "credentialEnv": credential_env,
            "credentialValueStored": False,
        },
        "policy": {
            "planFirst": True,
            "allowMutations": selected.allow_mutations,
            "maxTurns": selected.max_turns,
            "progressiveTools": True,
            "specialistsEnabled": selected.enable_specialists,
        },
        "toolGateway": gateway.search("", 20),
        "output": str(result.final_output),
        "usage": {
            "requests": usage.requests,
            "inputTokens": usage.input_tokens,
            "outputTokens": usage.output_tokens,
            "totalTokens": usage.total_tokens,
        },
        "runItems": [type(item).__name__ for item in result.new_items],
        "startedAt": started.isoformat().replace("+00:00", "Z"),
        "finishedAt": finished.isoformat().replace("+00:00", "Z"),
        "durationMs": max(1, int((finished - started).total_seconds() * 1000)),
    }
    receipt_path = state_root / "receipts" / f"{receipt['runId']}.json"
    atomic_write_json(receipt_path, receipt)
    return {**receipt, "receiptPath": str(receipt_path)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run Neyvia's native provider-neutral agent."
    )
    parser.add_argument("prompt")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--session-id", default=f"session-{uuid.uuid4().hex[:12]}")
    parser.add_argument("--model", default="gpt-5.6-sol")
    parser.add_argument("--base-url", default="")
    parser.add_argument("--api-key-env", default="")
    parser.add_argument("--max-turns", type=int, default=12)
    parser.add_argument("--allow-mutations", action="store_true")
    parser.add_argument("--no-specialists", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    receipt = asyncio.run(
        run_neyvia_agent(
            NeyviaAgentConfig(
                root=args.root,
                session_id=args.session_id,
                model=args.model,
                base_url=args.base_url,
                api_key_env=args.api_key_env,
                max_turns=args.max_turns,
                allow_mutations=args.allow_mutations,
                enable_specialists=not args.no_specialists,
            ),
            args.prompt,
        )
    )
    if args.json:
        print(json.dumps(receipt, ensure_ascii=False, indent=2))
    else:
        print(receipt["output"])
        print(f"\nReceipt: {receipt['receiptPath']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
