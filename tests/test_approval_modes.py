"""Tests for approval modes.

Most of these assert refusals. The guarantee that matters is that no setting can
wave through spending, destruction, sending, or trusting a new MCP server.
"""

from __future__ import annotations

import pytest

from grant_agent import approval_modes as am


def session(mode=am.MODE_SAFE) -> am.SessionApprovals:
    return am.SessionApprovals(mode=mode)


def test_routine_actions_run_under_auto_approve():
    decision = am.evaluate({"category": "read", "path": "a.txt"}, session())
    assert decision.allowed
    assert "only reads" in decision.reason


def test_routine_actions_still_ask_in_ask_mode():
    decision = am.evaluate({"category": "read"}, session(am.MODE_ASK))
    assert not decision.allowed


@pytest.mark.parametrize("category", sorted(am.ALWAYS_ASK))
def test_consequential_categories_ask_in_every_mode(category):
    for mode in am.MODES:
        decision = am.evaluate({"category": category}, session(mode))
        assert not decision.allowed, f"{category} must ask in {mode} mode"
        assert decision.always_ask


def test_approve_everything_does_not_cover_spending():
    # The whole point of the mode is convenience; the whole point of the
    # exception is that convenience must not be able to spend money silently.
    decision = am.evaluate({"category": "spend", "instance": "gpu-01"}, session(am.MODE_ALL))
    assert not decision.allowed
    assert "billed" in decision.reason


def test_approve_everything_covers_ordinary_work():
    decision = am.evaluate({"category": "compute"}, session(am.MODE_ALL))
    assert decision.allowed


def test_an_unclassified_action_is_not_assumed_safe():
    decision = am.evaluate({"tool": "mystery"}, session(am.MODE_SAFE))
    assert not decision.allowed
    assert decision.category == "unknown"


def test_a_new_mcp_server_always_asks_then_can_be_trusted():
    current = session(am.MODE_ALL)
    action = {"category": "read", "mcpServer": "Linear"}

    first = am.evaluate(action, current)
    assert not first.allowed
    assert first.category == "new_mcp_server"

    current.trust_server("Linear")
    assert am.evaluate(action, current).allowed


def test_a_grant_binds_to_one_action_and_cannot_be_replayed():
    current = session(am.MODE_ASK)
    stop = {"category": "spend", "instance": "gpu-01"}
    delete = {"category": "destroy", "instance": "gpu-01"}

    decision = am.evaluate(stop, current)
    current.grant(decision, granted_by="user")

    assert am.evaluate(stop, current).allowed
    assert not am.evaluate(delete, current).allowed


def test_require_raises_with_the_decision_attached():
    with pytest.raises(am.ApprovalRequired) as excinfo:
        am.require({"category": "destroy"}, session(am.MODE_ALL))
    assert excinfo.value.decision.always_ask


def test_approve_everything_is_session_scoped_and_never_persisted():
    current = session(am.MODE_ALL)
    current.trust_server("linear")
    # A fresh session is the restart: nothing carries over.
    assert am.SessionApprovals().mode == am.MODE_SAFE
    assert am.SessionApprovals().trusted_servers == set()


def test_an_unknown_mode_is_refused_rather_than_coerced():
    with pytest.raises(ValueError):
        session().set_mode("yolo")


def test_the_settings_surface_states_what_is_never_skipped():
    described = am.describe_modes()
    categories = {row["category"] for row in described["alwaysAsk"]}
    assert {"spend", "destroy", "send", "new_mcp_server"} <= categories
    assert any(mode["sessionOnly"] for mode in described["modes"])
