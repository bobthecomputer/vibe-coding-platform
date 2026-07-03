from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SHARED_LIBRARY_RE = re.compile(r"(lib[A-Za-z0-9_.+-]+\.so(?:\.[0-9]+)*)")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _chrome_candidates(root: Path) -> list[Path]:
    candidates: list[Path] = []
    env_browser_path = str(os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH") or "").strip()
    if env_browser_path:
        candidates.append(Path(env_browser_path))
    for executable in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable"):
        found = shutil.which(executable)
        if found:
            candidates.append(Path(found))
    browser_roots = [
        Path(str(os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or "")),
        Path.home() / ".cache" / "ms-playwright",
        root / ".agent_control" / "runtime" / "home" / ".cache" / "ms-playwright",
        root.parent / "runtime" / "home" / ".cache" / "ms-playwright",
        root.parent.parent / "runtime" / "home" / ".cache" / "ms-playwright",
        root.parent.parent / ".cache" / "ms-playwright",
    ]
    for browser_root in browser_roots:
        if not str(browser_root) or not browser_root.exists():
            continue
        candidates.extend(browser_root.glob("**/chrome-linux64/chrome"))
        candidates.extend(browser_root.glob("**/chromium-*/chrome-linux/chrome"))
    unique: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate)
        if key in seen:
            continue
        seen.add(key)
        unique.append(candidate)
    return unique


def _browser_library_paths(root: Path) -> list[Path]:
    bases = [
        root / ".agent_control" / "runtime" / "browser-libs-bullseye" / "root",
        root.parent / "runtime" / "browser-libs-bullseye" / "root",
        root.parent.parent / "runtime" / "browser-libs-bullseye" / "root",
    ]
    paths: list[Path] = []
    for base in bases:
        for relative in (
            Path("usr/lib/x86_64-linux-gnu"),
            Path("usr/lib"),
            Path("lib/x86_64-linux-gnu"),
            Path("lib"),
        ):
            candidate = base / relative
            if candidate.exists():
                paths.append(candidate)
    unique: list[Path] = []
    seen: set[str] = set()
    for path in paths:
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        unique.append(path)
    return unique


def _install_hint(missing_libraries: list[str]) -> str:
    apt = shutil.which("apt-get")
    common_packages = [
        "libatk1.0-0",
        "libatk-bridge2.0-0",
        "libgtk-3-0",
        "libnss3",
        "libxss1",
        "libasound2",
        "libxcomposite1",
        "libxdamage1",
        "libxrandr2",
        "libgbm1",
    ]
    if apt:
        return "sudo apt-get update && sudo apt-get install -y " + " ".join(common_packages)
    if missing_libraries:
        return (
            "Install the missing Chrome shared libraries on the NAS host or run browser proof "
            "inside a Playwright-compatible container; missing: "
            + ", ".join(missing_libraries)
        )
    return "Install Playwright browser dependencies on the runtime host before requiring screenshot proof."


def build_browser_dependency_preflight(root: Path) -> dict[str, Any]:
    root = Path(root).resolve()
    checked_at = _utc_now()
    candidates = _chrome_candidates(root)
    existing = [candidate for candidate in candidates if candidate.exists()]
    if not existing:
        return {
            "schema": "fluxio.browser_dependency_preflight.v1",
            "checkedAt": checked_at,
            "root": str(root),
            "status": "missing_browser",
            "browserProofAvailable": False,
            "chromeExecutable": "",
            "missingLibraries": [],
            "error": "No Chromium/Chrome executable was found for Playwright proof.",
            "installHint": "Run Playwright browser install for the runtime user, then rerun this preflight.",
        }

    chrome = existing[0]
    library_paths = _browser_library_paths(root)
    env = os.environ.copy()
    ld_library_path = ":".join(str(path) for path in library_paths)
    if ld_library_path:
        env["LD_LIBRARY_PATH"] = (
            ld_library_path
            + (":" + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else "")
        )
    try:
        completed = subprocess.run(
            [str(chrome), "--version"],
            cwd=str(root),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {
            "schema": "fluxio.browser_dependency_preflight.v1",
            "checkedAt": checked_at,
            "root": str(root),
            "status": "failed",
            "browserProofAvailable": False,
            "chromeExecutable": str(chrome),
            "ldLibraryPath": ld_library_path,
            "missingLibraries": [],
            "error": str(exc),
            "installHint": _install_hint([]),
        }

    output = f"{completed.stdout}\n{completed.stderr}".strip()
    missing_libraries = sorted(set(SHARED_LIBRARY_RE.findall(output)))
    if completed.returncode != 0:
        status = "dependency_missing" if missing_libraries else "failed"
        return {
            "schema": "fluxio.browser_dependency_preflight.v1",
            "checkedAt": checked_at,
            "root": str(root),
            "status": status,
            "browserProofAvailable": False,
            "chromeExecutable": str(chrome),
            "ldLibraryPath": ld_library_path,
            "missingLibraries": missing_libraries,
            "error": output[:2000],
            "installHint": _install_hint(missing_libraries),
        }

    return {
        "schema": "fluxio.browser_dependency_preflight.v1",
        "checkedAt": checked_at,
        "root": str(root),
        "status": "passed",
        "browserProofAvailable": True,
        "chromeExecutable": str(chrome),
        "ldLibraryPath": ld_library_path,
        "missingLibraries": [],
        "version": output,
        "installHint": "",
    }


def write_browser_dependency_preflight(root: Path) -> dict[str, Any]:
    payload = build_browser_dependency_preflight(root)
    path = Path(root).resolve() / ".agent_control" / "browser_dependency_preflight.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload["receiptPath"] = str(path)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload
