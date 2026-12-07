"""The commands a binding can run, and the argument grammar of each.

Read out of i3 4.24's parser-specs/commands.spec, one form per documented
shape. A form is a template with {placeholders}; the arguments name what goes
in each placeholder, what it accepts, and whether it can be left out. Anything
the forms do not cover can still be typed as a raw command: the binding editor
never pretends to know more than it does, and i3 -C is the final judge.
"""

from __future__ import annotations

from dataclasses import dataclass, field

TEXT = "text"
NUMBER = "number"
ENUM = "enum"
DIRECTION = "direction"
WORKSPACE = "workspace"
WINDOW = "window"  # window|container|nothing

DIRECTIONS = ("left", "right", "up", "down")


@dataclass(frozen=True)
class Arg:
    key: str
    label: str
    kind: str = TEXT
    values: tuple[str, ...] = ()
    optional: bool = False
    default: str = ""
    help: str = ""


@dataclass(frozen=True)
class Form:
    template: str
    args: tuple[Arg, ...] = ()
    label: str = ""

    def keys(self) -> tuple[str, ...]:
        return tuple(arg.key for arg in self.args)

    def render(self, values: dict[str, str]) -> str:
        filled = {}
        for arg in self.args:
            value = (values.get(arg.key) or arg.default or "").strip()
            filled[arg.key] = value
        text = self.template.format(**filled)
        return " ".join(text.split())


@dataclass(frozen=True)
class Command:
    name: str
    label: str
    summary: str
    forms: tuple[Form, ...] = field(default_factory=tuple)
    doc: str = ""

    def form(self, label: str) -> Form | None:
        return next((f for f in self.forms if f.label == label), None)


def _a(key, label, kind=TEXT, values=(), optional=False, default="", help=""):
    return Arg(key, label, kind, tuple(values), optional, default, help)


COMMANDS: tuple[Command, ...] = (
    Command("exec", "Run a command", "Runs a shell command.", (
        Form("exec {command}", (_a("command", "Command", help="Shell command line"),), "exec"),
        Form("exec --no-startup-id {command}", (_a("command", "Command"),), "exec, no startup id"),
    )),
    Command("kill", "Close a window", "Closes the focused window.", (
        Form("kill", (), "kill"),
        Form("kill {mode}", (_a("mode", "Scope", ENUM, ("window", "client"), optional=True),), "kill window or client"),
    )),
    Command("fullscreen", "Fullscreen", "Toggles or sets fullscreen.", (
        Form("fullscreen {action}", (_a("action", "Action", ENUM, ("enable", "disable", "toggle"), default="toggle"),), "fullscreen"),
        Form("fullscreen {action} global", (_a("action", "Action", ENUM, ("enable", "disable", "toggle"), default="toggle"),), "fullscreen, global"),
    )),
    Command("focus", "Move focus", "Moves focus between windows and outputs.", (
        Form("focus {direction}", (_a("direction", "Direction", ENUM, DIRECTIONS),), "focus a direction"),
        Form("focus output {output}", (_a("output", "Output"),), "focus an output"),
        Form("focus {mode}", (_a("mode", "Kind", ENUM, ("tiling", "floating", "mode_toggle")),), "focus a window kind"),
        Form("focus {level}", (_a("level", "Level", ENUM, ("parent", "child")),), "focus parent or child"),
        Form("focus workspace", (), "focus the workspace"),
        Form("focus", (), "focus the last focused window"),
    )),
    Command("move", "Move", "Moves the focused container.", (
        Form("move {direction} {amount} {unit}", (
            _a("direction", "Direction", ENUM, DIRECTIONS),
            _a("amount", "Amount", NUMBER, default="10"),
            _a("unit", "Unit", ENUM, ("px", "ppt"), default="px"),
        ), "move a direction"),
        Form("move {target} workspace {workspace}", (
            _a("target", "Target", ENUM, ("window", "container"), optional=True),
            _a("workspace", "Workspace", WORKSPACE),
        ), "move to a workspace"),
        Form("move workspace to output {output}", (_a("output", "Output"),), "move workspace to output"),
        Form("move {target} output {output}", (
            _a("target", "Target", ENUM, ("window", "container"), optional=True),
            _a("output", "Output"),
        ), "move to an output"),
        Form("move {target} scratchpad", (_a("target", "Target", ENUM, ("window", "container"), optional=True),), "move to scratchpad"),
        Form("move {target} to mark {mark}", (
            _a("target", "Target", ENUM, ("window", "container"), optional=True),
            _a("mark", "Mark"),
        ), "move to a mark"),
        Form("move {target} to position {x} {y}", (
            _a("target", "Target", ENUM, ("window", "container"), optional=True),
            _a("x", "X", NUMBER), _a("y", "Y", NUMBER),
        ), "move to a position"),
        Form("move {target} to position center", (_a("target", "Target", ENUM, ("window", "container"), optional=True),), "move to center"),
        Form("move scratchpad", (), "move to scratchpad"),
    )),
    Command("workspace", "Workspace", "Switches workspace.", (
        Form("workspace {name}", (_a("name", "Workspace", WORKSPACE),), "workspace by name"),
        Form("workspace number {number}", (_a("number", "Number", WORKSPACE),), "workspace by number"),
        Form("workspace {direction}", (_a("direction", "Direction", ENUM, ("next", "prev", "next_on_output", "prev_on_output")),), "next or previous"),
        Form("workspace back_and_forth", (), "back and forth"),
    )),
    Command("layout", "Layout", "Sets the container layout.", (
        Form("layout {mode}", (_a("mode", "Layout", ENUM, ("default", "stacking", "tabbed", "splitv", "splith")),), "layout"),
        Form("layout toggle {modes}", (_a("modes", "Modes", ENUM, ("split", "all"), optional=True),), "layout toggle"),
    )),
    Command("split", "Split", "Splits the container.", (
        Form("split {direction}", (_a("direction", "Direction", ENUM, ("horizontal", "vertical", "toggle", "v", "h", "t")),), "split"),
    )),
    Command("floating", "Floating", "Enables or disables floating.", (
        Form("floating {action}", (_a("action", "Action", ENUM, ("enable", "disable", "toggle")),), "floating"),
    )),
    Command("border", "Border", "Sets the border style.", (
        Form("border {style}", (_a("style", "Style", ENUM, ("normal", "pixel", "none", "toggle")),), "border"),
        Form("border {style} {width}", (
            _a("style", "Style", ENUM, ("normal", "pixel")),
            _a("width", "Width", NUMBER, default="2"),
        ), "border with width"),
    )),
    Command("resize", "Resize", "Resizes the container.", (
        Form("resize {way} {direction} {amount} {unit}", (
            _a("way", "Way", ENUM, ("grow", "shrink")),
            _a("direction", "Direction", ENUM, ("left", "right", "up", "down", "width", "height")),
            _a("amount", "Amount", NUMBER, default="10"),
            _a("unit", "Unit", ENUM, ("px", "ppt"), default="px"),
        ), "resize"),
        Form("resize set {dimension} {amount} {unit}", (
            _a("dimension", "Dimension", ENUM, ("width", "height")),
            _a("amount", "Amount", NUMBER),
            _a("unit", "Unit", ENUM, ("px", "ppt"), default="px"),
        ), "resize set"),
    )),
    Command("gaps", "Gaps", "Changes gaps at runtime.", (
        Form("gaps {scope} {mode} {amount} {unit}", (
            _a("scope", "Scope", ENUM, ("inner", "outer", "horizontal", "vertical", "top", "right", "bottom", "left")),
            _a("mode", "Mode", ENUM, ("set", "plus", "minus", "toggle"), default="set"),
            _a("amount", "Amount", NUMBER),
            _a("unit", "Unit", ENUM, ("px",), default="px"),
        ), "gaps"),
    )),
    Command("mode", "Switch mode", "Enters a binding mode.", (
        Form('mode "{name}"', (_a("name", "Mode", TEXT),), "enter a mode"),
        Form("mode default", (), "leave to the default mode"),
    )),
    Command("mark", "Mark", "Marks the container.", (
        Form("mark {mark}", (_a("mark", "Mark"),), "mark"),
        Form("mark --add {mark}", (_a("mark", "Mark"),), "mark, add"),
        Form("mark --replace {mark}", (_a("mark", "Mark"),), "mark, replace"),
    )),
    Command("unmark", "Unmark", "Removes a mark.", (
        Form("unmark {mark}", (_a("mark", "Mark", optional=True),), "unmark"),
    )),
    Command("sticky", "Sticky", "Sticks the container to its workspace.", (
        Form("sticky {action}", (_a("action", "Action", ENUM, ("enable", "disable", "toggle")),), "sticky"),
    )),
    Command("scratchpad", "Scratchpad", "Shows or moves to the scratchpad.", (
        Form("scratchpad show", (), "show"),
        Form("move scratchpad", (), "move to scratchpad"),
    )),
    Command("swap", "Swap", "Swaps containers.", (
        Form("swap container with {target}", (_a("target", "Target", ENUM, ("id", "con_id", "mark"), optional=True),), "swap with id or mark"),
        Form("swap container with {direction}", (_a("direction", "Direction", ENUM, DIRECTIONS),), "swap with a direction"),
    )),
    Command("rename", "Rename workspace", "Renames the current workspace.", (
        Form("rename workspace to {name}", (_a("name", "New name", TEXT),), "rename current"),
        Form("rename workspace {old} to {new}", (_a("old", "Old name", TEXT), _a("new", "New name", TEXT)), "rename a workspace"),
    )),
    Command("nop", "No operation", "Does nothing; useful with criteria.", (
        Form("nop {text}", (_a("text", "Text", optional=True),), "nop"),
    )),
    Command("open", "Open", "Opens a window in a test setup.", (
        Form("open", (), "open"),
    )),
    Command("exit", "Exit i3", "Quits i3.", (Form("exit", (), "exit"),)),
    Command("restart", "Restart i3", "Restarts i3 in place.", (Form("restart", (), "restart"),)),
    Command("reload", "Reload config", "Reloads the config file.", (Form("reload", (), "reload"),)),
    Command("bar", "Bar mode", "Switches a bar's visibility.", (
        Form("bar mode {mode}", (_a("mode", "Mode", ENUM, ("dock", "hide", "invisible", "toggle")),), "bar mode"),
        Form("bar hidden_state {state}", (_a("state", "State", ENUM, ("hide", "show", "toggle")),), "bar hidden state"),
    )),
)

BY_NAME: dict[str, Command] = {command.name: command for command in COMMANDS}

# The four top-level commands whose grammar is only a free string here; the
# editor offers them as raw commands rather than pretending to build them.
RAW_ONLY = ("shmlog", "debuglog", "append_layout", "title_window_icon")


def command_names() -> tuple[str, ...]:
    return tuple(command.name for command in COMMANDS)


def validate(form: Form, values: dict[str, str]) -> str | None:
    """Return an error message for a form's values, or None."""
    for arg in form.args:
        value = (values.get(arg.key) or "").strip()
        if not value:
            if arg.optional or arg.default:
                continue
            return f"{arg.label} is required"
        if arg.kind == ENUM and value not in arg.values:
            return f"{arg.label}: expected one of {', '.join(arg.values)}"
        if arg.kind == NUMBER and not value.lstrip("-").isdigit():
            return f"{arg.label}: expected a number"
    return None


def render(form: Form, values: dict[str, str]) -> str:
    return form.render(values)


def preview(command_name: str, form_label: str, values: dict[str, str]) -> str:
    command = BY_NAME.get(command_name)
    if command is None:
        return ""
    form = command.form(form_label) or command.forms[0]
    return form.render(values)
