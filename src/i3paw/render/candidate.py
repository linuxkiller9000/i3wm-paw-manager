"""A candidate: a plain directory of configs, hashed and checked before rendering.

The renderer's input is a directory, not a preset document, because the preset
engine is a separate piece of work: it will materialise a preset into a
directory like this one and the renderer will never need to know what a preset
is. Nothing here reads the app's own config, and nothing here writes anything.

The layout, all paths relative to the directory::

    i3/config              the window manager
    picom/picom.conf       the compositor
    polybar/config.ini     the bar
    dunst/dunstrc          the notifications
    alacritty/alacritty.toml  the terminal's colours (optional)
    rofi/config.rasi       the launcher (optional; the rofi adapter owns it)
    gtk/settings.ini       theme names, for the missing-theme check only
    wallpaper.png          shown as an inset in the strip, never as the backdrop

Every file under the directory is part of the hash, so a wallpaper or a
fragment that changes is a stale preview too.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..config.paths import Discovery
from ..tools.dunst import DunstSession
from ..tools.i3 import Edit, I3Session, Validation
from ..tools.picom import PicomSession
from ..tools.polybar import PolybarSession

# The file each component's config is expected at, inside a candidate directory.
TOOL_FILES: dict[str, str] = {
    "i3": "i3/config",
    "picom": "picom/picom.conf",
    "polybar": "polybar/config.ini",
    "dunst": "dunst/dunstrc",
    "rofi": "rofi/config.rasi",
    "terminal": "alacritty/alacritty.toml",
}

GTK_SETTINGS = "gtk/settings.ini"

# What the look asked for and this machine could not give it, one "kind: name"
# per line. The configs in a candidate record what was written, so the strip
# needs this file to be able to name the theme the look actually names.
SKIPPED_ASSETS = "skipped-assets.txt"

WALLPAPER_NAMES = ("wallpaper.png", "wallpaper.jpg", "wallpaper.jpeg", "wallpaper.webp")

# Font families a candidate names, per file format. Each pattern captures the
# family and leaves the size behind, because the size is not what is missing
# when a family is.
FONT_PATTERNS = {
    "i3": re.compile(r"^\s*font\s+pango:(?P<family>.+?)\s+\d+(?:\.\d+)?\s*$", re.MULTILINE),
    "polybar": re.compile(r"^\s*font-\d+\s*=\s*(?P<family>[^:;\n]+)", re.MULTILINE),
    "dunst": re.compile(r"^\s*font\s*=\s*(?P<family>[^=\n]+?)\s+\d+\s*$", re.MULTILINE),
    "rofi": re.compile(r"font:\s*\"?(?P<family>[^\";\n]+?)\s+\d+(?:\.\d+)?\s*\"?\s*;", re.MULTILINE),
}

# The modules whose output is different every time the bar is drawn. Their
# presence is why a render is not byte-comparable with the next one.
LIVE_MODULES = {
    "date": "prints the current date and time",
    "time": "prints the current time",
    "clock": "prints the current time",
    "cpu": "prints the current CPU load",
    "memory": "prints the current memory use",
    "ram": "prints the current memory use",
    "load": "prints the current load average",
    "network": "prints the current network traffic",
    "wireless": "prints the current signal strength",
    "battery": "prints the current charge",
    "pulseaudio": "prints the current volume",
    "volume": "prints the current volume",
    "temperature": "prints the current temperature",
    "xkeyboard": "prints the current keyboard layout",
}


def _tool_for_font_line(text: str) -> str | None:
    """Which format a config is written in, for the font patterns above."""
    if "font-0" in text or "[bar/" in text:
        return "polybar"
    if re.search(r"^\[global\]", text, re.MULTILINE) or "frame_width" in text:
        return "dunst"
    if re.search(r"^\s*font\s+pango:", text, re.MULTILINE):
        return "i3"
    if re.search(r"^\s*font:\s", text, re.MULTILINE):
        return "rofi"
    return None


@dataclass(frozen=True)
class Candidate:
    name: str
    root: Path
    files: dict[str, Path] = field(default_factory=dict)
    texts: dict[str, str] = field(default_factory=dict)

    # -- loading -----------------------------------------------------------
    @classmethod
    def load(cls, root: str | Path) -> "Candidate":
        folder = Path(root)
        if not folder.is_dir():
            raise FileNotFoundError(f"no candidate directory at {folder}")
        files: dict[str, Path] = {}
        texts: dict[str, str] = {}
        for tool, rel in TOOL_FILES.items():
            path = folder / rel
            if path.is_file():
                files[tool] = path
                texts[tool] = path.read_text(encoding="utf-8", errors="surrogateescape")
        gtk = folder / GTK_SETTINGS
        if gtk.is_file():
            files["gtk"] = gtk
            texts["gtk"] = gtk.read_text(encoding="utf-8", errors="surrogateescape")
        if not files:
            raise FileNotFoundError(
                f"{folder} holds none of the files a candidate is made of "
                f"({', '.join(TOOL_FILES.values())})"
            )
        return cls(name=folder.name, root=folder, files=files, texts=texts)

    def text(self, tool: str) -> str:
        return self.texts.get(tool, "")

    def has(self, tool: str) -> bool:
        return tool in self.files

    # -- the hash ----------------------------------------------------------
    def sha256(self) -> str:
        """One hash over every file in the directory, path and content.

        Sorted, with the path folded in, so renaming a file inside a candidate
        is a different candidate even when no byte of any config changed.
        """
        digest = hashlib.sha256()
        for path in sorted(p for p in self.root.rglob("*") if p.is_file()):
            rel = path.relative_to(self.root).as_posix()
            digest.update(rel.encode("utf-8"))
            digest.update(b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).hexdigest().encode("ascii"))
            digest.update(b"\n")
        return digest.hexdigest()

    def short(self) -> str:
        return self.sha256()[:12]

    # -- what the picture has to account for -------------------------------
    def named_fonts(self) -> tuple[str, ...]:
        """Every font family this candidate asks for, in file order."""
        found: list[str] = []
        for tool, text in self.texts.items():
            pattern = FONT_PATTERNS.get(tool) or FONT_PATTERNS.get(_tool_for_font_line(text) or "")
            if pattern is None:
                continue
            for match in pattern.finditer(text):
                family = match.group("family").strip().strip("\"'")
                if family and family not in found:
                    found.append(family)
        return tuple(found)

    def named_themes(self) -> tuple[tuple[str, str], ...]:
        """Icon, cursor and GTK themes the candidate names, as (kind, name)."""
        found: list[tuple[str, str]] = []
        dunst = self.text("dunst")
        for match in re.finditer(r"^\s*icon_theme\s*=\s*(?P<name>\S+)\s*$", dunst, re.MULTILINE):
            entry = ("icons", match.group("name").strip("\"'"))
            if entry not in found:
                found.append(entry)
        gtk = self.text("gtk")
        for key, kind in (
            ("gtk-theme-name", "gtk"),
            ("gtk-icon-theme-name", "icons"),
            ("gtk-cursor-theme-name", "cursors"),
        ):
            match = re.search(rf"^\s*{key}\s*=\s*(?P<name>\S+)\s*$", gtk, re.MULTILINE)
            if match:
                entry = (kind, match.group("name"))
                if entry not in found:
                    found.append(entry)
        return tuple(found)

    def skipped_assets(self) -> tuple[tuple[str, str], ...]:
        """Themes the look names that this machine could not supply."""
        path = self.root / SKIPPED_ASSETS
        if not path.is_file():
            return ()
        found: list[tuple[str, str]] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            kind, _, name = line.partition(": ")
            if kind.strip() and name.strip():
                found.append((kind.strip(), name.strip()))
        return tuple(found)

    def wallpaper(self) -> Path | None:
        for name in WALLPAPER_NAMES:
            path = self.root / name
            if path.is_file():
                return path
        return None

    def bar_section(self) -> str | None:
        """The bar polybar should be started with."""
        match = re.search(r"^\s*\[(bar/[^\]]+)\]", self.text("polybar"), re.MULTILINE)
        return match.group(1) if match else None

    def exec_lines(self) -> tuple[str, ...]:
        """The i3 lines that start programs.

        The renderer starts its own fixed window set, so these are not run: a
        candidate is data, and a picture is not a reason to execute it. They are
        counted so the strip can say so.
        """
        out: list[str] = []
        for line in self.text("i3").splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if stripped.startswith(("exec ", "exec_always ")):
                out.append(stripped)
        return tuple(out)

    def nondeterminism(self) -> tuple[str, ...]:
        """Why two renders of this candidate will not be the same file."""
        out: list[str] = []
        polybar = self.text("polybar")
        modules: list[str] = []
        for key in ("modules-left", "modules-center", "modules-right"):
            for match in re.finditer(rf"^\s*{key}\s*=\s*(?P<list>.*)$", polybar, re.MULTILINE):
                modules.extend(match.group("list").split())
        for name in dict.fromkeys(modules):
            if name in LIVE_MODULES:
                out.append(f"the bar's {name} module {LIVE_MODULES[name]}")
        if self.has("dunst"):
            out.append("the notification carries the time it was sent")
        out.append("font antialiasing differs between machines and between font sets")
        if self.has("picom"):
            out.append("the compositor's frame timing at capture decides where a fade got to")
        out.append("a click or a hover is not in a still, so nothing hovered is highlighted")
        return tuple(out)

    # -- the checks, through the sessions the app itself uses --------------
    def validate(self, *, i3_bin: str | None = None) -> dict[str, Validation]:
        """Check every file the way the app checks it before a write.

        i3 is checked with its own parser. picom, polybar and dunst have no
        dry run between them (picom's gate starts a real compositor, which is
        what the render is), so those three get the parse and the schema here
        and the real run in the render, with the failure reported in the strip.
        """
        out: dict[str, Validation] = {}
        for tool, path in self.files.items():
            if tool not in ("i3", "picom", "polybar", "dunst"):
                continue
            text = self.texts[tool]
            discovery = Discovery(tool=tool, primary=path, exists=True, files=[path])
            edit = Edit(path, before=text, after=text, summary=f"preview {self.name}")
            if tool == "i3":
                session = I3Session(discovery, None, i3_bin=i3_bin)
            elif tool == "picom":
                # No binary: the schema and the parse only. The real run is the
                # render itself, and its outcome goes in the strip.
                session = PicomSession(discovery, None, picom_bin=None)
            elif tool == "polybar":
                session = PolybarSession(discovery, None, restart=lambda: None, running=lambda: True)
            else:
                session = DunstSession(discovery, None, reload=lambda: None, running=lambda: True)
            out[tool] = session.validate_edit(edit)
        return out

    def describe(self) -> str:
        """One line naming the files this candidate actually has."""
        names = [tool for tool in TOOL_FILES if tool in self.files]
        return f"{self.name}: {', '.join(names)}"


def discover_candidates(root: str | Path) -> list[Candidate]:
    """Every candidate directory under a folder, in name order."""
    folder = Path(root)
    if not folder.is_dir():
        return []
    out: list[Candidate] = []
    for child in sorted(folder.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        try:
            out.append(Candidate.load(child))
        except FileNotFoundError:
            continue
    return out
