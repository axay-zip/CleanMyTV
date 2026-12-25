"""Connecting to a TV and asking it questions.

This version can only read. Every command the app is able to send is a constant in Query, and Tv.ask
takes a Query rather than text, so nothing from the screen, a file or the TV can become a command.
"""

import contextlib
import errno
import ipaddress
import re
import socket
import threading
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

DEFAULT_PORT = 5555
_HOME = "-a android.intent.action.MAIN -c android.intent.category.HOME"
_APK = "-a android.intent.action.VIEW -d content://a -t application/vnd.android.package-archive"
_CHANNEL = "-a android.intent.action.VIEW -d content://android.media.tv/channel -t vnd.android.cursor.item/channel"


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


class ConnectError(Exception):
    """A connection that did not happen. `code` picks the help the screen shows."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class QueryError(Exception):
    """The TV did not give a complete answer to one question."""


class Transport(Protocol):
    def shell(self, command: str) -> str: ...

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


def _check_port(host: str, port: int, timeout: float) -> None:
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

        _check_port(host, port, timeout=6)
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


class Tv:
    def __init__(self, transport: Transport):
        self._transport = transport
        self._lock = threading.Lock()

    def ask(self, query: Query) -> str:
        """The TV's answer. The marker proves it arrived whole and says whether the command worked."""
        if not isinstance(query, Query):
            raise TypeError("only a Query can be sent to the TV")
        with self._lock:
            try:
                output = self._transport.shell(f"{query.value}; echo {_DONE}$?")
            except Exception as error:
                raise QueryError(f"The TV stopped answering ({type(error).__name__}).") from error
        body, marker, status = output.replace("\r", "").rpartition(_DONE)
        if not marker:
            raise QueryError("The TV's answer was cut short.")
        if status.strip() != "0":
            raise QueryError(f"The TV could not answer {query.name}.")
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
