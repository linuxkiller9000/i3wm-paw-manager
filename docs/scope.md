# Scope: what this app manages, and the answers it was built on

The answers given when the plan was accepted, written down so a later page, a
preset or a detector can be checked against them instead of against memory.
Where a decision is a limit, the limit is stated as a limit.

## The platform

X11 and i3. Everything the app edits is one of four configs: the i3 config,
`picom.conf`, the polybar config and `dunstrc`.

niri is not in scope at all: no page, no detection, no note about it.

## The applications that matter

foot, alacritty, thunar, yazi, zen, firefox, telegram, vscode, lutris, steam.
These are the programs a key binding, a launch or a bar module is likely to name,
and the ones a detection check is worth writing for.

## Terminals

alacritty first: it is the one in daily use and the one this app writes, and it is
the only terminal with a page. foot is recorded and not built for, because foot is
a Wayland terminal and this desktop is i3 on X11, so there is nothing here for it
to run on; it stays in the detection list and nothing more is written for it.
Other terminals are recognised and reported, not written.

## GTK

He runs xfce and thunar, so GTK matters there; he is not a GNOME user. The app
supports what GTK can honestly support: keys a GTK settings file really holds and
thunar's own config. Everything else is detected and reported rather than
written, and libadwaita is not worth days of work. A setting the app cannot write
honestly is reported as unsupported, never faked with a line nothing reads.

## Fonts

Inter for the interface, JetBrains Mono for monospace. Families are applied only
when they are installed: if a family is missing, the setting is left as it is and
the missing family is reported. No silent substitution: nothing falls back to
another family and says nothing about it.

## Qt

Out of initial scope. Nothing outside the app's own managed configs is touched
for Qt: no `qt5ct` or `qt6ct` config, no environment files, no stylesheet aimed at
other applications.

## The lightweight preset

A look, plus a profile it is held to. The look sets Flat's colours with xrender,
no blur, no shadows and full opacity; the profile is a list of named checks over
the settings a plan would write, so a config that turns blur or a fade back on
fails by naming the line and what it read. What the profile does not do is change
module update intervals: that was in an earlier draft of this page and nothing in
the code does it, so it is not promised here. Whether the profile should also
change intervals is a question for him, not something to build on a guess.

Whether a machine is actually lighter is measured, not asserted: the harness in
`presets/measure.py` starts a real X server, runs the real compositor on a given
config, keeps a window moving and reads the compositor's own CPU time. What it
measures is Xvfb and one window, which is enough to compare two configs and not
enough to promise what his desktop will do.

## Gruvbox

Dark, with faded accents: the muted accents, not the saturated ones.

## Removal

The standing rule is: do not remove anything from the app. The reading the app is
built to is that the rule is about its capabilities, not about a delete he clicks
himself. So Remove exists for a rule, a module or a binding, and only behind a
confirmation that names what goes and says the previous file is kept as `.bak`.
Nothing removes itself, and nothing removes a setting he did not point at.

## Notifications

The page edits `dunstrc` and its drop-ins, and it also talks to the running
daemon: it reports whether dunst is running and paused, how many notifications
it is showing, holding and remembering, and it can send a test notification,
pause and resume, close what is showing, and bring the last one back.

The rules page is about the rule sections in that file, and it says the one
thing about them that is easy to get wrong: a rule with no filter matches every
notification, and dunst applies rules in file order, so a later rule wins over
an earlier one that set the same key. A rule is described in words rather than
in keys ("matches when the application is Spotify and the icon is spotify"), a
rule can be moved a place earlier or later, and a rule with no filter says so
instead of looking like a rule with a filter it does not have. Moving a rule
carries the section's own lines and nothing else.

What it can ask is read from the `dunstctl` that is installed, not assumed:
dunst 1.5 has no `count` and no `history`, so on that daemon the page shows no
counts and offers no history button rather than zeros and a button that fails.
With no dunst running, or no `dunstctl`, the page says which of the two it is
and leaves the buttons disabled. Nothing there writes a config, and a session
action is not a setting: it does not survive the daemon restarting.

## Ground rules for every write

- No test and no development run touches a real config: the suite works on
  fixture copies and fails if a real file moves.
- A write keeps the previous file as `.bak`, and the app's own history is a local
  git repository it commits to.
- A change goes to the file that decides the value, not to the first file that
  mentions the key.
- Values keep their quotes and spacing as the file spelled them.
- What a tool cannot check is said plainly: picom has no dry-run, polybar and
  dunst have no validator, so the app says what its own check covers.
