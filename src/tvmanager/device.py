"""Connecting to a TV, asking it questions and sending it changes.

Questions are constants in Query and cannot change anything. Changes are Change objects, which only
tvfiles.py makes, from fixed templates and checked names. Neither Tv.ask nor Tv.change takes text, so
nothing from the screen, a file or the TV can become a command.
"""

import base64
import contextlib
import errno
import ipaddress
import re
import socket
import threading
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from tvmanager.vendored import theme_restart

DEFAULT_PORT = 5555
LAUNCHER = "com.gathin.tvhome"
THEME_DIR = f"/sdcard/Android/data/{LAUNCHER}/files"
_PIECE = 24 * 1024
STAGE_DIR = "/data/local/tmp/tvhm"
STAGED_FILE = re.compile(re.escape(STAGE_DIR) + r"/[0-9]{1,3}")
THEME_FILE = re.compile(
    r"config\.json|wallpaper\.jpg|theme_revision|wallpapers/captions\.txt"
    r"|wallpapers/(?!\.)[A-Za-z0-9_.-]{1,120}\.(?:[jJ][pP][eE]?[gG]|[pP][nN][gG]|[wW][eE][bB][pP])"
)
_HOME = "-a android.intent.action.MAIN -c android.intent.category.HOME"
_APK = "-a android.intent.action.VIEW -d content://a -t application/vnd.android.package-archive"
_TILES = "-a android.intent.action.MAIN -c android.intent.category.LEANBACK_LAUNCHER"
_CHANNEL = "-a android.intent.action.VIEW -d content://android.media.tv/channel -t vnd.android.cursor.item/channel"

# Name and checksum of every theme file, or one word saying why there is no list.
_THEME_FILES = (
    f"if [ ! -d {THEME_DIR} ]; then echo absent; "
    f"elif ! ls {THEME_DIR} >/dev/null 2>&1 || ! cd {THEME_DIR} 2>/dev/null; then echo locked; "
    "else ok=1; "
    "for f in config.json wallpaper.jpg theme_revision wallpapers/*; do "
    'if [ -f "$f" ] && [ ! -r "$f" ]; then ok=0; fi; done; '
    'if [ "$ok" = 0 ]; then echo locked; else '
    "for f in config.json wallpaper.jpg theme_revision wallpapers/*; do "
    'if [ -f "$f" ]; then md5sum "$f" 2>/dev/null || ok=0; fi; done; '
    '[ "$ok" = 1 ] && echo end; fi; fi'
)


class Query(Enum):
    BRAND = "getprop ro.product.brand"
    MODEL = "getprop ro.product.model"
    ANDROID = "getprop ro.build.version.release"
    SERIAL = "getprop ro.serialno"
    PREINSTALLED = "pm list packages -s"
    ADDED = "pm list packages -3"
    DISABLED = "pm list packages -d"
    SOURCES = "pm list packages -i"
    HOME = f"cmd package resolve-activity --brief {_HOME}"
    HOME_APPS = f"cmd package query-activities --brief {_HOME}"
    SETTINGS_APP = "cmd package resolve-activity --brief -a android.settings.SETTINGS"
    INSTALLER = f"cmd package resolve-activity --brief {_APK}"
    LIVE_TV = f"cmd package query-activities --brief {_CHANNEL}"
    KEYBOARD = "settings get secure default_input_method"
    ACCESSIBILITY = "settings get secure enabled_accessibility_services"
    WEBVIEW = "dumpsys webviewupdate"
    TV_INPUTS = "dumpsys tv_input"
    SDK = "getprop ro.build.version.sdk"
    TILES = f"cmd package query-activities --brief {_TILES}"
    USERS = "pm list users"
    THEME_FILES = _THEME_FILES
    FOCUS = "dumpsys window | grep mCurrentFocus"
    AWAKE = "dumpsys power | grep mWakefulness="
    LAUNCHER_PROCESS = f"pidof {LAUNCHER}"


@dataclass(frozen=True)
class Change:
    """One command that changes the TV. Only tvfiles.py makes these."""

    command: str


class ConnectError(Exception):
    """A connection that did not happen. `code` picks the help the screen shows."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class QueryError(Exception):
    """The TV did not give a complete answer to one question."""


class Transport(Protocol):
    def shell(self, command: str) -> str: ...

    def read(self, path: str) -> bytes: ...

    def send(self, data: bytes, path: str) -> None: ...

    def close(self) -> None: ...


# ---- addresses ---------------------------------------------------------------------------------

_HOME_NETWORKS = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]


def parse_address(text: str) -> tuple[str, int]:
    """'192.168.1.50' or '192.168.1.50:5555'. Only addresses used inside a home network."""
    host, colon, port_text = text.strip().partition(":")
    try:
        address = ipaddress.IPv4Address(host)
    except ValueError:
        raise ConnectError("address", "That isn't an IP address. It should look like 192.168.1.50.") from None
    if not any(address in network for network in _HOME_NETWORKS):
        raise ConnectError(
            "address", "That address isn't on a home network. TV addresses usually start with 192.168 or 10."
        )
    if not colon:
        return str(address), DEFAULT_PORT
    if not re.fullmatch(r"[0-9]{1,5}", port_text) or not 1 <= int(port_text) <= 65535:
        raise ConnectError("address", "The number after the colon must be between 1 and 65535.")
    return str(address), int(port_text)


# ---- the real connection -----------------------------------------------------------------------


def check_port(host: str, port: int, timeout: float) -> None:
    """Tell 'off', 'debugging is off' and 'blocked by this computer' apart before starting ADB."""
    try:
        socket.create_connection((host, port), timeout=timeout).close()
    except ConnectionRefusedError:
        raise ConnectError("refused", "The TV is on, but it isn't accepting debugging connections.") from None
    except TimeoutError:
        raise ConnectError("timeout", "Nothing answered at that address.") from None
    except OSError as error:
        if error.errno in (errno.EHOSTUNREACH, errno.ENETUNREACH, errno.EHOSTDOWN):
            raise ConnectError("unreachable", "This computer can't reach that address.") from None
        raise ConnectError("network", f"The connection failed: {error.strerror or error}") from None


class AdbTransport:
    def __init__(self, host: str, port: int, signer, on_prompt=None, prompt_timeout: float = 60):
        from adb_shell import exceptions
        from adb_shell.adb_device import AdbDeviceTcp

        check_port(host, port, timeout=6)
        self._device = AdbDeviceTcp(host, port, default_transport_timeout_s=10)
        prompted = threading.Event()

        def key_sent(_device):
            prompted.set()
            if on_prompt:
                on_prompt()

        try:
            self._device.connect(rsa_keys=[signer], auth_timeout_s=prompt_timeout, auth_callback=key_sent)
        except Exception as error:
            self.close()
            if prompted.is_set() or isinstance(error, exceptions.DeviceAuthError):
                raise ConnectError("not_allowed", "The TV didn't get an answer to its debugging prompt.") from error
            raise ConnectError("protocol", "Something answered, but not the way an Android TV does.") from error

    def shell(self, command: str) -> str:
        output = self._device.shell(command, transport_timeout_s=20, read_timeout_s=20, timeout_s=40, decode=False)
        return output.decode("utf-8", errors="replace")

    def read(self, path: str) -> bytes:
        # The exec service sends bytes untouched, which the shell service does not promise.
        return self._device.exec_out(
            f"cat {path}", transport_timeout_s=20, read_timeout_s=20, timeout_s=90, decode=False
        )

    def send(self, data: bytes, path: str) -> None:
        # adb-shell's own push sometimes hangs on pictures. Small pieces through the shell don't, and 24 KB
        # keeps each command short enough for every TV (both from cleanyourtv's tools/b64push.py, MIT).
        # The caller compares checksums afterwards, so a lost piece is noticed.
        self.shell(f": > {path}")
        for start in range(0, len(data), _PIECE):
            self.shell(f"echo {base64.b64encode(data[start : start + _PIECE]).decode()} | base64 -d >> {path}")

    def close(self) -> None:
        # Closing a connection that is already dead has nothing useful to report.
        with contextlib.suppress(Exception):
            self._device.close()


# ---- asking questions --------------------------------------------------------------------------


@dataclass(frozen=True)
class TvInfo:
    brand: str
    model: str
    android: str
    serial: str

    @property
    def name(self) -> str:
        if self.model.lower().startswith(self.brand.lower()):
            return self.model or "Android TV"
        return f"{self.brand} {self.model}".strip()


_DONE = "tvhm-done:"


@contextlib.contextmanager
def _reporting_loss():
    try:
        yield
    except Exception as error:
        raise QueryError(f"The TV stopped answering ({type(error).__name__}).") from error


class Tv:
    def __init__(self, transport: Transport):
        self._transport = transport
        self._lock = threading.Lock()

    def ask(self, query: Query) -> str:
        """The TV's answer. The marker proves it arrived whole and says whether the command worked."""
        if not isinstance(query, Query):
            raise TypeError("only a Query can be asked")
        return self._run(query.value, f"answer {query.name}")

    def change(self, change: Change) -> str:
        if not isinstance(change, Change):
            raise TypeError("only a Change can be sent")
        return self._run(change.command, "make the change")

    def read_theme_file(self, name: str) -> bytes:
        if not THEME_FILE.fullmatch(name):
            raise ValueError("not a theme file name")
        with self._lock, _reporting_loss():
            return self._transport.read(f"{THEME_DIR}/{name}")

    def send_staged(self, data: bytes, path: str) -> None:
        if not STAGED_FILE.fullmatch(path):
            raise ValueError("not a staging path")
        with self._lock, _reporting_loss():
            self._transport.send(data, path)

    def restart_home(self) -> None:
        """cleanyourtv's own restart, which also brings its remote-button helpers back."""
        transport = self._transport

        class Shell:
            def shell(self, command, read_timeout_s):  # the one call theme_restart makes on a device
                return transport.shell(command)

        with self._lock:
            try:
                theme_restart.restart(Shell())
            except Exception as error:
                raise QueryError(f"The home screen did not restart ({error}).") from error

    def _run(self, command: str, what: str) -> str:
        with self._lock, _reporting_loss():
            output = self._transport.shell(f"{command}; echo {_DONE}$?")
        body, marker, status = output.replace("\r", "").rpartition(_DONE)
        if not marker:
            raise QueryError("The TV's answer was cut short.")
        if status.strip() != "0":
            raise QueryError(f"The TV could not {what}.")
        return body.strip()

    def info(self) -> TvInfo:
        return TvInfo(
            brand=self.ask(Query.BRAND),
            model=self.ask(Query.MODEL),
            android=self.ask(Query.ANDROID),
            serial=self.ask(Query.SERIAL),
        )

    def close(self) -> None:
        self._transport.close()
