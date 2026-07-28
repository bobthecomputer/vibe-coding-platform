#!/usr/bin/env node
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import path from "node:path";

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const launcher = path.join(scriptDir, "launch_neyvia.py");
const python = process.platform === "win32" ? "python" : "python3";
const result = spawnSync(python, [launcher, ...process.argv.slice(2)], { stdio: "inherit" });
process.exit(result.status ?? 1);
