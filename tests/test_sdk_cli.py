from __future__ import annotations

import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from grant_agent.cli import build_parser
from grant_agent.sdk import build_application_surface
from grant_agent.sdk_cli import run_sdk_cli


ROOT = Path(__file__).resolve().parents[1]


def _write_json(path: Path, payload: object) -> Path:
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _module_fixture(tmp_path: Path) -> tuple[Path, Path]:
    archive = tmp_path / "reference.nymod"
    with ZipFile(archive, "w", compression=ZIP_DEFLATED) as package:
        package.writestr("module/index.json", b"{}")
        package.writestr("context/index.json", b'{"summary":"proof"}')
        package.writestr("sbom.spdx.json", b'{"spdxVersion":"SPDX-2.3"}')
    archive.with_name(f"{archive.name}.sigstore.json").write_text("{}", encoding="utf-8")
    manifest = {
        "schema": "neyvia.module-manifest/v1",
        "moduleId": "community.cli-proof",
        "version": "1.2.3",
        "name": "CLI proof",
        "summary": "A non-executing SDK CLI fixture.",
        "publisher": {
            "id": "community.reference",
            "name": "Reference Publisher",
            "identity": "https://github.com/example/reference/.github/workflows/release.yml@refs/heads/main",
        },
        "compatibility": {
            "moduleApi": "neyvia.module-api/v1",
            "neyvia": ">=0.1.0 <0.2.0",
            "platforms": ["windows-x86_64"],
        },
        "runtime": {
            "kind": "content-pack",
            "isolation": "bridge-only",
            "entrypoint": "module/index.json",
        },
        "package": {
            "archiveSha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
            "archiveBytes": archive.stat().st_size,
            "mediaType": "application/vnd.neyvia.module+zip",
            "sbomPath": "sbom.spdx.json",
            "license": "Apache-2.0",
        },
        "signature": {
            "scheme": "sigstore-cosign-bundle",
            "bundlePath": f"{archive.name}.sigstore.json",
            "bundleLocation": "detached",
            "payload": "canonical-manifest",
            "identity": "https://github.com/example/reference/.github/workflows/release.yml@refs/heads/main",
            "issuer": "https://token.actions.githubusercontent.com",
        },
        "permissions": [],
        "capabilities": [],
        "surfaces": [],
        "distribution": {
            "registryRef": "registry.example/neyvia/community.cli-proof:1.2.3",
            "p2pEligible": False,
            "pinPolicy": "publisher-only",
        },
        "update": {"channel": "stable", "rollback": True, "migrations": []},
        "context": {
            "summaryIndex": "context/index.json",
            "lazyResources": True,
            "maxBootstrapBytes": 8192,
        },
    }
    return _write_json(tmp_path / "manifest.json", manifest), archive


def test_marketplace_cli_validation_plan_and_catalog(tmp_path: Path, capsys) -> None:
    manifest_path, archive = _module_fixture(tmp_path)
    parser = build_parser()

    validate_args = parser.parse_args(
        [
            "neyvia-sdk",
            "manifest-validate",
            "--root",
            str(tmp_path),
            "--manifest",
            manifest_path.name,
        ]
    )
    assert run_sdk_cli(validate_args) == 0
    assert json.loads(capsys.readouterr().out)["valid"] is True

    plan_args = parser.parse_args(
        [
            "neyvia-sdk",
            "package-plan",
            "--root",
            str(tmp_path),
            "--manifest",
            manifest_path.name,
            "--archive",
            archive.name,
        ]
    )
    assert run_sdk_cli(plan_args) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["schema"] == "neyvia.module-install-plan/v2"
    assert plan["canActivate"] is False
    assert "publisher-trust" in plan["blockedBy"]

    catalog_args = parser.parse_args(
        ["neyvia-sdk", "catalog", "--root", str(tmp_path)]
    )
    assert run_sdk_cli(catalog_args) == 0
    catalog = json.loads(capsys.readouterr().out)
    assert catalog["schema"] == "neyvia.installed-module-catalog/v1"
    assert catalog["moduleCount"] == 0


def test_surface_cli_status_and_launch_plan_never_execute(tmp_path: Path, capsys) -> None:
    surface = build_application_surface(
        surface_id="sdk.preview",
        title="SDK Preview",
        description="Declared web surface for safe CLI planning.",
        permissions={"inspect": [], "launch": [], "control": []},
        targets=[
            {
                "target_id": "web.local",
                "kind": "web",
                "platform": "web",
                "build": {"status": "not_required"},
                "launch": {"kind": "url", "url": "http://127.0.0.1:4173"},
                "required_permissions": [],
                "readiness": {"receipt_id": "sdk-web-proof"},
            }
        ],
    )
    manifest_path = _write_json(tmp_path / "surface.json", surface)
    parser = build_parser()

    status_args = parser.parse_args(
        [
            "neyvia-sdk",
            "surface-status",
            "--root",
            str(tmp_path),
            "--manifest",
            manifest_path.name,
            "--target-id",
            "web.local",
        ]
    )
    assert run_sdk_cli(status_args) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["status"] == "declared"
    assert status["targets"][0]["available"] is False

    plan_args = parser.parse_args(
        [
            "neyvia-sdk",
            "launch-plan",
            "--root",
            str(tmp_path),
            "--manifest",
            manifest_path.name,
            "--target-id",
            "web.local",
        ]
    )
    assert run_sdk_cli(plan_args) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["status"] == "unavailable"
    assert plan["executionPolicy"] == {
        "builds": False,
        "executes": False,
        "installs": False,
        "publishes": False,
        "reason": "This SDK operation creates a bounded launch plan only.",
    }
    assert plan["approval"]["valid"] is False


def test_manifest_cli_rejects_non_object_json(tmp_path: Path, capsys) -> None:
    manifest = _write_json(tmp_path / "manifest.json", [])
    args = build_parser().parse_args(
        [
            "neyvia-sdk",
            "manifest-validate",
            "--root",
            str(tmp_path),
            "--manifest",
            manifest.name,
        ]
    )

    assert run_sdk_cli(args) == 2
    result = json.loads(capsys.readouterr().out)
    assert result["schema"] == "neyvia.sdk-cli-error/v1"
    assert result["error"] == "JSON input must be an object"

