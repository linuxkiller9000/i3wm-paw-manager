"""The render harness: a real desktop on a private X server, then a picture.

One render is one throwaway desktop, in this order, with every wait a poll for
the thing itself rather than a sleep:

1. a sandbox ``HOME`` under a temporary directory, holding copies of the
   candidate's configs and nothing else;
2. ``Xvfb`` at a fixed size, on a display number nothing else is using;
3. the neutral backdrop, set on the root window;
4. ``i3`` with the candidate config, plus the harness's own ``for_window``
   rules, which place the fixed window set and are never part of a candidate;
5. ``picom``, ``polybar`` and ``dunst`` with the candidate configs, each one
   watched, because all three fail by exiting;
6. the fixed window set: two tiled terminals, a floating clock, a dialog, a GTK
   window when one is installed, a notification, and rofi over the layout;
7. ``scrot`` at a fixed settle point, then the annotation strip drawn by
   :mod:`i3paw.render.draw`, then the sidecar.

Nothing in here writes anywhere near the user's own config: the sandbox is a
temporary directory, ``HOME`` is pointed at it, and every write is refused
unless it lands inside it.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..config.atomic import write_bytes_atomic, write_text_atomic
from . import sidecar as sidecar_module
from .candidate import Candidate, discover_candidates
from .detect import Detection, component_label, detect
from .draw import BAD, NOTE, OK, WARN, Line, annotate, make_backdrop

# Bump this when a change to the renderer changes what the picture looks like.
# The staleness test fails every committed render that was made by an older
# version, which is the point: a preview nobody re-rendered is a preview that
# lies about the current code.
RENDERER_VERSION = "2"

# One size for every render, so two pictures can be put side by side.
SCREEN = (1920, 1080)

# The fixed settle point: everything is up and still for this long before the
# capture, so a compositor has finished the fade it started when a window
# mapped. It is a fixed number rather than a measurement because a measurement
# would make two renders differ for a reason nobody can see. Three seconds is
# what the slowest look here needs: a candidate that turns fading on paints its
# windows through a fade of well over a second, and a capture taken inside that
# fade shows a window frame with nothing drawn in it.
SETTLE_SECONDS = 3.0

# How long every window gets to answer an expose before the capture, after the
# settle. Asking is not a change: a client draws the same thing again. It is a
# second chance for a window whose first paint the compositor never
# composited, and it is not a fix for that: a capture is still thrown away
# when a window came out blank, see ``_painted``.
REPAINT_SECONDS = 0.35

# How long the whole desktop gets to come up. A render that takes longer than
# this has a component that is not going to answer.
START_TIMEOUT = 20.0

# The sample text in the two terminals. The harness's own text, not a
# candidate's: a window's contents are not something a preset styles.
EDITOR_TEXT = """~/.config/i3/config

# gaps
gaps inner 12
gaps outer 24

client.focused  #89b4fa #89b4fa #1e1e2e
for_window [class="Firefox"] border pixel 2
"""
SHELL_TEXT = """$ i3paw doctor
data root: ~/.local/share/i3paw
i3:        ~/.config/i3/config  found
picom:     ~/.config/picom/picom.conf  found
polybar:   ~/.config/polybar/config.ini  found
dunst:     ~/.config/dunst/dunstrc  found
$ _
"""
DIALOG_TEXT = "This file has unsaved changes.\n\nSave it before closing?"

# The harness's own neutral colours for the windows it puts on the screen. Not a
# candidate's colours: a look changes how the desktop looks, and a white default
# terminal hides every shadow and every translucent edge in the picture.
NEUTRAL_BACKGROUND = "#23262a"
NEUTRAL_FOREGROUND = "#d8dee9"
NOTIFICATION_SUMMARY = "i3paw"
NOTIFICATION_BODY = "A notification, drawn by the candidate's dunst config."

# What a theme the candidate names falls back to when this machine does not have
# it. The strip says the missing name and this, because "the theme is missing"
# on its own leaves the reader guessing what they are actually looking at.
THEME_FALLBACK = {
    "gtk": "the GTK window is drawn with Adwaita instead",
    "icons": "the icons in the picture are Adwaita's instead",
    "cursors": "any pointer in the picture is the default one instead",
}


class RenderUnavailable(RuntimeError):
    """This machine cannot render at all, and the message says why."""


class RenderFailed(RuntimeError):
    """The desktop came up wrong: a component died, or a window never appeared."""


@dataclass
class RenderResult:
    candidate: str
    image: Path
    sidecar_path: Path
    sidecar: sidecar_module.Sidecar
    annotations: tuple[Line, ...]
    timings_ms: dict[str, float]
    sandbox: Path | None = None
    logs: dict[str, Path] = field(default_factory=dict)

    @property
    def total_ms(self) -> float:
        return self.timings_ms.get("total", 0.0)

    def summary(self) -> str:
        warn = sum(1 for line in self.annotations if line.level in (WARN, BAD))
        return (
            f"{self.candidate}: {self.image.name} in {self.total_ms:.0f} ms, "
            f"{warn} thing(s) the picture could not show"
        )


# -- where the pieces live -------------------------------------------------


def previews_root() -> Path:
    """The repository's ``previews`` directory, or I3PAW_PREVIEWS."""
    override = os.environ.get("I3PAW_PREVIEWS")
    if override:
        return Path(override).expanduser()
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "previews"
        if (candidate / "candidates").is_dir() or (candidate / "renders").is_dir():
            return candidate
    return here.parents[3] / "previews"


def candidates_dir(root: Path | None = None) -> Path:
    return (root or previews_root()) / "candidates"


def renders_dir(root: Path | None = None) -> Path:
    return (root or previews_root()) / "renders"


def renderer_source_sha256() -> str:
    """A hash of the renderer's own source, recorded but not asserted.

    ``RENDERER_VERSION`` is what the staleness test compares, because a source
    hash changes when a docstring does and would make every picture stale for a
    change that cannot alter a pixel. This is here for the other direction: a
    picture whose sidecar names a version that does not match the source that
    claims to have made it is worth being able to notice by hand.
    """
    digest = hashlib.sha256()
    for path in sorted(Path(__file__).parent.glob("*.py")):
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\n")
    return digest.hexdigest()


# -- the sandbox -----------------------------------------------------------


class Sandbox:
    """A throwaway ``HOME`` that nothing outside it may be written through."""

    def __init__(self, root: Path, real_home: Path | None = None) -> None:
        self.root = root
        self.home = root / "home"
        self.home.mkdir(parents=True, exist_ok=True)
        # The sandbox hides configuration, not what is installed. Fonts, icons
        # and themes in the user's own home are part of the machine the picture
        # is of, and a render that could not see them would report every one of
        # them missing and draw fallbacks: a picture of a desktop that is not
        # his. Each link is made only when the real directory exists.
        self.real_home = Path(real_home) if real_home is not None else Path.home()
        for name in (".fonts", ".icons", ".themes", ".local/share/fonts", ".local/share/icons", ".local/share/themes"):
            real = self.real_home / name
            link = self.home / name
            if not real.is_dir() or link.exists():
                continue
            link.parent.mkdir(parents=True, exist_ok=True)
            try:
                link.symlink_to(real, target_is_directory=True)
            except OSError:
                pass
        self.logs = root / "logs"
        self.logs.mkdir(parents=True, exist_ok=True)
        self.runtime = root / "run"
        self.runtime.mkdir(parents=True, exist_ok=True)
        os.chmod(self.runtime, 0o700)
        # i3 starts i3-nagbar for a config it complains about, and a nagbar sits
        # over the picture. This shim records the complaint and exits, so the
        # strip can carry it instead of a window covering the desktop.
        self.nagbar_dir = root / "bin"
        self.nagbar_dir.mkdir(parents=True, exist_ok=True)
        nagbar = self.nagbar_dir / "i3-nagbar"
        nagbar.write_text(
            "#!/bin/sh\n"
            f"printf '%s\\n' \"$*\" >> {self.logs / 'i3-nagbar.log'}\n"
            "exit 0\n",
            encoding="utf-8",
        )
        nagbar.chmod(0o755)

    @classmethod
    def create(cls, parent: Path | None = None) -> "Sandbox":
        root = Path(tempfile.mkdtemp(prefix="i3paw-preview-", dir=str(parent) if parent else None))
        return cls(root)

    # -- writes --------------------------------------------------------
    def write(self, rel: str, text: str) -> Path:
        """Write a file inside the sandbox, atomically, and nowhere else."""
        target = (self.home / rel).resolve()
        if self.root.resolve() not in target.parents:
            raise RenderFailed(f"refusing to write outside the sandbox: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(target, text)
        return target

    def log_path(self, name: str) -> Path:
        return self.logs / f"{name}.log"

    def log_tail(self, name: str, limit: int = 400) -> str:
        path = self.log_path(name)
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        lines = [line for line in text.splitlines() if line.strip()]
        return lines[-1][:limit] if lines else ""

    # -- the environment the desktop runs in ---------------------------
    def env(self, display: str) -> dict[str, str]:
        env = dict(os.environ)
        env["HOME"] = str(self.home)
        env["DISPLAY"] = display
        env["XDG_CONFIG_HOME"] = str(self.home / ".config")
        # Assets (fonts, icon themes, .desktop files for the launcher) come from
        # the real data home; caches, state and runtime stay in the sandbox.
        env["XDG_DATA_HOME"] = str(self.real_home / ".local/share")
        env["XDG_CACHE_HOME"] = str(self.home / ".cache")
        env["XDG_STATE_HOME"] = str(self.home / ".local/state")
        env["XDG_RUNTIME_DIR"] = str(self.runtime)
        env["XDG_SESSION_TYPE"] = "x11"
        env["PATH"] = str(self.nagbar_dir) + os.pathsep + env.get("PATH", "")
        for stale in ("I3SOCK", "SWAYSOCK", "WAYLAND_DISPLAY"):
            env.pop(stale, None)
        return env

    def remove(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)


@dataclass
class Child:
    name: str
    popen: subprocess.Popen
    log: Path

    def alive(self) -> bool:
        return self.popen.poll() is None

    def stop(self, timeout: float = 3.0) -> None:
        if self.popen.poll() is not None:
            return
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(os.getpgid(self.popen.pid), sig)
            except (ProcessLookupError, PermissionError):
                try:
                    self.popen.kill()
                except OSError:
                    pass
            try:
                self.popen.wait(timeout=timeout)
                return
            except subprocess.TimeoutExpired:
                continue


def _spawn(name: str, argv: list[str], *, env: dict[str, str], log: Path) -> Child:
    log.parent.mkdir(parents=True, exist_ok=True)
    handle = log.open("wb")
    try:
        popen = subprocess.Popen(
            argv,
            stdout=handle,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            env=env,
            start_new_session=True,
        )
    except OSError as error:
        handle.close()
        raise RenderFailed(f"could not start {name}: {error}") from error
    return Child(name, popen, log)


def _run(argv: list[str], *, env: dict[str, str], timeout: float = 10.0) -> subprocess.CompletedProcess:
    return subprocess.run(
        argv, capture_output=True, text=True, env=env, timeout=timeout, stdin=subprocess.DEVNULL
    )


def _wait(what: str, predicate, *, timeout: float = START_TIMEOUT, interval: float = 0.04) -> float:
    start = time.monotonic()
    while True:
        if predicate():
            return (time.monotonic() - start) * 1000.0
        if time.monotonic() - start > timeout:
            raise RenderFailed(f"waited {timeout:.0f}s for {what} and it never happened")
        time.sleep(interval)


def _wait_display(env: dict[str, str], child: Child, sandbox: Sandbox) -> float:
    """Wait for the X server to answer a question, or say why it never did."""
    start = time.monotonic()
    while time.monotonic() - start < START_TIMEOUT:
        if _display_answers(env):
            return (time.monotonic() - start) * 1000.0
        if not child.alive():
            raise RenderFailed(f"the X server exited: {sandbox.log_tail('xvfb') or 'no reason printed'}")
        time.sleep(0.04)
    raise RenderFailed(
        f"the X server never accepted a connection in {START_TIMEOUT:.0f}s "
        f"({sandbox.log_tail('xvfb') or 'no reason printed'})"
    )


def _free_display(skip: list[str] | None = None, first: int = 90, last: int = 199) -> str:
    """A display number nothing is using, as far as the server itself knows.

    A lock file or a socket left behind by a server that was killed makes a
    display look busy forever, so each candidate number is also asked whether
    anything answers on it. Only numbers from :90 up are considered: the user's
    own session is on a low one, and a render has no business connecting to it.
    """
    skip = set(skip or [])
    for number in range(first, last):
        display = f":{number}"
        if display in skip:
            continue
        if _display_answers({**os.environ, "DISPLAY": display}):
            continue
        _clear_stale_display(number)
        return display
    raise RenderFailed(f"no free X display number between :{first} and :{last}")


def _clear_stale_display(number: int) -> None:
    """Remove the lock and socket a killed server left behind.

    A server that was killed rather than asked to stop leaves ``/tmp/.X<n>-lock``
    and its socket, and Xvfb then refuses that display for good: after a hundred
    renders a machine would have no display numbers left. The lock is only
    removed once nothing answers on the display and the process it names is
    gone, so a live server's lock is never touched.
    """
    lock = Path(f"/tmp/.X{number}-lock")
    socket = Path(f"/tmp/.X11-unix/X{number}")
    if lock.exists():
        try:
            pid = int(lock.read_text(encoding="utf-8", errors="replace").split()[0])
        except (OSError, ValueError, IndexError):
            pid = 0
        if pid:
            try:
                os.kill(pid, 0)
                return  # the owner is still there: not ours to clear
            except ProcessLookupError:
                pass
            except PermissionError:
                return
        lock.unlink(missing_ok=True)
    socket.unlink(missing_ok=True)


def _start_xvfb(
    sandbox: "Sandbox", screen: tuple[int, int], children: list["Child"], attempts: int = 3
) -> tuple[str, "Child", float]:
    """Start a private X server, moving on if one display will not have us."""
    tried: list[str] = []
    for _attempt in range(attempts):
        display = _free_display(tried)
        tried.append(display)
        env = sandbox.env(display)
        child = _spawn(
            "Xvfb",
            ["Xvfb", display, "-screen", "0", f"{screen[0]}x{screen[1]}x24", "-nolisten", "tcp"],
            env=env,
            log=sandbox.log_path("xvfb"),
        )
        children.append(child)
        try:
            return display, child, _wait_display(env, child, sandbox)
        except RenderFailed:
            child.stop()
            children.remove(child)
    raise RenderFailed(f"no private X server would start on {', '.join(tried)}")


def _start_i3(sandbox: Sandbox, env: dict[str, str], children: list[Child], binary: str) -> float:
    """Start i3, and give it a second chance at the connection.

    A private Xvfb occasionally refuses the first client that arrives while it
    is still coming up, and i3 exits on that refusal with "Cannot open
    display". It was seen in about one render in three on the machine this was
    built on, always at the same point, and a second start on the same server
    always worked. The retry is invisible when it works and the second failure
    is reported with i3's own words.
    """
    last = ""
    for attempt in range(2):
        child = _spawn(
            "i3", [binary, "-c", str(sandbox.home / ".config/i3/config")], env=env, log=sandbox.log_path("i3")
        )
        children.append(child)
        try:
            return _wait_i3(env, child, sandbox)
        except RenderFailed as error:
            last = str(error)
            child.stop()
            children.remove(child)
            time.sleep(0.2 * (attempt + 1))
    raise RenderFailed(last)


def _wait_i3(env: dict[str, str], child: Child, sandbox: Sandbox) -> float:
    """Wait for i3 to answer on its socket, or say why it never did."""
    start = time.monotonic()
    while time.monotonic() - start < START_TIMEOUT:
        if _run(["i3-msg", "-t", "get_version"], env=env, timeout=5).returncode == 0:
            return (time.monotonic() - start) * 1000.0
        if not child.alive():
            raise RenderFailed(
                f"i3 exited on display {env.get('DISPLAY')}: "
                f"{sandbox.log_tail('i3') or 'no reason printed'}"
            )
        time.sleep(0.04)
    raise RenderFailed(
        f"i3 never answered on its socket on display {env.get('DISPLAY')} "
        f"({sandbox.log_tail('i3') or 'no reason printed'})"
    )


def _windows(env: dict[str, str], detection: Detection) -> set[str]:
    """Every window name and class on the server, lowercased.

    ``xwininfo`` prints the whole tree in one go, which is the cheapest way to
    answer "is that window there yet"; ``xdotool`` is the fallback, one probe at
    a time; neither is an empty set, which turns the window waits into settle
    only waits and says so in the strip.
    """
    names: set[str] = set()
    if shutil.which("xwininfo"):
        result = _run(["xwininfo", "-root", "-tree"], env=env, timeout=10)
        for line in (result.stdout or "").splitlines():
            if '"' in line:
                names.add(line.strip().lower())
    elif detection.has("xdotool"):
        for probe in ("polybar", "Dunst", "rofi", "XTerm", "Xclock", "Xmessage", "Gtk3"):
            result = _run(["xdotool", "search", "--class", probe], env=env, timeout=5)
            if result.returncode == 0 and result.stdout.strip():
                names.add(probe.lower())
    return names


def _display_answers(env: dict[str, str]) -> bool:
    """Whether the X server is accepting connections, not merely started.

    Xvfb creates its socket a moment before it listens on it, and a client that
    connects in that window gets a refused connection and prints "cannot open
    display", which reads like a missing server rather than a race. Asking the
    server a question is the check that has an answer either way.
    """
    for argv in (["xwininfo", "-root"], ["xdotool", "getdisplaygeometry"]):
        if shutil.which(argv[0]) is None:
            continue
        if _run(argv, env=env, timeout=5).returncode == 0:
            return True
    return False


def _window_present(name: str, env: dict[str, str], detection: Detection) -> bool:
    """Is a window with this class or title on the server?

    i3's own tree is asked first, because it is the window manager's answer and
    needs no extra program; the server-wide list is asked second, for the
    windows i3 does not manage (the bar, the notifier, the launcher).
    """
    if _managed_windows(env).get(name.lower()):
        return True
    return any(name.lower() in line for line in _windows(env, detection))


def _managed_windows(env: dict[str, str]) -> dict[str, str]:
    """``class -> title`` for every window i3 is managing, from i3 itself."""
    result = _run(["i3-msg", "-t", "get_tree"], env=env, timeout=5)
    if result.returncode != 0:
        return {}
    import json

    try:
        tree = json.loads(result.stdout)
    except json.JSONDecodeError:
        return {}
    out: dict[str, str] = {}

    def walk(node: dict) -> None:
        props = node.get("window_properties") or {}
        if node.get("window"):
            name = (props.get("class") or "").lower()
            if name:
                out[name] = props.get("title") or node.get("name") or ""
            title = (node.get("name") or "").lower()
            if title:
                out.setdefault(title, title)
        for child in node.get("nodes", []) + node.get("floating_nodes", []):
            walk(child)

    walk(tree)
    return out


# -- the candidate's config, as the harness feeds it to i3 ------------------


def harness_i3_config(candidate: Candidate) -> tuple[str, tuple[str, ...]]:
    """The candidate's i3 config with the harness's placement rules added.

    The candidate's own ``exec`` lines are dropped: a candidate is data, and a
    picture is not a reason to run it. Everything else is kept byte for byte,
    including the comments, because a config the renderer quietly rewrites is a
    picture of something nobody can find in the file.
    """
    kept: list[str] = []
    dropped: list[str] = []
    for line in candidate.text("i3").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and stripped.startswith(
            ("exec ", "exec_always ")
        ):
            dropped.append(stripped)
            continue
        kept.append(line)
    rules = [
        "",
        "# ---- preview harness: placement for the fixed window set, not a candidate ----",
        'for_window [class="(?i)xterm"] border normal',
        'for_window [class="(?i)xclock"] floating enable, move position 60 px 820 px',
        'for_window [class="(?i)xmessage"] floating enable, move position 420 px 300 px',
        'for_window [class="(?i)gtk3-widget-factory"] floating enable, resize set 640 px 420 px, move position 1120 px 300 px',
        "",
    ]
    return "\n".join(kept + rules), tuple(dropped)


# -- the render ------------------------------------------------------------


def render_candidate(
    candidate: Candidate | str | Path,
    *,
    out_dir: str | Path | None = None,
    screen: tuple[int, int] = SCREEN,
    settle: float = SETTLE_SECONDS,
    keep_sandbox: bool = False,
    detection: Detection | None = None,
    env: dict[str, str] | None = None,
) -> RenderResult:
    """Render one candidate and write its picture and sidecar."""
    cand = candidate if isinstance(candidate, Candidate) else Candidate.load(candidate)
    det = detection or detect(
        fonts=cand.named_fonts(),
        themes=cand.named_themes(),
        env=env,
    )
    if not det.ok:
        raise RenderUnavailable("; ".join(det.blockers()))

    target_dir = Path(out_dir) if out_dir is not None else renders_dir()
    target_dir.mkdir(parents=True, exist_ok=True)

    checks = cand.validate(i3_bin=det.tool("i3").path)
    lines: list[Line] = []
    for tool, verdict in checks.items():
        for complaint in verdict.warnings:
            if "converted configuration" in complaint:
                # i3 decides v4 from a marker line; a config without one is
                # converted at startup, and the picture would show the converted
                # file rather than the one in the directory.
                lines.append(
                    Line(BAD, "i3 converted this candidate from v3 to v4: add '# i3 config file (v4)' to it, or the picture is of another config")
                )
                continue
            lines.append(Line(WARN, f"{tool}: {complaint}"))
        if not verdict.ok:
            if tool == "picom":
                # picom's gate starts a real compositor, and the harness has no
                # display yet when it runs, so it is the render itself that
                # decides. A failure here is about this machine, not the file.
                lines.append(
                    Line(
                        WARN,
                        f"picom's own check could not run before the render ({verdict.message}); "
                        "the render below is the real check",
                    )
                )
            else:
                lines.append(Line(BAD, f"{tool} rejected the config ({verdict.checked_by}): {verdict.message}"))

    sandbox = Sandbox.create()
    timings: dict[str, float] = {}
    started = time.monotonic()
    children: list[Child] = []
    display = ""
    xvfb: Child | None = None
    try:
        i3_text, dropped = harness_i3_config(cand)
        if dropped:
            lines.append(
                Line(
                    NOTE,
                    f"{len(dropped)} exec line(s) in the candidate were not run: the harness "
                    "starts its own window set, and a candidate is data, not a script",
                )
            )
        sandbox.write(".config/i3/config", i3_text)
        if cand.has("picom"):
            sandbox.write(".config/picom/picom.conf", cand.text("picom"))
        if cand.has("polybar"):
            sandbox.write(".config/polybar/config.ini", cand.text("polybar"))
        if cand.has("dunst"):
            dunst_text, moved = _notification_placement(cand.text("dunst"), det)
            sandbox.write(".config/dunst/dunstrc", dunst_text)
            if moved:
                lines.append(Line(WARN, moved))
        if cand.has("rofi"):
            sandbox.write(".config/rofi/config.rasi", cand.text("rofi"))
        if cand.has("gtk"):
            sandbox.write(".config/gtk-3.0/settings.ini", cand.text("gtk"))

        backdrop = make_backdrop(sandbox.root / "backdrop.png", screen)

        # 1. the X server
        display, xvfb, xvfb_ms = _start_xvfb(sandbox, screen, children)
        child_env = sandbox.env(display)
        timings["xvfb_ms"] = xvfb_ms

        # 1b. a session bus of our own, so nothing the render starts can reach
        # the user's bus and dunst has something to receive notifications on.
        if det.has("dbus-daemon"):
            children.append(
                _spawn(
                    "dbus",
                    [det.tool("dbus-daemon").path or "dbus-daemon", "--session", "--nofork", "--print-address=1"],
                    env=child_env,
                    log=sandbox.log_path("dbus"),
                )
            )
            try:
                address = _wait(
                    "a private session bus",
                    lambda: sandbox.log_tail("dbus") if sandbox.log_tail("dbus").startswith("unix:") else "",
                    timeout=5,
                )
                child_env["DBUS_SESSION_BUS_ADDRESS"] = sandbox.log_tail("dbus")
                timings["dbus_ms"] = address
            except RenderFailed:
                lines.append(Line(WARN, "no private session bus started, so the notification may not arrive"))

        # 3. i3
        if not _display_answers(child_env):
            raise RenderFailed(f"the X server on {display} stopped answering before i3 could start")
        timings["i3_ms"] = _start_i3(sandbox, child_env, children, det.tool("i3").path or "i3")

        # 4. the compositor
        if det.has("picom") and cand.has("picom"):
            timings["picom_ms"] = _start_picom(cand, det, sandbox, child_env, children, lines)
        elif not det.has("picom"):
            lines.append(Line(WARN, "missing: picom is not installed, so there are no shadows, no rounded corners and no transparency in this picture"))
        else:
            lines.append(Line(NOTE, "this candidate ships no picom config, so there is no compositor in the picture"))

        # 4b. the backdrop. It goes on after the compositor, not before: a
        # compositor takes the root window over when it starts, and a wallpaper
        # set before that is a wallpaper nobody sees.
        setter = "feh" if det.has("feh") else "xsetroot"
        if det.has("feh"):
            proc = _run(["feh", "--no-fehbg", "--bg-fill", str(backdrop)], env=child_env)
        else:
            proc = _run(["xsetroot", "-solid", "#1e1e2e"], env=child_env)
            lines.append(
                Line(
                    WARN,
                    "no wallpaper setter installed (feh): the backdrop is one flat colour, so "
                    "blur and transparency have less to work with",
                )
            )
        if proc.returncode != 0:
            lines.append(Line(WARN, f"{setter} could not set the backdrop: {proc.stderr.strip()[:120]}"))

        # 5. the bar
        if det.has("polybar") and cand.has("polybar"):
            section = cand.bar_section()
            if section is None:
                lines.append(Line(WARN, "the polybar config has no [bar/...] section, so no bar is shown"))
            else:
                # polybar takes the name, not the section: [bar/main] is run as
                # `polybar main`, and `polybar bar/main` looks for [bar/bar/main].
                name = section.split("/", 1)[1]
                children.append(
                    _spawn(
                        "polybar",
                        [det.tool("polybar").path or "polybar", "-c", str(sandbox.home / ".config/polybar/config.ini"), name],
                        env=child_env,
                        log=sandbox.log_path("polybar"),
                    )
                )
                timings["polybar_ms"] = _wait("the bar's window", lambda: _window_present("polybar", child_env, det))
                if not children[-1].alive():
                    lines.append(Line(BAD, f"polybar exited: {sandbox.log_tail('polybar')}"))
        elif not det.has("polybar"):
            lines.append(Line(WARN, "missing: polybar is not installed, so the picture has no bar"))

        # 6. the notifier
        if det.has("dunst") and cand.has("dunst"):
            children.append(
                _spawn(
                    "dunst",
                    [det.tool("dunst").path or "dunst", "-config", str(sandbox.home / ".config/dunst/dunstrc")],
                    env=child_env,
                    log=sandbox.log_path("dunst"),
                )
            )
            sender = "dunstify" if det.has("dunstify") else "notify-send" if det.has("notify-send") else ""
            if sender:
                time.sleep(0.25)
                _run([sender, "-u", "normal", NOTIFICATION_SUMMARY, NOTIFICATION_BODY], env=child_env, timeout=5)
                timings["dunst_ms"] = _wait("the notification window", lambda: _window_present("dunst", child_env, det))
            if not children[-1].alive():
                lines.append(Line(BAD, f"dunst exited: {sandbox.log_tail('dunst')}"))
        elif not det.has("dunst"):
            lines.append(Line(WARN, "missing: dunst is not installed, so the picture has no notification"))

        # 7. the fixed window set
        timings["windows_ms"] = _start_windows(
            det, sandbox, child_env, children, lines, cand
        )

        # 8. the launcher, over the layout
        if det.has("rofi"):
            theme = sandbox.home / ".config/rofi/config.rasi"
            # Where the launcher sits is the harness's decision, not a look's: it
            # goes in the lower middle third, smaller than its own default, so
            # the two terminal frames and the focused border stay in the picture
            # with the launcher open over them.
            placement = (
                "window { location: \"south\"; anchor: \"south\"; width: 560; "
                "x-offset: -150; y-offset: 120; }"
            )
            argv = [
                det.tool("rofi").path or "rofi",
                "-show",
                "run",
                "-filter",
                "",
                "-theme-str",
                placement,
            ]
            if theme.is_file():
                argv += ["-theme", str(theme)]
                lines.append(Line(NOTE, "rofi is drawn with this candidate's theme; where it sits and how wide it is are the harness's"))
            else:
                lines.append(Line(NOTE, "rofi is drawn with its own default theme: this candidate ships no rofi theme"))
            children.append(_spawn("rofi", argv, env=child_env, log=sandbox.log_path("rofi")))
            try:
                _wait("the launcher's window", lambda: _window_present("rofi", child_env, det), timeout=8)
            except RenderFailed:
                lines.append(Line(WARN, "the launcher's window never appeared, so rofi is not in the picture"))
        else:
            lines.append(Line(WARN, "missing: rofi is not installed, so the picture has no launcher"))

        # 9. settle, ask every window to draw itself again, then capture. The
        # window tree is written beside the logs: a picture that is missing
        # something is much easier to read back with the list of windows that
        # were actually on the screen.
        time.sleep(settle)
        # A client that paints once when it maps and never again stays blank in
        # the picture if the compositor missed that first paint: picom
        # composites on damage, and there is no second damage to composite. An
        # expose to every window is that second chance, and it changes nothing
        # in the picture, because the client draws the same thing again. It does
        # not always take, so the capture below is checked rather than trusted.
        if _repaint(child_env):
            time.sleep(REPAINT_SECONDS)
        tree = _run(["xwininfo", "-root", "-tree"], env=child_env, timeout=10)
        write_text_atomic(sandbox.root / "windows.txt", tree.stdout or "")
        shot = sandbox.root / "capture.png"
        started_capture = time.monotonic()
        tool = _capture(shot, child_env, det)
        timings["capture_ms"] = (time.monotonic() - started_capture) * 1000.0

        # 10. what the picture could not show
        lines.extend(
            _left_out(cand, det, sandbox, screen, setter, tool, children)
        )
        if not any(line.level in (WARN, BAD) for line in lines):
            lines.append(Line(OK, "every component this candidate names is present on this machine"))

        image_path = target_dir / f"{cand.name}.png"
        inset = cand.wallpaper()
        strip = annotate(
            shot,
            image_path,
            title="ANNOTATION STRIP - drawn by i3paw, not part of the desktop",
            lines=tuple(lines),
            caption=f"renderer {RENDERER_VERSION}  ·  {screen[0]}x{screen[1]}  ·  i3 {det.version('i3') or 'unknown'}",
            inset=inset,
            inset_label=f"the candidate's wallpaper: {inset.name}" if inset else "",
        )
        timings["annotate_ms"] = 0.0
        timings["strip_px"] = float(strip)

        fonts = {family: (answer if installed else f"not installed; fc-match says {answer}")
                 for family, (installed, answer) in det.fonts.items()}
        tools = {
            name: det.tool(name).version or ("installed" if det.has(name) else "missing")
            for name in ("i3", "picom", "polybar", "dunst", "rofi", "scrot", "Xvfb", "xdotool")
        }
        tools["gtk"] = det.gtk_version or "unknown"
        tools["capture"] = tool
        tools["wallpaper setter"] = setter
        timings["total"] = (time.monotonic() - started) * 1000.0

        record = sidecar_module.build(
            candidate_name=cand.name,
            candidate_sha256=cand.sha256(),
            renderer_version=RENDERER_VERSION,
            image_path=image_path,
            screen=screen,
            tools=tools,
            fonts=fonts,
            annotations=tuple(line.text for line in lines),
            timings_ms=timings,
            nondeterminism=cand.nondeterminism(),
            renderer_source_sha256=renderer_source_sha256(),
        )
        sidecar_path = record.write(target_dir / f"{cand.name}.json")

        return RenderResult(
            candidate=cand.name,
            image=image_path,
            sidecar_path=sidecar_path,
            sidecar=record,
            annotations=tuple(lines),
            timings_ms=timings,
            sandbox=sandbox.root if keep_sandbox else None,
            logs={child.name: child.log for child in children},
        )
    finally:
        for child in reversed(children):
            child.stop()
        if not keep_sandbox:
            sandbox.remove()


def _start_picom(cand, det, sandbox, child_env, children, lines) -> float:
    """Start the compositor, and find out what it could actually give us.

    Readiness is the compositor's own window on the root window, not the
    process being alive: picom is alive for a moment before it either composites
    or gives up, and a picture taken in that moment has no shadows in it. picom
    does not claim a property to ask about, so the window it creates is the
    thing to wait for.
    """
    binary = det.tool("picom").path or "picom"
    config = str(sandbox.home / ".config/picom/picom.conf")
    asked_glx = "glx" in cand.text("picom")
    argv = [binary, "--config", config, "--log-level=info"]
    version = det.version("picom")
    if version.startswith(("v9", "9.")):
        # picom 9 needs this for corner-radius and the kawase blur methods; the
        # candidate asks for both, so leaving it off would show a look that is
        # not the one in the file.
        argv.append("--experimental-backends")
    children.append(_spawn("picom", argv, env=child_env, log=sandbox.log_path("picom")))
    elapsed = _wait(
        "the compositor to put its window on the root window",
        lambda: _compositor_up(child_env) or not children[-1].alive(),
        timeout=START_TIMEOUT,
    )
    if _compositor_up(child_env):
        backend = _picom_backend(sandbox) or ("glx" if asked_glx else "xrender")
        if "blur-background" in cand.text("picom") and backend != "glx":
            lines.append(
                Line(
                    WARN,
                    f"blur is configured but the compositor is running the {backend} backend, "
                    "which cannot blur: this machine gave it no GL",
                )
            )
        return elapsed

    # The compositor gave up. Most often that is a backend this machine cannot
    # give it, and the candidate is not wrong to ask: run the same config with
    # the backend that always works, and say in the picture what changed.
    first = sandbox.log_tail("picom")
    fallback = [binary, "--config", config, "--backend", "xrender", "--log-level=info"]
    if version.startswith(("v9", "9.")):
        fallback.append("--experimental-backends")
    children.append(_spawn("picom-xrender", fallback, env=child_env, log=sandbox.log_path("picom-xrender")))
    elapsed += _wait(
        "the compositor on the fallback backend",
        lambda: _compositor_up(child_env) or not children[-1].alive(),
        timeout=START_TIMEOUT,
    )
    if _compositor_up(child_env):
        lines.append(
            Line(
                WARN,
                "picom could not start with the candidate's backend on this machine "
                f"({first or 'no reason printed'}), so it ran with xrender: no blur, and the "
                "corners and shadows are xrender's approximation",
            )
        )
    else:
        lines.append(Line(BAD, f"picom exited: {first or sandbox.log_tail('picom-xrender') or 'no reason printed'}"))
    return elapsed


def _compositor_up(env: dict[str, str]) -> bool:
    """Whether a compositor has its window on the root window yet.

    picom creates a 1x1 window of class ``picom`` as its overlay; compton and
    forks do the same under their own name. That window existing is the same
    event as the compositor taking over the screen.
    """
    result = _run(["xwininfo", "-root", "-children"], env=env, timeout=5)
    for line in (result.stdout or "").splitlines():
        low = line.lower()
        if '"picom"' in low or '"compton"' in low:
            return True
    return False


def _picom_backend(sandbox: Sandbox) -> str:
    """The backend picom says it chose, when it says anything at all.

    picom 9 is silent about it at info level and later versions print a line, so
    this is a bonus rather than the answer: the answer is whether the compositor
    got GL, which its own survival already tells us.
    """
    for name in ("picom", "picom-xrender"):
        for line in _log_lines(sandbox, name):
            low = line.lower()
            if "backend:" in low:
                return low.split("backend:", 1)[1].strip().split()[0].strip(",.;")
    return ""


#: alacritty's colour names, in the order a terminal numbers them: the eight
#: normal colours are 0-7 and the eight bright ones are 8-15.
TERM_COLOUR_ORDER = (
    "black", "red", "green", "yellow", "blue", "magenta", "cyan", "white",
)


def terminal_palette(cand) -> dict[str, str]:
    """The terminal colours a candidate's alacritty file names, by xterm name.

    alacritty keeps them in TOML sections; this reads the three the picture
    needs and writes nothing. A candidate with no terminal file, or one that
    names no colours, gives an empty mapping and the terminal keeps the
    harness's neutral greys, which the strip says out loud.
    """
    if not cand.has("terminal"):
        return {}
    colours: dict[str, str] = {}
    section = ""
    for line in cand.text("terminal").splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped.strip("[]").strip()
            continue
        if "=" not in stripped or stripped.startswith("#"):
            continue
        key, _, rest = stripped.partition("=")
        rest = rest.strip()
        if '"' in rest:
            value = rest.split('"')[1].strip()
        else:
            value = rest.split("#")[0].strip()
        if not value.startswith("#"):
            continue
        colours[f"{section}.{key.strip()}"] = value
    out: dict[str, str] = {}
    background = colours.get("colors.primary.background")
    foreground = colours.get("colors.primary.foreground")
    if background:
        out["background"] = background
    if foreground:
        out["foreground"] = foreground
    for index, name in enumerate(TERM_COLOUR_ORDER):
        normal = colours.get(f"colors.normal.{name}")
        bright = colours.get(f"colors.bright.{name}")
        if normal:
            out[f"color{index}"] = normal
        if bright:
            out[f"color{index + 8}"] = bright
    return out


def _start_windows(det: Detection, sandbox: Sandbox, child_env, children, lines, cand=None) -> float:
    """The fixed set: two tiled terminals, a floating clock, a dialog, GTK.

    One window at a time, each waited for before the next one starts. i3 tiles
    in the order windows map, so starting both terminals at once left the two
    halves of the picture in whichever order the two processes happened to win
    the race, and two renders of the same look could differ for a reason nobody
    could see in the picture.
    """
    started = time.monotonic()
    terminal = det.terminal or "xterm"
    palette = terminal_palette(cand) if cand is not None else {}
    colour_args: list[str] = []
    for name, value in sorted(palette.items()):
        if name == "background":
            colour_args += ["-bg", value]
        elif name == "foreground":
            colour_args += ["-fg", value]
        else:
            colour_args += ["-xrm", f"XTerm*{name}: {value}"]
    if not palette:
        colour_args = ["-bg", NEUTRAL_BACKGROUND, "-fg", NEUTRAL_FOREGROUND]

    spawn_args = {
        "xterm": lambda title, text: [
            det.tool(terminal).path or terminal,
            "-T",
            title,
            *colour_args,
            "-e",
            "sh",
            "-c",
            f"printf '%s\\n' \"$PREVIEW_TEXT\"; sleep 600",
        ],
        "alacritty": lambda title, text: [
            det.tool(terminal).path or terminal,
            "-t",
            title,
            "-e",
            "sh",
            "-c",
            f"printf '%s\\n' \"$PREVIEW_TEXT\"; sleep 600",
        ],
    }
    build = spawn_args.get(terminal)
    if build is None:
        build = spawn_args["xterm"]

    def place(label: str, needle: str, argv: list[str], env: dict[str, str], smallest: int = 0) -> None:
        # gtk3-widget-factory maps a 10x10 helper window first and its real
        # window a moment later, so a wait for "a window with this class" is
        # satisfied by something nobody can see. The GTK window is waited for at
        # a size, because the size is the thing that makes it visible.
        children.append(_spawn(label, argv, env=env, log=sandbox.log_path(label)))
        _wait(
            f"a window matching {needle}",
            lambda: _window_bigger_than(needle, smallest, child_env, det),
            timeout=START_TIMEOUT,
        )

    for title, text in (("editor", EDITOR_TEXT), ("shell", SHELL_TEXT)):
        env = dict(child_env)
        env["PREVIEW_TEXT"] = text
        place(f"{terminal}-{title}", title, build(title, text), env)

    if det.has("xclock"):
        place(
            "xclock",
            "xclock",
            [det.tool("xclock").path or "xclock", "-geometry", "200x200", "-bg", NEUTRAL_BACKGROUND, "-fg", NEUTRAL_FOREGROUND, "-hd", "#f38ba8"],
            child_env,
        )
    else:
        lines.append(Line(WARN, "missing: xclock is not installed, so the picture has no floating window"))

    if det.has("xmessage"):
        place(
            "xmessage",
            "xmessage",
            [
                det.tool("xmessage").path or "xmessage",
                "-name",
                "preview-dialog",
                "-title",
                "Save changes?",
                "-buttons",
                "Cancel:1,Discard:2,Save:0",
                "-bg",
                NEUTRAL_BACKGROUND,
                "-fg",
                NEUTRAL_FOREGROUND,
                DIALOG_TEXT,
            ],
            child_env,
        )
    else:
        lines.append(Line(WARN, "missing: xmessage is not installed, so the picture has no dialog"))

    if det.has("gtk3-widget-factory"):
        place(
            "gtk3-widget-factory",
            "gtk3",
            [det.tool("gtk3-widget-factory").path or "gtk3-widget-factory"],
            child_env,
            smallest=300,
        )
    return (time.monotonic() - started) * 1000.0


def _window_bigger_than(needle: str, smallest: int, env: dict[str, str], detection: Detection) -> bool:
    """Is there a window matching this name, at least this many pixels a side?"""
    if smallest <= 0:
        return _window_present(needle, env, detection)
    result = _run(["xwininfo", "-root", "-tree"], env=env, timeout=10)
    for line in (result.stdout or "").splitlines():
        if needle.lower() not in line.lower():
            continue
        for token in line.split():
            match = re.match(r"^(\d+)x(\d+)\+", token)
            if match and int(match.group(1)) >= smallest and int(match.group(2)) >= smallest:
                return True
    return _managed_windows(env).get(needle.lower(), "") != "" and smallest <= 0


def _repaint(env: dict[str, str]) -> bool:
    """Ask every window on the screen to draw itself again.

    Returns whether anything could be asked: xrefresh is the one tool here that
    sends the expose, and a machine without it gets the picture as it stands.
    """
    try:
        return _run(["xrefresh"], env=env, timeout=10).returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


def _capture(dest: Path, env: dict[str, str], det: Detection) -> str:
    """Capture the screen, with whatever is installed to do it."""
    attempts: list[tuple[str, list[str]]] = []
    if det.has("scrot"):
        attempts.append(("scrot", [det.tool("scrot").path or "scrot", "-o", str(dest)]))
    if det.has("import"):
        attempts.append(("import", [det.tool("import").path or "import", "-window", "root", str(dest)]))
    if not attempts:
        raise RenderFailed("nothing to capture the screen with: scrot and ImageMagick's import are both missing")
    for name, argv in attempts:
        proc = _run(argv, env=env, timeout=30)
        if proc.returncode == 0 and dest.is_file() and dest.stat().st_size:
            return name
    raise RenderFailed(f"the screen could not be captured with {', '.join(n for n, _ in attempts)}")


def _left_out(cand: Candidate, det: Detection, sandbox: Sandbox, screen, setter, capture_tool, children) -> list[Line]:
    """Everything the picture is not showing, in the words the strip uses."""
    out: list[Line] = []

    for family, (installed, answer) in det.fonts.items():
        if not installed:
            out.append(Line(WARN, f"missing font: {family} is not installed; fc-match would draw {answer or 'something else'} instead"))
    for (kind, name), installed in det.themes.items():
        if not installed:
            instead = THEME_FALLBACK.get(kind, "nothing in the picture uses it")
            out.append(Line(WARN, f"missing {kind} theme: {name} is not installed here, so {instead}"))

    # What the look asked for and this machine could not give it. A candidate
    # records only what was written, so without this the strip would name the
    # fallback and never the theme the look actually names.
    for kind, name in cand.skipped_assets():
        instead = THEME_FALLBACK.get(kind, "nothing in the picture uses it")
        out.append(Line(WARN, f"the look asks for the {kind} theme {name}, which is not installed here, so {instead}"))

    if not det.has("gtk3-widget-factory"):
        out.append(Line(WARN, "no GTK3 window in the picture: gtk3-widget-factory is not installed, so the GTK half of a look is unchecked"))
    if not det.has("gtk4-widget-factory"):
        out.append(Line(NOTE, "no GTK4 or libadwaita window in the picture: none is installed to put there"))

    picom_text = cand.text("picom")
    invisible = [
        name
        for name, words in (
            ("fading", "fading = true" in picom_text or "fade-in-step" in picom_text),
            ("animations", "animations = true" in picom_text),
            ("blur", "blur-background = true" in picom_text),
        )
        if words
    ]
    if invisible:
        out.append(Line(NOTE, f"{', '.join(invisible)} are configured but a still cannot show them"))
    if not det.has("xdotool") and not shutil.which("xwininfo"):
        out.append(Line(WARN, "neither xdotool nor xwininfo is installed, so the render waited on a fixed delay instead of on the windows"))

    nagbar = sandbox.log_path("i3-nagbar")
    if nagbar.is_file() and nagbar.stat().st_size:
        out.append(Line(WARN, "i3 wanted to raise a nagbar about the config; the complaint is in the sidecar, not over the picture"))

    # A daemon that runs but complains is the normal case for an older version
    # on this machine than the candidate was written for, and the setting it
    # does not read is exactly what the picture is missing.
    ignored = [
        line.strip()
        for line in _log_lines(sandbox, "dunst")
        if "unknown setting" in line.lower() or "ignoring" in line.lower()
    ]
    if ignored:
        out.append(
            Line(
                WARN,
                f"dunst on this machine ignores {len(ignored)} setting(s) the candidate sets, "
                f"so they are not in the picture: {ignored[0][:90]}",
            )
        )
    complaints = [
        line.strip()
        for line in _log_lines(sandbox, "polybar")
        if ("error" in line.lower() or "warn" in line.lower())
        and "no monitor specified" not in line.lower()
    ]
    if complaints:
        out.append(Line(WARN, f"polybar complained: {complaints[0][:110]}"))

    out.append(
        Line(
            NOTE,
            "the window contents are the harness's own sample text: a candidate styles the "
            "frames, the bar, the notifier and the terminal's colours, not the programs inside "
            "them",
        )
    )
    out.append(Line(NOTE, f"one {screen[0]}x{screen[1]} screen: multi-monitor layouts and his own wallpaper are not shown"))
    out.append(Line(NOTE, f"captured with {capture_tool}; the backdrop was set with {setter}"))
    return out


def _notification_placement(text: str, detection: Detection) -> tuple[str, str]:
    """Move the test notification off the bar on a dunst that has no origin.

    dunst 1.5 draws every notification across the top of the screen whatever the
    config says, and the bar lives there, so a still made with it hides the part
    of a look that changes most. 1.5 takes no origin and no offset pair: its
    geometry is the X11 form, "WxH-X-Y", where the negatives count from the right
    and bottom edges. So the render's own copy is moved to the bottom-right
    corner, and the candidate keeps the values the app would really write: this
    is the render adapting to the dunst it has, not the look changing.
    """
    if "origin" not in text:
        return text, ""
    version = detection.version("dunst")
    digits = [
        part
        for part in version.replace("(", " ").replace(")", " ").split()
        if part[:1].isdigit()
    ]
    if not digits or float(".".join(digits[0].split(".")[:2])) >= 1.6:
        return text, ""
    width = height = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("width"):
            found = re.findall(r"\d+", stripped)
            width = found[0] if found else None
        elif stripped.startswith("height"):
            found = re.findall(r"\d+", stripped)
            height = found[0] if found else None
    geometry = f'geometry = "{width or 320}x{height or 120}-12-12"'
    kept: list[str] = []
    placed = False
    for line in text.splitlines(True):
        stripped = line.strip()
        if stripped.startswith(("origin", "offset", "width", "height", "geometry")):
            if not placed:
                kept.append(geometry + "\n")
                placed = True
            continue
        kept.append(line)
    if not placed:
        kept.append(geometry + "\n")
    note = (
        f"dunst {digits[0]} has no origin setting, so the notification is drawn bottom-right by "
        "an X11 geometry string rather than where the candidate puts it: otherwise it covers the bar"
    )
    return "".join(kept), note


def _log_lines(sandbox: Sandbox, name: str) -> list[str]:
    path = sandbox.log_path(name)
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def render_all(
    *,
    candidates: Path | None = None,
    renders: Path | None = None,
    screen: tuple[int, int] = SCREEN,
    settle: float = SETTLE_SECONDS,
) -> list[RenderResult]:
    """Render every candidate in a directory, one after another."""
    found = discover_candidates(candidates or candidates_dir())
    if not found:
        raise RenderFailed(f"no candidate directories under {candidates or candidates_dir()}")
    return [render_candidate(c, out_dir=renders or renders_dir(), screen=screen, settle=settle) for c in found]
