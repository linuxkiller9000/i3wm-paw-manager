"""The wallpaper: which setter is installed, how it is launched, what is on the root.

A wallpaper is not a config key. It is an X property (``_XROOTPMAP_ID``) set by a
program, and the programs that set it on X11 in 2026 are ``feh``, ``xwallpaper``
and ``hsetroot``. ``nitrogen`` is not one of them any more: its last release was
1.6.1 in February 2017, it still needs gtkmm-2, and distributions are removing
it, so planning around it would be planning around a package on its way out.
``swaybg``, ``wbg``, ``hyprpaper`` and ``swww`` are Wayland-only and are not i3
targets.

What each setter can do was read from its own documentation on 8 December 2026,
and the differences are real enough to be worth naming:

* **feh** (``feh(1)``, BACKGROUND SETTING): ``--bg-fill``, ``--bg-scale``,
  ``--bg-max``, ``--bg-tile``, ``--bg-center``. Unless ``--no-fehbg`` is passed it
  also writes ``~/.fehbg``, so the app passes ``--no-fehbg``: a script written by
  a side effect is a second write path, and this app has one. Per monitor it
  takes several files and assigns them **in Xinerama order**, not by name, which
  is why per-output assignment is reported as approximate for feh.
* **xwallpaper** (``xwallpaper(1)``): ``--zoom`` (fill, cropping), ``--stretch``
  (ignore the aspect ratio), ``--maximize`` (fit, with bars), ``--tile``,
  ``--center``, and ``--output NAME`` to address one monitor by name. PNG by
  default, JPEG only when built with it. No solid colour.
* **hsetroot** (``hsetroot(1)``, current): ``--cover`` (cover and crop),
  ``--fill`` (stretched), ``--full`` (fit, maximum aspect), ``--tile``,
  ``--center``, ``--solid COLOUR``, and ``--output NAME``. The 1.0.2 release from
  2016 has ``-fill``, ``-full``, ``-tile``, ``-center`` and ``-solid`` but no
  ``-cover`` and no per-output flag, so the capabilities are read out of the
  binary's own help rather than assumed from the name.

Everything here is detection plus one command; the write itself is this app's own
record of what it set, because the wallpaper lives in the X server and not in a
file the user would want to edit by hand.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Sequence

from ..assets import WALLPAPER, AssetGate, Gap
from ..config.apply import ApplyResult, Step, apply_change, preview
from ..config.atomic import write_bytes_atomic
from ..config.backup import Guard
from ..config.paths import Discovery, xdg_config_home
from ..config.state import FileState, assert_unchanged, capture
from ..parsers.ini import IniDocument, KeyLine, RawLine, SectionLine, parse_ini
from ..schema import appearance as schema
from ..schema.model import validate as validate_setting
from .i3 import Edit, Validation

SECTION = "wallpaper"
OUTPUT_PREFIX = "output."

#: The first record, written when the app has never set a wallpaper here. It is
#: this app's own file, so creating it is the app's business; a GTK settings.ini
#: is not, and is never created.
BASE = (
    "# i3paw: the wallpaper this app set.\n"
    "# The image itself lives in the X root window; this file is the record of\n"
    "# which setter and mode put it there. Edit it here or in the page, not by hand.\n"
    "\n"
    "[wallpaper]\n"
    "setter = \n"
    "mode = fill\n"
    "image = \n"
    "colour = \n"
)

#: mode -> the flag each setter uses for it. The keys are the app's vocabulary;
#: the values are the tool's own, from the man pages quoted in the module
#: docstring.
FEH_FLAGS = {
    "fill": "--bg-fill",
    "scale": "--bg-scale",
    "max": "--bg-max",
    "tile": "--bg-tile",
    "center": "--bg-center",
}
XWALLPAPER_FLAGS = {
    "fill": "--zoom",
    "scale": "--stretch",
    "max": "--maximize",
    "tile": "--tile",
    "center": "--center",
}
HSETROOT_FLAGS = {
    "fill": "--cover",
    "scale": "--fill",
    "max": "--full",
    "tile": "--tile",
    "center": "--center",
}

#: Setters that are gone, and what to say about them. Reported, never used.
DEAD_SETTERS = {
    "nitrogen": (
        "nitrogen is not supported: its last release was 1.6.1 in February 2017, "
        "it still needs gtkmm-2, and distributions are removing it as abandoned"
    ),
}

#: Wayland-only setters. Named so the page can say why they are not offered.
WAYLAND_ONLY = ("swaybg", "wbg", "hyprpaper", "swww")

#: Programs that own the root pixmap on a timer. When one is running it re-sets
#: the wallpaper on its own schedule, which is the failure people blame on the
#: setter: the image goes back minutes after it was changed.
MANAGERS = ("variety", "wallpaperd", "hydrapaper", "wpaperd")


@dataclass(frozen=True)
class Setter:
    """One wallpaper program, and what this build of it can actually do."""

    name: str
    path: str
    modes: tuple[str, ...]
    colour: bool
    per_output: str  # "name", "order" or "none"
    detail: str = ""

    @property
    def installed(self) -> bool:
        return bool(self.path)

    def flag(self, mode: str) -> str | None:
        table = {
            "feh": FEH_FLAGS,
            "xwallpaper": XWALLPAPER_FLAGS,
            "hsetroot": HSETROOT_FLAGS,
        }.get(self.name, {})
        if mode not in self.modes:
            return None
        return table.get(mode)


@dataclass(frozen=True)
class Launch:
    """A wallpaper command found in the i3 config, and where it was written."""

    path: Path
    line: int
    text: str
    setter: str
    image: str = ""


@dataclass(frozen=True)
class Wallpaper:
    """What the app has recorded, and what it would run to make it true."""

    setter: str
    mode: str
    image: str = ""
    colour: str = ""
    outputs: dict[str, tuple[str, str]] = field(default_factory=dict)


def _run(argv: Sequence[str]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(list(argv), capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError) as exc:  # noqa: BLE001 - reported
        return subprocess.CompletedProcess(list(argv), 127, "", str(exc))


def detect(*, which: Callable[[str], str | None] | None = None, run=None) -> dict[str, Setter]:
    """Which setters are installed, and what each one says it can do.

    ``hsetroot`` is the interesting case: the flag for "cover the screen" only
    exists in the version maintained again since 2026, so the capabilities are
    read out of ``--help`` instead of being assumed from the program's name. A
    build without that flag is reported as unable to fill, not quietly given a
    different look.
    """
    lookup = which or shutil.which
    runner = run or _run
    found: dict[str, Setter] = {}

    path = lookup("feh")
    if path:
        version = runner([path, "--version"])
        found["feh"] = Setter(
            "feh",
            path,
            tuple(FEH_FLAGS),
            colour=False,
            per_output="order",
            detail=(
                (version.stdout.strip().splitlines() or ["feh"])[0]
                + "; several images go to monitors in Xinerama order, not by name"
            ),
        )

    path = lookup("xwallpaper")
    if path:
        version = runner([path, "--version"])
        found["xwallpaper"] = Setter(
            "xwallpaper",
            path,
            tuple(XWALLPAPER_FLAGS),
            colour=False,
            per_output="name",
            detail=(version.stdout.strip().splitlines() or ["xwallpaper"])[0],
        )

    path = lookup("hsetroot")
    if path:
        help_text = _help_text(path, runner)
        modes: list[str] = []
        if "-cover" in help_text or "--cover" in help_text:
            modes.append("fill")
        if "-fill" in help_text or "--fill" in help_text:
            modes.append("scale")
        if "-full" in help_text or "--full" in help_text:
            modes.append("max")
        if "-tile" in help_text:
            modes.append("tile")
        if "-center" in help_text:
            modes.append("center")
        per_output = "name" if ("-output" in help_text or "--output" in help_text) else "none"
        colour = "-solid" in help_text or "--solid" in help_text
        detail = "hsetroot"
        if "fill" not in modes:
            detail += "; this build has no cover flag, so it cannot fill the screen"
        found["hsetroot"] = Setter(
            "hsetroot", path, tuple(modes), colour=colour, per_output=per_output, detail=detail
        )
    return found


def _help_text(path: str, run) -> str:
    """The text ``hsetroot`` prints for help, whichever way it wants to be asked."""
    for flag in ("--help", "-h"):
        proc = run([path, flag])
        text = (proc.stdout or "") + (proc.stderr or "")
        if text.strip():
            return text
    return ""


def managers_running(*, proc_root: Path | None = None) -> list[str]:
    """Wallpaper managers with a process right now.

    A manager that rotates the wallpaper re-sets the root pixmap on its own
    timer, so a wallpaper set here can be undone minutes later by something the
    user forgot was running. That is worth saying before the write, not after.
    """
    root = proc_root or Path("/proc")
    try:
        entries = list(root.iterdir())
    except OSError:
        return []
    found: set[str] = set()
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            name = (entry / "comm").read_text().strip()
        except OSError:
            continue
        if name in MANAGERS:
            found.add(name)
    return sorted(found)


def root_pixmap(*, run=None) -> str:
    """The value of ``_XROOTPMAP_ID`` on the root window, or an empty string.

    A transparent terminal draws the root pixmap through this property; when it
    is not set the terminal is black however good the wallpaper is. It is also
    the only check that a setter actually did anything.
    """
    runner = run or _run
    if not shutil.which("xprop"):
        return ""
    if not os.environ.get("DISPLAY"):
        return ""
    proc = runner(["xprop", "-root", "_XROOTPMAP_ID"])
    if proc.returncode != 0:
        return ""
    # xprop prints "_XROOTPMAP_ID(PIXMAP): pixmap id # 0x1a00006" and, with
    # -notype, "= 0x1a00006"; both are read rather than one shape being assumed.
    match = re.search(r"(0x[0-9a-fA-F]+)", proc.stdout)
    return match.group(1) if match else ""


def outputs(*, run=None) -> list[str]:
    """The monitors xrandr knows about, by name."""
    runner = run or _run
    if not shutil.which("xrandr") or not os.environ.get("DISPLAY"):
        return []
    proc = runner(["xrandr", "--listmonitors"])
    if proc.returncode != 0:
        return []
    names: list[str] = []
    for line in proc.stdout.splitlines():
        match = re.match(r"\s*\d+:\s+\+?\*?\S*\s+(\S+)", line)
        if match and match.group(1) != "Monitors:":
            names.append(match.group(1))
    return names


def launch_in_i3(discovery: Discovery | None) -> list[Launch]:
    """Wallpaper commands already in the i3 config, with the line they are on.

    This is read-only and deliberately so: an ``exec`` line is on the list of
    things a preset may not touch, so the app can tell the user that their i3
    config launches feh at login, and cannot change it for them. A wallpaper set
    here and a wallpaper set at login are two writers, and the one that runs last
    wins.
    """
    if discovery is None:
        return []
    out: list[Launch] = []
    for path in discovery.files:
        try:
            text = path.read_text(encoding="utf-8", errors="surrogateescape")
        except OSError:
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            for setter in ("feh", "xwallpaper", "hsetroot", "nitrogen", *WAYLAND_ONLY):
                if not re.search(rf"(^|[\s/]){setter}(\s|$)", stripped):
                    continue
                if "exec" not in stripped.split(" ")[0:2] and not stripped.startswith("exec"):
                    continue
                out.append(
                    Launch(
                        path=path,
                        line=number,
                        text=stripped,
                        setter=setter,
                        image=_image_from(stripped),
                    )
                )
                break
    return out


def _image_from(command: str) -> str:
    """The first path-looking word in a wallpaper command."""
    for word in command.replace("'", " ").replace('"', " ").split():
        if "/" in word and not word.startswith("-") and Path(word).suffix:
            return os.path.expanduser(word)
    return ""


def state_path(env: dict[str, str] | None = None, home: str | None = None) -> Path:
    return xdg_config_home(env, home) / "i3paw" / "wallpaper.ini"


def _section_bounds(nodes: list, section: str) -> tuple[int, int] | None:
    start = None
    for index, node in enumerate(nodes):
        if isinstance(node, SectionLine) and node.name == section:
            start = index
            break
    if start is None:
        return None
    end = len(nodes)
    for index in range(start + 1, len(nodes)):
        if isinstance(nodes[index], SectionLine):
            end = index
            break
    return start, end


def _set_key(nodes: list, section: str, key: str, value: str) -> list:
    bounds = _section_bounds(nodes, section)
    if bounds is None:
        if nodes and not isinstance(nodes[-1], RawLine):
            nodes.append(RawLine("", "\n"))
        nodes.append(SectionLine("", section, "", "\n"))
        nodes.append(KeyLine("", key, " = ", value, "", "\n", section))
        nodes.append(RawLine("", "\n"))
        return nodes
    start, end = bounds
    for index in range(start + 1, end):
        node = nodes[index]
        if isinstance(node, KeyLine) and node.key == key:
            nodes[index] = node.with_value(value)
            return nodes
    nodes.insert(end, KeyLine("", key, " = ", value, "", "\n", section))
    return nodes


class WallpaperSession:
    """This app's record of the wallpaper, plus the setter that applies it.

    The record is a file the app owns (``~/.config/i3paw/wallpaper.ini``) because
    there is no config file to edit: the wallpaper lives in the X server. Writing
    that file is the same pipeline every other file goes through, and the setter
    runs as the reload step, so a setter that fails puts the previous record back
    and re-applies what was there before.
    """

    tool = "wallpaper"

    def __init__(
        self,
        path: str | Path | None = None,
        guard: Guard | None = None,
        *,
        gate: AssetGate | None = None,
        env: dict[str, str] | None = None,
        home: str | None = None,
        which: Callable[[str], str | None] | None = None,
        run=None,
        setters: dict[str, Setter] | None = None,
        pixmap: Callable[[], str] | None = None,
    ) -> None:
        self.env = dict(os.environ if env is None else env)
        self.path = Path(path) if path is not None else state_path(self.env, home)
        self.guard = guard
        self.gate = gate or AssetGate(env=self.env, home=home)
        self.run = run or _run
        self.setters = setters if setters is not None else detect(which=which, run=self.run)
        self.pixmap = pixmap or (lambda: root_pixmap(run=self.run))
        self.doc: IniDocument | None = None
        self.state: FileState | None = None
        self.gaps: list[Gap] = []
        self.notes: list[str] = []
        self.load()

    # -- loading ----------------------------------------------------------
    def load(self) -> None:
        # Notes are what the last apply said about the screen, so they outlive a
        # reload; the gaps belong to the last plan and do not.
        self.gaps = []
        try:
            text = self.path.read_text(encoding="utf-8", errors="surrogateescape")
        except OSError:
            self.doc = None
            self.state = None
            return
        # A colour value starts with '#', so no inline comments here.
        self.doc = parse_ini(text, self.tool, inline_comments=False)
        self.state = capture(self.path)

    @property
    def exists(self) -> bool:
        return self.doc is not None

    def document(self) -> IniDocument:
        """The record as it would be written, whether or not it exists yet."""
        if self.doc is not None:
            return self.doc
        return parse_ini(BASE, self.tool, inline_comments=False)

    def files(self) -> list[Path]:
        return [self.path] if self.exists else []

    def text(self) -> str:
        return self.doc.render() if self.doc is not None else ""

    # -- reading ----------------------------------------------------------
    def raw(self, key: str, section: str = SECTION) -> str | None:
        if self.doc is None:
            return None
        found = [
            e
            for e in self.doc.entries()
            if e.section == section and e.key == key and e.value.strip() != ""
        ]
        return found[-1].value.strip() if found else None

    def current(self) -> Wallpaper:
        outputs: dict[str, tuple[str, str]] = {}
        if self.doc is not None:
            for name in self.doc.sections():
                if not name.startswith(OUTPUT_PREFIX):
                    continue
                monitor = name[len(OUTPUT_PREFIX):]
                image = self.raw("image", name) or ""
                mode = self.raw("mode", name) or self.raw("mode") or "fill"
                if image:
                    outputs[monitor] = (image, mode)
        return Wallpaper(
            setter=self.raw("setter") or "",
            mode=self.raw("mode") or "fill",
            image=self.raw("image") or "",
            colour=self.raw("colour") or "",
            outputs=outputs,
        )

    def setter(self, name: str | None = None) -> Setter | None:
        return self.setters.get(name or self.current().setter or "")

    def installed(self) -> list[Setter]:
        return [setter for _name, setter in sorted(self.setters.items())]

    # -- what would run ---------------------------------------------------
    def command(self, state: Wallpaper, setter: Setter) -> list[list[str]]:
        """The commands that make ``state`` true, one per invocation.

        ``feh`` and ``xwallpaper`` take one command with every monitor on it;
        ``hsetroot`` with per-output support takes one command too, with
        ``--output`` between the images. The list is a list of argv lists so a
        setter that needs two runs can say so without changing the caller.
        """
        if state.colour:
            if setter.name != "hsetroot" or not setter.colour:
                return []
            return [[setter.path, "--solid", state.colour]]
        if not state.image:
            return []
        flag = setter.flag(state.mode)
        if flag is None:
            return []
        if setter.name == "feh":
            argv = [setter.path, "--no-fehbg", flag]
            if state.outputs:
                argv.extend(image for image, _mode in state.outputs.values())
            else:
                argv.append(state.image)
            return [argv]
        if setter.name == "xwallpaper":
            argv = [setter.path]
            if state.outputs:
                for monitor, (image, mode) in state.outputs.items():
                    monitor_flag = setter.flag(mode) or flag
                    argv.extend(["--output", monitor, monitor_flag, image])
            else:
                argv.extend([flag, state.image])
            return [argv]
        if setter.name == "hsetroot":
            if state.outputs and setter.per_output == "name":
                argv = [setter.path]
                for monitor, (image, mode) in state.outputs.items():
                    monitor_flag = setter.flag(mode) or flag
                    argv.extend(["--output", monitor, monitor_flag, image])
                return [argv]
            return [[setter.path, flag, state.image]]
        return []

    # -- planning ---------------------------------------------------------
    def plan_changes(self, changes: list[tuple[str, str, str]]) -> Edit | None:
        """Build one candidate record for a list of (section, key, value).

        One edit for the whole change, because two edits built from the same
        baseline would fight over the file at write time. The gate runs here
        rather than at apply time, so a missing image is a sentence on the page
        before anything is staged rather than a failure after a backup was taken.
        """
        self.gaps = []
        kept: list[tuple[str, str, str]] = []
        for section, key, text in changes:
            table = (
                schema.OUTPUT_BY_KEY
                if section.startswith(OUTPUT_PREFIX)
                else schema.WALLPAPER_BY_KEY
            )
            setting = table.get(key)
            if setting is None:
                raise KeyError(f"{key} is not a wallpaper setting this app knows")
            value = text.strip()
            if value == "" and key in ("colour", "image"):
                # Both are optional, one at a time: an empty one is how a record
                # says "this is not what is set", and it is written as empty.
                kept.append((section, key, value))
                continue
            problem = validate_setting(setting, text)
            if problem:
                raise ValueError(problem)
            if key == "image" and value:
                answer = self.gate.gate(WALLPAPER, value)
                if answer.gap is not None:
                    self.gaps.append(answer.gap)
                    continue
            if key == "setter" and value:
                setter = self.setters.get(value)
                if setter is None or not setter.installed:
                    self.gaps.append(
                        Gap("setter", value, "missing", f"{value} is not installed on this machine")
                    )
                    continue
            kept.append((section, key, value))
        if not kept:
            return None
        nodes = list(self.document().nodes)
        for section, key, value in kept:
            nodes = _set_key(nodes, section, key, value)
        after = IniDocument(self.document().text, tuple(nodes), tool=self.tool).render()
        edit = Edit(
            self.path,
            self.text(),
            after,
            f"wallpaper: {', '.join(sorted({key for _s, key, _v in kept}))}",
            self.state,
        )
        return edit if edit.changed else None

    def plan_options(self, changes: dict[str, str], *, section: str = SECTION) -> Edit | None:
        """One section's worth of changes, as a single edit."""
        return self.plan_changes([(section, key, value) for key, value in changes.items()])

    def plan_state(self, state: Wallpaper) -> Edit | None:
        """One edit that writes a whole wallpaper choice, as a preset would."""
        self.gaps = []
        if state.image:
            answer = self.gate.gate(WALLPAPER, state.image)
            if answer.gap is not None:
                self.gaps.append(answer.gap)
                return None
        setter = self.setters.get(state.setter)
        if setter is None or not setter.installed:
            self.gaps.append(
                Gap("setter", state.setter, "missing", f"{state.setter} is not installed")
            )
            return None
        if state.mode not in setter.modes:
            self.gaps.append(
                Gap(
                    "mode",
                    state.mode,
                    "missing",
                    f"{setter.name} cannot {state.mode} on this build: {setter.detail}",
                )
            )
            return None
        if state.colour and not setter.colour:
            self.gaps.append(
                Gap("colour", state.colour, "missing", f"{setter.name} cannot set a solid colour")
            )
            return None
        changes = [
            (SECTION, "setter", state.setter),
            (SECTION, "mode", state.mode),
            (SECTION, "image", state.image),
            (SECTION, "colour", state.colour),
        ]
        for monitor, (image, mode) in state.outputs.items():
            changes.append((OUTPUT_PREFIX + monitor, "image", image))
            changes.append((OUTPUT_PREFIX + monitor, "mode", mode))
        return self.plan_changes(changes)

    # -- checking ---------------------------------------------------------
    def validate_edit(self, edit: Edit) -> Validation:
        warnings: list[str] = []
        doc = parse_ini(edit.after, self.tool, inline_comments=False)
        state = Wallpaper(
            setter=(self._after_value(doc, SECTION, "setter") or ""),
            mode=(self._after_value(doc, SECTION, "mode") or "fill"),
            image=(self._after_value(doc, SECTION, "image") or ""),
            colour=(self._after_value(doc, SECTION, "colour") or ""),
        )
        setter = self.setters.get(state.setter)
        if setter is None or not setter.installed:
            return Validation(
                False,
                "setter",
                f"{state.setter or 'no setter'} is not installed, so nothing would put the image on the screen",
            )
        if not state.image and not state.colour:
            return Validation(False, "schema", "a wallpaper needs an image or a colour")
        if state.colour:
            if not setter.colour:
                return Validation(
                    False, "setter", f"{setter.name} cannot set a solid colour"
                )
            if not re.match(r"^#[0-9a-fA-F]{6}$", state.colour):
                return Validation(
                    False, "schema", f"{state.colour} is not a colour like #1e1e2e"
                )
        if state.image:
            asset = self.gate.wallpaper(state.image)
            if not asset.ok:
                # A path this edit does not touch is the record's business: it may
                # be a file that was moved after it was set. A path this edit
                # introduces has to be a file that is there now.
                if self._names_new_image(edit):
                    return Validation(False, "asset gate", asset.detail)
                warnings.append(
                    f"the record already names {state.image}, and {asset.detail}"
                )
        if state.image and state.mode not in setter.modes:
            return Validation(
                False,
                "setter",
                f"{setter.name} cannot {state.mode} on this build: {setter.detail}",
            )
        if state.outputs and setter.per_output == "none":
            warnings.append(
                f"{setter.name} has no per-output option on this build, so every monitor gets "
                "the one image"
            )
        if state.outputs and setter.per_output == "order":
            warnings.append(
                f"{setter.name} assigns several images in Xinerama order, not by name, so "
                "per-output assignment is approximate; check the monitors after applying"
            )
        if not self.env.get("DISPLAY") and not os.environ.get("DISPLAY"):
            warnings.append(
                "there is no DISPLAY, so the file is recorded and nothing is applied to a "
                "screen here"
            )
        running = managers_running()
        if running:
            warnings.append(
                f"{', '.join(running)} is running and re-sets the wallpaper on its own timer, "
                "so this choice can be undone minutes later by it"
            )
        return Validation(
            True,
            "setter and asset gate",
            f"{setter.name} is installed and can {state.mode}; the image is a file this machine has",
            tuple(warnings),
        )

    @staticmethod
    def _names_new_image(edit: Edit) -> bool:
        """Whether this edit introduces an image path the record did not have."""
        if not edit.before:
            return True
        before = parse_ini(edit.before, "wallpaper", inline_comments=False)
        old = WallpaperSession._after_value(before, SECTION, "image")
        after = parse_ini(edit.after, "wallpaper", inline_comments=False)
        new = WallpaperSession._after_value(after, SECTION, "image")
        if new != old:
            return True
        for name in after.sections():
            if not name.startswith(OUTPUT_PREFIX):
                continue
            if WallpaperSession._after_value(after, name, "image") != WallpaperSession._after_value(
                before, name, "image"
            ):
                return True
        return False

    @staticmethod
    def _after_value(doc: IniDocument, section: str, key: str) -> str | None:
        found = [
            e for e in doc.entries() if e.section == section and e.key == key and e.value.strip()
        ]
        return found[-1].value.strip() if found else None

    # -- applying ---------------------------------------------------------
    def apply(self, edits: list[Edit], *, run_setter: bool = True) -> ApplyResult:
        """Write the record, and unless asked not to, put it on the screen.

        ``run_setter=False`` is for a caller that writes and then reloads and
        verifies as separate steps, which is what a preset transaction does.
        """
        if self.guard is None:
            raise RuntimeError("no backup guard configured")
        result: ApplyResult | None = None
        for edit in edits:
            validation = self.validate_edit(edit)
            if not validation.ok:
                return ApplyResult(ok=False, path=edit.path, reason=validation.message)
            state = self._state_from(edit.after)
            setter = self.setters.get(state.setter)
            previous = self.current()
            previous_setter = self.setters.get(previous.setter)
            can_apply = bool(self.env.get("DISPLAY") or os.environ.get("DISPLAY"))
            commands = (
                self.command(state, setter) if setter and can_apply and run_setter else []
            )
            result = apply_change(
                edit.path,
                edit.after,
                guard=self.guard,
                expected=edit.state,
                reload=(lambda: self._apply(commands)) if commands else None,
                verify=(lambda: self._verify_pixmap(state)) if commands and state.image else None,
                summary=edit.summary,
            ) if edit.state is not None or edit.path.exists() else self._create(
                edit, commands, state
            )
            if not result.ok:
                # The file has been put back by the pipeline; the screen still
                # shows whatever the setter managed to do, so the previous
                # choice is applied again, best effort, and the failure stands.
                if previous_setter is not None and can_apply:
                    previous_commands = self.command(previous, previous_setter)
                    try:
                        self._apply(previous_commands)
                    except Exception:  # noqa: BLE001 - the rollback is the report
                        pass
                return result
            if not can_apply:
                self.notes.append(
                    "no DISPLAY: the choice was recorded and not applied to a screen"
                )
            self.load()
        return result or ApplyResult(ok=True, path=self.path)

    def _state_from(self, text: str) -> Wallpaper:
        doc = parse_ini(text, self.tool, inline_comments=False)
        outputs: dict[str, tuple[str, str]] = {}
        for name in doc.sections():
            if not name.startswith(OUTPUT_PREFIX):
                continue
            monitor = name[len(OUTPUT_PREFIX):]
            image = self._after_value(doc, name, "image") or ""
            mode = self._after_value(doc, name, "mode") or self._after_value(doc, SECTION, "mode") or "fill"
            if image:
                outputs[monitor] = (image, mode)
        return Wallpaper(
            setter=self._after_value(doc, SECTION, "setter") or "",
            mode=self._after_value(doc, SECTION, "mode") or "fill",
            image=self._after_value(doc, SECTION, "image") or "",
            colour=self._after_value(doc, SECTION, "colour") or "",
            outputs=outputs,
        )

    def _apply(self, commands: list[list[str]]) -> None:
        """Run the setter. A failure here is what puts the previous record back."""
        for argv in commands:
            proc = self.run(argv)
            if proc.returncode != 0:
                raise RuntimeError(
                    (proc.stderr or proc.stdout or f"{argv[0]} failed").strip()
                    or f"{argv[0]} exited {proc.returncode}"
                )

    def _create(
        self, edit: Edit, commands: list[list[str]], state: Wallpaper
    ) -> ApplyResult:
        """Write the app's own record the first time there is one to write.

        This is the one place in this session that does not go through
        ``apply_change``, and the reason is narrow: ``apply_change`` refuses a
        file that does not exist, because a config the app was not given is not
        the app's to invent. This file *is* the app's own record of a wallpaper
        it set, and there is no previous version to keep. The steps are the same
        ones in the same order minus the backup, and a failure after the write
        removes the file again, which is what a rollback means for a file that
        did not exist.
        """
        result = ApplyResult(ok=False, path=edit.path)
        try:
            assert_unchanged(edit.path, None)
        except Exception as exc:  # noqa: BLE001 - a conflict is the answer
            result.steps.append(Step("check", False, str(exc)))
            result.reason = str(exc)
            return result
        result.steps.append(Step("check", True))
        result.steps.append(Step("validate", True, "checked before this call"))
        result.steps.append(Step("backup", True, "there was no previous file"))
        try:
            edit.path.parent.mkdir(parents=True, exist_ok=True)
            write_bytes_atomic(edit.path, edit.after.encode("utf-8"))
        except OSError as exc:
            result.steps.append(Step("write", False, str(exc)))
            result.reason = str(exc)
            return result
        result.steps.append(Step("write", True))
        result.commit = self.guard.record(edit.path, edit.summary)
        result.steps.append(Step("record", True, result.commit.short if result.commit else ""))
        hooks = (
            ("reload", (lambda: self._apply(commands)) if commands else None),
            (
                "verify",
                (lambda: self._verify_pixmap(state)) if commands and state.image else None,
            ),
        )
        for name, hook in hooks:
            if hook is None:
                continue
            try:
                hook()
            except Exception as exc:  # noqa: BLE001 - rolled back, then reported
                result.steps.append(Step(name, False, str(exc)))
                try:
                    edit.path.unlink()
                except OSError:
                    pass
                result.reason = f"{name} failed, the record was removed again: {exc}"
                return result
            result.steps.append(Step(name, True))
        result.ok = True
        return result

    def run_current(self) -> list[list[str]]:
        """Run the setter for the record as it is on disk, and return what ran."""
        state = self.current()
        setter = self.setters.get(state.setter)
        if setter is None or not (self.env.get("DISPLAY") or os.environ.get("DISPLAY")):
            return []
        commands = self.command(state, setter)
        self._apply(commands)
        return commands

    def verify_current(self) -> None:
        """Check the root pixmap for the record as it is on disk."""
        state = self.current()
        if state.image and not state.colour:
            self._verify_pixmap(state)

    def _verify_pixmap(self, state: Wallpaper) -> None:
        """The root pixmap must exist after the setter ran.

        A transparent terminal reads the wallpaper through ``_XROOTPMAP_ID``; if
        the property is not set the image may be on the screen and the terminal
        is still black. A solid colour is not checked: it is a background pixel,
        not a pixmap, so this property is not the test for it.
        """
        value = self.pixmap()
        if not value:
            raise RuntimeError(
                "_XROOTPMAP_ID is not set after the setter ran, so nothing holds the "
                "wallpaper for a transparent terminal"
            )


def session_for(path: str | Path | None = None, guard: Guard | None = None, **kw) -> WallpaperSession:
    return WallpaperSession(path, guard, **kw)


__all__ = [
    "DEAD_SETTERS",
    "FEH_FLAGS",
    "HSETROOT_FLAGS",
    "Launch",
    "MANAGERS",
    "Setter",
    "WAYLAND_ONLY",
    "Wallpaper",
    "WallpaperSession",
    "XWALLPAPER_FLAGS",
    "detect",
    "launch_in_i3",
    "managers_running",
    "outputs",
    "preview",
    "root_pixmap",
    "session_for",
    "state_path",
]
