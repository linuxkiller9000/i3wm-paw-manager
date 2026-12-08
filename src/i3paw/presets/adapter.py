"""The adapter interface: how a tool becomes part of a preset.

A preset is a list of values to set. It never writes. An adapter turns its slice
of that list into the same `Edit` objects the editor produces, says whether the
result is valid by its tool's own gate, and knows how to write, reload, verify
and put its files back. `transaction.py` runs those steps across every adapter
at once; no adapter may write before the transaction tells it to.

What an adapter must not do is the part worth stating: it may not read a config
at plan time and write a different one, it may not skip a value it does not
understand without saying so, and it may not claim a check it does not have.
The three methods that can leave a value out (`component_for`, `plan`,
`validate`) all report through `Skip` or `Validation`, which the diff shows.

Adding a tool is one class: declare `id`, `label`, the components it serves from
`presets.components`, then `available`, `plan`, `write`, `restore`, and the
reload and verify hooks that apply to it. Everything else has a default in
`AdapterBase`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, Sequence, runtime_checkable

from ..config.backup import BakResult, Commit
from ..config.state import FileState
from ..tools.i3 import Edit, Validation


class PresetError(RuntimeError):
    """A preset asked for something a tool cannot do.

    The message names the entry and the reason, because it is shown to the user
    as the reason a preset was refused rather than applied.
    """


@dataclass(frozen=True)
class Change:
    """One ``[[set]]`` entry, addressed the way the document spells it.

    ``tool`` is the adapter's id. ``section`` and ``file`` are optional and mean
    what they mean in the document: the section the key is written in, and a
    file other than the tool's primary config. ``line`` is where the entry sits
    in the document, so a message can point at it.
    """

    tool: str
    key: str
    value: str
    section: str | None = None
    file: str | None = None
    line: int = 0

    def where(self) -> str:
        """The entry as a person would point at it: tool, file, section, key."""
        bits = [self.tool]
        if self.file:
            bits.append(self.file)
        if self.section:
            bits.append(f"[{self.section}]")
        bits.append(self.key)
        return " ".join(bits)


@dataclass(frozen=True)
class Font:
    """A font slot: the size and weight land, the family only if it is installed."""

    target: str
    size: int | None = None
    weight: str | None = None
    family: str | None = None
    line: int = 0

    @property
    def slot(self) -> str:
        return f"font:{self.target}"

    def where(self) -> str:
        return f"font {self.target}"

    def with_family(self, family: str | None) -> "Font":
        return Font(self.target, self.size, self.weight, family, self.line)

    def describe(self) -> str:
        bits = [self.target]
        if self.size is not None:
            bits.append(f"size {self.size}")
        if self.weight:
            bits.append(self.weight)
        if self.family:
            bits.append(self.family)
        return " ".join(bits)


@dataclass(frozen=True)
class Asset:
    """Something that has to exist on this machine, checked before it is used."""

    kind: str
    name: str
    on_missing: str = "skip"
    line: int = 0

    def describe(self) -> str:
        return f"{self.kind} {self.name}"

    def where(self) -> str:
        return f"{self.kind} {self.name}"


@dataclass(frozen=True)
class Wallpaper:
    """A wallpaper the preset asks for: a generated one, or a file it names."""

    kind: str
    mode: str = "fill"
    path: str | None = None
    line: int = 0

    def where(self) -> str:
        return f"wallpaper {self.kind}"


@dataclass(frozen=True)
class Skip:
    """A change that will not land, and the sentence that says why.

    A skip is not an error: a look that names a font this machine does not have
    still applies, with that one setting left alone and the reason shown. A
    preset that names a key the tool does not read is a different thing, and
    that is a `PresetError` raised from `plan`.
    """

    change: Change
    reason: str
    component: str = ""

    def __str__(self) -> str:
        return f"{self.change.where()}: {self.reason}"


@dataclass(frozen=True)
class Row:
    """One key a preset sets, with what it reads now and what it will read.

    The coverage table in the diff is made of these, because it is the adapter
    that knows both values. ``current`` is None when the key is not in the file
    at all, which is a different sentence from "it reads this and will read
    that". ``section`` is where the key was addressed, when the tool has
    sections, so the adapter can read the same place back after writing.
    """

    component: str
    key: str
    current: str | None
    new: str
    note: str = ""
    section: str | None = None


@dataclass
class Plan:
    """One adapter's slice of a preset, before anything is written."""

    adapter: str
    edits: list[Edit] = field(default_factory=list)
    rows: list[Row] = field(default_factory=list)
    skipped: list[Skip] = field(default_factory=list)
    validations: list[Validation] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return any(edit.changed for edit in self.edits)

    @property
    def files(self) -> list[Path]:
        """The files this plan would actually change, in the order planned."""
        out: list[Path] = []
        for edit in self.edits:
            if edit.changed and edit.path not in out:
                out.append(edit.path)
        return out

    @property
    def fingerprints(self) -> dict[Path, FileState | None]:
        """The state each edited file was read in, for the conflict check."""
        return {edit.path: edit.state for edit in self.edits}

    def extend(self, other: "Plan") -> "Plan":
        """Fold another plan for the same adapter into this one."""
        if other.adapter != self.adapter:
            raise ValueError(f"cannot merge {other.adapter} into {self.adapter}")
        return Plan(
            adapter=self.adapter,
            edits=self.edits + other.edits,
            rows=self.rows + other.rows,
            skipped=self.skipped + other.skipped,
            validations=self.validations + other.validations,
        )

    def diff(self) -> str:
        """Every changed file's diff, each under the file it belongs to."""
        parts = []
        for edit in self.edits:
            if not edit.changed:
                continue
            parts.append(f"--- {edit.path}\n{edit.diff}")
        return "\n".join(parts)


@dataclass(frozen=True)
class Availability:
    """Whether a tool is there, and whether it has a config to read.

    A tool that is installed without a config is still usable: the app can write
    the config a preset needs. A tool that is not installed is not, and the
    transaction reports its entries as skipped rather than dropping them
    silently.
    """

    installed: bool = True
    config: bool = True
    running: bool | None = None
    reason: str = ""

    @property
    def usable(self) -> bool:
        return self.installed and self.config


@dataclass
class Written:
    """What a write actually touched, so a restore can put all of it back.

    An adapter that writes files fills ``files``, ``bak`` and ``commits`` from
    the shared file writer; an adapter that changes state another way (a running
    daemon, an X property) records it in ``notes`` and restores it itself.
    """

    adapter: str
    files: list[Path] = field(default_factory=list)
    bak: list[BakResult] = field(default_factory=list)
    commits: list[Commit] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    previous: dict[Path, str] = field(default_factory=dict)


@runtime_checkable
class Adapter(Protocol):
    """What a tool has to implement to be part of a preset.

    The four tools this app grew up with implement it first: i3, picom, polybar
    and dunst. The other agents' tools (rofi, the terminal, GTK and xsettings,
    the wallpaper) implement the same thing, which is the point of writing it
    down before any of them started.
    """

    id: str
    label: str
    components: tuple[str, ...]

    def available(self) -> Availability:
        """Is the tool installed, and does it have a config to read?"""

    def component_for(self, change: Change) -> str:
        """Which component of the desktop this change belongs to.

        Used for per-component apply and for the coverage table. An adapter that
        serves one component returns it; one that serves several decides from
        the key. A change it cannot place raises `PresetError`.
        """

    def font_change(self, font: Font) -> Change | None:
        """The change that sets one font slot, in this tool's own syntax.

        The engine has already resolved the family: it is the family the preset
        names when that family is installed, and None when it is not, which
        means "keep the family the file has". Returning None means this tool has
        no such slot, and the engine records it as skipped rather than guessing.
        """

    def asset_change(self, asset: Asset) -> Change | None:
        """The change that applies an icon or cursor theme, or None.

        Only asked after the gate says the theme is on this machine, so an
        adapter never has to check installation itself.
        """

    def wallpaper_change(self, wallpaper: Wallpaper) -> Change | None:
        """The change that sets this wallpaper, or None if this tool cannot."""

    def plan(self, changes: Sequence[Change]) -> Plan:
        """Turn these changes into edits. Reads files, writes nothing.

        A key the tool does not read raises `PresetError` naming the entry. A
        value that cannot land on this machine (a font that is not installed, a
        section that is not there) becomes a `Skip` with its reason.
        """

    def validate(self, plan: Plan) -> None:
        """Run the tool's own gate on the candidate text.

        Raises with the tool's own message when the candidate is refused. A tool
        without a validator says so in `notes()` rather than pretending.
        """

    def write(self, plan: Plan) -> Written:
        """Write the plan's files: `.bak`, atomic write, one commit per file.

        All or nothing: a write that fails partway puts back what it wrote
        before it raises, so the transaction never has to guess how far it got.
        """

    def reload(self) -> None:
        """Ask the running tool to read its config again."""

    def verify(self, plan: Plan) -> None:
        """Check the tool actually took it: it is running, it holds the value."""

    def restore(self, written: Written) -> None:
        """Put back everything `write` changed, for a failure later in the run."""

    def notes(self) -> tuple[str, ...]:
        """What this tool's check cannot catch, in the words shown in the diff."""


class AdapterBase:
    """Defaults for the parts a tool usually does not need to think about.

    A subclass sets `id`, `label` and `components`, then implements `plan`,
    `write` and `restore`. `validate`, `reload` and `verify` default to "nothing
    to do", which is honest only for a tool with no gate and no daemon; an
    adapter that has either overrides them and says what it does in `notes()`.
    """

    id: str = ""
    label: str = ""
    components: tuple[str, ...] = ()

    def available(self) -> Availability:
        return Availability()

    def component_for(self, change: Change) -> str:
        if len(self.components) == 1:
            return self.components[0]
        if not self.components:
            raise PresetError(f"{self.id} declares no component, so {change.where()} has nowhere to go")
        raise PresetError(
            f"{self.id} serves {len(self.components)} components, so it has to say "
            f"which one {change.where()} belongs to"
        )

    def font_change(self, font: Font) -> Change | None:
        return None

    def asset_change(self, asset: Asset) -> Change | None:
        return None

    def wallpaper_change(self, wallpaper: Wallpaper) -> Change | None:
        return None

    def plan(self, changes: Sequence[Change]) -> Plan:  # pragma: no cover - interface
        raise NotImplementedError

    def validate(self, plan: Plan) -> None:
        return None

    def write(self, plan: Plan) -> Written:  # pragma: no cover - interface
        raise NotImplementedError

    def reload(self) -> None:
        return None

    def verify(self, plan: Plan) -> None:
        return None

    def restore(self, written: Written) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def notes(self) -> tuple[str, ...]:
        return ()
