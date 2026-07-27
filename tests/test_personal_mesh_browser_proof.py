from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path

import pytest

from scripts.verify_personal_mesh_browser_proof import ProofError, SCHEMA, validate_receipt


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _receipt(source: Path) -> dict:
    return {
        "schema": SCHEMA,
        "capturedAt": "2026-07-24T12:00:00Z",
        "maxAgeSeconds": 900,
        "sourceFiles": [{"path": source.name, "sha256": _digest(source)}],
        "states": {
            "route": {"before": "/control", "after": "/control"},
            "modal": {"before": "open", "after": "closed"},
            "entry": {"before": "Lab", "after": "Personal Mesh"},
            "meshTabs": {
                "trust": {"visited": True, "capture": "dom:trust", "visibleValues": ["Device trust"]},
                "nearby": {"visited": True, "capture": "dom:nearby", "visibleValues": ["Nearby Send"]},
                "sync": {"visited": True, "capture": "dom:sync", "visibleValues": ["Folder sync"]},
            },
        },
        "api": {"historyCount": 1},
        "ui": {"historyCount": 1, "visibleValues": ["Nearby Send", "1 completed transfer"]},
        "computedStyles": [{"name": "mesh-heading", "foreground": "rgb(255, 255, 255)", "background": "rgb(0, 0, 0)"}],
    }


def test_validates_current_source_hash_and_contrast(tmp_path: Path) -> None:
    source = tmp_path / "panel.jsx"
    source.write_text("export default 'Personal Mesh';\n", encoding="utf-8")
    result = validate_receipt(_receipt(source), root=tmp_path, now=datetime(2026, 7, 24, 12, 5, tzinfo=UTC))
    assert result["ok"] is True
    assert result["historyCount"] == 1
    assert result["contrast"] == [{"name": "mesh-heading", "ratio": 21.0}]


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda receipt: receipt["ui"].update(historyCount=2), "history count mismatch"),
        (lambda receipt: receipt["ui"].update(visibleValues=["undefined"]), "undefined user-visible"),
        (lambda receipt: receipt["computedStyles"][0].update(foreground="#ffffff", background="#ffffff"), "below 4.5"),
        (lambda receipt: receipt["states"]["modal"].update(after="open"), "captured closed state"),
        (lambda receipt: receipt["states"]["meshTabs"]["sync"].update(visited=False), "meshTabs.sync"),
    ],
)
def test_rejects_invalid_ui_evidence(tmp_path: Path, mutate, message: str) -> None:
    source = tmp_path / "panel.jsx"
    source.write_text("x", encoding="utf-8")
    receipt = _receipt(source)
    mutate(receipt)
    with pytest.raises(ProofError, match=message):
        validate_receipt(receipt, root=tmp_path, now=datetime(2026, 7, 24, 12, 5, tzinfo=UTC))


def test_rejects_stale_embedded_proof_after_source_changes(tmp_path: Path) -> None:
    source = tmp_path / "panel.jsx"
    source.write_text("before", encoding="utf-8")
    receipt = _receipt(source)
    source.write_text("after", encoding="utf-8")
    with pytest.raises(ProofError, match="stale embedded proof"):
        validate_receipt(receipt, root=tmp_path, now=datetime(2026, 7, 24, 12, 5, tzinfo=UTC))


def test_rejects_stale_capture_time(tmp_path: Path) -> None:
    source = tmp_path / "panel.jsx"
    source.write_text("x", encoding="utf-8")
    with pytest.raises(ProofError, match="stale"):
        validate_receipt(_receipt(source), root=tmp_path, now=datetime(2026, 7, 24, 12, 30, tzinfo=UTC))


def test_allows_null_metadata_but_rejects_sensitive_keys(tmp_path: Path) -> None:
    source = tmp_path / "panel.jsx"
    source.write_text("x", encoding="utf-8")
    receipt = _receipt(source)
    receipt["metadata"] = {"optionalBrowserVersion": None}
    assert validate_receipt(receipt, root=tmp_path, now=datetime(2026, 7, 24, 12, 5, tzinfo=UTC))["ok"] is True
    receipt["metadata"]["authorization"] = "redacted"
    with pytest.raises(ProofError, match="authorization"):
        validate_receipt(receipt, root=tmp_path, now=datetime(2026, 7, 24, 12, 5, tzinfo=UTC))


@pytest.mark.parametrize("bad_age", [0, -1, 3601, "900", True])
def test_rejects_unbounded_or_non_integer_max_age(tmp_path: Path, bad_age: object) -> None:
    source = tmp_path / "panel.jsx"
    source.write_text("x", encoding="utf-8")
    receipt = _receipt(source)
    receipt["maxAgeSeconds"] = bad_age
    with pytest.raises(ProofError, match="maxAgeSeconds"):
        validate_receipt(receipt, root=tmp_path, now=datetime(2026, 7, 24, 12, 5, tzinfo=UTC))


@pytest.mark.parametrize("bad_path", ["../panel.jsx", "C:/panel.jsx"])
def test_rejects_absolute_and_traversal_source_paths(tmp_path: Path, bad_path: str) -> None:
    source = tmp_path / "panel.jsx"
    source.write_text("x", encoding="utf-8")
    receipt = _receipt(source)
    receipt["sourceFiles"][0]["path"] = bad_path
    with pytest.raises(ProofError, match="safe relative path"):
        validate_receipt(receipt, root=tmp_path, now=datetime(2026, 7, 24, 12, 5, tzinfo=UTC))
