# Presets: ready made looks, and saved setups

Status: design only. No preset code exists yet, and none is written until the
polybar work (format editor, custom modules, includes) and the notifier are
done, because a preset that covers notifications cannot be written before
notifications are managed.

Two things he said on 8 December that this design is built around:

- He wants both kinds: ready made looks to pick from, and saving his own
  current setup to come back to later.
- Do not remove anything from the app. Presets only add.

## The rule this design cannot break

Nothing that already exists gets taken out: no page, no option, no section, no
setting. A preset is a list of keys to set. Every key it does not name is left
exactly as it is, and applying one can never clear a key, empty a section or
drop a module. That is the difference between a look and a reset.

Settled on 8 December: the rule does not cover a delete he clicks. A config
manager that cannot remove a module is broken, and clicking delete is him
acting, not the app removing something on its own. So the module page keeps its
Remove this module button, gated by a confirmation that names the section and
how many options go with it, in the same shape as the refusal it already gives
when a bar still names the section. Nothing else changes.

Deprecated options stay in the schema, marked as deprecated, and a preset may
not silently drop one: if a shipped preset does not mention a deprecated key, it
stays as the user has it.

## One planner, no second write path

A preset is a source of a plan, never a writer. Applying one:

1. loads the preset into a list of edits, addressed by tool, file, section and
   key;
2. hands them to the same session planners a manual edit uses
   (`I3Session.plan_mixed`, `PicomSession.plan_mixed`,
   `PolybarSession.plan_options`, `plan_module_options`);
3. runs the same validation each session already runs, and the same
   restart-and-roll-back gate: `i3 -C` on a probe for i3, a real picom run for
   picom, `polybar-msg cmd restart` plus a look for the bar;
4. shows the diff in the existing review dialog, with the validator's verdict,
   before anything is written;
5. applies through the session's own `apply`.

If presets ever grew their own writer, they would drift from the editor about
what a valid config is, and the drift would show up as a config the editor
refuses and a preset accepts.

## The shape of a preset

A preset is a document with a name, a description, and a list of settings. It
does not hold a whole config file, because a whole file is what would overwrite
things it does not understand.

```toml
[preset]
name = "Catppuccin Mocha"
description = "Dark, rounded corners, soft shadows, blurred backgrounds."

[[set]]
tool = "polybar"
section = "bar/main"
key = "background"
value = "#1e1e2e"

[[set]]
tool = "i3"
section = "colours"          # the block the key lives in
key = "client.focused"
value = "#89b4fa #89b4fa #89b4fa #11111b #89b4fa"

[[set]]
tool = "picom"
section = "options"
key = "corner-radius"
value = "12"
```

- `file` is optional and defaults to the tool's primary config, so a preset can
  name a second bar or an included file when it needs to.
- `section` is the section the key is written in: `bar/main`, `module/cpu`,
  `colours`, `options`, `wintypes`, `rules`. A key that belongs to no section
  (an i3 directive) uses the schema's own block name.
- `value` is the literal text to write, kept verbatim, exactly as the editor
  would write it.
- `covers` is not written by hand. It is computed from the tools the settings
  name, so a preset cannot claim to cover picom and then not touch it. The UI
  shows it: "This preset changes i3, the bar and picom. Everything else stays
  as it is."

## Shipped looks

Data in the repo, under `presets/looks/`, versioned with the code, reviewed like
code. A test walks every shipped preset on every build and asserts:

- every `tool` is one the app manages;
- every `section` exists in that tool's schema, and every `key` is a key that
  section takes;
- every `value` passes the same `validate()` the editor uses, including colours,
  fonts and enums;
- no preset names a key the schema marks deprecated without saying so;
- the target section exists in the fixture config the test runs against.

A preset naming a key that does not exist fails the build, not his session.

What a look may touch, and what it may not:

- May: colours, gaps, border widths and colours, corner radii, opacity, blur,
  shadows, bar background, foreground and separator colours, bar radius, line
  and border sizes, font *sizes*.
- May not: key bindings, `exec`/`exec_always` lines, module lists, monitor
  names, tray position, socket paths, font *families*, or anything else that
  depends on the machine or on what he wants to run. A look changes how things
  look, never what runs or where it sits. A font family a machine does not have
  is a bar that renders nothing.

Proposed shipped looks, six, each covering i3, polybar and picom:

1. **Catppuccin Mocha**: dark base, blue focus, radius 12, blur on, shadow soft.
2. **Catppuccin Latte**: the light one, for daylight; same shapes, light colours.
3. **Gruvbox dark**: warm, no blur, radius 0, thicker borders.
4. **Nord**: cool, radius 6, blur on, low shadow.
5. **Tokyo Night**: deep blue, radius 10, blur on, purple focus.
6. **Flat**: the contrast case. No radius, no blur, no shadow, hairline borders,
   flat bar. It exists so the range is visible and so someone who wants the
   decoration off has one click for it.

Each sets around 25 to 40 keys in total, which is what a look actually is; the
rest of the config, which is most of it, is untouched.

### Every look sets the same keys

Additive presets normally make order matter: a key only one look sets survives
when another look is applied over it. That is not what someone switching between
looks expects. So all six shipped looks set an identical key set, which makes
applying any look fully determine the look state and order stop mattering.

The test: apply each look to a clean config, and apply each look to the result
of every other look, and assert the two results are byte-identical. If a look
cannot fill the same key set as the others, that is reported as a named key with
a reason rather than left as a difference between two looks.

### A picture of each look

Every shipped look ships with a rendered preview, and it is rendered, never
drawn. A mockup that does not match what applying the look does is the worst
artifact in the project, because the preview is exactly what someone picks a
look on.

The render: Xvfb at a fixed size, i3 running the candidate i3 config, polybar
running the candidate bar config, picom running the candidate picom config, a
fixed set of windows, then capture. The same machinery the picom gate already
uses.

What each capture shows, and the same for all six so they compare:

- a tiled layout with at least two windows and one floating window, so gaps,
  borders, corner radius and shadow are all visible;
- the bar with a few modules, so bar colours, radius, separators and font size
  show;
- a neutral wallpaper, so opacity and blur are visible rather than lost against
  black;
- the same window set, screen size, font and wallpaper in every look. Font
  families are out of looks anyway, so the font is constant by construction.

Determinism: each preview is committed next to its look in `presets/looks/`,
with a sidecar recording the hash of the look file it was rendered from. A test
walks every look, hashes it, and fails when the sidecar hash does not match, so
changing a look without re-rendering its preview fails the build the same way a
preset naming a missing key does. A fresh render is never byte-compared to the
committed image: a clock module or a compositor's rounding will differ run to
run, and the hash is the contract. One script regenerates every preview, so
re-rendering after a change is one command.

In the UI the picture says what it is: this is the look applied to a standard
layout, not his desktop. His own windows will look different, and nobody should
be surprised by that.

A saved setup gets no such picture. It is his own config, so it gets a live
preview from his actual files when that is cheap, and nothing when it is not.
His real config is never rendered in a sandbox and presented as a screenshot of
his desktop.

## Saved setups

`Save this setup` captures the current values of every key the app manages into
a preset under the user's data directory (not the repo). Each entry records
`file`, `section`, `key` and the value as the file spells it, so a restore can
say what it will overwrite:

```
[module/cpu] warn-percentage   90  ->  75
[bar/main]   background        #1e1e2e  ->  #181825
```

Restoring refuses when the target section no longer exists, and says which one,
rather than recreating it: a section that is gone was a decision, and silently
bringing it back with old values is the app undoing an edit he made.

Saving is explicit about what it captured: the tool list, the number of keys,
and the time. A saved setup can be partial the same way a look can, by saving
only what the current page covers, and it says which tool that was.

## A preset is not a backup

The UI says it on the preset page, in the same voice as the rest:

> A preset is a look, not an undo. Your previous files are kept as `.bak` and in
> the local git history. Discard and the history are how you go back.

Presets make no promises about restoring a config that was broken by something
else, and they must not be presented as if they did.

## Settled

- A saved setup is local only. There is no cross-machine restore: the values
  that travel badly are exactly the machine-specific ones.
- A look may not stage alongside hand edits on the same file. It obeys the
  existing one-page-per-file rule, which needs no new code.
- The module page keeps its Remove button, behind a confirmation that names the
  section and its option count.
- Font sizes are in a look; font families are not.
