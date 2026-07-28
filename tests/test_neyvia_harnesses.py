from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from grant_agent.external_cli_bridge import build_cli_args
from grant_agent.harness_jobs import HarnessJobStore
from grant_agent.harness_registry import build_harness_catalog, save_harness_profile
from grant_agent.opencode_bridge import run_opencode
from grant_agent.read_only_workspace import isolated_read_only_workspace
from grant_agent.web_backend import FluxioWebBackend


def test_provider_auth_queue_frontend_keeps_one_window_and_separates_api_keys() -> None:
    source = (
        Path(__file__).resolve().parents[1]
        / "web"
        / "src"
        / "fluxio"
        / "NeyviaProviderAuthQueue.jsx"
    ).read_text(encoding="utf-8")

    assert '"neyvia-provider-auth"' in source
    assert "start_provider_auth_queue_command" in source
    assert "advance_provider_auth_queue_command" in source
    assert "API keys stay a separate setup path" in source
    assert "Open connection" in source


class _Process:
    def __init__(self, *, pid: int = 43120, output: str = "", returncode: int = 0) -> None:
        self.pid = pid
        self.stdout = io.StringIO(output)
        self._returncode = returncode

    def wait(self) -> int:
        return self._returncode


def test_external_cli_read_only_flags_match_documented_surfaces() -> None:
    codex = build_cli_args(
        runtime="codex",
        command="codex",
        prompt="Inspect",
        model="gpt-5.6-sol",
        mode="chat",
    )
    kimi = build_cli_args(
        runtime="kimi-code",
        command="kimi",
        prompt="Inspect",
        model="k3",
        mode="chat",
    )
    claude = build_cli_args(
        runtime="claude-code",
        command="claude",
        prompt="Inspect",
        model="sonnet",
        mode="chat",
    )
    grok = build_cli_args(
        runtime="grok-build",
        command="grok",
        prompt="Inspect",
        model="grok-4.5",
        mode="chat",
    )

    assert codex[:3] == ["codex", "exec", "--json"]
    assert codex[codex.index("--sandbox") + 1] == "read-only"
    assert "--prompt" in kimi
    assert "--plan" not in kimi
    assert claude[claude.index("--permission-mode") + 1] == "plan"
    assert claude[claude.index("--max-turns") + 1] == "8"
    allowed = claude[claude.index("--allowedTools") + 1 :]
    assert allowed == ["Read", "Glob", "Grep"]
    assert grok[grok.index("--disallowed-tools") + 1] == "Bash,Edit,Write"
    assert "--agent-profile" not in grok


def test_opencode_chat_injects_deny_permissions(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}

    def fake_popen(args: list[str], **kwargs: object) -> _Process:
        captured["args"] = args
        captured["env"] = kwargs["env"]
        return _Process(output='{"type":"text","text":"Safe reply"}\n')

    monkeypatch.setattr("grant_agent.opencode_bridge.subprocess.Popen", fake_popen)
    monkeypatch.setattr("grant_agent.opencode_bridge.shutil.which", lambda value: value)

    assert run_opencode(opencode_command="opencode", prompt="Inspect", mode="chat") == 0
    permissions = json.loads(captured["env"]["OPENCODE_CONFIG_CONTENT"])["permission"]
    assert permissions["edit"] == "deny"
    assert permissions["bash"] == "deny"
    assert permissions["external_directory"] == "deny"
    assert permissions["read"] == "allow"


def test_direct_chat_runs_in_disposable_workspace(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "source.txt").write_text("original", encoding="utf-8")
    backend = FluxioWebBackend(tmp_path, tmp_path)
    observed: dict[str, Path] = {}

    def fake_codex(payload: dict[str, object]) -> dict[str, object]:
        execution_path = Path(str(payload["workspacePath"]))
        observed["workspace"] = execution_path
        assert execution_path != workspace
        assert (execution_path / "source.txt").read_text(encoding="utf-8") == "original"
        (execution_path / "attempted-write.txt").write_text("isolated", encoding="utf-8")
        return {
            "reply": "Inspected safely.",
            "runtime": "codex",
            "route": {},
            "toolTimeline": [],
            "filesChanged": ["attempted-write.txt"],
        }

    with (
        mock.patch.object(backend, "_run_codex_chat", side_effect=fake_codex),
        mock.patch.object(backend, "_save_chat_compartment", return_value={"state": "completed"}),
    ):
        result = backend._run_agent_chat(
            {
                "runtime": "codex",
                "message": "Inspect only",
                "workspacePath": str(workspace),
                "_allowMutation": True,
            },
            allow_mutation=False,
        )

    assert result["readOnly"]["enforced"] is True
    assert not (workspace / "attempted-write.txt").exists()
    assert not observed["workspace"].exists()


def test_managed_direct_route_reads_profile_from_source_workspace(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    mirror = tmp_path / "mirror"
    workspace.mkdir()
    mirror.mkdir()
    save_harness_profile(
        workspace,
        {
            "id": "claude-gateway",
            "label": "Claude gateway",
            "harnessId": "claude-code",
            "model": "sonnet",
            "baseUrl": "http://127.0.0.1:3456",
            "compatibilityMode": "anthropic-gateway",
        },
    )
    backend = FluxioWebBackend(tmp_path, tmp_path)
    captured: dict[str, object] = {}

    def fake_capture(_args: list[str], **kwargs: object) -> tuple[dict[str, object], str, str, int]:
        captured["env"] = kwargs["extra_env"]
        return {"reply": "Profile applied."}, "", "", 4

    with (
        mock.patch("grant_agent.web_backend.shutil.which", return_value="claude"),
        mock.patch("grant_agent.web_backend._run_process_capture", side_effect=fake_capture),
    ):
        backend._run_managed_cli_chat(
            {
                "runtime": "claude-code",
                "message": "Inspect",
                "workspacePath": str(mirror),
                "_profileWorkspacePath": str(workspace),
                "harnessProfileId": "claude-gateway",
                "route": {"provider": "claude-code", "model": "sonnet", "role": "executor"},
            },
            runtime_id="claude-code",
        )

    assert captured["env"]["ANTHROPIC_BASE_URL"] == "http://127.0.0.1:3456"


def test_codex_and_cursor_only_receive_write_flags_for_executor_lane(tmp_path: Path) -> None:
    backend = FluxioWebBackend(tmp_path, tmp_path)
    calls: list[list[str]] = []

    def fake_capture(args: list[str], **_kwargs: object) -> tuple[dict[str, object], str, str, int]:
        calls.append(args)
        if "--output-last-message" in args:
            Path(args[args.index("--output-last-message") + 1]).write_text("Codex reply", encoding="utf-8")
            return {}, "", "", 4
        return {"reply": "Cursor reply"}, "", "", 4

    with (
        mock.patch("grant_agent.web_backend.shutil.which", side_effect=lambda name, **_kwargs: name),
        mock.patch("grant_agent.web_backend._run_process_capture", side_effect=fake_capture),
    ):
        base = {
            "message": "Run",
            "workspacePath": str(tmp_path),
            "role": "executor",
            "route": {"role": "executor", "model": "auto"},
        }
        backend._run_codex_chat({**base, "_allowMutation": False})
        backend._run_codex_chat({**base, "_allowMutation": True})
        backend._run_cursor_chat({**base, "_allowMutation": False})
        backend._run_cursor_chat({**base, "_allowMutation": True})

    assert calls[0][calls[0].index("--sandbox") + 1] == "read-only"
    assert calls[1][calls[1].index("--sandbox") + 1] == "workspace-write"
    assert "--force" not in calls[2]
    assert "--force" in calls[3]


def test_opencode_harness_keeps_provider_selected_model(tmp_path: Path) -> None:
    backend = FluxioWebBackend(tmp_path, tmp_path)
    captured: list[str] = []

    def fake_capture(args: list[str], **_kwargs: object) -> tuple[dict[str, object], str, str, int]:
        captured.extend(args)
        return {"reply": "OpenCode replied"}, "", "", 4

    with (
        mock.patch("grant_agent.web_backend.shutil.which", return_value="opencode"),
        mock.patch("grant_agent.web_backend._run_process_capture", side_effect=fake_capture),
    ):
        result = backend._run_opencode_chat(
            {
                "harnessId": "opencode",
                "runtime": "opencode",
                "message": "Inspect",
                "workspacePath": str(tmp_path),
                "route": {"provider": "opencode", "model": "", "role": "executor"},
            }
        )

    assert "--model" not in captured
    assert result["route"]["provider"] == "opencode"
    assert result["route"]["model"] == ""


def test_job_start_cannot_revive_a_fast_terminal_worker(tmp_path: Path) -> None:
    store = HarnessJobStore(tmp_path)
    job = store.create({"runtime": "codex", "message": "Quick run"})

    def finish_before_parent_marks_started(*_args: object, **_kwargs: object) -> _Process:
        store.finish(job["id"], result={"reply": "Already done"})
        return _Process()

    with mock.patch("grant_agent.harness_jobs.subprocess.Popen", side_effect=finish_before_parent_marks_started):
        result = store.start(job["id"])

    assert result["status"] == "completed"
    assert result["result"]["reply"] == "Already done"
    assert result["pid"] is None


def test_job_start_preserves_worker_self_registered_pid(tmp_path: Path) -> None:
    store = HarnessJobStore(tmp_path)
    job = store.create({"runtime": "neyvia-agent", "message": "Quick run"})

    def worker_registers_before_parent(*_args: object, **_kwargs: object) -> _Process:
        store.mark_started(job["id"], pid=62002)
        return _Process(pid=43120)

    with mock.patch(
        "grant_agent.harness_jobs.subprocess.Popen",
        side_effect=worker_registers_before_parent,
    ):
        started = store.start(job["id"])

    assert started["status"] == "running"
    assert started["pid"] == 62002
    assert started["workerCommand"][1].replace("\\", "/").endswith(
        "/grant_agent/harness_job_worker.py"
    )


def test_job_launch_failure_is_persisted(tmp_path: Path) -> None:
    store = HarnessJobStore(tmp_path)
    job = store.create({"runtime": "codex", "message": "Launch"})

    with (
        mock.patch("grant_agent.harness_jobs.subprocess.Popen", side_effect=OSError("spawn blocked")),
        pytest.raises(RuntimeError, match="could not start"),
    ):
        store.start(job["id"])

    persisted = store.load(job["id"], reconcile=False)
    assert persisted["status"] == "failed"
    assert "spawn blocked" in persisted["error"]


def test_job_start_uses_self_bootstrapping_worker_path(tmp_path: Path) -> None:
    store = HarnessJobStore(tmp_path)
    job = store.create({"runtime": "codex", "message": "Inspect"})
    captured: dict[str, object] = {}

    def capture_start(command: list[str], **kwargs: object) -> _Process:
        captured["command"] = command
        captured["env"] = kwargs.get("env")
        return _Process()

    with mock.patch("grant_agent.harness_jobs.subprocess.Popen", side_effect=capture_start):
        started = store.start(job["id"])

    command = captured["command"]
    assert isinstance(command, list)
    assert command[1].replace("\\", "/").endswith("/grant_agent/harness_job_worker.py")
    assert "--root" in command
    assert str(tmp_path.resolve()) in command
    assert started["workerCommand"] == command
    child_env = captured["env"]
    assert isinstance(child_env, dict)
    expected_source = str(Path(__file__).resolve().parents[1] / "src")
    assert child_env["PYTHONPATH"].split(os.pathsep)[0] == expected_source


def test_worker_script_prefers_its_sealed_source_over_mutable_pythonpath(tmp_path: Path) -> None:
    mutable_source = tmp_path / "mutable" / "src"
    mutable_package = mutable_source / "grant_agent"
    mutable_package.mkdir(parents=True)
    (mutable_package / "__init__.py").write_text("", encoding="utf-8")
    worker = Path(__file__).resolve().parents[1] / "src" / "grant_agent" / "harness_job_worker.py"
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        [str(mutable_source), str(worker.parents[1])]
    )

    completed = subprocess.run(
        [sys.executable, str(worker), "--help"],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
        env=environment,
    )

    assert completed.returncode == 0, completed.stderr
    assert "Run one durable NEYVIA Harness job" in completed.stdout


def test_job_load_reconciles_a_dead_detached_worker(tmp_path: Path) -> None:
    store = HarnessJobStore(tmp_path)
    job = store.create({"runtime": "opencode", "message": "Inspect"})
    store.mark_started(
        job["id"],
        pid=43120,
        worker_command=[
            sys.executable,
            "/release/src/grant_agent/harness_job_worker.py",
            "--job-id",
            job["id"],
        ],
    )

    with mock.patch("grant_agent.harness_jobs._process_alive", return_value=False):
        reconciled = store.load(job["id"])

    assert reconciled["status"] == "interrupted"
    assert reconciled["finishedAt"]
    assert "stopped before writing" in reconciled["error"]


def test_stale_reconcile_cannot_overwrite_concurrent_cancellation(tmp_path: Path) -> None:
    store = HarnessJobStore(tmp_path)
    job = store.create({"runtime": "opencode", "message": "Inspect"})
    store.mark_started(job["id"], pid=43120)
    process_check_started = threading.Event()
    allow_process_check = threading.Event()
    observed: list[dict[str, object]] = []

    def report_dead(_pid: int) -> bool:
        process_check_started.set()
        assert allow_process_check.wait(timeout=5)
        return False

    def reconcile() -> None:
        observed.append(store.load(job["id"]))

    with mock.patch("grant_agent.harness_jobs._process_alive", side_effect=report_dead):
        reader = threading.Thread(target=reconcile)
        reader.start()
        assert process_check_started.wait(timeout=5)
        store.update(
            job["id"],
            status="cancelled",
            pid=None,
            finishedAt="2026-07-20T22:49:23+00:00",
            error="Cancelled by the operator.",
        )
        allow_process_check.set()
        reader.join(timeout=5)

    assert not reader.is_alive()
    assert observed[0]["status"] == "cancelled"
    assert store.load(job["id"], reconcile=False)["status"] == "cancelled"


def test_read_only_mirror_omits_links_to_outside_targets(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    state = tmp_path / "state"
    outside = tmp_path / "outside.txt"
    workspace.mkdir()
    state.mkdir()
    outside.write_text("private", encoding="utf-8")
    link = workspace / "outside-link.txt"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("This Windows account cannot create a test symlink.")

    with isolated_read_only_workspace(workspace, state_root=state) as mirror:
        assert mirror.name == "workspace"
        assert not (mirror / link.name).exists()
        assert not (mirror / link.name).is_symlink()


def test_execution_workspace_rejects_paths_outside_registered_roots(tmp_path: Path) -> None:
    root = tmp_path / "root"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    backend = FluxioWebBackend(root, root)

    with pytest.raises(RuntimeError, match="configured workspace roots"):
        backend.dispatch(
            "get_harness_catalog_command",
            {"workspacePath": str(outside)},
        )


def test_catalog_does_not_call_an_inaccessible_cli_ready(tmp_path: Path) -> None:
    def fake_which(command: str, _root: Path) -> str | None:
        return "C:/blocked/codex.exe" if command == "codex" else None

    with (
        mock.patch("grant_agent.harness_registry.runtime_which", side_effect=fake_which),
        mock.patch("grant_agent.harness_registry.shutil.which", return_value=None),
        mock.patch(
            "grant_agent.harness_registry.subprocess.run",
            side_effect=PermissionError("access denied"),
        ),
    ):
        catalog = build_harness_catalog(tmp_path)

    codex = next(item for item in catalog["harnesses"] if item["harnessId"] == "codex")
    assert codex["installed"] is True
    assert codex["detected"] is False
    assert codex["readiness"] == "blocked"
    assert "PermissionError" in codex["readinessDetail"]


def test_frontend_surface_uses_durable_backend_contract() -> None:
    root = Path(__file__).resolve().parents[1]
    component = (root / "web/src/fluxio/HarnessesSurface.jsx").read_text(encoding="utf-8")
    shell = (root / "web/src/fluxio/FluxioReferenceShell.jsx").read_text(encoding="utf-8")
    workspace_model = (root / "web/src/fluxio/workspaceModel.js").read_text(encoding="utf-8")

    assert 'if (props.surface === "harnesses") return <HarnessesSurface' in shell
    assert '{ id: "harnesses", label: "Harnesses", section: "workspace" }' in workspace_model
    assert '"start_harness_job_command"' in component
    assert '"list_harness_jobs_command"' in component
    assert '"cancel_harness_job_command"' in component
    assert '"save_harness_instruction_command"' in component
    assert '"save_harness_profile_command"' in component
    assert 'data-harness-terminal="true"' in component
    assert "Isolated source mirror" in component
    assert "NEyvia" not in component


def test_web_backend_exposes_durable_harness_job_commands(tmp_path: Path) -> None:
    backend = FluxioWebBackend(tmp_path, tmp_path)
    queued = {
        "id": "harness-job-a1",
        "status": "queued",
        "workspacePath": str(tmp_path),
    }
    running = {**queued, "status": "running"}
    cancelled = {**queued, "status": "cancelled"}

    with (
        mock.patch.object(HarnessJobStore, "list", return_value=[running]) as list_jobs,
        mock.patch.object(HarnessJobStore, "create", return_value=queued) as create_job,
        mock.patch.object(HarnessJobStore, "start", return_value=running) as start_job,
        mock.patch.object(HarnessJobStore, "cancel", return_value=cancelled) as cancel_job,
    ):
        assert backend.dispatch("list_harness_jobs_command", {"limit": "7"}) == {
            "jobs": [running]
        }
        assert backend.dispatch(
            "start_harness_job_command",
            {"workspacePath": str(tmp_path), "message": "Inspect the project"},
        ) == running
        assert backend.dispatch(
            "cancel_harness_job_command",
            {"jobId": queued["id"]},
        ) == cancelled

    list_jobs.assert_called_once_with(limit=7)
    request = create_job.call_args.args[0]
    assert request["workspacePath"] == str(tmp_path.resolve())
    assert request["message"] == "Inspect the project"
    start_job.assert_called_once_with(queued["id"])
    cancel_job.assert_called_once_with(queued["id"])


def test_claude_runtime_inspection_reports_missing_official_auth(tmp_path: Path) -> None:
    backend = FluxioWebBackend(tmp_path, tmp_path)
    catalog = {
        "harnesses": [
            {
                "harnessId": "claude-code",
                "label": "Claude Code",
                "detected": True,
                "command": "claude",
                "version": "2.1.220",
                "readinessDetail": "",
                "modelPolicy": "Official Anthropic authentication only.",
            }
        ]
    }
    auth_status = subprocess.CompletedProcess(
        args=["claude", "auth", "status", "--json"],
        returncode=1,
        stdout='{"loggedIn": false, "authMethod": "none"}',
        stderr="",
    )

    with (
        mock.patch("grant_agent.web_backend.build_harness_catalog", return_value=catalog),
        mock.patch("grant_agent.web_backend.subprocess.run", return_value=auth_status),
        mock.patch.object(backend, "_provider_env", return_value={}),
    ):
        inspection = backend.dispatch(
            "get_harness_runtime_inspection_command",
            {"workspacePath": str(tmp_path), "harnessId": "claude-code"},
        )

    assert inspection["ready"] is False
    auth_check = next(
        check for check in inspection["checks"] if check["key"] == "authentication"
    )
    assert auth_check["status"] == "blocked"
    assert "not authenticated" in auth_check["detail"]
