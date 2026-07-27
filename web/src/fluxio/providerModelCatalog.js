export const OPENCODE_GO_CATALOG_SOURCE = "https://opencode.ai/docs/go/";
export const OPENCODE_GO_CATALOG_CHECKED_AT = "2026-07-18";
export const MANAGED_CLI_CATALOG_CHECKED_AT = "2026-07-17";

export const MANAGED_CLI_RUNTIME_ROUTES = Object.freeze({
  "kimi-code": Object.freeze({
    provider: "kimi-code",
    defaultModel: "k3",
    models: Object.freeze(["k3", "kimi-for-coding", "kimi-for-coding-highspeed"]),
    source: "https://www.kimi.com/code/docs/en/kimi-code/models.html",
  }),
  "claude-code": Object.freeze({
    provider: "claude-code",
    defaultModel: "sonnet",
    models: Object.freeze(["sonnet", "opus", "haiku", "fable"]),
    source: "https://code.claude.com/docs/en/cli-reference",
  }),
  "grok-build": Object.freeze({
    provider: "grok-build",
    defaultModel: "grok-4.5",
    models: Object.freeze(["grok-4.5"]),
    source: "https://docs.x.ai/build/cli/reference",
  }),
});

export function managedCliRouteForRuntime(runtimeId) {
  return MANAGED_CLI_RUNTIME_ROUTES[String(runtimeId || "").trim().toLowerCase()] || null;
}

export function routeModelsForRuntime(runtimeId, fallbackModels = []) {
  const route = managedCliRouteForRuntime(runtimeId);
  return route ? [...route.models] : [...fallbackModels];
}

// This list mirrors the provider's current advertised catalog. Keep legacy IDs
// out of this array so old saved routes can still render without being offered
// as normal choices for new work.
export const VERIFIED_OPENCODE_GO_MODEL_IDS = Object.freeze([
  "minimax-m3",
  "kimi-k3",
  "minimax-m2.7",
  "kimi-k2.7-code",
  "kimi-k2.6",
  "glm-5.2",
  "glm-5.1",
  "deepseek-v4-pro",
  "deepseek-v4-flash",
  "qwen3.7-max",
  "qwen3.7-plus",
  "qwen3.6-plus",
  "mimo-v2.5",
  "mimo-v2.5-pro",
]);

export const VERIFIED_OPENCODE_GO_ROUTE_MODELS = Object.freeze(
  VERIFIED_OPENCODE_GO_MODEL_IDS.map(modelId => `opencode-go/${modelId}`),
);
