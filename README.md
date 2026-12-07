# i3wm-paw-manager

A setting manager for i3wm: one place to change everything i3's config can do,
plus picom, plus polybar, plus the notification daemon (dunst).

Status: **phase 0, the config layer.** No window yet. What exists is the part
that must never be wrong: finding the config files, backing them up, recording
history, writing atomically, refusing to clobber a hand edit, and undoing a
change. Everything else is built on top of it.

## The safety rules this code follows

1. **One `.bak`, written once.** The first time the app is about to change a
   file it copies it to `<path>.bak` (`~/.config/i3/config.bak`). It never
   overwrites that copy afterwards, so the original stays the original even if
   the backup button is pressed again a hundred times.
2. **History in git, optional.** A local repository under
   `~/.local/share/i3paw/backup` records one commit per applied change. If git
   is not installed or is switched off, timestamped snapshots under
   `~/.local/share/i3paw/snapshots` do the same job. Undo works either way and
   is itself recorded, so history only grows.
3. **Nothing outside the configs is tracked.** Files are mirrored into the
   repository by absolute path, so a stray file in your home directory can
   never be swept in.
4. **Atomic writes.** Temp file in the same directory, fsync, rename over the
   target, fsync the directory. A crash mid-write leaves the old file intact.
5. **A hand edit is never clobbered.** Every read is fingerprinted. If the file
   changed on disk before the app writes, the write is refused.
6. **Validate, then write, then reload, then verify.** If validation, reload or
   the post-reload check fails, the previous bytes go back and the rollback is
   recorded.
7. **Unknown settings survive.** Every parser keeps unknown keys, comments,
   ordering, spacing, CRLF line endings and a missing final newline, and gives
   back the exact bytes it was handed when nothing changed.
8. **One writer at a time.** A second copy of the app refuses to start.

## What the parsers cover

| file | dialect | notes |
| --- | --- | --- |
| i3 | line directives, blocks, `include` | no inline comments: i3 only treats a line starting with `#` as a comment, which is why `background #1e1e2e` is a colour and not a comment |
| picom | libconfig | groups, lists, arrays, `@include`, `#` `//` `/* */` comments |
| polybar | INI | `;`/`#` comments, `include-file`, `include-directory`, `inherit` |
| dunst | INI (GLib key file) | no inline comments, `[rule]` sections, `dunstrc.d/*` drop-ins |

## Try it

```
pip install -e ".[dev]"
i3paw                 # or: i3paw doctor --json
pytest
```

`i3paw doctor` is read-only. It prints where each config was found, what it
includes, whether a backup exists and how many changes are recorded.

## Layout

```
src/i3paw/parsers/   one parser per dialect, all byte-faithful
src/i3paw/config/    discovery, backups, history, atomic write, apply pipeline
tests/fixtures/      real-shaped configs for all four tools, with the traps
```

## Known limitations

* No GUI yet. Phase 1 is the i3 settings editor on top of this layer.
* The prototype UI is not runnable until phase 1 wires the real layer. The two
  modules that could destroy a backup (`config_parser.py`, `backup_manager.py`)
  and the tabs that imported them are deleted, so nothing in the tree can reach
  the old backup path. Git history keeps them. What remains is the shell
  (`ui_main.py`) and the stylesheet (`style.qss`), which phase 1 ports to
  PySide6 and builds on.
* picom `rules` and `animations` round-trip intact but have no editor yet.
* dunst and polybar values keep their quotes and spacing verbatim; the editors
  will read and write them in that form.
