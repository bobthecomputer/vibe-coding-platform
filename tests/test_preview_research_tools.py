from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "web" / "src" / "fluxio" / "FluxioReferenceShell.jsx"
SHELL = ROOT / "web" / "src" / "fluxio" / "FluxioShell.jsx"
STYLE_PATHS = (
    ROOT / "web" / "src" / "fluxio" / "styles.css",
    ROOT / "web" / "src" / "fluxio" / "stylesReference.css",
    ROOT / "web" / "src" / "fluxio" / "stylesReferencePolish.css",
)
TAURI = ROOT / "src-tauri" / "src" / "lib.rs"


def read_fluxio_styles() -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in STYLE_PATHS)


def test_agent_live_exposes_visual_search_and_real_annotation_controls() -> None:
    reference = REFERENCE.read_text(encoding="utf-8")
    styles = read_fluxio_styles()

    assert '["composer:plus:inspiration", "UI inspiration"' in reference
    assert 'data-agent-review-tools="true"' in reference
    assert 'data-agent-preview-selection-layer="true"' in reference
    assert 'aria-label="Annotation comment"' in reference
    assert 'Send annotated region' in reference
    assert 'data-ui-inspiration-tool="true"' in reference
    assert 'data-ui-inspiration-results={inspirationResults.length}' in reference
    assert 'xywh=percent:${rectangle.x}' in reference
    assert "!effectivePreviewReviewOpen &&" in reference
    assert "!effectiveInspirationOpen;" in reference
    assert 'activeAgentToolLaunch === "ui-inspiration"' in reference
    assert "effectivePreviewReviewOpen ||" in reference
    assert "effectiveInspirationOpen ||" in reference
    assert 'className="fluxos-agent-preview-canvas" ref={previewSelectionSurfaceRef}' in reference
    assert ".fluxos-ui-inspiration-grid" in styles


def test_desktop_native_tool_bridge_and_evidence_call_are_wired() -> None:
    shell = SHELL.read_text(encoding="utf-8")
    tauri = TAURI.read_text(encoding="utf-8")

    assert 'normalizedAction === "agent:ui-inspiration-search"' in shell
    assert 'tool: "ui.inspiration.search"' in shell
    assert 'tool: "preview.annotate"' in shell
    assert 'annotationEvidence?.paths?.region' in shell
    assert "async fn get_native_tool_catalog_command" in tauri
    assert "async fn call_native_tool_command" in tauri
    assert '"native-tool-call"' in tauri
    assert '"grant_agent.native_tool_worker"' in tauri
    assert 'matches!(tool, "preview.screenshot" | "preview.annotate")' in tauri
    assert '"native_tool.worker_fallback"' in tauri
