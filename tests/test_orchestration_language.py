from __future__ import annotations

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.orchestration_language import NeyviaLanguageError, compile_neyvia_program


PROGRAM = r'''
NEYVIA/1
GOAL text="Implement reconnect support with proof"
BUDGET context=200000 reserve=12000 wall=3600 repairs=2
LANE planner runtime=codex model=gpt-5.6-sol effort=low permissions=read,search
LANE executor runtime=hermes model=gpt-5.6-sol effort=low permissions=read,write,shell
LANE verifier runtime=codex model=gpt-5.6-luna effort=xhigh permissions=read,shell,browser
STEP inspect lane=planner action=tool tool=workspace.search risk=read args='{"query":"reconnect"}' output=evidence.json
STEP implement lane=executor action=runtime after=inspect risk=workspace_write output=patch.diff accept="AC-1"
VERIFY test lane=verifier after=implement command="pytest tests/reconnect -q" output=test.log
STOP when="all acceptance criteria pass"
'''


class OrchestrationLanguageTests(unittest.TestCase):
    def test_compiles_typed_stages_permissions_and_hash(self) -> None:
        plan = compile_neyvia_program(PROGRAM)

        self.assertEqual(plan["schema"], "neyvia.orchestration_plan.v1")
        self.assertEqual(plan["executionStages"][0]["stepIds"], ["inspect"])
        self.assertEqual(plan["executionStages"][2]["stepIds"], ["test"])
        self.assertEqual(plan["steps"][1]["permissionEnvelope"]["mutability"], "workspace_write")
        self.assertTrue(plan["steps"][2]["proofRequired"])
        self.assertEqual(len(plan["planHash"]), 64)
        self.assertLess(plan["estimatedPlanTokens"], 1000)

    def test_rejects_dependency_cycles_before_execution(self) -> None:
        source = r'''
NEYVIA/1
GOAL text="Reject cycles"
LANE worker runtime=codex model=gpt-5.6-sol effort=low permissions=read
STEP first lane=worker action=runtime after=second risk=read
STEP second lane=worker action=runtime after=first risk=read
'''
        with self.assertRaisesRegex(NeyviaLanguageError, "cycle"):
            compile_neyvia_program(source)

    def test_external_writes_require_approval(self) -> None:
        source = r'''
NEYVIA/1
GOAL text="Send artifact"
LANE worker runtime=neyvia-native model=none effort=none permissions=nas.send
STEP send lane=worker action=tool tool=nas.message.send risk=external_write args='{"recipient":"nas","message":"done"}'
'''
        plan = compile_neyvia_program(source)
        self.assertTrue(plan["steps"][0]["permissionEnvelope"]["approvalRequired"])


if __name__ == "__main__":
    unittest.main()
