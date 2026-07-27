from __future__ import annotations

import json
import hashlib
import plistlib
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from grant_agent.ios_studio import (
    _deploy_builder_runner,
    _remote_command_text,
    create_ios_app,
    create_ios_build_capsule,
    inspect_ios_studio,
    save_ios_builder,
)
from grant_agent.web_backend import FluxioWebBackend
from grant_agent.windows_ios_compiler import (
    DIRECT_ENGINE,
    _clean_error,
    _download_verified,
    _safe_copy_web_assets,
    _write_info_plist,
    _zip_payload,
    build_windows_ios_app,
    load_windows_ios_config,
    save_windows_ios_config,
)


def test_create_ios_app_writes_a_real_expo_workspace(tmp_path: Path) -> None:
    result = create_ios_app(
        tmp_path,
        name="Pocket Atlas",
        directory="apps/pocket-atlas",
        bundle_identifier="com.paul.pocketatlas",
        install_dependencies=False,
    )

    project = Path(result["projectRoot"])
    package = json.loads((project / "package.json").read_text(encoding="utf-8"))
    app_config = json.loads((project / "app.json").read_text(encoding="utf-8"))

    assert package["dependencies"]["expo"] == "~57.0.4"
    assert package["dependencies"]["react-native"] == "0.86.0"
    assert app_config["expo"]["ios"]["bundleIdentifier"] == "com.paul.pocketatlas"
    assert "registerRootComponent" in (project / "index.ts").read_text(encoding="utf-8")
    assert result["status"]["project"]["recognized"] is True
    assert result["status"]["project"]["framework"] == "expo"


def test_create_ios_app_refuses_to_escape_the_workspace(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="inside the selected Neyvia workspace"):
        create_ios_app(
            tmp_path,
            name="Pocket Atlas",
            directory="../outside",
            bundle_identifier="com.paul.pocketatlas",
        )


def test_ios_capsule_excludes_secrets_and_heavy_generated_folders(tmp_path: Path) -> None:
    project = Path(
        create_ios_app(
            tmp_path,
            name="Pocket Atlas",
            directory="pocket-atlas",
            bundle_identifier="com.paul.pocketatlas",
        )["projectRoot"]
    )
    (project / ".env.production").write_text("TOKEN=private", encoding="utf-8")
    (project / "signing.p12").write_bytes(b"private")
    (project / "node_modules" / "expo").mkdir(parents=True)
    (project / "node_modules" / "expo" / "index.js").write_text("generated", encoding="utf-8")
    (project / ".git").mkdir()
    (project / ".git" / "config").write_text("private remote", encoding="utf-8")

    capsule = create_ios_build_capsule(project, job_id="ios_test_capsule", mode="simulator")
    with tarfile.open(capsule["capsulePath"], "r:gz") as archive:
        names = archive.getnames()

    assert "project/App.tsx" in names
    assert "neyvia-build-manifest.json" in names
    assert not any("node_modules" in name for name in names)
    assert not any(".git" in Path(name).parts for name in names)
    assert not any(name.endswith(".p12") for name in names)
    assert not any(".env" in name for name in names)


def test_builder_config_never_requires_apple_passwords(tmp_path: Path) -> None:
    project = Path(
        create_ios_app(
            tmp_path,
            name="Pocket Atlas",
            directory="pocket-atlas",
            bundle_identifier="com.paul.pocketatlas",
        )["projectRoot"]
    )

    result = save_ios_builder(
        project,
        label="Studio Mac",
        host="mac-builder.tailnet.ts.net",
        user="builder",
        port=22,
        remote_root="~/NeyviaBuilds",
        apple_team_id="A1B2C3D4E5",
    )
    serialized = json.dumps(result)

    assert result["builder"]["host"] == "mac-builder.tailnet.ts.net"
    assert result["builder"]["appleTeamId"] == "A1B2C3D4E5"
    assert "password" not in serialized.lower()
    assert "privateKey" not in serialized
    assert inspect_ios_studio(project)["builder"]["lastProbe"] == {}


def test_remote_home_paths_expand_on_the_mac_builder(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr("grant_agent.ios_studio._ssh_args", lambda _builder: ["ssh", "builder@mac"])
    monkeypatch.setattr("grant_agent.ios_studio._scp_args", lambda _builder: ["scp"])
    monkeypatch.setattr(
        "grant_agent.ios_studio._run_command",
        lambda command, **_kwargs: calls.append(command),
    )
    builder = {"remoteRoot": "~/NeyviaBuilds", "user": "builder", "host": "mac"}

    remote_script = _deploy_builder_runner(builder)
    command = _remote_command_text(
        ["python3", remote_script, "build", "--remote-root", "~/NeyviaBuilds"],
        expandable_paths={remote_script, "~/NeyviaBuilds"},
    )

    assert calls[0][-1] == "mkdir -p -- ~/NeyviaBuilds"
    assert calls[1][-1] == "builder@mac:~/NeyviaBuilds/neyvia_ios_builder.py"
    assert command.startswith("python3 ~/NeyviaBuilds/neyvia_ios_builder.py")
    assert "--remote-root ~/NeyviaBuilds" in command


@pytest.mark.parametrize("bundle_id", ["invalid", "com two.parts", "1com.paul.app"])
def test_create_ios_app_validates_bundle_identifier(tmp_path: Path, bundle_id: str) -> None:
    with pytest.raises(RuntimeError, match="reverse-domain"):
        create_ios_app(
            tmp_path,
            name="Pocket Atlas",
            directory=f"apps/{bundle_id.replace(' ', '-')}",
            bundle_identifier=bundle_id,
        )


def test_web_backend_exposes_ios_studio_create_and_status_commands(tmp_path: Path) -> None:
    backend = FluxioWebBackend(tmp_path, tmp_path)
    created = backend.dispatch(
        "create_ios_app_command",
        {
            "root": str(tmp_path),
            "name": "Pocket Atlas",
            "directory": "apps/pocket-atlas",
            "bundleIdentifier": "com.paul.pocketatlas",
            "installDependencies": False,
        },
    )
    status = backend.dispatch(
        "get_ios_studio_status_command",
        {"root": created["projectRoot"]},
    )
    local_settings = backend.dispatch(
        "save_windows_ios_config_command",
        {
            "root": created["projectRoot"],
            "distro": "default",
            "minimumIos": "16.1",
            "identityFile": "",
            "provisioningProfile": "",
        },
    )

    assert status["project"]["recognized"] is True
    assert status["project"]["bundleIdentifier"] == "com.paul.pocketatlas"
    assert status["readiness"]["windowsPreview"] is True
    assert status["buildModes"][0]["id"] == "windows-native"
    assert local_settings["distro"] == "default"
    assert local_settings["minimumIos"] == "16.1"


def test_windows_ios_config_stores_paths_but_never_a_signing_password(tmp_path: Path) -> None:
    saved = save_windows_ios_config(
        tmp_path,
        distro="kali-linux",
        minimum_ios="17.2",
        identity_file="C:/signing/development.p12",
        certificate_file="C:/signing/development.pem",
        provisioning_profile="C:/signing/Neyvia.mobileprovision",
    )
    config_path = tmp_path / ".agent_control" / "windows_ios.json"
    serialized = config_path.read_text(encoding="utf-8")

    assert saved["minimumIos"] == "17.2"
    assert saved["engine"] == "auto"
    assert load_windows_ios_config(tmp_path)["identityFile"].endswith("development.p12")
    assert "password" not in serialized.lower()

    with pytest.raises(RuntimeError, match="Minimum iOS version"):
        save_windows_ios_config(tmp_path, minimum_ios="latest")
    with pytest.raises(RuntimeError, match="unsupported characters"):
        save_windows_ios_config(tmp_path, distro="kali-linux; reboot")
    with pytest.raises(RuntimeError, match="engine must be one of"):
        save_windows_ios_config(tmp_path, engine="pretend-native")


def test_verified_toolchain_download_rejects_changed_bytes(tmp_path: Path) -> None:
    source = tmp_path / "source.bin"
    source.write_bytes(b"official-release-bytes")
    destination = tmp_path / "downloads" / "tool.bin"
    expected = hashlib.sha256(source.read_bytes()).hexdigest()

    assert _download_verified(source.as_uri(), destination, expected) == destination
    assert destination.read_bytes() == source.read_bytes()

    source.write_bytes(b"tampered")
    with pytest.raises(RuntimeError, match="checksum mismatch"):
        _download_verified(source.as_uri(), tmp_path / "downloads" / "tampered.bin", expected)


def test_direct_windows_build_never_invokes_wsl(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    project = tmp_path / "pocket-atlas"
    (project / "dist").mkdir(parents=True)
    (project / "dist" / "index.html").write_text("<main>Pocket Atlas</main>", encoding="utf-8")
    (project / "package.json").write_text(json.dumps({"name": "pocket-atlas"}), encoding="utf-8")
    (project / "app.json").write_text(
        json.dumps({"expo": {"name": "Pocket Atlas", "ios": {"bundleIdentifier": "com.paul.pocketatlas"}}}),
        encoding="utf-8",
    )
    save_windows_ios_config(project, engine=DIRECT_ENGINE)
    tools = {
        "clang": "C:/toolchain/clang.exe",
        "linker": "C:/toolchain/ld64.lld.exe",
        "objdump": "C:/toolchain/llvm-objdump.exe",
        "zsign": "C:/toolchain/zsign.exe",
        "clangVersion": "clang version test",
    }
    monkeypatch.setattr(
        "grant_agent.windows_ios_compiler.inspect_windows_ios_toolchain",
        lambda *_args, **_kwargs: {
            "host": "windows-native",
            "activeEngine": DIRECT_ENGINE,
            "nativeProcess": True,
            "ready": True,
            "signerReady": True,
            "tools": tools,
        },
    )
    monkeypatch.setattr(
        "grant_agent.windows_ios_compiler._wsl",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("WSL must not run")),
    )
    monkeypatch.setattr(
        "grant_agent.windows_ios_compiler._wsl_path",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("WSL path mapping must not run")),
    )

    def fake_run(command: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        executable = Path(command[0]).name.lower()
        if executable == "clang.exe":
            Path(command[command.index("-o") + 1]).write_bytes(b"arm64-object")
        elif executable == "ld64.lld.exe":
            Path(command[command.index("-o") + 1]).write_bytes(bytes.fromhex("cffaedfe") + b"mach-o")
        elif executable == "zsign.exe":
            app_dir = Path(command[-1])
            (app_dir / "_CodeSignature").mkdir()
            (app_dir / "_CodeSignature" / "CodeResources").write_bytes(b"signed")
        elif executable == "llvm-objdump.exe":
            return subprocess.CompletedProcess(command, 0, "MH_MAGIC_64 ARM64\ncmd LC_CODE_SIGNATURE\nplatform ios", "")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("grant_agent.windows_ios_compiler._run", fake_run)
    receipt = build_windows_ios_app(project)

    assert receipt["status"] == "completed"
    assert receipt["host"] == "windows-native"
    assert receipt["engine"] == DIRECT_ENGINE
    assert receipt["nativeProcess"] is True
    assert receipt["codeSignatureLoadCommand"] is True


def test_windows_ios_bundle_metadata_and_ipa_layout_are_real(tmp_path: Path) -> None:
    app_dir = tmp_path / "stage" / "PocketAtlas.app"
    (app_dir / "www").mkdir(parents=True)
    (app_dir / "NeyviaApp").write_bytes(bytes.fromhex("cffaedfe") + b"native-mach-o")
    (app_dir / "www" / "index.html").write_text("<main>Pocket Atlas</main>", encoding="utf-8")
    plist_path = _write_info_plist(
        app_dir,
        executable="NeyviaApp",
        app_name="Pocket Atlas",
        bundle_identifier="com.paul.pocketatlas",
        minimum_ios="16.0",
    )
    ipa_path = tmp_path / "PocketAtlas.ipa"
    _zip_payload(app_dir, ipa_path)

    plist = plistlib.loads(plist_path.read_bytes())
    with zipfile.ZipFile(ipa_path) as archive:
        names = set(archive.namelist())

    assert plist["CFBundlePackageType"] == "APPL"
    assert plist["CFBundleExecutable"] == "NeyviaApp"
    assert plist["CFBundleSupportedPlatforms"] == ["iPhoneOS"]
    assert "Payload/PocketAtlas.app/NeyviaApp" in names
    assert "Payload/PocketAtlas.app/Info.plist" in names
    assert "Payload/PocketAtlas.app/www/index.html" in names


def test_windows_ios_web_assets_are_staged_inside_the_app_bundle(tmp_path: Path) -> None:
    project = tmp_path / "project"
    build_dir = project / ".agent_control" / "windows_ios_builds" / "proof"
    app_dir = build_dir / "app" / "PocketAtlas.app"
    (project / "dist").mkdir(parents=True)
    (project / "dist" / "index.html").write_text(
        '<script src="/assets/app.js"></script>',
        encoding="utf-8",
    )
    app_dir.mkdir(parents=True)

    destination = _safe_copy_web_assets(project, build_dir, app_dir)

    assert destination == app_dir / "www"
    assert (app_dir / "www" / "index.html").read_text(encoding="utf-8") == '<script src="./assets/app.js"></script>'
    assert not (build_dir / "app" / "www").exists()


def test_windows_ios_receipt_errors_remove_terminal_color_codes() -> None:
    assert _clean_error("\x1b[31mSigning failed\x1b[0m", "fallback") == "Signing failed"
