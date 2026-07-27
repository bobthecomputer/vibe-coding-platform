from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REFERENCE_SHELL = ROOT / "web" / "src" / "fluxio" / "FluxioReferenceShell.jsx"
SHELL = ROOT / "web" / "src" / "fluxio" / "FluxioShell.jsx"
STYLE_PATHS = (
    ROOT / "web" / "src" / "fluxio" / "styles.css",
    ROOT / "web" / "src" / "fluxio" / "stylesReference.css",
    ROOT / "web" / "src" / "fluxio" / "stylesReferencePolish.css",
)
TAURI = ROOT / "src-tauri" / "src" / "lib.rs"


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def read_fluxio_styles() -> str:
    return "\n".join(_text(path) for path in STYLE_PATHS)


def test_agent_home_owns_the_prompt_and_direct_route_menus() -> None:
    reference = _text(REFERENCE_SHELL)
    start = reference.index('<section className="fluxos-agent-start-surface"')
    end = reference.index("{showMissionAgentChrome", start)
    home = reference[start:end]

    assert home.index("<NeyviaEmptyLauncher") < home.index("<FluxioComposer")
    assert "showPackLaunchers={false}" in home
    assert "NeyviaDailyRuntimeSurface" not in reference
    assert "data-agent-start-storage-control" not in home
    assert "<FluxioRouteQuickControls" not in home
    assert "inlineRouteMenus={agentStartRouteMenus}" in home
    assert 'data-agent-inline-route-menu={normalizedLabel}' in reference
    assert 'data-agent-inline-route-menu={control.key}' in reference


def test_route_pill_selection_persists_without_apply_button() -> None:
    shell = _text(SHELL)
    reference = _text(REFERENCE_SHELL)

    assert "handleAgentRouteFieldSelect" in shell
    assert "onFieldSelect: handleAgentRouteFieldSelect" in shell
    assert "saveWorkspacePolicy(nextProfile" in shell
    assert 'onFieldSelect?.("model", value)' in reference
    assert 'onFieldSelect?.("effort", value)' in reference


def test_browser_is_an_agent_preview_tool_not_a_navigation_surface() -> None:
    reference = _text(REFERENCE_SHELL)
    shell = _text(SHELL)

    nav_start = reference.index("const FLUXIO_NAV_ITEMS")
    nav_end = reference.index("];", nav_start)
    assert 'id: "browser"' not in reference[nav_start:nav_end]
    assert '["home", "browser", "workbench"].includes(surface) ? "agent"' in reference
    assert 'normalizedAction === "agent:open-browser" || normalizedAction === "composer:plus:browser"' in shell
    assert 'pushToast("Preview tools opened inside Agent Live."' in shell


def test_desktop_live_summary_and_full_skill_sections_are_wired() -> None:
    tauri = _text(TAURI)
    shell = _text(SHELL)

    assert "async fn get_control_room_summary_command" in tauri
    assert "get_control_room_summary_command," in tauri
    assert '["curated", skillLibrary.curatedPacks]' in shell
    assert '["installed", skillLibrary.userInstalledSkills]' in shell
    assert '["learned", skillLibrary.learnedSkills]' in shell
    assert '["recommended", skillLibrary.recommendedPacks]' in shell


def test_neyvia_home_visual_precedence_is_explicit() -> None:
    styles = read_fluxio_styles()

    assert "/* Final shell restraint: one home surface, one viewport, one real composer. */" in styles
    assert "height: 100dvh !important" in styles
    assert "overflow: hidden !important" in styles
    assert "background: #0b0c0e !important" in styles
