"""Installing cleanyourtv's launcher, making it the home screen, and going back.

The original home screen is never turned off before the new one has been seen working, and going back always
returns Home to the original before the new launcher is removed.
"""

import hashlib
import json
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from tvmanager import backup, safety, tvfiles
from tvmanager.changes import ChangeError, app_name, check_home
from tvmanager.device import LAUNCHER, STAGE_DIR, Change, Query, QueryError, Tv
from tvmanager.packages import parse_packages

ACTIVITY = f"{LAUNCHER}/.MainActivity"
# Only where the switch and the way back are proven: classic Android TV (docs/new-tvs.md).
REPLACEABLE = ("com.google.android.tvlauncher",)
GOOGLE_TV = "com.google.android.apps.tv.launcherx"
_COMPONENT = re.compile(r"[A-Za-z_][\w]*(?:\.\w+)+/[\w.$]+")

_INSTALL = Change(f"pm install -r {STAGE_DIR}/0 2>&1 || true")
_REMOVE = Change(f"pm uninstall {LAUNCHER} 2>&1 || true")
_OPEN = Change(f"am start -W -n {ACTIVITY}")
_GO_HOME = Change("am start -a android.intent.action.MAIN -c android.intent.category.HOME")


def _switch_app(on: bool, package: str) -> Change:
    if package not in REPLACEABLE:
        raise ValueError("not a home screen this app may switch")
    return Change(f"pm {'enable' if on else 'disable-user --user 0'} {package} 2>&1 || true")


def _set_home(component: str) -> Change:
    if not _COMPONENT.fullmatch(component) or component.split("/")[0] not in (LAUNCHER, *REPLACEABLE):
        raise ValueError("not a home screen this app may choose")
    return Change(f"cmd package set-home-activity --user 0 {component} 2>&1 || true")


@dataclass(frozen=True)
class LauncherFile:
    data: bytes
    version: str
    min_sdk: int


def launcher_file() -> LauncherFile | None:
    """The launcher that comes with the app, or None in a copy of the source where it hasn't been built."""
    folder = resources.files("tvmanager").joinpath("data")
    try:
        about = json.loads(folder.joinpath("launcher.json").read_text("utf-8"))
        data = folder.joinpath("launcher.apk").read_bytes()
    except FileNotFoundError:
        return None
    if hashlib.sha256(data).hexdigest() != about["sha256"]:
        raise ChangeError("The launcher file that came with this app is damaged. Download the app again.")
    return LauncherFile(data, about["version"], about["min_sdk"])


@dataclass
class LauncherPlan:
    stock: str  # the original home screen, as package/activity
    installed: bool  # was the launcher on the TV already
    title: str
    items: list[dict]
    notes: list[str]
    undoes: str = ""
    id: str = field(default_factory=lambda: secrets.token_hex(8))


def _home(tv: Tv) -> str:
    """The one app that opens on Home, as package/activity, or '' when the TV would ask."""
    lines = tv.ask(Query.HOME).splitlines()
    found = lines[-1].strip() if lines else ""
    return found if _COMPONENT.fullmatch(found) and not found.startswith("android/") else ""


def _apps(tv: Tv) -> tuple[set[str], set[str]]:
    installed = parse_packages(tv.ask(Query.PREINSTALLED)) | parse_packages(tv.ask(Query.ADDED))
    if "android" not in installed:
        raise QueryError("The TV sent an incomplete app list.")
    return installed, parse_packages(tv.ask(Query.DISABLED))


def plan_install(tv: Tv) -> LauncherPlan:
    home = _home(tv)
    package = home.split("/")[0]
    if package == LAUNCHER:
        raise ChangeError("This TV already uses the cleanyourtv launcher.")
    if package == GOOGLE_TV:
        raise ChangeError(
            "This is a Google TV home screen. Replacing it has left some TVs restarting over and over, "
            "so this app doesn't offer it. You can still use the Apps page."
        )
    if package not in REPLACEABLE:
        raise ChangeError("This app doesn't know this TV's home screen well enough to replace it safely.")
    if tv.ask(Query.USERS).count("UserInfo{") != 1:
        raise ChangeError("This TV has more than one user profile. Switching the home screen isn't tested for that.")
    installed, disabled = _apps(tv)
    if LAUNCHER in disabled:
        raise ChangeError("The cleanyourtv launcher is on this TV but turned off. Turn it on from the Apps page first.")
    if LAUNCHER not in installed:
        file, sdk = launcher_file(), tv.ask(Query.SDK)
        if file is None:
            raise ChangeError("This copy of the app doesn't include the launcher. See CONTRIBUTING.md to build it.")
        if not sdk.isdecimal() or int(sdk) < file.min_sdk:
            raise ChangeError("The launcher needs Android 8 or newer.")
    return LauncherPlan(
        home,
        LAUNCHER in installed,
        "Install the new home screen",
        [
            {
                "name": "cleanyourtv launcher",
                "package": LAUNCHER,
                "group": "app",
                "warning": "Becomes the home screen.",
            },
            {
                "name": "Android TV home",
                "package": package,
                "group": "job",
                "warning": "The original home screen. Turned off only if the TV won't switch otherwise. Never deleted.",
            },
        ],
        [
            "The new launcher has to open and stay open before the TV switches to it.",
            "If anything fails, the original home screen comes back.",
            "You can go back later from Backups. That removes the launcher and its settings.",
            "The TV may show both home screens for a moment, so finish what you are watching first.",
        ],
    )


def plan_undo(tv: Tv, point: backup.Point) -> LauncherPlan:
    saved = point.data["launcher"]
    if saved["stock"].split("/")[0] not in _apps(tv)[0]:
        raise ChangeError("The original home screen isn't on this TV any more.")
    return LauncherPlan(
        saved["stock"],
        saved["installed"],
        "Go back to the original home screen",
        [],
        [
            "The original home screen opens first. Only then is the new launcher removed.",
            "The look, and the order you arranged on the TV, are removed with it. Your layout stays on this computer.",
        ],
        undoes=point.id,
    )


def apply(
    tv: Tv,
    root: Path,
    plan: LauncherPlan,
    tv_name: str,
    say: Callable[[str], None],
    pause: Callable[[float], None],
) -> backup.Point:
    if plan.undoes:
        return _undo(tv, root, plan, say, pause)
    now = plan_install(tv)
    if (now.stock, now.installed) != (plan.stock, plan.installed):
        raise ChangeError("The TV has changed since you looked at this. Preview it again.")
    checks = safety.run_live_checks(tv)
    say("backing_up")
    saved = {"stock": plan.stock, "installed": plan.installed}
    point = backup.create_for_launcher(root, "Before: installing the new home screen", tv_name, saved)
    try:
        if not plan.installed:
            say("sending")
            tvfiles.stage(tv, {"launcher": launcher_file().data})
            say("installing")
            answer = tv.change(_INSTALL)
            if LAUNCHER not in _apps(tv)[0]:
                reason = re.search(r"INSTALL_[A-Z_]+", answer)
                raise QueryError(f"The TV refused to install the launcher{f' ({reason[0]})' if reason else ''}.")
            tvfiles.clear_stage(tv)
        tv.change(_OPEN)
        check_home(tv, pause, LAUNCHER, chosen=False)
        say("switching_home")
        _make_home(tv, ACTIVITY, plan.stock)
        say("checking")
        tv.change(_GO_HOME)
        check_home(tv, pause, LAUNCHER)
        lost = checks.in_use.keys() - {plan.stock.split("/")[0]} - safety.run_live_checks(tv).in_use.keys()
        if lost:
            raise QueryError(f"The TV stopped using {', '.join(sorted(map(app_name, lost)))}.")
    except Exception as error:  # noqa: BLE001  whatever went wrong, the original home screen has to come back
        say("undoing_launcher")
        try:
            _go_back(tv, plan.stock, not plan.installed, pause)
        except Exception as second:
            raise ChangeError(
                f"{error} The original home screen could not be brought back: {second} "
                "Reconnect, then use Put it back under Backups.",
                undone=None,
            ) from second
        point.mark(backup.REVERTED)
        raise ChangeError(f"{error} The original home screen is back.") from error
    point.mark(backup.DONE)
    backup.prune(root)
    return point


def _make_home(tv: Tv, wanted: str, stock: str) -> None:
    """Ask first. Turn the original off only if the TV kept using it."""
    tv.change(_set_home(wanted))
    if _home(tv).split("/")[0] == LAUNCHER:
        return
    tv.change(_switch_app(False, stock.split("/")[0]))
    tv.change(_set_home(wanted))
    if _home(tv).split("/")[0] != LAUNCHER:
        raise QueryError("The TV would not switch to the new home screen.")


def _go_back(tv: Tv, stock: str, remove: bool, pause: Callable[[float], None]) -> None:
    package = stock.split("/")[0]
    tv.change(_switch_app(True, package))
    tv.change(_set_home(stock))
    if _home(tv).split("/")[0] != package and remove:
        # Some TVs keep the last choice while both are there. The original is on by now, so this can't strand Home.
        if package in _apps(tv)[1]:
            raise QueryError("The original home screen could not be turned on.")
        tv.change(_REMOVE)
        remove = False
    tv.change(_GO_HOME)
    check_home(tv, pause, package)
    if remove:
        tv.change(_REMOVE)
        if LAUNCHER in _apps(tv)[0]:
            raise QueryError("The new launcher could not be removed.")


def _undo(tv: Tv, root: Path, plan: LauncherPlan, say, pause) -> backup.Point:
    point = backup.load(root, plan.undoes)
    say("undoing_launcher")
    try:
        _go_back(tv, plan.stock, not plan.installed, pause)
    except QueryError as error:
        raise ChangeError(f"{error} Try Put it back again.", undone=None) from error
    point.mark(backup.REVERTED)
    return point
