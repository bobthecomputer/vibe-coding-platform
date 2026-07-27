from __future__ import annotations

import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class ServiceLauncherTests(unittest.TestCase):
    def test_nas_service_launcher_starts_backend_and_watchdog_with_opt_in_worker(self) -> None:
        script = (ROOT / "scripts" / "start_fluxio_services.sh").read_text(encoding="utf-8")

        self.assertIn('BACKEND_LAUNCHER="$(resolve_backend_launcher', script)
        self.assertIn('bash "$BACKEND_LAUNCHER"', script)
        self.assertIn("TRANSACTION_COMMITTED=0", script)
        self.assertIn("rollback_transaction()", script)
        self.assertIn("-m grant_agent.worker", script)
        self.assertIn('FLUXIO_CLUSTER_WORKER_ENABLED:-1', script)
        self.assertIn('FLUXIO_CONTROL_PROJECT_ROOT:-/volume1/Saclay/projects/vibe-coding-platform', script)
        self.assertIn('export FLUXIO_WORKSPACE_ROOT="$CONTROL_ROOT"', script)
        self.assertIn('export FLUXIO_CONTROL_PROJECT_ROOT="$CONTROL_ROOT"', script)
        self.assertIn('export FLUXIO_STATIC_ROOT="$active_release/web/dist"', script)
        self.assertIn('export FLUXIO_RUNTIME_AUTO_UPDATE="${FLUXIO_RUNTIME_AUTO_UPDATE:-0}"', script)
        self.assertIn('FLUXIO_MISSION_DISPATCH_MODE:-cluster_worker', script)
        self.assertIn('FLUXIO_MISSION_WORKER_HOST_ID:-${FLUXIO_WORKER_HOST_ID:-Sysnology}', script)
        self.assertIn('export FLUXIO_WORKER_MAX_JOBS="${FLUXIO_WORKER_MAX_JOBS:-2}"', script)
        self.assertIn('--max-jobs "$FLUXIO_WORKER_MAX_JOBS"', script)
        self.assertIn('FLUXIO_ALLOW_NAS_RUNTIME_FALLBACK:-1', script)
        self.assertIn('FLUXIO_RUNTIME_NO_OUTPUT_TIMEOUT_SECONDS:-180', script)
        self.assertIn('FLUXIO_RUNTIME_AUTH_PREFLIGHT_TIMEOUT_SECONDS:-45', script)
        self.assertIn("-m grant_agent.cli mission-watchdog", script)
        self.assertIn("--fake-running-minutes", script)
        self.assertIn('tracked_service_pid "$WORKER_PID_FILE" worker', script)
        self.assertIn('tracked_service_pid "$WATCHDOG_PID_FILE" watchdog', script)
        self.assertIn('curl --silent --show-error --fail --noproxy', script)
        self.assertIn('CUR="$(resolve_release', script)


if __name__ == "__main__":
    unittest.main()
