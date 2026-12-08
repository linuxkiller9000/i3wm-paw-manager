# Previews: the picture of a look, and what it cannot show

A preview is a real desktop: Xvfb, i3 with a candidate config, picom, polybar,
dunst and rofi, a fixed set of windows, one neutral backdrop, a capture. It is
never drawn by hand, and the strip under it says so on itself.

Status: v1. The renderer exists and renders; the preset engine does not, so a
candidate is a hand-written directory of configs under `previews/candidates/`.
When the preset engine lands it writes the same directory and nothing here
changes.

## The contract

A committed picture is `<name>.png` with `<name>.json` beside it. The sidecar
holds the candidate's hash, the renderer's version, the image's own hash, the
versions of the tools that drew it, the fonts it resolved, the annotations, the
timings, and the reasons the picture is not reproducible.

Three things are checked, and only three:

1. `candidate_sha256` is the hash of the candidate directory now.
2. `renderer_version` is `RENDERER_VERSION` in `src/i3paw/render/harness.py` now.
3. `image_sha256` is the hash of the picture on disk.

**A fresh render is never compared with a committed one.** A bar with a clock in
it, a notification stamped with the time it was sent, a compositor whose fade is
somewhere different every capture: two renders of one candidate are different
files, and `docs/presets.md` already says so. What makes a picture stale is the
candidate changing or the renderer changing, and those are the two the contract
compares. `tests/test_render.py` fails the build on either, and
`scripts/render-previews --check` says the same thing from a terminal.

Bump `RENDERER_VERSION` when a change to the renderer changes what the picture
looks like: the window set, the backdrop, the strip, the screen size, the order
things are started in. Not for a docstring. The sidecar also records a hash of
the renderer's own source, which is for reading by hand rather than for the
test, because it changes when a comment does.

## What a render does, in order

1. A sandbox `HOME` under a temporary directory, holding copies of the
   candidate's configs. Every write is refused unless it lands inside it.
2. `Xvfb` at a fixed size on a display from `:90` up, chosen by asking the
   server rather than by trusting a lock file.
3. A private session bus, so nothing the render starts can reach the user's.
4. i3 with the candidate config plus the harness's own `for_window` rules. The
   candidate's `exec` lines are dropped: a candidate is data, and a picture is
   not a reason to run it.
5. picom, polybar and dunst with the candidate configs, each one watched for the
   thing that says it is working, not for the process being alive.
6. The backdrop, set after the compositor: a compositor takes the root window
   over when it starts, and a wallpaper set before that is one nobody sees.
7. The fixed window set, the launcher over it, a settle, `scrot`, and the strip.

The fixed set is the same for every candidate so two pictures can be compared:
two tiled terminals, a floating clock, a dialog, a GTK widget factory when
`gtk3-widget-factory` is installed, a notification, and rofi. The window
contents are the harness's own sample text in neutral greys, and the strip says
so: a look styles frames, the bar and the notifier, not the programs inside
them.

## What it cannot show, and says so instead of pretending

- Anything with time in it: hover, focus transitions, fading, animations. A
  still cannot show them, so the strip lists the ones the candidate configures.
- Multi-monitor layouts.
- His own wallpaper, unless a candidate ships one. A candidate's wallpaper is
  drawn as an inset in the strip, never swapped in: a different backdrop per
  look makes two pictures incomparable.
- GTK4 and libadwaita apps, unless one is installed to put in the picture.
- Qt apps, browsers, and anything with its own hardcoded styling.
- Per-app rules in dunst and picom: the picture shows a standard window set.

Everything else that is missing is in the strip: a font family that is not
installed (with the family `fc-match` would really use), an icon, cursor or GTK
theme with no directory, a component that is not installed, an effect the
machine cannot do, a config the tool itself rejected, and a daemon that ran but
ignored settings because it is older than the candidate.

## Why a render is not byte-reproducible

The sidecar lists the ones that apply to each candidate. In general: a clock,
date, CPU, memory, network or volume module in the bar; the time on the
notification; font antialiasing, which differs between machines and between
font sets; the compositor's frame timing at the capture; and a click or a hover,
which is not in a still.

## Timings, measured

On the machine this was built on (Ubuntu 22.04, Xvfb, i3 4.22, polybar 3.5.7,
picom 9, dunst 1.5, rofi 1.7.1), at 1920x1080, one render is **2.9 to 3.5
seconds**:

| stage | ms |
| --- | --- |
| Xvfb answering | 42 |
| private session bus | 40 |
| i3 answering on its socket | 91 |
| picom compositing | 46 to 160 |
| polybar's window | 50 to 108 |
| the fixed window set | 470 to 650 |
| settle | 800 (fixed) |
| capture with scrot | 87 to 158 |
| the strip and the sidecar | 60 |

The desktop, not the capture, is the cost, which is what the plan expected. The
first render of a session is slower than later ones because the font cache is
cold.

## Running it

    scripts/render-previews              # every candidate
    scripts/render-previews mocha        # one
    scripts/render-previews --check      # fail if a committed picture is stale

From Python: `i3paw.render.render_candidate(directory)`. `I3PAW_PREVIEWS` points
the default directories somewhere else, which is what the tests use.

## Known limits of this machine, and what the strip says

- dunst 1.5 predates the `origin` setting. Left alone it puts a notification at
  the top right, which is where the bar is, so the render's own copy of the
  config is moved to the bottom-right with an X11 geometry string, the one form
  1.5 understands, and the strip says so. Every picture here therefore shows the
  notification at the bottom right; none of them shows one across the top. The candidate keeps the
  values the app would really write: the render adapts to the dunst it has, the
  look does not change. On dunst 1.6 or later nothing is moved.
- The floating `xclock` sits in the free corner at the bottom left. It used to
  be placed under the bar, where the tiled windows covered it, and a picture
  that lists a floating window it does not show is a small lie.
- picom 9 needs `--experimental-backends` for corner-radius and the kawase blur
  methods, and the harness passes it for a version 9 picom. Without GL the
  compositor is restarted on the xrender backend, and the strip says blur is not
  applied.
- i3 4.22 decides whether a config is v4 from a short list of marker lines, and
  converts anything else from v3 at startup. A candidate without
  `# i3 config file (v4)` is silently converted, which means the picture is of a
  config that is not the file. The renderer reports that as a failure in the
  strip.
