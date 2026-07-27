import assert from "node:assert/strict";
import test from "node:test";

import {
  DEFAULT_NEYVIA_SHELL_PREFERENCES,
  normalizeNeyviaShellPreferences,
} from "../web/src/fluxio/neyviaShellPreferences.js";
import { neyviaMotionCssVariables } from "../web/src/fluxio/neyviaMotion.js";

test("effect and transparency preferences normalize without disturbing other choices", () => {
  const normalized = normalizeNeyviaShellPreferences({
    effectIntensity: "vivid",
    transparencyLevel: "glass",
    showLabels: false,
  });
  const invalid = normalizeNeyviaShellPreferences({
    effectIntensity: "explosive",
    transparencyLevel: "invisible",
    showLabels: false,
  });

  assert.equal(normalized.effectIntensity, "vivid");
  assert.equal(normalized.transparencyLevel, "glass");
  assert.equal(normalized.showLabels, false);
  assert.equal(
    invalid.effectIntensity,
    DEFAULT_NEYVIA_SHELL_PREFERENCES.effectIntensity,
  );
  assert.equal(
    invalid.transparencyLevel,
    DEFAULT_NEYVIA_SHELL_PREFERENCES.transparencyLevel,
  );
  assert.equal(invalid.showLabels, false);
});

test("reduced motion overrides effect intensity while transparency remains scoped", () => {
  const vivid = neyviaMotionCssVariables({
    effectIntensity: "vivid",
    transparencyLevel: "glass",
  });
  const reduced = neyviaMotionCssVariables({
    effectIntensity: "vivid",
    transparencyLevel: "glass",
    reduceMotion: true,
  });

  assert.equal(vivid["--neyvia-motion-med"], "260ms");
  assert.equal(vivid["--neyvia-effect-lift"], "12px");
  assert.equal(vivid["--neyvia-surface-opacity"], "92%");
  assert.equal(reduced["--neyvia-motion-med"], "0ms");
  assert.equal(reduced["--neyvia-effect-lift"], "0px");
  assert.equal(reduced["--neyvia-surface-opacity"], "92%");
});
