import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Ban,
  CheckCircle2,
  CircleAlert,
  CircleDashed,
  FileCode2,
  Play,
  RefreshCw,
  RotateCcw,
  Save,
  ShieldCheck,
  Square,
  TerminalSquare,
} from "lucide-react";

import "./harnesses.css";
import { NeyviaProviderAuthQueue } from "./NeyviaProviderAuthQueue.jsx";

const ACTIVE_STATUSES = new Set(["queued", "running", "cancelling"]);
const TERMINAL_STATUSES = new Set(["completed", "failed", "cancelled", "interrupted"]);

function list(value) {
  return Array.isArray(value) ? value : [];
}

function errorMessage(error) {
  return error instanceof Error ? error.message : String(error || "Unknown backend error");
}

function timeLabel(value) {
  if (!value) return "not started";
  const parsed = new Date(value);
  return Number.isNaN(parsed.valueOf()) ? String(value) : parsed.toLocaleString();
}

function jobOutput(job) {
  if (!job) return "Select a run to see its durable receipt.";
  if (job.error) return job.error;
  const result = job.result;
  if (!result) {
    return ACTIVE_STATUSES.has(job.status)
      ? "The worker is active. This view will reconnect to its saved record automatically."
      : "No result was recorded.";
  }
  if (typeof result.reply === "string" && result.reply.trim()) return result.reply.trim();
  if (typeof result.summary === "string" && result.summary.trim()) return result.summary.trim();
  return JSON.stringify(result, null, 2);
}

function statusIcon(status) {
  if (status === "completed") return CheckCircle2;
  if (status === "failed" || status === "interrupted") return CircleAlert;
  if (status === "cancelled") return Ban;
  return CircleDashed;
}

function emptyProfile(harnessId = "") {
  return {
    id: `${harnessId || "harness"}-default`,
    harnessId,
    label: "Default route",
    model: "",
    smallModel: "",
    baseUrl: "",
    credentialEnv: "",
    credentialKind: "api-key",
    compatibilityMode: "native",
  };
}

export function HarnessesSurface({ callBackend, workspaceRoot }) {
  const [catalog, setCatalog] = useState(null);
  const [catalogError, setCatalogError] = useState("");
  const [jobs, setJobs] = useState([]);
  const [selectedHarnessId, setSelectedHarnessId] = useState(() => {
    try {
      return window.localStorage?.getItem("neyvia.harnesses.selected")
        || window.localStorage?.getItem("fluxio.harnesses.selected")
        || "fluxio-hybrid";
    } catch {
      return "fluxio-hybrid";
    }
  });
  const [selectedJobId, setSelectedJobId] = useState("");
  const [mode, setMode] = useState("direct");
  const [prompt, setPrompt] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [inspection, setInspection] = useState(null);
  const [inspectionBusy, setInspectionBusy] = useState(false);
  const [contextTab, setContextTab] = useState("capabilities");
  const [instructionPath, setInstructionPath] = useState("AGENTS.md");
  const [instructionContent, setInstructionContent] = useState("");
  const [instructionStatus, setInstructionStatus] = useState("");
  const [profileDraft, setProfileDraft] = useState(() => emptyProfile("fluxio-hybrid"));

  const workspacePath = workspaceRoot || catalog?.workspace || "";
  const harnesses = list(catalog?.harnesses);
  const selectedHarness = harnesses.find(item => item.harnessId === selectedHarnessId) || harnesses[0];
  const selectedJob = jobs.find(item => item.id === selectedJobId) || jobs[0] || null;
  const profiles = list(catalog?.profiles).filter(item => item.harnessId === selectedHarness?.harnessId);
  const instructions = list(catalog?.context?.instructions);

  const refreshCatalog = useCallback(async () => {
    if (typeof callBackend !== "function") return;
    try {
      const value = await callBackend("get_harness_catalog_command", { workspacePath });
      setCatalog(value || null);
      setCatalogError("");
    } catch (error) {
      setCatalogError(errorMessage(error));
    }
  }, [callBackend, workspacePath]);

  const refreshJobs = useCallback(async () => {
    if (typeof callBackend !== "function") return;
    try {
      const value = await callBackend("list_harness_jobs_command", { limit: 50 });
      const rows = list(value?.jobs);
      setJobs(rows);
      setSelectedJobId(current => current || rows[0]?.id || "");
    } catch (error) {
      setNotice(`Could not refresh the durable queue: ${errorMessage(error)}`);
    }
  }, [callBackend]);

  useEffect(() => {
    void refreshCatalog();
    void refreshJobs();
  }, [refreshCatalog, refreshJobs]);

  useEffect(() => {
    const timer = window.setInterval(() => void refreshJobs(), 1800);
    return () => window.clearInterval(timer);
  }, [refreshJobs]);

  useEffect(() => {
    if (!selectedHarness) return;
    try {
      window.localStorage?.setItem("neyvia.harnesses.selected", selectedHarness.harnessId);
    } catch {
      // Storage can be unavailable in hardened browser contexts.
    }
    const saved = list(catalog?.profiles).find(item => item.harnessId === selectedHarness.harnessId);
    setProfileDraft(saved ? { ...emptyProfile(selectedHarness.harnessId), ...saved } : emptyProfile(selectedHarness.harnessId));
    setInspection(null);
  }, [catalog?.profiles, selectedHarness]);

  const queueCounts = useMemo(() => ({
    active: jobs.filter(item => ACTIVE_STATUSES.has(item.status)).length,
    failed: jobs.filter(item => item.status === "failed" || item.status === "interrupted").length,
  }), [jobs]);

  async function launch() {
    const message = prompt.trim();
    if (!message || !selectedHarness || busy) return;
    setBusy(true);
    setNotice("");
    try {
      const catalogModel = String(selectedHarness.defaultModel || "").trim();
      const requestedModel = String(profileDraft.model || "").trim()
        || (["provider-selected", "route-selected", "auto"].includes(catalogModel) ? "" : catalogModel);
      const job = await callBackend("start_harness_job_command", {
        mode,
        harnessId: selectedHarness.harnessId,
        harnessLabel: selectedHarness.label,
        runtime: selectedHarness.executionAdapter,
        runtimeId: selectedHarness.executionAdapter,
        defaultRuntime: selectedHarness.executionAdapter,
        harnessProfileId: profileDraft.id || "",
        model: requestedModel,
        route: {
          provider: selectedHarness.executionAdapter,
          model: requestedModel,
          role: "executor",
        },
        workspacePath,
        message,
        objective: message,
      });
      setPrompt("");
      setSelectedJobId(job.id);
      setJobs(current => [job, ...current.filter(item => item.id !== job.id)]);
      setNotice(`Run ${job.id.slice(-8)} is saved in the durable queue.`);
    } catch (error) {
      setNotice(`Launch failed: ${errorMessage(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function cancelSelected() {
    if (!selectedJob || !ACTIVE_STATUSES.has(selectedJob.status) || busy) return;
    setBusy(true);
    try {
      const job = await callBackend("cancel_harness_job_command", { jobId: selectedJob.id });
      setJobs(current => current.map(item => item.id === job.id ? job : item));
      setNotice(`Run ${job.id.slice(-8)} is ${job.status}.`);
    } catch (error) {
      setNotice(`Cancellation failed safely: ${errorMessage(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function retrySelected() {
    if (!selectedJob || !TERMINAL_STATUSES.has(selectedJob.status)) return;
    setPrompt(selectedJob.prompt || selectedJob.request?.message || "");
    setMode(selectedJob.mode === "orchestration" ? "orchestration" : "direct");
    const matching = harnesses.find(item => item.harnessId === selectedJob.harnessId);
    if (matching) setSelectedHarnessId(matching.harnessId);
    setNotice("The saved request is restored. Review it, then launch a new durable run.");
  }

  async function inspectRuntime() {
    if (!selectedHarness || !["claude-code", "grok-build"].includes(selectedHarness.harnessId)) return;
    setInspectionBusy(true);
    try {
      const value = await callBackend("get_harness_runtime_inspection_command", {
        workspacePath,
        harnessId: selectedHarness.harnessId,
      });
      setInspection(value);
      setNotice("");
    } catch (error) {
      setNotice(`Inspection failed: ${errorMessage(error)}`);
    } finally {
      setInspectionBusy(false);
    }
  }

  async function loadInstruction(path) {
    setInstructionStatus("Loading…");
    try {
      const value = await callBackend("get_harness_instruction_command", { workspacePath, path });
      setInstructionPath(value.relativePath || path);
      setInstructionContent(value.content || "");
      setInstructionStatus(value.exists ? "Loaded from the workspace." : "New supported instruction file.");
    } catch (error) {
      setInstructionStatus(errorMessage(error));
    }
  }

  async function saveInstruction() {
    setInstructionStatus("Saving with a recovery copy…");
    try {
      const value = await callBackend("save_harness_instruction_command", {
        workspacePath,
        path: instructionPath,
        content: instructionContent,
      });
      setInstructionStatus(value.backupPath ? `Saved. Backup: ${value.backupPath}` : "Saved.");
      await refreshCatalog();
    } catch (error) {
      setInstructionStatus(errorMessage(error));
    }
  }

  async function saveProfile() {
    setNotice("Saving the secret-free route profile…");
    try {
      const value = await callBackend("save_harness_profile_command", {
        workspacePath,
        profile: { ...profileDraft, harnessId: selectedHarness.harnessId },
      });
      setProfileDraft(current => ({ ...current, ...value }));
      setNotice("Profile saved. Credentials remain environment-variable references only.");
      await refreshCatalog();
    } catch (error) {
      setNotice(`Profile save failed: ${errorMessage(error)}`);
    }
  }

  const StatusIcon = statusIcon(selectedJob?.status);

  return (
    <section className="neyvia-harnesses" data-harnesses-surface="true">
      <header className="neyvia-harnesses__header">
        <div>
          <span className="neyvia-harnesses__eyebrow">NEYVIA execution environments</span>
          <h1>Harness control</h1>
          <p>Launch real CLIs, preserve every receipt, and supervise the boundary between inspection and application.</p>
        </div>
        <div className="neyvia-harnesses__mode" aria-label="Execution mode">
          <button className={mode === "direct" ? "active" : ""} onClick={() => setMode("direct")} type="button">Direct · read-only</button>
          <button className={mode === "orchestration" ? "active" : ""} onClick={() => setMode("orchestration")} type="button">Orchestrate · apply</button>
        </div>
      </header>

      <nav className="neyvia-harnesses__switcher" aria-label="Available harnesses">
        {harnesses.map(item => (
          <button
            className={item.harnessId === selectedHarness?.harnessId ? "active" : ""}
            key={item.harnessId}
            onClick={() => {
              setSelectedHarnessId(item.harnessId);
              setNotice("");
            }}
            style={{ "--harness-accent": item.accent }}
            type="button"
          >
            <span>{item.label === "Fluxio Hybrid" ? "NEYVIA Hybrid" : item.label}</span>
            <small>{item.readiness === "not-installed" ? "not installed" : item.readiness}</small>
          </button>
        ))}
      </nav>

      {catalogError ? (
        <div className="neyvia-harnesses__alert" role="alert">
          <CircleAlert size={18} />
          <span><strong>Catalog unavailable.</strong> {catalogError}</span>
          <button onClick={() => void refreshCatalog()} type="button">Retry</button>
        </div>
      ) : null}

      <div className="neyvia-harnesses__layout">
        <aside className="neyvia-harnesses__queue">
          <div className="neyvia-harnesses__section-head">
            <span>Durable queue</span>
            <button aria-label="Refresh queue" onClick={() => void refreshJobs()} type="button"><RefreshCw size={15} /></button>
          </div>
          <div className="neyvia-harnesses__counts"><span>{queueCounts.active} active</span><span>{queueCounts.failed} needs review</span></div>
          <div className="neyvia-harnesses__jobs">
            {jobs.length ? jobs.map(job => {
              const Icon = statusIcon(job.status);
              return (
                <button className={job.id === selectedJob?.id ? "active" : ""} key={job.id} onClick={() => setSelectedJobId(job.id)} type="button">
                  <Icon size={16} />
                  <span><strong>{job.harnessLabel || job.harnessId}</strong><small>{job.promptPreview || "Saved Harness run"}</small></span>
                  <em>{job.status}</em>
                </button>
              );
            }) : <p className="neyvia-harnesses__empty">No invented activity. Real runs appear here and survive a browser refresh.</p>}
          </div>
        </aside>

        <main className="neyvia-harnesses__console">
          <div className="neyvia-harnesses__console-head">
            <div>
              <span className={`neyvia-harnesses__readiness ${selectedHarness?.detected ? "ready" : "blocked"}`} />
              <strong>{selectedHarness?.label === "Fluxio Hybrid" ? "NEYVIA Hybrid" : selectedHarness?.label || "Loading harnesses"}</strong>
              <small>{selectedHarness?.version || selectedHarness?.command || selectedHarness?.readiness || "catalog pending"}</small>
            </div>
            <span className="neyvia-harnesses__workspace" title={workspacePath}>{workspacePath || "Workspace pending"}</span>
          </div>

          <article className="neyvia-harnesses__receipt" aria-live="polite" data-harness-terminal="true">
            <div className="neyvia-harnesses__receipt-meta">
              <StatusIcon size={17} />
              <span>{selectedJob ? `${selectedJob.status} · ${selectedJob.mode}` : "No run selected"}</span>
              {selectedJob ? <time>{timeLabel(selectedJob.updatedAt)}</time> : null}
            </div>
            {selectedJob?.prompt ? <div className="neyvia-harnesses__prompt"><span>neyvia›</span><p>{selectedJob.prompt}</p></div> : null}
            <pre>{jobOutput(selectedJob)}</pre>
          </article>

          <div className="neyvia-harnesses__composer">
            <textarea
              aria-label="Harness objective"
              onChange={event => setPrompt(event.target.value)}
              onKeyDown={event => {
                if ((event.ctrlKey || event.metaKey) && event.key === "Enter") void launch();
              }}
              placeholder={mode === "direct" ? "Ask the selected CLI to inspect or explain…" : "Describe the change NEYVIA should plan, apply, and verify…"}
              rows={4}
              value={prompt}
            />
            <div className="neyvia-harnesses__composer-foot">
              <span><ShieldCheck size={15} />{mode === "direct" ? "Isolated source mirror · writes cannot reach the workspace" : "Executor may write only inside the registered workspace · planner and verifier stay read-only"}</span>
              <div>
                {selectedJob && ACTIVE_STATUSES.has(selectedJob.status) ? <button className="secondary" disabled={busy} onClick={() => void cancelSelected()} type="button"><Square size={14} /> Stop</button> : null}
                {selectedJob && TERMINAL_STATUSES.has(selectedJob.status) ? <button className="secondary" onClick={() => void retrySelected()} type="button"><RotateCcw size={14} /> Retry</button> : null}
                <button className="primary" disabled={busy || !prompt.trim() || !selectedHarness?.detected} onClick={() => void launch()} type="button"><Play size={15} /> {busy ? "Working…" : "Launch"}</button>
              </div>
            </div>
          </div>
          {notice ? <p className="neyvia-harnesses__notice">{notice}</p> : null}
        </main>

        <aside className="neyvia-harnesses__context">
          <div className="neyvia-harnesses__tabs" role="tablist">
            {[["capabilities", "Runtime"], ["instructions", "Context"], ["profile", "Profile"]].map(([id, label]) => (
              <button aria-selected={contextTab === id} className={contextTab === id ? "active" : ""} key={id} onClick={() => setContextTab(id)} role="tab" type="button">{label}</button>
            ))}
          </div>

          {contextTab === "capabilities" ? (
            <div className="neyvia-harnesses__panel">
              <p>{selectedHarness?.description}</p>
              {selectedHarness?.readinessDetail ? <div className="neyvia-harnesses__alert"><CircleAlert size={16} /><span>{selectedHarness.readinessDetail}</span></div> : null}
              <div className="neyvia-harnesses__capabilities">
                {list(selectedHarness?.capabilities).map(item => <span key={item.key}><CheckCircle2 size={14} />{item.label}<small>{item.support}</small></span>)}
              </div>
              <dl><dt>Model policy</dt><dd>{selectedHarness?.modelPolicy}</dd><dt>Transport</dt><dd>{list(selectedHarness?.transports).join(" · ") || "native CLI"}</dd></dl>
              {["claude-code", "grok-build"].includes(selectedHarness?.harnessId) ? <button className="wide" disabled={inspectionBusy} onClick={() => void inspectRuntime()} type="button"><TerminalSquare size={15} /> {inspectionBusy ? "Inspecting…" : "Inspect native runtime"}</button> : null}
              {inspection ? (
                <div className="neyvia-harnesses__inspection">
                  <strong>{inspection.ready ? "Runtime ready" : "Runtime needs attention"}</strong>
                  {list(inspection.checks).map(check => <p key={check.key}><span>{check.status}</span>{check.detail}</p>)}
                  {selectedHarness?.harnessId === "claude-code" ? (
                    <p className="neyvia-harnesses__policy">
                      <ShieldCheck size={15} />
                      Neyvia invokes the official Claude CLI only. Codex OAuth and third-party
                      compatibility routers are not accepted as Claude credentials.
                    </p>
                  ) : null}
                </div>
              ) : null}
              {selectedHarness?.docsUrl ? <a href={selectedHarness.docsUrl} rel="noreferrer" target="_blank">Open official CLI documentation</a> : null}
            </div>
          ) : null}

          {contextTab === "instructions" ? (
            <div className="neyvia-harnesses__panel">
              <label>Instruction file<select onChange={event => { setInstructionPath(event.target.value); void loadInstruction(event.target.value); }} value={instructionPath}>
                <option value="AGENTS.md">AGENTS.md</option>
                <option value="CLAUDE.md">CLAUDE.md</option>
                <option value="CLAUDE.local.md">CLAUDE.local.md</option>
                {instructions.filter(item => !["AGENTS.md", "CLAUDE.md", "CLAUDE.local.md"].includes(item.path)).map(item => <option key={item.path} value={item.path}>{item.path}</option>)}
              </select></label>
              <button className="wide" onClick={() => void loadInstruction(instructionPath)} type="button"><FileCode2 size={15} /> Load workspace file</button>
              <textarea aria-label="Harness instruction content" onChange={event => setInstructionContent(event.target.value)} rows={12} value={instructionContent} />
              <button className="wide primary" onClick={() => void saveInstruction()} type="button"><Save size={15} /> Save with backup</button>
              <small>{instructionStatus || `${catalog?.context?.instructionCount || 0} instruction files · ${catalog?.context?.skillCount || 0} skills discovered`}</small>
            </div>
          ) : null}

          {contextTab === "profile" ? (
            <div className="neyvia-harnesses__panel">
              <NeyviaProviderAuthQueue callBackend={callBackend} />
              {profiles.length ? <label>Saved profile<select onChange={event => {
                const value = profiles.find(item => item.id === event.target.value);
                if (value) setProfileDraft({ ...emptyProfile(selectedHarness.harnessId), ...value });
              }} value={profileDraft.id}>{profiles.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}</select></label> : null}
              <label>Label<input onChange={event => setProfileDraft(current => ({ ...current, label: event.target.value }))} value={profileDraft.label} /></label>
              <label>Model alias<input onChange={event => setProfileDraft(current => ({ ...current, model: event.target.value }))} placeholder={selectedHarness?.defaultModel} value={profileDraft.model} /></label>
              <label>Gateway URL<input onChange={event => setProfileDraft(current => ({ ...current, baseUrl: event.target.value }))} placeholder="https://…" value={profileDraft.baseUrl} /></label>
              <label>Credential environment name<input onChange={event => setProfileDraft(current => ({ ...current, credentialEnv: event.target.value.toUpperCase() }))} placeholder="PROVIDER_API_KEY" value={profileDraft.credentialEnv} /></label>
              <label>Compatibility<select onChange={event => setProfileDraft(current => ({ ...current, compatibilityMode: event.target.value }))} value={profileDraft.compatibilityMode}>
                {selectedHarness?.harnessId === "claude-code" ? (
                  <>
                    <option value="native">Official Claude login</option>
                    <option value="api-key">Anthropic API key</option>
                    <option value="anthropic-gateway">Anthropic Messages API gateway</option>
                    <option value="aws-bedrock">Amazon Bedrock</option>
                    <option value="google-vertex">Google Vertex AI</option>
                  </>
                ) : (
                  <>
                    <option value="native">Native</option>
                    <option value="api-key">API key</option>
                    <option value="xai-native">xAI native</option>
                    <option value="openai-compatible">OpenAI compatible</option>
                    <option value="local-proxy">Local proxy</option>
                  </>
                )}
              </select></label>
              {selectedHarness?.harnessId === "claude-code" && profileDraft.compatibilityMode === "anthropic-gateway" ? (
                <p className="neyvia-harnesses__policy neyvia-harnesses__policy--warning">
                  <CircleAlert size={15} />
                  Routing an Anthropic consumer subscription through a proxy or gateway can violate
                  Anthropic terms and may put that Anthropic account at risk. Use an API key or an
                  approved enterprise gateway. This warning does not apply to official OpenAI Codex OAuth.
                </p>
              ) : null}
              <p className="neyvia-harnesses__policy"><ShieldCheck size={15} />NEYVIA stores only the environment-variable name, never its secret value.</p>
              <button className="wide primary" onClick={() => void saveProfile()} type="button"><Save size={15} /> Save route profile</button>
            </div>
          ) : null}
        </aside>
      </div>
    </section>
  );
}
