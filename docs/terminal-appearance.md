# Terminal appearance: what is written, what is only reported

This is the terminal slice of the expansion (plan phase E, plus Xresources as a
channel from phase G). It covers alacritty's TOML, the X resources that decide
font rendering and the pointer, and xterm's and urxvt's colours through the same
file. Everything else that is recognised is reported and never written.

## The one correction to `docs/scope.md`

`docs/scope.md` says "foot and alacritty first, because those are the two in
daily use". foot is a Wayland terminal (its own description: a Wayland terminal
emulator) and cannot draw a window on i3, so it cannot be an i3 target at all.
alacritty is the first target; foot stays a recorded preference and is reported
as out of scope with that sentence. `docs/scope.md` still carries the old line;
the integrator should amend it, not this file.

## What is written

| terminal | file | how | gate |
| --- | --- | --- | --- |
| alacritty | `$XDG_CONFIG_HOME/alacritty/alacritty.toml`, `~/.config/alacritty/alacritty.toml`, `~/.alacritty.toml`, `/etc/alacritty/alacritty.toml` | TOML, line by line | schema, then the real binary |
| xterm | `~/.Xresources` (or `~/.Xdefaults`) | `XTerm*` resources | schema, then `cpp` |
| urxvt | the same file | `URxvt*` resources | schema, then `cpp` |
| every Xft app | the same file | `Xft.*`, `Xcursor.*` | schema, then `cpp` |

Recognised and **not** written, each with the reason shown in the app: kitty,
Ghostty, WezTerm (Lua), xfce4-terminal, Konsole, GNOME Terminal (dconf), st
(compiled in), foot (Wayland).

## How the terminal is found

Strongest evidence first, and every piece of it is shown on the page:

1. the i3 binding that launches a terminal, with i3's own `set $var` values
   expanded (`bindsym $mod+Return exec $term` is the fixture's real shape);
2. an existing config file;
3. a running process (`/proc/*/comm`);
4. an installed binary;
5. `$TERM` / `$TERM_PROGRAM`;
6. a choice pinned in the app, kept in `$XDG_DATA_HOME/i3paw/terminal.json`,
   which wins over all of the above because it is the one thing a person said.

A tie between two weakly-evidenced terminals is reported as a tie rather than
settled silently. foot is never chosen. st can be chosen, because it really can
be the terminal in use, and the app says plainly that nothing can theme it.

## The gates, and what each cannot catch

**alacritty has no validator flag.** More than that: it does not fail on a bad
config. `alacritty/src/config/mod.rs` loads with

```rust
config_path.as_ref().and_then(|config_path| load_from(config_path).ok())
    .unwrap_or_else(|| UiConfig::default())
```

so an invalid file is logged as `Unable to load config <path>: <error>` and
alacritty starts with its defaults, **exit status 0**. The exit code therefore
proves nothing, and the gate is:

* the schema check: every alacritty key in the candidate, validated by the same
  `validate()` the editor and the loader use, against the values `alacritty(5)`
  documents;
* then the real binary: `alacritty --config-file <candidate> -e /bin/true` (under
  `xvfb-run -a` when there is no `$DISPLAY`), reading its own error line. The
  file is written first and the previous bytes are put back when alacritty
  reports an error, which is the same rollback the other tools use.

What it cannot catch: a key alacritty does not know. That is a warning there
("Unused config key"), not an error, so the app's own key list is what stops a
typo. It also cannot catch what the compositor does with `window.opacity`, or
what DPI scaling does to padding.

**X resources** are checked against the values fontconfig, Xcursor, xterm and
urxvt document, and then run through `cpp`, which is the step `xrdb` itself
performs before it merges a file: a broken `#include` or `#if` stops `xrdb` the
same way. What it cannot catch: whether an application reads the resource at all,
and whether a running window picks it up. It does not: xterm and urxvt read
their resources when they start, so the page says "a new window".

The reload is `xrdb -merge`, never `xrdb -load`. `-load` replaces the whole
resource database, which would throw away every resource another program put
there. With no `$DISPLAY` the file is written and the app says the database was
not touched.

## Imports

alacritty's own comment is the rule: imports load in order, missing files are
skipped, the importing file loads last, and a field already present in a previous
import is replaced. So the file that decides a value is the importing file first,
then the imports in reverse order, and an edit goes to that file. Relative
imports resolve against the config's own directory, `~/` against the home
directory, and nesting stops at alacritty's own limit of 5
(`IMPORT_RECURSION_LIMIT`).

A key that no file sets is written to the main config, which wins over its
imports, and the page says so.

## Fonts

A family is written only when it is installed, and the check is a comparison
because `fc-match` never fails: it answers a missing family with the family it
would substitute. The app resolves the family, compares the answer with what it
asked for, and treats a mismatch as missing. The setting is then left exactly as
it was and the page shows the family as missing. Sizes and styles are not gated:
they depend on no installed family.

## Limits worth knowing

* Only alacritty, xterm and urxvt are written. The rest are detected.
* The page does not add or remove `import` entries yet; the session has
  `plan_import()` for the preset engine to use.
* An unset integer row shows the control's own minimum, which is how the shared
  row behaves on the picom page too; it is not a value the file has.
* The alacritty probe is exercised in the tests against a fake binary that
  answers the way alacritty does, and against alacritty's source for the
  behaviour above. It has not been run against a real alacritty binary in the
  environment this was built in.
