"""Tests for connected-Chrome control, approval boundaries, and Thunder Compute.

The unit tests run everywhere. The integration test drives a real Chrome against
a local page that stands in for a compute console; it is skipped when Chrome is
not installed rather than failing the suite on machines that cannot run it.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from grant_agent import connected_chrome as cc
from grant_agent import connected_chrome_policy as policy
from grant_agent import thunder_compute as thunder


# ---------------------------------------------------------------------------
# Approval boundaries
# ---------------------------------------------------------------------------


def test_reading_the_page_is_routine():
    assessment = policy.assess({"kind": "navigate", "url": "https://example.com"})
    assert assessment.risk == policy.RISK_ROUTINE
    assert not assessment.requires_approval


@pytest.mark.parametrize(
    "label",
    ["Delete instance", "Terminate", "Destroy volume", "Revoke API key"],
)
def test_destructive_controls_require_approval(label):
    assessment = policy.assess({"kind": "click", "x": 1, "y": 1}, label=label)
    assert assessment.risk == policy.RISK_DESTRUCTIVE
    assert assessment.requires_approval


@pytest.mark.parametrize(
    "label",
    ["Start instance", "Stop", "Resize disk", "Upgrade machine type", "Restart job"],
)
def test_billable_controls_require_approval(label):
    assessment = policy.assess({"kind": "click", "x": 1, "y": 1}, label=label)
    assert assessment.requires_approval
    assert assessment.risk in (policy.RISK_CONSEQUENTIAL, policy.RISK_DESTRUCTIVE)


def test_unlabelled_click_is_not_taken_unattended():
    # We cannot read the control, so we cannot claim it is safe.
    assessment = policy.assess({"kind": "click", "x": 10, "y": 10}, label="")
    assert assessment.requires_approval
    assert any("unknown" in reason for reason in assessment.reasons)


def test_approval_cannot_be_replayed_against_a_different_action():
    stop = policy.assess({"kind": "click", "x": 1, "y": 1}, label="Stop instance gpu-01")
    delete = policy.assess({"kind": "click", "x": 2, "y": 2}, label="Delete instance gpu-01")
    approval = policy.grant_approval(stop, granted_by="user")

    policy.ensure_approved(stop, approval)  # the action that was approved
    with pytest.raises(policy.ApprovalRequired):
        policy.ensure_approved(delete, approval)


def test_missing_approval_is_refused():
    assessment = policy.assess({"kind": "click", "x": 1, "y": 1}, label="Delete everything")
    with pytest.raises(policy.ApprovalRequired):
        policy.ensure_approved(assessment, None)


# ---------------------------------------------------------------------------
# Reading a console
# ---------------------------------------------------------------------------


def test_sign_in_page_is_reported_as_signed_out():
    authenticated, confidence, _ = thunder._assess_authentication(
        "Sign in to continue\nContinue with Google\nForgot password?"
    )
    assert authenticated is False
    assert confidence == "high"


def test_unrecognisable_page_does_not_guess():
    authenticated, confidence, _ = thunder._assess_authentication("Totally unrelated content")
    assert authenticated is None
    assert confidence == "none"


def test_instance_rows_are_extracted_with_their_provenance():
    rows = thunder._extract_instances(
        "my-asr-trainer  A100  running\nold-box  t4  stopped\nnot an instance line"
    )
    assert len(rows) == 2
    assert rows[0]["status"] == "running"
    assert rows[0]["gpu"] == "a100"
    # The heuristic must never present itself as authoritative.
    assert all(row["source"] == "visible-text-heuristic" for row in rows)


# ---------------------------------------------------------------------------
# Project memory
# ---------------------------------------------------------------------------


def test_project_memory_round_trips_and_rejects_unknown_fields():
    with tempfile.TemporaryDirectory() as raw_root:
        root = Path(raw_root)
        assert load_known(root) is False

        saved = thunder.save_project_memory(
            root,
            {
                "purpose": "ASR fine-tune",
                "latestCheckpoint": "ckpt-4200",
                "apiKey": "secret-value-that-must-not-persist",
            },
        )
        assert saved["purpose"] == "ASR fine-tune"
        assert "apiKey" not in saved
        assert saved["rejectedFields"] == ["apiKey"]

        on_disk = json.loads(thunder.project_memory_path(root).read_text(encoding="utf-8"))
        assert "apiKey" not in on_disk
        assert "secret-value-that-must-not-persist" not in json.dumps(on_disk)

        reloaded = thunder.load_project_memory(root)
        assert reloaded["known"] is True
        assert reloaded["latestCheckpoint"] == "ckpt-4200"


def load_known(root: Path) -> bool:
    return bool(thunder.load_project_memory(root).get("known"))


# ---------------------------------------------------------------------------
# Live browser integration
# ---------------------------------------------------------------------------


CONSOLE_FIXTURE = """<!doctype html>
<title>Instances</title>
<body style="font-family:sans-serif">
<h1>Instances</h1>
<p>Sign out</p>
<p>asr-trainer A100 running</p>
<div id="result">idle</div>
<button onclick="document.getElementById('result').textContent='instance stopped'">Stop instance</button>
<a href="#docs">Read the docs</a>
</body>
"""


@pytest.mark.skipif(cc.find_chrome() is None, reason="Google Chrome is not installed")
def test_live_console_requires_approval_then_verifies(tmp_path):
    fixture = tmp_path / "console.html"
    fixture.write_text(CONSOLE_FIXTURE, encoding="utf-8")

    root = tmp_path / "workspace"
    root.mkdir()
    port = 9319  # isolated from the product default so a real session is untouched

    cc.launch(root, port=port, initial_url=fixture.as_uri())
    try:
        tab = next(t for t in cc.list_tabs(port=port) if "console.html" in t.url)

        observation = cc.observe(tab.target_id, port=port, with_screenshot=False)
        assert "asr-trainer" in (observation["text"] or "")
        assert observation["settled"] is True

        proposal = thunder.propose_action(tab.target_id, "Stop instance", port=port)
        assert proposal["assessment"]["requiresApproval"] is True

        # Without approval the action must not run.
        with pytest.raises(policy.ApprovalRequired):
            thunder.execute_proposal(tab.target_id, proposal, approval=None, port=port)
        state = cc.observe(tab.target_id, port=port, with_screenshot=False)
        assert "instance stopped" not in (state["text"] or "")

        # With approval it runs, and the result is verified against the page.
        assessment = policy.assess(
            proposal["action"],
            label=proposal["control"]["label"],
            page_url=proposal["pageUrl"],
        )
        approval = policy.grant_approval(assessment, granted_by="test")
        result = thunder.execute_proposal(
            tab.target_id,
            proposal,
            approval=approval,
            port=port,
            expect="instance stopped",
        )
        assert result["verdict"] == "verified"
        assert result["expectationMet"] is True
    finally:
        cc.shutdown(port=port)
