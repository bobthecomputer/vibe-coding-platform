import assert from "node:assert/strict";
import test from "node:test";

import {
  buildCommunicationAccountPayload,
  canInsertPresentationPrompt,
  communicationStateTone,
  normalizeCommunicationFabric,
  permissionApprovalLabel,
} from "../web/src/fluxio/neyviaEcosystemFabricModel.js";

test("communication readiness stays truthful and keeps organization blockers visible", () => {
  const fabric = normalizeCommunicationFabric({
    schema: "neyvia.communication-fabric.v1",
    accounts: [{ accountId: "work", state: "blocked-by-organization" }],
  });
  assert.equal(fabric.accounts.length, 1);
  assert.equal(communicationStateTone(fabric.accounts[0].state), "blocked");
  assert.equal(communicationStateTone("connected"), "good");
});

test("account payload uses supported local routes without accepting embedded credentials", () => {
  const payload = buildCommunicationAccountPayload({
    label: "Personal archive",
    route: "file-import",
    state: "limited",
    permissions: ["draft", "read", "read"],
    password: "must-not-cross-ui-contract",
  });
  assert.deepEqual(payload.permissions, ["draft", "read"]);
  assert.deepEqual(payload.configuration, {});
  assert.equal("password" in payload, false);
  assert.equal(permissionApprovalLabel("send"), "Confirm each action");
  assert.equal(permissionApprovalLabel("read"), "Approve for this account");
});

test("ChatGPT handoff becomes insertable only with explicit safe bridge claims", () => {
  const base = {
    compiled: "Reviewed prompt",
    requiresExplicitInsert: true,
    automatedLogin: false,
    transcriptHarvesting: false,
  };
  assert.equal(canInsertPresentationPrompt(base), true);
  assert.equal(canInsertPresentationPrompt({ ...base, automatedLogin: true }), false);
  assert.equal(canInsertPresentationPrompt({ ...base, compiled: "" }), false);
});
