"""Changing the home screen: work out the exact change, back up, apply, check, and undo if it went wrong."""

import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from tvmanager import backup, themes, tvfiles
from tvmanager import layout as layouts
from tvmanager.device import LAUNCHER, Change, Query, QueryError, Tv
from tvmanager.packages import catalogue, parse_packages
from tvmanager.safety import _components

LABELS = {
    "dock_apps": "Dock apps",
    "fill_dock": "Fill empty dock places",
    "hidden_apps": "Hidden apps",
    "columns": "Columns",
    "rows_below_dock": "Rows showing under the dock",
    "clock_format": "Clock",
    "background_color": "Background colour",
    "wallpaper": "Wallpaper",
    "wallpaper_rotation_minutes": "Minutes between wallpapers",
    "wallpaper_captions": "Wallpaper captions",
    "wallpaper_dim": "Wallpaper darkening",
    "dock_glass": "Frosted glass dock",
    "dock_opacity": "Dock opacity",
    "ambient_glow": "Coloured glow behind the dock",
    "app_glow": "Coloured glow around the selected app",
    "home_idle_clock_minutes": "Minutes until the clock screen",
}


class ChangeError(Exception):
    """A change that did not happen or was undone. `undone` is None when the TV may be half changed."""

    def __init__(self, message: str, undone: bool | None = True):
        super().__init__(message)
        self.undone = undone


@dataclass
class State:
    """The home screen on the TV at one moment."""

    files: dict[str, str]
    config: dict
    config_readable: bool
    enabled: set[str]
    sdk: int


@dataclass
class Plan:
    title: str
    before: dict[str, str]
    files: dict[str, bytes]  # the complete theme afterwards, without theme_revision
    layout: dict  # saved as yours once the change is done
    settings: list[dict]
    notes: list[str]
    pictures: tuple[int, int]
    id: str = field(default_factory=lambda: secrets.token_hex(8))

    @property
    def unchanged(self) -> bool:
        return _without_revision(self.before) == {name: tvfiles.md5(data) for name, data in self.files.items()}


def _without_revision(files: dict[str, str]) -> dict[str, str]:
    return {name: checksum for name, checksum in files.items() if name != "theme_revision"}


def app_name(package: str) -> str:
    return catalogue().get(package, {}).get("name") or package


def read_state(tv: Tv) -> State:
    files = tvfiles.list_files(tv)
    config, readable = {}, True
    if "config.json" in files:
        try:
            config = themes.parse_config(tvfiles.read_file(tv, "config.json", files["config.json"]))
        except themes.ThemeError:
            readable = False  # the launcher ignores it too, and it is still backed up as it is
    installed = parse_packages(tv.ask(Query.PREINSTALLED)) | parse_packages(tv.ask(Query.ADDED))
    sdk = tv.ask(Query.SDK)
    if not sdk.isdecimal():
        raise QueryError("The TV didn't say which Android version it has.")
    return State(files, config, readable, installed - parse_packages(tv.ask(Query.DISABLED)), int(sdk))


def require_launcher(tv: Tv) -> None:
    if LAUNCHER not in _components(tv.ask(Query.HOME)):
        raise ChangeError("This TV's home screen isn't the cleanyourtv launcher, so these looks can't be used on it.")


# ---- working out a change ----------------------------------------------------------------------


def _words(key: str, value) -> str:
    if value is None:
        return "Launcher's default"
    if key in ("dock_apps", "hidden_apps") and isinstance(value, list):
        return ", ".join(app_name(str(package)) for package in value) or "None"
    if key == "clock_format":
        return {"12": "12-hour", "24": "24-hour"}.get(value, "Same as the TV")
    if isinstance(value, bool):
        return "On" if value else "Off"
    if isinstance(value, dict):
        return "By time of day"
    return str(value)[:200]


def _settings(before: dict, after: dict) -> list[dict]:
    old, new = {**before, **layouts.from_config(before)}, {**after, **layouts.from_config(after)}
    keys = [*layouts.KEYS, *sorted((old.keys() | new.keys()) - set(layouts.KEYS))]
    return [
        {
            "name": LABELS.get(key, key.replace("_", " ").capitalize()),
            "before": _words(key, old.get(key)),
            "after": _words(key, new.get(key)),
        }
        for key in keys
        if old.get(key) != new.get(key)
    ]


def _notes(state: State, after: dict, keep_layout: bool, look: dict, today: date) -> list[str]:
    notes = []
    old, new = layouts.from_config(state.config), layouts.from_config(after)
    if old["dock_apps"] == new["dock_apps"]:
        notes.append("The order you arranged on the TV stays, because the dock list is the same.")
    else:
        notes.append("The dock list changes, so tiles you rearranged on the TV go back to the standard order.")
    missing = [app_name(package) for package in new["dock_apps"] if package not in state.enabled]
    if missing:
        notes.append(f"Not on this TV or turned off, so left out of the dock: {', '.join(missing)}.")
    if keep_layout and look.get("columns", new["columns"]) != new["columns"]:
        notes.append(f"This look was designed for {look['columns']} columns. You keep {new['columns']}.")
    try:
        ended = date.fromisoformat(str(look.get("festival_until"))) < today
    except ValueError:
        ended = False
    if ended:
        notes.append("Its seasonal decorations have ended for the year. The wallpaper still works.")
    notes.append("Choices made in the launcher's own settings on the TV, such as columns or a wallpaper, are reset.")
    notes.append("The TV goes to its home screen, so finish what you are watching first.")
    if not state.config_readable:
        notes.append("The settings file on the TV now can't be read. It is backed up and replaced.")
    return notes


def _pictures(names) -> int:
    return sum(name.startswith("wallpaper") and not name.endswith(".txt") for name in names)


def _plan(state: State, title: str, after: dict, files: dict[str, bytes], keep_layout: bool, mine: dict, look: dict):
    return Plan(
        title=title,
        before=state.files,
        files={"config.json": themes.dump_config(after), **files},
        layout=mine,
        settings=_settings(state.config, after),
        notes=_notes(state, after, keep_layout, look, date.today()),
        pictures=(_pictures(state.files), _pictures(files)),
    )


def plan_theme(state: State, theme: themes.Theme, mine: dict, keep_layout: bool) -> Plan:
    after = layouts.compose(theme.config, mine if keep_layout else None, state.config)
    return _plan(state, theme.title, after, theme.files, keep_layout, mine, theme.config)


def plan_layout(tv: Tv, state: State, new: dict) -> Plan:
    after = layouts.compose(themes.look_of(state.config), new, state.config)
    files = {
        name: tvfiles.read_file(tv, name, checksum)
        for name, checksum in _without_revision(state.files).items()
        if name != "config.json"
    }
    return _plan(state, "My layout", after, files, True, new, {})


def plan_undo(state: State, point: backup.Point) -> Plan:
    files = {name: data for name, data in point.read().items() if name != "theme_revision"}
    try:
        after = themes.parse_config(files["config.json"]) if "config.json" in files else {}
    except themes.ThemeError:
        after = {}
    plan = _plan(state, f"Backup from {point.data['created'].replace('T', ' ')}", after, files, True,
                 point.data["layout"], {})  # fmt: skip
    if "config.json" in files:
        plan.files["config.json"] = files["config.json"]  # byte for byte, not rewritten
    else:
        del plan.files["config.json"]
    return plan


def current_theme(state: State) -> str:
    """The gallery look on the TV now, or '' when it is something else."""
    look = {key: value for key, value in state.config.items() if key in layouts.LOOK}
    pictures = {name: sum_ for name, sum_ in _without_revision(state.files).items() if name != "config.json"}
    for theme in themes.gallery().values():
        same_look = look == {key: value for key, value in theme.config.items() if key in layouts.LOOK}
        if same_look and pictures == {name: tvfiles.md5(data) for name, data in theme.files.items()}:
            return theme.id
    return ""


# ---- doing it ----------------------------------------------------------------------------------


def _prepare(tv: Tv, files: dict[str, bytes], sdk: int) -> tuple[Change, dict[str, str]]:
    """Send what is new to the staging folder. The home screen isn't touched yet."""
    wanted = {**files, "theme_revision": secrets.token_hex(16).encode()}
    sums = {name: tvfiles.md5(data) for name, data in wanted.items()}
    now = tvfiles.list_files(tv)
    staged = tvfiles.stage(tv, {name: data for name, data in wanted.items() if now.get(name) != sums[name]})
    return tvfiles.swap_command(staged, [name for name in now if name not in wanted], sdk), sums


def _swap(tv: Tv, prepared: tuple[Change, dict[str, str]]) -> None:
    """Make the TV's theme exactly the prepared files, and start Home with them."""
    command, sums = prepared
    tv.change(command)
    if tvfiles.list_files(tv) != sums:
        raise QueryError("The files on the TV are not the ones that were sent.")
    tv.restart_home()


def check_home(tv: Tv, pause: Callable[[float], None], home: str = LAUNCHER, chosen: bool = True) -> None:
    """This app must stay running, be on screen if the TV is awake and, if `chosen`, be what Home opens."""
    steady, seen = 0, None
    for _ in range(12):
        pause(1.5)
        try:
            process = tv.ask(Query.LAUNCHER_PROCESS) if home == LAUNCHER else "unknown"
            asleep = "Awake" not in tv.ask(Query.AWAKE)
            shown = asleep or f" {home}/" in tv.ask(Query.FOCUS)
        except QueryError:
            process, shown = None, False
        steady = steady + 1 if process and process == seen and shown else 0
        seen = process
        if steady == 2:
            break
    else:
        raise QueryError("The home screen did not open properly.")
    if chosen and home not in _components(tv.ask(Query.HOME)):
        raise QueryError("The TV's home screen changed to another app.")


def apply(
    tv: Tv,
    root: Path,
    plan: Plan,
    tv_name: str,
    mine_before: dict,
    say: Callable[[str], None] = lambda _step: None,
    pause: Callable[[float], None] = time.sleep,
) -> backup.Point:
    require_launcher(tv)
    state = read_state(tv)
    if state.files != plan.before:
        raise ChangeError("The home screen on the TV has changed since you looked at this. Preview it again.")
    say("backing_up")
    point = backup.create(root, tv, f"Before: {plan.title}", tv_name, mine_before)
    point.mark(backup.APPLYING)
    try:
        say("sending")
        prepared = _prepare(tv, plan.files, state.sdk)
    except Exception as error:
        point.mark(backup.REVERTED)
        raise ChangeError(f"{error} Nothing was changed on the TV.") from error
    try:
        say("applying")
        _swap(tv, prepared)
        say("checking")
        check_home(tv, pause)
    except Exception as error:  # noqa: BLE001  whatever went wrong, the old home screen has to come back
        say("undoing")
        _roll_back(tv, point, state.sdk, error, pause)
    layouts.save(root, plan.layout)
    backup.settle(root)
    try:
        tvfiles.clear_stage(tv)
    except QueryError:
        pass  # leftovers are cleared at the start of the next change
    backup.prune(root)
    return point


def _roll_back(tv: Tv, point: backup.Point, sdk: int, error: Exception, pause: Callable[[float], None]) -> None:
    try:
        before = {name: data for name, data in point.read().items() if name != "theme_revision"}
        _swap(tv, _prepare(tv, before, sdk))
        check_home(tv, pause)
    except Exception as second:
        raise ChangeError(
            f"{error} It could not be put back either: {second} Reconnect, then use Put it back under Backups.",
            undone=None,
        ) from second
    point.mark(backup.REVERTED)
    raise ChangeError(f"{error} Your previous home screen was put back.") from error
