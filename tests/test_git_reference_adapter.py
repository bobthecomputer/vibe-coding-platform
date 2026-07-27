from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from grant_agent.capability_contracts import AdapterDescriptor
from grant_agent.capability_service import CapabilityService
from grant_agent.git_reference_adapter import (
    GIT_REFERENCE_RECEIPT_SCHEMA,
    GIT_REFERENCE_RESULT_SCHEMA,
    GitReferenceAdapter,
    GitReferenceError,
)
from grant_agent.tool_manifest_registry import (
    TOOL_READINESS_SCHEMA,
    ToolManifest,
    ToolManifestRegistry,
)


ROOT = Path(__file__).resolve().parents[1]
GIT = shutil.which("git")


def _git(repository: Path, *arguments: str) -> str:
    completed = subprocess.run(
        [str(GIT), "-C", str(repository), *arguments],
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


@pytest.fixture()
def repository(tmp_path: Path) -> tuple[Path, Path, str, str]:
    workspace = tmp_path / "workspace"
    repo = workspace / "source"
    repo.mkdir(parents=True)
    _git(repo, "init")
    _git(repo, "config", "user.name", "Neyvia Test")
    _git(repo, "config", "user.email", "neyvia@example.invalid")
    (repo / "tracked.txt").write_text("first\n", encoding="utf-8")
    _git(repo, "add", "tracked.txt")
    _git(repo, "commit", "-m", "first")
    first = _git(repo, "rev-parse", "HEAD")
    (repo / "tracked.txt").write_text("first\nsecond\n", encoding="utf-8")
    _git(repo, "commit", "-am", "second")
    second = _git(repo, "rev-parse", "HEAD")
    _git(
        repo,
        "remote",
        "add",
        "origin",
        "https://user:secret@example.com:bad/repo.git?token=private#fragment",
    )
    return workspace, repo, first, second


pytestmark = pytest.mark.skipif(GIT is None, reason="Git is required")


def test_real_object_only_workflow_is_bounded_redacted_and_receipted(
    repository: tuple[Path, Path, str, str],
) -> None:
    workspace, _repo, first, second = repository
    adapter = GitReferenceAdapter(workspace, executable=str(GIT))
    inspected = adapter.execute(
        {"operation": "repository.inspect", "repository": "source"}
    )
    assert inspected["schema"] == GIT_REFERENCE_RESULT_SCHEMA
    assert inspected["head"] == second
    assert inspected["remotes"] == [
        {"name": "origin", "url": "https://example.com"}
    ]
    assert inspected["networkAccessed"] is False
    assert inspected["policy"]["surface"] == "object-only-v1"
    assert inspected["consistency"]["stable"] is True
    assert "secret" not in json.dumps(inspected)
    assert "token=private" not in json.dumps(inspected)

    history = adapter.execute(
        {
            "operation": "repository.history",
            "repository": "source",
            "maxCommits": 2,
        }
    )
    assert history["requestedRef"] == "HEAD"
    assert history["resolvedCommit"] == second
    assert [item["commit"] for item in history["commits"]] == [second, first]

    shown = adapter.execute(
        {
            "operation": "repository.show",
            "repository": "source",
            "ref": "HEAD",
            "paths": ["tracked.txt"],
        }
    )
    assert shown["resolvedCommit"] == second
    assert "+second" in shown["content"]

    ancestry = adapter.execute(
        {
            "operation": "commit.ancestry-verify",
            "repository": "source",
            "ancestor": first,
            "descendant": second,
        }
    )
    assert ancestry["isAncestor"] is True
    assert ancestry["ancestor"] == first
    assert ancestry["descendant"] == second

    receipt_path = workspace / inspected["receipt"]["path"]
    receipt_bytes = receipt_path.read_bytes()
    receipt = json.loads(receipt_bytes)
    assert receipt["schema"] == GIT_REFERENCE_RECEIPT_SCHEMA
    assert receipt["lineage"]["sources"][0]["head"] == second
    assert hashlib.sha256(receipt_bytes).hexdigest() == inspected["receipt"]["sha256"]
    assert inspected["artifacts"][0]["derivedFrom"] == receipt["resultHash"]


def test_service_executes_and_registers_verified_receipt(
    repository: tuple[Path, Path, str, str],
) -> None:
    workspace, _repo, _first, second = repository
    service = CapabilityService(
        workspace,
        catalog_path=ROOT / "config" / "capability_packs.json",
    )
    execution = service.execute_tool_operation(
        {
            "toolId": "tool.git",
            "operationId": "repository.inspect",
            "arguments": {"repository": "source"},
            "permissionMode": "workspace_safe",
        }
    )
    assert execution["ok"] is True
    assert execution["outputValidation"]["valid"] is True
    assert execution["result"]["head"] == second
    artifacts = execution["artifactReceipt"]["artifacts"]
    assert len(artifacts) == 1
    assert artifacts[0]["metadata"]["role"] == "git-reference-receipt"
    assert artifacts[0]["metadata"]["declaredSha256"]
    assert artifacts[0]["metadata"]["derivedFrom"]


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("filter.unsafe.process", "helper --smudge"),
        ("diff.unsafe.command", "helper"),
        ("diff.unsafe.textconv", "helper"),
        ("protocol.file.allow", "always"),
        ("core.sshCommand", "helper"),
        ("remote.origin.promisor", "true"),
        ("remote.origin.partialCloneFilter", "blob:none"),
        ("include.path", "../outside-config"),
    ],
)
def test_rejects_local_helpers_filters_protocols_and_partial_clone(
    repository: tuple[Path, Path, str, str],
    key: str,
    value: str,
) -> None:
    workspace, repo, _first, _second = repository
    _git(repo, "config", key, value)
    adapter = GitReferenceAdapter(workspace, executable=str(GIT))
    with pytest.raises(GitReferenceError, match="forbidden|includes"):
        adapter.execute({"operation": "repository.inspect", "repository": "source"})


@pytest.mark.parametrize("location", ["root", "nested", "info"])
def test_rejects_repository_and_info_attributes(
    repository: tuple[Path, Path, str, str],
    location: str,
) -> None:
    workspace, repo, _first, _second = repository
    if location == "root":
        path = repo / ".gitattributes"
    elif location == "nested":
        path = repo / "nested" / ".gitattributes"
    else:
        path = repo / ".git" / "info" / "attributes"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("*.txt filter=unsafe\n", encoding="utf-8")
    adapter = GitReferenceAdapter(workspace, executable=str(GIT))
    with pytest.raises(GitReferenceError, match="attributes"):
        adapter.execute({"operation": "repository.inspect", "repository": "source"})


@pytest.mark.parametrize("kind", ["alternates", "http-alternates", "promisor"])
def test_rejects_external_or_lazy_object_storage(
    repository: tuple[Path, Path, str, str],
    kind: str,
) -> None:
    workspace, repo, _first, _second = repository
    if kind == "promisor":
        path = repo / ".git" / "objects" / "pack" / "unsafe.promisor"
    else:
        path = repo / ".git" / "objects" / "info" / kind
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("../outside\n", encoding="utf-8")
    adapter = GitReferenceAdapter(workspace, executable=str(GIT))
    with pytest.raises(GitReferenceError, match="alternates|promisor"):
        adapter.execute({"operation": "repository.inspect", "repository": "source"})


def test_rejects_linked_worktrees(
    repository: tuple[Path, Path, str, str],
) -> None:
    workspace, repo, _first, _second = repository
    linked = workspace / "linked"
    _git(repo, "worktree", "add", "--detach", str(linked), "HEAD")
    adapter = GitReferenceAdapter(workspace, executable=str(GIT))
    with pytest.raises(GitReferenceError, match="linked/external"):
        adapter.execute({"operation": "repository.inspect", "repository": "linked"})


@pytest.mark.parametrize("target", ["repository", "objects"])
def test_rejects_workspace_or_object_symlink_when_supported(
    repository: tuple[Path, Path, str, str],
    target: str,
) -> None:
    workspace, repo, _first, _second = repository
    if target == "repository":
        source = repo
        link = workspace / "link"
        repository_argument = "link"
    else:
        link = repo / ".git" / "objects"
        source = workspace / "object-store"
        link.rename(source)
        repository_argument = "source"
    try:
        os.symlink(source, link, target_is_directory=True)
    except OSError:
        pytest.skip("creating directory symlinks is not permitted")
    adapter = GitReferenceAdapter(workspace, executable=str(GIT))
    with pytest.raises(PermissionError, match="symlink or reparse"):
        adapter.execute(
            {
                "operation": "repository.inspect",
                "repository": repository_argument,
            }
        )


def test_one_deadline_covers_non_subprocess_inspection(
    repository: tuple[Path, Path, str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, _repo, _first, _second = repository
    adapter = GitReferenceAdapter(workspace, executable=str(GIT))
    original = adapter._attributes

    def slow_attributes(repo: Path, git_dir: Path, deadline: float) -> None:
        time.sleep(0.08)
        original(repo, git_dir, deadline)

    monkeypatch.setattr(adapter, "_attributes", slow_attributes)
    with pytest.raises(TimeoutError, match="deadline"):
        adapter.execute(
            {
                "operation": "repository.inspect",
                "repository": "source",
                "timeoutSeconds": 0.05,
            }
        )


def test_ref_or_config_change_during_request_is_rejected(
    repository: tuple[Path, Path, str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace, repo, first, _second = repository
    adapter = GitReferenceAdapter(workspace, executable=str(GIT))
    original = adapter._operation

    def mutate(*args: object, **kwargs: object) -> dict[str, object]:
        result = original(*args, **kwargs)
        _git(repo, "update-ref", "HEAD", first)
        return result

    monkeypatch.setattr(adapter, "_operation", mutate)
    with pytest.raises(GitReferenceError, match="changed during"):
        adapter.execute({"operation": "repository.inspect", "repository": "source"})
    assert not list(
        (workspace / ".agent_control" / "capability_os" / "git" / "receipts").glob(
            "*.json"
        )
    )


def _tool_payload(tool_id: str, *, blocked_kind: str | None = None) -> dict[str, object]:
    prerequisites: list[dict[str, object]] = []
    if blocked_kind:
        prerequisites.append(
            {
                "id": f"{blocked_kind}-authority",
                "kind": blocked_kind,
                "status": "unprovisioned",
                "requiredFor": ["execution", "production"],
                "reason": f"The required {blocked_kind} is not provisioned.",
                "evidence": "",
            }
        )
    return {
        "toolId": tool_id,
        "name": tool_id,
        "upstream": "example/project",
        "homepage": "https://example.invalid/",
        "repository": "https://example.invalid/repository",
        "releases": "https://example.invalid/releases",
        "license": "MIT",
        "selectedVersion": "1.0.0",
        "versionPolicy": "Pinned.",
        "state": "verified",
        "wave": 1,
        "workers": ["windows"] if os.name == "nt" else ["container"],
        "adapters": [f"{tool_id}.adapter"],
        "capabilities": ["software.application-engineering"],
        "features": ["reference"],
        "installPath": "C:\\tools\\reference.exe",
        "packageSha256": "a" * 64,
        "health": {"status": "healthy"},
        "readiness": {
            "productionValidated": True,
            "productionEvidence": "Synthetic evidence.",
            "prerequisites": prerequisites,
        },
        "operations": [
            {
                "operationId": f"{tool_id}.inspect",
                "name": "Inspect",
                "description": "Inspect.",
                "permissions": ["workspace.read"],
                "inputSchema": {"type": "object", "properties": {}},
                "outputSchema": {"type": "object", "properties": {}},
            }
        ],
    }


class _Adapters:
    def descriptor(self, adapter_id: str) -> AdapterDescriptor:
        return AdapterDescriptor(
            adapter_id=adapter_id,
            label=adapter_id,
            kind="external_executable",
            available=True,
            executable="verified",
            supports_execution=True,
            metadata={
                "runtimeIdentityVerified": True,
                "resolvedVersion": "1.0.0",
                "resolvedSha256": "a" * 64,
            },
        )


@pytest.mark.parametrize("kind", ["trust", "service", "device", "worker"])
def test_live_execution_readiness_keeps_v1_agent_ready_and_blocks_prerequisites(
    tmp_path: Path,
    kind: str,
) -> None:
    lock = tmp_path / "tool_suite_lock.json"
    lock.write_text(
        json.dumps(
            {
                "schema": "neyvia.tool_suite_lock.v1",
                "storagePolicy": {},
                "nativeCapabilities": [],
                "tools": [
                    _tool_payload("tool.ready"),
                    _tool_payload(f"tool.blocked-{kind}", blocked_kind=kind),
                ],
            }
        ),
        encoding="utf-8",
    )
    registry = ToolManifestRegistry(lock)
    assert registry.describe("tool.ready")["executionReady"] is False
    registry.bind_adapters(_Adapters())
    ready = registry.describe("tool.ready")
    blocked = registry.describe(f"tool.blocked-{kind}")
    assert ready["readiness"]["schema"] == TOOL_READINESS_SCHEMA
    assert ready["agentReady"] is True
    assert ready["executionReady"] is True
    assert ready["productionReady"] is True
    assert blocked["agentReady"] is True
    assert blocked["executionReady"] is False
    assert blocked["productionReady"] is False
    assert kind in {item["kind"] for item in blocked["blockedPrerequisites"]}
    execution = registry.search("", execution_ready_only=True)
    agent = registry.search("", agent_ready_only=True)
    assert [row["toolId"] for row in execution["results"]] == ["tool.ready"]
    assert len(agent["results"]) == 2
    assert execution["summary"]["executionReadyOnly"] is True
    assert execution["summary"]["agentReadyOnly"] is False


def test_production_validated_requires_a_real_boolean() -> None:
    payload = _tool_payload("tool.invalid")
    payload["readiness"]["productionValidated"] = "false"  # type: ignore[index]
    with pytest.raises(ValueError, match="must be a boolean"):
        ToolManifest.from_payload(payload)


def test_real_manifest_is_live_evaluated_and_object_only(tmp_path: Path) -> None:
    service = CapabilityService(
        tmp_path,
        catalog_path=ROOT / "config" / "capability_packs.json",
    )
    git = service.tool_manifests.describe("tool.git")
    assert git["contractReady"] is True
    assert git["agentReady"] is True
    assert git["executionReadinessEvaluated"] is True
    assert git["productionReady"] is False
    assert [operation["operationId"] for operation in git["operations"]] == [
        "repository.inspect",
        "repository.history",
        "repository.show",
        "commit.ancestry-verify",
    ]
    assert all(
        {"workspace.write", "artifact.write"} <= set(operation["permissions"])
        for operation in git["operations"]
    )
    if os.name == "nt":
        assert git["executionReady"] is True
        assert git["readiness"]["runtimeEvidence"]["runtimeIdentityVerified"] is True


def test_artifact_registration_rejects_bad_hash_and_lineage(tmp_path: Path) -> None:
    service = CapabilityService(
        tmp_path,
        catalog_path=ROOT / "config" / "capability_packs.json",
    )
    receipt_path = tmp_path / "receipt.json"
    output_hash = "b" * 64
    receipt_path.write_text(
        json.dumps({"lineage": {"output": {"sha256": output_hash}}}),
        encoding="utf-8",
    )
    base = {
        "role": "git-reference-receipt",
        "path": "receipt.json",
        "kind": "json",
        "sha256": hashlib.sha256(receipt_path.read_bytes()).hexdigest(),
        "derivedFrom": output_hash,
    }
    with pytest.raises(ValueError, match="hash mismatch"):
        service._register_adapter_artifacts(
            {"result": {"artifacts": [{**base, "sha256": "0" * 64}]}},
            capability_id="software.application-engineering",
            run_id="run",
            adapter_id="code.git",
        )
    with pytest.raises(ValueError, match="does not match"):
        service._register_adapter_artifacts(
            {"result": {"artifacts": [{**base, "derivedFrom": "c" * 64}]}},
            capability_id="software.application-engineering",
            run_id="run",
            adapter_id="code.git",
        )
