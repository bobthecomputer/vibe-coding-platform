"""Pytest markers and hermetic defaults for Neyvia suites."""

from __future__ import annotations

import os
import urllib.error
import urllib.request
from unittest import mock

import pytest


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "cu_acceptance: Phase 2.5 computer-use acceptance (requires live Neyvia control UI)",
    )
    config.addinivalue_line(
        "markers",
        "live_hermes: intentionally launches live Hermes/OpenRuntime work",
    )
    # Ordinary pytest must stay hermetic unless an operator opts into live work.
    os.environ.setdefault("NEYVIA_HERMETIC_TESTS", "1")


def _hermetic_enabled() -> bool:
    if os.environ.get("NEYVIA_ALLOW_LIVE_HERMES", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }:
        return False
    return os.environ.get("NEYVIA_HERMETIC_TESTS", "1").strip().lower() not in {
        "0",
        "false",
        "no",
        "off",
    }


def _hermetic_block_urlopen(url, *args, **kwargs):
    """Fail closed on live Hermes GitHub probes; allow every other URL/path."""
    target = str(getattr(url, "full_url", url) or "")
    if "NousResearch/hermes-agent" in target:
        raise urllib.error.URLError(
            "Hermetic mode blocked live Hermes GitHub access. "
            "Set NEYVIA_ALLOW_LIVE_HERMES=1 to opt in."
        )
    return _ORIG_URLOPEN(url, *args, **kwargs)


_ORIG_URLOPEN = urllib.request.urlopen


@pytest.fixture(autouse=True)
def _block_accidental_live_hermes(request: pytest.FixtureRequest):
    """Keep ordinary pytest from contacting live Hermes release endpoints.

    Do not stub Hermes doctor/WSL detection: that would hide the runtime from
    cluster capability ads and break delegated-session unit tests.
    """
    if request.node.get_closest_marker("live_hermes") or not _hermetic_enabled():
        yield
        return

    # Clear release cache so a prior empty hermetic response cannot leak.
    try:
        from grant_agent import runtime_updates

        runtime_updates._CACHE.clear()
    except Exception:
        pass

    with mock.patch(
        "grant_agent.runtime_updates.urllib.request.urlopen",
        side_effect=_hermetic_block_urlopen,
    ):
        yield
