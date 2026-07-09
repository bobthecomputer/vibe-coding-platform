from __future__ import annotations

import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from grant_agent.platform_config import PlatformConfig


class PlatformConfigTests(unittest.TestCase):
    def test_env_overrides_define_nas_project_roots(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            with mock.patch.dict(
                os.environ,
                {
                    "FLUXIO_NAS_VOLUME_ROOT": "/srv/nas",
                    "FLUXIO_NAS_PROJECT_NAME": "custom-app",
                    "FLUXIO_WINDOWS_NAS_VOLUME_MIRROR": "D:/nas",
                },
            ):
                config = PlatformConfig.from_env(root)

            self.assertEqual(str(config.nas_projects_root).replace("\\", "/"), "/srv/nas/projects")
            self.assertEqual(str(config.nas_project_root).replace("\\", "/"), "/srv/nas/projects/custom-app")
            self.assertEqual(
                str(config.windows_nas_project_root).replace("\\", "/"),
                "D:/nas/projects/custom-app",
            )

    def test_path_candidates_include_workspace_relative_remote_project_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = pathlib.Path(temp_dir)
            with mock.patch.dict(
                os.environ,
                {
                    "FLUXIO_NAS_VOLUME_ROOT": "/srv/nas",
                    "FLUXIO_NAS_PROJECT_NAME": "custom-app",
                    "FLUXIO_WINDOWS_NAS_VOLUME_MIRROR": "D:/nas",
                },
            ):
                config = PlatformConfig.from_env(root)
                candidates = [
                    str(item).replace("\\", "/")
                    for item in config.path_candidates(
                        "/srv/nas/projects/custom-app/.agent_control/runtime_sessions/delegate.json"
                    )
                ]

            self.assertIn(
                str(root / ".agent_control" / "runtime_sessions" / "delegate.json").replace("\\", "/"),
                candidates,
            )
            self.assertIn(
                "D:/nas/projects/custom-app/.agent_control/runtime_sessions/delegate.json",
                candidates,
            )

    def test_coerce_path_recovers_embedded_windows_path_for_posix(self) -> None:
        config = PlatformConfig.from_env(".")

        coerced = config.coerce_path(
            "/tmp/mirror/C:\\volume1\\Saclay\\projects\\vibe-coding-platform",
            posix=True,
        )

        self.assertEqual(
            str(coerced).replace("\\", "/"),
            "/mnt/c/volume1/Saclay/projects/vibe-coding-platform",
        )


if __name__ == "__main__":
    unittest.main()
