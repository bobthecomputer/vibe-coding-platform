from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RUNTIME_BIN_DIRS = [
    # Canonical project-local development environment.
    ROOT / ".venv" / ("Scripts" if os.name == "nt" else "bin"),
    ROOT / ".agent_control" / "runtime" / "bin",
    ROOT.parent / "runtime" / "bin",
    ROOT.parent.parent / "runtime" / "bin",
    ROOT.parent / "neyvia" / "runtime" / "bin",
    # Read-only migration fallback for existing NAS installations.
    ROOT.parent / "syntelos" / "runtime" / "bin",
]
if os.name == "nt":
    local_app_data = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    DEFAULT_RUNTIME_BIN_DIRS.extend(
        [
            local_app_data / "hermes" / "hermes-agent" / "venv" / "Scripts",
            Path.home() / ".grok" / "bin",
        ]
    )
CORE_COMMANDS = ("node", "npm", "npx", "openclaw", "hermes", "python3", "python")
OPTIONAL_AGENT_COMMANDS = ("codex", "opencode", "kimi", "claude", "grok", "neyvia-agent", "cli-proxy-api")
COMMANDS = (*CORE_COMMANDS, *OPTIONAL_AGENT_COMMANDS)
MINIMUM_OPENCLAW_NODE = (22, 22, 3)


def runtime_path_entries(extra_bin_dir: list[str] | None = None) -> list[str]:
    candidates = [Path(value) for value in extra_bin_dir or [] if value]
    candidates.extend(DEFAULT_RUNTIME_BIN_DIRS)
    output: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        if not candidate.exists():
            continue
        value = str(candidate.resolve())
        if value in seen:
            continue
        output.append(value)
        seen.add(value)
    return output


def runtime_env(extra_bin_dir: list[str] | None = None) -> dict[str, str]:
    env = dict(os.environ)
    path_entries = runtime_path_entries(extra_bin_dir)
    if path_entries:
        env["PATH"] = os.pathsep.join([*path_entries, env.get("PATH", "")])
    # Load provider overlays from adjacent runtime homes when present.
    for bin_dir in path_entries:
        home = Path(bin_dir).parent / "home"
        for name in (".neyvia_provider_env", ".fluxio_provider_env"):
            path = home / name
            if not path.exists():
                continue
            for raw_line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                if key.startswith("export "):
                    key = key.removeprefix("export ").strip()
                if key and key not in env:
                    env[key] = value.strip().strip("\"'")
    return env


def command_version(command: str, env: dict[str, str]) -> str:
    resolved = shutil.which(command, path=env.get("PATH"))
    if not resolved:
        return ""
    try:
        completed = subprocess.run(
            [resolved, "--version"],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=12,
            check=False,
        )
    except Exception as exc:  # pragma: no cover - defensive for live NAS installs.
        return f"error: {exc}"
    output = (completed.stdout or completed.stderr or "").strip()
    if completed.returncode != 0:
        detail = output.splitlines()[0] if output else f"exit {completed.returncode}"
        return f"error: {detail}"
    if "python was not found" in output.lower() or "microsoft store" in output.lower():
        return f"error: {output.splitlines()[0]}"
    return output.splitlines()[0] if output else "installed"


def parse_version_tuple(value: str) -> tuple[int, int, int] | None:
    match = re.search(r"(?<!\d)(\d+)\.(\d+)\.(\d+)", str(value or ""))
    if not match:
        return None
    return tuple(int(part) for part in match.groups())


def openclaw_node_compatible(version: str) -> bool:
    parsed = parse_version_tuple(version)
    if parsed is None:
        return False
    major, minor, patch = parsed
    if major == 22:
        return (major, minor, patch) >= MINIMUM_OPENCLAW_NODE
    return major >= 24


def probe_json_command(
    args: list[str],
    *,
    env: dict[str, str],
    timeout: float = 15,
) -> dict[str, object] | None:
    try:
        completed = subprocess.run(
            args,
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except Exception:
        return None
    if completed.returncode != 0:
        return None
    try:
        payload = json.loads(completed.stdout)
    except (TypeError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def inspect_commands(extra_bin_dir: list[str] | None = None) -> dict[str, object]:
    env = runtime_env(extra_bin_dir)
    commands = {}
    for command in COMMANDS:
        resolved = shutil.which(command, path=env.get("PATH"))
        version = command_version(command, env) if resolved else ""
        commands[command] = {
            "detected": bool(resolved and not version.startswith("error:")),
            "command": resolved or "",
            "version": version,
        }
    node_compatible = openclaw_node_compatible(str(commands["node"]["version"]))
    openclaw_status = None
    if commands["openclaw"]["detected"]:
        openclaw_status = probe_json_command(
            [str(commands["openclaw"]["command"]), "gateway", "status", "--json"],
            env=env,
        )
    openclaw_healthy = bool(
        openclaw_status
        and isinstance(openclaw_status.get("rpc"), dict)
        and openclaw_status["rpc"].get("ok") is True
    )
    core_ready = bool(
        commands["node"]["detected"]
        and commands["npm"]["detected"]
        and commands["neyvia-agent"]["detected"]
        and node_compatible
    )
    any_agent_route = any(
        bool(commands[name]["detected"])
        for name in ("codex", "openclaw", "hermes", "opencode", "kimi", "claude", "grok")
    )
    return {
        "runtimeBinDirs": runtime_path_entries(extra_bin_dir),
        "commands": commands,
        "ready": bool(core_ready and any_agent_route),
        "coreReady": core_ready,
        "nodeOpenClawCompatible": node_compatible,
        "minimumOpenClawNode": ".".join(str(part) for part in MINIMUM_OPENCLAW_NODE),
        "openclawGateway": {
            "healthy": openclaw_healthy,
            "version": (
                str(openclaw_status.get("gateway", {}).get("version") or "")
                if isinstance(openclaw_status, dict)
                and isinstance(openclaw_status.get("gateway"), dict)
                else ""
            ),
        },
        "managedCliDetected": {
            "codex": bool(commands["codex"]["detected"]),
            "opencode": bool(commands["opencode"]["detected"]),
            "kimi-code": bool(commands["kimi"]["detected"]),
            "claude-code": bool(commands["claude"]["detected"]),
            "grok-build": bool(commands["grok"]["detected"]),
        },
        "managedCliAuthentication": {
            "codex": "not_probed" if commands["codex"]["detected"] else "not_installed",
            "opencode": "not_probed" if commands["opencode"]["detected"] else "not_installed",
            "kimi-code": "not_probed" if commands["kimi"]["detected"] else "not_installed",
            "claude-code": "not_probed" if commands["claude"]["detected"] else "not_installed",
            "grok-build": "not_probed" if commands["grok"]["detected"] else "not_installed",
        },
        "installPlan": [
            "Run: python scripts/install_nas_runtime_stack.py --all.",
            "For a smaller install, select only the required --install-* flags.",
            "Use OpenClaw model routes named codex/<model> to reuse the existing Codex CLI/Desktop login.",
            "Authenticate Claude Code with official Claude login, ANTHROPIC_API_KEY, Amazon Bedrock, or Google Vertex AI.",
            "Authenticate Kimi with kimi login, and Grok Build with grok login --device-auth or XAI_API_KEY.",
            "Start the web backend with NEYVIA_RUNTIME_BIN_DIR pointing to the runtime bin directory if it is not one of the default locations.",
            "Verify OpenClaw with openclaw gateway status --json before the first model request.",
            "Run hermes setup or connect provider auth before the first Hermes model request.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check NAS runtime binaries for Neyvia web missions.")
    parser.add_argument("--extra-bin-dir", action="append", default=[])
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    payload = inspect_commands(args.extra_bin_dir)
    if args.json:
        print(json.dumps(payload, indent=2))
        return 0 if payload["ready"] else 1

    print("Neyvia NAS runtime doctor")
    for name, item in payload["commands"].items():
        status = "ready" if item["detected"] else "missing"
        version = f" ({item['version']})" if item["version"] else ""
        print(f"- {name}: {status}{version}")
        if item["command"]:
            print(f"  {item['command']}")
    if payload["runtimeBinDirs"]:
        print("")
        print("Runtime bin directories:")
        for value in payload["runtimeBinDirs"]:
            print(f"  {value}")
    if not payload["ready"]:
        print("")
        print("Install plan:")
        for step in payload["installPlan"]:
            print(f"- {step}")
    return 0 if payload["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
