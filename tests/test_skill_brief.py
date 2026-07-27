from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest
from dataclasses import asdict

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.models import LearnedSkill, SkillSource, SkillUsageRecord
from grant_agent.skill_library import SkillLibrary, load_codex_home_skill_rows
from grant_agent.skills import SkillRegistry


class SkillBriefTests(unittest.TestCase):
    def test_project_codex_skill_is_discovered_before_home_skills(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = pathlib.Path(tmp)
            control = workspace / ".agent_control"
            control.mkdir()
            (control / "workspaces.json").write_text("{}", encoding="utf-8")
            skill_path = workspace / ".codex" / "skills" / "imagegen" / "SKILL.md"
            skill_path.parent.mkdir(parents=True)
            skill_path.write_text(
                "---\nname: imagegen\ndescription: Generate a real image artifact.\n---\n\n# Image generation\n",
                encoding="utf-8",
            )

            rows = load_codex_home_skill_rows(control)

        imagegen = next(row for row in rows if row["skillId"] == "imagegen")
        self.assertEqual(imagegen["source"]["kind"], "workspace")
        self.assertEqual(imagegen["source"]["path"], str(skill_path))
        self.assertEqual(imagegen["runtimeHints"]["loadMode"], "project-skill-md")

    def test_builds_bounded_task_relevant_skill_brief(self) -> None:
        root = pathlib.Path(__file__).resolve().parents[1]
        registry = SkillRegistry(root / "config" / "skills.json")

        with tempfile.TemporaryDirectory() as tmp:
            workspace = pathlib.Path(tmp)
            control = workspace / ".agent_control"
            control.mkdir()
            (control / "user_installed_skills.json").write_text(
                json.dumps(
                    [
                        {
                            "skillId": "workspace_nas_sync",
                            "label": "Workspace NAS Sync",
                            "description": "Verify NAS copy receipts and remote sha256 hashes for mission artifacts.",
                            "permissions": ["file_read", "shell"],
                            "sourceKind": "workspace",
                            "source": {"kind": "workspace", "path": "skills/nas-sync/SKILL.md"},
                        }
                    ]
                ),
                encoding="utf-8",
            )
            (control / "learned_skills.json").write_text(
                json.dumps(
                    [
                        asdict(
                            LearnedSkill(
                                skill_id="learned_receipt_loop",
                                label="Receipt Loop",
                                description="Attach proof receipts before marking mission work complete.",
                                prompt_hint="Use when mission work needs receipts and ledger updates.",
                                source=SkillSource(kind="learned", label="Learned"),
                                confidence=0.9,
                                tags=["receipt", "ledger", "proof"],
                                permissions=["file_write"],
                            )
                        )
                    ]
                ),
                encoding="utf-8",
            )
            (control / "skill_usage.json").write_text(
                json.dumps(
                    [
                        asdict(
                            SkillUsageRecord(
                                skill_id="workspace_search",
                                label="Workspace Search",
                                step_id="step_1",
                                mission_id="mission_success",
                                helped=True,
                                source_kind="curated",
                            )
                        )
                    ]
                ),
                encoding="utf-8",
            )
            (control / "skill_feedback.json").write_text(
                json.dumps(
                    [
                        {
                            "skillId": "run_verification_suite",
                            "missionId": "mission_failed",
                            "systemLoss": 0.8,
                            "verificationFailures": ["tests were skipped"],
                            "nextAction": "repair",
                        }
                    ]
                ),
                encoding="utf-8",
            )

            library = SkillLibrary(workspace, registry)
            brief = library.build_skill_brief(
                task_brief="Search workspace, verify receipts, then sync mission artifacts to NAS",
                mission_id="mission_123",
                top_k=4,
            )

        payload = asdict(brief)
        self.assertEqual(payload["schema"], "fluxio.skill_brief.v1")
        self.assertEqual(payload["mission_id"], "mission_123")
        selected_ids = {item["skillId"] for item in payload["selected_skills"]}
        self.assertIn("workspace_search", selected_ids)
        self.assertLessEqual(len(payload["selected_skills"]), 4)
        repo_ids = {item["skillId"] for item in payload["repo_specific_skills"]}
        self.assertIn("workspace_nas_sync", repo_ids)
        self.assertIn("file_read", payload["allowed_tools"])
        self.assertTrue(any("NAS sync" in item for item in payload["forbidden_areas"]))
        self.assertTrue(any("full skill catalog" in item for item in payload["constraints"]))
        self.assertTrue(payload["relevant_examples"])
        self.assertTrue(any(item["skillId"] == "run_verification_suite" for item in payload["known_failures"]))
        self.assertTrue(any(item["missionId"] == "mission_success" for item in payload["prior_successful_recipes"]))

    def test_skill_brief_does_not_embed_full_skill_instructions(self) -> None:
        root = pathlib.Path(__file__).resolve().parents[1]
        registry = SkillRegistry(root / "config" / "skills.json")

        with tempfile.TemporaryDirectory() as tmp:
            workspace = pathlib.Path(tmp)
            control = workspace / ".agent_control"
            control.mkdir()
            long_text = "dangerously long instruction " * 200
            (control / "user_installed_skills.json").write_text(
                json.dumps(
                    [
                        {
                            "skillId": "workspace_long_skill",
                            "label": "Workspace Long Skill",
                            "description": long_text,
                            "sourceKind": "workspace",
                        }
                    ]
                ),
                encoding="utf-8",
            )

            brief = SkillLibrary(workspace, registry).build_skill_brief(
                task_brief="workspace long skill",
                top_k=3,
            )

        serialized = json.dumps(asdict(brief))
        self.assertLess(len(serialized), 8000)
        self.assertNotIn(long_text, serialized)


if __name__ == "__main__":
    unittest.main()
