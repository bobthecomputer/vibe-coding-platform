from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any


def stable_working_path(path: str | os.PathLike[str]) -> Path:
    """Return an absolute cwd without replacing a Windows mapped drive by UNC.

    ``Path.resolve()`` expands mapped NAS drives such as ``Y:`` into a UNC path.
    Windows ``cmd.exe`` cannot use a UNC current directory and silently falls back
    to the Windows directory, so shell-based package commands then run in the
    wrong project.  Drive-letter paths are already unambiguous and should remain
    drive-letter paths; other platforms keep their canonical resolved behavior.
    """

    candidate = Path(path).expanduser()
    if os.name == "nt" and candidate.drive and not str(candidate).startswith("\\\\"):
        return candidate.absolute()
    return candidate.resolve()


def hidden_windows_subprocess_kwargs(
    *,
    new_process_group: bool = False,
) -> dict[str, Any]:
    if os.name != "nt":
        return {}

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if new_process_group:
        flags |= getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)

    payload: dict[str, Any] = {"creationflags": flags}
    startupinfo_type = getattr(subprocess, "STARTUPINFO", None)
    if startupinfo_type is not None:
        startupinfo = startupinfo_type()
        startupinfo.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 0)
        startupinfo.wShowWindow = getattr(subprocess, "SW_HIDE", 0)
        payload["startupinfo"] = startupinfo
    return payload


def background_creationflags() -> int:
    if os.name != "nt":
        return 0
    return getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(
        subprocess,
        "CREATE_NO_WINDOW",
        0,
    )

