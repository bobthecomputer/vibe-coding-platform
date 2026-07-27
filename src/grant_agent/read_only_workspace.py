from __future__ import annotations

import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


_IGNORED_DIRECTORY_NAMES = {
    ".agent_control",
    ".codex",
    ".git",
    ".kimi-code",
    ".venv",
    "__pycache__",
    "dist",
    "node_modules",
    "output",
    "target",
}
_IGNORED_SECRET_SUFFIXES = (".key", ".p12", ".pem", ".pfx")
_IGNORED_ARCHIVE_SUFFIXES = (".tar", ".zip")


def _copy_ignore(_directory: str, names: list[str]) -> set[str]:
    return {
        name
        for name in names
        if _is_link_like(Path(_directory) / name)
        or name in _IGNORED_DIRECTORY_NAMES
        or name.endswith((*_IGNORED_SECRET_SUFFIXES, *_IGNORED_ARCHIVE_SUFFIXES))
        or (name.startswith(".env") and name != ".env.example")
    }


def _is_link_like(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
        is_junction = getattr(path, "is_junction", None)
        return bool(is_junction and is_junction())
    except OSError:
        return True


@contextmanager
def isolated_read_only_workspace(
    source: Path,
    *,
    state_root: Path,
) -> Iterator[Path]:
    """Yield a disposable source mirror for a non-mutating agent turn.

    Provider permission controls remain the first line of defense. The mirror
    ensures an unexpected write never reaches the operator's real checkout.
    """

    resolved_source = source.expanduser().resolve(strict=True)
    if not resolved_source.is_dir():
        raise ValueError(f"Read-only source is not a directory: {resolved_source}")
    temporary_parent = state_root / ".agent_control" / "read_only_workspaces"
    temporary_parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="neyvia-readonly-",
        dir=str(temporary_parent),
    ) as temporary:
        # A stable short leaf keeps packaged Windows workspaces below the
        # legacy CreateProcess working-directory limit.
        mirror = Path(temporary) / "workspace"
        shutil.copytree(
            resolved_source,
            mirror,
            symlinks=False,
            ignore=_copy_ignore,
        )
        yield mirror
