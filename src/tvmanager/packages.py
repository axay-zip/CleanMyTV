"""The apps on a TV, each sorted into one group with the reason it is there."""

import json
import re
from dataclasses import asdict, dataclass
from functools import lru_cache
from importlib import resources

from tvmanager import safety
from tvmanager.device import Query, QueryError, Tv

PROTECTED, JOB, APP, JUNK, UNKNOWN = "protected", "job", "app", "junk", "unknown"
# "null" is what Android reports for an app sent over debugging.
_FROM_A_FILE = {"null", "com.google.android.packageinstaller", "com.android.packageinstaller"}
GROUPS = (PROTECTED, JOB, APP, JUNK, UNKNOWN)


@dataclass(frozen=True)
class App:
    package: str
    name: str
    description: str
    group: str
    reason: str
    stops: str  # what no longer works without it
    enabled: bool
    preinstalled: bool
    origin: str
    evidence: str


def _data(name: str) -> dict:
    return json.loads(resources.files("tvmanager").joinpath("data", name).read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def catalogue() -> dict[str, dict]:
    return {entry["package"]: entry for entry in _data("catalogue.json")["apps"]}


@lru_cache(maxsize=1)
def evidence() -> dict:
    return _data("evidence.json")


def parse_packages(text: str) -> set[str]:
    names = set()
    for line in text.splitlines():
        name = line.strip().removeprefix("package:")
        if line.strip().startswith("package:") and safety.PACKAGE.fullmatch(name):
            names.add(name)
        elif line.strip():
            # A half-read list would make a locked app look absent, so it is not used at all.
            raise QueryError("The TV's app list had a line this app couldn't read.")
    return names


def _sources(tv: Tv) -> dict[str, str] | None:
    """Which app installed each package. It only adds a note, so an unreadable answer is not an error."""
    try:
        return dict(re.findall(r"^package:([\w.]+)\s+installer=([\w.]+)", tv.ask(Query.SOURCES), re.MULTILINE))
    except QueryError:
        return None


def _origin(package: str, preinstalled: bool, sources: dict[str, str] | None) -> str:
    if preinstalled:
        return "Came with the TV"
    source = (sources or {}).get(package)
    if source == "com.android.vending":
        return "Installed later from Google Play"
    if source in _FROM_A_FILE:
        return "Installed later from a file or computer, not from an app store"
    return "Installed later"


def _evidence_text(package: str, brand: str) -> str:
    data = evidence()
    found = data["packages"].get(package)
    if not found:
        return "None of cleanyourtv's device lists mention it."
    text = f"Turned off in {found['off']} of cleanyourtv's {data['lists']} device lists"
    text += f", deliberately kept in {found['kept']}." if found["kept"] else "."
    brand_lists = data["brands"].get(brand.lower())
    if brand_lists:
        text += f" For {brand}: off in {found['by_brand'].get(brand.lower(), 0)} of {brand_lists}."
    return text


def classify(
    package: str,
    *,
    enabled: bool,
    preinstalled: bool,
    brand: str,
    checks: safety.LiveChecks,
    sources: dict[str, str] | None = None,
) -> App:
    known = catalogue().get(package, {})
    locked = safety.fixed_reason(package) or checks.reason(package)
    if locked:
        group, reason = PROTECTED, locked
    elif known:
        group, reason = known["group"], known.get("why") or known["description"]
    elif not preinstalled:
        group, reason = APP, "It was installed after the TV was set up."
    else:
        group, reason = UNKNOWN, "It came with the TV and nobody has reviewed it for this app yet."
    if package in checks.helpers and group != PROTECTED:
        group = JOB
        reason = "It is switched on as an accessibility service, which button and remote helpers use."
    note = evidence()["packages"].get(package, {}).get("note", "")
    return App(
        package=package,
        name=known.get("name", ""),
        description=known.get("description") or (f"Community note: {note}" if note else locked or ""),
        group=group,
        reason=reason,
        stops=known.get("stops", ""),
        enabled=enabled,
        preinstalled=preinstalled,
        origin=_origin(package, preinstalled, sources),
        evidence=_evidence_text(package, brand),
    )


def list_apps(tv: Tv, brand: str) -> dict:
    preinstalled = parse_packages(tv.ask(Query.PREINSTALLED))
    added = parse_packages(tv.ask(Query.ADDED))
    disabled = parse_packages(tv.ask(Query.DISABLED))
    if "android" not in preinstalled:
        raise QueryError("The TV sent an incomplete app list.")
    checks = safety.run_live_checks(tv)
    sources = _sources(tv)
    apps = [
        classify(
            package,
            enabled=package not in disabled,
            preinstalled=package in preinstalled,
            brand=brand,
            checks=checks,
            sources=sources,
        )
        for package in preinstalled | added
    ]
    apps.sort(key=lambda app: (GROUPS.index(app.group), (app.name or app.package).lower()))
    return {"apps": [asdict(app) for app in apps], "unconfirmed": [what for what, _ in checks.unread]}
