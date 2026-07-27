from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
import time
from pathlib import Path
from zipfile import ZipFile

import pytest

from grant_agent.artifact_graph import ArtifactGraph
from grant_agent.capability_adapters import CapabilityAdapterRegistry
from grant_agent.capability_contracts import (
    AdapterDescriptor,
    ARTIFACT_GRAPH_SCHEMA,
    CAPABILITY_CATALOG_SCHEMA,
    CAPABILITY_PLAN_SCHEMA,
    CAPABILITY_RUN_SCHEMA,
)
from grant_agent.capability_runtime import CapabilityPermissionEngine
from grant_agent.tool_manifest_registry import (
    ToolManifest,
    ToolManifestRegistry,
)
from grant_agent.capability_service import (
    CAPABILITY_BENCHMARK_SCHEMA,
    CAPABILITY_OS_SNAPSHOT_SCHEMA,
    CAPABILITY_UI_CONTRACT_SCHEMA,
    CapabilityService,
    register_with_progressive_surface,
)
from grant_agent.computer_use_twin import (
    CU_TWIN_RUN_SCHEMA,
    ComputerUseTwinService,
    execute_cluster_twin_job,
    summarize_cu_receipts,
)
from grant_agent.computer_use_verifier import (
    COMPUTER_USE_VERIFICATION_SCHEMA,
    ComputerUseVerifierService,
)
from grant_agent.neyvia_mcp import NeyviaMCPServer
from grant_agent.progressive_tools import ProgressiveToolSurface
from grant_agent.web_backend import FluxioWebBackend


ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "config" / "capability_packs.json"


def service_for(root: Path) -> CapabilityService:
    return CapabilityService(root, catalog_path=CATALOG)


def test_catalog_is_valid_broad_and_schema_deferred() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        service = service_for(Path(temp_dir))
        snapshot = service.snapshot()

    assert snapshot["schema"] == CAPABILITY_OS_SNAPSHOT_SCHEMA
    assert snapshot["catalog"]["schema"] == CAPABILITY_CATALOG_SCHEMA
    assert snapshot["summary"]["packs"] >= 15
    assert snapshot["summary"]["capabilities"] >= 60
    assert snapshot["catalog"]["summary"]["schemasDeferred"] is True
    assert "capabilities" not in snapshot["catalog"]["packs"][0]
    assert snapshot["contracts"]["uiImplementationOwnedBy"] == "cursor"


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("professor literature student flashcards", "learning.flashcards"),
        ("numbers man working heavily with Excel formulas", "office.spreadsheet-analysis"),
        ("build and playtest my Unity game", "game.unity-project"),
        ("OCR a scanned PDF quickly", "document.fast-ocr"),
        ("authorized AI red team benchmark", "security.ai-red-team"),
        ("make a clothing care label", "fashion.label-system"),
        ("design an AI chatbot assistant", "ai.assistant-architecture"),
    ],
)
def test_search_routes_domain_requests(query: str, expected: str) -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        result = service_for(Path(temp_dir)).search({"query": query, "limit": 8})

    ids = [item["capabilityId"] for item in result["results"]]
    assert expected in ids[:5]
    assert result["summary"]["schemasDeferred"] is True
    assert result["summary"]["durationMs"] < 50.0
    assert result["telemetry"]["schema"] == "neyvia.capability_telemetry.v1"


def test_describe_loads_one_schema_and_real_adapter_state() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        service = service_for(Path(temp_dir))
        row = service.describe("game.unity-project")

    assert row["capabilityId"] == "game.unity-project"
    assert row["adapter"] == "game.unity"
    assert row["adapterDescriptor"]["kind"] == "external_executable"
    assert isinstance(row["available"], bool)
    if not row["available"]:
        assert "found on PATH" in row["availabilityReason"]


def test_plan_compiles_stages_permissions_and_honest_missing_adapters() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        service = service_for(Path(temp_dir))
        plan = service.plan(
            {
                "goal": "OCR these PDFs and create a cited literature review",
                "artifacts": [
                    {
                        "path": "paper.pdf",
                        "mediaType": "application/pdf",
                        "name": "paper.pdf",
                    }
                ],
                "experience": "guided",
                "permissionMode": "workspace_safe",
            }
        )
        persisted = service.get_plan(plan["planId"])

    assert plan["schema"] == CAPABILITY_PLAN_SCHEMA
    assert plan["experience"] == "guided"
    assert plan["stages"][0]["label"] == "Inspect selected artifacts"
    assert plan["stages"][-1]["steps"][0]["kind"] == "verification"
    assert "document.fast-ocr" in plan["capabilityIds"]
    assert "research.literature-review" in plan["capabilityIds"]
    assert plan["readiness"]["status"] in {
        "adapter_required",
        "approval_required",
        "ready",
    }
    assert persisted["planHash"] == plan["planHash"]
    assert plan["estimated"]["modelSchemasLoaded"] == 0


def test_permission_engine_matches_existing_product_modes() -> None:
    engine = CapabilityPermissionEngine()
    permissions = [
        "artifact.read",
        "artifact.write",
        "process.execute",
        "compute.spend",
        "destructive",
    ]

    review = engine.summarize(engine.decide(permissions, mode="review_only"))
    assert "artifact.read" in review["allowed"]
    assert "artifact.write" in review["denied"]
    assert review["canStart"] is False

    safe = engine.summarize(engine.decide(permissions, mode="workspace_safe"))
    assert "artifact.write" in safe["allowed"]
    assert "process.execute" in safe["allowed"]
    assert "compute.spend" in safe["approvalRequired"]
    assert "destructive" in safe["approvalRequired"]

    approved = engine.summarize(
        engine.decide(
            permissions,
            mode="workspace_safe",
            approved_permissions=["compute.spend", "destructive"],
        )
    )
    assert approved["canRunWithoutApproval"] is True


def test_adapter_discovery_never_equates_presence_with_execution_permission() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        adapters = CapabilityAdapterRegistry(Path(temp_dir))
        python = adapters.descriptor("runtime.python")
        builtin = adapters.descriptor("builtin.artifact.inspect")

    assert python.available is True
    assert python.supports_execution is False
    assert builtin.available is True
    assert builtin.supports_execution is True


def test_tool_suite_lock_inventory_is_valid_and_operations_are_deferred() -> None:
    registry = ToolManifestRegistry(ROOT / "config" / "tool_suite_lock.json")
    snapshot = registry.snapshot()

    assert snapshot["summary"]["tools"] >= 40
    assert snapshot["summary"]["nativeCapabilities"] == 9
    assert snapshot["summary"]["typedOperations"] >= 7
    assert snapshot["summary"]["verified"] >= 10
    assert snapshot["summary"]["agentReady"] >= 10
    assert snapshot["operationsDeferred"] is True
    assert registry.describe("tool.tesseract")["selectedVersion"] == "5.5.2"
    assert registry.describe("tool.tesseract")["metadata"]["selectionRole"] == (
        "emergency-fallback"
    )
    assert registry.describe("tool.paddleocr")["selectedVersion"] == "3.7.0"
    assert registry.describe("tool.paddleocr")["agentReady"] is True
    assert registry.describe("tool.poppler")["agentReady"] is False
    assert registry.describe("tool.pandoc")["agentReady"] is True
    assert registry.describe("tool.libreoffice")["agentReady"] is True

    catalog = json.loads((ROOT / "config" / "capability_packs.json").read_text())
    catalog_ids = {
        capability["capabilityId"]
        for pack in catalog["packs"]
        for capability in pack["capabilities"]
    }
    external_ids = {
        capability_id
        for tool in snapshot["tools"]
        for capability_id in tool["capabilities"]
    }
    native_ids = {
        row["capabilityId"] for row in snapshot["nativeCapabilities"]
    }
    assert catalog_ids == external_ids.union(native_ids)


def test_pandoc_reference_document_is_pinned_and_has_explicit_page_geometry() -> None:
    registry = ToolManifestRegistry(ROOT / "config" / "tool_suite_lock.json")
    manifest = registry.tools["tool.pandoc"]
    reference = ROOT / manifest.metadata["defaultReferenceDoc"]
    data = reference.read_bytes()

    assert hashlib.sha256(data).hexdigest() == (
        manifest.metadata["defaultReferenceDocSha256"]
    )
    with ZipFile(reference) as package:
        document_xml = package.read("word/document.xml")
        styles_xml = package.read("word/styles.xml")
    assert b"<w:pgSz" in document_xml
    assert b'w:w="12240"' in document_xml
    assert b'w:h="15840"' in document_xml
    assert b"<w:pgMar" in document_xml
    assert b'w:top="1440"' in document_xml
    assert b'w:right="1440"' in document_xml
    assert b'w:bottom="1440"' in document_xml
    assert b'w:left="1440"' in document_xml
    assert b'w:styleId="Heading1"' in styles_xml
    assert b'w:styleId="Table"' in styles_xml
    assert b'w:styleId="Compact"' in styles_xml
    assert b"<w:keepLines" in styles_xml


def test_tool_manifest_requires_hash_health_and_typed_operations_to_be_ready() -> None:
    base = {
        "toolId": "tool.proof",
        "name": "Proof tool",
        "upstream": "Example upstream",
        "homepage": "https://example.com/",
        "repository": "https://example.com/source",
        "releases": "https://example.com/releases",
        "license": "MIT",
        "selectedVersion": "1.0.0",
        "versionPolicy": "Pinned stable release.",
        "state": "verified",
        "wave": 1,
        "workers": ["windows"],
        "adapters": ["proof.adapter"],
        "capabilities": ["document.pdf-analysis"],
        "features": ["real proof"],
        "installPath": "C:\\tools\\proof.exe",
        "packageSha256": "a" * 64,
        "health": {"status": "healthy"},
        "operations": [
            {
                "operationId": "proof.inspect",
                "name": "Inspect",
                "description": "Inspect a bounded artifact.",
                "permissions": ["artifact.read"],
                "inputSchema": {"type": "object", "properties": {}},
                "outputSchema": {"type": "object", "properties": {}},
                "artifactRoles": ["source"],
                "verifier": "hash",
            }
        ],
    }

    ready = ToolManifest.from_payload(base)
    assert ready.agent_ready is True

    without_hash = dict(base)
    without_hash["packageSha256"] = ""
    with pytest.raises(ValueError, match="packageSha256"):
        ToolManifest.from_payload(without_hash)

    secret_bearing = dict(base)
    secret_bearing["metadata"] = {"apiKey": "must-not-be-stored"}
    with pytest.raises(ValueError, match="secret"):
        ToolManifest.from_payload(secret_bearing)


def test_capability_snapshot_includes_honest_tool_suite_readiness() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        snapshot = service_for(Path(temp_dir)).snapshot()

    assert snapshot["toolSuite"]["summary"]["tools"] >= 40
    assert snapshot["summary"]["selectedTools"] == snapshot["toolSuite"]["summary"]["tools"]
    assert snapshot["summary"]["agentReadyTools"] >= 10


def test_tool_suite_search_defers_operations_and_finds_verified_pandoc() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        service = service_for(Path(temp_dir))
        result = service.search_tool_suite(
            {
                "query": "semantic document conversion",
                "agentReadyOnly": True,
            }
        )

    assert result["results"][0]["toolId"] == "tool.pandoc"
    assert result["results"][0]["agentReady"] is True
    assert "operations" not in result["results"][0]
    assert result["summary"]["operationsDeferred"] is True


def test_real_pandoc_tool_operation_is_schema_and_artifact_aware() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        source = root / "source.md"
        output = root / "result.docx"
        source.write_text(
            "# Agent extension proof\n\n"
            "This document proves **typed** Pandoc conversion.\n",
            encoding="utf-8",
        )
        service = service_for(root)
        descriptor = service.adapters.descriptor("document.pandoc")
        if not descriptor.supports_execution:
            pytest.skip("Verified managed Pandoc installation is not on this worker")

        invalid = service.execute_tool_operation(
            {
                "toolId": "tool.pandoc",
                "operationId": "document.convert",
                "arguments": {"path": str(source)},
            }
        )
        converted = service.execute_tool_operation(
            {
                "toolId": "tool.pandoc",
                "operationId": "document.convert",
                "capabilityId": "document.office-conversion",
                "arguments": {
                    "path": str(source),
                    "outputPath": str(output),
                    "inputFormat": "markdown",
                    "outputFormat": "docx",
                    "metadata": {"title": "Neyvia proof"},
                },
            }
        )

        assert invalid["status"] == "invalid_arguments"
        assert converted["ok"] is True, converted
        assert converted["status"] == "completed"
        assert converted["inputValidation"]["valid"] is True
        assert converted["outputValidation"]["valid"] is True
        assert converted["result"]["verification"]["status"] == "passed"
        assert converted["result"]["verification"]["mode"] == "pandoc-readback"
        assert converted["toolReceipt"]["selectedVersion"] == "3.10.1"
        assert converted["result"]["referenceDocSha256"] == (
            "a5384e111d76b8589de09ba66f82039ab445c9d3ea96c1e73dae963cc9c58d56"
        )
        assert converted["result"]["luaFilters"][0]["sha256"] == (
            "0f4520a882af74026251e5bed1a424996d73bdea9af3060140fe4de97fd685af"
        )
        assert (
            converted["result"]["normalization"]["bulletLevelsNormalized"]
            > 0
        )
        assert output.is_file() and output.stat().st_size > 0
        with ZipFile(output) as package:
            numbering_xml = package.read("word/numbering.xml").decode("utf-8")
        assert "Symbol" not in numbering_xml
        assert "•" in numbering_xml
        assert len(converted["artifactReceipt"]["artifacts"]) == 2
        assert len(converted["artifactReceipt"]["relations"]) == 1
        assert (
            converted["artifactReceipt"]["relations"][0]["relation"]
            == "exported_from"
        )


def test_real_libreoffice_tool_operation_is_isolated_and_verified() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        source = root / "source.docx"
        output = root / "rendered.pdf"
        source.write_bytes(
            (
                ROOT
                / "config"
                / "reference_documents"
                / "neyvia-pandoc-reference.docx"
            ).read_bytes()
        )
        service = service_for(root)
        descriptor = service.adapters.descriptor("document.libreoffice")
        if not descriptor.supports_execution:
            pytest.skip(
                "Verified managed LibreOffice installation is not on this worker"
            )

        version = service.execute_tool_operation(
            {
                "toolId": "tool.libreoffice",
                "operationId": "office.version",
                "arguments": {},
            }
        )
        rendered = service.execute_tool_operation(
            {
                "toolId": "tool.libreoffice",
                "operationId": "office.render-pdf",
                "capabilityId": "document.office-conversion",
                "arguments": {
                    "path": str(source),
                    "outputPath": str(output),
                    "timeoutSeconds": 300,
                },
            }
        )

        assert version["ok"] is True, version
        assert version["result"]["profileIsolation"] is True
        assert version["toolReceipt"]["selectedVersion"] == "26.2.4.2"
        assert rendered["ok"] is True, rendered
        assert rendered["status"] == "completed"
        assert rendered["inputValidation"]["valid"] is True
        assert rendered["outputValidation"]["valid"] is True
        assert rendered["result"]["verification"]["status"] == "passed"
        assert (
            rendered["result"]["verification"]["mode"]
            == "pdfinfo-page-count"
        )
        assert rendered["result"]["verification"]["pageCount"] >= 1
        assert rendered["result"]["profileIsolation"] is True
        assert output.is_file() and output.stat().st_size > 0
        assert len(rendered["artifactReceipt"]["artifacts"]) == 2
        assert (
            rendered["artifactReceipt"]["relations"][0]["relation"]
            == "rendered_from"
        )


def test_real_marketplace_wasmtime_operation_is_resource_bounded() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        wasm = root / "health.wasm"
        # (module (func (export "health"))) encoded as a minimal core module.
        wasm.write_bytes(
            bytes.fromhex(
                "0061736d01000000"
                "010401600000"
                "03020100"
                "070a01066865616c74680000"
                "0a040102000b"
            )
        )
        service = service_for(root)
        descriptor = service.adapters.descriptor("marketplace.wasmtime")
        if not descriptor.supports_execution:
            pytest.skip("Verified managed Wasmtime installation is not on this worker")

        result = service.execute_tool_operation(
            {
                "toolId": "tool.wasmtime",
                "operationId": "marketplace.smoke-test-wasm",
                "approvedPermissions": ["process.execute"],
                "arguments": {
                    "entrypoint": str(wasm),
                    "healthTarget": "health",
                    "timeoutSeconds": 10,
                },
            }
        )

        assert result["ok"] is True, result
        assert result["outputValidation"]["valid"] is True
        assert result["result"]["filesystemAccess"] == "none"
        assert result["result"]["networkAccess"] == "none"
        assert result["result"]["inheritedEnvironment"] == []
        assert result["result"]["limits"] == {
            "timeoutSeconds": 10,
            "fuel": 10_000_000,
            "maxMemoryBytes": 256 * 1024 * 1024,
            "maxWasmStackBytes": 2 * 1024 * 1024,
            "parentProcessTimeoutSeconds": 15,
        }


def test_real_marketplace_syft_and_grype_operations_share_a_valid_sbom() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        source = root / "module"
        source.mkdir()
        (source / "package.json").write_text(
            json.dumps(
                {
                    "name": "neyvia-marketplace-proof",
                    "version": "0.1.0",
                    "license": "Apache-2.0",
                }
            ),
            encoding="utf-8",
        )
        sbom = root / "module.spdx.json"
        service = service_for(root)
        syft = service.adapters.descriptor("marketplace.syft")
        grype = service.adapters.descriptor("marketplace.grype")
        if not syft.supports_execution or not grype.supports_execution:
            pytest.skip("Verified managed Syft and Grype are not on this worker")

        generated = service.execute_tool_operation(
            {
                "toolId": "tool.syft",
                "operationId": "marketplace.generate-sbom",
                "approvedPermissions": [
                    "artifact.write",
                    "process.execute",
                ],
                "arguments": {
                    "path": str(source),
                    "outputPath": str(sbom),
                    "format": "spdx-json",
                },
            }
        )
        scanned = service.execute_tool_operation(
            {
                "toolId": "tool.grype",
                "operationId": "marketplace.scan-vulnerabilities",
                "approvedPermissions": ["process.execute"],
                "arguments": {
                    "sbomPath": str(sbom),
                    "failOn": "high",
                    "updateDatabase": False,
                },
            }
        )

        assert generated["ok"] is True, generated
        assert generated["outputValidation"]["valid"] is True
        assert generated["result"]["sha256"] == hashlib.sha256(
            sbom.read_bytes()
        ).hexdigest()
        assert scanned["ok"] is True, scanned
        assert scanned["outputValidation"]["valid"] is True
        assert scanned["result"]["blockingFindingCount"] == 0
        assert isinstance(scanned["result"]["database"], dict)


def test_real_marketplace_defender_operation_is_no_remediation_and_hashed() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        target = root / "clean-module.txt"
        target.write_text("Neyvia marketplace clean scan proof.", encoding="utf-8")
        service = service_for(root)
        descriptor = service.adapters.descriptor("marketplace.defender")
        if not descriptor.supports_execution:
            pytest.skip("Microsoft Defender CLI is not available on this worker")
        assert descriptor.metadata["runtimeIdentityVerified"] is True
        assert descriptor.metadata["resolvedVersion"]
        assert descriptor.metadata["resolvedSha256"] == descriptor.metadata["packageSha256"]

        result = service.execute_tool_operation(
            {
                "toolId": "tool.windows-defender",
                "operationId": "marketplace.scan-malware",
                "approvedPermissions": ["process.execute"],
                "arguments": {"path": str(target), "timeoutSeconds": 120},
            }
        )

        assert result["ok"] is True, result
        assert result["outputValidation"]["valid"] is True
        assert result["result"]["passed"] is True
        scanner = Path(result["result"]["scannerPath"])
        assert result["result"]["scannerSha256"] == hashlib.sha256(
            scanner.read_bytes()
        ).hexdigest()


def test_marketplace_direct_tool_handlers_reject_paths_outside_workspace() -> None:
    with (
        tempfile.TemporaryDirectory() as temp_dir,
        tempfile.TemporaryDirectory() as outside_dir,
    ):
        root = Path(temp_dir)
        outside = Path(outside_dir) / "module"
        outside.mkdir()
        service = service_for(root)
        descriptor = service.adapters.descriptor("marketplace.syft")
        if not descriptor.supports_execution:
            pytest.skip("Verified managed Syft installation is not on this worker")

        result = service.adapters.execute(
            "marketplace.syft",
            {
                "operation": "generate_sbom",
                "path": str(outside),
                "outputPath": str(root / "outside.spdx.json"),
            },
        )

        assert result["ok"] is False
        assert result["status"] == "failed"
        assert "limited to the active workspace" in result["result"]["error"]


def test_external_adapter_session_is_scoped_secretless_and_disconnectable() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        service = service_for(Path(temp_dir))
        blocked = service.register_adapter_session(
            {
                "adapterId": "device.apple-remote",
                "transport": "remote_runner",
            }
        )
        with pytest.raises(ValueError):
            service.register_adapter_session(
                {
                    "adapterId": "device.apple-remote",
                    "transport": "remote_runner",
                    "approved": True,
                    "token": "must-not-be-persisted",
                }
            )
        with pytest.raises(ValueError):
            service.register_adapter_session(
                {
                    "adapterId": "device.apple-remote",
                    "transport": "remote_runner",
                    "approved": True,
                    "metadata": {"credentials": {"apiKey": "nested-secret"}},
                }
            )
        connected = service.register_adapter_session(
            {
                "adapterId": "device.apple-remote",
                "label": "Mac Studio Xcode runner",
                "transport": "remote_runner",
                "endpoint": "runner://mac-studio",
                "authRef": "credential://apple-runner",
                "capabilities": ["xcode.build", "simulator.run"],
                "grantedPermissions": ["artifact.read", "artifact.write"],
                "approved": True,
            }
        )
        descriptor = service.adapters.descriptor("device.apple-remote")
        with pytest.raises(PermissionError):
            service.heartbeat_adapter_session(
                {
                    "sessionId": connected["session"]["sessionId"],
                    "heartbeatKey": "wrong-key",
                }
            )
        heartbeat = service.heartbeat_adapter_session(
            {
                "sessionId": connected["session"]["sessionId"],
                "heartbeatKey": connected["heartbeatKey"],
            }
        )
        disconnect_blocked = service.disconnect_adapter_session(
            {"sessionId": connected["session"]["sessionId"]}
        )
        disconnected = service.disconnect_adapter_session(
            {
                "sessionId": connected["session"]["sessionId"],
                "approved": True,
            }
        )

    assert blocked["status"] == "approval_required"
    assert connected["status"] == "connected"
    assert "heartbeatKeyHash" not in connected["session"]
    assert descriptor.available is True
    assert descriptor.supports_execution is False
    assert heartbeat["status"] == "connected"
    assert disconnect_blocked["status"] == "approval_required"
    assert disconnected["status"] == "disconnected"


def test_builtin_adapter_executes_real_file_inspection() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        source = root / "source.txt"
        source.write_text("N-E-Y-V-I-A capability proof", encoding="utf-8")
        adapters = CapabilityAdapterRegistry(root)

        result = adapters.execute(
            "builtin.artifact.inspect",
            {"path": str(source)},
        )

    assert result["ok"] is True
    assert result["status"] == "completed"
    assert result["result"]["sizeBytes"] > 0
    assert len(result["result"]["sha256"]) == 64


def test_pdf_adapter_executes_a_bounded_real_handler(monkeypatch: pytest.MonkeyPatch) -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        source = root / "source.pdf"
        source.write_bytes(b"%PDF-1.7\n")
        adapters = CapabilityAdapterRegistry(root)
        adapters.register(
            AdapterDescriptor(
                adapter_id="pdf.pdftotext",
                label="Poppler pdftotext",
                kind="external_executable",
                available=True,
                executable="pdftotext",
                supports_execution=True,
            ),
            adapters._execute_pdftotext,
        )

        def fake_run(
            argv: list[str],
            *,
            timeout: int,
            cwd: Path | None = None,
            text: bool = True,
        ) -> subprocess.CompletedProcess[str]:
            del timeout, cwd, text
            Path(argv[-1]).write_text("Page one\fPage two\f", encoding="utf-8")
            return subprocess.CompletedProcess(argv, 0, "", "")

        monkeypatch.setattr(adapters, "_completed_process", fake_run)
        result = adapters.execute(
            "pdf.pdftotext",
            {
                "path": str(source),
                "firstPage": 1,
                "lastPage": 2,
                "maxChars": 1_000,
            },
        )

    assert result["ok"] is True
    assert result["status"] == "completed"
    assert result["result"]["pageCountExtracted"] == 2
    assert result["result"]["text"].startswith("Page one")
    assert result["result"]["engine"] == "poppler-pdftotext"


def test_android_adapter_requires_explicit_approval_for_device_mutations() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        adapters = CapabilityAdapterRegistry(Path(temp_dir))
        adapters.register(
            AdapterDescriptor(
                adapter_id="device.android",
                label="Android ADB",
                kind="external_executable",
                available=True,
                executable="adb",
                supports_execution=True,
            ),
            adapters._execute_android,
        )
        result = adapters.execute(
            "device.android",
            {"operation": "tap", "x": 10, "y": 20},
        )

    assert result["ok"] is False
    assert result["status"] == "approval_required"
    assert result["result"]["requiredPermission"] == "external.side_effect"


def test_artifact_graph_hashes_persists_and_returns_lineage() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        source_path = root / "source.md"
        result_path = root / "result.pdf"
        source_path.write_text("# Source", encoding="utf-8")
        result_path.write_bytes(b"%PDF-1.7\nproof")
        graph = ArtifactGraph(root)
        source = graph.register(path=source_path, source="upload")
        result = graph.register(path=result_path, source="capability-run")
        relation = graph.relate(
            source["artifactId"],
            result["artifactId"],
            "compiled_from",
            capability_id="document.latex-production",
            run_id="caprun_proof",
        )

        restarted = ArtifactGraph(root)
        lineage = restarted.lineage(result["artifactId"], direction="ancestors")

    assert lineage["schema"] == ARTIFACT_GRAPH_SCHEMA
    assert lineage["summary"] == {"artifactCount": 2, "relationCount": 1}
    assert relation["relation"] == "compiled_from"
    assert all(item["sha256"] for item in lineage["artifacts"])


def test_artifact_graph_rejects_unknown_or_self_relations() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        graph = ArtifactGraph(Path(temp_dir))
        item = graph.register(artifact_id="artifact_one", name="One")
        with pytest.raises(ValueError):
            graph.relate(item["artifactId"], item["artifactId"], "derived_from")
        with pytest.raises(KeyError):
            graph.relate(item["artifactId"], "artifact_missing", "derived_from")


def test_run_preview_lifecycle_is_durable_and_terminal() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        service = service_for(root)
        plan = service.plan({"goal": "create a cited literature review"})
        run = service.create_run({"planId": plan["planId"]})
        live = service.record_preview(
            {
                "runId": run["runId"],
                "phase": "live",
                "kind": "source_matrix",
                "summary": "Compared four sources",
                "payload": {"sources": 4},
            }
        )
        finished = service.finish_run(
            {
                "runId": run["runId"],
                "status": "completed",
                "summary": "Review complete",
            }
        )
        restarted = service_for(root)
        persisted = restarted.get_run(run["runId"])

        with pytest.raises(RuntimeError):
            restarted.record_preview(
                {
                    "runId": run["runId"],
                    "phase": "live",
                    "kind": "late",
                }
            )

    assert run["schema"] == CAPABILITY_RUN_SCHEMA
    assert live["status"] == "running"
    assert finished["status"] == "completed"
    assert len(persisted["previewEvents"]) == 3


def test_execute_capability_fails_closed_for_agent_delegation_and_approval() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        service = service_for(Path(temp_dir))
        delegated = service.execute_capability(
            {
                "capabilityId": "research.literature-review",
                "permissionMode": "workspace_safe",
            }
        )
        approval = service.execute_capability(
            {
                "capabilityId": "ai.model-training",
                "permissionMode": "workspace_safe",
            }
        )

    assert delegated["status"] == "delegation_required"
    assert delegated["handoff"]["runtime"] == "neyvia.stage_scheduler"
    assert approval["status"] == "approval_required"
    assert "compute.spend" in approval["permissionSummary"]["approvalRequired"]


def test_progressive_tools_expose_search_describe_plan_and_lineage() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        service = service_for(Path(temp_dir))
        surface = ProgressiveToolSurface()
        register_with_progressive_surface(surface, service)

        names = {item["name"] for item in surface.list_tools()}
        result = surface.call(
            "capability.search",
            {"query": "PowerPoint presentation", "limit": 5},
        )
        security_scope = {
            "target": "fixture.local",
            "environment": "lab",
            "mode": "passive",
            "allowedTargets": ["fixture.local"],
            "allowedActionClasses": ["reconnaissance"],
        }
        security_plan = surface.call(
            "security.purple.plan",
            {"scope": security_scope},
        )
        blocked_action = surface.call(
            "security.action.evaluate",
            {
                "scope": security_scope,
                "action": {
                    "target": "outside.local",
                    "actionClass": "reconnaissance",
                    "active": False,
                },
            },
        )

    assert {
        "capability.search",
        "capability.describe",
        "capability.plan",
        "capability.execute",
        "tool.suite.search",
        "tool.suite.describe",
        "tool.suite.execute",
        "artifact.register",
        "artifact.lineage",
        "tool.author.adapt",
        "tool.author.execute",
        "computer_use.verify",
        "computer_use.dispatch_verification",
        "security.runtime.audit",
        "security.scope.validate",
        "security.purple.plan",
        "security.action.evaluate",
    }.issubset(names)
    assert result["results"][0]["capabilityId"] == "office.presentation-authoring"
    assert security_plan["ready"] is True
    assert blocked_action["allowed"] is False
    assert all("inputSchema" not in item for item in surface.list_tools())


def test_custom_pack_validation_requires_approval_and_reloads_catalog() -> None:
    pack = {
        "packId": "custom.archaeology",
        "name": "Archaeology",
        "description": "Evidence-led archaeology workflows.",
        "domains": ["archaeology"],
        "roles": ["archaeologist"],
        "capabilities": [
            {
                "capabilityId": "archaeology.site-analysis",
                "name": "Site analysis",
                "description": "Organize context, layers, finds, dates, and competing interpretations.",
                "verbs": ["analyze", "excavate", "date"],
                "roles": ["archaeologist"],
                "inputTypes": ["map", "image", "record"],
                "outputTypes": ["site-report"],
                "adapter": "neyvia.agent",
                "requiredPermissions": ["artifact.read", "artifact.write"],
            }
        ],
    }
    with tempfile.TemporaryDirectory() as temp_dir:
        service = service_for(Path(temp_dir))
        validation = service.validate_pack({"pack": pack})
        blocked = service.save_pack({"pack": pack})
        saved = service.save_pack({"pack": pack, "approved": True})
        result = service.search({"query": "archaeology excavation site"})
        restarted = service_for(Path(temp_dir))

    assert validation["valid"] is True
    assert blocked["status"] == "approval_required"
    assert saved["status"] == "saved"
    assert result["results"][0]["capabilityId"] == "archaeology.site-analysis"
    assert "custom.archaeology" in restarted.registry.packs


def test_invalid_custom_pack_file_does_not_break_builtin_catalog() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        custom = root / ".agent_control" / "capability_packs"
        custom.mkdir(parents=True)
        (custom / "broken.json").write_text("{not json", encoding="utf-8")
        service = service_for(root)
        snapshot = service.snapshot()

    assert snapshot["summary"]["packs"] >= 15
    assert snapshot["catalog"]["summary"]["loadErrors"] == 1
    assert "broken.json" in snapshot["catalog"]["loadErrors"][0]["path"]


def test_ui_contract_is_behavioral_and_leaves_visuals_to_cursor() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        contract = service_for(Path(temp_dir)).ui_contract()

    assert contract["schema"] == CAPABILITY_UI_CONTRACT_SCHEMA
    assert contract["ownerBoundary"]["visualImplementation"] == "Cursor"
    assert "running" in contract["lifecycle"]["runStatuses"]
    command_names = {item["name"] for item in contract["commands"]}
    assert "search_capabilities_command" in command_names
    assert "record_capability_preview_command" in command_names


def test_benchmark_emits_budget_and_ten_x_claim_policy() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        benchmark = service_for(Path(temp_dir)).benchmark(
            {"iterations": 12, "warmups": 2}
        )

    assert benchmark["schema"] == CAPABILITY_BENCHMARK_SCHEMA
    assert benchmark["search"]["status"] == "pass"
    assert benchmark["search"]["p95Ms"] <= benchmark["search"]["budgetP95Ms"]
    assert benchmark["tenXAcceptance"]["baselineRequired"] is True
    assert benchmark["telemetry"]["schema"] == "neyvia.capability_telemetry.v1"


def test_mcp_progressive_surface_discovers_and_calls_capability_tools() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        server = NeyviaMCPServer(Path(temp_dir))
        listed = server.handle(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/list",
                "params": {"includeSchemas": False},
            }
        )
        called = server.handle(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "capability.search",
                    "arguments": {"query": "literature review", "limit": 4},
                },
            }
        )

    tool_names = {item["name"] for item in listed["result"]["tools"]}
    assert "capability.search" in tool_names
    assert called["result"]["structuredContent"]["results"][0]["capabilityId"] == (
        "research.literature-review"
    )


def test_web_backend_exposes_stable_capability_commands() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        backend = FluxioWebBackend(root, root)
        snapshot = backend.dispatch("get_capability_os_snapshot_command", {})
        contract = backend.dispatch("get_capability_ui_contract_command", {})
        search = backend.dispatch(
            "search_capabilities_command",
            {"query": "network architecture", "limit": 5},
        )
        plan = backend.dispatch(
            "plan_capability_run_command",
            {
                "goal": "design a network architecture",
                "permissionMode": "review_only",
            },
        )
        run = backend.dispatch(
            "create_capability_run_command",
            {"planId": plan["planId"]},
        )
        loaded = backend.dispatch(
            "get_capability_run_command",
            {"runId": run["runId"]},
        )
        security_validation = backend.dispatch(
            "validate_security_scope_command",
            {
                "scope": {
                    "target": "fixture.local",
                    "environment": "lab",
                    "mode": "passive",
                }
            },
        )
        security_plan = backend.dispatch(
            "build_purple_team_plan_command",
            {"scope": security_validation["scope"]},
        )

    assert snapshot["schema"] == CAPABILITY_OS_SNAPSHOT_SCHEMA
    assert contract["schema"] == CAPABILITY_UI_CONTRACT_SCHEMA
    assert search["results"][0]["capabilityId"] == "software.network-architecture"
    assert plan["schema"] == CAPABILITY_PLAN_SCHEMA
    assert loaded["runId"] == run["runId"]
    assert security_validation["valid"] is True
    assert security_plan["ready"] is True


def test_warm_search_meets_local_catalog_budget() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        service = service_for(Path(temp_dir))
        for _ in range(5):
            service.registry.search("OCR scanned PDF and citations")
        durations: list[float] = []
        for _ in range(30):
            started = time.perf_counter()
            service.registry.search("Unity game mod playtest and Android export")
            durations.append((time.perf_counter() - started) * 1000.0)

    durations.sort()
    p95 = durations[int(len(durations) * 0.95) - 1]
    assert p95 < 50.0


def test_tool_factory_adapts_validates_and_persists_mcp_definition() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        service = service_for(Path(temp_dir))
        adapted = service.adapt_authored_tool(
            {
                "sourceType": "mcp",
                "adapterId": "browser.firefox-bidi",
                "source": {
                    "name": "inspect_page",
                    "description": "Inspect a page through an external bridge.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"url": {"type": "string"}},
                    },
                },
            }
        )
        blocked = service.save_authored_tool({"tool": adapted["manifest"]})
        saved = service.save_authored_tool(
            {"tool": adapted["manifest"], "approved": True}
        )
        described = service.describe_authored_tool(
            adapted["manifest"]["toolId"]
        )
        unified_search = service.search(
            {"query": "inspect page external bridge"}
        )

    assert adapted["status"] == "draft"
    assert adapted["validation"]["valid"] is True
    assert blocked["status"] == "approval_required"
    assert saved["status"] == "saved"
    assert described["kind"] == "delegated"
    assert described["available"] is False
    assert unified_search["authoredTools"][0]["toolId"] == described["toolId"]


def test_authored_command_tool_executes_real_argv_without_shell() -> None:
    manifest = {
        "schema": "neyvia.authored_tool.v1",
        "toolId": "custom.json-echo",
        "name": "JSON echo",
        "description": "Emit one input as JSON through the discovered Python runtime.",
        "kind": "command",
        "version": "1.0.0",
        "permissions": ["process.execute"],
        "inputSchema": {
            "type": "object",
            "required": ["value"],
            "properties": {"value": {"type": "string"}},
        },
        "outputSchema": {"type": "object"},
        "command": {
            "adapterId": "runtime.python",
            "argvTemplate": [
                "-c",
                "import json,sys; print(json.dumps({'value':sys.argv[1]}))",
                "{{input.value}}",
            ],
            "workingDirectory": ".",
            "timeoutSeconds": 15,
            "outputParser": "json",
        },
    }
    with tempfile.TemporaryDirectory() as temp_dir:
        service = service_for(Path(temp_dir))
        saved = service.save_authored_tool(
            {"tool": manifest, "approved": True}
        )
        result = service.execute_authored_tool(
            {
                "toolId": manifest["toolId"],
                "arguments": {"value": "hello; this is data, not shell"},
            }
        )

    assert saved["status"] == "saved"
    assert result["ok"] is True
    assert result["output"] == {"value": "hello; this is data, not shell"}
    assert result["argvCount"] == 4
    assert result["telemetry"]["schema"] == "neyvia.capability_telemetry.v1"


def test_capability_service_mcp_broker_has_no_implicit_demo() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        service = CapabilityService(temp_dir)
        snapshot = service.mcp_broker_snapshot()

    assert snapshot["configSource"] == "empty"
    assert snapshot["servers"] == []


def test_capability_service_mcp_commands_use_configured_server_and_receipt() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        config_path = root / ".agent_control" / "mcp_broker.json"
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(
            json.dumps(
                {
                    "schema": "neyvia.mcp_broker_config.v1",
                    "servers": {
                        "workspace": {
                            "transport": "stub",
                            "authState": "authenticated",
                            "tools": [
                                {
                                    "name": "inspect",
                                    "description": "Inspect bounded workspace input.",
                                    "inputSchema": {
                                        "type": "object",
                                        "properties": {"query": {"type": "string"}},
                                        "required": ["query"],
                                    },
                                    "outputSchema": {"type": "object"},
                                    "annotations": {"readOnlyHint": True},
                                }
                            ],
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        service = CapabilityService(root)
        snapshot = service.mcp_broker_snapshot()
        searched = service.search_mcp_tools({"query": "inspect"})
        described = service.describe_mcp_tool(
            {"server": "workspace", "tool": "inspect"}
        )
        receipt = service.call_mcp_tool(
            {
                "server": "workspace",
                "tool": "inspect",
                "arguments": {"query": "bounded"},
            }
        )

    assert snapshot["servers"][0]["name"] == "workspace"
    assert searched["tools"][0]["qualifiedName"] == "mcp.workspace.inspect"
    assert "inputSchema" not in searched["tools"][0]
    assert described["inputSchema"]["required"] == ["query"]
    assert receipt["ok"] is True
    assert receipt["status"] == "completed"
    assert receipt["receipt_path"].endswith(".json")


def test_computer_use_twin_metrics_measure_accuracy_determinism_and_compactness() -> None:
    receipt = {
        "status": "passed",
        "pass": True,
        "baseUrl": "http://127.0.0.1:1420",
        "durationMs": 120.0,
        "treeOmitted": True,
        "results": [
            {"flow": "control_room", "pass": True, "skipped": False},
            {"flow": "surface_navigation", "pass": True, "skipped": False},
        ],
    }
    metrics = summarize_cu_receipts([receipt, dict(receipt)])

    assert metrics["flowSuccessRate"] == 1.0
    assert metrics["deterministicAgreement"] == 1.0
    assert metrics["latency"]["p95Ms"] == 120.0
    assert metrics["structuredTreeOmitted"] is True
    assert metrics["liveReceiptCount"] == 2


def test_computer_use_twin_replay_is_labeled_and_cannot_make_live_claim() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        replay = root / "recorded-cu.json"
        replay.write_text(
            json.dumps(
                {
                    "status": "passed",
                    "pass": True,
                    "baseUrl": "http://127.0.0.1:1420",
                    "durationMs": 100.0,
                    "treeOmitted": True,
                    "results": [
                        {
                            "flow": "control_room",
                            "pass": True,
                            "skipped": False,
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        twin = ComputerUseTwinService(root)
        saved = twin.save_spec(
            {
                "name": "Recorded unstable-app check",
                "mode": "replay",
                "flows": ["control_room"],
                "replayReceiptPath": str(replay),
            },
            approved=True,
        )
        result = twin.run(saved["spec"]["specId"])

    assert result["schema"] == CU_TWIN_RUN_SCHEMA
    assert result["evidenceMode"] == "replay"
    assert result["liveProof"] is False
    assert result["comparison"]["comparativeClaimAllowed"] is False
    assert result["receipts"][0]["results"] == [
        {
            "flow": "control_room",
            "status": None,
            "pass": True,
            "skipped": False,
            "reason": "",
        }
    ]


def test_computer_use_twin_can_queue_another_browser_worker_without_nas_fallback() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        twin = ComputerUseTwinService(Path(temp_dir))
        saved = twin.save_spec(
            {
                "name": "Remote candidate verification",
                "mode": "live",
                "baseUrl": "http://127.0.0.1:1420",
                "flows": ["control_room"],
            },
            approved=True,
        )
        dispatched = twin.dispatch(
            saved["spec"]["specId"],
            preferred_host="ZENPAUL",
        )

    assert dispatched["status"] == "queued"
    assert dispatched["job"]["jobKind"] == "browser_verify"
    assert dispatched["job"]["preferredHost"] == "ZENPAUL"
    assert dispatched["job"]["payload"]["runner"] == "computer_use_twin"
    assert isinstance(dispatched["job"]["payload"]["twinSpec"], dict)
    assert dispatched["nasExecutionAllowed"] is False
    assert "computer.use.isolated" in dispatched["requiredCapabilities"]


def test_primary_computer_use_verifier_replay_cannot_count_as_live_change_proof() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        replay = root / "recorded-cu.json"
        replay.write_text(
            json.dumps(
                {
                    "status": "passed",
                    "pass": True,
                    "baseUrl": "http://127.0.0.1:1420",
                    "durationMs": 80.0,
                    "treeOmitted": True,
                    "results": [
                        {
                            "flow": "control_room",
                            "pass": True,
                            "skipped": False,
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        verifier = ComputerUseVerifierService(root)
        blocked = verifier.verify(
            {
                "mode": "replay",
                "flows": ["control_room"],
                "replayReceiptPath": str(replay),
            }
        )
        result = verifier.verify(
            {
                "changeId": "change-123",
                "mode": "replay",
                "flows": ["control_room"],
                "replayReceiptPath": str(replay),
                "approved": True,
            }
        )

    assert blocked["status"] == "approval_required"
    assert result["schema"] == COMPUTER_USE_VERIFICATION_SCHEMA
    assert result["status"] == "failed"
    assert result["liveProof"] is False
    assert result["claims"]["functionalChangeVerified"] is False
    assert result["claims"]["comparisonAllowed"] is False
    assert result["flows"][0]["flow"] == "control_room"
    assert result["flows"][0]["pass"] is True


def test_portable_computer_use_worker_job_does_not_depend_on_controller_paths() -> None:
    receipt = {
        "status": "passed",
        "pass": True,
        "baseUrl": "http://127.0.0.1:1420",
        "durationMs": 75.0,
        "treeOmitted": True,
        "results": [
            {"flow": "control_room", "pass": True, "skipped": False}
        ],
    }
    payload = {
        "runner": "computer_use_twin",
        "twinSpec": {
            "schema": "neyvia.computer_use_twin_spec.v1",
            "specId": "cutwin_portable",
            "name": "Portable replay",
            "mode": "replay",
            "baseUrl": "",
            "flows": ["control_room"],
            "repetitions": 1,
            "baselineReceiptPath": "",
            "replayReceiptPath": "controller-only-path.json",
            "thresholds": {
                "minimumFlowSuccessRate": 1.0,
                "minimumDeterministicAgreement": 1.0,
                "maximumLatencyRatio": 1.0,
                "maximumCompactReceiptBytes": 256000,
                "requireLiveProof": False,
            },
            "metadata": {},
            "createdAt": "2026-07-23T00:00:00+00:00",
        },
        "replayReceipt": receipt,
    }
    with tempfile.TemporaryDirectory() as temp_dir:
        result = execute_cluster_twin_job(payload, root=Path(temp_dir))

    assert result["status"] == "completed"
    assert result["returnCode"] == 0
    assert result["computerUseTwin"]["evidenceMode"] == "replay"
    assert result["artifacts"][0]["kind"] == "computer_use_twin_receipt"


def test_catalog_file_is_json_and_has_unique_ids() -> None:
    payload = json.loads(CATALOG.read_text(encoding="utf-8"))
    pack_ids = [item["packId"] for item in payload["packs"]]
    capability_ids = [
        capability["capabilityId"]
        for pack in payload["packs"]
        for capability in pack["capabilities"]
    ]
    assert len(pack_ids) == len(set(pack_ids))
    assert len(capability_ids) == len(set(capability_ids))


def test_encrypted_chat_typed_compatibility_operation_hides_secrets() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        service = service_for(Path(temp_dir))
        result = service.execute_tool_operation(
            {
                "toolId": "tool.neyvia-encrypted-chat",
                "operationId": "chat.compatibility",
                "arguments": {},
            }
        )

    assert result["ok"] is True, result
    assert result["inputValidation"]["valid"] is True
    assert result["outputValidation"]["valid"] is True
    assert result["result"]["tokensExposed"] is False
    assert result["result"]["credentialPathsExposed"] is False
    assert result["result"]["accounts"]["credentialsExposed"] is False
    assert "credentialsPath" not in json.dumps(result["result"])
    assert "accessToken" not in json.dumps(result["result"])


def test_secret_broker_typed_compatibility_operation_hides_private_state() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        service = service_for(Path(temp_dir))
        result = service.execute_tool_operation(
            {
                "toolId": "tool.neyvia-secret-broker",
                "operationId": "secret.compatibility",
                "arguments": {},
            }
        )

    serialized = json.dumps(result["result"])
    assert result["ok"] is True, result
    assert result["inputValidation"]["valid"] is True
    assert result["outputValidation"]["valid"] is True
    assert result["result"]["sessionKeysExposed"] is False
    assert result["result"]["itemIdsExposed"] is False
    assert result["result"]["secretValuesExposed"] is False
    assert "sessionEnvRef" not in serialized
    assert "appDataDir" not in serialized


def test_p2p_cache_typed_compatibility_reports_verified_unconfigured_sidecar() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        service = service_for(Path(temp_dir))
        result = service.execute_tool_operation(
            {
                "toolId": "tool.neyvia-p2p-cache",
                "operationId": "cache.compatibility",
                "arguments": {},
            }
        )

    assert result["ok"] is True, result
    assert result["inputValidation"]["valid"] is True
    assert result["outputValidation"]["valid"] is True
    assert result["result"]["limitations"]["localCasImplemented"] is True
    assert result["result"]["limitations"]["irohSidecarImplemented"] is True
    assert result["result"]["limitations"]["remoteFetchImplemented"] is True
    assert result["result"]["limitations"]["remoteFetchConfigured"] is False
    assert result["result"]["policy"]["publicDiscoveryDefault"] is False


def test_p2p_provider_typed_status_is_sanitized_and_inactive_by_default() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        service = service_for(Path(temp_dir))
        result = service.execute_tool_operation(
            {
                "toolId": "tool.neyvia-p2p-cache",
                "operationId": "cache.provider-status",
                "arguments": {},
            }
        )

    assert result["ok"] is True, result
    assert result["inputValidation"]["valid"] is True
    assert result["outputValidation"]["valid"] is True
    assert result["result"]["active"] is False
    assert result["result"]["endpointIdsExposed"] is False
    assert result["result"]["ticketsExposed"] is False
