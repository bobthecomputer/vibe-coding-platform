from __future__ import annotations

import os
from pathlib import Path
from unittest import mock

from grant_agent import managed_node_runtime


def test_openclaw_node_version_ranges_are_enforced() -> None:
    assert not managed_node_runtime.node_supports_current_openclaw((22, 18, 0))
    assert managed_node_runtime.node_supports_current_openclaw((22, 22, 3))
    assert not managed_node_runtime.node_supports_current_openclaw((23, 9, 0))
    assert managed_node_runtime.node_supports_current_openclaw((24, 15, 0))
    assert managed_node_runtime.node_supports_current_openclaw((25, 9, 0))


def test_openclaw_environment_prefers_the_managed_node_directory(
    tmp_path: Path,
) -> None:
    existing_path = os.pathsep.join(("first", "second"))
    with mock.patch(
        "grant_agent.managed_node_runtime.ensure_openclaw_node_bin",
        return_value=tmp_path,
    ):
        result = managed_node_runtime.prepend_openclaw_node_to_env(
            {"PATH": existing_path}
        )

    assert result["PATH"].split(os.pathsep)[0] == str(tmp_path)
    assert result["NEYVIA_MANAGED_NODE_BIN"] == str(tmp_path)
