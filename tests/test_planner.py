import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.planner import build_docs_first_plan, build_docs_first_plan_receipt
from grant_agent.skill_library import SkillLibrary
from grant_agent.skills import SkillRegistry


class PlannerTests(unittest.TestCase):
    def test_execute_first_objective_starts_with_product_implementation(self) -> None:
        plan = build_docs_first_plan(
            "EXECUTE FIRST, NO PREFLIGHT TESTS. First action must edit product files.",
            docs=["docs/LIVE_UI_DEVELOPMENT.md"],
        )

        self.assertEqual(
            plan.plan_steps[0],
            "Implement smallest vertical slice in product files",
        )
        self.assertNotIn("Review referenced docs", plan.plan_steps[0])

    def test_docs_first_planner_produces_compact_plan_receipt(self) -> None:
        receipt = build_docs_first_plan_receipt(
            objective="Implement receipt-backed overnight planning.",
            docs=["A" * 1000],
            mission_id="mission_2",
            mission_run_id="run_mission_2_001",
            host="Codex2",
            runtime="codex",
            workspace="C:/Users/paul/projects/vibe-coding-platform",
            file_scope=["src/grant_agent/planner.py"],
            selected_skills=["fluxio-workbench-studio"],
            forbidden_paths=[".agent_control/secrets"],
            expected_changed_files=["src/grant_agent/planner.py"],
            expected_artifacts=[".agent_control/mission_runs/mission_2/receipts/plan.json"],
        )

        self.assertEqual(receipt.schema, "fluxio.plan_receipt.v1")
        self.assertEqual(receipt.phase, "planner")
        self.assertEqual(receipt.status, "planned")
        self.assertEqual(receipt.mission_id, "mission_2")
        self.assertEqual(receipt.mission_run_id, "run_mission_2_001")
        self.assertEqual(receipt.goal_restatement, "Implement receipt-backed overnight planning.")
        self.assertTrue(receipt.tasks)
        self.assertTrue(all(set(task) == {"id", "title", "status"} for task in receipt.tasks))
        self.assertEqual(receipt.file_scope, ["src/grant_agent/planner.py"])
        self.assertEqual(receipt.selected_skills, ["fluxio-workbench-studio"])
        self.assertEqual(receipt.verification_ladder[-1], "Handoff packet includes unresolved risks and next actions")
        self.assertTrue(receipt.inputs["docsTruncated"])
        self.assertNotIn("A" * 100, str(receipt.inputs))
        self.assertEqual(
            receipt.next_action,
            "Executor should consume this compact PlanReceipt plus current workspace facts.",
        )

    def test_plan_receipt_caps_large_lists_for_context_efficiency(self) -> None:
        receipt = build_docs_first_plan_receipt(
            objective="Review current state.",
            docs=[],
            mission_id="mission_3",
            host="Sysnology",
            runtime="hermes",
            workspace="/volume1/Saclay/projects/vibe-coding-platform",
            file_scope=[f"file_{index}.py" for index in range(100)],
            selected_skills=[f"skill_{index}" for index in range(40)],
            forbidden_paths=[f"forbidden_{index}" for index in range(60)],
        )

        self.assertEqual(receipt.risk_level, "low")
        self.assertEqual(len(receipt.file_scope), 80)
        self.assertEqual(len(receipt.selected_skills), 24)
        self.assertEqual(len(receipt.forbidden_paths), 40)
        self.assertLessEqual(max(len(task["title"]) for task in receipt.tasks), 160)

    def test_plan_receipt_selects_skills_from_skill_brief(self) -> None:
        root = pathlib.Path(__file__).resolve().parents[1]
        registry = SkillRegistry(root / "config" / "skills.json")
        skill_brief = SkillLibrary(root, registry).build_skill_brief(
            task_brief="Search the workspace and run verification for a planner change.",
            mission_id="mission_skill_brief",
            top_k=3,
        )

        receipt = build_docs_first_plan_receipt(
            objective="Search the workspace and run verification for a planner change.",
            docs=[],
            mission_id="mission_skill_brief",
            host="Codex2",
            runtime="codex",
            workspace=str(root),
            skill_brief=skill_brief,
        )

        expected_ids = [item["skillId"] for item in skill_brief.selected_skills]
        self.assertEqual(receipt.selected_skills, expected_ids)
        self.assertEqual(receipt.inputs["skillBriefId"], skill_brief.brief_id)
        self.assertEqual(receipt.inputs["skillBriefSchema"], "fluxio.skill_brief.v1")

    def test_manual_selected_skills_override_skill_brief(self) -> None:
        receipt = build_docs_first_plan_receipt(
            objective="Review current state.",
            docs=[],
            mission_id="mission_manual_skills",
            host="Codex2",
            runtime="codex",
            workspace="C:/workspace",
            skill_brief={
                "schema": "fluxio.skill_brief.v1",
                "brief_id": "brief_1",
                "selected_skills": [{"skillId": "workspace_search"}],
            },
            selected_skills=["manual_skill"],
        )

        self.assertEqual(receipt.selected_skills, ["manual_skill"])

    def test_docs_first_planner_produces_compact_plan_receipt(self) -> None:
        receipt = build_docs_first_plan_receipt(
            objective="Implement receipt-backed overnight planning.",
            docs=["A" * 1000],
            mission_id="mission_2",
            mission_run_id="run_mission_2_001",
            host="Codex2",
            runtime="codex",
            workspace="C:/Users/paul/projects/vibe-coding-platform",
            file_scope=["src/grant_agent/planner.py"],
            selected_skills=["fluxio-workbench-studio"],
            forbidden_paths=[".agent_control/secrets"],
            expected_changed_files=["src/grant_agent/planner.py"],
            expected_artifacts=[".agent_control/mission_runs/mission_2/receipts/plan.json"],
        )

        self.assertEqual(receipt.schema, "fluxio.plan_receipt.v1")
        self.assertEqual(receipt.phase, "planner")
        self.assertEqual(receipt.status, "planned")
        self.assertEqual(receipt.mission_id, "mission_2")
        self.assertEqual(receipt.mission_run_id, "run_mission_2_001")
        self.assertEqual(receipt.goal_restatement, "Implement receipt-backed overnight planning.")
        self.assertTrue(receipt.tasks)
        self.assertTrue(all(set(task) == {"id", "title", "status"} for task in receipt.tasks))
        self.assertEqual(receipt.file_scope, ["src/grant_agent/planner.py"])
        self.assertEqual(receipt.selected_skills, ["fluxio-workbench-studio"])
        self.assertEqual(receipt.verification_ladder[-1], "Handoff packet includes unresolved risks and next actions")
        self.assertTrue(receipt.inputs["docsTruncated"])
        self.assertNotIn("A" * 100, str(receipt.inputs))
        self.assertEqual(
            receipt.next_action,
            "Executor should consume this compact PlanReceipt plus current workspace facts.",
        )

    def test_plan_receipt_caps_large_lists_for_context_efficiency(self) -> None:
        receipt = build_docs_first_plan_receipt(
            objective="Review current state.",
            docs=[],
            mission_id="mission_3",
            host="Sysnology",
            runtime="hermes",
            workspace="/volume1/Saclay/projects/vibe-coding-platform",
            file_scope=[f"file_{index}.py" for index in range(100)],
            selected_skills=[f"skill_{index}" for index in range(40)],
            forbidden_paths=[f"forbidden_{index}" for index in range(60)],
        )

        self.assertEqual(receipt.risk_level, "low")
        self.assertEqual(len(receipt.file_scope), 80)
        self.assertEqual(len(receipt.selected_skills), 24)
        self.assertEqual(len(receipt.forbidden_paths), 40)
        self.assertLessEqual(max(len(task["title"]) for task in receipt.tasks), 160)

    def test_plan_receipt_selects_skills_from_skill_brief(self) -> None:
        root = pathlib.Path(__file__).resolve().parents[1]
        registry = SkillRegistry(root / "config" / "skills.json")
        skill_brief = SkillLibrary(root, registry).build_skill_brief(
            task_brief="Search the workspace and run verification for a planner change.",
            mission_id="mission_skill_brief",
            top_k=3,
        )

        receipt = build_docs_first_plan_receipt(
            objective="Search the workspace and run verification for a planner change.",
            docs=[],
            mission_id="mission_skill_brief",
            host="Codex2",
            runtime="codex",
            workspace=str(root),
            skill_brief=skill_brief,
        )

        expected_ids = [item["skillId"] for item in skill_brief.selected_skills]
        self.assertEqual(receipt.selected_skills, expected_ids)
        self.assertEqual(receipt.inputs["skillBriefId"], skill_brief.brief_id)
        self.assertEqual(receipt.inputs["skillBriefSchema"], "fluxio.skill_brief.v1")

    def test_manual_selected_skills_override_skill_brief(self) -> None:
        receipt = build_docs_first_plan_receipt(
            objective="Review current state.",
            docs=[],
            mission_id="mission_manual_skills",
            host="Codex2",
            runtime="codex",
            workspace="C:/workspace",
            skill_brief={
                "schema": "fluxio.skill_brief.v1",
                "brief_id": "brief_1",
                "selected_skills": [{"skillId": "workspace_search"}],
            },
            selected_skills=["manual_skill"],
        )

        self.assertEqual(receipt.selected_skills, ["manual_skill"])


if __name__ == "__main__":
    unittest.main()
