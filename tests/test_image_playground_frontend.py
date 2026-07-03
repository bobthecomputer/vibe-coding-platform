from __future__ import annotations

import json
import pathlib
import subprocess
import textwrap
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


def run_node_module(script: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["node", "--input-type=module", "-e", textwrap.dedent(script)],
        cwd=ROOT,
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


class ImagePlaygroundFrontendTests(unittest.TestCase):
    def assert_node_ok(self, script: str) -> None:
        result = run_node_module(script)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_custom_image_provider_adapter_can_be_registered_and_invoked(self) -> None:
        self.assert_node_ok(
            """
            import assert from 'node:assert/strict';
            import { DEFAULT_IMAGE_PROJECT } from './web/src/fluxio/imagePlaygroundState.js';
            import {
              getProviderAdapter,
              registerImageProviderAdapter,
              requestProviderOperation,
            } from './web/src/fluxio/imageProviderAdapters.js';

            const adapter = registerImageProviderAdapter({
              id: 'unit-custom-provider',
              name: 'Unit Custom Provider',
              model: 'custom-image-model',
              statusLabel: 'Test lane',
              description: 'Verifies the provider layer is open for future adapters.',
              capabilities: ['generate', 'edit', 'composition'],
              async request({ project, operation, payload, snapshotDataUrl }) {
                assert.equal(operation, 'edit');
                assert.equal(project.provider.id, 'unit-custom-provider');
                assert.equal(payload.compositionIntent.includes('Preserve the manual layer positions'), true);
                assert.equal(snapshotDataUrl, 'data:image/png;base64,unit');
                return {
                  kind: 'provider',
                  provider: 'Unit Custom Provider',
                  message: 'custom adapter ran',
                  layer: {
                    id: 'layer-unit-result',
                    name: 'Unit provider result',
                    type: 'image',
                    src: 'data:image/png;base64,unit',
                    x: 0,
                    y: 0,
                    width: 1024,
                    height: 1024,
                  },
                };
              },
            });

            assert.equal(adapter.id, 'unit-custom-provider');
            assert.equal(getProviderAdapter('unit-custom-provider').name, 'Unit Custom Provider');

            const project = {
              ...DEFAULT_IMAGE_PROJECT,
              provider: { ...DEFAULT_IMAGE_PROJECT.provider, id: 'unit-custom-provider' },
            };
            const response = await requestProviderOperation(project, 'edit', {
              snapshotDataUrl: 'data:image/png;base64,unit',
            });

            assert.equal(response.message, 'custom adapter ran');
            assert.equal(response.layer.id, 'layer-unit-result');
            console.log('ok');
            """
        )

    def test_desktop_fixtures_keep_hermes_available_for_missions(self) -> None:
        self.assert_node_ok(
            """
            import assert from 'node:assert/strict';
            import { buildFixtureSnapshot } from './desktop-ui/fixtures.js';

            const fixture = buildFixtureSnapshot('live_review');
            assert.ok(fixture);
            assert.equal(fixture.snapshot.workspaces[0].default_runtime, 'hermes');
            assert.equal(fixture.snapshot.runtimes[0].runtime_id, 'hermes');
            assert.equal(fixture.snapshot.missions.find(item => item.mission_id === 'mission_live_review').runtime_id, 'hermes');
            assert.equal(fixture.snapshot.missions.some(item => item.runtime_id === 'hermes'), true);
            console.log('ok');
            """
        )

    def test_project_provider_payload_preserves_layer_geometry_and_selection_intent(self) -> None:
        self.assert_node_ok(
            """
            import assert from 'node:assert/strict';
            import { DEFAULT_IMAGE_PROJECT, projectToProviderPayload } from './web/src/fluxio/imagePlaygroundState.js';

            const project = {
              ...DEFAULT_IMAGE_PROJECT,
              prompt: { ...DEFAULT_IMAGE_PROJECT.prompt, preserveComposition: true },
              layers: [
                { ...DEFAULT_IMAGE_PROJECT.layers[0], x: 10.4, y: 20.6, width: 300.2, height: 400.8, promptRole: 'base' },
                { ...DEFAULT_IMAGE_PROJECT.layers[1], x: 111.9, y: 222.1, width: 123.4, height: 234.5, rotation: 7.5, promptRole: 'moved subject' },
              ],
              selection: { x: 44, y: 55, width: 66, height: 77, feather: 12, visible: true },
            };
            const payload = projectToProviderPayload(project, 'edit', { snapshotDataUrl: 'data:image/png;base64,snapshot' });

            assert.equal(payload.operation, 'edit');
            assert.deepEqual(payload.selection, project.selection);
            assert.equal(payload.layers[1].x, 112);
            assert.equal(payload.layers[1].y, 222);
            assert.equal(payload.layers[1].width, 123);
            assert.equal(payload.layers[1].height, 235);
            assert.equal(payload.layers[1].rotation, 7.5);
            assert.equal(payload.layers[1].promptRole, 'moved subject');
            assert.equal(payload.compositionIntent.includes('Preserve the manual layer positions'), true);
            assert.equal(payload.inputs.snapshotDataUrl, 'data:image/png;base64,snapshot');
            assert.equal(payload.inputs.visibleLayerCount, 2);
            assert.equal(payload.inputs.editRegion.x, 44);
            console.log('ok');
            """
        )

    def test_fluxio_shell_confirm_current_runtime_default_and_live_image_route(self) -> None:
        self.assert_node_ok(
            """
            import assert from 'node:assert/strict';
            import fs from 'node:fs';

            const shellSource = fs.readFileSync('./web/src/fluxio/FluxioShell.jsx', 'utf8');
            const referenceShellSource = fs.readFileSync('./web/src/fluxio/FluxioReferenceShell.jsx', 'utf8');

            assert.equal(shellSource.includes('defaultRuntime: "openclaw"'), true);
            assert.equal(shellSource.includes('OpenClaw'), true);
            assert.equal(shellSource.includes('Hermes'), true);
            assert.equal(referenceShellSource.includes('FluxioImagesSurface'), true);
            assert.equal(referenceShellSource.includes('image_playground_operation_command'), true);
            assert.equal(referenceShellSource.includes('Generating through Codex GPT-Image'), true);
            assert.equal(referenceShellSource.includes('Live backend bridge is unavailable'), true);
            assert.equal(referenceShellSource.includes('Generated image'), true);
            assert.equal(referenceShellSource.includes('Add reference'), true);
            console.log('ok');
            """
        )

    def test_image_prompt_presets_keep_disciplined_ui_inspiration(self) -> None:
        self.assert_node_ok(
            """
            import assert from 'node:assert/strict';
            import { IMAGE_PROMPT_PRESETS } from './web/src/fluxio/imagePlaygroundState.js';

            assert.deepEqual(
              IMAGE_PROMPT_PRESETS.map(preset => preset.id),
              ['saas-workbench', 'artifact-review', 'mobile-safe-controls'],
            );
            assert.equal(IMAGE_PROMPT_PRESETS[0].intent.includes('Linear'), true);
            assert.equal(IMAGE_PROMPT_PRESETS[0].style.includes('monochrome'), true);
            assert.equal(IMAGE_PROMPT_PRESETS[1].negative.includes('fake charts'), true);
            assert.equal(IMAGE_PROMPT_PRESETS[2].style.includes('responsive'), true);
            assert.equal(IMAGE_PROMPT_PRESETS.every(preset => preset.strength > 0 && preset.strength < 1), true);
            console.log('ok');
            """
        )

    def test_layer_state_helpers_support_selection_layers_and_safe_deletion(self) -> None:
        self.assert_node_ok(
            """
            import assert from 'node:assert/strict';
            import {
              DEFAULT_IMAGE_PROJECT,
              createLayerFromSelection,
              removeLayerFromProject,
              updateLayerInProject,
            } from './web/src/fluxio/imagePlaygroundState.js';

            const project = {
              ...DEFAULT_IMAGE_PROJECT,
              selection: { x: 90.2, y: 100.8, width: 180.4, height: 210.6, feather: 16, visible: true },
            };
            const withRegion = createLayerFromSelection(project, { name: 'Moveable selected object', promptRole: 'object to relocate' });
            const region = withRegion.layers.at(-1);

            assert.equal(withRegion.selectedLayerId, region.id);
            assert.equal(region.name, 'Moveable selected object');
            assert.equal(region.type, 'shape');
            assert.equal(region.x, 90);
            assert.equal(region.y, 101);
            assert.equal(region.width, 180);
            assert.equal(region.height, 211);
            assert.equal(region.mask.feather, 16);

            const moved = updateLayerInProject(withRegion, region.id, { x: 321, y: 222, width: 240 });
            assert.equal(moved.layers.find(layer => layer.id === region.id).x, 321);
            assert.equal(moved.layers.find(layer => layer.id === region.id).width, 240);

            const deleted = removeLayerFromProject(moved, region.id);
            assert.equal(deleted.layers.some(layer => layer.id === region.id), false);
            assert.equal(Boolean(deleted.selectedLayerId), true);
            assert.equal(removeLayerFromProject({ ...DEFAULT_IMAGE_PROJECT, layers: [DEFAULT_IMAGE_PROJECT.layers[0]], selectedLayerId: DEFAULT_IMAGE_PROJECT.layers[0].id }, DEFAULT_IMAGE_PROJECT.layers[0].id).layers.length, 1);
            console.log('ok');
            """
        )

    def test_provider_result_history_contains_receipt_and_artifact_fields(self) -> None:
        self.assert_node_ok(
            """
            import assert from 'node:assert/strict';
            import { DEFAULT_IMAGE_PROJECT } from './web/src/fluxio/imagePlaygroundState.js';
            import { applyProviderResult, buildIssueThreadRef } from './web/src/fluxio/imageProviderAdapters.js';

            const project = {
              ...DEFAULT_IMAGE_PROJECT,
              annotationReadiness: {
                ...DEFAULT_IMAGE_PROJECT.annotationReadiness,
                pins: [{ id: 'pin-1', x: 120, y: 180, comment: 'tighten spacing' }],
                rectangles: [{ id: 'rect-1', x: 80, y: 140, width: 220, height: 120, comment: 'contrast issue' }],
              },
            };
            const next = applyProviderResult(project, {
              kind: 'provider',
              provider: 'Unit Provider',
              message: 'ok',
              layer: {
                id: 'layer-out',
                name: 'output',
                src: 'data:image/png;base64,abc',
                x: 0, y: 0, width: 64, height: 64,
              },
              meta: {
                requestId: 'imgreq-test',
                providerStatus: 'available',
                outputArtifactPath: '/tmp/mock.png',
                requestTimeline: { queuedAt: '2026-01-01T00:00:00.000Z', completedAt: '2026-01-01T00:00:01.000Z' },
                layerHandoff: { stage: 'layer_ready', layerId: 'layer-out' },
                receipt: { promptHash: 'abcd1234' },
              },
            }, 'generate');

            const item = next.history[0];
            assert.equal(item.status, 'generated');
            assert.equal(item.requestId, 'imgreq-test');
            assert.equal(item.providerStatus, 'available');
            assert.equal(item.outputArtifactPath, '/tmp/mock.png');
            assert.equal(item.receipt.promptHash, 'abcd1234');
            assert.equal(item.requestTimeline.queuedAt, '2026-01-01T00:00:00.000Z');
            assert.equal(item.layerHandoff.stage, 'layer_ready');
            assert.equal(item.layerHandoff.layerId, 'layer-out');
            assert.equal(item.annotationSnapshot.pins.length, 1);
            assert.equal(item.annotationSnapshot.rectangles.length, 1);
            assert.equal(item.annotationSnapshot.pins[0].threadRef, buildIssueThreadRef('abcd1234', 'imgreq-test'));
            assert.equal(item.issueThread.id, buildIssueThreadRef('abcd1234', 'imgreq-test'));
            assert.equal(item.issueThread.receiptHash, 'abcd1234');
            console.log('ok');
            """
        )

    def test_focused_history_annotation_editing_and_ops_thread_sync(self) -> None:
        self.assert_node_ok(
            """
            import assert from 'node:assert/strict';
            import { DEFAULT_IMAGE_PROJECT, setFocusedHistoryItem, updateFocusedHistoryAnnotations, createOpsThreadForFocusedHistory } from './web/src/fluxio/imagePlaygroundState.js';

            const historyId = 'hist-annotated';
            const project = {
              ...DEFAULT_IMAGE_PROJECT,
              history: [{
                id: historyId,
                title: 'Generated image',
                requestId: 'imgreq-42',
                receipt: { promptHash: 'feedbabe' },
                annotationSnapshot: { pins: [], rectangles: [], layers: [], comments: [] },
              }, ...DEFAULT_IMAGE_PROJECT.history],
            };

            const focused = setFocusedHistoryItem(project, historyId);
            assert.equal(focused.focusedHistoryId, historyId);

            const edited = updateFocusedHistoryAnnotations(focused, {
              pins: [{ id: 'pin-canvas-1', x: 120, y: 188, comment: 'move queue chip up' }],
              rectangles: [{ id: 'rect-canvas-1', x: 200, y: 240, width: 280, height: 160, comment: 'timeline overlap' }],
              comments: [{ id: 'comment-1', text: 'bound to focused history item' }],
            });

            const editedHistory = edited.history.find(item => item.id === historyId);
            assert.equal(edited.annotationReadiness.pins.length, 1);
            assert.equal(editedHistory.annotationSnapshot.pins[0].id, 'pin-canvas-1');
            assert.equal(editedHistory.annotationSnapshot.rectangles[0].id, 'rect-canvas-1');

            const withThread = createOpsThreadForFocusedHistory(edited, { title: 'Queue chip overlap on mobile' });
            const threadedHistory = withThread.history.find(item => item.id === historyId);
            assert.equal(withThread.opsThreads.length >= 1, true);
            assert.equal(withThread.opsThreads[0].id, 'feedbabe:imgreq-42');
            assert.equal(withThread.opsThreads[0].title, 'Queue chip overlap on mobile');
            assert.equal(threadedHistory.issueThread.id, 'feedbabe:imgreq-42');
            assert.equal(withThread.annotationReadiness.activeThreadRef, 'feedbabe:imgreq-42');
            console.log('ok');
            """
        )

    def test_request_operation_attaches_request_metadata_even_on_fallback(self) -> None:
        self.assert_node_ok(
            """
            import assert from 'node:assert/strict';
            import { DEFAULT_IMAGE_PROJECT } from './web/src/fluxio/imagePlaygroundState.js';
            import { requestProviderOperation, QUEUE_TIMELINE_STAGES } from './web/src/fluxio/imageProviderAdapters.js';

            const project = {
              ...DEFAULT_IMAGE_PROJECT,
              provider: { ...DEFAULT_IMAGE_PROJECT.provider, id: 'local-composition-draft' },
            };

            const result = await requestProviderOperation(project, 'generate');
            assert.equal(result.kind, 'local-draft');
            assert.equal(typeof result.meta.requestId, 'string');
            assert.equal(result.meta.requestId.startsWith('imgreq-'), true);
            assert.equal(result.meta.providerStatus, 'fallback');
            assert.equal(typeof result.meta.requestTimeline.queuedAt, 'string');
            assert.equal(typeof result.meta.requestTimeline.completedAt, 'string');
            assert.equal(result.meta.layerHandoff.stage, 'layer_ready');
            assert.deepEqual(result.meta.queueTimeline.map(item => item.stage), QUEUE_TIMELINE_STAGES);
            assert.equal(result.meta.queueTimeline.every(item => typeof item.at === 'string'), true);
            assert.equal(result.meta.receipt.failureReason, 'OpenAI image route unavailable: set OPENAI_API_KEY or FLUXIO_GPT_IMAGE2_COMMAND');
            assert.equal(typeof result.meta.receipt.promptEvidence, 'string');
            console.log('ok');
            """
        )

    def test_keyboard_traversal_announcement_includes_both_scoped_counts_for_group_jump(self) -> None:
        self.assert_node_ok(
            """
            import assert from 'node:assert/strict';
            import { buildKeyboardTraversalAnnouncement } from './web/src/fluxio/imagePlaygroundState.js';

            const jump = buildKeyboardTraversalAnnouncement({
              fromScope: 'queue',
              fromIndex: 2,
              fromCount: 7,
              toScope: 'history',
              toIndex: 2,
              toCount: 5,
              reason: 'group-jump',
            });
            assert.equal(jump, 'Queue 2/7 -> History 2/5');

            const focus = buildKeyboardTraversalAnnouncement({
              toScope: 'history',
              toIndex: 3,
              toCount: 12,
              reason: 'focus',
            });
            assert.equal(focus, 'History 3/12 focused');
            console.log('ok');
            """
        )

    def test_keyboard_jump_trail_caps_entries_and_formats_cross_scope_rows(self) -> None:
        self.assert_node_ok(
            """
            import assert from 'node:assert/strict';
            import { appendKeyboardJumpTrail, formatKeyboardJumpTrailEntry, formatKeyboardJumpTrailTooltip } from './web/src/fluxio/imagePlaygroundState.js';

            let trail = [];
            trail = appendKeyboardJumpTrail(trail, {
              fromScope: 'queue', fromIndex: 1, fromCount: 4,
              toScope: 'history', toIndex: 1, toCount: 2,
              reason: 'group-jump',
            }, { at: '2026-05-11T01:00:00.000Z', maxEntries: 3 });
            trail = appendKeyboardJumpTrail(trail, {
              fromScope: 'history', fromIndex: 1, fromCount: 2,
              toScope: 'queue', toIndex: 2, toCount: 4,
              reason: 'group-jump',
            }, { at: '2026-05-11T01:00:01.000Z', maxEntries: 3 });
            trail = appendKeyboardJumpTrail(trail, {
              fromScope: 'queue', fromIndex: 2, fromCount: 4,
              toScope: 'history', toIndex: 2, toCount: 2,
              reason: 'group-jump',
            }, { at: '2026-05-11T01:00:02.000Z', maxEntries: 3 });
            trail = appendKeyboardJumpTrail(trail, {
              fromScope: 'history', fromIndex: 2, fromCount: 2,
              toScope: 'queue', toIndex: 3, toCount: 4,
              reason: 'group-jump',
            }, { at: '2026-05-11T01:00:03.000Z', maxEntries: 3 });

            assert.equal(trail.length, 3);
            assert.equal(trail[0].announcement, 'History 1/2 -> Queue 2/4');
            assert.equal(trail[2].announcement, 'History 2/2 -> Queue 3/4');
            assert.equal(trail[2].reason, 'group-jump');

            const formatted = formatKeyboardJumpTrailEntry(trail[2]);
            assert.equal(formatted.includes('History 2/2 -> Queue 3/4'), true);
            assert.equal(/\d{2}:\d{2}:\d{2}/.test(formatted), true);

            const tooltip = formatKeyboardJumpTrailTooltip(trail[2]);
            assert.equal(tooltip.includes('Scope jump'), true);
            assert.equal(tooltip.includes('History 2/2 -> Queue 3/4'), true);
            assert.equal(/\d{2}:\d{2}:\d{2}/.test(tooltip), true);
            console.log('ok');
            """
        )

    def test_codex_generated_artifact_manifest_and_default_design_reference_are_registered(self) -> None:
        manifest_path = ROOT / ".agent_control/design_references/codex_image_artifacts/codex_image_playground_live_review_reference_20260511T071327Z.manifest.json"
        artifact_path = ROOT / ".agent_control/design_references/codex_image_artifacts/codex_image_playground_live_review_reference_20260511T071327Z.png"
        self.assertTrue(manifest_path.exists(), f"Missing manifest: {manifest_path}")
        self.assertTrue(artifact_path.exists(), f"Missing artifact: {artifact_path}")
        self.assertGreater(artifact_path.stat().st_size, 0)

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for required_key in (
            "artifact_id",
            "created_at_utc",
            "source",
            "local_workspace_path",
            "nas_workspace_path",
            "prompt_summary",
            "intended_consumers",
            "gate",
            "notes",
        ):
            self.assertIn(required_key, manifest)

        self.assertEqual(manifest["source"], "codex_builtin_image_gen")
        self.assertEqual(manifest["artifact_id"], "codex_image_playground_live_review_reference_20260511T071327Z")

        state_source = (ROOT / "web/src/fluxio/imagePlaygroundState.js").read_text(encoding="utf-8")
        self.assertIn("design-ref-codex-20260511T071327Z", state_source)
        self.assertIn("/volume1/Saclay/projects/vibe-coding-platform/.agent_control/design_references/codex_image_artifacts/codex_image_playground_live_review_reference_20260511T071327Z.png", state_source)
        self.assertIn("/volume1/Saclay/projects/vibe-coding-platform/.agent_control/design_references/codex_image_artifacts/codex_image_playground_live_review_reference_20260511T071327Z.manifest.json", state_source)
        self.assertIn("artifactSha256", state_source)
        self.assertIn("manifestSha256", state_source)

    def test_prompt_preset_system_and_generation_backend_route_are_wired(self) -> None:
        reference_source = (ROOT / "web/src/fluxio/FluxioReferenceShell.jsx").read_text(encoding="utf-8")
        backend_source = (ROOT / "src/grant_agent/web_backend.py").read_text(encoding="utf-8")
        state_source = (ROOT / "web/src/fluxio/imagePlaygroundState.js").read_text(encoding="utf-8")

        self.assertIn("IMAGE_PROMPT_PRESETS", state_source)
        self.assertIn("saas-workbench", state_source)
        self.assertIn("no generic AI-purple glow", state_source)
        self.assertIn("FluxioImagesSurface", reference_source)
        self.assertIn("image_playground_operation_command", reference_source)
        self.assertIn("image_playground_readiness_command", backend_source)

    def test_runtime_defaults_and_image_route_readiness_backend_are_wired(self) -> None:
        shell_source = (ROOT / "web/src/fluxio/FluxioShell.jsx").read_text(encoding="utf-8")
        backend_source = (ROOT / "src/grant_agent/web_backend.py").read_text(encoding="utf-8")

        self.assertIn('defaultRuntime: "openclaw"', shell_source)
        self.assertIn('runtime: "openclaw"', shell_source)
        self.assertIn('<option value="hermes">Hermes</option>', shell_source)
        self.assertIn('missionForm.runtime || "openclaw"', shell_source)
        self.assertIn('image_playground_readiness_command', backend_source)
        self.assertIn('def _image_playground_readiness', backend_source)
        self.assertIn('"hasOpenAiApiKey"', backend_source)
        self.assertIn('"hasFluxioGptImageCommand"', backend_source)
        self.assertIn('"providerRouteReady"', backend_source)
        self.assertIn('"gpt-image-1"', backend_source)

if __name__ == "__main__":
    unittest.main()
