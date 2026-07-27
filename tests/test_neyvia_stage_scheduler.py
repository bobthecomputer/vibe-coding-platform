from __future__ import annotations

import pathlib
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.agent_delta import (
    AGENT_DELTA_SCHEMA,
    merge_agent_deltas,
    normalize_agent_delta,
    synthesize_agent_deltas,
)
from grant_agent.neyvia_stage_scheduler import (
    build_progressive_step_handler,
    default_step_handler,
    execute_neyvia_stages,
)
from grant_agent.orchestration_language import compile_neyvia_program
from grant_agent.progressive_tools import ProgressiveToolSpec, ProgressiveToolSurface


ROLLBACK_PROGRAM = r'''
NEYVIA/1
GOAL text="Repair with checkpoint rollback"
BUDGET repairs=2
LANE worker runtime=neyvia-native model=none effort=none permissions=read,write
STEP inspect lane=worker action=tool tool=workspace.search risk=read args='{"query":"x"}'
STEP check lane=worker action=checkpoint after=inspect risk=read
VERIFY first lane=worker after=check args='{"verificationScore":0.9}'
STEP fix lane=worker action=repair after=first risk=workspace_write args='{"verificationScore":0.4}'
VERIFY second lane=worker after=fix args='{"verificationScore":0.9}'
'''


def _recording_handler(log: list[str]):
    def handler(step: dict, context: dict) -> dict:
        action = str(step.get("action") or "")
        if action == "tool":
            tool = str(step.get("tool") or "")
            log.append(tool)
            return {"ok": True, "summary": f"ran {tool}", "metadata": {"tool": tool}}
        return default_step_handler(step, context)

    return handler


class StageSchedulerTests(unittest.TestCase):
    def test_executes_compiled_stages_and_writes_receipt(self) -> None:
        source = r'''
NEYVIA/1
GOAL text="Simple stage run"
LANE worker runtime=neyvia-native model=none effort=none permissions=read
STEP inspect lane=worker action=tool tool=workspace.search risk=read args='{"query":"demo"}'
VERIFY check lane=worker after=inspect args='{"verificationScore":1.0}'
'''
        with tempfile.TemporaryDirectory() as temp_dir:
            plan = compile_neyvia_program(source)
            log: list[str] = []
            receipt = execute_neyvia_stages(
                temp_dir,
                plan,
                mission_id="stage-smoke",
                step_handler=_recording_handler(log),
            )
            self.assertTrue(receipt["ok"])
            self.assertEqual(receipt["planHash"], plan["planHash"])
            self.assertEqual(receipt["completedStepIds"], ["inspect", "check"])
            self.assertEqual(log, ["workspace.search"])
            self.assertTrue(pathlib.Path(receipt["receiptPath"]).exists())
            self.assertEqual(receipt["ultraCompetingCandidates"]["enabled"], False)

    def test_repair_score_regression_writes_rollback_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            receipt = execute_neyvia_stages(
                temp_dir,
                ROLLBACK_PROGRAM,
                mission_id="rollback-smoke",
                step_handler=_recording_handler([]),
            )
            self.assertTrue(receipt["ok"])
            self.assertGreaterEqual(len(receipt["rollbacks"]), 1)
            rollback = receipt["rollbacks"][0]
            self.assertEqual(rollback["reason"], "repair_decreased_verification_score")
            self.assertTrue(pathlib.Path(rollback["receiptPath"]).exists())
            self.assertAlmostEqual(float(receipt["bestVerificationScore"]), 0.9)
            rolled = [item for item in receipt["outcomes"] if item.get("rolled_back")]
            self.assertTrue(rolled)

    def test_progressive_step_handler_routes_ui_and_gates_mutations(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            surface = ProgressiveToolSurface()
            surface.register(
                ProgressiveToolSpec(
                    name="demo.echo",
                    description="Echo",
                    category="demo",
                    input_schema={"type": "object", "properties": {"text": {"type": "string"}}},
                    annotations={"readOnlyHint": True},
                ),
                handler=lambda args: {"ok": True, "echo": args.get("text")},
            )
            surface.register(
                ProgressiveToolSpec(
                    name="demo.write",
                    description="Write",
                    category="demo",
                    input_schema={"type": "object", "properties": {"note": {"type": "string"}}},
                    annotations={"readOnlyHint": False, "requiresApproval": True},
                ),
                handler=lambda args: {"ok": True, "written": args.get("note")},
            )
            handler = build_progressive_step_handler(temp_dir, progressive=surface)

            ok = handler(
                {"step_id": "a", "action": "tool", "tool": "demo.echo", "risk": "read", "arguments": {"text": "hi"}},
                {},
            )
            self.assertTrue(ok["ok"])
            self.assertEqual(ok["metadata"]["routed"], "progressive")

            blocked = handler(
                {
                    "step_id": "b",
                    "action": "tool",
                    "tool": "demo.write",
                    "risk": "workspace_write",
                    "arguments": {"note": "x"},
                },
                {},
            )
            self.assertFalse(blocked["ok"])
            self.assertTrue(blocked["metadata"].get("approval_required"))

            allowed = handler(
                {
                    "step_id": "c",
                    "action": "tool",
                    "tool": "demo.write",
                    "risk": "workspace_write",
                    "arguments": {"note": "x"},
                },
                {"approved": True},
            )
            self.assertTrue(allowed["ok"])

    def test_parallel_safe_stage_runs_concurrently_with_deterministic_merge(self) -> None:
        source = r'''
NEYVIA/1
GOAL text="Parallel tools"
LANE worker runtime=neyvia-native model=none effort=none permissions=read
STEP a lane=worker action=tool tool=demo.slow_a risk=read
STEP b lane=worker action=tool tool=demo.slow_b risk=read
'''
        barrier = threading.Barrier(2)
        started: list[str] = []
        lock = threading.Lock()

        def make_handler(name: str, delay: float):
            def _handler(args: dict) -> dict:
                with lock:
                    started.append(name)
                barrier.wait(timeout=2)
                time.sleep(delay)
                return {"ok": True, "name": name}

            return _handler

        with tempfile.TemporaryDirectory() as temp_dir:
            surface = ProgressiveToolSurface()
            surface.register(
                ProgressiveToolSpec(name="demo.slow_a", description="A", category="demo"),
                handler=make_handler("a", 0.05),
            )
            surface.register(
                ProgressiveToolSpec(name="demo.slow_b", description="B", category="demo"),
                handler=make_handler("b", 0.01),
            )
            plan = compile_neyvia_program(source)
            # Ensure compiler marked the independent pair as parallelSafe.
            self.assertTrue(any(stage.get("parallelSafe") for stage in plan["executionStages"]))
            receipt = execute_neyvia_stages(
                temp_dir,
                plan,
                mission_id="parallel-smoke",
                step_handler=build_progressive_step_handler(temp_dir, progressive=surface),
            )
            self.assertTrue(receipt["ok"])
            self.assertGreaterEqual(int(receipt.get("parallelStagesRun") or 0), 1)
            self.assertEqual(receipt["completedStepIds"], ["a", "b"])
            outcome_ids = [item["step_id"] for item in receipt["outcomes"]]
            self.assertEqual(outcome_ids, ["a", "b"])
            # Both handlers observed the barrier → they overlapped.
            self.assertEqual(sorted(started), ["a", "b"])


class AgentDeltaTests(unittest.TestCase):
    def test_normalize_and_merge_deltas(self) -> None:
        left = normalize_agent_delta(
            {
                "claims": [{"id": "c1", "text": "API stable"}],
                "evidence": [{"id": "e1", "path": "proof/a.json"}],
            }
        )
        right = normalize_agent_delta(
            {
                "claims": [{"id": "c1", "text": "API stable v2"}],
                "artifacts": [{"path": "dist/app.zip"}],
                "blockers": [{"text": "needs review"}],
            }
        )
        merged = merge_agent_deltas(left, right)
        self.assertEqual(merged.claims[0]["text"], "API stable v2")
        self.assertEqual(len(merged.evidence), 1)
        self.assertEqual(len(merged.artifacts), 1)
        self.assertEqual(len(merged.blockers), 1)
        self.assertEqual(merged.schema, AGENT_DELTA_SCHEMA)

    def test_synthesis_prefers_deltas_not_transcripts(self) -> None:
        nodes = [
            {
                "nodeId": "a",
                "resultSummary": {
                    "schema": AGENT_DELTA_SCHEMA,
                    "delta": {
                        "claims": [{"id": "c1", "text": "pass"}],
                        "evidence": [{"id": "e1", "text": "tests green"}],
                    },
                },
                "transcript": "THIS SHOULD NEVER BE MERGED " * 50,
            },
            {
                "nodeId": "b",
                "resultSummary": {
                    "schema": AGENT_DELTA_SCHEMA,
                    "delta": {
                        "conflicts": [{"text": "scope overlap"}],
                    },
                },
            },
        ]
        synthesis = synthesize_agent_deltas(nodes, recommendation="Prefer A")
        self.assertFalse(synthesis["transcriptsIncluded"])
        self.assertEqual(synthesis["status"], "conflicted")
        self.assertEqual(synthesis["ultraCompetingCandidates"]["enabled"], False)
        self.assertIn("a", synthesis["byNode"])
        self.assertEqual(synthesis["merged"]["claims"][0]["text"], "pass")


if __name__ == "__main__":
    unittest.main()
