"""Turning apps off and on, and uninstalling: check, back up, do it, check the TV, and undo if it went wrong.

What the `pm` command says is not trusted. An app counts as changed only when the TV's own list says so.
"""

import json
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from tvmanager import backup, packages, safety
from tvmanager.changes import ChangeError, app_name, check_home
from tvmanager.device import Change, Query, QueryError, Tv

OFF, ON, UNINSTALL = "off", "on", "uninstall"
# The same commands cleanyourtv uses. `|| true` because the list read afterwards decides, not the exit code.
_COMMANDS = {
    OFF: "pm disable-user --user 0 {} 2>&1 || true",
    ON: "pm enable {} 2>&1 || true",
    UNINSTALL: "pm uninstall {} 2>&1 || true",
}
_GO_HOME = Change("am start -a android.intent.action.MAIN -c android.intent.category.HOME")
_WORDS = {OFF: "Turn off", ON: "Turn on", UNINSTALL: "Uninstall"}
RECORDS = Path.home() / ".cleanyourtv"


@dataclass
class AppPlan:
    action: str
    title: str
    before: dict[str, bool]  # package -> was it on
    items: list[dict]
    notes: list[str]
    undoes: str = ""
    id: str = field(default_factory=lambda: secrets.token_hex(8))


def _command(action: str, package: str) -> Change:
    if not safety.PACKAGE.fullmatch(package):
        raise ValueError(f"not a package name: {package!r}")
    return Change(_COMMANDS[action].format(package))


def read_states(tv: Tv) -> dict[str, bool]:
    """package -> is it on, for everything installed."""
    installed = packages.parse_packages(tv.ask(Query.PREINSTALLED)) | packages.parse_packages(tv.ask(Query.ADDED))
    if "android" not in installed:
        raise QueryError("The TV sent an incomplete app list.")
    disabled = packages.parse_packages(tv.ask(Query.DISABLED))
    return {package: package not in disabled for package in installed}


def _done(action: str, package: str, states: dict[str, bool]) -> bool:
    return package not in states if action == UNINSTALL else states.get(package) is (action == ON)


# ---- working out a change ------------------------------------------------------------------------


def _why_not(action: str, app: dict | None) -> str:
    """Why this app can't be changed this way, or ''. Turning on is always allowed."""
    if app is None:
        return "It isn't on this TV any more."
    if action != ON and app["group"] == packages.PROTECTED:
        return app["reason"]
    if action == UNINSTALL and app["preinstalled"]:
        return "It came with the TV, so it can only be turned off."
    return ""


def _title(action: str, chosen: list[str]) -> str:
    return f"{_WORDS[action]} {app_name(chosen[0]) if len(chosen) == 1 else f'{len(chosen)} apps'}"


def plan(tv: Tv, brand: str, action: str, chosen: list[str]) -> AppPlan:
    if action not in _COMMANDS or not isinstance(chosen, list) or not all(isinstance(p, str) for p in chosen):
        raise ValueError("That isn't a change this app can make.")
    chosen = list(dict.fromkeys(chosen))
    if action == UNINSTALL and len(chosen) != 1:
        raise ValueError("Uninstall one app at a time.")
    apps = {app["package"]: app for app in packages.list_apps(tv, brand)["apps"]}
    for package in chosen:
        reason = _why_not(action, apps.get(package))
        if reason:
            raise ChangeError(f"{app_name(package)} can't be changed. {reason}")
    chosen = [p for p in chosen if action == UNINSTALL or apps[p]["enabled"] is not (action == ON)]
    if not chosen:
        raise ChangeError("There is nothing to change. The TV already has these apps that way.")
    return AppPlan(
        action,
        _title(action, chosen),
        {package: apps[package]["enabled"] for package in chosen},
        [_item(action, apps[package]) for package in chosen],
        _notes(action),
    )


def _item(action: str, app: dict) -> dict:
    warning = ""
    if action != ON:
        if app["group"] == packages.JOB:
            warning = f"Stops working: {app['stops'] or app['description'] or 'a feature of the TV'}."
        elif app["group"] == packages.UNKNOWN:
            warning = "Nobody has worked out what this does. Something may stop working."
        elif app["group"] == packages.APP:
            known = app["package"] in packages.catalogue()
            what = "This is an app people use." if known else "Someone installed this, and this app doesn't know it."
            warning = f"{what} Make sure nobody needs it."
        elif app["stops"]:
            warning = f"Stops working: {app['stops']}."
    return {"package": app["package"], "name": app_name(app["package"]), "group": app["group"], "warning": warning}


def _notes(action: str) -> list[str]:
    notes = ["The TV goes to its home screen for a check, so finish what you are watching first."]
    if action == UNINSTALL:
        return ["This can't be undone. Its sign-ins, settings and downloads are deleted from the TV.", *notes]
    if action == OFF:
        notes.insert(0, "Nothing is deleted. You can turn these on again here or from Backups.")
        notes.append("A TV update can turn apps on again. If that happens, turn them off again here.")
    return notes


def plan_undo(tv: Tv, brand: str, point: backup.Point) -> AppPlan:
    """Put the apps one change touched back as they were. Other apps are left alone."""
    saved = point.data["apps"]
    if saved["action"] == UNINSTALL:
        raise ChangeError("An uninstalled app can't be put back from here. Install it again from the Play Store.")
    states = read_states(tv)
    differ = [p for p, was_on in saved["before"].items() if p in states and states[p] is not was_on]
    if not differ:
        raise ChangeError("There is nothing to put back. These apps are already as they were.")
    result = plan(tv, brand, ON if saved["before"][differ[0]] else OFF, differ)
    result.undoes = point.id
    return result


# ---- doing it ------------------------------------------------------------------------------------


def _check_tv(tv: Tv, before: safety.LiveChecks, home: set[str], pause: Callable[[float], None]) -> None:
    """Home still opens, and everything the TV was relying on is still what it relies on."""
    tv.change(_GO_HOME)
    if len(home) == 1:
        check_home(tv, pause, next(iter(home)))
    lost = before.in_use.keys() - safety.run_live_checks(tv).in_use.keys()
    if lost:
        raise QueryError(f"The TV stopped using {', '.join(sorted(map(app_name, lost)))}.")


def apply(
    tv: Tv,
    root: Path,
    change: AppPlan,
    tv_name: str,
    brand: str,
    say: Callable[[str], None],
    pause: Callable[[float], None],
) -> tuple[backup.Point, list[str]]:
    """Returns the backup and the names of apps the TV refused to change."""
    chosen = list(change.before)
    apps = {app["package"]: app for app in packages.list_apps(tv, brand)["apps"]}
    if any(_why_not(change.action, apps.get(p)) or apps[p]["enabled"] is not was for p, was in change.before.items()):
        raise ChangeError("The apps on the TV have changed since you looked at this. Preview it again.")
    checks, home = safety.run_live_checks(tv), safety.home_apps(tv)
    say("backing_up")
    reason = "Before: " + change.title[0].lower() + change.title[1:]
    point = backup.create_for_apps(root, reason, tv_name, change.action, change.before)
    try:
        say("switching_apps")
        for package in chosen:
            tv.change(_command(change.action, package))
        states = read_states(tv)
        refused = [app_name(package) for package in chosen if not _done(change.action, package, states)]
        if len(refused) < len(chosen):
            say("checking")
            _check_tv(tv, checks, home, pause)
    except Exception as error:  # noqa: BLE001  whatever went wrong, the apps have to come back
        say("undoing_apps")
        _roll_back(tv, point, error)
    if len(refused) == len(chosen):
        point.mark(backup.REVERTED)
        raise ChangeError(f"The TV refused to change {', '.join(refused)}. Nothing was changed.")
    point.mark(backup.DONE)
    if change.undoes:
        undone = backup.load(root, change.undoes)
        if undone.data["status"] == backup.APPLYING:
            undone.mark(backup.DONE)
    backup.prune(root)
    return point, refused


def _roll_back(tv: Tv, point: backup.Point, error: Exception) -> None:
    before, action = point.data["apps"]["before"], point.data["apps"]["action"]
    try:
        states = read_states(tv)
        if action != UNINSTALL:
            for package, was_on in before.items():
                if states.get(package) is not was_on:
                    tv.change(_command(ON if was_on else OFF, package))
            states = read_states(tv)
            if any(states.get(package) is not was_on for package, was_on in before.items()):
                raise QueryError("Some apps did not go back.")
    except Exception as second:
        raise ChangeError(
            f"{error} It could not be put back: {second} Reconnect to finish or undo it.", undone=None
        ) from second
    if action == UNINSTALL and any(package not in states for package in before):
        point.mark(backup.DONE)
        raise ChangeError(f"The app was uninstalled, but a check afterwards failed: {error}") from error
    point.mark(backup.REVERTED)
    raise ChangeError(f"{error} The apps are as they were before.") from error


# ---- records made by cleanyourtv's own scripts ---------------------------------------------------


def find_records(root: Path, states: dict[str, bool]) -> list[dict]:
    """Records on this computer that could put something back on this TV and aren't imported yet."""
    imported = {point.data.get("source") for point in backup.list_points(root)[0]}
    found = []
    for path in sorted(RECORDS.glob("recovery-*.json")):
        try:
            if path.name in imported or path.is_symlink() or path.stat().st_size > 1_000_000:
                continue
            record = json.loads(path.read_text("utf-8"))
            if record["version"] != 1 or not all(
                safety.PACKAGE.fullmatch(p) and state in ("absent", "disabled", "enabled")
                for p, state in record["packages"].items()
            ):
                continue
            were_on = [p for p, state in record["packages"].items() if state == "enabled"]
            created = datetime.strptime(record["created"], "%Y-%m-%dT%H:%M:%S%z").astimezone().replace(tzinfo=None)
            host = re.sub(r"[^\w.:-]", "", str(record["host"]))[:60]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        off_now = sum(states.get(package) is False for package in were_on)
        if off_now:
            found.append({"name": path.name, "created": created, "host": host, "packages": were_on, "off_now": off_now})
    return found


def import_record(tv: Tv, root: Path, name: str, tv_name: str) -> backup.Point:
    record = next((record for record in find_records(root, read_states(tv)) if record["name"] == name), None)
    if record is None:
        raise ChangeError("That record isn't there any more.")
    reason = f"Before: cleaning with cleanyourtv ({record['host']})"
    before = dict.fromkeys(record["packages"], True)
    point = backup.create_for_apps(root, reason, tv_name, OFF, before, now=record["created"], source=name)
    point.mark(backup.DONE)
    return point
