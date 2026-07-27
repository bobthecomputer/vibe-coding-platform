from __future__ import annotations

import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PANEL = ROOT / "web" / "src" / "fluxio" / "NeyviaPersonalMeshPanel.jsx"
MODEL = ROOT / "web" / "src" / "fluxio" / "neyviaPersonalMeshModel.js"
SURFACES = ROOT / "web" / "src" / "fluxio" / "NeyviaShellSurfaces.jsx"
STYLES = ROOT / "web" / "src" / "fluxio" / "neyviaShell.css"


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _theme_properties(source: str, selector: str) -> dict[str, str]:
    match = re.search(re.escape(selector) + r"\s*\{(?P<body>[^}]+)\}", source)
    assert match, f"missing theme block: {selector}"
    return {
        key: value.lower()
        for key, value in re.findall(r"(--mesh-[\w-]+)\s*:\s*(#[0-9a-fA-F]{6})", match.group("body"))
    }


def _relative_luminance(color: str) -> float:
    channels = [int(color[index : index + 2], 16) / 255 for index in (1, 3, 5)]

    def linearize(channel: float) -> float:
        if channel <= 0.04045:
            return channel / 12.92
        return ((channel + 0.055) / 1.055) ** 2.4

    red, green, blue = (linearize(channel) for channel in channels)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _contrast(first: str, second: str) -> float:
    lighter, darker = sorted(
        (_relative_luminance(first), _relative_luminance(second)),
        reverse=True,
    )
    return (lighter + 0.05) / (darker + 0.05)


def test_personal_mesh_dark_and_light_theme_pairs_meet_wcag_aa() -> None:
    styles = _text(STYLES)
    dark = _theme_properties(
        styles,
        '.neyvia-overlay[data-neyvia-panel="personal-mesh"]',
    )
    light = _theme_properties(
        styles,
        '.fluxos-shell[data-neyvia-appearance="light"] '
        '.neyvia-overlay[data-neyvia-panel="personal-mesh"]',
    )

    for theme in (dark, light):
        assert _contrast(theme["--mesh-text"], theme["--mesh-surface"]) >= 7
        assert _contrast(theme["--mesh-muted"], theme["--mesh-surface"]) >= 4.5
        assert _contrast(theme["--mesh-accent"], theme["--mesh-accent-ink"]) >= 4.5

    assert 'background: var(--mesh-surface);' in styles
    assert 'color: var(--mesh-text);' in styles
    assert 'outline: 3px solid var(--mesh-accent);' in styles


def test_personal_mesh_uses_normalized_unavailable_values_and_hides_initial_data() -> None:
    panel = _text(PANEL)
    model = _text(MODEL)

    assert 'export const MESH_UNAVAILABLE = "Unavailable";' in model
    assert "formatBooleanStatus" in panel
    assert "formatValue" in panel
    assert "formatCount" in panel
    assert 'data-state={unavailable ? "unavailable" : "empty"}' in panel
    assert '!hasSnapshot && state === "loading" ? null' in panel
    assert "String(trust?." not in panel
    assert "String(nearbyCompat?." not in panel
    assert "String(syncCompat?." not in panel
    assert "{String(" not in panel


def test_personal_mesh_is_reachable_and_exposes_accessible_dialog_tabs() -> None:
    panel = _text(PANEL)
    surfaces = _text(SURFACES)

    assert 'import("./NeyviaPersonalMeshPanel.jsx")' in surfaces
    assert "lazy, Suspense" in surfaces
    assert 'data-neyvia-lab-action="personal-mesh"' in surfaces
    assert 'id: "panel:personal-mesh"' in surfaces
    assert 'open={panel === "personal-mesh"}' in surfaces
    assert 'role="dialog"' in panel
    assert 'aria-modal="true"' in panel
    assert 'aria-controls={`neyvia-personal-mesh-${id}`}' in panel
    assert 'role="tabpanel"' in panel
    assert 'tabIndex={tab === id ? 0 : -1}' in panel


def test_ui_does_not_claim_unproven_cancellation_success() -> None:
    panel = _text(PANEL)

    assert "cancel_nearby_active_transfer_command" not in panel
    assert "Cancellation awaits cooperative backend proof" in panel
    assert 'className="neyvia-personal-mesh-disabled-action" disabled' in panel
