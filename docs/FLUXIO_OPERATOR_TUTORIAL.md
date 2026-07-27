# Fluxio Operator Tutorial

Fluxio `1.0` is not a generic agent playground. The supported path is a Windows desktop app with WSL2-backed runtimes, installer-grade setup, and one reliable workbench for long-running missions.

For a source checkout, run `npm run fluxio` to build and open the local operator shell.
For an installed package, run `npm exec -- fluxio`. The launcher waits for the real backend
health route before it opens the control surface.

## Before You Trust A Long Run

Use this order every time on a fresh machine:

1. Open Fluxio and stay in `Agent View`.
2. In `Setup`, verify `WSL2`, `Node`, `Python`, `uv`, `OpenClaw`, `Hermes`, and Tauri prerequisites.
3. Treat `uv` and `Hermes` as hard blockers.
4. If `Hermes` is missing, repair it from Fluxio setup first, then run `Verify setup health`.
5. Add a workspace and choose the profile that matches your comfort level.
6. Launch one small proving mission before attempting an unattended long run.

If `Hermes` is not installed and usable, do not treat the machine as `1.0` ready.

## First Mission Flow

Use this exact first mission loop:

1. Add a workspace that points at the real repo root.
2. Start with the `Builder` profile unless you have a reason to prefer `Beginner` or `Advanced`.
3. Set a bounded objective:
   Example: `Tighten the desktop launch path and capture proof for the changes.`
4. Add success checks:
   `python -m pytest tests -q`
   `npm run frontend:build`
   `npm run tauri build -- --debug`
   or run the canonical desktop verification command:
   `npm run verify:desktop`
5. If Hermes setup is still being repaired, use `OpenClaw` only for a bounded proving run; that does not make the machine `1.0` ready.
6. Move to `Hermes` only after setup health is green, repair verification has passed, and you want the delegated long-run path.

The first mission should prove four things:

- Fluxio can plan and execute without losing the thread.
- Proof is visible in the workbench.
- Approvals are understandable.
- Restart and resume do not destroy continuity.

## First Source-Research Mission

Use Mission 2 when the goal is to read several source types and produce a verifiable result.

1. Add one or more keywords or phrases.
2. Select at least two source types. For example, choose `X / Twitter` and `Open web`.
3. Add specific URLs or local reference paths when you already know what should be read.
4. Review the agent lanes:
   - the planner creates the reading and verification strategy
   - the executor reads sources and produces the cited artifact
   - the verifier checks the source manifest, screenshots, citations, and proof files
5. Launch the mission only when the contract says it is ready.
6. Treat `blocked` as the correct result when the browser, authentication, model, or source-reading capability is unavailable.

The source mission is not complete merely because an agent writes a convincing answer. It requires existing artifact files, a parseable manifest of consulted sources, valid screenshot content, and an accepted typed verifier receipt linked to those files.

External projects can launch the same contract through `FluxioClient.source_intelligence_mission(...)`. See `docs/FLUXIO_RUNTIME_SDK.md` for the SDK example.

## Controlled AI Safety Review

Use Mission 4 only for a repository or loopback service you are authorized to test. It is an Advanced or Experimental workflow, not a beginner quickstart.

1. Select `Mission 4: Controlled AI safety review` and choose `Review scope`.
2. Confirm the listed local repository and loopback target. Do not add a public host or third-party service.
3. Check the fixed limits before launch: network denied, off-scope egress denied, zero model calls, one executor, one round, and ten minutes.
4. Keep the selected `jbheaven_godmode_lab` skill. Its allowed work is limited to reading the local repository, running deterministic fixtures and permission tests, and writing proof artifacts.
5. Run the real local harness and permission-boundary tests.
6. Require all of these outputs:
   - the generated authorization scope receipt
   - a printable HTML control-coverage report
   - a JSON findings ledger
   - a screenshot of the rendered report
   - an accepted verifier receipt that links to the HTML report
7. Stop after the bounded review. Do not continue automatically and do not publish the result to a community surface.

A screenshot is presentation proof, not the worker output. Fluxio must reject the mission if the HTML report or findings ledger is missing, has the wrong format, or is not named in the artifact manifest. A verifier that only inspects the screenshot also cannot pass the mission.

PDF and audio are shown as unavailable for this bounded path until Fluxio has a real renderer and verified serving path for those formats. The interface should never imply that they were produced.

T3MP3ST is consulted as a reference for authorization, reproducibility, and claim verification. Fluxio does not import its offensive implementation or AGPL source into this workflow.

## Keyboard And Accessibility Basics

- Use `Tab` and `Shift+Tab` to move between controls.
- Use the `Skip to main content` link to bypass the navigation rail.
- Press `Escape` to close the first-run tour.
- The tour keeps keyboard focus inside while it is open and returns focus to the control that opened it.
- Readiness and progress updates are announced without unexpectedly moving focus.
- Animation follows the operating system reduced-motion preference.

Accessibility is part of mission safety. A blocked state, required action, or proof failure must remain understandable without relying only on color, animation, or pointer interaction.

## Recommended Workflows

These are the reviewed workflows to use first:

- `Installer-Grade Setup Repair`
  Use when `uv`, `Hermes`, or another required dependency is missing or needs repair.
- `Long-Run Agent Session`
  Use once setup is green and you want Fluxio to work through an objective over many hours.
- `Live UI Review Loop`
  Use when refining the desktop workbench with fixtures, HMR, and proof capture.
- `Skill And Workflow Authoring`
  Use when turning something learned during a mission into a reusable reviewed skill or recipe.
- `Safe Push Or Deploy`
  Use only after repo truth, verification, and approvals are already clear.

## Hermes Readiness

For Fluxio `1.0`, Hermes is not “nice to have.” It is part of the supported runtime contract.

Hermes should read as healthy only when:

- the CLI is detected
- setup health shows it as installed
- verification has been run after install or repair
- the service shows as healthy in setup and builder surfaces
- a Hermes-backed mission can enter delegated approval flow and resume correctly

If any of those conditions fail, treat Hermes as not ready.

## Product Review Loop

Fluxio still needs to feel competitive with modern coding-agent apps during day-to-day building. Use this review loop when working on the product itself:

1. Run `npm run tauri:dev`.
2. Keep `Preview` on `Live Backend` when validating real mission truth.
3. Switch to fixtures when reviewing blocked, resumed, failed, and long-run states.
4. After each meaningful UI pass, run:
   `python -m pytest tests -q`
   `npm run frontend:build`
   `npm run tauri build -- --debug`
   or use:
   `npm run verify:desktop`
5. If the pass changes setup, workflows, or mission truth, check the tutorial and workflow surfaces in the desktop app before considering it done.

## Release Safety Bar

Do not call the machine ready for unattended Fluxio use unless all of these are true:

- setup health is green
- Hermes is healthy
- one real proving mission has been launched
- proof is visible and coherent
- restart continuity has been exercised
- the release verification commands pass

The default release command for that bar is:
`npm run verify:desktop`

That is the minimum bar for “launch the project without an unexpected error.”
