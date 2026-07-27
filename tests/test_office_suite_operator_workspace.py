"""Focused Office Suite operator path tests: unavailable, invalid, verified, backend-error."""

from __future__ import annotations

import tempfile
from pathlib import Path
from subprocess import CompletedProcess

import pytest

from grant_agent.capability_adapters import CapabilityAdapterRegistry
from grant_agent.capability_service import CapabilityService


ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "config" / "capability_packs.json"
PANEL = ROOT / "web" / "src" / "fluxio" / "NeyviaOfficeSuitePanel.jsx"


def service_for(root: Path) -> CapabilityService:
    return CapabilityService(root, catalog_path=CATALOG)


def test_office_panel_invalidates_approval_result_and_stale_requests() -> None:
    source = PANEL.read_text(encoding="utf-8")

    assert "const invalidateExecution = () => {" in source
    assert "executeRequestRef.current.controller?.abort();" in source
    assert "setApproved(false);" in source
    assert "setResult(null);" in source
    assert "partitionOfficeFormFields" in source
    assert 'data-office-fields="common"' in source
    assert 'data-office-fields="advanced"' in source
    assert "onChange(fieldKey, event.target.value === \"true\")" in source
    assert "const describeRequestRef = useRef({ requestId: 0, controller: null });" in source
    assert "describeRequestRef.current.requestId !== requestId" in source
    assert "{ signal: controller.signal }" in source


def test_office_suite_live_pandoc_convert_and_libreoffice_render(tmp_path: Path) -> None:
    """Exit-gate path: real convert + render when managed adapters resolve."""
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    # Bind the real tool lock so managed D:\\Neyvia apps resolve.
    service = CapabilityService(workspace, catalog_path=CATALOG)
    lo = service.adapters.descriptor("document.libreoffice")
    pandoc = service.adapters.descriptor("document.pandoc")
    if not (lo.supports_execution and pandoc.supports_execution):
        pytest.skip(
            "Managed LibreOffice/Pandoc adapters are not executable on this host"
        )

    source = workspace / "g2-source.md"
    source.write_text(
        "# G2 Office live proof\n\nReal Pandoc convert and LibreOffice render.\n",
        encoding="utf-8",
    )
    docx = workspace / "g2-pandoc.docx"
    pdf = workspace / "g2-libreoffice.pdf"
    perms = ["artifact.read", "artifact.write", "process.execute"]

    convert = service.execute_tool_operation(
        {
            "toolId": "tool.pandoc",
            "operationId": "document.convert",
            "permissionMode": "workspace_safe",
            "approvedPermissions": perms,
            "arguments": {
                "path": str(source),
                "outputFormat": "docx",
                "outputPath": str(docx),
                "standalone": True,
            },
        }
    )
    assert convert["ok"] is True, convert
    assert convert["status"] == "completed"
    result = convert["result"]
    assert Path(result["outputPath"]).is_file()
    assert result["sha256"]
    assert result["bytes"] > 0
    assert result["verification"]["status"] == "passed"
    assert convert["artifactReceipt"]["relations"]
    assert any(
        row.get("role") == "source" or "source" in str(row.get("metadata") or {})
        for row in convert["artifactReceipt"]["artifacts"]
    ) or any(
        row.get("relation") == "exported_from"
        for row in convert["artifactReceipt"]["relations"]
    )

    render = service.execute_tool_operation(
        {
            "toolId": "tool.libreoffice",
            "operationId": "office.render-pdf",
            "permissionMode": "workspace_safe",
            "approvedPermissions": perms,
            "arguments": {
                "path": str(docx),
                "outputPath": str(pdf),
            },
        }
    )
    assert render["ok"] is True, render
    assert render["status"] == "completed"
    rendered = render["result"]
    assert Path(rendered["outputPath"]).is_file()
    assert rendered["sha256"]
    assert rendered["bytes"] > 0
    assert rendered["verification"]["status"] == "passed"
    assert int(rendered["verification"].get("pageCount") or 0) >= 1
    assert render["artifactReceipt"]["relations"]
    # Editable source survives; render does not consume the docx.
    assert docx.is_file() and docx.stat().st_size > 0
    assert pdf.is_file() and pdf.stat().st_size > 0


def test_office_suite_unavailable_when_adapter_not_executable() -> None:
    """Unavailable: describe is honest; execute returns tool_not_ready or adapter_required."""
    with tempfile.TemporaryDirectory() as temp_dir:
        service = service_for(Path(temp_dir))
        libre = service.describe_tool_suite({"toolId": "tool.libreoffice"})
        pandoc = service.describe_tool_suite({"toolId": "tool.pandoc"})

        assert libre["toolId"] == "tool.libreoffice"
        assert pandoc["toolId"] == "tool.pandoc"
        assert "agentReady" in libre
        assert "operations" in libre

        lo_adapter = service.adapters.descriptor("document.libreoffice")
        if lo_adapter.supports_execution and libre.get("agentReady") is True:
            pytest.skip("LibreOffice is agent-ready on this worker; unavailable path not exercised")

        result = service.execute_tool_operation(
            {
                "toolId": "tool.libreoffice",
                "operationId": "office.version",
                "arguments": {},
            }
        )
        assert result["ok"] is False
        assert result["status"] in {"tool_not_ready", "adapter_required"}


def test_office_suite_invalid_arguments_for_pandoc_convert() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        source = root / "source.md"
        source.write_text("# invalid proof\n", encoding="utf-8")
        service = service_for(root)
        described = service.describe_tool_suite({"toolId": "tool.pandoc"})
        if described.get("agentReady") is not True:
            pytest.skip("Pandoc is not agent-ready; invalid-path still needs ready tool schema gate")

        invalid = service.execute_tool_operation(
            {
                "toolId": "tool.pandoc",
                "operationId": "document.convert",
                "arguments": {"path": str(source)},
            }
        )
        assert invalid["ok"] is False
        assert invalid["status"] == "invalid_arguments"
        assert invalid["inputValidation"]["valid"] is not True


def test_office_suite_verified_inspect_or_skip() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        service = service_for(root)
        lo = service.adapters.descriptor("document.libreoffice")
        pandoc = service.adapters.descriptor("document.pandoc")

        if lo.supports_execution:
            version = service.execute_tool_operation(
                {
                    "toolId": "tool.libreoffice",
                    "operationId": "office.version",
                    "arguments": {},
                }
            )
            assert version["ok"] is True, version
            assert version["status"] == "completed"
            assert version["result"]["profileIsolation"] is True
            assert version["toolReceipt"]["selectedVersion"]
            return

        if pandoc.supports_execution:
            formats = service.execute_tool_operation(
                {
                    "toolId": "tool.pandoc",
                    "operationId": "document.list-formats",
                    "arguments": {},
                }
            )
            assert formats["ok"] is True, formats
            assert formats["status"] == "completed"
            assert formats["result"]["inputFormats"]
            assert formats["result"]["outputFormats"]
            return

        pytest.skip("Neither LibreOffice nor Pandoc verified adapters are executable here")


def test_office_suite_backend_error_unknown_operation() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        service = service_for(Path(temp_dir))
        with pytest.raises(KeyError, match="does not expose operation"):
            service.execute_tool_operation(
                {
                    "toolId": "tool.libreoffice",
                    "operationId": "office.not-a-real-operation",
                    "arguments": {},
                }
            )


def test_office_suite_workspace_file_resolver_rejects_escape(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    inside = workspace / "inside.md"
    inside.write_text("# inside\n", encoding="utf-8")
    outside = tmp_path / "outside.md"
    outside.write_text("# outside\n", encoding="utf-8")
    registry = CapabilityAdapterRegistry(workspace)

    assert registry._resolve_existing_workspace_file(inside) == inside.resolve()
    with pytest.raises(PermissionError, match="active workspace"):
        registry._resolve_existing_workspace_file(outside)
    with pytest.raises(PermissionError, match="active workspace"):
        registry._resolve_existing_workspace_file("../outside.md")


def test_libreoffice_source_path_rejects_workspace_escape(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "outside.docx"
    outside.write_bytes(b"not executed")
    registry = CapabilityAdapterRegistry(workspace)
    monkeypatch.setattr(
        registry,
        "_completed_process",
        lambda *args, **kwargs: CompletedProcess(
            args=[],
            returncode=0,
            stdout="LibreOffice 1",
            stderr="",
        ),
    )

    with pytest.raises(PermissionError, match="active workspace"):
        registry._execute_libreoffice(
            {
                "operation": "convert",
                "path": str(outside),
                "outputFormat": "pdf",
            }
        )


def test_pandoc_source_path_rejects_workspace_escape(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    outside = tmp_path / "outside.md"
    outside.write_text("# outside\n", encoding="utf-8")
    registry = CapabilityAdapterRegistry(workspace)
    monkeypatch.setattr(
        registry,
        "_pandoc_formats",
        lambda *args, **kwargs: (["markdown"], ["docx"]),
    )
    monkeypatch.setattr(
        registry,
        "_completed_process",
        lambda *args, **kwargs: CompletedProcess(
            args=[],
            returncode=0,
            stdout="pandoc 1",
            stderr="",
        ),
    )

    with pytest.raises(PermissionError, match="active workspace"):
        registry._execute_pandoc(
            {
                "operation": "inspect_ast",
                "path": str(outside),
            }
        )
