export const NEYVIA_DOMAIN_EXPERIENCES = Object.freeze([
  {
    id: "student",
    label: "Study and learning",
    intent: "Understand and retain material, then organize the next assignment.",
    profile: "study",
    composed: ["Documents and OCR", "Research", "Literature", "Office"],
    artifacts: ["Study set", "Flashcards", "Quiz", "Annotated source", "Assignment plan"],
    approvals: "Reading is session-level; source lineage stays visible.",
    reality: "Document, OCR, and citation foundations are real; generators depend on their capability pack.",
  },
  {
    id: "writing",
    label: "Writing and publishing",
    intent: "Produce a finished, correctly typeset, sourced document.",
    profile: "writing",
    composed: ["Publishing", "Documents", "Office", "Research", "Communication"],
    artifacts: ["Manuscript", "Bibliography", "Figures", "Typeset output"],
    approvals: "Publishing or sending is always per-action.",
    reality: "Pandoc, LibreOffice, and LaTeX paths are real; external publishing adapters report readiness separately.",
  },
  {
    id: "research",
    label: "Research and science",
    intent: "Find, verify, analyze, and conclude with evidence.",
    profile: "research",
    composed: ["Research", "Literature", "Documents", "Data", "Deep Benchmark"],
    artifacts: ["Literature set", "Dataset", "Analysis notebook", "Evidence bundle"],
    approvals: "External fetches follow the active connection policy.",
    reality: "Research, document, citation, data, experiment, and benchmark foundations are available.",
  },
  {
    id: "creative",
    label: "Creative production",
    intent: "Make and present something visual, spatial, or audible.",
    profile: "creative",
    composed: ["Image Playground", "Media", "3D and games", "Publishing", "Share Capsule"],
    artifacts: ["Manifested image set", "Edit", "Render", "Share-ready presentation"],
    approvals: "External generation and publishing follow provider and send approvals.",
    reality: "Image Playground and manifests are real; video and audio pipelines remain adapter-dependent.",
  },
  {
    id: "software",
    label: "Software development",
    intent: "Change a codebase safely and prove the result.",
    profile: "implementation",
    composed: ["Runtimes", "Worktrees", "Browser and device lab", "Security", "Deep Benchmark"],
    artifacts: ["Diff", "Pull request", "Verification evidence", "Release proof"],
    approvals: "Writes, commands, and pushes use the active execution policy.",
    reality: "Runtimes, missions, worktrees, receipts, and release proof are real.",
  },
  {
    id: "social",
    label: "Social communication",
    intent: "Prepare a message, campaign, or shareable presentation for a named audience.",
    profile: "communication",
    composed: ["Communication Fabric", "Everyday design", "Image", "Share Capsule"],
    artifacts: ["Reviewed draft", "Assets", "Prepared capsule"],
    approvals: "Send, delete, and unsubscribe are always per-action.",
    reality: "Draft and capsule paths are real; each provider publishing adapter reports its own readiness.",
  },
  {
    id: "casual",
    label: "Casual exploration",
    intent: "Try an idea without turning it into permanent project clutter.",
    profile: "experimentation",
    composed: ["Experimental Systems Lab", "Notebook", "Share Capsule"],
    artifacts: ["Disposable experiment", "Journal", "Verdict", "Optional promotion"],
    approvals: "Observe and Simulate are session-level; Act is per-action.",
    reality: "Disposable experiments retain evidence and failures; cleanup lifetime is declared up front.",
  },
  {
    id: "maker",
    label: "Maker and connected systems",
    intent: "Understand, prototype, or safely operate owned computers, devices, and services.",
    profile: "experimentation",
    composed: ["Personal Mesh", "Device bridge", "Nearby sharing", "Security", "Custom tools"],
    artifacts: ["Architecture map", "Experiment", "Measurements", "Promotion plan"],
    approvals: "Act requires a named target, authorization context, and per-action approval.",
    reality: "Mesh and device planning foundations are real; hardware execution depends on a reported adapter.",
  },
  {
    id: "niche",
    label: "Custom and niche",
    intent: "Extend Neyvia for a specialist subject without creating a miscellaneous bucket.",
    profile: "ecosystem_architecture",
    composed: ["Custom capability packs", "Skills", "Applications", "Marketplace"],
    artifacts: ["Capability pack", "Workflow", "Skill", "Application"],
    approvals: "The pack declares permissions and evidence before activation.",
    reality: "Custom packs are the stable extension point; unavailable adapters remain visibly planned.",
  },
]);

export function domainExperienceById(id) {
  return NEYVIA_DOMAIN_EXPERIENCES.find(item => item.id === id) || NEYVIA_DOMAIN_EXPERIENCES[0];
}

export function domainStarterPrompt(experience, userIntent = "") {
  const selected = experience || NEYVIA_DOMAIN_EXPERIENCES[0];
  const detail = String(userIntent || "").trim();
  return [
    selected.intent,
    detail ? `My specific goal: ${detail}` : "",
    `Expected artifact types: ${selected.artifacts.join(", ")}.`,
    `Reality boundary: ${selected.reality}`,
  ].filter(Boolean).join("\n");
}
