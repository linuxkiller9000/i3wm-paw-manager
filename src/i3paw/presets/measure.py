"""Measure what a session actually costs, so "lighter" is a number and not a claim.

The profile in ``lightweight.py`` reads settings: it can say the compositor is
not blurring. It cannot say the machine got lighter, because that depends on
what the compositor does with those settings. This module measures that: it
starts a real X server, runs the real compositor on a given config, keeps a
window moving, and reads the compositor's own CPU time out of ``/proc``.

What it measures is a real session with real programs: Xvfb instead of his
screen, and one moving window instead of his work. That is enough to compare two
configs against each other, which is what a threshold needs, and it is not
enough to promise what his machine will do with his workload. Both facts belong
in whatever reports a number from here.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

#: Where a compositor keeps its CPU time, in clock ticks, as (user, system).
TICKS_PER_SECOND = 100


class MeasureError(RuntimeError):
    """The session could not be started, so nothing was measured."""


@dataclass(frozen=True)
class Measurement:
    """What one run of the compositor cost, and under what it was measured."""

    config: str
    seconds: float
    cpu_seconds: float
    moves: int
    compositor: str

    def sentence(self) -> str:
        return (
            f"{self.config}: {self.cpu_seconds:.3f}s of compositor CPU over "
            f"{self.seconds:.1f}s while a window moved {self.moves} times"
        )


def available() -> tuple[bool, str]:
    """Whether a measurement can run here, and what is missing when it cannot."""
    missing = [name for name in ("Xvfb", "xdotool", "xterm") if shutil.which(name) is None]
    if missing:
        return False, "missing " + ", ".join(missing)
    return True, ""


def _free_display() -> int:
    for number in range(90, 120):
        if not Path(f"/tmp/.X{number}-lock").exists():
            return number
    raise MeasureError("no free X display number between 90 and 119")


def _cpu_seconds(pid: int) -> float:
    stat = Path(f"/proc/{pid}/stat")
    if not stat.exists():
        raise MeasureError(f"process {pid} is gone")
    fields = stat.read_text().rsplit(")", 1)[1].split()
    # after the command name: state, ppid, ... utime is field 14, stime 15
    user, system = int(fields[11]), int(fields[12])
    return (user + system) / TICKS_PER_SECOND


class Session:
    """A real X server with one compositor and one window on it."""

    def __init__(self, compositor: str, config: Path) -> None:
        self.compositor = compositor
        self.config = config
        self.display = _free_display()
        self._procs: list[subprocess.Popen] = []
        self.compositor_pid: int | None = None
        self.window: str | None = None

    def __enter__(self) -> "Session":
        env = dict(os.environ, DISPLAY=f":{self.display}")
        try:
            self._procs.append(
                subprocess.Popen(
                    ["Xvfb", f":{self.display}", "-screen", "0", "1280x800x24", "-nolisten", "tcp"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            )
            self._wait_for_socket()
            compositor = subprocess.Popen(
                [self.compositor, "--config", str(self.config)],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
            self._procs.append(compositor)
            self.compositor_pid = compositor.pid
            time.sleep(0.5)
            if compositor.poll() is not None:
                message = (compositor.stderr.read() or b"").decode(errors="replace").strip()
                raise MeasureError(f"the compositor exited at once: {message or 'no message'}")
            terminal = subprocess.Popen(
                ["xterm", "-title", "measure", "-geometry", "60x20+40+40"],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            self._procs.append(terminal)
            time.sleep(0.8)
            found = subprocess.run(
                ["xdotool", "search", "--name", "measure"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.window = found.stdout.split()[0] if found.stdout.strip() else None
            if self.window is None:
                raise MeasureError("no window to move, so there was nothing to measure")
            return self
        except Exception:
            self.__exit__(None, None, None)
            raise

    def _wait_for_socket(self) -> None:
        path = Path(f"/tmp/.X11-unix/X{self.display}")
        for _ in range(100):
            if path.exists():
                return
            time.sleep(0.05)
        raise MeasureError(f"the X server never came up on display :{self.display}")

    def move(self, times: int, pause: float = 0.02) -> int:
        """Keep one window moving, which is what makes a compositor do work."""
        env = dict(os.environ, DISPLAY=f":{self.display}")
        moved = 0
        for step in range(times):
            x, y = 40 + (step * 7) % 300, 40 + (step * 5) % 200
            done = subprocess.run(
                ["xdotool", "windowmove", self.window, str(x), str(y)],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            if done.returncode == 0:
                moved += 1
            time.sleep(pause)
        return moved

    def __exit__(self, *exc) -> None:
        for process in reversed(self._procs):
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
        self._procs.clear()


def measure(config_text: str, *, name: str, seconds: float = 2.0, compositor: str | None = None) -> Measurement:
    """Run one config through a real session and report what it cost."""
    ready, why = available()
    if not ready:
        raise MeasureError(why)
    binary = compositor or shutil.which("picom") or "/tmp/picom-build/src/picom"
    if not Path(binary).exists():
        raise MeasureError(f"no compositor at {binary}")
    with tempfile.TemporaryDirectory(prefix="i3paw-measure-") as folder:
        path = Path(folder) / "picom.conf"
        path.write_text(config_text, encoding="utf-8")
        with Session(binary, path) as session:
            assert session.compositor_pid is not None
            before = _cpu_seconds(session.compositor_pid)
            started = time.monotonic()
            moves = 0
            while time.monotonic() - started < seconds:
                moves += session.move(times=1)
            elapsed = time.monotonic() - started
            after = _cpu_seconds(session.compositor_pid)
    return Measurement(
        config=name,
        seconds=round(elapsed, 2),
        cpu_seconds=round(after - before, 3),
        moves=moves,
        compositor=Path(binary).name,
    )


def free_port() -> int:
    """An unused local port, for a harness that needs one."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]
