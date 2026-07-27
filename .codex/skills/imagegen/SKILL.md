---
name: imagegen
description: Generate or edit a real PNG image through Fluxio's authenticated image workspace and return an artifact receipt.
---

# Image Generation

Use this skill when a project needs a generated or edited bitmap image. The output must be a real PNG artifact, not a canvas placeholder or local composition draft.

## Fluxio Contract

1. Send `image_playground_operation_command` with `providerId` set to `codex_subscription_gpt_image2`.
2. Include `skillInvocation.skillId` set to `imagegen` and require a skill receipt.
3. Use the project workspace path and a concrete prompt that describes the intended visible result.
4. Accept success only when the backend returns an image artifact, manifest, SHA-256 hashes, and a `fluxio.skill_invocation_receipt.v1` receipt with status `executed`.
5. Report authentication, routing, or artifact validation failures as blocked. Do not substitute a local draft or sample image.

## Proof

Attach the served artifact URL, artifact path, manifest path, provider/model route, skill source path, and skill hash to the mission or image history entry.
