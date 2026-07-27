export const MESH_UNAVAILABLE = "Unavailable";

export function asList(value) {
  return Array.isArray(value) ? value : [];
}

export function formatValue(value, unavailable = MESH_UNAVAILABLE) {
  if (value === null || value === undefined) return unavailable;
  if (typeof value === "string" && !value.trim()) return unavailable;
  return String(value);
}

export function formatBooleanStatus(
  value,
  { trueLabel = "Enabled", falseLabel = "Disabled", unavailableLabel = MESH_UNAVAILABLE } = {},
) {
  if (value === true) return trueLabel;
  if (value === false) return falseLabel;
  return unavailableLabel;
}

export function formatCount(value, unavailable = MESH_UNAVAILABLE) {
  if (value === null || value === undefined || value === "") return unavailable;
  const count = Number(value);
  return Number.isFinite(count) ? String(count) : unavailable;
}

export function formatDuration(value) {
  if (value === null || value === undefined || value === "") return MESH_UNAVAILABLE;
  const duration = Number(value);
  return Number.isFinite(duration) ? `${duration} ms` : MESH_UNAVAILABLE;
}

export function formatBytes(value) {
  if (value === null || value === undefined || value === "") return MESH_UNAVAILABLE;
  const bytes = Number(value);
  if (!Number.isFinite(bytes) || bytes < 0) return MESH_UNAVAILABLE;
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KiB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MiB`;
}

export function shortHash(value) {
  const text = formatValue(value);
  if (text === MESH_UNAVAILABLE || text.length <= 16) return text;
  return `${text.slice(0, 8)}…${text.slice(-6)}`;
}

export function routeTone(routeState) {
  const normalized = String(routeState || "").trim().toLowerCase();
  if (normalized === "direct") return "good";
  if (normalized === "relay" || normalized === "peer-relay") return "warn";
  if (normalized === "offline") return "failed";
  return "neutral";
}

export function settledValue(result) {
  return result?.status === "fulfilled" ? result.value : null;
}

export function settledError(result, fallback) {
  if (result?.status !== "rejected") return "";
  const message = result.reason?.message || result.reason;
  return formatValue(message, fallback);
}

export function hasMeshSnapshot(snapshot) {
  if (!snapshot || typeof snapshot !== "object") return false;
  return Object.values(snapshot).some(value => value !== null && value !== undefined);
}
