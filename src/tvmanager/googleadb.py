"""Newer TVs that only offer encrypted Wireless debugging, through Google's own adb.

The library this app normally uses can't speak that encryption. Google's adb can, but its terms don't let us
include it, so the app uses a copy that is already installed. This is the only module that starts a program.
"""

import os
import re
import shutil
import subprocess  # noqa: S404  only ever runs the adb found below, never through a shell
import tempfile
from pathlib import Path

from tvmanager.device import ConnectError

_HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # no console window flashing up on Windows


def find_adb() -> str | None:
    name = "adb.exe" if os.name == "nt" else "adb"
    folders = [os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT")]
    folders += [Path.home() / "Library/Android/sdk", "/opt/homebrew/share/android-commandlinetools"]
    if os.environ.get("LOCALAPPDATA"):
        folders.append(Path(os.environ["LOCALAPPDATA"]) / "Android" / "Sdk")
    for folder in filter(None, folders):
        path = Path(folder) / "platform-tools" / name
        if path.is_file():
            return str(path)
    # An app opened from Finder doesn't get the Terminal's PATH.
    return shutil.which("adb") or shutil.which("adb", path="/opt/homebrew/bin:/usr/local/bin")


def _need_adb() -> str:
    adb = find_adb()
    if not adb:
        raise ConnectError("no_adb", "Pairing needs Google's adb, which isn't on this computer.")
    return adb


def _run(command: list[str], timeout: float, stdin: bytes = b"", merge_stderr: bool = True) -> bytes:
    stderr = subprocess.STDOUT if merge_stderr else subprocess.PIPE
    done = subprocess.run(  # noqa: S603
        command, input=stdin, stdout=subprocess.PIPE, stderr=stderr, timeout=timeout, creationflags=_HIDDEN
    )
    return done.stdout


def pair(host: str, port: int, code: str) -> None:
    """Pair once with the code the TV shows. The code goes through stdin, so other programs can't see it."""
    if not re.fullmatch(r"[0-9]{6}", code):
        raise ConnectError("pairing", "The pairing code is the six numbers on the TV.")
    try:
        answer = _run([_need_adb(), "pair", f"{host}:{port}"], 30, code.encode() + b"\n").decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ConnectError("pairing", "The TV didn't answer the pairing request.") from error
    if "Successfully paired" not in answer:
        raise ConnectError("pairing", "The TV didn't accept the pairing.")


class GoogleAdbTransport:
    def __init__(self, host: str, port: int):
        self._adb, self._target = _need_adb(), f"{host}:{port}"
        try:
            answer = _run([self._adb, "connect", self._target], 20).decode("utf-8", "replace")
            state = (
                _run([self._adb, "-s", self._target, "get-state"], 10, merge_stderr=False)
                .decode("utf-8", "replace")
                .strip()
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ConnectError("not_paired", "Google's adb couldn't reach the TV.") from error
        if "connected to" not in answer or state != "device":
            raise ConnectError("not_paired", "The TV didn't accept an encrypted connection from this computer.")

    def _on_tv(self, *arguments: str, timeout: float = 60, merge_stderr: bool = True) -> bytes:
        # -s names this TV exactly, so a command can't reach another one.
        return _run([self._adb, "-s", self._target, *arguments], timeout, merge_stderr=merge_stderr)

    def shell(self, command: str) -> str:
        return self._on_tv("shell", "-T", command, merge_stderr=False).decode("utf-8", "replace")

    def read(self, path: str) -> bytes:
        return self._on_tv("exec-out", f"cat {path}", timeout=90, merge_stderr=False)

    def send(self, data: bytes, path: str) -> None:
        # The caller compares checksums afterwards, so what adb prints isn't needed.
        with tempfile.TemporaryDirectory(prefix="tvhm-") as folder:
            file = Path(folder) / "file"
            file.write_bytes(data)
            self._on_tv("push", str(file), path, timeout=180)

    def close(self) -> None:
        try:
            _run([self._adb, "disconnect", self._target], 10)
        except (OSError, subprocess.TimeoutExpired):
            pass
