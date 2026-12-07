"""picom: every option its config file takes, grouped as its man page does.

The list is picom 13's own: the option table in ``src/options.c``, the
config-file lookups in ``src/config_libconfig.c``, and the entries documented in
``man/picom.1.adoc`` and the shipped ``picom.sample.conf``. Each entry carries
the kind of value picom parses, the range its documentation states, and the
default picom 13 initialises. Two of those defaults disagree with the sample
config's own comments (``shadow-radius`` and ``use-damage``); the initialiser
wins because it is what picom actually does, and the entry says so in ``note``.

``wintypes``, ``rules`` and ``animations`` are structures, not scalars, and are
marked BLOCK so the flat form leaves them to their own pages.
"""

from __future__ import annotations

from .model import BLOCK, BOOL, COLOR, ENUM, FLOAT, INT, PATH, STRING, Group, Setting

BACKEND = "Backend and performance"
SHADOWS = "Shadows"
FADING = "Fading"
OPACITY = "Opacity and dim"
BLUR = "Blur"
CORNERS = "Corners"
BRIGHTNESS = "Brightness and invert"
RUN = "Run control"

ZERO_ONE = (0.0, 1.0)


def doc_url(setting: Setting) -> str:
    return f"https://picom.app/#{setting.doc}" if setting.doc else ""


def _bool(key: str, label: str, group: str, default: str = "no", **kw) -> Setting:
    return Setting(key, label, group, BOOL, default=default, doc=key, **kw)


def _int(key: str, label: str, group: str, default: str = "", **kw) -> Setting:
    return Setting(key, label, group, INT, default=default, doc=key, **kw)


def _float(key: str, label: str, group: str, default: str = "", **kw) -> Setting:
    return Setting(key, label, group, FLOAT, default=default, doc=key, **kw)


def _text(key: str, label: str, group: str, kind: str = STRING, **kw) -> Setting:
    return Setting(key, label, group, kind, doc=key, **kw)


# -- the eight groups ------------------------------------------------------

BACKEND_GROUP = Group(
    BACKEND,
    "Which renderer draws the screen, what it is allowed to skip, and the "
    "options that only make sense for one renderer.",
    (
        Setting(
            "backend", "Backend", BACKEND, ENUM, values=("xrender", "glx"),
            default="xrender", doc="backend",
            help="xrender is the safe fallback; glx needs OpenGL 3.3 and is better at blur and inversion. "
                 "picom 13 refuses to start when a config file does not set this.",
        ),
        _bool("vsync", "Vertical sync", BACKEND, help="Wait for the display before drawing. picom 13 takes true or false only."),
        _bool("use-damage", "Use damage information", BACKEND, default="yes",
              note="picom 13 initialises this to true; picom.sample.conf's comment says false.",
              help="Repaint only what changed. Turning it off redraws everything and can fix artifacts."),
        _bool("xrender-sync-fence", "X sync fence", BACKEND,
              help="Wait for clients' draw calls to finish. Sometimes needed on nvidia with glx."),
        _bool("force-win-blend", "Force window blending", BACKEND,
              help="Paint every window with blending, for shaders that turn opaque pixels transparent."),
        _bool("dithered-present", "Dithered present", BACKEND,
              help="Render at higher precision and dither on present. OpenGL only."),
        _bool("dbus", "D-Bus control", BACKEND, help="Allow remote control over D-Bus."),
        _bool("no-ewmh-fullscreen", "Ignore EWMH for fullscreen", BACKEND,
              help="Detect fullscreen from size and position instead of _NET_WM_STATE_FULLSCREEN."),
        _bool("transparent-clipping", "Transparent clipping", BACKEND,
              help="Make transparent windows clip what is under them like opaque windows do."),
        Setting("transparent-clipping-exclude", "Never clip transparently", BACKEND, "list",
                doc="transparent-clipping-exclude", repeatable=True,
                help="Windows that keep blending even with transparent clipping on."),
        _text("window-shader-fg", "Window shader", BACKEND, PATH,
              help="GLSL fragment shader for window contents, searched next to the config file first."),
        Setting("window-shader-fg-rule", "Shaders by condition", BACKEND, "list",
                doc="window-shader-fg-rule", repeatable=True,
                help="SHADER:CONDITION pairs. Window rules are the recommended way now."),
        _text("root-pixmap-shader", "Root pixmap shader", BACKEND, PATH,
              help="GLSL fragment shader for the wallpaper."),
        _bool("unredir-if-possible", "Unredirect when possible", BACKEND,
              help="Step out of the way for fullscreen windows, which usually helps games."),
        _int("unredir-if-possible-delay", "Unredirect delay", BACKEND, default="0", unit=" ms", minimum=0,
              help="Wait this long before unredirecting, so short fullscreen flickers do not count."),
        Setting("unredir-if-possible-exclude", "Never unredirect for", BACKEND, "list",
                doc="unredir-if-possible-exclude", repeatable=True),
        _bool("monitor-repaint", "Repaint the whole monitor", BACKEND,
              help="Repaint the monitor a damaged window is on, not just the window."),
        _bool("no-frame-pacing", "No frame pacing", BACKEND,
              help="Turn off picom's own frame pacing and leave it to the driver."),
        _int("refresh-rate", "Refresh rate", BACKEND, default="0", unit=" Hz", minimum=0,
              deprecated=True, help="Deprecated: picom reads the refresh rate from the display now."),
        _bool("glx-no-stencil", "GLX without stencil", BACKEND, deprecated=True,
              help="Deprecated in picom 13, which warns and ignores it."),
        _bool("glx-no-rebind-pixmap", "GLX without rebinding", BACKEND, deprecated=True,
              help="Deprecated in picom 13, which warns and ignores it."),
        _int("resize-damage", "Resize damage", BACKEND, default="0", minimum=0, deprecated=True,
              help="Deprecated in picom 13, which warns and ignores it."),
        _bool("xinerama-shadow-crop", "Crop shadow per monitor (old name)", BACKEND, deprecated=True,
              help="Old name for crop-shadow-to-monitor; picom 13 warns about it."),
        _text("shadow-exclude-reg", "Shadow exclude region", BACKEND, deprecated=True,
              help="Deprecated X region syntax; use shadow-exclude conditions instead."),
        _text("logpath", "Log path (old name)", BACKEND, deprecated=True,
              help="Old name for log-file; picom 13 warns about it."),
        _bool("opengl", "OpenGL (old name)", BACKEND, deprecated=True,
              help="Old switch; picom 13 warns and treats it as backend = \"glx\"."),
    ),
)

SHADOW_GROUP = Group(
    SHADOWS,
    "The drop shadow: whether there is one, how big, how dark, and which "
    "windows are left out.",
    (
        _bool("shadow", "Draw shadows", SHADOWS, help="Shadows are drawn under windows, never under desktop windows unless a wintype or rule asks."),
        _int("shadow-radius", "Shadow radius", SHADOWS, default="18", unit=" px", minimum=0,
             note="picom 13 initialises this to 18; picom.sample.conf's comment says 12.",
             help="Blur radius of the shadow, in pixels."),
        _float("shadow-opacity", "Shadow opacity", SHADOWS, default="0.75", minimum=ZERO_ONE[0], maximum=ZERO_ONE[1]),
        _int("shadow-offset-x", "Shadow offset x", SHADOWS, default="-15", unit=" px",
             help="Negative moves the shadow left."),
        _int("shadow-offset-y", "Shadow offset y", SHADOWS, default="-15", unit=" px",
             help="Negative moves the shadow up."),
        _text("shadow-color", "Shadow colour", SHADOWS, COLOR, default="#000000",
              help="A colour like #RRGGBB. This overrides shadow-red, -green and -blue."),
        _float("shadow-red", "Shadow red", SHADOWS, default="0.0", minimum=ZERO_ONE[0], maximum=ZERO_ONE[1]),
        _float("shadow-green", "Shadow green", SHADOWS, default="0.0", minimum=ZERO_ONE[0], maximum=ZERO_ONE[1]),
        _float("shadow-blue", "Shadow blue", SHADOWS, default="0.0", minimum=ZERO_ONE[0], maximum=ZERO_ONE[1]),
        Setting("shadow-exclude", "No shadow for", SHADOWS, "list", doc="shadow-exclude",
                repeatable=True, help="Windows that get no shadow."),
        _bool("shadow-ignore-shaped", "Ignore shaped windows", SHADOWS,
              help="Draw shadows for shaped windows too."),
        Setting("clip-shadow-above", "Clip shadow above", SHADOWS, "list", doc="clip-shadow-above",
                repeatable=True, help="Windows whose shadow must not fall on the window below."),
        _bool("crop-shadow-to-monitor", "Crop shadow to monitor", SHADOWS,
              help="Keep a window's shadow inside the monitor it is on."),
    ),
)

FADING_GROUP = Group(
    FADING,
    "Fading windows in and out. Animations replace this when they are set.",
    (
        _bool("fading", "Fade windows", FADING, help="Fade when windows open, close, or change opacity."),
        _float("fade-in-step", "Fade in step", FADING, default="0.028", minimum=ZERO_ONE[0], maximum=ZERO_ONE[1],
               help="Opacity added per frame while fading in."),
        _float("fade-out-step", "Fade out step", FADING, default="0.03", minimum=ZERO_ONE[0], maximum=ZERO_ONE[1],
               help="Opacity removed per frame while fading out."),
        _int("fade-delta", "Fade interval", FADING, default="10", unit=" ms", minimum=0,
             help="Milliseconds between fade steps."),
        _bool("no-fading-openclose", "No fade on open and close", FADING,
              help="Fade opacity changes only, not windows opening and closing."),
        _bool("no-fading-destroyed-argb", "No fade on destroyed ARGB", FADING,
              help="Skip the fade-out of ARGB windows that vanish without a close."),
        Setting("fade-exclude", "No fade for", FADING, "list", doc="fade-exclude", repeatable=True),
    ),
)

OPACITY_GROUP = Group(
    OPACITY,
    "Opacity and dimming: the focused window, the others, frames, and which "
    "windows count as focused.",
    (
        _float("inactive-opacity", "Inactive opacity", OPACITY, default="1.0", minimum=ZERO_ONE[0], maximum=ZERO_ONE[1],
               help="1.0 leaves inactive windows alone."),
        _float("active-opacity", "Active opacity", OPACITY, default="1.0", minimum=ZERO_ONE[0], maximum=ZERO_ONE[1]),
        _float("frame-opacity", "Frame opacity", OPACITY, default="1.0", minimum=ZERO_ONE[0], maximum=ZERO_ONE[1],
               help="Opacity of window decorations."),
        _bool("inactive-opacity-override", "Inactive opacity overrides the window", OPACITY,
              help="Let inactive-opacity win over _NET_WM_WINDOW_OPACITY."),
        _float("inactive-dim", "Inactive dim", OPACITY, default="0.0", minimum=ZERO_ONE[0], maximum=ZERO_ONE[1],
               help="How much to darken inactive windows."),
        _bool("inactive-dim-fixed", "Fixed dim", OPACITY,
              help="Dim by a fixed amount instead of by the window's brightness."),
        _bool("detect-client-opacity", "Detect client opacity", OPACITY,
              help="Read opacity from the client window as well as the frame."),
        Setting("opacity-rule", "Opacity by condition", OPACITY, "list", doc="opacity-rule",
                repeatable=True, help="OPACITY:CONDITION pairs, for example 90:class_g = 'Firefox'."),
        _bool("mark-wmwin-focused", "Count WM windows as focused", OPACITY,
              help="Treat window-manager windows as focused when they look like it."),
        _bool("mark-ovredir-focused", "Count override-redirect as focused", OPACITY),
        _bool("use-ewmh-active-win", "Use EWMH active window", OPACITY,
              help="Ask the window manager which window is active instead of tracking focus."),
        Setting("focus-exclude", "Never active", OPACITY, "list", doc="focus-exclude", repeatable=True,
                help="Windows that never count as the active window."),
        _bool("detect-transient", "Detect transients", OPACITY,
              help="Group transient windows with their parent."),
        _bool("detect-client-leader", "Detect client leader", OPACITY,
              help="Group windows by their client leader."),
    ),
)

BLUR_GROUP = Group(
    BLUR,
    "Background blur: which method, how strong, and what gets blurred.",
    (
        Setting("blur-method", "Blur method", BLUR, ENUM,
                values=("none", "box", "dual_kawase", "gaussian", "kernel"),
                default="none", doc="blur-method",
                help="dual_kawase is the cheapest good-looking one; kernel takes an explicit matrix."),
        _int("blur-size", "Blur size", BLUR, default="3", unit=" px", minimum=0,
             help="Radius for box, gaussian and kernel blur."),
        _float("blur-deviation", "Blur deviation", BLUR, default="0.84089642", minimum=0.0,
               help="Gaussian standard deviation."),
        _int("blur-strength", "Blur strength", BLUR, default="5", minimum=0,
             help="Number of passes for dual_kawase."),
        _int("blur-noise-radius", "Noise radius", BLUR, default="0", unit=" px", minimum=0,
             help="Randomise the blur radius a little to break up banding."),
        _float("blur-noise-scale", "Noise scale", BLUR, default="0.005", minimum=0.0),
        _bool("blur-background", "Blur window backgrounds", BLUR,
              help="Blur what is behind a translucent window."),
        _bool("blur-background-frame", "Blur window frames", BLUR,
              help="Blur behind the decoration as well as the client."),
        _bool("blur-background-fixed", "Fixed blur", BLUR,
              help="Blur the background once instead of following it."),
        Setting("blur-background-exclude", "No blur behind", BLUR, "list", doc="blur-background-exclude",
                repeatable=True),
        _text("blur-kern", "Blur kernel", BLUR,
              help='A matrix such as "11,11,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1".'),
    ),
)

CORNER_GROUP = Group(
    CORNERS,
    "Rounded corners, and the conditions that turn them off.",
    (
        _int("corner-radius", "Corner radius", CORNERS, default="0", unit=" px", minimum=0,
             help="0 means no rounding."),
        Setting("corner-radius-rules", "Radius by condition", CORNERS, "list", doc="corner-radius-rules",
                repeatable=True, help="RADIUS:CONDITION pairs."),
        Setting("rounded-corners-exclude", "No rounding for", CORNERS, "list",
                doc="rounded-corners-exclude", repeatable=True),
        _bool("detect-rounded-corners", "Detect rounded corners", CORNERS,
              help="Notice windows that are already rounded, so their shadow follows the shape."),
    ),
)

BRIGHTNESS_GROUP = Group(
    BRIGHTNESS,
    "Brightness limiting and colour inversion.",
    (
        _float("max-brightness", "Maximum brightness", BRIGHTNESS, default="1.0",
               minimum=ZERO_ONE[0], maximum=ZERO_ONE[1],
               help="Dim bright windows to this. 1.0 disables it, and it needs use-damage off."),
        Setting("invert-color-include", "Invert colours for", BRIGHTNESS, "list",
                doc="invert-color-include", repeatable=True),
    ),
)

RUN_GROUP = Group(
    RUN,
    "Logging, the pid file, plugins, and the three structures that have their "
    "own pages.",
    (
        Setting("log-level", "Log level", RUN, ENUM,
                values=("trace", "verbose", "debug", "info", "warn", "error"),
                default="warn", doc="log-level"),
        _text("log-file", "Log file", RUN, PATH),
        _text("write-pid-path", "Pid file", RUN, PATH,
              help="Write picom's process id here so other programs can signal it."),
        _text("plugins", "Plugins", RUN,
              help="Shared object paths to load, separated the way libconfig lists them."),
        Setting("wintypes", "Window types", RUN, BLOCK, doc="wintypes",
                help="Fifteen window types, each with its own shadow, fade and opacity."),
        Setting("rules", "Window rules", RUN, BLOCK, doc="rules",
                help="Conditions and the options they set, matched in order."),
        Setting("animations", "Animations", RUN, BLOCK, doc="animations",
                help="Animation scripts, chosen by trigger and preset."),
    ),
)

GROUPS = (
    BACKEND_GROUP,
    SHADOW_GROUP,
    FADING_GROUP,
    OPACITY_GROUP,
    BLUR_GROUP,
    CORNER_GROUP,
    BRIGHTNESS_GROUP,
    RUN_GROUP,
)

ALL: tuple[Setting, ...] = tuple(s for group in GROUPS for s in group.settings)
BY_KEY = {setting.name: setting for setting in ALL}
STRUCTURES = ("wintypes", "rules", "animations")
SCALARS: tuple[Setting, ...] = tuple(s for s in ALL if s.kind != BLOCK and s.kind != "list")
LISTS: tuple[Setting, ...] = tuple(s for s in ALL if s.kind == "list")


# -- wintypes --------------------------------------------------------------

WINTYPES = (
    "unknown",
    "desktop",
    "dock",
    "toolbar",
    "menu",
    "utility",
    "splash",
    "dialog",
    "normal",
    "dropdown_menu",
    "popup_menu",
    "tooltip",
    "notification",
    "combo",
    "dnd",
)

WINTYPE_HELP = {
    "unknown": "Windows with no _NET_WM_WINDOW_TYPE at all.",
    "desktop": "The desktop background.",
    "dock": "Panels and docks, your bar among them.",
    "toolbar": "Toolbars.",
    "menu": "Menus.",
    "utility": "Small utility windows, usually with a title bar.",
    "splash": "Splash screens.",
    "dialog": "Dialogs.",
    "normal": "Ordinary windows.",
    "dropdown_menu": "Dropdown menus.",
    "popup_menu": "Popup menus.",
    "tooltip": "Tooltips.",
    "notification": "Notification popups, dunst's windows among them.",
    "combo": "Combo box dropdowns.",
    "dnd": "Drag and drop icons.",
}

WINTYPE_OPTIONS: tuple[Setting, ...] = (
    Setting("shadow", "Shadow", "Wintype", BOOL, doc="wintypes", help="Draw a shadow under windows of this type."),
    Setting("fade", "Fade", "Wintype", BOOL, doc="wintypes", help="Fade windows of this type in and out."),
    Setting("focus", "Focus", "Wintype", BOOL, doc="wintypes",
            help="Count windows of this type as the active window."),
    Setting("blur-background", "Blur", "Wintype", BOOL, doc="wintypes",
            help="Blur behind windows of this type."),
    Setting("full-shadow", "Full shadow", "Wintype", BOOL, doc="wintypes",
            help="Shadow under the parts of the window you cannot normally see through."),
    Setting("redir-ignore", "Ignore redirection", "Wintype", BOOL, doc="wintypes",
            help="Never redirect windows of this type; they are left uncomposited."),
    Setting("clip-shadow-above", "Clip shadow above", "Wintype", BOOL, doc="wintypes",
            help="Windows of this type never get shadows painted over them."),
    Setting("opacity", "Opacity", "Wintype", FLOAT, minimum=ZERO_ONE[0], maximum=ZERO_ONE[1],
            doc="wintypes", help="Opacity for windows of this type, 0.0 to 1.0."),
)


# -- window rules ----------------------------------------------------------

RULE_ACTIONS: tuple[Setting, ...] = (
    Setting("shadow", "Shadow", "Rule", BOOL, doc="rules", help="Draw a shadow."),
    Setting("full-shadow", "Full shadow", "Rule", BOOL, doc="rules"),
    Setting("shadow-color", "Shadow colour", "Rule", COLOR, doc="rules"),
    Setting("fade", "Fade", "Rule", BOOL, doc="rules",
            help="Only useful to switch fading off for this window."),
    Setting("opacity", "Opacity", "Rule", FLOAT, minimum=ZERO_ONE[0], maximum=ZERO_ONE[1], doc="rules"),
    Setting("blur-opacity", "Blur opacity", "Rule", FLOAT, minimum=ZERO_ONE[0], maximum=ZERO_ONE[1], doc="rules"),
    Setting("dim", "Dim", "Rule", FLOAT, minimum=ZERO_ONE[0], maximum=ZERO_ONE[1], doc="rules"),
    Setting("corner-radius", "Corner radius", "Rule", INT, minimum=0, unit=" px", doc="rules"),
    Setting("blur-background", "Blur background", "Rule", BOOL, doc="rules"),
    Setting("invert-color", "Invert colour", "Rule", BOOL, doc="rules"),
    Setting("clip-shadow-above", "Clip shadow above", "Rule", BOOL, doc="rules"),
    Setting("transparent-clipping", "Transparent clipping", "Rule", BOOL, doc="rules"),
    Setting("unredir", "Unredirect", "Rule", ENUM,
            values=("true", "false", "preferred", "passive", "forced"), doc="rules",
            help="Whether a matching window may unredirect the screen."),
)


# -- animations ------------------------------------------------------------

ANIMATION_TRIGGERS = (
    "open",
    "close",
    "show",
    "hide",
    "increase-opacity",
    "decrease-opacity",
    "size",
    "position",
    "color",
    "geometry",
)

TRIGGER_HELP = {
    "open": "A window opened.",
    "close": "A window closed.",
    "show": "A window became visible.",
    "hide": "A window became hidden.",
    "increase-opacity": "A window's opacity went up.",
    "decrease-opacity": "A window's opacity went down.",
    "size": "A window was resized. Experimental.",
    "position": "A window moved. Experimental.",
    "color": "A colour property changed, currently the shadow colour.",
    "geometry": "Shorthand for size and position.",
}

ANIMATION_PRESETS = (
    "slide-in",
    "slide-out",
    "fly-in",
    "fly-out",
    "appear",
    "disappear",
    "geometry-change",
)

PRESET_HELP = {
    "slide-in": "Slide the window in.",
    "slide-out": "Slide the window out.",
    "fly-in": "Fly the window in.",
    "fly-out": "Fly the window out.",
    "appear": "Scale and fade the window in.",
    "disappear": "Scale and fade the window out.",
    "geometry-change": "Animate a resize or a move. Experimental.",
}

# Which preset takes which option, from the presets section of the man page.
PRESET_OPTIONS = {
    "slide-in": ("direction", "duration"),
    "slide-out": ("direction", "duration"),
    "fly-in": ("direction", "duration"),
    "fly-out": ("direction", "duration"),
    "appear": ("scale", "duration"),
    "disappear": ("scale", "duration"),
    "geometry-change": ("duration",),
}

DIRECTIONS = ("up", "down", "left", "right")


def scalars() -> tuple[Setting, ...]:
    return SCALARS


def keys() -> tuple[str, ...]:
    return tuple(setting.name for setting in ALL)


def missing_from(key_set: tuple[str, ...]) -> set[str]:
    return set(key_set) - set(keys())
