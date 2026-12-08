"""Where looks come from: shipped, saved here, and the ones a file brings.

A look is a file. The shipped ones sit read-only beside this module, in
``looks/``; a saved setup lives under ``~/.local/share/i3paw/presets/``; an
imported file goes through the same reader and the same vocabulary as a shipped
one, so a file someone sends cannot do more than a look can do, and a shipped
look cannot be overwritten by saving over it.

Export is the one place a look can be refused for a reason that is not about the
document being wrong. A value that only means something on this machine (an
absolute path, a wallpaper file) would produce a file that fails on the next
machine for a reason nobody can see, so export names it instead of writing it.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..config import paths
from . import vocabulary
from .adapter import PresetError
from .document import Preset, load

SHIPPED = Path(__file__).with_name("looks")
SUFFIX = ".toml"


@dataclass(frozen=True)
class Look:
    """One look, with the file it came from and whether it ships with the app."""

    preset: Preset
    path: Path
    shipped: bool = False

    @property
    def id(self) -> str:
        return self.preset.id

    @property
    def name(self) -> str:
        return self.preset.name

    def __str__(self) -> str:
        where = "shipped" if self.shipped else "saved"
        return f"{self.name} ({where})"


# -- where they live ------------------------------------------------------
def saved_dir(*, data_home: Path | None = None) -> Path:
    """The folder a setup saved on this machine goes in."""
    root = Path(data_home) if data_home is not None else paths.xdg_data_home()
    return root / "i3paw" / "presets"


def _files(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    return sorted(path for path in folder.iterdir() if path.suffix == SUFFIX)


def _look(path: Path, *, shipped: bool) -> Look:
    preset = load(path, shipped=shipped)
    vocabulary.check_all(preset.sets)
    return Look(preset=preset, path=path, shipped=shipped)


def shipped_looks(*, folder: Path | None = None) -> list[Look]:
    """The looks that ship with the app, in file order."""
    return [_look(path, shipped=True) for path in _files(folder or SHIPPED)]


def saved_looks(*, data_home: Path | None = None, folder: Path | None = None) -> list[Look]:
    """The setups saved on this machine, in file order."""
    return [_look(path, shipped=False) for path in _files(folder or saved_dir(data_home=data_home))]


def all_looks(
    *,
    data_home: Path | None = None,
    shipped_folder: Path | None = None,
    saved_folder: Path | None = None,
) -> list[Look]:
    """Shipped first, then saved, so the dialog has one list to show."""
    return shipped_looks(folder=shipped_folder) + saved_looks(
        data_home=data_home, folder=saved_folder
    )


# -- writing a look back out ----------------------------------------------
def _quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def to_text(preset: Preset) -> str:
    """The document for a preset, in the format `document.parse` reads.

    Written by hand rather than by a general TOML writer, because a preset is a
    small fixed shape and this way the output is the same order every time, which
    is what makes two looks easy to compare in a diff.
    """
    lines = ["[preset]"]
    lines.append(f"id = {_quote(preset.id)}")
    lines.append(f"name = {_quote(preset.name)}")
    lines.append(f"version = {preset.version}")
    if preset.description:
        lines.append(f"description = {_quote(preset.description)}")
    if preset.preview:
        lines.append(f"preview = {_quote(preset.preview)}")
    for change in preset.sets:
        lines.append("")
        lines.append("[[set]]")
        lines.append(f"tool = {_quote(change.tool)}")
        if change.section:
            lines.append(f"section = {_quote(change.section)}")
        lines.append(f"key = {_quote(change.key)}")
        lines.append(f"value = {_quote(change.value)}")
        if change.file:
            lines.append(f"file = {_quote(change.file)}")
    for font in preset.fonts:
        lines.append("")
        lines.append("[[font]]")
        lines.append(f"target = {_quote(font.target)}")
        if font.size is not None:
            lines.append(f"size = {font.size}")
        if font.weight:
            lines.append(f"weight = {_quote(font.weight)}")
        if font.family:
            lines.append(f"family = {_quote(font.family)}")
    for asset in preset.assets:
        lines.append("")
        lines.append("[[asset]]")
        lines.append(f"kind = {_quote(asset.kind)}")
        lines.append(f"name = {_quote(asset.name)}")
        if asset.on_missing != "skip":
            lines.append(f"on_missing = {_quote(asset.on_missing)}")
    for wallpaper in preset.wallpapers:
        lines.append("")
        lines.append("[[wallpaper]]")
        lines.append(f"kind = {_quote(wallpaper.kind)}")
        lines.append(f"mode = {_quote(wallpaper.mode)}")
        if wallpaper.path:
            lines.append(f"path = {_quote(wallpaper.path)}")
    return "\n".join(lines) + "\n"


# -- saving, exporting, importing -----------------------------------------
def machine_specific(preset: Preset) -> list[str]:
    """The entries that only mean something on this machine, with the reason."""
    out: list[str] = []
    for change in preset.sets:
        if change.file:
            out.append(f"{change.where()}: it names a file to write to")
        if change.value.startswith("/") or change.value.startswith("~"):
            out.append(f"{change.where()}: {change.value} is a path on one machine")
    for wallpaper in preset.wallpapers:
        if wallpaper.kind == "file" or wallpaper.path:
            out.append(f"{wallpaper.where()}: it names a wallpaper file")
    return out


def _refuse_a_shipped_id(preset: Preset, *, folder: Path | None = None) -> None:
    for look in shipped_looks(folder=folder):
        if look.id == preset.id:
            raise PresetError(
                f"{preset.id} is a look that ships with the app, so it cannot be "
                "overwritten; save this one under another id"
            )


def save(
    preset: Preset,
    *,
    data_home: Path | None = None,
    folder: Path | None = None,
    shipped_folder: Path | None = None,
) -> Path:
    """Save a setup on this machine, under its own id."""
    _refuse_a_shipped_id(preset, folder=shipped_folder)
    target_dir = Path(folder) if folder is not None else saved_dir(data_home=data_home)
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{preset.id}{SUFFIX}"
    target.write_text(to_text(preset), encoding="utf-8")
    return target


def export(preset: Preset, path: str | Path) -> Path:
    """Write a look out for another machine, or refuse what cannot travel."""
    reasons = machine_specific(preset)
    if reasons:
        raise PresetError(
            "this look only means something on this machine, so it is not written out: "
            + "; ".join(reasons)
        )
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(to_text(preset), encoding="utf-8")
    return target


def import_file(path: str | Path, *, data_home: Path | None = None,
                folder: Path | None = None) -> Look:
    """Read a look someone sent, check it like a shipped one, and keep it.

    The file is read and checked before anything is written, so a file that is
    not a look leaves nothing behind.
    """
    source = Path(path)
    preset = load(source)
    vocabulary.check_all(preset.sets)
    target_dir = Path(folder) if folder is not None else saved_dir(data_home=data_home)
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{preset.id}{SUFFIX}"
    target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    return Look(preset=preset, path=target, shipped=False)
