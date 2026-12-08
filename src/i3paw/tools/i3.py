"""An i3 config as a session: read values, stage changes, validate, apply.

The rules this layer keeps:

* A value is read from wherever the directive actually lives, including files
  pulled in by ``include``.
* A directive that is missing gets inserted at the top level, before any block,
  never appended inside a ``bar { }`` or ``mode { }``.
* Nothing is written until ``i3 -C`` accepts the candidate. When i3 is not
  installed the schema check is the only check, and the session says so rather
  than pretending it validated.
* Apply is validate, back up, write, record, reload, verify, roll back, and a
  failure in one file restores the files already written.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .. import parsers
from ..parsers import bindings
from ..config.apply import ApplyResult, apply_change, preview
from ..config.atomic import write_bytes_atomic
from ..config.backup import Guard
from ..config.paths import Discovery
from ..config.reload import reload_tool
from ..config.state import FileState, capture
from ..schema.model import Setting, args as args_for, validate


@dataclass
class Edit:
    path: Path
    before: str
    after: str
    summary: str
    state: FileState | None = None

    @property
    def diff(self) -> str:
        return preview(self.path, self.after, old_text=self.before).diff

    @property
    def changed(self) -> bool:
        return self.before != self.after


@dataclass
class BindingRow:
    path: Path
    entry: object
    binding: object
    mode: str | None = None


@dataclass
class Validation:
    ok: bool
    checked_by: str
    message: str = ""
    warnings: tuple[str, ...] = ()


def _rename_in_text(text: str, old: str, new: str) -> str:
    """Rename a variable without touching a longer name that starts the same."""
    import re as _re

    if not old.startswith("$"):
        old = "$" + old
    if not new.startswith("$"):
        new = "$" + new
    return _re.sub(_re.escape(old) + r"(?![A-Za-z0-9_])", new, text)


def _args_for(setting: Setting, value: str) -> str:
    """The text i3 wants after the key.

    Inside a block i3 takes a bare number: ``height 34``, not ``height 34 px``.
    The unit a schema carries belongs in the label, and writing it into a bar
    block produces a config i3 refuses to parse at that line.
    """
    text = args_for(setting, value)
    # i3 bar height is a bare number; tray_padding and the rest do take " px".
    if setting.block == ("bar",) and setting.name == "height" and text.endswith(" px"):
        return text[:-3].rstrip()
    return text


def setting_key(setting: Setting) -> str:
    return f"{setting.name}:{setting.subkey}" if setting.subkey else setting.name


class I3Session:
    tool = "i3"

    def __init__(
        self,
        discovery: Discovery,
        guard: Guard | None = None,
        i3_bin: str | None = None,
    ) -> None:
        self.discovery = discovery
        self.guard = guard
        self.i3_bin = i3_bin or os.environ.get("I3PAW_I3_BIN") or shutil.which("i3")
        self.paths: list[Path] = list(discovery.files)
        self.docs: dict[Path, object] = {}
        self.states: dict[Path, FileState | None] = {}
        self.load()

    # -- loading ----------------------------------------------------------
    def load(self) -> None:
        self.docs = {}
        self.states = {}
        for path in self.paths:
            try:
                text = path.read_text(encoding="utf-8", errors="surrogateescape")
            except OSError:
                continue
            self.docs[path] = parsers.i3.parse(text)
            self.states[path] = capture(path)

    @property
    def primary(self) -> Path | None:
        return self.discovery.primary

    def text(self, path: Path) -> str:
        return self.docs[path].render()  # type: ignore[union-attr]

    # -- reading ----------------------------------------------------------
    def _matches(self, setting: Setting, entry) -> bool:
        if entry.key != setting.name and entry.key not in setting.aliases:
            return False
        if setting.subkey:
            return entry.value.startswith(setting.subkey + " ")
        if setting.name == "gaps":
            return False
        if setting.block:
            return tuple(entry.block) == setting.block
        if entry.block:
            # "font" at the top level and "font" inside bar { } are two different
            # lines, and a top-level setting is not the one written in a block.
            return False
        return True

    def locations(self, setting: Setting) -> list[tuple[Path, object]]:
        found: list[tuple[Path, object]] = []
        for path, doc in self.docs.items():
            for entry in doc.entries():  # type: ignore[union-attr]
                if self._matches(setting, entry):
                    found.append((path, entry))
        return found

    def value(self, setting: Setting) -> str | None:
        """The effective value: i3 lets a later line override an earlier one."""
        found = self.locations(setting)
        if not found:
            return None
        _, entry = found[-1]
        if setting.subkey:
            return entry.value[len(setting.subkey) + 1:].strip()
        return entry.value

    def values(self) -> dict[str, str | None]:
        from ..schema import i3 as schema

        return {setting_key(s): self.value(s) for s in schema.ALL}

    def rows(self, setting: Setting) -> list[str]:
        return [entry.value for _, entry in self.locations(setting)]

    # -- planning ---------------------------------------------------------
    def plan(self, changes: dict[str, str]) -> list[Edit]:
        """Build the candidate text for a set of {setting_key: value} changes."""
        from ..schema import bar as bar_schema
        from ..schema import i3 as schema

        by_key = {setting_key(s): s for s in (*schema.ALL, *bar_schema.ALL)}
        after: dict[Path, object] = dict(self.docs)
        summaries: dict[Path, list[str]] = {}

        for key, value in changes.items():
            setting = by_key.get(key)
            if setting is None:
                raise KeyError(f"unknown setting {key}")
            error = validate(setting, value)
            if error:
                raise ValueError(error)
            args = _args_for(setting, value)
            found = self.locations(setting)
            if found:
                path, entry = found[-1]
                doc = after[path]
                after[path] = doc.set_value(entry, args)  # type: ignore[union-attr]
                old = entry.value
                summaries.setdefault(path, []).append(f"{setting.label}: {old} -> {args}")
            else:
                path = self.primary
                if path is None or path not in after:
                    raise ValueError("no config file to write to")
                after[path] = parsers.i3.insert_directive(after[path], setting.name, args)  # type: ignore[arg-type]
                summaries.setdefault(path, []).append(f"{setting.label}: set to {args}")

        edits: list[Edit] = []
        for path, doc in after.items():
            new_text = doc.render()  # type: ignore[union-attr]
            old_text = self.text(path)
            if new_text == old_text:
                continue
            edits.append(
                Edit(
                    path=path,
                    before=old_text,
                    after=new_text,
                    summary="; ".join(summaries.get(path, ["change"])),
                    state=self.states.get(path),
                )
            )
        return edits

    def plan_rows(self, setting: Setting, rows: list[str]) -> Edit | None:
        """Replace every line of a repeatable directive with the given rows."""
        found = self.locations(setting)
        path = found[0][0] if found else self.primary
        if path is None:
            return None
        doc = self.docs.get(path)
        if doc is None:
            return None
        for row in rows:
            error = validate(setting, row)
            if error:
                raise ValueError(error)

        updated = doc
        for index, (_, entry) in enumerate(found):
            if index < len(rows):
                updated = updated.set_value(entry, rows[index])  # type: ignore[union-attr]
            else:
                updated = parsers.i3.delete_node(updated, entry)  # type: ignore[arg-type]
        for row in rows[len(found):]:
            updated = parsers.i3.insert_directive(updated, setting.name, row)  # type: ignore[arg-type]

        new_text = updated.render()  # type: ignore[union-attr]
        old_text = self.text(path)
        if new_text == old_text:
            return None
        return Edit(path, old_text, new_text, f"{setting.label}: {len(found)} -> {len(rows)} entries",
                    self.states.get(path))

    # -- validation -------------------------------------------------------
    def validate_edit(self, edit: Edit) -> Validation:
        """Check the candidate with i3's own parser, before anything is written.

        i3 -C exits non-zero on a config it cannot parse and prints the offending
        line. It exits zero but still prints ``ERROR:`` for things it accepts and
        complains about, such as the deprecated ``smart_borders``; those are
        kept as warnings rather than swallowed.
        """
        if not self.i3_bin:
            return Validation(True, "schema", "i3 is not installed, so only the schema was checked")
        probe = self._probe(edit)
        try:
            proc = subprocess.run(
                [self.i3_bin, "-C", "-c", str(probe)], capture_output=True, text=True
            )
        finally:
            probe.unlink(missing_ok=True)
        lines = [line.strip() for line in (proc.stderr or proc.stdout).splitlines() if line.strip()]
        complaints = tuple(line.split("- ", 1)[-1] for line in lines if "ERROR:" in line)
        if proc.returncode != 0:
            detail = next(
                (line for line in complaints if "Expected one of these tokens" in line),
                complaints[-1] if complaints else "i3 rejected the config",
            )
            return Validation(False, "i3 -C", detail, complaints)
        return Validation(True, "i3 -C", warnings=complaints)

    def _probe(self, edit: Edit) -> Path:
        """A standalone file i3 can check.

        An included fragment cannot be validated on its own, so the probe is the
        parent's variable definitions followed by the fragment.
        """
        text = edit.after
        if edit.path != self.primary:
            parent = self.docs.get(self.primary) if self.primary else None
            sets = [
                f"set {e.value}"
                for e in (parent.entries() if parent is not None else [])
                if e.key == "set"
            ]
            text = "\n".join(sets + [text])
        # The probe is written beside the config it stands in for, because i3
        # resolves ``include`` relative to the including file: a probe in /tmp
        # fails on every include the real config relies on.
        handle = tempfile.NamedTemporaryFile(
            "w",
            suffix=".i3probe",
            prefix="i3paw-",
            dir=str(self.primary.parent) if self.primary else None,
            delete=False,
            encoding="utf-8",
        )
        handle.write(text)
        handle.close()
        return Path(handle.name)

    # -- applying ---------------------------------------------------------
    def apply(self, edits: list[Edit], *, reload: bool = True) -> ApplyResult:
        if self.guard is None:
            raise RuntimeError("no backup guard configured")
        applied: list[tuple[Path, str]] = []
        result: ApplyResult | None = None
        for edit in edits:
            validation = self.validate_edit(edit)
            if not validation.ok:
                result = ApplyResult(ok=False, path=edit.path, reason=validation.message)
                self._rollback(applied)
                return result
            result = apply_change(
                edit.path,
                edit.after,
                guard=self.guard,
                expected=edit.state,
                reload=(lambda: reload_tool("i3")) if reload else None,
                verify=_verify_i3 if reload else None,
                summary=f"i3: {edit.summary}",
            )
            if not result.ok:
                self._rollback(applied)
                return result
            applied.append((edit.path, edit.before))
        self.load()
        assert result is not None
        return result

    def _rollback(self, applied: list[tuple[Path, str]]) -> None:
        for path, text in reversed(applied):
            write_bytes_atomic(path, text.encode("utf-8"))
            if self.guard is not None:
                self.guard.record(path, f"rollback: {path.name} after a later file failed")
    # -- bindings and modes -----------------------------------------------
    def binding_rows(self) -> list["BindingRow"]:
        """Every binding line, in file order, with the mode it lives in."""
        rows: list[BindingRow] = []
        for path in self.paths:
            doc = self.docs.get(path)
            if doc is None:
                continue
            for entry in doc.bindings():
                binding = bindings.parse_line(entry.key, entry.value)
                mode = None
                for label in entry.block:
                    if label.startswith("mode "):
                        mode = label[len("mode "):].strip().strip('"')
                rows.append(BindingRow(path, entry, binding, mode))
        return rows

    def modes(self) -> list[str]:
        names: list[str] = []
        for path in self.paths:
            doc = self.docs.get(path)
            if doc is None:
                continue
            for node in doc.nodes:
                if getattr(node, "kind", "") == "block_open" and node.name.startswith("mode "):
                    name = node.name[len("mode "):].strip().strip('"')
                    if name not in names:
                        names.append(name)
        return names

    def plan_binding(self, row: "BindingRow", binding: "Binding") -> Edit | None:
        """Replace one binding line, keeping its indentation."""
        doc = self.docs.get(row.path)
        if doc is None:
            return None
        node = row.entry.node
        prefix = getattr(node, "prefix", "")
        eol = getattr(node, "eol", "\n")
        line = prefix + binding.line() + eol
        parts = []
        for candidate in doc.nodes:
            if candidate is node:
                parts.append(line)
            elif isinstance(candidate, str):
                parts.append(candidate)
            else:
                parts.append(candidate.render())
        text = "".join(parts)
        before = self.text(row.path)
        if text == before:
            return None
        return Edit(row.path, before, text, f"{binding.key}: {binding.command}", self.states.get(row.path))

    def plan_binding_delete(self, row: "BindingRow") -> Edit | None:
        doc = self.docs.get(row.path)
        if doc is None:
            return None
        updated = parsers.i3.delete_node(doc, row.entry.node)
        before = self.text(row.path)
        after = updated.render()
        if after == before:
            return None
        return Edit(row.path, before, after, f"remove {row.binding.key}", self.states.get(row.path))

    def plan_binding_add(
        self,
        binding: "Binding",
        mode: str | None = None,
        *,
        after: "BindingRow | None" = None,
    ) -> Edit:
        """Add a binding at the top level, inside a mode, or next to another row."""
        path = after.path if after is not None else self.primary
        if path is None or path not in self.docs:
            raise ValueError("no config file to write to")
        doc = self.docs[path]
        if after is not None:
            nodes = list(doc.nodes)
            index = next(i for i, n in enumerate(nodes) if n is after.entry.node)
            nodes.insert(index + 1, parsers.i3.RawLine("    " + binding.line(), "\n"))
            after_doc = parsers.i3.I3Document(doc.text, nodes)
        elif mode:
            args = " ".join([*binding.flags, binding.key, binding.command])
            after_doc = parsers.i3.insert_in_block(doc, f'mode "{mode}"', binding.kind, args)
        else:
            args = " ".join([*binding.flags, binding.key, binding.command])
            after_doc = parsers.i3.insert_directive(doc, binding.kind, args)
        before_text = self.text(path)
        result = after_doc.render()
        if result == before_text:
            raise ValueError("that binding is already in the file")
        return Edit(path, before_text, result, f"add {binding.key}: {binding.command}", self.states.get(path))

    def plan_bindings(self, ops: list[tuple]) -> list[Edit]:
        """Plan several binding changes together, in order, from one baseline.

        An op is ("edit", row, binding), ("delete", row) or ("add", binding, mode).
        Applying them one at a time would give every edit the same "before" text.
        """
        after: dict[Path, object] = dict(self.docs)
        summaries: dict[Path, list[str]] = {}
        tails: dict[Path, str] = {}

        for op in ops:
            action = op[0]
            if action == "newmode":
                _, name = op
                path = self.primary
                if path is None or path not in after:
                    raise ValueError("no config file to write to")
                if name in self.modes():
                    raise ValueError(f"mode {name} already exists")
                tails[path] = tails.get(path, "") + f'\nmode "{name}" {{\n}}\n'
                summaries.setdefault(path, []).append(f'add mode "{name}"')
                continue
            if action == "edit":
                _, row, binding = op
                doc = after[row.path]
                node = row.entry.node
                text_only = getattr(node, "prefix", "") + binding.line()
                replacement = parsers.i3.RawLine(text_only, getattr(node, "eol", "\n"))
                nodes = [replacement if n is node else n for n in doc.nodes]
                after[row.path] = parsers.i3.I3Document(doc.text, nodes)
                summaries.setdefault(row.path, []).append(f"{binding.key}: {binding.command}")
            elif action == "delete":
                _, row = op
                after[row.path] = parsers.i3.delete_node(after[row.path], row.entry.node)
                summaries.setdefault(row.path, []).append(f"remove {row.binding.key}")
            elif action == "add":
                _, binding, mode = op
                path = self.primary
                if path is None or path not in after:
                    raise ValueError("no config file to write to")
                args = " ".join([*binding.flags, binding.key, binding.command])
                if mode:
                    after[path] = parsers.i3.insert_in_block(after[path], f'mode "{mode}"', binding.kind, args)
                else:
                    after[path] = parsers.i3.insert_directive(after[path], binding.kind, args)
                summaries.setdefault(path, []).append(f"add {binding.key}: {binding.command}")
            else:
                raise ValueError(f"unknown binding operation {action}")

        edits: list[Edit] = []
        for path, doc in after.items():
            new_text = doc.render() + tails.get(path, "")
            old_text = self.text(path)
            if new_text == old_text:
                continue
            edits.append(
                Edit(path, old_text, new_text, "; ".join(summaries.get(path, [])), self.states.get(path))
            )
        return edits

    def plan_mode_add(self, name: str) -> Edit:
        """Create an empty binding mode at the end of the file."""
        path = self.primary
        if path is None or path not in self.docs:
            raise ValueError("no config file to write to")
        if name in self.modes():
            raise ValueError(f"mode {name} already exists")
        before = self.text(path)
        text = before if before.endswith("\n") or not before else before + "\n"
        text += f'\nmode "{name}" {{\n}}\n'
        return Edit(path, before, text, f'add mode "{name}"', self.states.get(path))

    # -- colours and variables --------------------------------------------
    def plan_mixed(
        self,
        *,
        changes: dict[str, str] | None = None,
        colours: list[tuple[Setting, str]] | None = None,
        variables: list[tuple[str, str]] | None = None,
        renames: list[tuple[str, str]] | None = None,
        settings: list[tuple[Setting, str]] | None = None,
    ) -> list[Edit]:
        """Plan every kind of edit together, so they all start from one baseline.

        Each edit is applied to a working copy of the parsed documents and the
        result is diffed once per file. Planning them one at a time would give
        every edit the same "before" text, and the second write would fail the
        staleness check in apply_change.
        """
        from ..schema import bar as bar_schema
        from ..schema import i3 as schema

        by_key = {setting_key(s): s for s in (*schema.ALL, *bar_schema.ALL)}
        after: dict[Path, object] = dict(self.docs)
        summaries: dict[Path, list[str]] = {}

        def write(setting: Setting, value: str, *, insert: bool) -> None:
            error = validate(setting, value)
            if error:
                raise ValueError(error)
            text = _args_for(setting, value)
            found = self.locations(setting)
            if found:
                path, entry = found[-1]
                old = entry.value
                after[path] = after[path].set_value(entry, text)
                summaries.setdefault(path, []).append(f"{setting.label}: {old} -> {text}")
            elif insert:
                path = self.primary
                if path is None or path not in after:
                    raise ValueError("no config file to write to")
                if setting.block:
                    # A bar key has to land inside the bar block, not at the top.
                    # insert_in_block creates the block, and a colours section
                    # inside it, when the file has neither: a config with no bar
                    # at all is the normal case for someone running polybar.
                    after[path] = parsers.i3.insert_in_block(
                        after[path], setting.block, setting.name, text
                    )
                else:
                    after[path] = parsers.i3.insert_directive(after[path], setting.name, text)
                summaries.setdefault(path, []).append(f"{setting.label}: added as {text}")
            else:
                raise ValueError(
                    f"{setting.label} is not in your config, so there is nowhere to change it"
                )

        for key, value in (changes or {}).items():
            setting = by_key.get(key)
            if setting is None:
                raise KeyError(f"unknown setting {key}")
            write(setting, value, insert=True)
        for setting, value in colours or []:
            # A colour the file does not have is added, inside the section it
            # belongs to; the section is created when it is missing.
            write(setting, value, insert=True)
        for setting, value in settings or []:
            # Settings handed over already resolved, for callers that address a
            # key the schema cannot look up by name alone (the bar's own font).
            write(setting, value, insert=True)
        for name, value in variables or []:
            # Look the variable up in the working copy, not in the original
            # document: an earlier edit to the same file replaced those entries.
            target: tuple[Path, object] | None = None
            for path, doc in after.items():
                for candidate in doc.entries():  # type: ignore[union-attr]
                    if candidate.key in ("set", "set_from_resource") and (
                        candidate.value.split(None, 1) or [""]
                    )[0] == name:
                        target = (path, candidate)
            if target is None:
                continue
            path, entry = target
            after[path] = after[path].set_value(entry, f"{name} {value}".strip())  # type: ignore[arg-type]
            summaries.setdefault(path, []).append(f"variable {name} = {value}")

        edits: list[Edit] = []
        for path, doc in after.items():
            final = doc.render()  # type: ignore[union-attr]
            old_text = self.text(path)
            for old, new in renames or []:
                final = _rename_in_text(final, old, new)
            if final == old_text:
                continue
            summary = "; ".join(summaries.get(path, []))
            if not summary and renames:
                summary = ", ".join(f"rename {o} to {n}" for o, n in renames)
            edits.append(Edit(path, old_text, final, summary, self.states.get(path)))
        return edits

    def plan_setting(self, setting: Setting, value: str, *, insert: bool = True) -> Edit | None:
        """Plan one setting on its own, including settings outside the schema.

        Colours are ad-hoc Settings built on the fly, so they cannot go through
        plan(): that looks the setting up in the schema by key.
        """
        error = validate(setting, value)
        if error:
            raise ValueError(error)
        text = _args_for(setting, value)
        found = self.locations(setting)
        if found:
            path, entry = found[-1]
            new_text = self.docs[path].set_value(entry, text).render()
        else:
            if not insert:
                return None
            path = self.primary
            if path is None:
                raise ValueError("no config file to write to")
            new_text = parsers.i3.insert_directive(self.docs[path], setting.name, text).render()
        old_text = self.text(path)
        if new_text == old_text:
            return None
        return Edit(path, old_text, new_text, f"{setting.label}: {value}", self.states.get(path))

    def variables(self) -> list[tuple[Path, object, str, str]]:
        """(file, entry, name, value) for every set and set_from_resource."""
        out: list[tuple[Path, object, str, str]] = []
        for path, doc in self.docs.items():
            for entry in doc.entries():
                if entry.key not in ("set", "set_from_resource"):
                    continue
                parts = entry.value.split(None, 1)
                if not parts:
                    continue
                out.append((path, entry, parts[0], parts[1] if len(parts) > 1 else ""))
        return out

    def _path_of(self, entry: object) -> Path | None:
        for path, doc in self.docs.items():
            for candidate in doc.entries():
                if candidate is entry:
                    return path
        return None

    def plan_variable(self, entry: object, value: str) -> Edit | None:
        path = self._path_of(entry)
        if path is None:
            return None
        doc = self.docs[path]
        name = entry.value.split(None, 1)[0]  # type: ignore[attr-defined]
        new_text = doc.set_value(entry, f"{name} {value}".strip()).render()  # type: ignore[arg-type]
        old_text = self.text(path)
        if new_text == old_text:
            return None
        return Edit(path, old_text, new_text, f"variable {name} = {value}", self.states.get(path))

    def plan_rename(self, old: str, new: str) -> list[Edit]:
        """Rename a variable everywhere it appears, across the include chain."""
        import re as _re

        if not old.startswith("$"):
            old = "$" + old
        if not new.startswith("$"):
            new = "$" + new
        pattern = _re.compile(_re.escape(old) + r"(?![A-Za-z0-9_])")
        edits: list[Edit] = []
        for path in self.paths:
            before = self.text(path)
            after = pattern.sub(new, before)
            if after != before:
                edits.append(Edit(path, before, after, f"rename {old} to {new}", self.states.get(path)))
        return edits


def _verify_i3() -> None:
    proc = subprocess.run(["i3-msg", "-t", "get_version"], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError("i3 is not answering on its socket")


def running() -> bool:
    """Whether i3 answers on its socket, which is as close as it gets to a liveness check."""
    try:
        _verify_i3()
    except Exception:
        return False
    return True


def session_for(discovery: Discovery, guard: Guard | None = None) -> I3Session:
    return I3Session(discovery, guard)
