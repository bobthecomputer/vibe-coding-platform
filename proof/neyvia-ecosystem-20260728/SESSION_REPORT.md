# Neyvia ecosystem session report

Date: 2026-07-28 (Europe/Paris)

## Outcome

Neyvia now exposes a native OWN agent, durable Harness jobs, sequential
provider connection, model/provider identities, independently versioned
Marketplace applications, and truthful runtime/tool readiness. Signal Briefs
is the primary evidence-brief application. Solentir is a separate native
intelligence-program application rebuilt from zero; it does not embed or reuse
World Monitor.

The public/current NAS pointer was not changed.

## Repositories

- Neyvia platform: `codex/neyvia-solentir-proof`
- Signal Briefs: `f4011b8f4829f33fa17ce39e3a3e8abf3ceceb8b`
- Solentir: `a9dea968ca85446ef9b0613db8482b8821d5ea36`

Signal Briefs and Solentir have independent Git histories, dependency trees,
health checks, ports, state stores, and Marketplace identities.

## Implemented

- Added OWN (`neyvia-agent`) as Neyvia's bounded plan-first agent with durable
  receipts, progressive native/managed tools, specialists, approval policy,
  and two explicit transports:
  - native Responses-compatible model loop when a provider route is configured;
  - Codex CLI supervised subscription transport when only official Codex OAuth
    is available.
- Added real Codex, OWN, OpenClaw, Hermes, OpenCode, Kimi, Claude Code, and Grok
  runtime discovery. Cursor remains visibly not installed.
- Repaired OpenClaw for Node `22.23.1`, upgraded it to `2026.7.1-2`, and verified
  the gateway.
- Installed Hermes `0.19.0`, imported the official Codex OAuth route once, and
  added a repeatable auth-sync setup command for token rotation.
- Added one-at-a-time provider authentication queueing. API keys remain a
  separate path and secret values are never written to route profiles.
- Enforced Claude Code's official login/API, Bedrock, Vertex, or
  Anthropic-compatible gateway routes. Codex OAuth/CLIProxy is rejected for
  Claude. The UI warns that routing an Anthropic consumer subscription through
  a gateway can put that Anthropic account at risk; the warning explicitly does
  not apply to official OpenAI Codex OAuth.
- Added durable Harness job list/start/cancel backend commands and fixed the
  Windows worker-PID race that could falsely mark a live job interrupted.
- Fixed OWN launches from the Harness UI, including the read-only mirror,
  managed virtualenv resolution, and Codex non-repository execution.
- Added the canonical Neyvia launcher/setup names while retaining legacy
  aliases only where required for compatibility and migration.
- Added 26 Marketplace applications. Signal Briefs and Solentir install
  durably and open in their own embedded workspaces.
- Added a reproducible ecosystem setup script that distinguishes the three
  repositories and verifies each dependency tree independently.

## Runtime proof

- OWN through the actual Harness UI and durable worker:
  `NEYVIA_UI_QUEUE_OK`
- OWN direct receipt:
  `neyvia_0d17f36b6de94561a0abc14dbc5f701c`
- Codex direct live request:
  `NEYVIA_CODEX_SPAWN_OK`
- OpenClaw direct live request:
  `NEYVIA_OPENCLAW_SPAWN_OK`
- Hermes using the imported Codex OAuth identity:
  `NEYVIA_HERMES_SPAWN_OK`
- Claude Code `2.1.220`: installed, official authentication absent.
- Grok Build `0.2.112`: installed, authentication not claimed.
- Kimi Code `0.29.2`: installed, authentication/model not configured.
- OpenCode `1.18.7`: provider reached previously, but the configured account
  has insufficient balance.
- Cursor Agent: not installed.
- CLIProxyAPI: optional and not installed. No Codex refresh token was copied
  into a second refresh owner.

The Harness list's `ready` label means the CLI executable passed its version
probe. The native inspection panel separately reports provider authentication.

## Applications

### Signal Briefs

- Native following-graph and alternative-source API evidence collection.
- Real run: 20 accounts, 20 timelines, 78 posts, 0 collection failures.
- Codex authoring plus deterministic gates and local Ollama review.
- Eight snapshots, nine artifacts, and an approved internal brief.
- Health: `neyvia.signal-briefs/health/v1`.

### Solentir

- Fresh React/Node application with no World Monitor code.
- Durable programs, launches, briefs, signals, snapshots, artifacts, traces,
  and internal approval.
- Uses Signal Briefs only as a separate evidence engine through a verified API.
- Health: `neyvia.solentir/health/v1`.

## Tools truth

- 89 catalogued capabilities.
- 54 tool packages.
- 98 typed operations.
- 17 verified/agent-ready contracts.
- 2 execution-ready packages on this machine.
- 0 packages are currently labelled production-ready.

The larger catalogue is useful discovery metadata, not a claim that every tool
can execute on the current host.

## Verification

- Neyvia targeted Python suite: `245 passed`.
- Neyvia frontend suite: `107 passed`.
- Signal Briefs: `7 passed`, production frontend build passed, audit 0.
- Solentir: `3 passed`, production frontend build passed, audit 0.
- Neyvia npm production audit: 0 vulnerabilities.
- Neyvia frontend production build: passed.
- Tauri compiled `neyvia-desktop.exe` and produced MSI/NSIS bundles, then
  correctly stopped at updater signing because `TAURI_SIGNING_PRIVATE_KEY` is
  not installed in this environment. No signing bypass was added.
- Runtime doctor: core ready, Node compatible, OpenClaw gateway healthy.
- Chrome user path:
  - signed in to canonical Neyvia on port `47881`;
  - installed/opened Signal Briefs and Solentir from Marketplace;
  - inspected OWN, Claude, Grok, and the durable queue;
  - completed a real OWN job and observed its durable result;
  - observed the Anthropic gateway warning.

## Proof

- `signal-briefs-embedded.png`
- `solentir-embedded.png`
- `harness-own-completed-anthropic-warning.png`

## Problems encountered

- An older unrelated development server was already using port `47880`; it was
  left untouched and canonical Neyvia was tested on `47881`.
- The Harness UI initially called backend commands that were only declared in
  frontend tests. Real Chrome testing exposed and fixed the missing commands.
- Windows virtualenv launcher shims created a PID-registration race in detached
  Harness jobs. The real worker's self-registered PID is now authoritative.
- The first read-only OWN launch used an ambient stale console entry point; OWN
  now resolves its executable from the source workspace's managed runtime.
- Codex rejected the isolated non-Git mirror; OWN now uses the documented
  `--skip-git-repo-check` execution option for that sealed read-only copy.
- Desktop updater signing remains external to the repository. The public key
  is configured, but the private signing key must be supplied through the
  release environment before a signed public desktop release can be published.

## Next session

Preflight provider authentication and account credit before model
conversations. Install/authenticate only the CLIs needed for the next mission,
then promote individual tool packages from agent-ready to execution-ready only
after a real operation receipt exists. Failed exploratory Harness receipts were
kept intentionally as diagnostic evidence; the latest run is completed.
