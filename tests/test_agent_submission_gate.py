from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from grant_agent.agent_submission_gate import SCHEMA, validate_receipt


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class AgentSubmissionGateTests(unittest.TestCase):
    def _workspace(self) -> tuple[tempfile.TemporaryDirectory[str], Path, str]:
        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name)
        (root / "src").mkdir()
        source = root / "src" / "mesh.py"
        source.write_text("before\n", encoding="utf-8")
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        subprocess.run(["git", "-C", str(root), "add", "."], check=True)
        subprocess.run(["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "baseline"], check=True)
        baseline = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
        source.write_text("after\n", encoding="utf-8")
        return temporary, root, baseline

    def _receipt(self, root: Path, baseline: str) -> dict[str, object]:
        source = root / "src" / "mesh.py"
        before = hashlib.sha256(b"before\n").hexdigest()
        proof = root / "proof.json"
        proof.write_text(json.dumps({"sourceHashes": {"src/mesh.py": digest(source)}}), encoding="utf-8")
        return {
            "schema": SCHEMA,
            "agent": "grok-4.5",
            "phase": "1",
            "lane": "mesh",
            "baseline": {"commit": baseline},
            "allowedFiles": ["src/**", "proof.json"],
            "forbiddenFiles": [".agent_control/**"],
            "changedFiles": [
                {"path": "src/mesh.py", "changeType": "modified", "beforeSha256": before, "afterSha256": digest(source)},
                {"path": "proof.json", "changeType": "added", "beforeSha256": None, "afterSha256": digest(proof)},
            ],
            "commands": [{"command": "pytest tests/test_mesh.py", "exitCode": 0, "result": {"passed": 2, "failed": 0, "skipped": 0}}],
            "proofs": [{"path": "proof.json", "sha256": digest(proof), "kind": "local", "sourceHashes": {"src/mesh.py": digest(source)}}],
            "blockers": [],
            "claims": {"live": {"claimed": False}, "physicalDevice": {"claimed": False}},
            "summary": {"changedFiles": 2, "proofFiles": 1, "commandCount": 1},
        }

    def test_accepts_receipt_bound_to_current_source_and_baseline(self) -> None:
        temporary, root, baseline = self._workspace()
        with temporary:
            receipt = self._receipt(root, baseline)
            result = validate_receipt(receipt, root=root, phase_policy={"1": {"allowedFiles": ["src/**", "proof.json"], "forbiddenFiles": []}})
            self.assertTrue(result.ok, result.errors)
            self.assertEqual(result.checked_files, 2)
            self.assertEqual(result.checked_proofs, 1)

    def test_rejects_hash_drift_missing_files_and_out_of_phase_files(self) -> None:
        temporary, root, baseline = self._workspace()
        with temporary:
            receipt = self._receipt(root, baseline)
            (root / "src" / "mesh.py").write_text("drift\n", encoding="utf-8")
            receipt["changedFiles"].append({"path": "src/missing.py", "changeType": "added", "beforeSha256": None, "afterSha256": "0" * 64})  # type: ignore[index]
            receipt["summary"]["changedFiles"] = 3  # type: ignore[index]
            result = validate_receipt(receipt, root=root, phase_policy={"1": {"allowedFiles": ["src/other/**"], "forbiddenFiles": []}})
            self.assertFalse(result.ok)
            self.assertTrue(any("hash drift" in error for error in result.errors))
            self.assertTrue(any("missing" in error for error in result.errors))
            self.assertTrue(any("out-of-phase" in error for error in result.errors))

    def test_rejects_stale_nested_proofs_contradictory_counts_and_unproven_claims(self) -> None:
        temporary, root, baseline = self._workspace()
        with temporary:
            receipt = self._receipt(root, baseline)
            proof = root / "proof.json"
            proof.write_text(json.dumps({"nested": {"sourceHashes": {"src/mesh.py": "f" * 64}}}), encoding="utf-8")
            receipt["proofs"][0]["sha256"] = digest(proof)  # type: ignore[index]
            receipt["claims"]["live"]["claimed"] = True  # type: ignore[index]
            receipt["summary"]["proofFiles"] = 7  # type: ignore[index]
            result = validate_receipt(receipt, root=root)
            self.assertFalse(result.ok)
            self.assertTrue(any("stale nested" in error for error in result.errors))
            self.assertTrue(any("unproven live" in error for error in result.errors))
            self.assertTrue(any("contradicts" in error for error in result.errors))

    def test_rejects_forbidden_file_unstable_before_hash_and_command_contradiction(self) -> None:
        temporary, root, baseline = self._workspace()
        with temporary:
            receipt = self._receipt(root, baseline)
            receipt["changedFiles"][0]["path"] = "proof.json"  # type: ignore[index]
            receipt["changedFiles"][0]["beforeSha256"] = "a" * 64  # type: ignore[index]
            receipt["changedFiles"][0]["afterSha256"] = digest(root / "proof.json")  # type: ignore[index]
            receipt["allowedFiles"] = ["**"]
            receipt["forbiddenFiles"] = ["proof.json"]
            receipt["commands"][0]["result"]["failed"] = 1  # type: ignore[index]
            result = validate_receipt(receipt, root=root)
            self.assertFalse(result.ok)
            self.assertTrue(any("forbidden" in error for error in result.errors))
            self.assertTrue(any("unstable" in error for error in result.errors))
            self.assertTrue(any("zero exit" in error for error in result.errors))

    def test_accepts_deleted_file_and_requires_the_exact_in_scope_git_delta(self) -> None:
        temporary, root, baseline = self._workspace()
        with temporary:
            receipt = self._receipt(root, baseline)
            deleted = root / "src" / "old.py"
            deleted.write_text("old\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(root), "add", "src/old.py"], check=True)
            subprocess.run(["git", "-C", str(root), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "old file"], check=True)
            baseline = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
            (root / "src" / "mesh.py").write_text("after again\n", encoding="utf-8")
            deleted.unlink()
            receipt = self._receipt(root, baseline)
            receipt["changedFiles"][0]["beforeSha256"] = hashlib.sha256(b"before\n").hexdigest()  # type: ignore[index]
            receipt["changedFiles"][0]["afterSha256"] = digest(root / "src" / "mesh.py")  # type: ignore[index]
            receipt["proofs"][0]["sourceHashes"]["src/mesh.py"] = digest(root / "src" / "mesh.py")  # type: ignore[index]
            (root / "proof.json").write_text(json.dumps({"sourceHashes": {"src/mesh.py": digest(root / "src" / "mesh.py")}}), encoding="utf-8")
            receipt["proofs"][0]["sha256"] = digest(root / "proof.json")  # type: ignore[index]
            receipt["changedFiles"][1]["afterSha256"] = digest(root / "proof.json")  # type: ignore[index]
            receipt["changedFiles"].append({"path": "src/old.py", "changeType": "deleted", "beforeSha256": hashlib.sha256(b"old\n").hexdigest(), "afterSha256": None})  # type: ignore[index]
            receipt["summary"]["changedFiles"] = 3  # type: ignore[index]
            result = validate_receipt(receipt, root=root)
            self.assertTrue(result.ok, result.errors)
            (root / "src" / "extra.py").write_text("omitted\n", encoding="utf-8")
            result = validate_receipt(receipt, root=root)
            self.assertFalse(result.ok)
            self.assertTrue(any("in-scope Git diff" in error for error in result.errors))

    def test_rejects_secret_like_receipt_material_without_echoing_it(self) -> None:
        temporary, root, baseline = self._workspace()
        with temporary:
            receipt = self._receipt(root, baseline)
            secret = "sk-DO_NOT_ECHO_1234567890abcdef"
            receipt["agent"] = secret
            result = validate_receipt(receipt, root=root)
            self.assertFalse(result.ok)
            self.assertEqual(result.errors, ("receipt contains secret-like key or value",))
            self.assertNotIn(secret, " ".join(result.errors))


if __name__ == "__main__":
    unittest.main()
