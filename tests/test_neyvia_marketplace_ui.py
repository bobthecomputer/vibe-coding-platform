from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PANEL = ROOT / "web" / "src" / "fluxio" / "NeyviaMarketplacePanel.jsx"
MODEL = ROOT / "web" / "src" / "fluxio" / "neyviaMarketplaceModel.js"
STYLES = ROOT / "web" / "src" / "fluxio" / "neyviaMarketplace.css"
SURFACES = ROOT / "web" / "src" / "fluxio" / "NeyviaShellSurfaces.jsx"


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_marketplace_mount_is_narrow_and_reachable() -> None:
    surfaces = _text(SURFACES)

    assert 'import("./NeyviaMarketplacePanel.jsx")' in surfaces
    assert "lazy, Suspense" in surfaces
    assert 'data-neyvia-lab-action="marketplace"' in surfaces
    assert 'id: "panel:marketplace"' in surfaces
    assert 'panel === "marketplace"' in surfaces
    assert "<NeyviaMarketplacePanel" in surfaces
    assert "onClose={onClose}" in surfaces
    assert "onOpenPanel={onOpenPanel}" in surfaces
    assert "onSetSurface={onSetSurface}" in surfaces


def test_marketplace_exposes_reviewed_lifecycle_commands() -> None:
    panel = _text(PANEL)
    model = _text(MODEL)

    assert '"get_installed_module_catalog_command"' in model
    assert '"get_module_marketplace_toolchain_command"' in model
    assert '"install_module_package_from_paths_command"' in model
    assert '"activate_installed_module_command"' in model
    assert '"disable_module_command"' in model
    assert '"rollback_module_command"' in model
    assert '"neyvia.installed-module-catalog/v1"' in model
    assert '"neyvia.marketplace-toolchain-snapshot/v1"' in model
    assert "get_module_marketplace_browse_command" not in panel
    assert 'data-marketplace-action="activate"' in panel
    assert 'data-marketplace-action="disable"' in panel
    assert 'data-marketplace-action="rollback"' in panel
    assert 'data-marketplace-action="install"' in panel
    assert "runMarketplaceLifecycleAction" in model


def test_marketplace_separates_trust_signature_staging_and_blockers() -> None:
    panel = _text(PANEL)
    model = _text(MODEL)

    for label in (
        "Publisher trust",
        "Signature receipt",
        "Staged activation",
        "Runtime gate",
    ):
        assert label in panel
    assert "publisherTrust" in model
    assert "signatureReceipt" in model
    assert "blockedReasons" in panel


def test_marketplace_accessibility_and_dedicated_responsive_styles() -> None:
    panel = _text(PANEL)
    styles = _text(STYLES)

    assert 'role="dialog"' in panel
    assert 'aria-modal="true"' in panel
    assert 'role="tablist"' in panel
    assert 'role="tabpanel"' in panel
    assert 'tabIndex={tab === id ? 0 : -1}' in panel
    assert "prefers-reduced-motion: reduce" in styles
    assert "button:focus-visible" in styles
    assert "@media (max-width: 560px)" in styles
    assert "neyvia-marketplace-action-row" in styles
    assert "neyvia-marketplace-install" in styles
