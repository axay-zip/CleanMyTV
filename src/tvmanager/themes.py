"""The gallery: cleanyourtv's themes, read from the pinned copy and checked before use."""

import json
import re
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from tvmanager.device import THEME_FILE
from tvmanager.layout import KEYS

# The packaged app keeps its files in _MEIPASS. From source they are at the top of the repository.
_ROOT = Path(getattr(sys, "_MEIPASS", None) or Path(__file__).resolve().parents[2])
THEMES = _ROOT / "vendor" / "cleanyourtv" / "themes"
CONFIG_LIMIT = 64 * 1024  # the launcher ignores a larger file
_PICTURE_LIMIT = 8 * 1024 * 1024
_TITLES = {"istanbul_v2": "Istanbul II", "weeb": "Weeb", "prismui": "PrismUI"}


class ThemeError(Exception):
    """A theme folder that can't be used."""


@dataclass(frozen=True)
class Theme:
    id: str
    title: str
    description: str
    config: dict
    files: dict[str, bytes]  # everything except config.json, named as on the TV
    credits: str


def _is_picture(data: bytes) -> bool:
    return data.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")) or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")


def parse_config(data: bytes) -> dict:
    if len(data) > CONFIG_LIMIT:
        raise ThemeError("The theme's settings file is too large.")
    try:
        config = json.loads(data.decode("utf-8-sig"))
    except (ValueError, RecursionError) as error:
        raise ThemeError("The theme's settings file can't be read.") from error
    if not isinstance(config, dict):
        raise ThemeError("The theme's settings file can't be read.")
    return config


def dump_config(config: dict) -> bytes:
    data = json.dumps(config, indent=2, ensure_ascii=False).encode() + b"\n"
    if len(data) > CONFIG_LIMIT:
        raise ThemeError("The theme's settings file would be too large for the launcher.")
    return data


def _read(folder: Path, path: Path) -> bytes:
    if path.is_symlink() or not path.resolve().is_relative_to(folder.resolve()):
        raise ThemeError(f"{path.name} points outside the theme's folder.")
    if path.stat().st_size > _PICTURE_LIMIT:
        raise ThemeError(f"{path.name} is too large.")
    return path.read_bytes()


def load_folder(folder: Path, description: str = "") -> Theme:
    config = parse_config(_read(folder, folder / "config.json"))
    files = {}
    for path in [folder / "wallpaper.jpg", *sorted((folder / "wallpapers").glob("*"))]:
        name = path.relative_to(folder).as_posix()
        if not path.is_file():
            continue
        if not THEME_FILE.fullmatch(name):
            raise ThemeError(f"{path.name} has a name the TV can't use.")
        files[name] = _read(folder, path)
        if path.name != "captions.txt" and not _is_picture(files[name]):
            raise ThemeError(f"{path.name} isn't a picture.")
    note = folder / "CREDITS.md"
    title = _TITLES.get(folder.name, folder.name.replace("-", " ").replace("_", " ").capitalize())
    return Theme(
        folder.name, title, description, config, files, _read(folder, note).decode("utf-8") if note.exists() else ""
    )


@lru_cache(maxsize=1)
def _descriptions() -> dict[str, str]:
    rows = re.findall(r"^\| `([\w-]+)/` \| (.*?) \| <img", (THEMES / "README.md").read_text("utf-8"), re.MULTILINE)
    return {name: re.sub(r"\[([^]]+)]\([^)]+\)", r"\1", text).replace("`", "").replace("**", "") for name, text in rows}


@lru_cache(maxsize=1)
def gallery() -> dict[str, Theme]:
    if not (THEMES / "README.md").exists():
        raise ThemeError("The home screens aren't downloaded. Run: git submodule update --init")
    folders = sorted(path for path in THEMES.iterdir() if (path / "config.json").is_file())
    return {folder.name: load_folder(folder, _descriptions().get(folder.name, "")) for folder in folders}


def get(theme_id: str) -> Theme:
    try:
        return gallery()[theme_id]
    except KeyError:
        raise ThemeError("That home screen isn't in the gallery.") from None


def screenshot(theme_id: str) -> bytes:
    return (THEMES / get(theme_id).id / "screenshot.jpg").read_bytes()


def look_of(config: dict) -> dict:
    return {key: value for key, value in config.items() if key not in KEYS}
