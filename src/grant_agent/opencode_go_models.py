from __future__ import annotations

OPENCODE_GO_MODEL_IDS = (
    "minimax-m3",
    "minimax-m2.7",
    "minimax-m2.5",
    "kimi-k2.7-code",
    "kimi-k2.6",
    "kimi-k2.5",
    "glm-5.2",
    "glm-5.1",
    "glm-5",
    "deepseek-v4-pro",
    "deepseek-v4-flash",
    "qwen3.7-max",
    "qwen3.7-plus",
    "qwen3.6-plus",
    "qwen3.5-plus",
    "mimo-v2-pro",
    "mimo-v2-omni",
    "mimo-v2.5-pro",
    "mimo-v2.5",
    "hy3-preview",
)

OPENCODE_GO_MODEL_ALIASES = {
    **{model_id: model_id for model_id in OPENCODE_GO_MODEL_IDS},
    "deepseek/deepseek-chat": "deepseek-v4-pro",
    "deepseek/deepseek-v4-flash": "deepseek-v4-flash",
    "deepseek/deepseek-v4-pro": "deepseek-v4-pro",
    "deepseek-chat": "deepseek-v4-pro",
    "glm5": "glm-5",
    "glm5.1": "glm-5.1",
    "glm5.2": "glm-5.2",
    "glm_5": "glm-5",
    "glm_5.1": "glm-5.1",
    "glm_5.2": "glm-5.2",
    "kimi-k2": "kimi-k2.6",
    "minimax-coding-plan/minimax-m2.5": "minimax-m2.5",
    "minimax-coding-plan/minimax-m3": "minimax-m3",
    "minimax/minimax-m2.5": "minimax-m2.5",
    "minimax/minimax-m2.7": "minimax-m2.7",
    "minimax/minimax-m3": "minimax-m3",
    "moonshotai/kimi-k2.5": "kimi-k2.5",
    "moonshotai/kimi-k2.6": "kimi-k2.6",
    "qwen/qwen3.5-plus": "qwen3.5-plus",
    "qwen/qwen3.6-plus": "qwen3.6-plus",
    "qwen/qwen3.7-max": "qwen3.7-max",
    "qwen/qwen3.7-plus": "qwen3.7-plus",
    "z-ai/glm-5": "glm-5",
    "z-ai/glm-5.1": "glm-5.1",
    "z-ai/glm-5.2": "glm-5.2",
    "zai/glm-5": "glm-5",
    "zai/glm-5.1": "glm-5.1",
    "zai/glm-5.2": "glm-5.2",
}


def normalize_opencode_go_model(value: object) -> str:
    cleaned = str(value or "").strip()
    if not cleaned:
        return ""
    normalized = cleaned.lower()
    for prefix in ("opencode-go/", "opencodego/", "opencode/"):
        if normalized.startswith(prefix):
            cleaned = cleaned.split("/", 1)[1]
            normalized = cleaned.lower()
            break
    if normalized.startswith("openrouter/"):
        nested = cleaned.split("/", 1)[1]
        return OPENCODE_GO_MODEL_ALIASES.get(nested.lower(), nested)
    return OPENCODE_GO_MODEL_ALIASES.get(normalized, cleaned)
