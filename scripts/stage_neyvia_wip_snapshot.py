"""Stage a safe, complete Neyvia source workspace for immutable NAS transfer."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
STAGING_ROOT = ROOT / ".agent_control" / "wip_staging"

EXCLUDED_DIRECTORIES = {
    ".git",
    ".hg",
    ".svn",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".cache",
    ".tox",
    ".nox",
    ".venv",
    ".venv-win",
    "venv",
    "env",
    "node_modules",
    "bower_components",
    "__pycache__",
    "target",
    ".next",
    ".nuxt",
    ".svelte-kit",
    ".parcel-cache",
    ".turbo",
    ".vite",
    "coverage",
    "htmlcov",
    "tmp",
    "temp",
    "tmp-ui-checks",
    ".zsign_cache",
    ".codex-backups",
    ".codex-nas-stage",
    ".codex-release-staging",
    ".agent_runs",
    ".agent_runs_eval",
    ".agent_runs_replay",
    ".agent_runs_test",
    ".checkpoint_test",
    ".demo_bundle_test",
    ".demo_dashboard_test",
    ".doc_ingestion_test",
    ".suite_report_test",
}

EXCLUDED_ROOT_FILES = {
    ".agent_memory_test.json",
    ".neyvia-candidate-complete.json",
    ".neyvia-wip-complete.json",
    "AGENTS.md",
    "HEARTBEAT.md",
    "IDENTITY.md",
    "NEYVIA_WIP_MANIFEST.json",
    "SOUL.md",
    "TOOLS.md",
    "USER.md",
    "openclaw-workspace-state.json",
    "repair_loop_log.md",
}

EXCLUDED_SUFFIXES = {
    ".pyc",
    ".pyo",
    ".log",
    ".pid",
    ".tmp",
    ".temp",
    ".tar",
}

WINDOWS_RESERVED_STEMS = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{index}" for index in range(1, 10)),
    *(f"LPT{index}" for index in range(1, 10)),
}

ALLOWED_AGENT_CONTROL_ROOTS = (
    Path("capability_os") / "qa",
    Path("runtime_proof"),
    Path("nas_transfers"),
)

def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_excluded(relative: Path) -> bool:
    parts = relative.parts
    if not parts:
        return True
    if any(part in EXCLUDED_DIRECTORIES for part in parts[:-1]):
        return True
    if parts[0] == ".agent_control":
        agent_relative = Path(*parts[1:])
        if not any(
            agent_relative == allowed
            or allowed in agent_relative.parents
            for allowed in ALLOWED_AGENT_CONTROL_ROOTS
        ):
            return True
    if len(parts) == 1 and parts[0] in EXCLUDED_ROOT_FILES:
        return True
    name = parts[-1]
    # A source tree can contain these names through Git or another platform,
    # but a mapped Windows NAS cannot materialize them. Excluding the reserved
    # stem makes the staged manifest portable instead of failing mid-transfer.
    if Path(name).stem.upper() in WINDOWS_RESERVED_STEMS:
        return True
    if name.startswith(".tmp"):
        return True
    if Path(name).suffix.lower() in EXCLUDED_SUFFIXES:
        return True
    if name == ".env" or name.startswith(".env."):
        return True
    return False


def _stage(name: str) -> tuple[Path, dict[str, object]]:
    destination = (STAGING_ROOT / name).resolve()
    destination.relative_to(STAGING_ROOT.resolve())
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)

    rows: list[dict[str, object]] = []
    excluded: list[str] = []
    for source in sorted(ROOT.rglob("*")):
        relative = source.relative_to(ROOT)
        if destination == source or destination in source.parents:
            continue
        if source.is_symlink():
            excluded.append(f"{relative.as_posix()}:symlink")
            continue
        if not source.is_file():
            continue
        if _is_excluded(relative):
            excluded.append(relative.as_posix())
            continue
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        rows.append(
            {
                "path": relative.as_posix(),
                "bytes": target.stat().st_size,
                "sha256": _sha256(target),
            }
        )

    digest = hashlib.sha256()
    for row in rows:
        digest.update(str(row["path"]).encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(row["sha256"]).encode("ascii"))
        digest.update(b"\n")
    manifest = {
        "schema": "neyvia.safe-workspace-wip.v1",
        "name": name,
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "files": len(rows),
        "bytes": sum(int(row["bytes"]) for row in rows),
        "treeSha256": digest.hexdigest(),
        "sha256Manifest": rows,
        "exclusionPolicy": {
            "purpose": "Exclude credentials, agent identity/configuration, caches, installed dependencies, build intermediates, temporary state, and obsolete transfer archives.",
            "excludedCount": len(excluded),
        },
    }
    manifest_path = destination / "NEYVIA_WIP_MANIFEST.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return destination, manifest


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Stage a safe complete workspace for push_neyvia_wip_ssh.py."
    )
    parser.add_argument("--name", required=True)
    args = parser.parse_args()
    destination, manifest = _stage(str(args.name).strip().lower())
    print(
        json.dumps(
            {
                "ok": True,
                "destination": str(destination),
                "filesBeforeEmbeddedManifest": manifest["files"],
                "bytesBeforeEmbeddedManifest": manifest["bytes"],
                "treeSha256BeforeEmbeddedManifest": manifest["treeSha256"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
