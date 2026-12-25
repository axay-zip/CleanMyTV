"""A made-up TV for trying the app and for tests. It answers the same questions as a real one."""

from tvmanager.device import _DONE, Query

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
DISABLED = ["com.google.android.tvlauncher", "com.tcl.bi", "com.tcl.bootadservice"]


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
        Query.TV_INPUTS: "  inputMap: inputId -> TvInputState\n"
        "    com.tcl.tvinput/.TvPassThroughService/HW5: TvInputState{}",
    }


class SimulatedTransport:
    def __init__(self, replies: dict[Query, str] | None = None):
        self.replies = answers() if replies is None else replies
        self.sent: list[str] = []

    def shell(self, command: str) -> str:
        self.sent.append(command)
        for query, reply in self.replies.items():
            if command.startswith(query.value + ";"):
                return f"{reply}\r\n{_DONE}0\r\n"
        return f"unknown command\r\n{_DONE}127\r\n"

    def close(self) -> None:
        pass
