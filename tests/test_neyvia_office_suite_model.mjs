/**
 * Focused node:test coverage for Office Suite operator model outcomes:
 * unavailable, invalid, verified, backend-error.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {
  buildOfficeSuiteExecutePayload,
  classifyOfficeSuiteOutcome,
  normalizeOfficeExecuteResult,
  normalizeOfficePermissionSummary,
  normalizeOfficeToolDescribe,
  officeOutputFormatChoices,
  partitionOfficeFormFields,
} from "../web/src/fluxio/neyviaOfficeSuiteModel.js";

test("unavailable: describe without agentReady stays unavailable", () => {
  const described = normalizeOfficeToolDescribe({
    toolId: "tool.libreoffice",
    name: "LibreOffice",
    state: "installed",
    agentReady: false,
    health: { status: "pending" },
    operations: [],
  });
  assert.equal(described.outcome, "unavailable");
  assert.equal(described.agentReady, false);
  assert.equal(classifyOfficeSuiteOutcome({ status: "tool_not_ready", ok: false }), "unavailable");
  assert.equal(classifyOfficeSuiteOutcome({ status: "adapter_required", ok: false }), "unavailable");
});

test("availability and completion never imply verified without verifier evidence", () => {
  const described = normalizeOfficeToolDescribe({
    toolId: "tool.libreoffice",
    agentReady: true,
    operations: [],
  });
  assert.equal(described.outcome, "available");

  const version = normalizeOfficeExecuteResult({
    ok: true,
    status: "completed",
    toolId: "tool.libreoffice",
    operationId: "office.version",
    result: { engine: "LibreOffice" },
  });
  assert.equal(version.outcome, "completed");

  const verified = normalizeOfficeExecuteResult({
    ok: true,
    status: "completed",
    result: { verification: { status: "verified" } },
  });
  assert.equal(verified.outcome, "verified");
});

test("invalid: execute invalid_arguments maps to invalid", () => {
  const result = normalizeOfficeExecuteResult({
    ok: false,
    status: "invalid_arguments",
    toolId: "tool.pandoc",
    operationId: "document.convert",
    inputValidation: { valid: false, errors: ["outputFormat is required"] },
  });
  assert.equal(result.outcome, "invalid");
  assert.equal(result.status, "invalid_arguments");
  assert.equal(result.ok, false);
  assert.deepEqual(result.inputValidation?.errors, ["outputFormat is required"]);
});

test("verified: completed convert surfaces artifact verification lineage only from backend", () => {
  const result = normalizeOfficeExecuteResult(
    {
      ok: true,
      status: "completed",
      toolId: "tool.libreoffice",
      operationId: "office.render-pdf",
      permissionSummary: {
        modeledPermissions: [
          {
            schema: "neyvia.permission_decision.v1",
            permission: "artifact.read",
            status: "allowed",
            reason: "Read-only context is allowed.",
            requiresApproval: false,
          },
        ],
        allowed: ["artifact.read", "artifact.write", "process.execute"],
        approvalRequired: [],
        denied: [],
        canStart: true,
        canRunWithoutApproval: true,
      },
      result: {
        outputPath: "C:/ws/out.pdf",
        sha256: "abc123",
        bytes: 4096,
        verification: { status: "passed", mode: "pdfinfo-page-count", pageCount: 2 },
      },
      artifactReceipt: {
        artifacts: [{ artifactId: "a1", path: "C:/ws/out.pdf", kind: "file", sha256: "abc123" }],
        relations: [{ relation: "rendered_from", from: "src", to: "a1" }],
      },
    },
    { inputs: { path: "source.docx" } },
  );
  assert.equal(result.outcome, "verified");
  assert.equal(result.artifact.outputPath, "C:/ws/out.pdf");
  assert.equal(result.artifact.sha256, "abc123");
  assert.equal(result.artifact.bytes, 4096);
  assert.equal(result.verification.status, "passed");
  assert.equal(result.lineage[0].relation, "rendered_from");
  assert.equal(result.inputs.path, "source.docx");
  assert.deepEqual(result.permissionSummary.allowed, [
    "artifact.read",
    "artifact.write",
    "process.execute",
  ]);
  assert.equal(result.permissionSummary.canStart, true);
  assert.equal(result.permissionSummary.canRunWithoutApproval, true);
  assert.equal(
    result.permissionSummary.modeledPermissions[0].status,
    "allowed",
  );
});

test("permission decisions preserve backend evidence and distinguish denial", () => {
  const summary = normalizeOfficePermissionSummary({
    modeledPermissions: [
      {
        schema: "neyvia.permission_decision.v1",
        permission: "process.execute",
        status: "denied",
        reason: "Review-only mode forbids execution.",
        requiresApproval: false,
      },
    ],
    allowed: ["artifact.read"],
    approvalRequired: [],
    denied: ["process.execute"],
    canStart: false,
    canRunWithoutApproval: false,
  });
  assert.deepEqual(summary.allowed, ["artifact.read"]);
  assert.deepEqual(summary.denied, ["process.execute"]);
  assert.equal(summary.canStart, false);
  assert.equal(summary.canRunWithoutApproval, false);
  assert.equal(
    summary.modeledPermissions[0].reason,
    "Review-only mode forbids execution.",
  );
  assert.equal(
    classifyOfficeSuiteOutcome({ ok: false, status: "permission_denied" }),
    "denied",
  );
  assert.equal(
    classifyOfficeSuiteOutcome({ ok: false, status: "approval_required" }),
    "approval",
  );
});

test("common form fields stay primary; advanced schema fields stay secondary", () => {
  const convert = {
    operationId: "document.convert",
    inputSchema: {
      type: "object",
      required: ["path", "outputFormat"],
      properties: {
        operation: { const: "convert" },
        path: { type: "string" },
        outputFormat: { type: "string" },
        outputPath: { type: "string" },
        inputFormat: { type: "string" },
        bibliographyPaths: { type: "array" },
        metadata: { type: "object" },
        timeoutSeconds: { type: "integer" },
      },
    },
  };
  const partitioned = partitionOfficeFormFields(convert);
  assert.deepEqual([...partitioned.common], [
    "path",
    "outputFormat",
    "outputPath",
    "inputFormat",
  ]);
  assert.ok(partitioned.advanced.includes("bibliographyPaths"));
  assert.ok(partitioned.advanced.includes("metadata"));
  assert.deepEqual(officeOutputFormatChoices(convert).slice(0, 3), [
    "docx",
    "odt",
    "html",
  ]);

  const render = {
    operationId: "office.render-pdf",
    inputSchema: {
      properties: {
        path: { type: "string" },
        outputPath: { type: "string" },
        timeoutSeconds: { type: "integer" },
      },
    },
  };
  const renderFields = partitionOfficeFormFields(render);
  assert.deepEqual([...renderFields.common], ["path", "outputPath"]);
  assert.deepEqual([...renderFields.advanced], ["timeoutSeconds"]);
});

test("backend-error: transport failure and failed verification stay honest", () => {
  const transport = normalizeOfficeExecuteResult(null, {
    connectionError: new Error("execute_tool_suite_command failed (HTTP 500)"),
  });
  assert.equal(transport.outcome, "backend-error");
  assert.match(transport.summary, /HTTP 500/);

  const failedVerify = normalizeOfficeExecuteResult({
    ok: true,
    status: "completed",
    result: {
      verification: { status: "failed", mode: "pandoc-readback" },
    },
  });
  assert.equal(failedVerify.outcome, "backend-error");

  const payload = buildOfficeSuiteExecutePayload({
    toolId: "tool.pandoc",
    operationId: "document.convert",
    arguments: { path: "a.md", outputFormat: "docx" },
  });
  assert.equal(payload.permissionMode, "workspace_safe");
  assert.equal(payload.toolId, "tool.pandoc");
  assert.deepEqual(payload.arguments, { path: "a.md", outputFormat: "docx" });
});
