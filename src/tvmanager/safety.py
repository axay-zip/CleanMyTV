"""What must stay on.

FIXED and FIXED_EXCEPT come from CORE_RE and CORE_OK in cleanyourtv's tools/recovery.py (MIT, Gathin);
tests/test_core.py checks that ours stay at least as strict. The live checks ask this TV which apps
it is relying on now. A question it cannot answer locks everything that might have been the answer.
"""

import re
from dataclasses import dataclass, field

from tvmanager.device import Query, QueryError, Tv

PACKAGE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)*")
_COMPONENT = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+)/[\w.$]+\s*$", re.MULTILINE)

FIXED = re.compile(
    r"android|android\.ext\.(services|shared)|com\.(google\.)?android\.sdksandbox"
    r"|com\.android\.location\.fused|com\.android\.systemui|com\.android\.shell|com\.android\.phone"
    r"|com\.android\.settings|com\.android\.tv\.settings"
    r"|com\.(google\.)?android\.(permissioncontroller|packageinstaller|ext\.services|ext\.shared|modulemetadata)"
    r"|com\.google\.android\.overlay\.modules.*|com\.android\.providers\..*"
    r"|com\.cltv\.mal|com\.mediatek\.(tis|tv\.service|tv\.agent)"
)
FIXED_EXCEPT = re.compile(r"com\.android\.providers\.(calendar|contacts|userdictionary|blockednumber)")
# There is no dependable question for "which app runs the remote", so names that say so are locked.
REMOTE = re.compile(r"(^|[._])(bt_?rcu|rcu|remotecontrol|autopair|keycustom\w*)([._]|$)", re.IGNORECASE)


def fixed_reason(package: str) -> str | None:
    if FIXED.fullmatch(package) and not FIXED_EXCEPT.fullmatch(package):
        return "Part of Android itself. The TV may not start without it."
    if REMOTE.search(package):
        return "Its name says it runs the remote control."
    return None


@dataclass
class LiveChecks:
    in_use: dict[str, str] = field(default_factory=dict)  # package -> why it is locked
    helpers: set[str] = field(default_factory=set)  # accessibility services that are switched on
    unread: list[tuple[str, re.Pattern]] = field(default_factory=list)

    def reason(self, package: str) -> str | None:
        if package in self.in_use:
            return self.in_use[package]
        for what, candidates in self.unread:
            if candidates.search(package):
                return f"Locked because the app couldn't confirm which app is the TV's {what}."
        return None


def _components(text: str) -> set[str]:
    return set(_COMPONENT.findall(text))


def home_apps(tv: Tv) -> set[str]:
    owner = _components(tv.ask(Query.HOME)) - {"android"}
    # No single owner means Android would show a chooser: any of the claimants may be the one in use.
    return owner or _components(tv.ask(Query.HOME_APPS))


def _keyboard(tv: Tv) -> set[str]:
    return _components(tv.ask(Query.KEYBOARD))


def _webview(tv: Tv) -> set[str]:
    return set(re.findall(r"Current WebView package[^:]*:\s*\(([\w.]+),", tv.ask(Query.WEBVIEW)))


def _tv_inputs(tv: Tv) -> set[str]:
    # Ids of real sockets and tuners end in /HW<n> or /HDMI<n>. Channel apps have neither.
    return set(re.findall(r"([A-Za-z_][\w]*(?:\.\w+)+)/[\w.$]+/(?:HW|HDMI)\w*", tv.ask(Query.TV_INPUTS)))


def _live_tv(tv: Tv) -> set[str]:
    return _components(tv.ask(Query.LIVE_TV))


def _settings(tv: Tv) -> set[str]:
    return _components(tv.ask(Query.SETTINGS_APP))


def _installer(tv: Tv) -> set[str]:
    return _components(tv.ask(Query.INSTALLER))


def _names(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.IGNORECASE)


_CHECKS = [
    (
        home_apps,
        "home screen",
        "This is the TV's home screen right now.",
        _names(r"launcher|home|leanback|setupwraith"),
    ),
    (
        _keyboard,
        "on-screen keyboard",
        "This is the on-screen keyboard in use.",
        _names(r"inputmethod|keyboard|\.ime\b"),
    ),
    (_webview, "web engine", "Other apps use this to show web pages and sign-in screens.", _names(r"webview|chrome")),
    (
        _tv_inputs,
        "HDMI and tuner service",
        "HDMI ports and the tuner run through this.",
        _names(r"tvinput|\.tis\b|hdmi|tuner"),
    ),
    (
        _live_tv,
        "HDMI and live TV player",
        "This shows HDMI and live TV on screen.",
        _names(r"tvinput|\.tv$|tvcenter|livetv"),
    ),
    (_settings, "Settings app", "This is the Settings app.", _names(r"settings$")),
    (_installer, "app installer", "Apps are installed and updated through this.", _names(r"installer")),
]


def run_live_checks(tv: Tv) -> LiveChecks:
    checks = LiveChecks()
    for ask, what, reason, candidates in _CHECKS:
        try:
            found = ask(tv)
        except QueryError:
            found = set()
        if not found:
            checks.unread.append((what, candidates))
        for package in found:
            checks.in_use.setdefault(package, reason)
    try:
        services = tv.ask(Query.ACCESSIBILITY)
        checks.helpers = {part.split("/")[0] for part in services.split(":") if "/" in part}
    except QueryError:
        pass  # only adds a note; nothing is unlocked by its absence
    return checks
