from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FLUXIO_APP = ROOT / "web" / "src" / "fluxio" / "FluxioApp.tsx"
FLUXIO_SHELL = ROOT / "web" / "src" / "fluxio" / "FluxioShell.jsx"


def test_authenticated_shell_is_lazy_loaded_after_route_and_auth_gate() -> None:
    source = FLUXIO_APP.read_text(encoding="utf-8")

    assert 'import { FluxioShellApp } from "./FluxioShell.jsx"' not in source
    assert 'import("./FluxioShell.jsx")' in source
    assert "<React.Suspense" in source


def test_initialize_uses_bootstrap_without_immediate_full_summary() -> None:
    source = FLUXIO_SHELL.read_text(encoding="utf-8")

    bootstrap_position = source.index('summaryMode: "bootstrap"')
    initialize_return_position = source.index('if (reason === "initialize")', bootstrap_position)
    full_summary_position = source.index("const [", initialize_return_position)

    assert bootstrap_position < initialize_return_position < full_summary_position
    assert "Rich diagnostics stay lazy until their surface opens." in source


def test_phone_accepts_empty_live_indexes_without_forcing_full_summary() -> None:
    source = FLUXIO_SHELL.read_text(encoding="utf-8")

    assert "const hasMissionIndex = Array.isArray(data.summary?.missions);" in source
    assert "const hasNotificationFeed = Array.isArray(data.summary?.notifications);" in source
    assert "hasMissionIndex && hasNotificationFeed && hasPushState" in source


def test_conversation_history_bootstraps_index_then_hydrates_one_session() -> None:
    source = FLUXIO_SHELL.read_text(encoding="utf-8")

    assert 'summaryMode: "bootstrap"' in source
    assert '"get_conversation_session_state_command"' in source
    assert "mergeExistingTranscripts: true" in source
    assert "conversationHydratedSessionIdsRef" in source
