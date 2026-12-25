"""Checks a packaged app from the inside: is every part there, and does the window work? Never contacts a TV.

Run by scripts/build_app.py as `--self-test FILE`, because a packaged window app has no console to print to.
"""

import json
import socket
import time
from pathlib import Path

STEPS = (
    ("document.body.dataset.ready === 'true'", "the page to start"),
    ("document.getElementById('simulated').click(), true", "the simulated TV"),
    (
        "[...document.querySelectorAll('#gallery img')].filter(i => i.naturalWidth > 400).length === 35",
        "35 pictures in the gallery",
    ),
    ("document.querySelectorAll('#list li').length > 40", "the app list"),
    ("document.fonts.check('16px Outfit')", "the typeface"),
)


def _missing_parts() -> list[str]:
    from tvmanager import launcher, storage
    from tvmanager.api import Api
    from tvmanager.device import AdbTransport, ConnectError

    missing = []
    if launcher.launcher_file() is None:
        missing.append("the launcher is missing")
    if "SIL OPEN FONT LICENSE" not in Api().licences()["text"]:
        missing.append("the licences are missing")
    # A port on this computer that never answers: loads the whole connection library, with a real key.
    with socket.create_server(("127.0.0.1", 0)) as server:
        try:
            AdbTransport("127.0.0.1", server.getsockname()[1], storage.load_signer(), prompt_timeout=1)
        except ConnectError as error:
            if error.code != "protocol" or isinstance(error.__cause__, ImportError):
                missing.append(f"the connection library failed: {error.__cause__!r}")
    return missing


def run(file: str) -> int:
    failures = []

    def drive(window):
        try:
            for script, wanted in STEPS:
                end = time.monotonic() + 40
                while not window.evaluate_js(script):
                    if time.monotonic() > end:
                        raise TimeoutError(f"waited too long for {wanted}")
                    time.sleep(0.2)
        except Exception as error:  # noqa: BLE001  the window must close whatever went wrong
            failures.append(repr(error))
        finally:
            window.destroy()

    try:
        import webview

        from tvmanager.api import Api
        from tvmanager.app import create_window

        failures += _missing_parts()
        webview.start(drive, create_window(Api()), private_mode=True)
    except Exception as error:  # noqa: BLE001  the caller can only see what is written to the file
        failures.append(repr(error))
    Path(file).write_text(json.dumps({"failures": failures}), "utf-8")
    return 1 if failures else 0
