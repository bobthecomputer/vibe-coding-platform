from __future__ import annotations

import ast
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class WindowsHiddenProcessContractTests(unittest.TestCase):
    def test_taskkill_calls_cannot_open_a_console_window(self) -> None:
        missing: list[str] = []

        paths = [
            *sorted((ROOT / "src" / "grant_agent").glob("*.py")),
            *sorted((ROOT / "scripts").glob("*.py")),
        ]
        for path in paths:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                if not node.args or not isinstance(node.args[0], (ast.List, ast.Tuple)):
                    continue
                command = node.args[0].elts
                if not command or not isinstance(command[0], ast.Constant):
                    continue
                if str(command[0].value).lower() != "taskkill":
                    continue
                has_hidden_kwargs = any(
                    keyword.arg is None
                    and isinstance(keyword.value, ast.Call)
                    and isinstance(keyword.value.func, ast.Name)
                    and keyword.value.func.id == "hidden_windows_subprocess_kwargs"
                    for keyword in node.keywords
                )
                if not has_hidden_kwargs:
                    missing.append(f"{path.relative_to(ROOT)}:{node.lineno}")

        self.assertFalse(
            missing,
            "Windows taskkill calls must use hidden_windows_subprocess_kwargs(): "
            + ", ".join(missing),
        )


if __name__ == "__main__":
    unittest.main()
