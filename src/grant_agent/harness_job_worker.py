from __future__ import annotations

import argparse
import os
import sys
import traceback
from pathlib import Path
from typing import Any


# The durable launcher executes this file by absolute path.  Bootstrap the
# sealed release's ``src`` directory so a worker never depends on a service
# manager preserving PYTHONPATH across a detach boundary.
if __package__ in {None, ""}:
    _SOURCE_ROOT = Path(__file__).resolve().parents[1]
    _SOURCE_ROOT_TEXT = str(_SOURCE_ROOT)
    while _SOURCE_ROOT_TEXT in sys.path:
        sys.path.remove(_SOURCE_ROOT_TEXT)
    sys.path.insert(0, _SOURCE_ROOT_TEXT)

from grant_agent.harness_jobs import HarnessJobStore


def run_harness_job(root: Path, job_id: str) -> int:
    store = HarnessJobStore(root)
    job = store.load(job_id, reconcile=False)
    job = store.mark_started(
        job_id,
        pid=os.getpid(),
    )
    if job.get("status") in {"cancelled", "completed", "failed", "interrupted"}:
        return 0
    request = job.get("request")
    if not isinstance(request, dict):
        store.finish(job_id, error="Harness job request is missing or invalid.")
        return 2

    try:
        # Import here so the worker process starts with its durable job record
        # already visible, even if importing the broader backend fails.
        from grant_agent.web_backend import FluxioWebBackend

        backend = FluxioWebBackend(
            root=root,
            static_root=root / "web" / "dist",
        )
        if str(job.get("mode") or "").strip().lower() == "orchestration":
            result: dict[str, Any] = backend._run_runtime_lane_cycle(request)
        else:
            result = backend._run_agent_chat(request, allow_mutation=False)
        result_status = str(result.get("status") or "").strip().lower()
        if result_status in {"failed", "error", "blocked", "interrupted"}:
            detail = str(
                result.get("error")
                or result.get("detail")
                or result.get("message")
                or f"Harness execution ended with status {result_status}."
            )
            store.finish(job_id, result=result, error=detail)
            return 1
        store.finish(job_id, result=result)
        return 0
    except BaseException as exc:  # noqa: BLE001 - durable worker boundary
        detail = f"{type(exc).__name__}: {exc}"
        traceback.print_exc()
        store.finish(job_id, error=detail)
        return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run one durable NEYVIA Harness job.")
    parser.add_argument("--root", required=True)
    parser.add_argument("--job-id", required=True)
    args = parser.parse_args(argv)
    return run_harness_job(Path(args.root), args.job_id)


if __name__ == "__main__":
    raise SystemExit(main())
