# Presets: ready made looks, and saved setups

A preset is a list of keys to set. It is never a whole config file, and it is
never a reset.

Two kinds, both his: the seven looks that ship with the app, and a setup he
saves from his own machine to come back to later.

## The rule this cannot break

A preset names the keys it sets. Every key it does not name is left exactly as
it is, and applying one can never clear a key, empty a section or drop a module.
That is the difference between a look and a reset, and it is his standing rule,
not a preference: a preset never overwrites a setting it does not name.

The rule does not cover a delete he clicks. A config manager that cannot remove
a module is broken, and clicking delete is him acting, not the app removing
something on its own. So the module page keeps its Remove this module button,
gated by a confirmation that names the section and how many options go with it.

Deprecated options stay in the schema, marked deprecated. A preset may not
silently drop one: a deprecated key the preset does not mention stays as he has
it.

## Components, not files

A component is the thing a person sees, not the file it lives in: the bar is
polybar, the compositor is picom, the launcher is rofi. There are eleven:

| id | label | what it covers |
| --- | --- | --- |
| `i3` | The window manager | gaps, borders, colours, fonts of the frame |
| `picom` | The compositor | shadows, blur, opacity, corners |
| `polybar` | The bar | geometry, colours, fonts, modules' appearance |
| `dunst` | Notifications | the notification window and its rules, where a rule with no filter matches every notification |
| `rofi` | The launcher | the launcher's window, colours and font |
| `terminal` | The terminal | colours and font of the terminal he runs |
| `gtk` | GTK applications | the GTK theme and its settings |
| `icons` | Icon themes | the icon theme in use |
| `cursors` | Cursor themes | the cursor theme and its size |
| `wallpaper` | The wallpaper | the image behind the windows |
| `fonts` | Fonts | the families and sizes other components use |

A look is filtered by component before anything is planned, so "apply only the
bar" and "leave GTK alone" are filters on this list rather than special cases
inside the engine. Adding a component is a line in `presets/components.py` and
an adapter that serves it.

The tool and the component are not the same axis, and the split is deliberate:
the terminal adapter serves `terminal`, `fonts` and `cursors`, the GTK adapter
serves `gtk`, `icons`, `cursors` and `fonts`, and the wallpaper adapter serves
`wallpaper` alone. That is why "leave my cursors alone" works even though
cursors are set in two different files.

## The shape of a preset

A preset is TOML with four kinds of entry, and the reader refuses anything else.
Every refusal names the line and the entry, because the person reading it has
the file open.

```toml
[preset]
id = "catppuccin-mocha"
name = "Catppuccin Mocha"
version = 1
description = "Dark, rounded, blurred, soft shadows."

[[set]]
tool = "polybar"
section = "bar/main"
key = "background"
value = "#1e1e2e"

[[font]]
target = "polybar.bar"
size = 10

[[asset]]
kind = "icon-theme"
name = "Papirus-Dark"
on_missing = "skip"
```

The rules the reader enforces, and why:

- **The TOML subset is strict.** A key it does not know is refused rather than
  ignored, because an ignored key is a look that quietly does less than it says.
- **`value` is a quoted string, always.** `10` and `"10"` are the same thing to
  the tools, but only one of them survives a round trip through the writer with
  the quotes and spacing the line already had.
- **A `[[set]]` must name a tool the app knows and a key that tool's schema has.**
  An unknown key is a refusal, not a skip, because a look that names a key
  nothing writes is a look that lies about what it does.
- **A section is checked against the file it is going into.** A `[[set]]` naming
  a section the config does not have is refused with the section named, except
  where the tool itself creates it (i3's `colors { }` inside `bar { }`).
- **A font target is one of the fixed slots**: `i3.title`, `i3.bar`,
  `polybar.bar`, `dunst.global`, `rofi.window`, `gtk.ui`, `gtk.mono`,
  `terminal`. A look may name a family and a size; it may not invent a slot.
- **Asset kinds are `font`, `icon-theme`, `cursor-theme`, `gtk-theme`.** The GTK
  theme is the fifth gate kind, and it is searched under `themes/` because that
  is where a GTK theme lives, not under `icons/`.
- **`on_missing` is `skip` or `fail` and nothing else.** `skip` reports the
  missing asset and carries on; `fail` refuses the whole look. There is no
  third behaviour, so no look can be half applied by accident.
- **A wallpaper is `generated` or `file`.** A generated one is drawn by this
  app from the look's palette, so a shipped look never depends on a file that
  might not exist.

An imported file goes through this same reader and the same vocabulary as a
shipped look, so a file someone sends cannot do more than a look can do.

## One planner, no second write path

A preset is a source of a plan, never a writer. `presets/engine.py` turns a
document into one plan per adapter, plus the list of entries that will not land
and why, and that is what the review shows and what the transaction then runs.
Applying a look:

1. loads it into a list of edits, addressed by tool, file, section and key;
2. hands them to the same session planners a manual edit uses
   (`I3Session.plan_mixed`, `PicomSession.plan_mixed`,
   `PolybarSession.plan_options`, `DunstSession.plan_mixed`);
3. runs the same validation each session already runs, and the same
   restart-and-roll-back gate: `i3 -C` on a probe for i3, a real picom run for
   picom, a restart plus a read-back for the bar and the notifier;
4. shows the coverage table and the diff, with the validator's verdict, before
   anything is written;
5. applies through the session's own write, verify and restore.

If presets grew their own writer they would drift from the editor about what a
valid config is, and the drift would show up as a config the editor refuses and
a preset accepts.

The filters all happen in that one pass: a component left out, or asked for
alone, never reaches an adapter at all; a tool with no adapter in this build is
reported by name instead of silently dropping its entries; a font family that is
not installed is dropped from its slot and named, while the size and weight
still land, because that is his rule.

## The seven looks

`catppuccin-mocha`, `catppuccin-latte`, `gruvbox-dark-faded`, `nord`,
`tokyo-night`, `flat`, `lightweight`.

Every one sets the same 62 keys. That is the promise that makes switching
complete: applying any look from any other look produces the same bytes as
applying it from a clean config, and a test applies each of the seven from a
clean fixture and from every other look and compares the files byte for byte.
Hand-writing seven files is how a key ends up in six of them, so
`scripts/gen_looks.py` writes all seven from one list of axes, and a test walks
every shipped look so a stray key fails the build.

**A look names no picom backend.** The backend is the one option that depends on
the machine: glx is right on most machines and is refused outright by a build
compiled without GL. So the look names none, the adapter sets one only where the
config has none, and only to a value the installed picom prints in its own
`--help`, glx before xrender. The page says which backend is in use, so nothing
is hidden.

## The store

Three places, and the difference between them is who may write:

- **shipped** looks sit read-only beside the module, in `presets/looks/`;
- **saved** setups live under `~/.local/share/i3paw/presets/`;
- **imported** files go through the same reader as everything else.

A shipped look cannot be overwritten by saving over it: the save is refused with
the id named and told to pick another. Export is the one place a look can be
refused for a reason that is not about the document being wrong: a value that
only means something on this machine, an absolute path or a wallpaper file,
would produce a file that fails on the next machine for a reason nobody can see,
so export names it instead of writing it.

## The transaction

The order is fixed: check, write, reload, verify, and undo in reverse when a
step fails.

- Every file written is backed up by renaming the original to `.bak` first, so
  what was there before is still on disk after a successful apply.
- A failure at any step puts back every file already written, and the report
  says which step failed and why.
- The report is a verdict line, then one line per step, then whether anything
  was restored. That is the text the page shows after an apply.
- A tool whose reload helper is not installed (`dunstctl` on a machine without
  it) is not a failure: the file is written and verified, and the step says the
  running instance was not told. Undoing a correct write because a helper is
  missing was wrong, and it is fixed.
- Staging changes on two pages that touch the same file is refused with the file
  named, not merged.

## What a look spans

A look is not a colour collection: it sets the same keys across the window
manager, the compositor, the bar, notifications, the launcher, the terminal and
GTK's settings, and it names the three themes the desktop draws with. The same
key set in all seven is what makes switching complete, and a test holds it.

- **The launcher (rofi)** takes colours and dimensions only, on its window, its
  list and its two element states. The `@theme` line is never touched: the theme
  a config names is his, and a look sets what the file already overrides.
- **The terminal** takes the foreground, the background and the sixteen palette
  colours, written to alacritty's config. That palette is most of what makes
  Latte and Mocha read differently from each other, so the previews draw the
  terminal in it instead of in the harness's neutral greys.
- **GTK** takes its settings — the dark preference, animations, the decoration
  layout, header bars and the cursor size — and the theme, icon and cursor names
  as *assets*. A look names them and the asset gate checks they are installed,
  so a name is a request, not a claim about this machine.
- **Fonts** are a size per slot, and a family only when it is installed. The
  slots are i3's title and bar, polybar's bar, notifications, rofi's window and
  GTK's UI font. GTK3 has no monospace key, and alacritty keeps a family and a
  size in two keys where a slot carries one, so those two slots are not in the
  looks rather than half-written.
- **No look names a wallpaper.** A path in a look is a path on one machine, and
  the format's other choice — a generated wallpaper — has no adapter that turns
  a `[[wallpaper]]` entry into a change yet, so a look naming one would be
  reported as skipped. The looks leave the wallpaper alone; the previews show
  each look's own image as the strip's inset and nothing more.

## The Looks page and the diff dialog

The page lists the seven looks, with the heading, the description and a summary
of what the look touches. Each component is a checkbox, so a look can be applied
without its wallpaper, or with the bar only. Two buttons:

- **Review the changes** opens the diff dialog: the verdict at the top, then the
  coverage table, which is one row per key the look sets with what it reads now
  and what it will read, then the diff itself. Apply is disabled unless the look
  would actually change something, so a look applied twice cannot look like it
  did work.
- **Apply** writes through the transaction and puts the report on the page.

A component left out is named in the dialog's verdict rather than silently
missing from the table.

## What each check does, and what it cannot catch

This is the honest list. Each tool's page says the same thing about itself.

**i3.** The check is `i3 -C` on a candidate copy. It catches syntax errors, an
unknown directive, a bad colour and a malformed criteria. It cannot catch a
directive that parses but does nothing, or a value the directive accepts and
then ignores. The probe is written beside the config, because i3 resolves
`include` relative to the including file and a probe in `/tmp` fails on every
include the real config relies on. i3 4.22 also silently converts a config that
lacks the `# i3 config file (v4)` marker, so the preview renderer checks for
that marker and reports it rather than rendering a converted file.

**picom.** There is no dry run, so the check starts picom on the candidate and
reads what it says. It catches libconfig syntax errors, an unknown backend or
blur method, a malformed condition in rules or exclude lists, and a config that
never sets `backend`. It cannot catch a value of the wrong type, a key picom
does not know, a number outside its range, or a window type that is not one of
the fifteen: picom 13 ignores all of those silently, and the schema is the only
thing checking them.

**polybar.** There is no validator. The check is the app's own parser plus a
restart and a read-back of the values it wrote. It cannot catch a key polybar
would reject at startup, which is why every key is checked against the schema
first. Values keep their quotes and spacing exactly as the line had them.

**dunst.** There is no validator. dunst reads a base `dunstrc` and then
`<dunstrc>.d/*` alphabetically, last value wins, so a change is written to the
file that actually decides the value. Two things worth knowing, both found by
reading its source rather than its manual: the manual and `settings_data.h`
disagree about `markup`, `alignment`, `icon_position`, `word_wrap` and
`progress_bar_horizontal_alignment`, which the manual calls global and the
header makes rule-only, and the header wins; and a key that was removed is
reported with its replacement named, never as a typo.

**rofi.** No dry run. The real gate is `rofi -rasi-validate`, which fails on
warnings too, and it is not installed here, so the page says it checked with the
app's own parser only. Two rasi facts the page states: `@theme` discards
everything above it, so edits go below it and dead values are badged; and
behaviour (`modi`, `icon-theme`) is read, never written.

**alacritty and the terminals.** alacritty exits 0 on a bad config, so its exit
code proves nothing and the app's own reader is the check. foot is Wayland-only
and is not offered. The terminal pages carry the same notes as the others.

**GTK and the assets.** `xprop -root _XSETTINGS_S0` does not find the XSETTINGS
manager: the property lives on an unnamed child window, so the app asks the
child. `fc-match` never fails, so a font is compared rather than validated.
nitrogen is not offered, and Wayland-only setters are not offered. The Appearance
page states the limits rather than hiding them: libadwaita applications ignore
much of a GTK theme, GTK2 has its own theme path, a Flatpak app sees only the
themes its permissions allow, and a Qt application needs a matching style.

## What a look may not do

- It may not name a key the tool's schema does not have.
- It may not name a font slot that is not one of the eight.
- It may not name a picom backend, for the reason above.
- It may not write a value that only means something on this machine, because
  export would produce a file that fails elsewhere.
- It may not remove anything.

## Decisions made here, so they can be argued with

- **Eleven components and the tool-versus-component split.** A component is what
  he sees; three adapters serve four shared components between them.
- **The strict TOML subset.** Unknown keys are refused rather than ignored.
- **`value` is a string.** The writer needs the text, not a number.
- **`on_missing` has two values.** A third would mean a look could be half
  applied.
- **dunst's `frame_color` is set per urgency**, and `separator_color` is set to
  `frame`: the schema reads `settings_data.h`, and that header gives
  `separator_color` three values, `auto`, `foreground` and `frame`. A hex there
  is not a value dunst has, so the look uses `frame`.
- **The GTK theme is searched under `themes/`**, not `icons/`.
- **polybar colours take alpha.** The group text promised `#RRGGBB` and
  `#AARRGGBB` and the check refused the eight-digit form; alpha is now a
  per-setting property, and i3 does not opt in because i3 takes six digits only.

## Things this app got wrong, kept here because they are the reason for the code

- **i3 bar `height` was written `34 px`.** Inside `bar { }` i3 takes a bare
  number, so the whole candidate config was refused. `tray_padding` and the rest
  genuinely take `px`, so the exception is that one key.
- **Every check that ran a tool wrote its probe to `/tmp`.** i3, picom and
  Xresources all resolve includes relative to the file, so every include failed
  and a fine config was refused. All three now write the probe beside the file
  they stand in for. rofi already did, with the reason in its docstring.
- **The picom adapter answered "was picom running" from whether picom was
  installed**, so after every change it claimed the compositor had stopped. It
  now says it does not know.
- **A missing `dunstctl` undid a correct dunst write.** It is a note now.

## Previews

A look's preview is rendered, never drawn, and `docs/preview.md` says what a
preview can and cannot show: this look on a standard layout, not his desktop, no
GL in the sandbox so blur and fading are configured but not visible, dunst 1.5
having no origin setting, so the render puts the notification bottom-right with
an X11 geometry string rather than letting it cover the bar. Two renders are never compared byte for
byte; the sidecar beside each picture carries the candidate hash, the image hash,
the renderer version, the tool versions and the reasons two renders differ.

Each of the seven looks has a candidate directory and a picture, and
`previews/looks.json` ties them together: the look file's sha256, the
candidate's sha256 and the renderer version. A test compares all three, so a
look that changes without its preview being re-rendered fails the build instead
of shipping a picture that describes a look nobody has any more.
`scripts/make-candidates.py` rebuilds the candidates from the looks through the
engine and the adapters, and `scripts/render-previews` renders them.
