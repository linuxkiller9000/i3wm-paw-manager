"""The asset gate: does the thing a preset names exist on this machine?

Five kinds of asset are named by a look and owned by nobody: a font family, an
icon theme, a cursor theme, a GTK theme and a wallpaper file. All five share one
rule, so they share one check:

    resolve what was asked for, compare what came back to what was asked, and
    when they differ leave the setting exactly as it is and say what is missing.

The compare is the part that matters. ``fc-match`` never fails: asked for a
family that is not installed it answers the best substitute it has, so a check
that only looked at the exit code would write "Inter" onto a machine that has
never had Inter and would be wrong in the one case that counts. The same is true
of a theme name: the directory either exists or it does not, and a name that
does not exist is not made true by writing it into a config file.

Nothing here reaches the network and nothing here writes. Every answer is one of
three: ``installed``, ``missing``, or ``unchecked`` (the check itself could not
run, which is not the same as missing and must not be reported as it).

The numbers below were read on 8 December 2026 from the tools themselves, on a
machine without Inter or JetBrains Mono installed:

    $ fc-match -f '%{family}|%{file}\\n' Inter
    DejaVu Sans|/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf
    $ fc-match -f '%{family}|%{file}\\n' "Definitely Not A Real Font Name"
    DejaVu Sans|/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf

which is why the resolved family is compared and the exit code is not trusted.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Sequence

FONT = "font"
ICON = "icon-theme"
CURSOR = "cursor-theme"
WALLPAPER = "wallpaper"
GTK = "gtk-theme"

KINDS = (FONT, ICON, CURSOR, WALLPAPER, GTK)

INSTALLED = "installed"
MISSING = "missing"
UNCHECKED = "unchecked"

# The image formats the setters in this app can actually read. feh and hsetroot
# go through imlib2, xwallpaper reads PNG by default and JPEG when it was built
# with it; these are the magic numbers of the files all three accept.
IMAGE_MAGIC = (
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpeg"),
    (b"GIF87a", "gif"),
    (b"GIF89a", "gif"),
    (b"BM", "bmp"),
    (b"II*\x00", "tiff"),
    (b"MM\x00*", "tiff"),
)
RIFF = b"RIFF"
WEBP = b"WEBP"


@dataclass(frozen=True)
class Asset:
    """One thing that was asked for, and what the check answered.

    ``resolved`` is what came back rather than what was asked: the family
    fontconfig picked, the theme directory that was found, the file that was
    read. It is kept even when it differs, because the difference is the whole
    finding and the page shows both.
    """

    kind: str
    name: str
    status: str
    resolved: str = ""
    path: str = ""
    detail: str = ""
    source: str = ""

    @property
    def ok(self) -> bool:
        return self.status == INSTALLED

    @property
    def missing(self) -> bool:
        return self.status == MISSING


@dataclass(frozen=True)
class Gap:
    """A named gap: something a look asked for that this machine does not have.

    A gap is not an error. The look still applies; the one setting that named
    the missing thing is left as it was, and this is the sentence that says so,
    in the words the page and the diff show.
    """

    kind: str
    name: str
    reason: str  # missing | mismatch | unchecked
    detail: str = ""

    def line(self) -> str:
        what = {
            FONT: "font",
            ICON: "icon theme",
            CURSOR: "cursor theme",
            WALLPAPER: "wallpaper",
            GTK: "gtk theme",
        }.get(self.kind, self.kind)
        return f"{what} {self.name}: {self.detail or self.reason}"

    def as_dict(self) -> dict[str, str]:
        return {
            "kind": self.kind,
            "name": self.name,
            "reason": self.reason,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class Gated:
    """The answer an adapter acts on: a value to write, or a gap instead.

    ``value`` is ``None`` when the setting must be left alone. That is the only
    correct response to a missing asset: writing the name anyway produces a
    config that claims something the machine cannot do.
    """

    asset: Asset
    value: str | None
    gap: Gap | None = None

    @property
    def write(self) -> bool:
        return self.value is not None


@dataclass
class _Run:
    out: str = ""
    err: str = ""
    code: int = 0

    @property
    def ok(self) -> bool:
        return self.code == 0


def _default_run(argv: Sequence[str]) -> _Run:
    try:
        proc = subprocess.run(list(argv), capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError) as exc:
        return _Run("", str(exc), 127)
    return _Run(proc.stdout, proc.stderr, proc.returncode)


def family_of(font_string: str) -> tuple[str, str]:
    """Split "Inter 10" into the family and the size it was written with.

    GTK, dunst and i3 all spell a font the same way, and all of them put the
    size last. A trailing number is the size; everything before it is the
    family, which may itself contain spaces.
    """
    text = (font_string or "").strip()
    if not text:
        return "", ""
    parts = text.rsplit(" ", 1)
    if len(parts) == 2 and parts[1].replace(".", "", 1).isdigit():
        return parts[0].strip(), parts[1].strip()
    return text, ""


#: Names fontconfig resolves by design, rather than families someone installed.
GENERIC_ALIASES = frozenset(
    {"sans", "sans-serif", "serif", "monospace", "mono", "system-ui", "cursive", "fantasy"}
)


def family_key(family: str) -> str:
    """The form two family names are compared in: case and spacing folded."""
    return " ".join(family.split()).casefold()


def _is_number(text: str) -> bool:
    try:
        float(text)
    except (TypeError, ValueError):
        return False
    return True


class AssetGate:
    """Resolve the five kinds of asset, and say what came back.

    Everything the gate touches is injectable, so a test can answer for a
    machine it does not have: ``run`` replaces the subprocess call, ``which``
    replaces the PATH lookup, ``roots`` replaces the icon and cursor theme
    directories, and ``home``/``env`` replace the environment.
    """

    def __init__(
        self,
        *,
        env: dict[str, str] | None = None,
        home: str | Path | None = None,
        run: Callable[[Sequence[str]], _Run] | None = None,
        which: Callable[[str], str | None] | None = None,
        roots: Iterable[str | Path] | None = None,
    ) -> None:
        self.env = dict(os.environ if env is None else env)
        self.home = Path(home) if home is not None else Path(self.env.get("HOME") or "~")
        self.run = run or _default_run
        self.which = which or (lambda name: _which(name, self.env))
        self._roots = list(roots) if roots is not None else None
        self.cache: dict[tuple[str, str], Asset] = {}

    # -- where themes live ------------------------------------------------
    def data_home(self) -> Path:
        value = self.env.get("XDG_DATA_HOME", "")
        return Path(value) if value else self.home / ".local" / "share"

    def data_dirs(self) -> list[Path]:
        raw = self.env.get("XDG_DATA_DIRS", "")
        parts = [p for p in raw.split(":") if p] if raw else ["/usr/local/share", "/usr/share"]
        return [Path(p) for p in parts]

    def theme_roots(self) -> list[Path]:
        """Where icon and cursor themes are looked for, in the order X looks.

        ``~/.icons`` is the old per-user location and still first in practice,
        then the XDG data home, then the system data dirs. A theme in an earlier
        root shadows the same name in a later one, which is why the order is
        kept rather than the names being merged.
        """
        if self._roots is not None:
            return [Path(root) for root in self._roots]
        roots = [self.home / ".icons", self.data_home() / "icons"]
        roots.extend(directory / "icons" for directory in self.data_dirs())
        return roots

    def gtk_roots(self) -> list[Path]:
        """Where GTK themes are looked for, which is not where icon themes are.

        A GTK theme lives under ``themes/`` (``~/.themes`` for the old per-user
        location), an icon theme under ``icons/``; the same name can exist in
        one and not the other, so they are searched separately rather than
        assumed to be the same list.
        """
        roots = [self.home / ".themes", self.data_home() / "themes"]
        roots.extend(directory / "themes" for directory in self.data_dirs())
        return roots

    # -- the checks -------------------------------------------------------
    def font(self, family: str) -> Asset:
        """Is this family installed, and does fontconfig agree it is that family?"""
        name = family.strip()
        cached = self.cache.get((FONT, name))
        if cached is not None:
            return cached
        asset = self._font(name)
        if not asset.ok and asset.resolved and family_key(name) in GENERIC_ALIASES:
            # "Sans", "Serif" and "Monospace" are aliases fontconfig is meant to
            # answer with a real family for; a different name coming back is the
            # answer, not a mismatch. Saying otherwise reports every stock
            # settings.ini as broken.
            asset = Asset(
                FONT,
                name,
                INSTALLED,
                resolved=asset.resolved,
                path=asset.path,
                detail=(
                    f"{name} is a fontconfig alias, and fontconfig answers it with "
                    f"{asset.resolved}, which is what the toolkit will draw with"
                ),
                source="fc-match",
            )
        self.cache[(FONT, name)] = asset
        return asset

    def _font(self, name: str) -> Asset:
        if not name:
            return Asset(FONT, name, MISSING, detail="no family was named", source="fc-match")
        if not self.which("fc-match"):
            return Asset(
                FONT,
                name,
                UNCHECKED,
                detail="fontconfig (fc-match) is not installed, so no family can be checked",
                source="fc-match",
            )
        proc = self.run(["fc-match", "-f", "%{family}|%{file}\n", name])
        if not proc.ok:
            return Asset(
                FONT,
                name,
                UNCHECKED,
                detail=f"fc-match failed: {proc.err.strip() or proc.code}",
                source="fc-match",
            )
        line = (proc.out.strip().splitlines() or [""])[0]
        families, _, path = line.partition("|")
        first = families.split(",")[0].strip()
        if not first:
            return Asset(
                FONT,
                name,
                UNCHECKED,
                detail="fc-match answered with no family name",
                source="fc-match",
            )
        if family_key(first) != family_key(name):
            return Asset(
                FONT,
                name,
                MISSING,
                resolved=first,
                path=path,
                detail=f'fc-match answered "{first}", not "{name}"',
                source="fc-match",
            )
        if not path or not Path(path).is_file():
            return Asset(
                FONT,
                name,
                MISSING,
                resolved=first,
                path=path,
                detail=f'fontconfig names "{first}" but the file behind it is not there',
                source="fc-match",
            )
        return Asset(
            FONT,
            name,
            INSTALLED,
            resolved=first,
            path=path,
            detail=f"{first} is installed ({path})",
            source="fc-match",
        )

    def font_string(self, font_string: str) -> Asset:
        """Check the family of a font string such as "Inter 10"."""
        family, _size = family_of(font_string)
        asset = self.font(family)
        if asset.name == family:
            return asset
        return Asset(
            asset.kind,
            family,
            asset.status,
            asset.resolved,
            asset.path,
            asset.detail,
            asset.source,
        )

    def icon_theme(self, name: str) -> Asset:
        cached = self.cache.get((ICON, name))
        if cached is not None:
            return cached
        asset = self._theme(ICON, name, require_cursors=False)
        self.cache[(ICON, name)] = asset
        return asset

    def cursor_theme(self, name: str) -> Asset:
        cached = self.cache.get((CURSOR, name))
        if cached is not None:
            return cached
        asset = self._theme(CURSOR, name, require_cursors=True)
        self.cache[(CURSOR, name)] = asset
        return asset

    def gtk_theme(self, name: str) -> Asset:
        """A GTK3 theme is a directory with ``gtk-3.0/gtk.css`` inside it.

        The ``gtk.css`` is the part that matters: a theme with only ``gtk-2.0``
        in it does not change a GTK3 application at all, so a name that exists
        without that file is missing for this purpose, not installed.
        """
        cached = self.cache.get((GTK, name))
        if cached is not None:
            return cached
        asset = self._theme(
            GTK, name, require_cursors=False, requires=("gtk-3.0", "gtk.css"),
            roots=self.gtk_roots(),
        )
        self.cache[(GTK, name)] = asset
        return asset

    def _theme(self, kind: str, name: str, *, require_cursors: bool,
               requires: tuple[str, ...] = (), roots: list[Path] | None = None) -> Asset:
        """An icon theme is a directory with ``index.theme``; a cursor theme is
        a directory with files under ``cursors/``.

        That is a filesystem fact, checkable offline in a millisecond, and it is
        the same fact the toolkit checks when the name is used. A cursor theme
        that is set but missing is worse than one that is unset: X falls back to
        a one-pixel cursor in some applications rather than to a visible default.
        """
        wanted = name.strip()
        if not wanted:
            return Asset(kind, wanted, MISSING, detail="no theme was named")
        if wanted == "default" and require_cursors:
            # ~/.icons/default is an alias: index.theme in it says which theme
            # it inherits, and that is the theme X will really use.
            for root in self.theme_roots():
                alias = root / "default" / "index.theme"
                if alias.is_file():
                    inherited = _inherits(alias)
                    if inherited:
                        found = self._theme(CURSOR, inherited, require_cursors=True)
                        return Asset(
                            kind,
                            wanted,
                            found.status,
                            resolved=inherited,
                            path=found.path,
                            detail=f"default inherits {inherited}",
                            source="index.theme",
                        )
        for root in (roots if roots is not None else self.theme_roots()):
            folder = root / wanted
            if not folder.is_dir():
                continue
            if require_cursors:
                cursors = folder / "cursors"
                if cursors.is_dir() and any(cursors.iterdir()):
                    return Asset(
                        kind,
                        wanted,
                        INSTALLED,
                        resolved=folder.name,
                        path=str(folder),
                        detail=f"{folder} holds a cursors directory",
                        source="cursors/",
                    )
                continue
            if requires:
                needed = folder.joinpath(*requires)
                if needed.is_file():
                    return Asset(
                        kind,
                        wanted,
                        INSTALLED,
                        resolved=folder.name,
                        path=str(folder),
                        detail=f"{folder} holds {'/'.join(requires)}",
                        source="/".join(requires),
                    )
                continue
            index = folder / "index.theme"
            if index.is_file():
                return Asset(
                    kind,
                    wanted,
                    INSTALLED,
                    resolved=folder.name,
                    path=str(folder),
                    detail=f"{folder} has index.theme",
                    source="index.theme",
                )
        searched = roots if roots is not None else self.theme_roots()
        roots = ", ".join(str(root) for root in searched)
        return Asset(
            kind,
            wanted,
            MISSING,
            detail=f"no theme called {wanted} in {roots}",
        )

    def wallpaper(self, path: str) -> Asset:
        """A wallpaper is a file that has to be there and has to be an image."""
        written = (path or "").strip()
        if written.startswith("file://"):
            written = written[len("file://"):]
        if not written:
            return Asset(WALLPAPER, written, MISSING, detail="no file was named")
        target = Path(os.path.expanduser(written))
        if not target.is_absolute():
            target = self.home / target
        if not target.is_file():
            return Asset(WALLPAPER, written, MISSING, detail=f"{target} is not a file")
        try:
            size = target.stat().st_size
            head = target.open("rb").read(16)
        except OSError as exc:
            return Asset(WALLPAPER, written, UNCHECKED, detail=f"{target}: {exc}")
        if size == 0:
            return Asset(WALLPAPER, written, MISSING, detail=f"{target} is empty")
        kind = _image_kind(head)
        if kind is None:
            return Asset(
                WALLPAPER,
                written,
                UNCHECKED,
                path=str(target),
                detail=f"{target} is not a PNG, JPEG, GIF, BMP or TIFF; the setter may refuse it",
                source="magic",
            )
        return Asset(
            WALLPAPER,
            written,
            INSTALLED,
            resolved=str(target),
            path=str(target),
            detail=f"{target} ({kind}, {size} bytes)",
            source="magic",
        )

    # -- what the adapters call -------------------------------------------
    def check(self, kind: str, name: str) -> Asset:
        if kind == FONT:
            return self.font(name)
        if kind == ICON:
            return self.icon_theme(name)
        if kind == CURSOR:
            return self.cursor_theme(name)
        if kind == WALLPAPER:
            return self.wallpaper(name)
        if kind == GTK:
            return self.gtk_theme(name)
        raise ValueError(f"{kind!r} is not an asset kind this gate checks")

    def missing(self, kind: str, name: str) -> str | None:
        """Why a look cannot use this asset here, or None when it can.

        The preset engine asks one question per asset: it has the kind and the
        name a look wrote, and it needs either nothing or the sentence a person
        will read. ``check`` answers with the whole Asset, and this is that
        answer reduced to the one field.
        """
        asset = self.check(kind, name)
        if asset.ok:
            return None
        return asset.detail or f"{name} is not installed"

    def gate(self, kind: str, name: str) -> Gated:
        """Resolve, compare, and hand back either a value to write or a gap.

        This is the function an adapter calls: the answer already has the
        decision made, so no adapter can decide for itself that a missing theme
        is close enough.
        """
        asset = self.check(kind, name)
        if asset.ok:
            return Gated(asset, name, None)
        reason = "unchecked" if asset.status == UNCHECKED else "missing"
        if asset.resolved and not asset.ok:
            reason = "mismatch"
        gap = Gap(asset.kind, asset.name, reason, asset.detail)
        return Gated(asset, None, gap)

    def report(self, wanted: Iterable[tuple[str, str]]) -> list[Asset]:
        """Check several (kind, name) pairs at once, in the order given."""
        return [self.check(kind, name) for kind, name in wanted]

    # -- lists, for the pages' combo boxes --------------------------------
    def font_families(self) -> list[str]:
        if not self.which("fc-list"):
            return []
        proc = self.run(["fc-list", "-f", "%{family}\n"])
        if not proc.ok:
            return []
        families: set[str] = set()
        for line in proc.out.splitlines():
            first = line.split(",")[0].strip()
            if first:
                families.add(first)
        return sorted(families, key=str.casefold)

    def icon_themes(self) -> list[str]:
        return self._theme_names(require_cursors=False)

    def cursor_themes(self) -> list[str]:
        return self._theme_names(require_cursors=True)

    def _theme_names(self, *, require_cursors: bool) -> list[str]:
        names: list[str] = []
        for root in self.theme_roots():
            try:
                children = sorted(root.iterdir(), key=lambda p: p.name.casefold())
            except OSError:
                continue
            for child in children:
                if not child.is_dir() or child.name in names:
                    continue
                if require_cursors:
                    cursors = child / "cursors"
                    try:
                        if not (cursors.is_dir() and any(cursors.iterdir())):
                            continue
                    except OSError:
                        continue
                elif not (child / "index.theme").is_file():
                    continue
                names.append(child.name)
        return names


def _which(name: str, env: dict[str, str]) -> str | None:
    """PATH lookup against the gate's own environment, not the process's."""
    path = env.get("PATH", os.defpath)
    for folder in path.split(os.pathsep):
        if not folder:
            continue
        candidate = Path(folder) / name
        try:
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return str(candidate)
        except OSError:  # a directory on PATH we may not look inside
            continue
    return None


def _inherits(index: Path) -> str:
    """The Inherits= value of an index.theme file, or an empty string."""
    try:
        for line in index.read_text(encoding="utf-8", errors="replace").splitlines():
            key, _, value = line.partition("=")
            if key.strip().lower() == "inherits":
                return value.split(",")[0].strip()
    except OSError:
        return ""
    return ""


def _image_kind(head: bytes) -> str | None:
    for magic, kind in IMAGE_MAGIC:
        if head.startswith(magic):
            return kind
    if head.startswith(RIFF) and head[8:12] == WEBP:
        return "webp"
    return None


def default_gate(**kwargs) -> AssetGate:
    """A gate that answers for this machine."""
    return AssetGate(**kwargs)


__all__ = [
    "Asset",
    "AssetGate",
    "CURSOR",
    "FONT",
    "Gap",
    "Gated",
    "ICON",
    "INSTALLED",
    "GTK",
    "KINDS",
    "MISSING",
    "UNCHECKED",
    "WALLPAPER",
    "default_gate",
    "family_key",
    "family_of",
]
