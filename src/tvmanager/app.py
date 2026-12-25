"""Opens the window. The page is handed over as text, so the app never listens on a network port."""

import argparse
import base64
import secrets
import webbrowser
from importlib import resources

from tvmanager import __version__
from tvmanager.api import PAGE_FUNCTIONS, Api


def build_page() -> str:
    ui = resources.files("tvmanager").joinpath("ui")
    nonce = secrets.token_urlsafe(16)
    font = base64.b64encode(ui.joinpath("outfit.ttf").read_bytes()).decode()
    page = ui.joinpath("index.html").read_text("utf-8")
    for mark, value in (
        ("/*STYLE*/", ui.joinpath("style.css").read_text("utf-8").replace("OUTFIT_DATA", font)),
        ("/*SCRIPT*/", ui.joinpath("app.js").read_text("utf-8")),
        ("NONCE", nonce),
    ):
        page = page.replace(mark, value)
    return page


def create_window(api: Api):
    import webview

    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False
    webview.settings["ALLOW_DOWNLOADS"] = False
    window = webview.create_window("TV Home Manager", html=build_page(), width=1120, height=780, min_size=(760, 560))
    # Not js_api=api: pywebview would let the page follow any attribute of it, private ones included.
    window.expose(*(getattr(api, name) for name in PAGE_FUNCTIONS))
    return window


def main() -> int:
    parser = argparse.ArgumentParser(prog="tv-home-manager")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--self-test", metavar="FILE", help=argparse.SUPPRESS)
    chosen = parser.parse_args()
    if chosen.self_test:
        from tvmanager.selftest import run

        return run(chosen.self_test)
    import webview

    create_window(Api(open_link=webbrowser.open))
    webview.start(private_mode=True)
    return 0
