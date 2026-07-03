# NAS mission handoff

This note is for continuing Syntelos Control work from another computer.

## Live access

- Live Control URL: `https://sysnology.tail602108.ts.net:47880/control`
- Current project workspace: `/volume1/Saclay/projects/vibe-coding-platform`
- Live release path: `/volume1/Saclay/projects/syntelos/current`
- Runtime stack path: `/volume1/Saclay/projects/syntelos/runtime/bin`

Do not put local passwords or NAS credentials in Git. The generated Syntelos login note stays under `.agent_control` on the machine/NAS.

## Current mission

- Mission title: `Syntelos self-fix mission NAS`
- Runtime requested: `hermes`
- Current behavior goal: mission-first Control UI with readable Hermes/Codex-style runtime reports, real mission snapshots, real runtime event proof, and no fabricated progress.
- Latest verified UI behavior: the mission thread renders delegated runtime output from mission session events instead of only generic control-cycle summaries.

## Important verification already run

- `python -m pytest tests\test_runtime_supervisor.py tests\test_web_backend.py tests\test_mission_control.py -q`
- `npm run frontend:build`
- Live Control folder verification:
  - Projects `+` opens the Add Project dialog.
  - `Browse NAS/server folders` opens the authenticated server-side picker.
  - The picker can open `/volume1/Saclay/projects/vibe-coding-platform` and lists real project folders such as `.git`, `docs`, `scripts`, `src`, and `web`.
  - Selecting the folder fills the project path.
  - Saving a project from that NAS path succeeds after the frontend save handler fix.

## Continuation notes

- Mission launch and login should be possible from another computer if it can reach the Tailnet/NAS URL.
- If Control loads but shows a login page, sign in through the local Syntelos account flow.
- If the app shows generic cycle summaries again, inspect `.agent_control/runtime_sessions/*.events.jsonl`; the real Hermes output should be there and the frontend should group those events into one mission report bubble.
- If Hermes appears unavailable, run the NAS runtime doctor before falling back to another runtime.
