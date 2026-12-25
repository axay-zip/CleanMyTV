#!/usr/bin/env python3
"""Open the real window, use it with the simulated TV, and fail if anything is wrong.

    python scripts/smoke_window.py [folder for snapshots, macOS only] [--dark]

It uses a temporary folder for saved files, so your own key and saved TVs are not touched.
"""

import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ["TVMANAGER_HOME"] = tempfile.mkdtemp(prefix="tvhm-smoke-")

import socket  # noqa: E402

listening = []
_listen = socket.socket.listen


def record_listen(self, *args):
    listening.append(self.getsockname())
    return _listen(self, *args)


socket.socket.listen = record_listen

import webview  # noqa: E402

from tvmanager import appchanges, launcher  # noqa: E402
from tvmanager.api import Api  # noqa: E402
from tvmanager.app import create_window  # noqa: E402
from tvmanager.device import ConnectError, Query  # noqa: E402
from tvmanager.simulator import SimulatedTransport, answers, new_tv_answers  # noqa: E402

# Text a TV could send to try to break out of the page or the bridge that carries it.
HOSTILE = """x'"\\');document.title='owned';//</script><img src=x onerror="document.title='owned'">\u2028${1}"""

args = [a for a in sys.argv[1:] if not a.startswith("--")]
folder = Path(args[0]) if args else None
failures = []


def snapshot(window, name):
    if not folder or sys.platform != "darwin":
        return
    from AppKit import NSAppearance, NSBitmapImageRep
    from PyObjCTools import AppHelper

    done = threading.Event()

    def save(image, error):
        if image:
            png = NSBitmapImageRep.imageRepWithData_(image.TIFFRepresentation())
            png.representationUsingType_properties_(4, None).writeToFile_atomically_(str(folder / f"{name}.png"), True)
        done.set()

    def take():
        view = window.native.contentView()
        kind = "NSAppearanceNameDarkAqua" if "--dark" in sys.argv else "NSAppearanceNameAqua"
        window.native.setAppearance_(NSAppearance.appearanceNamed_(kind))
        while not hasattr(view, "takeSnapshotWithConfiguration_completionHandler_"):
            view = view.subviews()[0]
        AppHelper.callLater(0.4, lambda: view.takeSnapshotWithConfiguration_completionHandler_(None, save))

    AppHelper.callAfter(take)
    done.wait(10)


def until(window, expression, seconds=15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if window.evaluate_js(expression):
            return
        time.sleep(0.1)
    failures.append(f"never became true: {expression}")


def check(window, expression, expected):
    actual = window.evaluate_js(expression)
    if actual != expected:
        failures.append(f"{expression}\n    expected {expected!r}, got {actual!r}")


def drive(window):
    try:
        until(window, "document.body.dataset.ready === 'true'", 60)  # the first start is slow on some computers
        window.evaluate_js(
            "document.getElementById('address').value='8.8.8.8'; document.getElementById('connect-button').click()"
        )
        until(window, "!!document.querySelector('#connect-status .problem')")
        snapshot(window, "connect")
        window.evaluate_js("document.getElementById('simulated').click()")
        until(
            window, "[...document.querySelectorAll('#gallery img')].filter(i => i.naturalWidth > 400).length === 35", 40
        )
        snapshot(window, "gallery")
        window.evaluate_js("document.querySelector('[data-theme=aerial]').click()")
        until(window, "!document.getElementById('plan-apply').hidden")
        snapshot(window, "plan")
        window.evaluate_js("document.getElementById('plan-apply').click()")
        until(window, "document.getElementById('plan-status').textContent.startsWith('Done.')", 40)
        snapshot(window, "done")
        window.evaluate_js("document.getElementById('plan-close').click()")
        until(window, "document.querySelector('#gallery li span')?.textContent === 'On your TV now'")
        check(window, "document.querySelector('#gallery button').dataset.theme", "aerial")
        window.evaluate_js("document.querySelector('nav [data-view=layout]').click()")
        window.evaluate_js("document.querySelector('[data-act=\"add org.videolan.vlc\"]').click()")
        window.evaluate_js("document.querySelector('[data-act=\"left org.videolan.vlc\"]').click()")
        check(window, "document.querySelectorAll('#dock li')[3].querySelector('b').textContent.includes('VLC')", True)
        snapshot(window, "layout")
        window.evaluate_js("document.querySelector('#layout-form [type=submit]').click()")
        until(window, "document.getElementById('plan-settings').textContent.includes('VLC')")
        window.evaluate_js("document.getElementById('plan-close').click()")
        window.evaluate_js("document.querySelector('nav [data-view=backups]').click()")
        check(window, "document.querySelectorAll('#points button').length", 1)
        snapshot(window, "backups")
        window.evaluate_js("document.querySelector('#points button').click()")
        until(window, "!document.getElementById('plan-apply').hidden")
        window.evaluate_js("document.getElementById('plan-apply').click()")
        until(window, "document.getElementById('plan-status').textContent.startsWith('Done.')", 40)
        window.evaluate_js("document.getElementById('plan-close').click()")
        window.evaluate_js("document.querySelector('nav [data-view=apps]').click()")
        until(window, "document.querySelectorAll('#list li').length > 40")
        snapshot(window, "apps")
        window.evaluate_js("document.querySelector('.bars [data-group=junk]').click()")
        check(window, "document.querySelectorAll('#list .swatch:not([data-group=junk])').length", 0)
        window.evaluate_js("document.querySelector('#list details').open = true")
        snapshot(window, "junk")
        window.evaluate_js("document.getElementById('suggest').click()")
        check(window, "document.querySelectorAll('#list input:checked').length > 3", True)
        check(window, "document.querySelectorAll('#list input:not(:checked)').length", 0)
        snapshot(window, "suggested")
        window.evaluate_js("document.getElementById('turn-off').click()")
        until(
            window,
            "document.querySelectorAll('#plan-apps li').length > 3 && !document.getElementById('plan-apply').hidden",
        )
        snapshot(window, "apps-plan")
        window.evaluate_js("document.getElementById('plan-apply').click()")
        until(window, "document.getElementById('plan-status').textContent.startsWith('Done.')", 40)
        until(window, "document.getElementById('suggest').hidden")
        window.evaluate_js("document.getElementById('plan-close').click()")
        window.evaluate_js("document.querySelector('.bars [data-group=protected]').click()")
        check(window, "document.querySelectorAll('#list input').length", 0)
        window.evaluate_js("document.querySelector('.bars [data-group=app]').click()")
        window.evaluate_js("document.querySelector('[aria-label=\"Uninstall com.example.weather\"]').click()")
        until(window, "!document.getElementById('plan-sure').hidden")
        check(window, "document.getElementById('plan-apply').disabled", True)
        window.evaluate_js("document.getElementById('sure').click()")
        check(window, "document.getElementById('plan-apply').disabled", False)
        snapshot(window, "uninstall")
        window.evaluate_js("document.getElementById('plan-close').click()")
        window.evaluate_js("var s=document.getElementById('search'); s.value='zzz'; s.oninput()")
        check(window, "document.getElementById('shown').textContent", "0 apps")
        check(window, "document.fonts.check('16px Outfit')", True)
        check(window, "document.documentElement.scrollWidth <= window.innerWidth", True)
        window.evaluate_js(
            "document.getElementById('disconnect').click(); document.getElementById('address').value='192.168.1.50'"
        )
        until(window, "document.getElementById('tv-name').textContent === 'No TV connected'")
        window.evaluate_js("document.getElementById('connect-button').click()")
        until(window, "document.querySelectorAll('#list li').length > 40")
        check(window, "document.getElementById('apps-title').textContent", f"TCL {HOSTILE}")
        check(window, "document.title", "TV Home Manager")
        check(window, "document.querySelectorAll('img[src=x]').length", 0)
        window.evaluate_js("document.querySelector('nav [data-view=about]').click()")
        snapshot(window, "about")
        new_tv(window)
        finish(window)
    except Exception as error:  # noqa: BLE001  the window must close whatever went wrong
        failures.append(repr(error))
    finally:
        window.destroy()


def new_tv(window):
    """A TV still on its original home screen: install the launcher, then go back."""
    window.evaluate_js("document.getElementById('disconnect').click()")
    until(window, "document.getElementById('tv-name').textContent === 'No TV connected'")
    window.evaluate_js("document.getElementById('pairing').open = true")
    snapshot(window, "pairing")
    window.evaluate_js(
        "document.getElementById('address').value='192.168.1.51'; document.getElementById('connect-button').click()"
    )
    until(window, "!!document.querySelector('#home-status button')")
    snapshot(window, "new-tv")
    window.evaluate_js("document.querySelector('#home-status button').click()")
    until(window, "!document.getElementById('plan-apply').hidden")
    snapshot(window, "install-plan")
    window.evaluate_js("document.getElementById('plan-apply').click()")
    until(window, "document.getElementById('plan-status').textContent.startsWith('Done.')", 40)
    window.evaluate_js("document.getElementById('plan-close').click()")
    # The last TV's gallery stays in the page, hidden, until this TV's home screen has been read again.
    until(
        window,
        "!document.getElementById('home-body').hidden && document.querySelectorAll('#gallery img').length === 35",
        40,
    )
    window.evaluate_js("document.querySelector('nav [data-view=backups]').click()")
    snapshot(window, "installed-backups")
    window.evaluate_js("document.querySelector('#points button').click()")
    until(window, "!document.getElementById('plan-apply').hidden")
    window.evaluate_js("document.getElementById('plan-apply').click()")
    until(window, "document.getElementById('plan-status').textContent.startsWith('Done.')", 40)
    window.evaluate_js("document.getElementById('plan-close').click()")
    # The list is also empty while it loads, so wait for the backup itself, now without its button.
    until(window, "!!document.querySelector('#points .who') && !document.querySelector('#points button')")


def finish(window):
    window.evaluate_js("document.getElementById('finish-open').click()")
    check(window, "document.getElementById('finish').open", True)
    window.evaluate_js("document.getElementById('finish-check').click()")
    until(window, "document.getElementById('finish-status').textContent.includes('still accepts')")
    snapshot(window, "finish-still-on")
    window.evaluate_js("document.getElementById('finish-check').click()")
    until(window, "document.getElementById('finish-status').textContent.startsWith('Debugging is off.')")
    snapshot(window, "finish")
    window.evaluate_js("document.getElementById('finish-close').click()")
    check(window, "document.getElementById('finish-open').hidden", True)


answers_to_check = [None, ConnectError("refused", "")]  # still on, then off


def port_check(*_args):
    answer = answers_to_check.pop(0)
    if answer:
        raise answer


def hostile_tv(host, *_args):
    if host == "192.168.1.51":
        return SimulatedTransport(new_tv_answers())
    return SimulatedTransport(answers() | {Query.MODEL: HOSTILE})


launcher.launcher_file = lambda: launcher.LauncherFile(b"stand-in", "3.7", 26)  # a fresh clone has none
appchanges.RECORDS = Path(os.environ["TVMANAGER_HOME"]) / "none"  # never read this computer's real records
window = create_window(Api(transport=hostile_tv, check=port_check))
webview.start(drive, window, private_mode=True)
if listening:
    failures.append(f"a network port was opened: {listening}")
print(json.dumps({"failures": failures}, indent=2))
sys.exit(1 if failures else 0)
