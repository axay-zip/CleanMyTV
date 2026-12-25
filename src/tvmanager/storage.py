"""Files the app keeps on this computer: its connection key and the list of saved TVs."""

import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

APP_DIR_NAME = "TV Home Manager"
FORMAT = 1


class StorageError(Exception):
    """A saved file could not be read or written."""


def data_dir() -> Path:
    override = os.environ.get("TVMANAGER_HOME")
    if override:
        path = Path(override)
    elif sys.platform == "darwin":
        path = Path.home() / "Library" / "Application Support" / APP_DIR_NAME
    elif os.name == "nt":
        path = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / APP_DIR_NAME
    else:
        path = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "tv-home-manager"
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name != "nt":
        path.chmod(0o700)
    return path


def write_private(path: Path, data: bytes) -> None:
    """Replace a file in one step. mkstemp makes it readable only by this user from the start."""
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


# ---- connection key ----------------------------------------------------------------------------


def _key_paths() -> tuple[Path, Path]:
    folder = data_dir()
    return folder / "adbkey", folder / "adbkey.pub"


def load_signer():
    """The app's own ADB key, made on first use. It never touches the key Google's adb keeps."""
    from adb_shell.auth.keygen import encode_pubkey
    from adb_shell.auth.sign_pythonrsa import PythonRSASigner

    private, public = _key_paths()
    if not private.exists():
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        write_private(
            private,
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ),
        )
        public.unlink(missing_ok=True)
    if not public.exists():
        import base64

        # adb-shell's own writer adds this computer's user and host name. The TV only needs a label.
        write_private(public, base64.b64encode(encode_pubkey(str(private))) + b" tv-home-manager")
    return PythonRSASigner(public.read_text(encoding="utf-8"), private.read_text(encoding="utf-8"))


def forget_key() -> bool:
    existed = False
    for path in _key_paths():
        existed = existed or path.exists()
        path.unlink(missing_ok=True)
    return existed


# ---- saved TVs ---------------------------------------------------------------------------------


def tv_identity(serial: str) -> str:
    """A stable name for one TV that does not reveal its serial number."""
    return hashlib.sha256(b"tv-home-manager:" + serial.encode()).hexdigest()[:16] if serial else ""


def load_tvs() -> list[dict]:
    path = data_dir() / "tvs.json"
    if not path.exists():
        return []
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        if saved["format"] > FORMAT:
            raise StorageError("The saved TV list was written by a newer version of this app.")
        return [
            {key: str(tv.get(key, "")) for key in ("address", "name", "id")} for tv in saved["tvs"] if tv.get("address")
        ]
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise StorageError(f"The saved TV list could not be read: {path}") from error


def _save_tvs(tvs: list[dict]) -> None:
    body = json.dumps({"format": FORMAT, "tvs": tvs}, indent=2)
    write_private(data_dir() / "tvs.json", body.encode("utf-8"))


def remember_tv(address: str, name: str, identity: str) -> None:
    others = [tv for tv in load_tvs() if tv["address"] != address and not (identity and tv["id"] == identity)]
    _save_tvs([{"address": address, "name": name, "id": identity}, *others])


def forget_tv(address: str) -> None:
    _save_tvs([tv for tv in load_tvs() if tv["address"] != address])
