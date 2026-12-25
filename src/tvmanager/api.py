"""What the screen may ask for. The page can call the methods named in PAGE_FUNCTIONS and nothing else.

Each returns {"ok": True, ...} or {"ok": False, "code", "message"}, so a failure always reaches the reader.
"""

import functools
import threading

from tvmanager import __version__, packages, storage
from tvmanager.device import AdbTransport, ConnectError, QueryError, Tv, parse_address
from tvmanager.simulator import SimulatedTransport

PAGE_FUNCTIONS = (
    "start",
    "progress",
    "connect",
    "connect_simulated",
    "apps",
    "disconnect",
    "forget_tv",
    "forget_key",
    "open_link",
)
LINKS = {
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
        except storage.StorageError as error:
            return {"ok": False, "code": "storage", "message": str(error)}
        except OSError as error:
            return {"ok": False, "code": "storage", "message": f"A file could not be saved: {error.strerror}"}

    return wrapped


class Api:
    def __init__(self, open_link=None, transport=AdbTransport):
        self._open_link = open_link
        self._transport = transport
        self._tv: Tv | None = None
        self._info = None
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
        if not self._busy.acquire(blocking=False):
            raise ConnectError("busy", "The app is already connecting to a TV.")
        try:
            self._phase = "connecting"
            self._close()

            def waiting():
                self._phase = "waiting"

            tv = Tv(self._transport(host, port, storage.load_signer(), waiting))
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
            self._tv, self._info = tv, info
            return {"tv": self._describe(shown), "different_tv": before["name"] if changed else ""}
        finally:
            self._phase = "idle"
            self._busy.release()

    @_answer
    def connect_simulated(self):
        self._close()
        self._tv = Tv(SimulatedTransport())
        self._info = self._tv.info()
        return {"tv": self._describe("simulated"), "different_tv": ""}

    @_answer
    def apps(self):
        if not self._tv:
            raise ConnectError("not_connected", "Connect to a TV first.")
        return packages.list_apps(self._tv, self._info.brand)

    @_answer
    def disconnect(self):
        self._close()

    @_answer
    def forget_tv(self, address):
        storage.forget_tv(str(address))
        return {"tvs": storage.load_tvs()}

    @_answer
    def forget_key(self):
        self._close()
        return {"existed": storage.forget_key()}

    @_answer
    def open_link(self, name):
        if name in LINKS and self._open_link:
            self._open_link(LINKS[name])

    def _describe(self, address):
        return {"name": self._info.name, "android": self._info.android, "address": address}

    def _close(self):
        if self._tv:
            self._tv.close()
        self._tv = self._info = None
