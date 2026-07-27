from __future__ import annotations

import pathlib
import subprocess
import sys


def test_package_exports_are_lazy_and_backwards_compatible() -> None:
    root = pathlib.Path(__file__).resolve().parents[1]
    code = "\n".join(
        [
            "import sys",
            "import grant_agent",
            "assert 'grant_agent.engine' not in sys.modules",
            "from grant_agent import AutonomousEngine, CapabilityService",
            "assert AutonomousEngine.__name__ == 'AutonomousEngine'",
            "assert CapabilityService.__name__ == 'CapabilityService'",
            "assert 'grant_agent.engine' in sys.modules",
            "assert 'grant_agent.capability_service' in sys.modules",
        ]
    )
    completed = subprocess.run(
        [sys.executable, "-c", code],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
