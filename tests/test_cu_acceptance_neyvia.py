"""Offline contracts for the standalone N-E-Y-V-I-A Computer Use gate.

The product verdict is ``npm run verify:cu``. These tests only protect receipt,
alias, and fail-closed behavior; they do not pretend to be user acceptance.
"""

from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

import grant_agent.cu_acceptance as cu  # noqa: E402


def test_cu_acceptance_writes_compact_v2_receipt(tmp_path: pathlib.Path) -> None:
    payload = {
        "pass": True,
        "revision": 2,
        "semanticHash": "abc123",
        "matches": [{"query": "N-E-Y-V-I-A", "matchCount": 1, "sampleNames": ["N-E-Y-V-I-A"]}],
        "treeOmitted": True,
        "nodes": [{"id": "should-not-persist"} for _ in range(3)],
        "tree": {"giant": True},
    }
    path = cu.write_receipt("receipt_contract", payload, root=tmp_path)
    text = path.read_text(encoding="utf-8")
    assert '"schema": "neyvia.cu_acceptance.v2"' in text
    assert '"pass": true' in text
    assert '"revision": 2' in text
    assert "should-not-persist" not in text
    assert "giant" not in text
    assert (
        tmp_path
        / ".agent_control"
        / "mission_artifacts"
        / "cu_acceptance"
        / "receipt_contract_latest.json"
    ).is_file()


def test_product_gate_docs_are_standalone() -> None:
    assert "npm run frontend:dev" in cu.START_SERVER_HINT
    assert "npm run verify:cu" in cu.START_SERVER_HINT
    assert "pytest" not in cu.START_SERVER_HINT.lower()
    assert "127.0.0.1:1420" in cu.START_SERVER_HINT


def test_legacy_smoke_names_are_compatibility_aliases() -> None:
    assert cu.FLOW_ALIASES["login_session_smoke"] == "login_session"
    assert cu.FLOW_ALIASES["surface_nav_interaction_smoke"] == "surface_navigation"
    assert "surface_navigation" in cu.CANONICAL_FLOWS


def test_missing_server_is_a_receipted_failure(monkeypatch: object, tmp_path: pathlib.Path) -> None:
    monkeypatch.setattr(cu, "find_live_base_url", lambda: None)
    monkeypatch.setattr(cu, "skip_reason_no_server", lambda: "server missing")
    result = cu.run_flow("login_session", root=tmp_path)
    assert result["pass"] is False
    assert result["skipped"] is False
    assert result["status"] == "server_unavailable"
    assert pathlib.Path(result["receiptPath"]).is_file()


def test_standalone_suite_never_converts_unavailable_to_pass(
    monkeypatch: object,
    tmp_path: pathlib.Path,
) -> None:
    monkeypatch.setattr(cu, "find_live_base_url", lambda: None)
    monkeypatch.setattr(cu, "skip_reason_no_server", lambda: "server missing")
    result = cu.run_suite(flows=["login_session", "control_room"], root=tmp_path)
    assert result["pass"] is False
    assert result["summary"] == {"passed": 0, "failed": 2, "total": 2}
    assert all(item["status"] == "server_unavailable" for item in result["results"])
    assert pathlib.Path(result["receiptPath"]).is_file()


def test_cli_lists_canonical_flows(capsys: object) -> None:
    assert cu.main(["--list"]) == 0
    output = capsys.readouterr().out
    assert "login_session" in output
    assert "surface_navigation" in output
