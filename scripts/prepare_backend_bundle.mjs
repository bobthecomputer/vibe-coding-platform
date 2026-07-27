/**
 * Prepare the Python backend for inclusion in the Tauri bundle.
 *
 * `tauri.conf.json` copies `src/grant_agent` and `scripts` into the installer as
 * directory resources, which preserves package structure but copies the directory
 * verbatim. This script removes build detritus that must not ship, and asserts the
 * layout the desktop shell expects at runtime (`runtime_env::is_backend_root`), so a
 * broken bundle fails the build instead of failing on a user's machine.
 *
 * Deliberately dependency-free and written in Node rather than Python: it runs
 * before the backend runtime is guaranteed to exist.
 */

import { readdirSync, rmSync, statSync, existsSync } from "node:fs";
import { join, dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const repoRoot = resolve(dirname(fileURLToPath(import.meta.url)), "..");

/** Directories that are regenerated on demand and must never reach the installer. */
const PURGE_DIR_NAMES = new Set(["__pycache__", ".pytest_cache", ".mypy_cache"]);

/** Files the shell resolves at runtime; their absence means a broken install. */
const REQUIRED_PATHS = [
  "src/grant_agent/cli.py",
  "src/grant_agent/web_backend.py",
  "scripts/verify_authenticated_live_agent.py",
  "src-tauri/resources/backend-requirements.txt",
];

function purge(directory) {
  let removed = 0;
  let entries;
  try {
    entries = readdirSync(directory, { withFileTypes: true });
  } catch {
    return 0;
  }

  for (const entry of entries) {
    if (!entry.isDirectory()) continue;
    const full = join(directory, entry.name);
    if (PURGE_DIR_NAMES.has(entry.name)) {
      rmSync(full, { recursive: true, force: true });
      removed += 1;
      continue;
    }
    removed += purge(full);
  }
  return removed;
}

function purgeGeneratedDirectory(directory) {
  if (!existsSync(directory)) return 0;
  rmSync(directory, { recursive: true, force: true });
  return 1;
}

function byteSize(directory) {
  let total = 0;
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const full = join(directory, entry.name);
    total += entry.isDirectory() ? byteSize(full) : statSync(full).size;
  }
  return total;
}

// A previously launched release executable may have imported directly from the
// generated staging tree. Purge that tree as well so an incremental rebuild
// cannot preserve bytecode that was created before PYTHONDONTWRITEBYTECODE was
// enforced by the desktop runtime.
const stagedBackendRoot = join(repoRoot, "src-tauri", "target", "release", "backend");
const removed =
  purge(join(repoRoot, "src", "grant_agent")) +
  purge(join(repoRoot, "scripts")) +
  purge(stagedBackendRoot) +
  purgeGeneratedDirectory(join(stagedBackendRoot, ".agent_control")) +
  purgeGeneratedDirectory(join(stagedBackendRoot, ".agent_runs"));

const missing = REQUIRED_PATHS.filter((relative) => !existsSync(join(repoRoot, relative)));
if (missing.length > 0) {
  console.error(
    `Backend bundle is incomplete; these paths are required but missing:\n  ${missing.join("\n  ")}`,
  );
  process.exit(1);
}

const backendBytes = byteSize(join(repoRoot, "src", "grant_agent"));
console.log(
  `Backend bundle ready: purged ${removed} cache director${removed === 1 ? "y" : "ies"}, ` +
    `grant_agent is ${(backendBytes / 1024 / 1024).toFixed(1)} MiB.`,
);
