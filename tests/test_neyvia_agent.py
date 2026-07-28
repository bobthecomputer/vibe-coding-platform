from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agents import OpenAIProvider
from openai import AsyncOpenAI

from grant_agent.neyvia_agent import (
    NeyviaAgentConfig,
    NeyviaToolGateway,
    build_neyvia_agent,
    main,
    run_neyvia_agent,
)


REPO_ROOT = Path(__file__).resolve().parents[1]


class NeyviaAgentTests(unittest.TestCase):
    def test_version_does_not_require_a_prompt(self) -> None:
        with patch("builtins.print"):
            with self.assertRaises(SystemExit) as exit_context:
                main(["--version"])
        self.assertEqual(exit_context.exception.code, 0)

    def test_config_requires_safe_session_and_bounded_turns(self) -> None:
        with self.assertRaisesRegex(ValueError, "session_id"):
            NeyviaAgentConfig(
                root=REPO_ROOT,
                session_id="../escape",
            ).validated()
        with self.assertRaisesRegex(ValueError, "between 1 and 64"):
            NeyviaAgentConfig(
                root=REPO_ROOT,
                session_id="valid-session",
                max_turns=65,
            ).validated()
        with self.assertRaisesRegex(ValueError, "transport"):
            NeyviaAgentConfig(
                root=REPO_ROOT,
                session_id="valid-session",
                transport="pretend",
            ).validated()

    def test_gateway_searches_native_and_only_agent_ready_managed_tools(self) -> None:
        gateway = NeyviaToolGateway(REPO_ROOT)
        result = gateway.search("", 20)

        self.assertEqual(result["flow"], ["search", "describe", "call", "receipt"])
        self.assertGreaterEqual(len(result["native"]), 20)
        self.assertTrue(result["managed"]["summary"]["agentReadyOnly"])
        self.assertTrue(result["managed"]["summary"]["executionReadyOnly"])
        self.assertTrue(
            all(
                row["agentReady"] and row["executionReady"]
                for row in result["managed"]["results"]
            )
        )

    def test_read_only_gateway_blocks_artifact_writes_before_execution(self) -> None:
        gateway = NeyviaToolGateway(REPO_ROOT, allow_mutations=False)
        result = gateway.call_native("context.compact", {})

        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "approval_required")
        self.assertEqual(result["mutability"], "artifact_write")

    def test_empty_workspace_keeps_native_tools_without_managed_catalog(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "grant_agent.neyvia_agent.CapabilityService",
                side_effect=FileNotFoundError,
            ):
                gateway = NeyviaToolGateway(Path(directory))
                result = gateway.search("", 5)

        self.assertEqual(len(result["native"]), 5)
        self.assertEqual(
            result["managed"]["summary"]["status"],
            "not_configured",
        )

    def test_agent_exposes_progressive_gateways_and_real_specialists(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            provider = OpenAIProvider(
                openai_client=AsyncOpenAI(
                    api_key="test-only",
                    base_url="http://127.0.0.1:9/v1",
                ),
                use_responses=True,
            )
            agent, run_config, _gateway = build_neyvia_agent(
                NeyviaAgentConfig(
                    root=REPO_ROOT,
                    session_id=Path(directory).name,
                ),
                provider=provider,
            )

        self.assertEqual(agent.name, "Neyvia")
        self.assertTrue(run_config.tracing_disabled)
        self.assertEqual(
            [tool.name for tool in agent.tools],
            [
                "neyvia_tools_search",
                "neyvia_tools_describe",
                "neyvia_native_call",
                "neyvia_managed_call",
                "delegate_to_neyvia_planner",
                "delegate_to_neyvia_verifier",
            ],
        )
        self.assertIn("plan-first", str(agent.instructions))

    def test_auto_transport_uses_codex_subscription_and_records_truthful_receipt(self) -> None:
        events = "\n".join(
            [
                json.dumps({"type": "thread.started", "thread_id": "thread-own-test"}),
                json.dumps(
                    {
                        "type": "item.completed",
                        "item": {"type": "agent_message", "text": "OWN_TRANSPORT_OK"},
                    }
                ),
            ]
        )
        completed = unittest.mock.Mock(
            returncode=0,
            stdout=events,
            stderr="",
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch(
                "grant_agent.neyvia_agent._codex_cli_command",
                return_value="codex",
            ), patch.dict(
                "os.environ",
                {
                    "OPENAI_API_KEY": "",
                    "CLIPROXY_API_KEY": "",
                },
                clear=False,
            ), patch(
                "grant_agent.neyvia_agent.subprocess.run",
                return_value=completed,
            ) as run_mock:
                receipt = asyncio.run(
                    run_neyvia_agent(
                        NeyviaAgentConfig(
                            root=root,
                            session_id="own-transport-test",
                            max_turns=2,
                            transport="auto",
                            enable_specialists=False,
                        ),
                        "Return the marker.",
                    )
                )

        self.assertEqual(receipt["output"], "OWN_TRANSPORT_OK")
        self.assertIn("--skip-git-repo-check", run_mock.call_args.args[0])
        self.assertEqual(receipt["provider"]["transport"], "codex-cli")
        self.assertEqual(
            receipt["provider"]["kind"],
            "codex-cli-supervised-subscription",
        )
        self.assertFalse(receipt["policy"]["nativeToolLoopActive"])
        self.assertEqual(receipt["externalRuntimeSessionId"], "thread-own-test")


if __name__ == "__main__":
    unittest.main()
