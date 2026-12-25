"""Restore points: what the TV was like before each change, kept on this computer as ordinary files."""

import contextlib
import json
import os
import re
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from tvmanager import layout as layouts
from tvmanager import tvfiles
from tvmanager.device import LAUNCHER, THEME_DIR, Query, QueryError, Tv
from tvmanager.packages import parse_packages
from tvmanager.safety import PACKAGE
from tvmanager.storage import FORMAT, StorageError, write_private

KEEP = 30
APPLYING, DONE, REVERTED = "applying", "done", "reverted"
HOME, APPS, LAUNCHER_SWITCH = "home", "apps", "launcher"
_ID = re.compile(r"[0-9]{8}-[0-9]{6}(-[0-9]{1,3})?")

_HOW_TO_UNDO = f"""\
How to put this back without TV Home Manager
============================================

You need Google's adb (https://developer.android.com/tools/releases/platform-tools), and debugging switched
on in the TV's Developer options. Open a terminal in this folder and use your TV's address:

    adb connect 192.168.1.50
    adb shell rm -rf {THEME_DIR}/config.json {THEME_DIR}/wallpaper.jpg {THEME_DIR}/wallpapers
    adb push files/. {THEME_DIR}/
    adb shell am force-stop {LAUNCHER}
    adb shell am start -a android.intent.action.MAIN -c android.intent.category.HOME

An empty or missing "files" folder means there was no theme; leave out the "adb push" line.
On Android 11 or later the launcher may not be able to open files pushed this way. If the home screen looks
plain afterwards, use cleanyourtv's tools/theme.sh to choose a theme again.
"""

_HOW_TO_UNDO_APPS = """\
How to put these apps back without TV Home Manager
==================================================

You need Google's adb (https://developer.android.com/tools/releases/platform-tools), and debugging switched
on in the TV's Developer options. Use your TV's address:

    adb connect 192.168.1.50
"""


@dataclass
class Point:
    id: str
    folder: Path
    data: dict

    @property
    def kind(self) -> str:
        return self.data.get("kind", HOME)

    @property
    def files(self) -> dict[str, str]:
        return self.data["files"]

    def read(self) -> dict[str, bytes]:
        """Every saved theme file, checked against the checksum recorded with it."""
        found = {}
        for name, checksum in self.files.items():
            try:
                found[name] = (self.folder / "files" / name).read_bytes()
            except OSError as error:
                raise StorageError(f"The backup is missing {name}.") from error
            if tvfiles.md5(found[name]) != checksum:
                raise StorageError(f"The backup's copy of {name} is damaged.")
        return found

    def mark(self, status: str) -> None:
        self.data["status"] = status
        _write(self)


def _write(point: Point) -> None:
    write_private(point.folder / "point.json", json.dumps(point.data, indent=2, ensure_ascii=False).encode())


def load(root: Path, point_id: str) -> Point:
    if not _ID.fullmatch(point_id):
        raise StorageError("That isn't a backup.")
    folder = root / "backups" / point_id
    try:
        data = json.loads((folder / "point.json").read_text("utf-8"))
        if data["format"] > FORMAT:
            raise StorageError("That backup was made by a newer version of this app.")
        if any(not tvfiles.THEME_FILE.fullmatch(name) for name in data["files"]):
            raise StorageError("That backup lists a file that isn't part of a theme.")
        kind = data.get("kind", HOME)
        if kind == HOME:
            layouts.validate(data["layout"])
        elif kind == LAUNCHER_SWITCH:
            saved = data["launcher"]
            if not re.fullmatch(r"[A-Za-z_][\w]*(?:\.\w+)+/[\w.$]+", saved["stock"]) or not isinstance(
                saved["installed"], bool
            ):
                raise StorageError("That backup doesn't name a home screen.")
        elif kind == APPS:
            if data["apps"]["action"] not in ("off", "on", "uninstall") or not all(
                PACKAGE.fullmatch(package) and isinstance(was_on, bool)
                for package, was_on in data["apps"]["before"].items()
            ):
                raise StorageError("That backup lists something that isn't an app.")
        else:
            raise StorageError("That backup has a kind this version doesn't understand.")
        return Point(point_id, folder, data)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise StorageError(f"The backup could not be read: {folder}") from error


def list_points(root: Path) -> tuple[list[Point], int]:
    """Newest first, and how many folders could not be read."""
    folders = sorted((p for p in (root / "backups").glob("*") if _ID.fullmatch(p.name)), reverse=True)
    points, damaged = [], 0
    for folder in folders:
        try:
            points.append(load(root, folder.name))
        except StorageError:
            damaged += 1
    return points, damaged


def _saved_copies(points: list[Point]) -> dict[str, Path]:
    return {checksum: point.folder / "files" / name for point in points for name, checksum in point.files.items()}


@contextlib.contextmanager
def _new_folder(root: Path, now: datetime):
    """An empty backup folder, removed again if filling it fails."""
    stamp = now.strftime("%Y%m%d-%H%M%S")
    parent = root / "backups"
    parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    names = (stamp if n == 0 else f"{stamp}-{n}" for n in range(1000))
    folder = next(parent / name for name in names if not (parent / name).exists())
    folder.mkdir(mode=0o700)
    try:
        yield folder
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise


def create_for_apps(
    root: Path,
    reason: str,
    tv_name: str,
    action: str,
    before: dict[str, bool],
    now: datetime | None = None,
    source: str = "",
) -> Point:
    """Save which of these apps were on. It starts as unfinished until the change is checked."""
    now = now or datetime.now()
    with _new_folder(root, now) as folder:
        point = Point(
            folder.name,
            folder,
            {
                "format": FORMAT,
                "kind": APPS,
                "created": now.isoformat(timespec="seconds"),
                "reason": reason,
                "tv": tv_name,
                "status": APPLYING,
                "first": bool(source) or not any(p.kind == APPS for p in list_points(root)[0]),
                "files": {},
                "apps": {"action": action, "before": before},
                "source": source,
            },
        )
        verbs = {True: "enable", False: "disable-user --user 0"}
        commands = "\n".join(f"    adb shell pm {verbs[was_on]} {package}" for package, was_on in before.items())
        if action == "uninstall":
            commands = "    An uninstalled app can't be put back this way. Install it again on the TV."
        (folder / "HOW-TO-UNDO.txt").write_text(_HOW_TO_UNDO_APPS + commands + "\n", "utf-8")
        _write(point)
        if load(root, point.id).data != point.data:
            raise StorageError("The backup could not be read back.")
    return point


def create_for_launcher(root: Path, reason: str, tv_name: str, saved: dict) -> Point:
    """Save which home screen the TV had. Always kept, because it is the way back to the original."""
    now = datetime.now()
    with _new_folder(root, now) as folder:
        data = {
            "format": FORMAT,
            "kind": LAUNCHER_SWITCH,
            "created": now.isoformat(timespec="seconds"),
            "reason": reason,
            "tv": tv_name,
            "status": APPLYING,
            "first": True,
            "files": {},
            "launcher": saved,
        }
        point = Point(folder.name, folder, data)
        package = saved["stock"].split("/")[0]
        commands = [f"pm enable {package}", f"cmd package set-home-activity --user 0 {saved['stock']}"]
        commands += [] if saved["installed"] else [f"pm uninstall {LAUNCHER}"]
        text = _HOW_TO_UNDO_APPS.replace("put these apps back", "get the original home screen back", 1)
        text += "\n".join(f"    adb shell {command}" for command in commands) + "\n"
        (folder / "HOW-TO-UNDO.txt").write_text(text, "utf-8")
        _write(point)
        if load(root, point.id).data != point.data:
            raise StorageError("The backup could not be read back.")
    return point


def create(root: Path, tv: Tv, reason: str, tv_name: str, layout: dict, now: datetime | None = None) -> Point:
    """Save the TV's state, then read the copy back. Any failure means the change must not start."""
    files = tvfiles.list_files(tv)
    preinstalled, added, disabled = (
        parse_packages(tv.ask(query)) for query in (Query.PREINSTALLED, Query.ADDED, Query.DISABLED)
    )
    if "android" not in preinstalled:
        raise QueryError("The TV sent an incomplete app list.")
    points, _ = list_points(root)
    created = now or datetime.now()
    with _new_folder(root, created) as folder:
        copies = _saved_copies(points)
        for name, checksum in files.items():
            target = folder / "files" / name
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            data = _reuse(copies.get(checksum), checksum)
            if data is None:
                write_private(target, tvfiles.read_file(tv, name, checksum))
            else:
                _link(copies[checksum], target, data)
        point = Point(
            folder.name,
            folder,
            {
                "format": FORMAT,
                "kind": HOME,
                "created": created.isoformat(timespec="seconds"),
                "reason": reason,
                "tv": tv_name,
                "status": DONE,
                "first": not any(point.kind == HOME for point in points),
                "files": files,
                "layout": layout,
                "home": tv.ask(Query.HOME),
                "keyboard": tv.ask(Query.KEYBOARD),
                "accessibility": tv.ask(Query.ACCESSIBILITY),
                "packages": {"all": sorted(preinstalled | added), "disabled": sorted(disabled)},
            },
        )
        (folder / "HOW-TO-UNDO.txt").write_text(_HOW_TO_UNDO, "utf-8")
        _write(point)
        load(root, point.id).read()
    return point


def _reuse(path: Path | None, checksum: str) -> bytes | None:
    try:
        data = path.read_bytes() if path else None
    except OSError:
        return None
    return data if data is not None and tvfiles.md5(data) == checksum else None


def _link(source: Path, target: Path, data: bytes) -> None:
    """The same picture in many backups takes the space of one, where the disk allows it."""
    try:
        os.link(source, target)
    except OSError:
        write_private(target, data)


def settle(root: Path) -> None:
    """The TV now has one complete theme, so no change of look is unfinished any more."""
    for point in list_points(root)[0]:
        if point.kind == HOME and point.data["status"] == APPLYING:
            point.mark(DONE)


def prune(root: Path) -> None:
    """Keep the first of each kind, imported ones, anything unfinished, and the newest KEEP."""
    points, _ = list_points(root)
    for point in points[KEEP:]:
        if not point.data.get("first") and point.data["status"] != APPLYING:
            shutil.rmtree(point.folder, ignore_errors=True)
