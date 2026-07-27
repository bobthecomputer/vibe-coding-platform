from __future__ import annotations

from grant_agent.capability_adapters import CapabilityAdapterRegistry


def test_renderer_duplicate_repair_preserves_first_complete_page() -> None:
    page = "Neyvia Agent Extension Master Plan\n\nStatus: active engineering goal"
    raw = f"{page}\n```markdown\n\n{page[:40]}"
    repaired, evidence = CapabilityAdapterRegistry._repair_glm_renderer_duplicate(
        raw
    )
    assert repaired == page
    assert evidence is not None
    assert evidence["applied"] is True
    assert evidence["removedCharacters"] > 0


def test_renderer_duplicate_repair_does_not_cut_genuine_markdown() -> None:
    raw = "Table result\n```markdown\n\n| Column | Value |\n| --- | --- |"
    repaired, evidence = CapabilityAdapterRegistry._repair_glm_renderer_duplicate(
        raw
    )
    assert repaired == raw
    assert evidence is None


def test_table_boundary_repair_keeps_only_balanced_table() -> None:
    table = (
        "<table><thead><tr><th>Name</th></tr></thead>"
        "<tbody><tr><td>Neyvia</td></tr></tbody></table>"
    )
    raw = f"{table}\nUnrelated page text"
    repaired, evidence = CapabilityAdapterRegistry._repair_glm_table_boundary(raw)
    assert repaired == table
    assert evidence is not None
    assert evidence["boundary"] == "balanced-html-table"


def test_table_boundary_repair_rejects_incomplete_markup() -> None:
    raw = "<table><tr><td>unfinished"
    repaired, evidence = CapabilityAdapterRegistry._repair_glm_table_boundary(raw)
    assert repaired == raw
    assert evidence is None


def test_formula_boundary_repair_keeps_one_exact_display_math_block() -> None:
    formula = "$$\nx = \\\\frac{-b \\\\pm \\\\sqrt{b^2-4ac}}{2a}\n$$"
    raw = f"{formula}\n{formula}"
    repaired, evidence = CapabilityAdapterRegistry._repair_glm_formula_boundary(
        raw
    )
    assert repaired == formula
    assert evidence is not None
    assert evidence["boundary"] == "exact-duplicate-display-math"


def test_formula_boundary_repair_rejects_different_second_block() -> None:
    raw = "$$\nx = 1\n$$\n$$\nx = 2\n$$"
    repaired, evidence = CapabilityAdapterRegistry._repair_glm_formula_boundary(
        raw
    )
    assert repaired == raw
    assert evidence is None
