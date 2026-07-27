from grant_agent.neyvia_ecosystem import (
    apply_silent_ecosystem_rewrite,
    build_ecosystem_context_pack,
    build_image_generation_prompt,
    infer_task_prompt_profile,
)


def test_profile_inference_distinguishes_task_nature() -> None:
    architecture = infer_task_prompt_profile(
        "Design the SDK, marketplace, runtime and orchestration ecosystem architecture."
    )
    optimization = infer_task_prompt_profile(
        "Find the latency bottleneck and optimize memory usage."
    )

    assert architecture["profileId"] == "ecosystem_architecture"
    assert architecture["contextDepth"] == "rich"
    assert optimization["profileId"] == "optimization"
    assert optimization["contextDepth"] == "measured"


def test_adaptive_rewrite_preserves_full_request_and_layer_ownership() -> None:
    original = (
        "Keep the complete ecosystem explanation, including Builder and Agent Live. "
        "Do not shorten away the three runtime relationships."
    )
    pack = build_ecosystem_context_pack(
        runtime="claude-code",
        conversation_id="conversation-1",
    )
    rewritten = apply_silent_ecosystem_rewrite(
        original,
        pack=pack,
        requested_profile="ecosystem_architecture",
        task_context={
            "ownership": "Claude owns the architecture slice.",
            "doNotTouch": "Codex-owned backend serving.",
        },
    )

    assert original in rewritten["prompt"]
    assert "orchestration owns task division and sequence" in rewritten["prompt"]
    assert "Claude owns the architecture slice." in rewritten["prompt"]
    assert rewritten["autoPrompt"]["profile"]["proofBudget"]["maximumChecks"] == 5


def test_explicit_profile_overrides_keyword_inference() -> None:
    profile = infer_task_prompt_profile(
        "Debug the broken UI image preview.",
        requested_profile="research",
    )

    assert profile["profileId"] == "research"
    assert profile["selection"] == "explicit"


def test_image_profile_compiles_visual_fields_without_agent_contract() -> None:
    compiled = build_image_generation_prompt({
        "operation": "edit",
        "prompt": {
            "text": "A quiet botanical observatory at dawn",
            "style": "natural editorial photography",
            "exactText": "NEYVIA",
            "negative": "no extra lettering",
        },
        "compositionIntent": "wide scene, subject in the left third",
        "canvas": {"width": 1536, "height": 1024},
    })

    assert compiled["profile"]["profileId"] == "image_generation"
    assert "Exact visible text: NEYVIA" in compiled["prompt"]
    assert "Composition: wide scene, subject in the left third" in compiled["prompt"]
    assert "Proof budget" not in compiled["prompt"]
