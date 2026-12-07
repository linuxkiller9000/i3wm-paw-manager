"""How each tool is asked to pick up a new config.

Commands verified against the tools' own documentation:

* i3: ``i3-msg reload`` re-reads the config in place; ``i3 -C -c FILE``
  validates a file without running it and exits non-zero on errors.
* picom: ``SIGUSR1`` makes picom reinitialise itself (picom(1), SIGNALS).
* polybar: ``polybar-msg cmd restart`` via the IPC socket.
* dunst: ``dunstctl reload``.

Nothing here is called by the tests; they inject fakes.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

COMMANDS = {
    "i3": ["i3-msg", "reload"],
    "polybar": ["polybar-msg", "cmd", "restart"],
    "dunst": ["dunstctl", "reload"],
}


class ReloadError(RuntimeError):
    pass


def available(tool: str) -> bool:
    if tool == "picom":
        return _picom_pids() != []
    cmd = COMMANDS.get(tool)
    return bool(cmd and shutil.which(cmd[0]))


def _picom_pids() -> list[int]:
    pids: list[int] = []
    proc = Path("/proc")
    if not proc.is_dir():
        return pids
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            cmdline = (entry / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        if cmdline and os.path.basename(cmdline[0].decode("utf-8", "replace")) == "picom":
            pids.append(int(entry.name))
    return pids


def validate_i3(path: str | Path) -> None:
    """Run i3's own validator on a candidate file."""
    exe = shutil.which("i3")
    if not exe:
        raise ReloadError("i3 is not installed, cannot validate")
    proc = subprocess.run(
        [exe, "-C", "-c", str(path)], capture_output=True, text=True
    )
    if proc.returncode != 0:
        raise ReloadError(proc.stderr.strip() or proc.stdout.strip() or "i3 rejected the config")


def reload_tool(tool: str) -> None:
    if tool == "picom":
        pids = _picom_pids()
        if not pids:
            raise ReloadError("picom is not running")
        for pid in pids:
            os.kill(pid, 1)  # SIGUSR1
        return
    cmd = COMMANDS.get(tool)
    if not cmd:
        raise ReloadError(f"no reload command for {tool!r}")
    if not shutil.which(cmd[0]):
        raise ReloadError(f"{cmd[0]} is not installed")
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise ReloadError(proc.stderr.strip() or f"{cmd[0]} failed")


def is_running(tool: str) -> bool:
    if tool == "picom":
        return bool(_picom_pids())
    if tool == "i3":
        return bool(shutil.which("i3-msg"))
    if tool == "polybar":
        return bool(shutil.which("polybar-msg"))
    if tool == "dunst":
        return bool(shutil.which("dunstctl"))
    return False
