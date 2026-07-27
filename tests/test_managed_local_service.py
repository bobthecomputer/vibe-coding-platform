from __future__ import annotations

import hashlib
import json
from pathlib import Path
from unittest import mock

import pytest

from grant_agent.managed_local_service import (
    ManagedLocalService,
    ManagedServiceSpec,
)


def _spec(tmp_path: Path) -> ManagedServiceSpec:
    executable = tmp_path / "server.exe"
    executable.write_bytes(b"verified service")
    return ManagedServiceSpec(
        service_id="test.service",
        executable=executable,
        executable_sha256=hashlib.sha256(executable.read_bytes()).hexdigest(),
        argv=("--host", "127.0.0.1", "--port", "8111"),
        state_root=tmp_path / "state",
        health_url="http://127.0.0.1:8111/health",
        health_expected={"status": "ok"},
        identity_url="http://127.0.0.1:8111/v1/models",
        identity_value="neyvia-test-service",
    )


def test_spec_requires_loopback_and_hash(tmp_path: Path) -> None:
    executable = tmp_path / "server.exe"
    executable.write_bytes(b"x")
    with pytest.raises(ValueError, match="loopback"):
        ManagedServiceSpec(
            service_id="bad.service",
            executable=executable,
            executable_sha256="a" * 64,
            argv=("--serve",),
            state_root=tmp_path,
            health_url="http://example.com:8111/health",
            health_expected={},
        )


def test_status_refuses_foreign_pid_identity(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    spec.state_root.mkdir(parents=True)
    spec.state_path.write_text(
        json.dumps(
            {
                "pid": 1234,
                "specHash": spec.spec_hash,
                "startedAt": "2026-07-24T00:00:00Z",
            }
        ),
        encoding="utf-8",
    )
    service = ManagedLocalService(spec)
    with (
        mock.patch(
            "grant_agent.managed_local_service._process_alive",
            return_value=True,
        ),
        mock.patch(
            "grant_agent.managed_local_service._process_path",
            return_value=str(tmp_path / "foreign.exe"),
        ),
    ):
        status = service.status()
        assert status["status"] == "foreign_pid"
        with pytest.raises(RuntimeError, match="unverified PID"):
            service.stop()


def test_healthy_matching_process_is_reused_without_spawn(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    spec.state_root.mkdir(parents=True)
    spec.state_path.write_text(
        json.dumps(
            {
                "pid": 1234,
                "specHash": spec.spec_hash,
                "startedAt": "2026-07-24T00:00:00Z",
            }
        ),
        encoding="utf-8",
    )
    service = ManagedLocalService(spec)
    with (
        mock.patch(
            "grant_agent.managed_local_service._process_alive",
            return_value=True,
        ),
        mock.patch(
            "grant_agent.managed_local_service._process_path",
            return_value=str(spec.executable),
        ),
        mock.patch.object(
            service,
            "_health",
            return_value=(True, {"status": "ok"}),
        ),
        mock.patch("grant_agent.managed_local_service.subprocess.Popen") as spawn,
    ):
        started = service.start()
    assert started["status"] == "running"
    assert started["reused"] is True
    spawn.assert_not_called()


def test_installation_hash_mismatch_blocks_start(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    spec.executable.write_bytes(b"tampered")
    service = ManagedLocalService(spec)
    with pytest.raises(RuntimeError, match="hash mismatch"):
        service.start()


def test_required_model_hash_mismatch_blocks_start(tmp_path: Path) -> None:
    base = _spec(tmp_path)
    model = tmp_path / "model.gguf"
    model.write_bytes(b"model")
    spec = ManagedServiceSpec(
        service_id=base.service_id,
        executable=base.executable,
        executable_sha256=base.executable_sha256,
        argv=base.argv,
        state_root=base.state_root,
        health_url=base.health_url,
        health_expected=base.health_expected,
        required_files=((model, "f" * 64),),
    )
    with pytest.raises(RuntimeError, match="required file hash mismatch"):
        ManagedLocalService(spec).start()


def test_environment_is_part_of_service_identity(tmp_path: Path) -> None:
    base = _spec(tmp_path)
    first = ManagedServiceSpec(
        service_id=base.service_id,
        executable=base.executable,
        executable_sha256=base.executable_sha256,
        argv=base.argv,
        state_root=base.state_root,
        health_url=base.health_url,
        health_expected=base.health_expected,
        environment={"MODEL_STORE": "D:\\models-a"},
    )
    second = ManagedServiceSpec(
        service_id=base.service_id,
        executable=base.executable,
        executable_sha256=base.executable_sha256,
        argv=base.argv,
        state_root=base.state_root,
        health_url=base.health_url,
        health_expected=base.health_expected,
        environment={"MODEL_STORE": "D:\\models-b"},
    )
    assert first.spec_hash != second.spec_hash


def test_environment_inheritance_is_part_of_service_identity(
    tmp_path: Path,
) -> None:
    base = _spec(tmp_path)
    inherited = ManagedServiceSpec(
        service_id=base.service_id,
        executable=base.executable,
        executable_sha256=base.executable_sha256,
        argv=base.argv,
        state_root=base.state_root,
        health_url=base.health_url,
        health_expected=base.health_expected,
        inherit_environment=True,
    )
    isolated = ManagedServiceSpec(
        service_id=base.service_id,
        executable=base.executable,
        executable_sha256=base.executable_sha256,
        argv=base.argv,
        state_root=base.state_root,
        health_url=base.health_url,
        health_expected=base.health_expected,
        inherit_environment=False,
    )
    assert inherited.spec_hash != isolated.spec_hash
