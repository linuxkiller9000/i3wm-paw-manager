"""What this machine can actually put in the picture, and what it cannot.

A render is only worth looking at if the picture says what was left out, so
everything here is a question with an answer the annotation strip can print:

* is the program installed, and what does it say its version is;
* does this font family resolve to *itself*, or to a fallback nobody asked for
  (``fc-match`` answers happily for a family that is not installed, so the
  answer has to be compared, not just read);
* does the icon, cursor or GTK theme the candidate names exist on this machine;
* which backend did the compositor get, because half of picom's effects need a
  GL one.

Nothing here changes anything, and nothing here is trusted to be complete: a
missing answer is reported as missing, never filled in with a guess.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

# The component vocabulary belongs to the preset engine (`presets/components.py`).
# This copy is only for the case where that piece of work is not installed: the
# strip has to label what is missing either way. tests/test_render_components.py
# fails if the two disagree once both are present.
FALLBACK_COMPONENT_LABELS: dict[str, str] = {
    "i3": "The window manager",
    "picom": "The compositor",
    "polybar": "The bar",
    "dunst": "Notifications",
    "rofi": "The launcher",
    "terminal": "The terminal",
    "gtk": "GTK applications",
    "icons": "Icon themes",
    "cursors": "Cursor themes",
    "wallpaper": "The wallpaper",
    "fonts": "Fonts",
}


def component_label(component_id: str) -> str:
    """The name to show for a component, from the preset engine when it is there."""
    try:
        from ..presets.components import label as preset_label
    except Exception:  # the preset engine is a separate piece of work
        return FALLBACK_COMPONENT_LABELS.get(component_id, component_id)
    return preset_label(component_id)


# The flag that makes each program print a version, where it has one. A program
# with no version flag is recorded as present and version-less rather than
# guessed at from a package name.
VERSION_FLAG = {
    "i3": "--version",
    "picom": "--version",
    "polybar": "--version",
    "dunst": "--version",
    "rofi": "-version",
    "scrot": "--version",
    "feh": "--version",
    "xterm": "-version",
    "uxterm": None,
    # A wrapper script: asking it for a version needs a display it does not have
    # yet, so its presence is the whole question.
    "x-terminal-emulator": None,
    "alacritty": "--version",
    "foot": "--version",
    "xdotool": "--version",
    "xwininfo": None,
    "Xvfb": None,
    "xsetroot": None,
    "xclock": None,
    "xmessage": None,
    "gtk3-widget-factory": None,
    "gtk4-widget-factory": None,
    "dunstify": None,
    "notify-send": None,
    "dbus-daemon": None,
    "fc-match": None,
    "import": None,
}

# The programs a render cannot happen without, and what to say when one is gone.
# Everything else is optional: a missing picom means a picture with no shadows,
# and the strip says so, rather than no picture at all.
def required_terminals() -> tuple[str, ...]:
    return ("xterm", "uxterm", "x-terminal-emulator", "alacritty", "foot")


@dataclass(frozen=True)
class Tool:
    name: str
    path: str | None = None
    version: str = ""

    @property
    def present(self) -> bool:
        return self.path is not None

    def describe(self) -> str:
        if not self.present:
            return "missing"
        return self.version or "installed"


@dataclass
class Detection:
    """The answers, and the sentences the strip prints from them."""

    tools: dict[str, Tool] = field(default_factory=dict)
    fonts: dict[str, tuple[bool, str]] = field(default_factory=dict)
    themes: dict[tuple[str, str], bool] = field(default_factory=dict)
    gtk_version: str = ""
    terminal: str | None = None

    # -- questions the harness asks ---------------------------------------
    def tool(self, name: str) -> Tool:
        return self.tools.get(name, Tool(name))

    def has(self, name: str) -> bool:
        return self.tool(name).present

    def version(self, name: str) -> str:
        return self.tool(name).version

    def blockers(self) -> tuple[str, ...]:
        """What stops a render happening at all, in the order to fix it."""
        out: list[str] = []
        if not self.has("Xvfb"):
            out.append("Xvfb is not installed, so there is no X server to draw on")
        if not self.has("i3"):
            out.append("i3 is not installed, so there is no window manager to show")
        if self.terminal is None:
            out.append(
                "no terminal to put in the picture (looked for "
                + ", ".join(required_terminals())
                + ")"
            )
        return tuple(out)

    @property
    def ok(self) -> bool:
        return not self.blockers()

    def font_note(self, family: str) -> str:
        """One line about a family, whether or not it is installed."""
        installed, answer = self.fonts.get(family, (False, ""))
        if installed:
            return f"font {family}: installed"
        if answer:
            return f"font {family}: not installed; fc-match answers {answer}"
        return f"font {family}: not installed; fc-match gave no answer"


# -- the probes ------------------------------------------------------------


def _run(argv: list[str], *, timeout: float = 5.0) -> str:
    """Run a probe and return its first line of output, or an empty string."""
    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    text = (proc.stdout or "") + "\n" + (proc.stderr or "")
    for line in text.splitlines():
        if line.strip():
            return line.strip()
    return ""


def probe_tool(name: str, *, which=shutil.which) -> Tool:
    path = which(name)
    if path is None:
        return Tool(name)
    flag = VERSION_FLAG.get(name, "--version")
    version = _run([path, flag]) if flag else ""
    return Tool(name, path, version)


def font_installed(family: str, *, runner=_run) -> tuple[bool, str]:
    """Does this family resolve to itself?

    ``fc-match`` always answers: ask it for a family nobody has and it hands
    back whatever it considers closest. So the answer is compared with the
    question, and a mismatch is reported with the family that would really be
    used instead.
    """
    answer = runner(["fc-match", "-f", "%{family}", family])
    if not answer:
        return False, ""
    wanted = _fold(family)
    for name in answer.split(","):
        if _fold(name) == wanted:
            return True, answer
    return False, answer


def _fold(name: str) -> str:
    return "".join(name.split()).casefold()


def gtk_version(*, runner=_run) -> str:
    """The GTK3 version, from whichever package database is there."""
    for argv in (
        ["dpkg-query", "-W", "-f=${Version}", "libgtk-3-0"],
        ["rpm", "-q", "--qf", "%{VERSION}", "gtk3"],
        ["pacman", "-Q", "gtk3"],
    ):
        text = runner(argv)
        if text and not text.lower().startswith(("dpkg-query", "package", "error")):
            return text
    return ""


def theme_dirs(kind: str, env: dict[str, str] | None = None) -> list[Path]:
    """Where a theme of this kind would be found."""
    env = dict(os.environ if env is None else env)
    home = Path(env.get("HOME") or "~").expanduser()
    data_home = Path(env.get("XDG_DATA_HOME") or home / ".local/share")
    roots = [data_home]
    for entry in (env.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":"):
        if entry:
            roots.append(Path(entry))
    if kind == "icons":
        return [root / "icons" for root in roots]
    if kind == "gtk":
        return [root / "themes" for root in roots]
    return [root / "icons" for root in roots]


def theme_installed(kind: str, name: str, env: dict[str, str] | None = None) -> bool:
    """Whether a theme directory exists, and looks like a theme of that kind.

    The check is the directory the toolkit reads, not the name in a config: a
    theme name with nothing behind it is exactly the case worth reporting.
    """
    if not name:
        return False
    if kind == "gtk" and name == "Adwaita":
        # GTK3 ships Adwaita compiled in, so there is no directory to find and
        # the window is drawn with it whether or not /usr/share/themes has it.
        return True
    for root in theme_dirs(kind, env):
        folder = root / name
        if not folder.is_dir():
            continue
        if kind == "gtk":
            if (folder / "gtk-3.0").is_dir():
                return True
        elif kind == "cursors":
            if (folder / "cursors").is_dir():
                return True
        elif (folder / "index.theme").is_file() or (folder / "icon-theme.cache").is_file():
            return True
    return False


def detect(
    *,
    fonts: tuple[str, ...] = (),
    themes: tuple[tuple[str, str], ...] = (),
    env: dict[str, str] | None = None,
    which=shutil.which,
    runner=_run,
) -> Detection:
    """Probe the machine once, for the families and themes a candidate names."""
    # The terminals are probed too: the loop below asked whether a terminal was
    # present and got "no" for all five, because only VERSION_FLAG's names were
    # ever looked up, and none of the alternatives was among them.
    wanted = tuple(VERSION_FLAG) + tuple(
        name for name in required_terminals() if name not in VERSION_FLAG
    )
    tools = {name: probe_tool(name, which=which) for name in wanted}
    found = Detection(tools=tools, gtk_version=gtk_version(runner=runner))
    for name in required_terminals():
        if found.has(name):
            found.terminal = name
            break
    for family in fonts:
        found.fonts[family] = font_installed(family, runner=runner)
    for kind, name in themes:
        found.themes[(kind, name)] = theme_installed(kind, name, env)
    return found
