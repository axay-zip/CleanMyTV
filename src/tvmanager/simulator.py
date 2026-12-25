"""A made-up TV for trying the app and for tests. It answers the same questions and keeps theme files."""

import hashlib
import re

from tvmanager.device import _DONE, LAUNCHER, STAGE_DIR, THEME_DIR, Query

PREINSTALLED = """android com.android.systemui com.android.shell com.android.tv.settings com.android.providers.settings
com.android.providers.media com.android.providers.tv com.android.bluetooth com.android.vending com.google.android.gms
com.google.android.gsf com.google.android.packageinstaller com.google.android.webview com.google.android.katniss
com.google.android.apps.mediashell com.google.android.tv.remote.service com.google.android.marvin.talkback
com.google.android.tts com.google.android.backdrop com.google.android.tvlauncher com.google.android.tvrecommendations
com.google.android.videos com.google.android.play.games com.google.android.feedback com.google.android.partnersetup
com.google.android.youtube.tv com.netflix.ninja com.android.printspooler com.android.dreams.basic
com.android.cts.ctsshim com.tcl.tv com.tcl.tvinput com.tcl.settings com.tcl.keycustomfunctionservice
com.tcl.tcl_bt_rcu_service com.tcl.inputmethod.international com.tcl.versionUpdateApp com.tcl.bi com.tcl.messagebox
com.tcl.bootadservice com.tcl.ui_mediaCenter com.tcl.miracast android.autoinstalls.config.tcl.device
com.example.panelcalibration com.example.regionservice""".split()
ADDED = ["com.gathin.tvhome", "org.videolan.vlc", "com.spotify.tv.android", "com.example.weather"]
TILES = [
    "com.netflix.ninja",
    "com.google.android.youtube.tv",
    "org.videolan.vlc",
    "com.spotify.tv.android",
    "com.example.weather",
    "com.tcl.tv",
    "com.tcl.ui_mediaCenter",
]
DISABLED = ["com.google.android.tvlauncher", "com.tcl.bi", "com.tcl.bootadservice"]


STOCK_HOME = "com.google.android.tvlauncher"


def _listing(names) -> str:
    return "\n".join(f"package:{name}" for name in names)


def answers() -> dict[Query, str]:
    priority = "priority=0 preferredOrder=0 match=0x108000 specificIndex=-1 isDefault=true\n"
    return {
        Query.BRAND: "TCL",
        Query.MODEL: "Simulated TV",
        Query.ANDROID: "9",
        Query.SERIAL: "SIMULATED",
        Query.PREINSTALLED: _listing(PREINSTALLED),
        Query.ADDED: _listing(ADDED),
        Query.SOURCES: "package:org.videolan.vlc  installer=com.android.vending\n"
        "package:com.example.weather  installer=com.google.android.packageinstaller",
        Query.DISABLED: _listing(DISABLED),
        Query.HOME: priority + "com.gathin.tvhome/.MainActivity",
        Query.HOME_APPS: "2 activities found:\n  Activity #0:\n    com.gathin.tvhome/.MainActivity",
        Query.SETTINGS_APP: priority + "com.android.tv.settings/.MainSettings",
        Query.INSTALLER: priority + "com.google.android.packageinstaller/com.android.packageinstaller.InstallStart",
        Query.LIVE_TV: "1 activities found:\n  Activity #0:\n    " + priority + "    com.tcl.tv/.TVActivity",
        Query.KEYBOARD: "com.tcl.inputmethod.international/.TIme",
        Query.ACCESSIBILITY: "null",
        Query.WEBVIEW: "Current WebView Update Service state\n"
        "  Current WebView package (name, version): (com.google.android.webview, 90.0.4430.91)",
        Query.SDK: "28",
        Query.USERS: "Users:\n\tUserInfo{0:Owner:13} running",
        Query.TILES: "\n".join(f"  {name}/.MainActivity" for name in (LAUNCHER, *TILES)),
        Query.FOCUS: f"  mCurrentFocus=Window{{1 u0 {LAUNCHER}/{LAUNCHER}.MainActivity}}",
        Query.AWAKE: "  mWakefulness=Awake",
        Query.LAUNCHER_PROCESS: "4242",
        Query.TV_INPUTS: "  inputMap: inputId -> TvInputState\n"
        "    com.tcl.tvinput/.TvPassThroughService/HW5: TvInputState{}",
    }


def new_tv_answers() -> dict[Query, str]:
    """A TV still on its original home screen."""
    return answers() | {
        Query.ADDED: _listing(p for p in ADDED if p != LAUNCHER),
        Query.DISABLED: "",
        Query.HOME: f"priority=2\n{STOCK_HOME}/.MainActivity",
        Query.FOCUS: f"  mCurrentFocus=Window{{1 u0 {STOCK_HOME}/{STOCK_HOME}.MainActivity}}",
    }


class SimulatedTransport:
    """`before` lets a test break something: it runs ahead of every command, send and read."""

    def __init__(self, replies: dict[Query, str] | None = None, before=None):
        self.replies = answers() if replies is None else dict(replies)
        self.before = before or (lambda _what: None)
        self.sent: list[str] = []
        self.theme: dict[str, bytes] = {"config.json": b'{"rows_below_dock": 1}\n'}
        self.staged: dict[str, bytes] = {}
        self.restarts = 0
        self.install_answer = "Success"
        self.easy_home = False  # switches Home without turning the original off
        self.refuses: set[str] = set()  # apps it will not change

    def shell(self, command: str) -> str:
        self.sent.append(command)
        self.before(command)
        if "__CYT_THEME_RC__" in command:
            return f"{self._restart(command)}\n__CYT_THEME_RC__0\n"
        if command.startswith(Query.THEME_FILES.value + ";"):
            sums = [f"{hashlib.md5(data).hexdigest()}  {name}" for name, data in self.theme.items()]  # noqa: S324
            return "\n".join([*sums, "end", f"{_DONE}0"])
        for query, reply in self.replies.items():
            if command.startswith(query.value + ";"):
                return f"{reply}\r\n{_DONE}0\r\n"
        reply = self._change(command)
        return f"{reply}\n{_DONE}0\n" if reply is not None else f"unknown command\r\n{_DONE}127\r\n"

    def _restart(self, command: str) -> str:
        if command.startswith("am force-stop"):
            self.restarts += 1
        if command.startswith("am get-current-user"):
            return "0"
        return f"{LAUNCHER}/.MainActivity" if "resolve-activity" in command else "null"

    def _change(self, command: str) -> str | None:
        if found := re.match(r"am start -W -n (\S+)/", command):
            self._show(found[1])
            return "Status: ok"
        if command.startswith("am start "):
            self._show(self.replies[Query.HOME].split()[-1].split("/")[0])
            return ""
        if command.startswith("pm install "):
            if self.install_answer == "Success" and self.staged.get("0"):
                self.replies[Query.ADDED] += f"\npackage:{LAUNCHER}"
            return self.install_answer
        if found := re.match(r"cmd package set-home-activity --user 0 (\S+) ", command):
            # Like a real Android TV: it says Success, but the stock home keeps Home while it is on.
            stock_on = STOCK_HOME not in self.replies[Query.DISABLED]
            chosen = f"{STOCK_HOME}/.MainActivity" if stock_on and not self.easy_home else found[1]
            self.replies[Query.HOME] = "priority=0\n" + chosen
            return "Success"
        if found := re.match(r"pm (disable-user --user 0|enable|uninstall) (\S+) ", command):
            return self._change_app(found[1], found[2])
        if command.startswith(f"rm -rf {STAGE_DIR}"):
            self.staged = {}
            return ""
        if command.startswith(f"cd {STAGE_DIR} && md5sum *"):
            return "\n".join(f"{hashlib.md5(data).hexdigest()}  {name}" for name, data in self.staged.items())  # noqa: S324
        if command.startswith(f"D={THEME_DIR};"):
            for name in re.findall(r"del '([^']+)'", command):
                self.theme.pop(name, None)
            for name, number in re.findall(r"put '([^']+)' (\d+)", command):
                self.theme[name] = self.staged[number]
            return ""
        return None

    def _show(self, package: str) -> None:
        self.replies[Query.FOCUS] = f"  mCurrentFocus=Window{{1 u0 {package}/{package}.MainActivity}}"

    def _change_app(self, verb: str, package: str) -> str:
        if package in self.refuses:
            return "Error: java.lang.SecurityException: Cannot disable a protected package"
        off = [p for p in self.replies[Query.DISABLED].replace("package:", "").split() if p != package]
        if verb == "uninstall":
            added = self.replies[Query.ADDED].replace("package:", "").split()
            self.replies[Query.ADDED] = _listing(p for p in added if p != package)
        elif verb != "enable":
            off.append(package)
        self.replies[Query.DISABLED] = _listing(off)
        if package == LAUNCHER and verb == "uninstall":
            self.replies[Query.HOME] = f"priority=0\n{STOCK_HOME}/.MainActivity"
        return "Success"

    def read(self, path: str) -> bytes:
        self.before(f"read {path}")
        return self.theme[path.removeprefix(THEME_DIR + "/")]

    def send(self, data: bytes, path: str) -> None:
        self.before(f"send {path}")
        self.staged[path.removeprefix(STAGE_DIR + "/")] = data

    def close(self) -> None:
        pass
