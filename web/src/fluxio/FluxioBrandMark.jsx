function cx(...values) {
  return values.filter(Boolean).join(" ");
}

/**
 * Compact Neyvia / Fluxio command-center mark.
 * Brand metaphor: mountain, road, and north star condensed into a bracket frame
 * plus pulse core — agent workbench signal, not a marketing logo.
 */
export function FluxioBrandMark({ className = "", size = "default", title = "Neyvia" }) {
  const dimension = size === "tiny" ? 17 : size === "compact" ? 22 : 28;
  return (
    <svg
      aria-hidden={title ? undefined : true}
      className={cx("fluxio-brand-mark", `fluxio-brand-mark-${size}`, className)}
      height={dimension}
      role={title ? "img" : undefined}
      viewBox="0 0 28 28"
      width={dimension}
      xmlns="http://www.w3.org/2000/svg"
    >
      {title ? <title>{title}</title> : null}
      <defs>
        <linearGradient id="fluxio-mark-frame" x1="4" x2="24" y1="4" y2="24" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#00e5c0" />
          <stop offset="55%" stopColor="#3de8ff" />
          <stop offset="100%" stopColor="#ffb020" />
        </linearGradient>
        <linearGradient id="fluxio-mark-core" x1="10" x2="18" y1="10" y2="18" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#ffffff" />
          <stop offset="100%" stopColor="#00e5c0" />
        </linearGradient>
        <filter id="fluxio-mark-glow" x="-40%" y="-40%" width="180%" height="180%">
          <feDropShadow dx="0" dy="0" stdDeviation="1.2" floodColor="#00e5c0" floodOpacity="0.55" />
        </filter>
      </defs>
      <rect fill="rgba(0, 229, 192, 0.08)" height="28" rx="8" width="28" />
      <path
        d="M8 7.5 L8 20.5 L11.5 20.5 L11.5 16.5 L8 16.5"
        fill="none"
        stroke="url(#fluxio-mark-frame)"
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth="2.1"
      />
      <path
        d="M20 7.5 L20 20.5 L16.5 20.5 L16.5 16.5 L20 16.5"
        fill="none"
        stroke="url(#fluxio-mark-frame)"
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth="2.1"
      />
      <rect fill="url(#fluxio-mark-core)" filter="url(#fluxio-mark-glow)" height="5.5" rx="1.5" width="5.5" x="11.25" y="11.25" />
      <rect fill="#050606" height="2.2" opacity="0.85" rx="0.6" width="2.2" x="12.9" y="12.9" />
    </svg>
  );
}

export function providerToneSlug(value) {
  const normalized = String(value || "")
    .trim()
    .toLowerCase()
    .replace(/[\s_/]+/g, "-");
  if (normalized.includes("openai") || normalized.includes("codex")) return "provider-openai";
  if (normalized.includes("cursor")) return "provider-cursor";
  if (normalized.includes("minimax")) return "provider-minimax";
  if (normalized.includes("openrouter")) return "provider-openrouter";
  if (normalized.includes("glm") || normalized.includes("z-ai")) return "provider-glm";
  if (normalized.includes("deepseek")) return "provider-deepseek";
  if (normalized.includes("opencode")) return "provider-opencode";
  if (normalized.includes("anthropic")) return "provider-anthropic";
  return "provider-neutral";
}

export function routeRoleToneClass(role) {
  const normalized = String(role || "").trim().toLowerCase();
  if (normalized === "executor") return "agent-route-executor role-executor";
  if (normalized === "verifier") return "role-verifier";
  if (normalized === "planner") return "role-planner";
  if (normalized === "runtime") return "role-runtime";
  return "";
}
