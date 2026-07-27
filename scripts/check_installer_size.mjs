/**
 * Enforce the Neyvia core installer's size budget and content rules.
 *
 * Neyvia's premise is a small core that installs optional CLIs, models, and
 * marketplace applications on demand. Nothing enforces that premise on its own:
 * a single transitive dependency can quietly add tens of megabytes to the core,
 * and nobody notices until the download is the thing users complain about. This
 * check fails the build instead.
 *
 * It enforces two separate things, because size alone is a lagging indicator:
 *   1. Artifact sizes against `src-tauri/installer-budget.json`.
 *   2. Forbidden content in the staged resources — model weights, FFmpeg, GPU
 *      runtimes, node_modules — which are wrong in the core at *any* size.
 *
 * Run after `tauri build`. Exits non-zero on any violation.
 * Dependency-free by design: a packaging guard that needs packages installed is
 * a guard that gets skipped.
 */

import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join, dirname, resolve, relative } from "node:path";
import { fileURLToPath } from "node:url";

const repoRoot = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const cargoTargetRoot = process.env.CARGO_TARGET_DIR
  ? resolve(repoRoot, process.env.CARGO_TARGET_DIR)
  : join(repoRoot, "src-tauri", "target");
const releaseRoot = join(cargoTargetRoot, "release");
const budgetPath = join(repoRoot, "src-tauri", "installer-budget.json");

const MIB = 1024 * 1024;
const mib = (bytes) => `${(bytes / MIB).toFixed(2)} MiB`;

if (!existsSync(budgetPath)) {
  console.error(`Missing budget file: ${relative(repoRoot, budgetPath)}`);
  process.exit(1);
}
const budget = JSON.parse(readFileSync(budgetPath, "utf8"));

/** Largest file matching a suffix under a directory, or null. */
function findArtifact(directory, suffix) {
  if (!existsSync(directory)) return null;
  const matches = readdirSync(directory)
    .filter((name) => name.toLowerCase().endsWith(suffix))
    .map((name) => ({ path: join(directory, name), size: statSync(join(directory, name)).size }))
    .sort((a, b) => b.size - a.size);
  return matches[0] ?? null;
}

function walk(directory) {
  const files = [];
  if (!existsSync(directory)) return files;
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const full = join(directory, entry.name);
    if (entry.isDirectory()) files.push(...walk(full));
    else files.push(full);
  }
  return files;
}

const violations = [];
const report = [];

// --- artifact sizes --------------------------------------------------------

const artifacts = [
  { key: "msi", found: findArtifact(join(releaseRoot, "bundle", "msi"), ".msi") },
  { key: "nsis", found: findArtifact(join(releaseRoot, "bundle", "nsis"), ".exe") },
];

for (const { key, found } of artifacts) {
  const limit = budget.budgets?.[key];
  if (!limit) continue;
  if (!found) {
    // A missing artifact is reported, not silently passed: "no file" must never
    // read as "within budget".
    report.push(`  ${limit.label}: not built (skipped)`);
    continue;
  }
  const withinBudget = found.size <= limit.maxBytes;
  report.push(
    `  ${limit.label}: ${mib(found.size)} / ${mib(limit.maxBytes)} ${withinBudget ? "OK" : "OVER"}`,
  );
  if (!withinBudget) {
    violations.push(
      `${limit.label} is ${mib(found.size)}, over its ${mib(limit.maxBytes)} budget. ` +
        `Something heavy was added to the core installer.`,
    );
  }
}

// --- staged resources ------------------------------------------------------

const stagedRoot = join(releaseRoot, "backend");
const stagedFiles = walk(stagedRoot);

if (stagedFiles.length === 0) {
  violations.push(
    `No staged backend resources found at ${relative(repoRoot, stagedRoot)}. ` +
      `The installer would ship without its backend — run \`npm run tauri -- build\` first.`,
  );
} else {
  const stagedBytes = stagedFiles.reduce((total, file) => total + statSync(file).size, 0);
  const limit = budget.budgets?.stagedResources;
  if (limit) {
    const withinBudget = stagedBytes <= limit.maxBytes;
    report.push(
      `  ${limit.label}: ${mib(stagedBytes)} / ${mib(limit.maxBytes)} ${withinBudget ? "OK" : "OVER"} (${stagedFiles.length} files)`,
    );
    if (!withinBudget) {
      violations.push(
        `${limit.label} total ${mib(stagedBytes)}, over its ${mib(limit.maxBytes)} budget.`,
      );
    }
  }

  // --- forbidden content ---------------------------------------------------

  for (const rule of budget.forbiddenContent ?? []) {
    const pattern = new RegExp(rule.pattern, "i");
    const offenders = stagedFiles
      .map((file) => relative(stagedRoot, file).split("\\").join("/"))
      .filter((relativePath) => pattern.test(relativePath));
    if (offenders.length > 0) {
      violations.push(
        `Forbidden content in the core installer (${offenders.length} file(s) matching /${rule.pattern}/): ` +
          `${rule.reason}\n      e.g. ${offenders.slice(0, 3).join(", ")}`,
      );
    }
  }
}

// --- verdict ---------------------------------------------------------------

console.log("Neyvia core installer budget:");
for (const line of report) console.log(line);

if (violations.length > 0) {
  console.error(`\nInstaller budget check FAILED (${violations.length}):`);
  for (const violation of violations) console.error(`  - ${violation}`);
  console.error(
    `\nThe core installer must stay thin. If this growth is genuinely required, ` +
      `raise the budget in src-tauri/installer-budget.json and record why.`,
  );
  process.exit(1);
}

console.log("\nInstaller budget check passed: the core stayed thin.");
