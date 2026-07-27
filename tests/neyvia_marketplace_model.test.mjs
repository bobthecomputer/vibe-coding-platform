import assert from "node:assert/strict";
import test from "node:test";

import {
  MARKETPLACE_BACKEND_COMMANDS,
  MARKETPLACE_UNAVAILABLE,
  loadMarketplaceView,
  normalizeMarketplaceSnapshots,
  runMarketplaceLifecycleAction,
} from "../web/src/fluxio/neyviaMarketplaceModel.js";

const catalog = {
  schema: "neyvia.installed-module-catalog/v1",
  modules: [
    {
      moduleId: "community.reader",
      name: "Reader",
      summary: "Reads selected files.",
      version: "1.2.3",
      previousVersion: "1.2.2",
      state: "active",
      publisher: {
        id: "community.example",
        name: "Example Publisher",
        identity: "https://example.test/release.yml@refs/heads/main",
      },
      permissions: [{ permission: "artifact.read", required: true }],
      capabilityCount: 1,
      integrityError: "",
      securityErrors: [],
      publisherTrust: {
        trusted: true,
        state: "trusted",
        detail: "Publisher identity is bound in the local trust store.",
      },
      signatureReceipt: {
        state: "verified",
        detail: "Install receipt records a passed Cosign bundle verification gate.",
      },
      staging: {
        state: "none",
        detail: "No staged OCI activation pointer is present for this version.",
      },
      actions: {
        activate: false,
        disable: true,
        rollback: true,
      },
    },
    {
      moduleId: "community.blocked",
      name: "Blocked module",
      version: "2.0.0",
      state: "security-blocked",
      publisher: { id: "community.blocked", identity: "key:revoked" },
      securityErrors: ["publisher trust was revoked"],
      publisherTrust: {
        trusted: false,
        state: "untrusted",
        detail: "Publisher identity is not bound in the local trust store.",
      },
      signatureReceipt: { state: "missing", detail: "No install receipt signature gate." },
      staging: { state: "none", detail: "No staged OCI activation pointer." },
      actions: { activate: false, disable: false, rollback: false },
    },
  ],
};

const toolchain = {
  schema: "neyvia.marketplace-toolchain-snapshot/v1",
  activationGateReady: false,
  tools: {
    cosign: { healthy: true, path: "C:/tools/cosign.exe" },
    syft: { healthy: true },
    grype: { healthy: false, reason: "hash mismatch" },
    defender: { healthy: true },
    wasmtime: { healthy: true },
  },
};

test("reviewed catalog and toolchain schemas normalize with truthful evidence", () => {
  const view = normalizeMarketplaceSnapshots(catalog, toolchain);

  assert.equal(view.moduleCount, 2);
  assert.equal(view.activeCount, 1);
  assert.equal(view.blockedCount, 1);
  assert.equal(view.activationGateReady, false);
  assert.equal(view.modules[0].trust.state, "Trusted");
  assert.equal(view.modules[0].signature.state, "Verified");
  assert.equal(view.modules[0].signature.toolReady, true);
  assert.equal(view.modules[0].staging.state, "None");
  assert.equal(view.modules[0].actions.disable, true);
  assert.equal(view.modules[0].actions.rollback, true);
  assert.equal(view.modules[0].activation.allowed, false);
  assert.deepEqual(view.modules[1].blockedReasons, ["publisher trust was revoked"]);
});

test("unexpected schemas fail closed instead of presenting candidate data", () => {
  const view = normalizeMarketplaceSnapshots(
    { schema: "candidate.catalog/v9", modules: catalog.modules },
    { schema: "candidate.toolchain/v9", tools: toolchain.tools },
  );

  assert.equal(view.moduleCount, 0);
  assert.equal(view.tools.length, 0);
  assert.equal(view.activationGateReady, false);
  assert.equal(view.errors.length, 2);
});

test("loader calls catalog and toolchain commands and keeps partial evidence", async () => {
  const calls = [];
  const view = await loadMarketplaceView(async command => {
    calls.push(command);
    if (command === MARKETPLACE_BACKEND_COMMANDS.catalog) return catalog;
    throw new Error("toolchain offline");
  });

  assert.deepEqual(calls.sort(), [
    MARKETPLACE_BACKEND_COMMANDS.catalog,
    MARKETPLACE_BACKEND_COMMANDS.toolchain,
  ].sort());
  assert.equal(view.moduleCount, 2);
  assert.equal(view.activationGateReady, false);
  assert.match(view.errors.join(" "), /toolchain offline/);
  assert.equal(view.modules[0].signature.toolReady, false);
});

test("lifecycle actions call reviewed mutate commands", async () => {
  const calls = [];
  const item = normalizeMarketplaceSnapshots(catalog, toolchain).modules[0];
  await runMarketplaceLifecycleAction(
    async (command, payload) => {
      calls.push({ command, payload });
      return { passed: true, activated: true };
    },
    "disable",
    item,
  );
  await runMarketplaceLifecycleAction(
    async (command, payload) => {
      calls.push({ command, payload });
      return { passed: true, activated: true };
    },
    "rollback",
    item,
  );
  assert.equal(calls[0].command, MARKETPLACE_BACKEND_COMMANDS.disable);
  assert.equal(calls[1].command, MARKETPLACE_BACKEND_COMMANDS.rollback);
  assert.equal(calls[1].payload.targetVersion, "1.2.2");
  assert.equal(MARKETPLACE_UNAVAILABLE, "Not reported");
});
