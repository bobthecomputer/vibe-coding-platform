from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from grant_agent import cluster
from grant_agent.cli import build_parser


def test_watchdog_cli_accepts_launcher_fake_running_threshold() -> None:
    args = build_parser().parse_args(
        [
            "mission-watchdog",
            "--root",
            ".",
            "--loop",
            "--max-runs",
            "0",
            "--fake-running-minutes",
            "30",
        ]
    )

    assert args.fake_running_minutes == 30


def test_worker_capabilities_report_requested_concurrency(tmp_path: Path) -> None:
    with mock.patch.object(cluster, "_detect_runtime_names", return_value=["opencode"]):
        capabilities = cluster.build_local_worker_capabilities(
            tmp_path,
            host_id="Sysnology",
            max_concurrent_jobs=2,
        )

    assert capabilities["maxConcurrentJobs"] == 2
    assert "app.self_repair" in capabilities["capabilities"]


def test_runtime_detection_is_cached_between_idle_worker_polls(tmp_path: Path) -> None:
    adapter = mock.Mock()
    adapter.doctor.return_value = SimpleNamespace(detected=True)
    cluster._RUNTIME_DETECTION_CACHE.clear()

    with (
        mock.patch.dict("os.environ", {"PATH": "neyvia-test-runtime-path"}),
        mock.patch(
            "grant_agent.runtimes.runtime_adapter_map",
            return_value={"opencode": adapter},
        ),
    ):
        first = cluster._detect_runtime_names(tmp_path)
        second = cluster._detect_runtime_names(tmp_path)

    assert first == ["opencode"]
    assert second == first
    assert adapter.doctor.call_count == 1


def test_transactional_launcher_and_worker_share_startup_contract() -> None:
    root = Path(__file__).resolve().parents[1]
    launcher = (root / "scripts" / "start_fluxio_services.sh").read_text(encoding="utf-8")
    worker = (root / "src" / "grant_agent" / "worker.py").read_text(encoding="utf-8")

    assert '--max-jobs "$FLUXIO_WORKER_MAX_JOBS"' in launcher
    assert 'worker_gate_args=(--startup-gate-file "$WORKER_GATE_FILE")' in launcher
    assert 'FLUXIO_WATCHDOG_START_TIMEOUT_SECONDS:-300' in launcher
    assert '"--max-jobs"' in worker
    assert '"--startup-gate-file"' in worker
