"""Tests for bringing a runtime's output back into the parent session."""

from __future__ import annotations

import pytest

from grant_agent import runtime_handback as hb


def invocation(**overrides):
    base = {
        "invocationId": "inv-1",
        "runtime": "claude-code",
        "parentSessionId": "session-1",
        "returns": {"messages": [], "artifacts": [], "receipts": [], "changes": []},
    }
    base.update(overrides)
    return base


def test_output_carries_across_with_its_origin():
    record = invocation(returns={"messages": [{"role": "assistant", "content": "Fixed it."}]})
    result = hb.build_handback(record)

    assert result["carriedCount"] == 1
    carried = result["carried"]["messages"][0]
    assert carried["origin"]["runtime"] == "claude-code"
    assert carried["origin"]["invocationId"] == "inv-1"


def test_a_handed_back_message_keeps_the_runtime_as_its_author():
    # It must never read as though Neyvia said it; the reader needs to know
    # which system made the claim in order to judge it.
    record = invocation(returns={"messages": [{"content": "Done."}]})
    rows = hb.handback_messages(hb.build_handback(record))
    assert rows[0]["author"] == "claude-code"
    assert rows[0]["source"] == "runtime-handback"

def test_runtime_text_payloads_are_not_dropped_during_handback():
    record = invocation(returns={"messages": [{"role": "assistant", "text": "Returned text."}]})
    rows = hb.handback_messages(hb.build_handback(record))
    assert rows[0]["content"] == "Returned text."


def test_operator_input_keeps_its_role_during_handback():
    record = invocation(returns={"messages": [{"role": "user", "text": "Fix the bug."}]})
    rows = hb.handback_messages(hb.build_handback(record))
    assert rows[0]["role"] == "user"
    assert rows[0]["author"] == "You"


def test_a_runtime_that_returned_nothing_hands_back_nothing():
    result = hb.build_handback(invocation())
    assert result["empty"] is True
    assert result["carriedCount"] == 0
    assert result["summary"] == "claude-code returned no output."


def test_handing_back_twice_does_not_duplicate():
    record = invocation(returns={"messages": [{"content": "Done."}], "changes": ["a.py"]})
    first = hb.build_handback(record)
    second = hb.build_handback(record, already_carried=set(first["digests"]))

    assert first["carriedCount"] == 2
    assert second["carriedCount"] == 0
    assert second["skippedCount"] == 2


def test_nothing_new_is_distinct_from_having_produced_nothing():
    # A repeat hand-back and an empty runtime must not read identically.
    record = invocation(returns={"messages": [{"content": "Done."}]})
    first = hb.build_handback(record)
    repeat = hb.build_handback(record, already_carried=set(first["digests"]))

    assert repeat["nothingNew"] is True
    assert repeat["empty"] is False
    assert hb.build_handback(invocation())["nothingNew"] is False


def test_new_output_after_a_handback_still_carries():
    record = invocation(returns={"messages": [{"content": "First."}]})
    first = hb.build_handback(record)

    record["returns"]["messages"].append({"content": "Second."})
    second = hb.build_handback(record, already_carried=set(first["digests"]))
    assert second["carriedCount"] == 1


def test_the_summary_counts_only_what_is_there():
    record = invocation(returns={"messages": [{"content": "a"}], "changes": ["x.py", "y.py"]})
    result = hb.build_handback(record)
    assert result["summary"] == "claude-code returned 1 message and 2 file changes."


def test_an_invocation_without_identity_is_refused():
    # Unattributable output is worse than no output.
    with pytest.raises(ValueError):
        hb.build_handback({"runtime": "claude-code", "returns": {}})


def test_a_non_record_is_refused():
    with pytest.raises(TypeError):
        hb.build_handback("not a record")
