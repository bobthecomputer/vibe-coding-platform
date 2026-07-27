from pathlib import Path

import pytest

from grant_agent.neyvia_application_contract import (
    _module_to_manifest,
    build_application_registry,
    install_bundled_application,
    load_sdk_applications,
    register_sdk_application,
)
from grant_agent.web_backend import FluxioWebBackend


def _module(target: Path, *, state: str = "active") -> dict:
    return {
        "moduleId": "studio.weather",
        "name": "Weather Studio",
        "summary": "A native weather workspace.",
        "version": "1.0.0",
        "state": state,
        "targetPath": str(target),
        "publisher": {"id": "studio"},
        "runtime": {"kind": "full-app", "entrypoint": "web/index.html"},
        "permissions": [],
        "applicationProjection": {
            "compatibility": {"neyvia": ">=1"},
            "capabilities": [
                {"operationId": "weather.read", "name": "Read weather"},
            ],
            "surfaces": [
                {
                    "surfaceId": "weather.panel",
                    "kind": "embedded",
                    "title": "Weather",
                    "route": "app://weather",
                },
            ],
        },
    }


def test_verified_module_projection_becomes_a_native_application(tmp_path: Path) -> None:
    manifest = _module_to_manifest(_module(tmp_path))

    assert manifest["valid"] is True
    assert manifest["surfaces"] == ["marketplace"]
    assert manifest["presentations"] == ["inline-card"]
    assert manifest["provides"][0]["capabilityId"] == "weather.read"
    assert manifest["entryPointUrl"] == "/api/application/studio.weather/"


def test_inactive_native_application_binds_no_served_entrypoint(tmp_path: Path) -> None:
    manifest = _module_to_manifest(_module(tmp_path, state="installed"))

    assert manifest["entryPointUrl"] is None


def test_sdk_reregistration_updates_metadata_and_adopts_services(tmp_path: Path) -> None:
    register_sdk_application(tmp_path, {
        "applicationId": "external.notes",
        "name": "Notes One",
        "services": ["agents"],
    })
    register_sdk_application(tmp_path, {
        "applicationId": "external.notes",
        "name": "Notes Two",
        "summary": "Updated independently.",
        "services": ["memory"],
    })

    [application] = load_sdk_applications(tmp_path)
    assert application["name"] == "Notes Two"
    assert application["summary"] == "Updated independently."
    assert application["services"] == ["agents", "memory"]


def test_bundled_marketplace_install_is_durable_and_binds_real_app(tmp_path: Path) -> None:
    before = build_application_registry(tmp_path)
    browser_before = next(
        item
        for item in before["availableApplications"]
        if item["applicationId"] == "neyvia.browser"
    )
    assert browser_before["installed"] is False

    receipt = install_bundled_application(
        tmp_path,
        "neyvia.browser",
        requested_by="test-operator",
    )
    after = build_application_registry(tmp_path)
    browser_after = next(
        item
        for item in after["availableApplications"]
        if item["applicationId"] == "neyvia.browser"
    )

    assert receipt["installed"] is True
    assert receipt["launch"] == {"kind": "surface", "target": "browser"}
    assert browser_after["installed"] is True
    assert any(
        item["applicationId"] == "neyvia.browser"
        for item in after["ecosystemApplications"]
    )
    assert any(
        binding["applicationId"] == "neyvia.browser" and binding["capabilities"]
        for binding in after["bindings"]
    )


def test_active_static_application_serves_only_its_surface_assets(tmp_path: Path) -> None:
    web_root = tmp_path / "web"
    web_root.mkdir()
    (web_root / "index.html").write_text("<script src='app.js'></script>", encoding="utf-8")
    (web_root / "app.js").write_text("document.body.dataset.ready='yes'", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("not exposed", encoding="utf-8")

    class Marketplace:
        def installed_catalog(self) -> dict:
            return {"modules": [_module(tmp_path)]}

    backend = object.__new__(FluxioWebBackend)
    backend.module_marketplace = Marketplace()

    asset, content_type = backend._resolve_active_application_asset(
        "studio.weather", "app.js"
    )
    assert asset == web_root / "app.js"
    assert content_type.startswith("text/javascript")
    with pytest.raises(RuntimeError):
        backend._resolve_active_application_asset("studio.weather", "../secret.txt")
