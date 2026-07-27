from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.context_engine import DurableContextEngine
from grant_agent.context_microkernel import (
    ContextTurnMetrics,
    ModelVisibleContext,
    emit_prompt_cache_control,
)
from grant_agent.openai_adapter import apply_cache_control_to_payload
from grant_agent.progressive_tools import ProgressiveToolSpec, ProgressiveToolSurface


class ContextMicrokernelTests(unittest.TestCase):
    def test_durable_bundle_alias_and_cache_keys(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            engine = DurableContextEngine(temp_dir, "sess-1", max_context_tokens=4000)
            engine.append("system", "policy stable", kind="contract", pinned=True, importance=1.0)
            engine.append("user", "do the task", kind="message")
            bundle = engine.bundle("do the task")
            self.assertEqual(bundle["schema"], "neyvia.context_bundle.v1")
            self.assertTrue(bundle["stable_prefix_cache_key"])
            self.assertTrue(bundle["cache_key"])
            self.assertGreaterEqual(len(bundle["items"]), 1)

    def test_model_visible_context_prefers_engine(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            ctx = ModelVisibleContext(temp_dir, "sess-2", max_tokens=3000)
            ctx.record("system", "constitution", kind="instruction", pinned=True)
            ctx.record("user", "build feature")
            messages = ctx.model_messages("build feature")
            self.assertTrue(messages)
            prompt = ctx.prompt_with_cache("build feature", provider="openai")
            self.assertIn("cache_control", prompt)
            self.assertEqual(prompt["cache_control"]["stable_prefix_cache_key"], prompt["stable_prefix_cache_key"])

    def test_metrics_receipt_fields(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            metrics = ContextTurnMetrics(mission_id="mission-a", session_id="s1")
            metrics.record_model_invocation(role="executor", uncached_input_tokens=100, cached_input_tokens=20)
            metrics.record_tool_round_trip(tool_name="workspace_search", output_text="x" * 40)
            metrics.record_model_invocation(images_sent=1)
            path = metrics.write_receipt(temp_dir)
            self.assertTrue(path.exists())
            payload = path.read_text(encoding="utf-8")
            self.assertIn("model_invocations_per_task", payload)
            self.assertIn("tool_output_tokens_injected", payload)
            self.assertIn("images_sent_to_main_model", payload)

    def test_cache_control_emission_openai_and_unknown(self) -> None:
        openai = emit_prompt_cache_control(
            stable_prefix_cache_key="abc123",
            provider="openai",
        )
        self.assertTrue(openai["supported"])
        self.assertEqual(openai["provider_fields"]["prompt_cache_key"], "abc123")
        unknown = emit_prompt_cache_control(
            stable_prefix_cache_key="abc123",
            provider="minimax",
        )
        self.assertFalse(unknown["supported"])
        self.assertEqual(unknown["cache_control"]["cache_key"], "abc123")
        payload = apply_cache_control_to_payload(
            {"model": "gpt", "input": []},
            stable_prefix_cache_key="abc123",
            provider="openai",
        )
        self.assertEqual(payload["prompt_cache_key"], "abc123")

    def test_openai_adapter_as_dict_puts_prompt_cache_key_on_wire(self) -> None:
        from grant_agent.openai_adapter import build_responses_request

        plan = build_responses_request(
            objective="do work",
            model="gpt-4.1",
            tools=[],
            stable_prefix_cache_key="stable-prefix-xyz",
            provider="openai",
        )
        wire = plan.to_provider_payload()
        self.assertEqual(wire["prompt_cache_key"], "stable-prefix-xyz")
        self.assertEqual(wire["stable_prefix_cache_key"], "stable-prefix-xyz")
        self.assertIn("cache_control", wire)

    def test_prompt_with_cache_flattens_provider_fields(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            ctx = ModelVisibleContext(temp_dir, "sess-cache", max_tokens=3000)
            ctx.record("system", "policy", kind="instruction", pinned=True)
            ctx.record("user", "task")
            prompt = ctx.prompt_with_cache("task", provider="openai")
            self.assertTrue(prompt.get("prompt_cache_key"))
            self.assertEqual(
                prompt["prompt_cache_key"],
                prompt["cache_control"]["provider_fields"]["prompt_cache_key"],
            )
    def test_progressive_tools_schemas_off_by_default(self) -> None:
        surface = ProgressiveToolSurface(
            [
                ProgressiveToolSpec(
                    name="demo.echo",
                    description="Echo helper",
                    category="demo",
                    aliases=("echo",),
                    input_schema={"type": "object", "properties": {"text": {"type": "string"}}},
                )
            ]
        )
        listed = surface.list_tools()
        self.assertNotIn("inputSchema", listed[0])
        described = surface.describe("demo.echo")
        self.assertIn("inputSchema", described)
        found = surface.search("echo")
        self.assertEqual(found[0]["name"], "demo.echo")
        self.assertNotIn("inputSchema", found[0])


if __name__ == "__main__":
    unittest.main()
