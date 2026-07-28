from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from typing import Iterator

from .runtimes.base import runtime_subprocess_env, runtime_which
from .subprocess_utils import hidden_windows_subprocess_kwargs


HARNESS_PROFILE_RELATIVE_PATH = Path(".agent_control/harness_profiles.json")
MAX_INSTRUCTION_BYTES = 512_000
MAX_PROFILE_COUNT = 40
PROFILE_FIELDS = {
    "id",
    "label",
    "harnessId",
    "model",
    "smallModel",
    "baseUrl",
    "credentialEnv",
    "credentialKind",
    "compatibilityMode",
}

# Documented open env surfaces (no proprietary protocol decoding).
COMPAT_MODES = {
    "",
    "native",
    "xai-native",
    "api-key",
    "openai-compatible",
    "anthropic-gateway",
    "cliproxy",
    "local-proxy",
}


@dataclass(frozen=True)
class HarnessSpec:
    harness_id: str
    label: str
    execution_adapter: str
    command_name: str
    default_model: str
    description: str
    accent: str
    transports: tuple[str, ...]
    instruction_files: tuple[str, ...]
    skill_roots: tuple[str, ...]
    model_policy: str
    docs_url: str
    capabilities: tuple[tuple[str, str, str], ...]


HARNESS_SPECS: tuple[HarnessSpec, ...] = (
    HarnessSpec(
        harness_id="neyvia-agent",
        label="Neyvia Agent",
        execution_adapter="neyvia-agent",
        command_name="neyvia-agent",
        default_model="gpt-5.6-sol",
        description=(
            "Neyvia's native plan-first model loop with durable sessions, "
            "progressive native and managed tools, specialist delegation, "
            "approval policy, and proof receipts."
        ),
        accent="#70e1b2",
        transports=(
            "OpenAI Responses compatible",
            "native tools",
            "durable SQLite sessions",
        ),
        instruction_files=("AGENTS.md", ".codex/skills/*/SKILL.md"),
        skill_roots=(".codex/skills",),
        model_policy=(
            "Use a configured Responses-compatible provider route. External "
            "CLIs stay delegated harnesses and are not presented as Neyvia providers."
        ),
        docs_url="",
        capabilities=(
            ("agent_loop", "Native bounded model loop", "native"),
            ("sessions", "Durable resumable sessions", "native"),
            ("tool_search", "Progressive native and managed tool search", "native"),
            ("tools", "Schema and policy checked tool execution", "native"),
            ("subagents", "Planner and verifier specialists", "native"),
            ("proof", "Durable run and tool receipts", "native"),
            ("approvals", "Read-only default and mutation grants", "native"),
        ),
    ),
    HarnessSpec(
        harness_id="fluxio-hybrid",
        label="NEYVIA Hybrid",
        execution_adapter="hermes",
        command_name="hermes",
        default_model="route-selected",
        description="NEYVIA supervises routed lanes, approvals, proof, and recovery across installed harnesses.",
        accent="#70e1b2",
        transports=("native orchestration", "runtime lanes", "mission receipts"),
        instruction_files=("AGENTS.md", ".codex/skills/*/SKILL.md"),
        skill_roots=(".codex/skills",),
        model_policy="Route each role independently through workspace policy.",
        docs_url="",
        capabilities=(
            ("orchestration", "Multi-harness orchestration", "native"),
            ("queue", "Supervised queue and receipts", "native"),
            ("routing", "Per-role model routing", "native"),
            ("proof", "Browser and artifact proof", "native"),
            ("instructions", "AGENTS.md and skills", "native"),
        ),
    ),
    HarnessSpec(
        harness_id="codex",
        label="Codex CLI",
        execution_adapter="codex",
        command_name="codex",
        default_model="gpt-5.6-sol",
        description="OpenAI coding harness with non-interactive JSONL, resumable sessions, skills, AGENTS.md, and MCP.",
        accent="#81a9ff",
        transports=("exec JSONL", "resume", "MCP server"),
        instruction_files=("AGENTS.md", ".codex/skills/*/SKILL.md"),
        skill_roots=(".codex/skills",),
        model_policy="OpenAI models and configured Codex providers.",
        docs_url="https://developers.openai.com/codex/cli/reference/",
        capabilities=(
            ("headless_json", "Headless JSONL", "native"),
            ("sessions", "Resumable sessions", "native"),
            ("tools", "Shell and file tools", "native"),
            ("subagents", "Agent delegation", "native"),
            ("mcp", "MCP client and server", "native"),
            ("skills", "Skills and AGENTS.md", "native"),
        ),
    ),
    HarnessSpec(
        harness_id="claude-code",
        label="Claude Code",
        execution_adapter="claude-code",
        command_name="claude",
        default_model="sonnet",
        description="Anthropic coding harness with stream JSON, sessions, tools, hooks, MCP, skills, and subagents.",
        accent="#dc9d70",
        transports=("stream JSON", "session resume", "MCP"),
        instruction_files=("CLAUDE.md", "CLAUDE.local.md", ".claude/rules/*.md"),
        skill_roots=(".claude/skills",),
        model_policy=(
            "Claude models through Anthropic-supported login, API, Bedrock, Vertex, "
            "or an operator-owned Anthropic Messages API gateway."
        ),
        docs_url="https://code.claude.com/docs/en/cli-usage",
        capabilities=(
            ("headless_json", "Headless stream JSON", "native"),
            ("sessions", "Persistent and resumed sessions", "native"),
            ("tools", "Tools and permission modes", "native"),
            ("subagents", "Native subagents", "native"),
            ("mcp", "MCP servers", "native"),
            ("hooks", "Hooks and skills", "native"),
            ("gateway", "LLM gateway configuration", "experimental"),
        ),
    ),
    HarnessSpec(
        harness_id="grok-build",
        label="Grok Build",
        execution_adapter="grok-build",
        command_name="grok",
        default_model="grok-4.5",
        description=(
            "xAI coding harness with TUI, headless streaming JSON, ACP, sessions, worktrees, "
            "skills, plugins, and OpenAI-compatible custom models (API key / local proxy)."
        ),
        accent="#f0d671",
        transports=("streaming JSON", "ACP", "interactive TUI"),
        instruction_files=("AGENTS.md", ".grok/rules/*.md"),
        skill_roots=(".grok/skills",),
        model_policy=(
            "Built-in xAI routes plus documented custom models via GROK_MODELS_BASE_URL / "
            "config.toml aliases — prefer XAI_API_KEY or a local OpenAI-compatible proxy over device login."
        ),
        docs_url="https://docs.x.ai/build/cli/reference",
        capabilities=(
            ("headless_json", "Headless streaming JSON", "native"),
            ("sessions", "Sessions and dashboard", "native"),
            ("tools", "Shell and file tools", "native"),
            ("subagents", "Native subagents", "native"),
            ("acp", "ACP transport", "native"),
            ("worktrees", "Worktree isolation", "native"),
            ("skills", "Skills and plugins", "native"),
            ("custom_models", "Custom models and aliases", "native"),
            ("gateway", "OpenAI-compatible / CLIProxy-style base URL", "native"),
        ),
    ),
    HarnessSpec(
        harness_id="kimi-code",
        label="Kimi Code",
        execution_adapter="kimi-code",
        command_name="kimi",
        default_model="k3",
        description="Moonshot coding harness exposed through its documented stream-JSON and ACP interfaces.",
        accent="#c2a2ff",
        transports=("stream JSON", "ACP", "interactive CLI"),
        instruction_files=("AGENTS.md",),
        skill_roots=(".codex/skills",),
        model_policy="Kimi Code CLI aliases are kept separate from direct API model identifiers.",
        docs_url="https://www.kimi.com/code/docs/en/kimi-code-cli/guides/getting-started.html",
        capabilities=(
            ("headless_json", "Headless stream JSON", "native"),
            ("tools", "Shell and file tools", "native"),
            ("acp", "ACP transport", "native"),
            ("instructions", "Project instructions", "native"),
        ),
    ),
    HarnessSpec(
        harness_id="opencode",
        label="OpenCode",
        execution_adapter="opencode",
        command_name="opencode",
        default_model="provider-selected",
        description="Provider-flexible coding harness with local tools and NEYVIA-normalized runtime events.",
        accent="#69d6df",
        transports=("CLI", "structured events"),
        instruction_files=("AGENTS.md",),
        skill_roots=(".codex/skills",),
        model_policy="Select any provider/model route supported by the installed OpenCode configuration.",
        docs_url="https://opencode.ai/docs/",
        capabilities=(
            ("tools", "Shell and file tools", "native"),
            ("sessions", "Interactive sessions", "native"),
            ("providers", "Multiple model providers", "native"),
            ("instructions", "Project instructions", "native"),
        ),
    ),
    HarnessSpec(
        harness_id="cursor",
        label="Cursor Agent",
        execution_adapter="cursor",
        command_name="cursor-agent",
        default_model="auto",
        description="Cursor command-line agent supervised by Fluxio with workspace-scoped execution receipts.",
        accent="#ff8fb5",
        transports=("CLI", "structured events"),
        instruction_files=("AGENTS.md", ".cursor/rules/*.mdc"),
        skill_roots=(".cursor/skills",),
        model_policy="Models exposed by the authenticated Cursor installation.",
        docs_url="https://docs.cursor.com/en/cli/overview",
        capabilities=(
            ("tools", "Shell and file tools", "native"),
            ("sessions", "Agent sessions", "native"),
            ("rules", "Project rules", "native"),
        ),
    ),
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_id(value: object, fallback: str = "profile") -> str:
    clean = re.sub(r"[^a-zA-Z0-9_.-]+", "-", str(value or "").strip()).strip(".-")
    return (clean[:80] or fallback).lower()


def _load_profiles(root: Path) -> dict[str, Any]:
    path = root / HARNESS_PROFILE_RELATIVE_PATH
    if not path.exists():
        return {"schema": "fluxio.harness_profiles.v1", "profiles": [], "updatedAt": None}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        return {"schema": "fluxio.harness_profiles.v1", "profiles": [], "updatedAt": None}
    except json.JSONDecodeError as exc:
        backup = path.with_name(
            f"{path.name}.corrupt.{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}.{secrets.token_hex(3)}"
        )
        try:
            shutil.copy2(path, backup)
        except OSError:
            backup = Path()
        return {
            "schema": "fluxio.harness_profiles.v1",
            "profiles": [],
            "updatedAt": None,
            "recoveryWarning": (
                f"The profile store was invalid JSON at line {exc.lineno}. "
                f"A recovery copy was preserved at {backup}."
            ),
        }
    if not isinstance(payload, dict) or not isinstance(payload.get("profiles"), list):
        return {"schema": "fluxio.harness_profiles.v1", "profiles": [], "updatedAt": None}
    return payload


@contextmanager
def _profile_store_lock(root: Path) -> Iterator[None]:
    path = root / HARNESS_PROFILE_RELATIVE_PATH
    lock_path = path.with_suffix(path.suffix + ".lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + 10
    descriptor = -1
    while descriptor < 0:
        try:
            descriptor = os.open(
                lock_path,
                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                0o600,
            )
        except FileExistsError:
            try:
                if time.time() - lock_path.stat().st_mtime > 60:
                    lock_path.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.monotonic() >= deadline:
                raise RuntimeError("Timed out waiting for the Harness profile store lock.")
            time.sleep(0.05)
    try:
        os.write(descriptor, f"{os.getpid()}\n".encode("ascii"))
        yield
    finally:
        try:
            os.close(descriptor)
        except OSError:
            pass
        lock_path.unlink(missing_ok=True)


def resolve_harness_profile(
    root: Path,
    harness_id: str,
    profile_id: str = "",
) -> dict[str, Any] | None:
    """Return a stored profile row (never includes secrets)."""
    profiles = [row for row in _load_profiles(root.resolve()).get("profiles", []) if isinstance(row, dict)]
    matching = [row for row in profiles if str(row.get("harnessId") or "").strip().lower() == harness_id]
    if not matching:
        return None
    if profile_id:
        return next((row for row in matching if row.get("id") == profile_id), None)
    return matching[-1]


def save_harness_profile(root: Path, raw_profile: dict[str, Any]) -> dict[str, Any]:
    root = root.resolve()
    harness_id = str(raw_profile.get("harnessId") or "").strip().lower()
    if harness_id not in {spec.harness_id for spec in HARNESS_SPECS}:
        raise ValueError(f"Unsupported harness profile target: {harness_id or 'missing'}")
    profile = {key: str(raw_profile.get(key) or "").strip() for key in PROFILE_FIELDS}
    profile["id"] = _safe_id(profile.get("id") or f"{harness_id}-default")
    profile["harnessId"] = harness_id
    profile["label"] = profile.get("label") or f"{harness_id} profile"
    mode = str(profile.get("compatibilityMode") or "").strip().lower()
    if mode and mode not in COMPAT_MODES:
        raise ValueError(
            "compatibilityMode must be one of: native, xai-native, api-key, "
            "openai-compatible, anthropic-gateway, cliproxy, local-proxy."
        )
    profile["compatibilityMode"] = mode
    if profile.get("credentialEnv") and not re.fullmatch(r"[A-Z][A-Z0-9_]{2,80}", profile["credentialEnv"]):
        raise ValueError("Credential environment variable must use an uppercase environment-variable name.")
    if profile.get("baseUrl") and not re.match(r"^https?://[^\s]+$", profile["baseUrl"]):
        raise ValueError("Gateway base URL must be an http(s) URL.")
    if len(profile.get("model", "")) > 180 or len(profile.get("smallModel", "")) > 180:
        raise ValueError("Model identifiers must be 180 characters or fewer.")
    profile["updatedAt"] = _utc_now()
    with _profile_store_lock(root):
        store = _load_profiles(root)
        rows = [
            row
            for row in store.get("profiles", [])
            if isinstance(row, dict) and row.get("id") != profile["id"]
        ]
        rows.append(profile)
        if len(rows) > MAX_PROFILE_COUNT:
            raise ValueError(f"At most {MAX_PROFILE_COUNT} harness profiles can be stored.")
        payload = {
            "schema": "fluxio.harness_profiles.v1",
            "profiles": rows,
            "updatedAt": profile["updatedAt"],
        }
        path = root / HARNESS_PROFILE_RELATIVE_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}.{secrets.token_hex(4)}")
        tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        tmp.replace(path)
    return profile


def _instruction_candidates(root: Path) -> list[Path]:
    candidates = [root / "AGENTS.md", root / "CLAUDE.md", root / "CLAUDE.local.md"]
    for pattern in (".claude/rules/*.md", ".grok/rules/*.md", ".cursor/rules/*.mdc"):
        candidates.extend(root.glob(pattern))
    return candidates


def _skill_candidates(root: Path) -> list[Path]:
    rows: list[Path] = []
    for directory in (".codex/skills", ".claude/skills", ".grok/skills", ".cursor/skills"):
        rows.extend((root / directory).glob("*/SKILL.md"))
    return rows


def discover_harness_context(root: Path) -> dict[str, Any]:
    root = root.resolve()
    instructions: list[dict[str, Any]] = []
    for path in sorted({candidate.resolve() for candidate in _instruction_candidates(root) if candidate.is_file()}):
        try:
            path.relative_to(root)
            content = path.read_text(encoding="utf-8", errors="replace")
            stat = path.stat()
        except (OSError, ValueError):
            continue
        instructions.append(
            {
                "path": path.relative_to(root).as_posix(),
                "bytes": stat.st_size,
                "lines": content.count("\n") + 1,
                "modifiedAt": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
                "preview": " ".join(content.split())[:220],
            }
        )
    skills: list[dict[str, Any]] = []
    for path in sorted({candidate.resolve() for candidate in _skill_candidates(root) if candidate.is_file()}):
        try:
            relative = path.relative_to(root)
            content = path.read_text(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            continue
        name_match = re.search(r"(?m)^name:\s*(.+)$", content)
        skills.append(
            {
                "path": relative.as_posix(),
                "name": (name_match.group(1).strip().strip('"\'') if name_match else path.parent.name),
                "bytes": path.stat().st_size,
            }
        )
    return {
        "workspace": str(root),
        "instructions": instructions,
        "skills": skills,
        "instructionCount": len(instructions),
        "skillCount": len(skills),
    }


def _validate_instruction_path(root: Path, relative_path: str) -> Path:
    relative = Path(str(relative_path or "").replace("\\", "/"))
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("Instruction path must remain inside the selected workspace.")
    posix = relative.as_posix()
    allowed = (
        posix in {"AGENTS.md", "CLAUDE.md", "CLAUDE.local.md"}
        or bool(re.fullmatch(r"\.(?:claude|grok)/rules/[A-Za-z0-9_.-]+\.md", posix))
        or bool(re.fullmatch(r"\.cursor/rules/[A-Za-z0-9_.-]+\.mdc", posix))
    )
    if not allowed:
        raise ValueError("Only AGENTS.md, CLAUDE.md, CLAUDE.local.md, and supported rules files can be edited here.")
    target = (root / relative).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise ValueError("Instruction path escaped the workspace boundary.") from exc
    return target


def save_harness_instruction(root: Path, relative_path: str, content: str) -> dict[str, Any]:
    root = root.resolve()
    encoded = str(content or "").encode("utf-8")
    if len(encoded) > MAX_INSTRUCTION_BYTES:
        raise ValueError(f"Instruction file exceeds {MAX_INSTRUCTION_BYTES} bytes.")
    target = _validate_instruction_path(root, relative_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    backup_path = ""
    if target.exists():
        backup = target.with_name(
            f"{target.name}.bak.{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}.{secrets.token_hex(3)}"
        )
        shutil.copy2(target, backup)
        backup_path = str(backup)
    tmp = target.with_name(f"{target.name}.tmp.{os.getpid()}.{secrets.token_hex(4)}")
    tmp.write_bytes(encoded.rstrip() + b"\n")
    tmp.replace(target)
    return {
        "ok": True,
        "path": str(target),
        "relativePath": target.relative_to(root).as_posix(),
        "backupPath": backup_path,
        "bytes": target.stat().st_size,
        "savedAt": _utc_now(),
    }


def read_harness_instruction(root: Path, relative_path: str) -> dict[str, Any]:
    root = root.resolve()
    target = _validate_instruction_path(root, relative_path)
    content = target.read_text(encoding="utf-8", errors="replace") if target.exists() else ""
    return {
        "path": str(target),
        "relativePath": target.relative_to(root).as_posix(),
        "exists": target.exists(),
        "content": content,
        "bytes": len(content.encode("utf-8")),
    }


def _resolve_credential(
    profile: dict[str, Any],
    source_env: dict[str, str] | None,
) -> tuple[str, str]:
    credential_name = str(profile.get("credentialEnv") or "").strip()
    if not credential_name:
        return "", ""
    value = str((source_env or {}).get(credential_name) or os.environ.get(credential_name) or "").strip()
    return credential_name, value


def harness_gateway_environment(
    root: Path,
    harness_id: str,
    profile_id: str = "",
    source_env: dict[str, str] | None = None,
) -> dict[str, str]:
    """Build child-process env for supported provider authentication.

    Profiles never store secrets — only env var *names* and public base URLs.
    Claude uses only Anthropic-supported login/API/enterprise gateway surfaces.
    Grok may use its documented GROK_MODELS_BASE_URL + XAI_API_KEY overlay.
    """

    profile = resolve_harness_profile(root, harness_id, profile_id)
    if not profile:
        return {}
    env: dict[str, str] = {}
    mode = str(profile.get("compatibilityMode") or "").strip().lower()
    credential_name, credential_value = _resolve_credential(profile, source_env)

    if harness_id == "claude-code":
        if mode in {"cliproxy", "local-proxy", "openai-compatible"}:
            raise ValueError(
                "Claude Code cannot use Codex OAuth, CLIProxyAPI, or an OpenAI-compatible "
                "credential bridge. Use official Claude login, Anthropic API key, Bedrock, "
                "Vertex, or an Anthropic Messages API gateway."
            )
        if mode not in {
            "",
            "native",
            "api-key",
            "anthropic-gateway",
            "enterprise-gateway",
            "aws-bedrock",
            "google-vertex",
        }:
            raise ValueError(f"Unsupported Claude Code compatibility mode: {mode}")
        if mode == "aws-bedrock":
            env["CLAUDE_CODE_USE_BEDROCK"] = "1"
        if mode == "google-vertex":
            env["CLAUDE_CODE_USE_VERTEX"] = "1"
        if profile.get("baseUrl"):
            if mode not in {"anthropic-gateway", "enterprise-gateway"}:
                raise ValueError(
                    "A custom Claude base URL requires the anthropic-gateway or "
                    "enterprise-gateway compatibility mode."
                )
            env["ANTHROPIC_BASE_URL"] = str(profile["baseUrl"]).rstrip("/")
        if profile.get("model"):
            env["ANTHROPIC_MODEL"] = str(profile["model"])
            env["FLUXIO_HARNESS_MODEL"] = str(profile["model"])
        if profile.get("smallModel"):
            env["ANTHROPIC_DEFAULT_HAIKU_MODEL"] = str(profile["smallModel"])
        if credential_value:
            credential_target = (
                "ANTHROPIC_API_KEY"
                if str(profile.get("credentialKind") or "").strip().lower() == "api-key"
                else "ANTHROPIC_AUTH_TOKEN"
            )
            env[credential_target] = credential_value
            if credential_name and credential_name != credential_target:
                env[credential_name] = credential_value
        if mode:
            env["FLUXIO_HARNESS_COMPAT"] = mode

    elif harness_id == "grok-build":
        base_url = str(profile.get("baseUrl") or "").strip().rstrip("/")
        if base_url:
            # Documented xAI open surface for OpenAI-compatible / corporate gateways.
            env["GROK_MODELS_BASE_URL"] = base_url
            if mode in {"cliproxy", "local-proxy", "openai-compatible"}:
                env["FLUXIO_HARNESS_COMPAT"] = mode or "openai-compatible"
        if credential_value:
            # Prefer documented XAI_API_KEY; also mirror source name for env_key configs.
            env["XAI_API_KEY"] = credential_value
            if credential_name and credential_name not in {"XAI_API_KEY", "GROK_CODE_XAI_API_KEY"}:
                env[credential_name] = credential_value
        elif mode in {"api-key", "xai-native", "native", ""} and not base_url:
            # No profile credential — leave ambient XAI_API_KEY alone (do not clear).
            pass
        if profile.get("model"):
            env["FLUXIO_HARNESS_MODEL"] = str(profile["model"])

    elif harness_id == "kimi-code":
        if credential_value:
            env[credential_name or "KIMI_API_KEY"] = credential_value
        if profile.get("baseUrl"):
            env["FLUXIO_HARNESS_BASE_URL"] = str(profile["baseUrl"]).rstrip("/")

    if mode:
        env.setdefault("FLUXIO_HARNESS_COMPAT", mode)
    if profile.get("id"):
        env["FLUXIO_HARNESS_PROFILE"] = str(profile["id"])
    return env


def merge_harness_launch_env(
    root: Path,
    harness_id: str,
    *,
    profile_id: str = "",
    base_env: dict[str, str] | None = None,
) -> dict[str, str]:
    """Merge runtime env with a harness profile gateway overlay."""
    env = dict(base_env or os.environ)
    env.update(harness_gateway_environment(root, harness_id, profile_id, env))
    return env


def _probe_harness_command(command: str, root: Path) -> tuple[bool, str, str]:
    """Prove that a discovered CLI is executable, not merely present on PATH."""

    args = [command, "--version"]
    if os.name == "nt" and Path(command).suffix.lower() in {".bat", ".cmd"}:
        args = ["cmd", "/d", "/s", "/c", subprocess.list2cmdline(args)]
    try:
        completed = subprocess.run(
            args,
            cwd=str(root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
            check=False,
            env=runtime_subprocess_env(root),
            **hidden_windows_subprocess_kwargs(),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, "", f"{type(exc).__name__}: {exc}"
    output = " ".join((completed.stdout or completed.stderr or "").split())[:240]
    if completed.returncode == 0:
        return True, output, ""
    return False, output, output or f"Version probe exited with {completed.returncode}."


def build_harness_catalog(root: Path, runtime_statuses: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    root = root.resolve()
    status_by_id = {
        str(row.get("runtime_id") or row.get("runtimeId") or ""): row
        for row in (runtime_statuses or [])
        if isinstance(row, dict)
    }
    rows: list[dict[str, Any]] = []
    for spec in HARNESS_SPECS:
        status = status_by_id.get(spec.execution_adapter, {})
        command = str(
            status.get("command")
            or runtime_which(spec.command_name, root)
            or shutil.which(spec.command_name)
            or ""
        )
        installed = spec.harness_id == "fluxio-hybrid" or bool(command)
        readiness_detail = ""
        probed_version = ""
        if spec.harness_id == "fluxio-hybrid":
            detected = True
        elif status:
            detected = bool(status.get("detected"))
            readiness_detail = " ".join(
                str(item) for item in status.get("issues", []) if str(item).strip()
            )[:500]
        elif command:
            detected, probed_version, readiness_detail = _probe_harness_command(
                command,
                root,
            )
        else:
            detected = False
        if spec.harness_id == "fluxio-hybrid":
            command = "fluxio-web-backend"
        row = asdict(spec)
        row.update(
            {
                "harnessId": spec.harness_id,
                "executionAdapter": spec.execution_adapter,
                "commandName": spec.command_name,
                "defaultModel": spec.default_model,
                "instructionFiles": list(spec.instruction_files),
                "skillRoots": list(spec.skill_roots),
                "detected": detected,
                "installed": installed,
                "command": command,
                "version": status.get("version") or probed_version,
                "readiness": (
                    "ready"
                    if detected
                    else "blocked"
                    if installed
                    else "not-installed"
                ),
                "readinessDetail": readiness_detail,
                "capabilities": [
                    {
                        "key": key,
                        "label": label,
                        "support": support,
                        "available": detected and support == "native",
                    }
                    for key, label, support in spec.capabilities
                ],
            }
        )
        for key in (
            "harness_id",
            "execution_adapter",
            "command_name",
            "default_model",
            "instruction_files",
            "skill_roots",
            "model_policy",
            "docs_url",
        ):
            row.pop(key, None)
        row["modelPolicy"] = spec.model_policy
        row["docsUrl"] = spec.docs_url
        rows.append(row)
    return {
        "schema": "fluxio.harness_catalog.v1",
        "generatedAt": _utc_now(),
        "workspace": str(root),
        "harnesses": rows,
        "profiles": _load_profiles(root).get("profiles", []),
        "context": discover_harness_context(root),
        "semantics": {
            "model": "Inference engine selected by a route.",
            "harness": "Agent environment that owns tools, sessions, rules, and native capabilities.",
            "orchestrator": "NEYVIA schedules and supervises one or more harness executions.",
            "profile": (
                "Operator-owned gateway overlay: baseUrl + credentialEnv name + model alias. "
                "Secrets stay in the process environment; never in harness_profiles.json."
            ),
        },
        "openSurfaces": {
            "grok-build": {
                "auth": ["XAI_API_KEY", "GROK_CODE_XAI_API_KEY", "grok login --device-auth (operator-owned)"],
                "gateway": ["GROK_MODELS_BASE_URL", "~/.grok/config.toml [model.*]"],
                "transport": ["--output-format streaming-json", "grok agent stdio (ACP)"],
                "docs": "https://docs.x.ai/build/cli/reference",
            },
            "claude-code": {
                "auth": [
                    "Official Claude Code login (Claude subscription or Anthropic Console)",
                    "ANTHROPIC_API_KEY",
                    "Amazon Bedrock or Google Vertex AI",
                ],
                "gateway": [
                    "Operator-owned Anthropic Messages API gateway via ANTHROPIC_BASE_URL",
                ],
                "transport": [
                    "--output-format stream-json",
                    "bounded --max-turns",
                    "explicit --allowedTools",
                ],
                "docs": "docs/CLAUDE_CODE_COMPLIANCE.md",
            },
        },
    }

