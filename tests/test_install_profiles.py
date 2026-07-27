from __future__ import annotations

import json
from pathlib import Path

import pytest

from grant_agent.install_profiles import InstallProfileRegistry


ROOT = Path(__file__).resolve().parents[1]


def test_catalog_separates_thin_core_from_heavy_optional_packs() -> None:
    snapshot = InstallProfileRegistry(ROOT).catalog_snapshot()

    assert snapshot["summary"]["corePackages"] == 9
    assert snapshot["summary"]["optionalPackages"] == 15
    assert all(item["tier"] == "core" for item in snapshot["core"])
    assert all(item["tier"] == "optional" for item in snapshot["optional"])
    assert any(
        item["packageId"] == "core.update-client"
        and item["deliveryState"] == "foundation"
        for item in snapshot["core"]
    )
    assert any(
        item["packageId"] == "pack.ocr-local"
        and item["deliveryState"] == "verified"
        for item in snapshot["optional"]
    )


def test_recommended_profile_is_honest_about_unfinished_core() -> None:
    plan = InstallProfileRegistry(ROOT).resolve("recommended")

    assert plan["selectedOptional"] == ["pack.nas-worker", "pack.ocr-local"]
    assert plan["summary"]["optionalCount"] == 2
    assert plan["readyToInstall"] is False
    assert plan["executionAllowed"] is False
    assert {
        item["packageId"] for item in plan["blockedBy"]
    } >= {
        "core.module-host",
        "core.update-client",
        "core.mesh-identity-client",
    }


def test_profile_inheritance_and_dependencies_are_resolved() -> None:
    plan = InstallProfileRegistry(ROOT).resolve(
        "private-cloud",
        excluded_optional=["pack.folder-sync"],
    )
    package_ids = {item["packageId"] for item in plan["packages"]}

    assert "pack.ocr-local" in package_ids
    assert "pack.mesh-control-plane" in package_ids
    assert "core.mesh-identity-client" in package_ids
    assert "pack.folder-sync" not in package_ids


def test_registry_rejects_dependency_cycles(tmp_path: Path) -> None:
    payload = {
        "schema": "neyvia.install-profiles/v1",
        "packages": [
            {
                "packageId": "core.a",
                "tier": "core",
                "deliveryState": "bundled",
                "installMode": "bundled",
                "resourceClass": "light",
                "dependsOn": ["core.b"],
            },
            {
                "packageId": "core.b",
                "tier": "core",
                "deliveryState": "bundled",
                "installMode": "bundled",
                "resourceClass": "light",
                "dependsOn": ["core.a"],
            },
        ],
        "profiles": [{"profileId": "minimal", "optionalPackages": []}],
    }
    registry_path = tmp_path / "profiles.json"
    registry_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="package dependency cycle"):
        InstallProfileRegistry(tmp_path, registry_path=registry_path)
