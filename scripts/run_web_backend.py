from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
RUNTIME_IMPORTS = ("blake3", "cryptography", "ddgs", "jsonschema")
UV_RELAUNCH_GUARD = "NEYVIA_UV_RUNTIME_ACTIVE"


def _missing_runtime_imports() -> list[str]:
    return [name for name in RUNTIME_IMPORTS if importlib.util.find_spec(name) is None]


def _run() -> int:
    missing = _missing_runtime_imports()
    if missing:
        uv = shutil.which("uv")
        if uv and os.environ.get(UV_RELAUNCH_GUARD) != "1":
            env = os.environ.copy()
            env[UV_RELAUNCH_GUARD] = "1"
            return subprocess.run(
                [uv, "run", "python", str(Path(__file__).resolve()), *sys.argv[1:]],
                cwd=ROOT,
                env=env,
                check=False,
            ).returncode
        print(
            "Neyvia cannot start because its Python runtime is incomplete "
            f"(missing: {', '.join(missing)}). Install the project dependencies "
            "with `uv sync`, then start Neyvia again.",
            file=sys.stderr,
        )
        return 1

    if str(SRC) not in sys.path:
        sys.path.insert(0, str(SRC))
    from grant_agent.web_backend import main

    return main()


if __name__ == "__main__":
    raise SystemExit(_run())
