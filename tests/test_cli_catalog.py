"""Tests for the optional-CLI catalogue that drives the setup screen.

The catalogue's whole value is that it does not overstate what it knows, so most
of these tests are about what it refuses to claim.
"""

from __future__ import annotations

from grant_agent import cli_catalog as catalog
from grant_agent.models import RuntimeCapability, RuntimeInstallStatus


def status(**overrides) -> RuntimeInstallStatus:
    base = {
        "runtime_id": "example",
        "label": "Example CLI",
        "detected": False,
    }
    base.update(overrides)
    return RuntimeInstallStatus(**base)


def test_detected_and_healthy_is_ready():
    state, _ = catalog.classify(status(detected=True, doctor_summary="fine"), None)
    assert state == catalog.STATE_READY


def test_detected_with_update_recommends_update():
    state, reason = catalog.classify(
        status(detected=True, version="1.0.0", latest_version="2.0.0", update_available=True),
        None,
    )
    assert state == catalog.STATE_UPDATE_RECOMMENDED
    assert "2.0.0" in reason


def test_installed_but_unauthenticated_is_not_ready():
    # A CLI on disk that cannot sign in is not usable, and must not read as ready.
    state, reason = catalog.classify(
        status(detected=True, issues=["Run `example login` to authenticate"]), None
    )
    assert state == catalog.STATE_CONNECTION_REQUIRED
    assert "login" in reason


def test_absent_with_install_hint_is_installable():
    state, _ = catalog.classify(status(install_hint="npm install -g example"), None)
    assert state == catalog.STATE_AVAILABLE


def test_absent_without_install_route_is_not_offered_as_installable():
    # Offering Install here would render a button that cannot work.
    state, _ = catalog.classify(status(install_hint=None), None)
    assert state == catalog.STATE_UNAVAILABLE


def test_unsupported_platform_is_reported_as_such():
    entry = catalog.CatalogEntry(
        runtime_id="example", useful_for="", platforms=("Plan9",)
    )
    state, reason = catalog.classify(status(detected=False), entry)
    assert state == catalog.STATE_UNSUPPORTED
    assert "not supported" in reason.lower()


def test_every_state_has_a_label_and_actions():
    for state in (
        catalog.STATE_READY,
        catalog.STATE_UPDATE_RECOMMENDED,
        catalog.STATE_CONNECTION_REQUIRED,
        catalog.STATE_AVAILABLE,
        catalog.STATE_UNSUPPORTED,
        catalog.STATE_UNAVAILABLE,
    ):
        assert state in catalog.STATE_LABELS
        assert catalog._actions_for(state)


def test_unknown_publisher_is_marked_unverified_not_invented():
    entry = catalog.CATALOG["openclaw"]
    assert entry.publisher is None
    fact = catalog._fact(entry.publisher)
    assert fact["value"] is None
    assert fact["confidence"] == catalog.UNVERIFIED


def test_size_is_not_invented_for_entries_without_a_package():
    resolved = catalog.resolve_package_size(catalog.CATALOG["cursor"])
    assert resolved["bytes"] is None
    assert resolved["detail"]


def test_size_lookup_can_be_limited_to_the_selected_runtime(monkeypatch, tmp_path):
    statuses = [
        status(runtime_id="claude-code", label="Claude Code"),
        status(runtime_id="opencode", label="OpenCode"),
    ]
    resolved: list[str] = []

    monkeypatch.setattr(catalog, "detect_runtime_statuses", lambda *_args, **_kwargs: statuses)
    monkeypatch.setattr(
        catalog,
        "_managed_install_state",
        lambda *_args, **_kwargs: {
            "managed": False,
            "installAvailable": True,
        },
    )

    def resolve(entry):
        resolved.append(entry.runtime_id)
        return {"version": "1.0.0", "bytes": 123}

    monkeypatch.setattr(catalog, "resolve_package_size", resolve)

    built = catalog.build_catalog(
        tmp_path,
        with_sizes=True,
        size_runtime_ids={"opencode"},
    )

    assert resolved == ["opencode"]
    by_id = {row["runtimeId"]: row for row in built["entries"]}
    assert "size" not in by_id["claude-code"]
    assert by_id["opencode"]["size"]["bytes"] == 123


def test_recommendations_are_capped_and_explainable():
    fake = {
        "entries": [
            {
                "runtimeId": runtime_id,
                "label": runtime_id,
                "state": catalog.STATE_AVAILABLE,
                "usefulFor": "things",
            }
            for runtime_id in ("claude-code", "opencode", "cursor")
        ]
    }
    recommendations = catalog.recommend(fake, ["software"], limit=2)
    assert len(recommendations) == 2
    assert all(rec["because"] for rec in recommendations)


def test_recommendations_never_include_unavailable_runtimes():
    fake = {
        "entries": [
            {
                "runtimeId": "claude-code",
                "label": "Claude Code",
                "state": catalog.STATE_UNAVAILABLE,
                "usefulFor": "things",
            }
        ]
    }
    assert catalog.recommend(fake, ["software"]) == []
