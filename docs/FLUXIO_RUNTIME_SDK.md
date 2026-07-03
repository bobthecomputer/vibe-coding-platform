# Fluxio Runtime SDK

The SDK lets another local project call the same backend command surface the Fluxio UI uses.
It is intentionally thin: Fluxio owns auth, runtime routing, connected-app state, receipts, and proof files.

```python
from grant_agent.sdk import FluxioClient

client = FluxioClient(
    "https://your-fluxio-host:47880",
    username="operator",
    password="...",
)

receipt = client.runtime_lane_cycle(
    "Plan, implement, and verify the Solantir interior-materials import flow.",
    route_overrides=[
        {"role": "planner", "runtimeId": "hermes", "provider": "openai-codex", "model": "gpt-5.5", "effort": "high"},
        {"role": "executor", "runtimeId": "opencode", "provider": "openrouter", "model": "deepseek-v4-flash", "effort": "low"},
        {"role": "verifier", "runtimeId": "hermes", "provider": "openai-codex", "model": "gpt-5.5", "effort": "high"},
    ],
)
print(receipt["status"], receipt["receiptPath"])
```

Useful calls:

- `client.runtime_auto_update(force=False, dry_run=False)` checks/updates Hermes, OpenCLAW, and native OpenCode and returns the startup-style receipt.
- `client.runtime_lane_cycle(...)` runs planner, executor, and verifier as separate turns and returns a per-lane route/proof receipt.
- `client.solantir_intelligence_cycle(...)` runs the Solantir-ready route: GPT-5.5 planning, GLM execution through OpenCode/OpenRouter, and GPT-5.5 verification with Solantir feed/camera/briefing/DR context.
- `client.agent_chat(...)` sends one Agent Live turn through a selected runtime/provider/model.
- `client.connected_apps()` reads Fluxio connected-app bridge state.
- `client.record_delivery_receipt(...)` records a DR row through Fluxio after a browser notification, preview check, or supervised app event.

Solantir feed and DR route:

```python
from grant_agent.sdk import FluxioClient

client = FluxioClient("http://127.0.0.1:47880", username="operator", password="...")

receipt = client.solantir_intelligence_cycle(
    "Verify RSS feeds, camera/live-news panels, browser preview, and DR receipts before improving the Solantir UI.",
    workspace_path="Y:/projects/solantir-mindtower-fusion/Solantir",
)

client.record_delivery_receipt(
    mission_id=receipt.get("missionId", ""),
    event_kind="solantir.verification.completed",
    event_message="Solantir feed, camera, preview, and DR checks completed.",
    origin_runtime="hermes",
    origin_provider="openai-codex",
    origin_model="gpt-5.5",
)
```

Keep social credentials outside manifests, proof files, and browser-visible UI. Pass temporary credentials only through the local runtime/session that needs them, then rotate them.

For app integration manifests:

```python
from grant_agent.sdk import build_app_manifest, build_solantir_manifest, write_app_manifest

manifest = build_app_manifest(
    app_id="solantir-interior",
    name="Solantir Interior",
    description="Interior project catalog and workflow surfaces exposed to Fluxio.",
    endpoint="http://127.0.0.1:48710/fluxio",
    tasks=[{"task_id": "import-materials", "label": "Import materials", "description": "Import supplier materials into the catalog."}],
    context_surfaces=[{"surface_id": "material-catalog", "label": "Material catalog", "description": "Readable catalog status.", "access": "read"}],
    action_hooks=[{"hook_id": "queue-import", "label": "Queue import", "description": "Queue a material import job.", "mutability": "write"}],
)
write_app_manifest("config/connected_apps.solantir.json", manifest)

solantir_manifest = build_solantir_manifest(
    workspace_root="Y:/projects/solantir-mindtower-fusion/Solantir",
)
write_app_manifest("config/connected_apps.solantir-terminal.json", solantir_manifest)
```
