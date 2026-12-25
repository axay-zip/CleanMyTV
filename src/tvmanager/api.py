"""What the screen may ask for. The page can call the methods named in PAGE_FUNCTIONS and nothing else.

Each returns {"ok": True, ...} or {"ok": False, "code", "message"}, so a failure always reaches the reader.
"""

import base64
import contextlib
import functools
import threading
import time
from importlib import resources

from tvmanager import __version__, appchanges, backup, changes, googleadb, launcher, packages, storage, themes
from tvmanager import layout as layouts
from tvmanager.device import LAUNCHER, AdbTransport, ConnectError, Query, QueryError, Tv, check_port, parse_address
from tvmanager.safety import _components
from tvmanager.simulator import SimulatedTransport

PAGE_FUNCTIONS = (
    "start",
    "progress",
    "connect",
    "pair",
    "connect_simulated",
    "apps",
    "home",
    "theme_image",
    "preview_theme",
    "preview_layout",
    "preview_undo",
    "preview_apps",
    "preview_launcher",
    "keep_as_it_is",
    "import_record",
    "apply",
    "disconnect",
    "check_off",
    "licences",
    "forget_tv",
    "forget_key",
    "open_link",
)
LINKS = {
    "adb": "https://developer.android.com/tools/releases/platform-tools",
    "cleanyourtv": "https://github.com/Gathin23/cleanyourtv",
    "help": "https://github.com/Gathin23/cleanyourtv/blob/main/docs/TROUBLESHOOTING.md#connecting",
}


def _answer(method):
    @functools.wraps(method)
    def wrapped(self, *args):
        try:
            return {"ok": True, **(method(self, *args) or {})}
        except ConnectError as error:
            return {"ok": False, "code": error.code, "message": str(error)}
        except QueryError as error:
            return {"ok": False, "code": "lost", "message": str(error)}
        except changes.ChangeError as error:
            return {"ok": False, "code": "unfinished" if error.undone is None else "change", "message": str(error)}
        except themes.ThemeError as error:
            return {"ok": False, "code": "theme", "message": str(error)}
        except ValueError as error:
            return {"ok": False, "code": "value", "message": str(error)}
        except storage.StorageError as error:
            return {"ok": False, "code": "storage", "message": str(error)}
        except OSError as error:
            return {"ok": False, "code": "storage", "message": f"A file could not be saved: {error.strerror}"}

    return wrapped


def _name(package):
    return changes.app_name(package)


def _describe_point(point):
    keys = ("created", "reason", "status")
    apps = point.data.get("apps", {"action": "", "before": {}})
    return {key: str(point.data[key]) for key in keys} | {
        "id": point.id,
        "first": bool(point.data.get("first")),
        "kind": point.kind,
        "action": apps["action"],
        "apps": [_name(package) for package in apps["before"]],
        "packages": list(apps["before"]),
    }


class Api:
    def __init__(
        self,
        open_link=None,
        transport=AdbTransport,
        pause=time.sleep,
        wireless=googleadb.GoogleAdbTransport,
        check=check_port,
    ):
        self._open_link = open_link
        self._transport = transport
        self._tv: Tv | None = None
        self._info = None
        self._identity = ""
        self._plan: changes.Plan | appchanges.AppPlan | launcher.LauncherPlan | None = None
        self._pause = pause
        self._wireless = wireless
        self._check = check
        self._last: tuple[str, int] | None = None  # the TV that Finish safely checks
        self._phase = "idle"
        self._busy = threading.Lock()

    @_answer
    def start(self):
        return {"version": __version__, "tvs": storage.load_tvs()}

    @_answer
    def progress(self):
        return {"phase": self._phase}

    @_answer
    def connect(self, address):
        host, port = parse_address(str(address))
        shown = host if port == 5555 else f"{host}:{port}"
        with self._alone():
            self._phase = "connecting"
            self._close()

            def waiting():
                self._phase = "waiting"

            tv = Tv(self._open(host, port, waiting))
            self._phase = "reading"
            try:
                info = tv.info()
                identity = storage.tv_identity(info.serial)
                before = next((saved for saved in storage.load_tvs() if saved["address"] == shown), None)
                changed = bool(before and before["id"] and before["id"] != identity)
                storage.remember_tv(shown, info.name, identity)
            except BaseException:
                tv.close()
                raise
            self._tv, self._info, self._identity = tv, info, identity or f"address-{host}"
            self._last = (host, port)
            return {"tv": self._describe(shown), "different_tv": before["name"] if changed else ""}

    @_answer
    def pair(self, address, code):
        host, port = parse_address(str(address))
        with self._alone():
            googleadb.pair(host, port, str(code).strip())

    @_answer
    def connect_simulated(self):
        with self._alone():
            self._close()
            self._tv = Tv(SimulatedTransport())
            self._info, self._identity = self._tv.info(), "simulated"
            self._last = None
        return {"tv": self._describe("simulated"), "different_tv": ""}

    @_answer
    def apps(self):
        return packages.list_apps(self._connected(), self._info.brand) | {"unfinished": self._unfinished()}

    @_answer
    def home(self):
        """Everything the Home screens, My layout and Backups pages show."""
        tv = self._connected()
        root = self._root()
        points, damaged = backup.list_points(root)
        result = {
            "points": [_describe_point(point) for point in points],
            "damaged": damaged,
            "unfinished": self._unfinished(),
            "folder": str(root / "backups"),
        }
        result["records"] = [
            {"name": r["name"], "created": r["created"].isoformat(), "host": r["host"], "off_now": r["off_now"]}
            for r in appchanges.find_records(root, appchanges.read_states(tv))
        ]
        try:
            changes.require_launcher(tv)
        except changes.ChangeError as error:
            try:
                launcher.plan_install(tv)
                return result | {"unsupported": str(error), "installable": True}
            except changes.ChangeError as reason:
                return result | {"unsupported": str(reason), "installable": False}
        state = changes.read_state(tv)
        layout = self._layout(state)
        tiles = _components(tv.ask(Query.TILES)) - {LAUNCHER}
        choices = sorted(tiles | {*layout["dock_apps"], *layout["hidden_apps"]}, key=lambda p: _name(p).lower())
        return result | {
            "unsupported": "",
            "current": changes.current_theme(state),
            "themes": [{"id": t.id, "title": t.title, "description": t.description} for t in themes.gallery().values()],
            "layout": layout,
            "choices": [{"package": p, "name": _name(p), "here": p in state.enabled} for p in choices],
        }

    @_answer
    def theme_image(self, theme_id):
        return {"image": "data:image/jpeg;base64," + base64.b64encode(themes.screenshot(str(theme_id))).decode()}

    @_answer
    def preview_theme(self, theme_id, keep_layout):
        theme = themes.get(str(theme_id))
        state = self._ready()
        return self._offer(changes.plan_theme(state, theme, self._layout(state), keep_layout is not False), theme)

    @_answer
    def preview_layout(self, values):
        new = layouts.validate(values)
        return self._offer(changes.plan_layout(self._connected(), self._ready(), new))

    @_answer
    def preview_undo(self, point_id):
        point = backup.load(self._root(), str(point_id))
        if point.kind == backup.APPS:
            return self._offer_apps(appchanges.plan_undo(self._connected(), self._info.brand, point))
        if point.kind == backup.LAUNCHER_SWITCH:
            return self._offer_apps(launcher.plan_undo(self._connected(), point))
        return self._offer(changes.plan_undo(self._ready(), point))

    @_answer
    def preview_apps(self, action, chosen):
        return self._offer_apps(appchanges.plan(self._connected(), self._info.brand, action, chosen))

    @_answer
    def preview_launcher(self):
        return self._offer_apps(launcher.plan_install(self._connected()))

    @_answer
    def keep_as_it_is(self, point_id):
        """Stop pointing out an unfinished change to apps. Nothing on the TV changes."""
        point = backup.load(self._root(), str(point_id))
        if point.kind == backup.APPS:
            point.mark(backup.DONE)

    @_answer
    def import_record(self, name):
        appchanges.import_record(self._connected(), self._root(), str(name), self._info.name)

    @_answer
    def apply(self, plan_id):
        """Do the change that was last previewed. Its id is all the page can choose."""
        with self._alone():
            tv = self._connected()
            plan, self._plan = self._plan, None
            if not plan or plan.id != plan_id:
                raise changes.ChangeError("Preview the change again first.")
            if isinstance(plan, appchanges.AppPlan):
                point, refused = appchanges.apply(
                    tv, self._root(), plan, self._info.name, self._info.brand, self._say, self._pause
                )
                return {"point": point.id, "refused": refused}
            if isinstance(plan, launcher.LauncherPlan):
                point = launcher.apply(tv, self._root(), plan, self._info.name, self._say, self._pause)
                return {"point": point.id, "refused": []}
            mine = self._layout(changes.read_state(tv))
            point = changes.apply(tv, self._root(), plan, self._info.name, mine, self._say, self._pause)
            return {"point": point.id, "refused": []}

    @_answer
    def disconnect(self):
        with self._alone():
            self._close()

    @_answer
    def check_off(self):
        """Is debugging off on the TV that was connected? Only the TV's own refusal proves it."""
        with self._alone():
            self._close()
            if not self._last:
                return {"state": "off"}  # the simulated TV
            try:
                self._check(*self._last, 6)
            except ConnectError as error:
                return {"state": "off" if error.code == "refused" else "unknown"}
            return {"state": "on"}

    @_answer
    def licences(self):
        file = resources.files("tvmanager").joinpath("data", "LICENCES.txt")
        if not file.is_file():
            return {"text": "This copy runs from source. See THIRD_PARTY_NOTICES.md in its folder."}
        return {"text": file.read_text("utf-8")}

    @_answer
    def forget_tv(self, address):
        storage.forget_tv(str(address))
        return {"tvs": storage.load_tvs()}

    @_answer
    def forget_key(self):
        with self._alone():
            self._close()
        return {"existed": storage.forget_key()}

    @_answer
    def open_link(self, name):
        if name in LINKS and self._open_link:
            self._open_link(LINKS[name])

    @contextlib.contextmanager
    def _alone(self):
        """Connecting, disconnecting and changing the TV never overlap."""
        if not self._busy.acquire(blocking=False):
            raise ConnectError("busy", "The app is still working on the last thing you asked for.")
        try:
            yield
        finally:
            self._phase = "idle"
            self._busy.release()

    def _open(self, host, port, waiting):
        try:
            return self._transport(host, port, storage.load_signer(), waiting)
        except ConnectError as error:
            # A Wireless debugging port answers, but wants encryption this app's own connection can't do.
            if error.code != "protocol" or port == 5555:
                raise
            return self._wireless(host, port)

    def _say(self, phase):
        self._phase = phase

    def _connected(self) -> Tv:
        if not self._tv:
            raise ConnectError("not_connected", "Connect to a TV first.")
        return self._tv

    def _ready(self) -> changes.State:
        changes.require_launcher(self._connected())
        return changes.read_state(self._tv)

    def _root(self):
        return storage.data_dir() / "tvs" / self._identity

    def _layout(self, state) -> dict:
        return layouts.load(self._root()) or layouts.from_config(state.config)

    def _unfinished(self) -> dict | None:
        points = backup.list_points(self._root())[0]
        return next((_describe_point(p) for p in points if p.data["status"] == backup.APPLYING), None)

    def _offer_apps(self, plan):
        self._plan = plan
        return {
            "plan": plan.id,
            "title": plan.title,
            "action": getattr(plan, "action", "launcher"),
            "items": plan.items,
            "notes": plan.notes,
            "unchanged": False,
        }

    def _offer(self, plan, theme=None):
        self._plan = plan
        return {
            "plan": plan.id,
            "title": plan.title,
            "unchanged": plan.unchanged,
            "settings": plan.settings,
            "notes": plan.notes,
            "pictures": plan.pictures,
            "description": theme.description if theme else "",
            "credits": theme.credits if theme else "",
        }

    def _describe(self, address):
        return {"name": self._info.name, "android": self._info.android, "address": address}

    def _close(self):
        if self._tv:
            self._tv.close()
        self._tv = self._info = self._plan = None
