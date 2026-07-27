from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import grant_agent.dependency_inventory as inventory_module
from grant_agent.dependency_inventory import (
    DEPENDENCY_INVENTORY_SCHEMA,
    DependencyInventory,
    DependencyInventoryError,
    inventory_digest,
)


ROOT = Path(__file__).resolve().parents[1]


def _copy_inputs(destination: Path) -> None:
    for relative in DependencyInventory.REQUIRED_INPUTS:
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, target)


def test_real_inventory_is_deterministic_complete_and_honest() -> None:
    first = DependencyInventory(ROOT).build()
    second = DependencyInventory(ROOT).build()

    assert first == second
    assert first["schema"] == DEPENDENCY_INVENTORY_SCHEMA
    assert first["inventorySha256"] == inventory_digest(first)
    assert {item["path"] for item in first["sourceFiles"]} == set(
        DependencyInventory.REQUIRED_INPUTS
    )
    assert first["summary"]["records"] > 1_300
    assert first["summary"]["edges"] > 3_000
    assert first["summary"]["updaterPreflightEligible"] is True

    core = next(item for item in first["packages"] if item["id"] == "core.desktop-shell")
    npm = next(
        item
        for item in first["packages"]
        if item["kind"] == "npm-lock-package"
    )
    python = next(
        item
        for item in first["packages"]
        if item["kind"] == "uv-lock-package"
    )
    assert core["owner"]["value"] == "neyvia-product-maintainers"
    assert core["updateResponsibility"]["value"] == "neyvia-release-engineering"
    assert core["license"]["status"] == "unresolved"
    assert core["releaseScope"] == "logical-install-package"
    assert core["critical"] is False
    assert core["installedSizeBytes"]["status"] == "unresolved"
    assert npm["license"]["status"] == "declared"
    if python["critical"]:
        assert python["license"]["status"] == "declared"
    for item in first["packages"]:
        if (
            item["kind"] in {"npm-lock-package", "uv-lock-package"}
            or item["kind"] == "cargo-lock-package"
        ):
            assert len(item["id"].rsplit("#", 1)[1]) == 64


def test_written_inventory_rebuild_detects_report_and_source_tamper(
    tmp_path: Path,
) -> None:
    inventory = DependencyInventory(ROOT)
    output = inventory.write(tmp_path / "inventory.json")
    inventory.verify_written(output)

    payload = json.loads(output.read_text(encoding="utf-8"))
    payload["packages"][0]["owner"]["value"] = "forged-owner"
    payload["inventorySha256"] = inventory_digest(payload)
    output.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(DependencyInventoryError, match="stale|canonical"):
        inventory.verify_written(output)

    clean = inventory.write(output)
    source_root = tmp_path / "checkout"
    _copy_inputs(source_root)
    copied = DependencyInventory(source_root)
    copied_output = copied.write(source_root / "inventory.json")
    with (source_root / "package-lock.json").open("a", encoding="utf-8") as handle:
        handle.write("\n")
    with pytest.raises(DependencyInventoryError, match="stale|canonical"):
        copied.verify_written(copied_output)
    assert clean.exists()


def test_critical_unresolved_entries_fail_updater_preflight(tmp_path: Path) -> None:
    source_root = tmp_path / "checkout"
    _copy_inputs(source_root)
    project = source_root / "pyproject.toml"
    project.write_text(
        project.read_text(encoding="utf-8").replace(
            'license = { text = "MIT" }\n', ""
        ),
        encoding="utf-8",
    )
    inventory = DependencyInventory(source_root)
    output = inventory.write(source_root / "inventory.json")
    with pytest.raises(
        DependencyInventoryError,
        match="critical dependency ownership/license policy is unresolved",
    ):
        inventory.verify_written(output, require_critical_resolved=True)


def test_validator_rejects_implicit_license_unknown() -> None:
    payload = DependencyInventory(ROOT).build()
    payload["packages"][0]["license"] = {"status": "unresolved"}
    payload["inventorySha256"] = inventory_digest(payload)
    with pytest.raises(DependencyInventoryError, match="explicit blocker"):
        DependencyInventory.validate(payload)


def test_npm_hoisting_resolves_to_nearest_locked_identity(
    tmp_path: Path,
) -> None:
    root = tmp_path / "checkout"
    _copy_inputs(root)
    lock = {
        "name": "fixture",
        "version": "1.0.0",
        "lockfileVersion": 3,
        "packages": {
            "": {
                "name": "fixture",
                "version": "1.0.0",
                "dependencies": {"consumer": "1.0.0", "shared": "1.0.0"},
            },
            "node_modules/consumer": {
                "version": "1.0.0",
                "license": "MIT",
                "dependencies": {"shared": "1.0.0"},
            },
            "node_modules/shared": {"version": "1.0.0", "license": "MIT"},
        },
    }
    (root / "package-lock.json").write_text(
        json.dumps(lock), encoding="utf-8"
    )
    payload = DependencyInventory(root).build()
    consumer = next(
        item for item in payload["packages"] if item["name"] == "consumer"
    )
    shared = next(
        item
        for item in payload["packages"]
        if item["name"] == "shared" and item["kind"] == "npm-lock-package"
    )
    assert {
        "from": consumer["id"],
        "to": shared["id"],
        "kind": "npm-dependencies",
    } in payload["graph"]["edges"]
    assert len(shared["id"].rsplit("#", 1)[1]) == 64


def test_full_identity_collision_is_detected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "checkout"
    _copy_inputs(root)
    lock = {
        "name": "fixture",
        "version": "1.0.0",
        "lockfileVersion": 3,
        "packages": {
            "": {"name": "fixture", "version": "1.0.0"},
            "node_modules/a/node_modules/shared": {
                "version": "1.0.0",
                "license": "MIT",
            },
            "node_modules/b/node_modules/shared": {
                "version": "1.0.0",
                "license": "MIT",
            },
        },
    }
    (root / "package-lock.json").write_text(
        json.dumps(lock), encoding="utf-8"
    )
    monkeypatch.setattr(inventory_module, "_identity_digest", lambda _: "0" * 64)
    with pytest.raises(DependencyInventoryError, match="unique"):
        DependencyInventory(root).build()


def test_variant_dependency_resolution_requires_full_identity() -> None:
    python_variants = {
        "demo": [
            ("demo", "1.0.0", '{"registry":"one"}'),
            ("demo", "1.0.0", '{"registry":"two"}'),
        ]
    }
    with pytest.raises(DependencyInventoryError, match="ambiguous"):
        DependencyInventory._resolve_python_dependency(
            {"name": "demo"}, python_variants
        )
    assert DependencyInventory._resolve_python_dependency(
        {"name": "demo", "version": "1.0.0", "source": {"registry": "two"}},
        python_variants,
    ) == ("demo", "1.0.0", '{"registry":"two"}')

    cargo_variants = {
        "demo": [
            ("demo", "1.0.0", "registry+one"),
            ("demo", "1.0.0", "registry+two"),
        ]
    }
    with pytest.raises(DependencyInventoryError, match="ambiguous"):
        DependencyInventory._resolve_cargo_dependency("demo 1.0.0", cargo_variants)
    assert DependencyInventory._resolve_cargo_dependency(
        "demo 1.0.0 (registry+two)", cargo_variants
    ) == ("demo", "1.0.0", "registry+two")


def test_reparse_dependency_input_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "checkout"
    _copy_inputs(root)
    target = root / "config" / "neyvia_dependency_inventory_policy.json"
    real_lstat = inventory_module.os.lstat

    def marked_reparse(path: Path):
        value = real_lstat(path)
        if Path(path) != target:
            return value
        return SimpleNamespace(
            st_mode=value.st_mode,
            st_dev=value.st_dev,
            st_ino=value.st_ino,
            st_size=value.st_size,
            st_mtime_ns=value.st_mtime_ns,
            st_file_attributes=0x400,
        )

    monkeypatch.setattr(inventory_module.os, "lstat", marked_reparse)
    with pytest.raises(DependencyInventoryError, match="non-reparse"):
        DependencyInventory(root).build()


def test_input_changed_during_snapshot_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "checkout"
    _copy_inputs(root)
    target = root / "config" / "neyvia_dependency_inventory_policy.json"
    original = Path.read_bytes
    changed = False

    def racing_read(path: Path) -> bytes:
        nonlocal changed
        value = original(path)
        if path == target and not changed:
            changed = True
            path.write_bytes(value + b"\n")
        return value

    monkeypatch.setattr(Path, "read_bytes", racing_read)
    with pytest.raises(DependencyInventoryError, match="while being snapshotted"):
        DependencyInventory(root).build()


def test_clean_output_release_gate_rebuilds_and_binds_proof(
    tmp_path: Path,
) -> None:
    inventory_path = tmp_path / "dependency-inventory.json"
    proof_path = tmp_path / "dependency-inventory-proof.json"
    completed = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "generate_dependency_inventory.py"),
            "--root",
            str(ROOT),
            "--output",
            str(inventory_path),
            "--proof-output",
            str(proof_path),
            "--require-updater-eligible",
        ],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert completed.returncode == 0, completed.stderr
    assert "updater-preflight-eligible" in completed.stdout
    receipt = json.loads(proof_path.read_text(encoding="utf-8"))
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    assert receipt["inventorySha256"] == inventory["inventorySha256"]
    assert receipt["rebuildVerification"] == {
        "performed": True,
        "comparison": "literal-canonical-bytes",
        "inventoryFileSha256": hashlib.sha256(
            inventory_path.read_bytes()
        ).hexdigest(),
    }
