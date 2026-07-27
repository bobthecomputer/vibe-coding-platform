from __future__ import annotations

from grant_agent.neyvia_ecosystem import (
    build_adaptive_task_prompt,
    infer_task_prompt_profile,
)


def test_study_profile_preserves_source_led_learning_and_small_proof_budget() -> None:
    profile = infer_task_prompt_profile(
        "Turn these lecture captures into flashcards and a quiz",
        requested_profile="study",
    )
    assert profile["profileId"] == "study"
    assert profile["contextDepth"] == "source-led"
    assert profile["proofBudget"]["maximumChecks"] == 4


def test_communication_profile_stops_at_draft_without_send_approval() -> None:
    compiled = build_adaptive_task_prompt(
        "Draft an update for my research group",
        requested_profile="communication",
    )
    assert "sending, deleting, and unsubscribing remain per-action approvals" in compiled["prompt"]
    assert "Original user request" in compiled["prompt"]
    assert compiled["originalPrompt"] == "Draft an update for my research group"


def test_experimentation_profile_keeps_authorization_target_and_failure_evidence() -> None:
    compiled = build_adaptive_task_prompt(
        "Test my owned Flipper Zero in the isolated lab",
        requested_profile="experimentation",
        task_context={
            "scope": "Owned hardware only",
            "constraints": "Act requires per-action approval",
        },
    )
    assert compiled["profile"]["profileId"] == "experimentation"
    assert "Observe, Simulate, or Act" in compiled["prompt"]
    assert "Owned scope: Owned hardware only" in compiled["prompt"]
    assert "retain failures" in compiled["prompt"].lower()
