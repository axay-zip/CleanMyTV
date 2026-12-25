"""The theme files on the TV. This is the only module that makes commands which change it.

New files are sent to a staging folder and checked first. Only then does one command swap them in, so a
connection lost during the slow part leaves the home screen as it was.
"""

import hashlib
import re

from tvmanager.device import LAUNCHER, STAGE_DIR, THEME_DIR, THEME_FILE, Change, Query, QueryError, Tv

_CLEAR_STAGE = Change(f"rm -rf {STAGE_DIR}")
_NEW_STAGE = Change(f"rm -rf {STAGE_DIR} && mkdir {STAGE_DIR}")
_CHECK_STAGE = Change(f"cd {STAGE_DIR} && md5sum *")

# Up to Android 10 the shell can write the launcher's folder itself. From 11 a file the shell makes there
# belongs to the shell and the launcher can't open it, so the launcher's ThemeProvider writes it instead.
# The provider rules and the messages that mean failure come from cleanyourtv's tools/theme.sh (MIT).
_COPY = 'put() { mkdir -p "$(dirname "$D/$1")" && cp "$S/$2" "$D/$1"; }; del() { rm -f "$D/$1"; }; '
_PROVIDER = (
    f"U=content://{LAUNCHER}.theme; "
    'put() { rm -f "$D/$1"; o=$(content write --uri "$U/$1" < "$S/$2" 2>&1) || return 1; '
    'case "$o" in *"Unsupported operation"*|*"Error while accessing provider"*) return 1;; esac; }; '
    'del() { rm -f "$D/$1"; content delete --uri "$U/$1" >/dev/null 2>&1; [ ! -e "$D/$1" ]; }; '
)
COMMAND_LIMIT = 30_000  # some TVs stop answering when one command is longer than about 50 KB


def md5(data: bytes) -> str:
    """To notice damage on the way, not to resist an attacker."""
    return hashlib.md5(data, usedforsecurity=False).hexdigest()


def list_files(tv: Tv) -> dict[str, str]:
    """{name: checksum} for the theme on the TV. Refuses anything that could not be backed up."""
    answer = tv.ask(Query.THEME_FILES)
    if answer == "absent":
        return {}
    if answer == "locked":
        raise QueryError("This TV doesn't let the app read its theme, so it can't be backed up or changed.")
    lines = answer.splitlines()
    if not lines or lines.pop() != "end":
        raise QueryError("The TV sent an incomplete list of theme files.")
    files = {}
    for line in lines:
        found = re.fullmatch(r"([0-9a-f]{32})\s+(.+)", line)
        if not found:
            raise QueryError("The TV sent a list of theme files this app couldn't read.")
        if not THEME_FILE.fullmatch(found[2]):
            raise QueryError(f"There is a file in the TV's theme folder this app can't handle: {found[2][:80]}")
        files[found[2]] = found[1]
    return files


def read_file(tv: Tv, name: str, checksum: str) -> bytes:
    data = tv.read_theme_file(name)
    if md5(data) != checksum:
        raise QueryError(f"{name} did not arrive from the TV intact.")
    return data


def stage(tv: Tv, files: dict[str, bytes]) -> list[str]:
    """Send files to the staging folder. Their order is what swap_command refers to."""
    names = sorted(files)
    tv.change(_NEW_STAGE)
    for number, name in enumerate(names):
        tv.send_staged(files[name], f"{STAGE_DIR}/{number}")
    if names:
        arrived = dict(reversed(line.split()) for line in tv.change(_CHECK_STAGE).splitlines())
        if arrived != {str(number): md5(files[name]) for number, name in enumerate(names)}:
            raise QueryError("The new files did not reach the TV intact.")
    return names


def swap_command(staged: list[str], remove: list[str], sdk: int) -> Change:
    for name in (*staged, *remove):
        if not THEME_FILE.fullmatch(name):
            raise ValueError(f"not a theme file name: {name!r}")
    steps = [f"del '{name}'" for name in sorted(remove)]
    # theme_revision last: a new value tells the launcher that a complete theme is there.
    numbered = sorted(enumerate(staged), key=lambda item: (item[1] == "theme_revision", item[1]))
    steps += [f"put '{name}' {number}" for number, name in numbered]
    command = f"D={THEME_DIR}; S={STAGE_DIR}; {_PROVIDER if sdk >= 30 else _COPY}" + " && ".join(steps or ["true"])
    if len(command) > COMMAND_LIMIT:
        raise ValueError("too many files for one change")
    return Change(command)


def clear_stage(tv: Tv) -> None:
    tv.change(_CLEAR_STAGE)
