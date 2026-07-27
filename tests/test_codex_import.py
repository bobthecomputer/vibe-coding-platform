from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.codex_import import CodexAssetImporter, load_latest_codex_import_rows
from grant_agent.mission_control import ControlRoomStore
from grant_agent.skill_library import SkillLibrary
from grant_agent.skills import SkillRegistry


class CodexImportTests(unittest.TestCase):
    def _fixture(self, root: pathlib.Path) -> pathlib.Path:
        codex = root / "codex-home"
        skill = codex / "skills" / "useful-skill"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(
            "---\nname: useful-skill\ndescription: Verify runtime receipts.\n---\n# Useful\n",
            encoding="utf-8",
        )
        (skill / "references").mkdir()
        (skill / "references" / "guide.md").write_text("Safe guide", encoding="utf-8")
        (skill / "secret-token.txt").write_text("sk-thismustneverbeimported123456789", encoding="utf-8")
        system = codex / "skills" / ".system" / "core"
        system.mkdir(parents=True)
        (system / "SKILL.md").write_text("---\nname: core\ndescription: Core\n---\n", encoding="utf-8")
        plugin = codex / "plugins" / "cache" / "market" / "demo" / "1.0.0"
        (plugin / ".codex-plugin").mkdir(parents=True)
        (plugin / ".codex-plugin" / "plugin.json").write_text(
            json.dumps({"name": "demo", "version": "1.0.0", "skills": "./skills/"}),
            encoding="utf-8",
        )
        plugin_skill = plugin / "skills" / "plugin-skill"
        plugin_skill.mkdir(parents=True)
        (plugin_skill / "SKILL.md").write_text(
            "---\nname: plugin-skill\ndescription: Plugin workflow.\n---\n",
            encoding="utf-8",
        )
        (codex / "AGENTS.md").write_text("Use focused tests.", encoding="utf-8")
        (codex / "auth.json").write_text('{"token":"never-copy"}', encoding="utf-8")
        (codex / "config.toml").write_text(
            'model = "gpt-5.6-sol"\napproval_policy = "never"\n'
            '[plugins."demo@market"]\nenabled = true\n'
            '[mcp_servers.private]\ncommand = "secret-command"\n'
            '[mcp_servers.private.env]\nAPI_KEY = "never-copy"\n',
            encoding="utf-8",
        )
        return codex

    def test_audit_redacts_config_and_classifies_assets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            codex = self._fixture(base)
            workspace = base / "workspace"
            workspace.mkdir()
            audit = CodexAssetImporter(workspace, codex).audit()

        self.assertEqual(audit["counts"]["personalSkills"], 1)
        self.assertEqual(audit["counts"]["systemSkills"], 1)
        self.assertEqual(audit["counts"]["enabledPlugins"], 1)
        self.assertEqual(audit["safeConfig"]["mcpServers"][0]["name"], "private")
        serialized = json.dumps(audit)
        self.assertNotIn("never-copy", serialized)
        self.assertNotIn("secret-command", serialized)

    def test_import_copies_safe_personal_skills_and_links_plugin_skills(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            codex = self._fixture(base)
            workspace = base / "workspace"
            workspace.mkdir()
            receipt = CodexAssetImporter(workspace, codex).import_assets()
            rows = load_latest_codex_import_rows(workspace / ".agent_control")
            catalog = json.loads(pathlib.Path(receipt["catalogPath"]).read_text(encoding="utf-8"))
            imported = next(item for item in rows if item["originType"] == "codex_import")
            imported_path_exists = pathlib.Path(imported["source"]["path"]).exists()
            registry = SkillRegistry(pathlib.Path(__file__).resolve().parents[1] / "config" / "skills.json")
            library_catalog = SkillLibrary(workspace, registry).build_catalog()
            fast_catalog = ControlRoomStore(workspace)._fast_summary_skill_catalog_payload()

        self.assertEqual(receipt["importedSkillCount"], 1)
        self.assertEqual(receipt["linkedPluginSkillCount"], 1)
        self.assertFalse(receipt["secretsImported"])
        self.assertTrue(any(item["reason"] == "sensitive_filename" for item in catalog["skippedFiles"]))
        self.assertEqual({item["originType"] for item in rows}, {"codex_import", "codex_plugin_link"})
        self.assertFalse(imported["enabled"])
        self.assertTrue(imported_path_exists)
        self.assertEqual(library_catalog["codexImportSummary"]["personalSkillCount"], 1)
        self.assertEqual(library_catalog["codexImportSummary"]["linkedPluginSkillCount"], 1)
        self.assertTrue(library_catalog["codexImportSummary"]["progressiveDisclosure"])
        self.assertEqual(fast_catalog["codexImportSummary"]["personalSkillCount"], 1)
        self.assertEqual(fast_catalog["codexImportSummary"]["linkedPluginSkillCount"], 1)
        self.assertEqual(
            [item["originType"] for item in fast_catalog["userInstalledSkills"]],
            ["codex_import", "codex_plugin_link"],
        )


if __name__ == "__main__":
    unittest.main()
