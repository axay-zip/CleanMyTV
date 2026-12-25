"""What belongs to you rather than to a theme: dock, hidden apps, columns, rows and clock format."""

import json
import re

from tvmanager.safety import PACKAGE
from tvmanager.storage import FORMAT, StorageError, write_private

# What the launcher uses when a theme says nothing, from its res/values/config.xml. A test compares them.
BUILT_IN = {
    "dock_apps": [
        "com.netflix.ninja",
        "com.amazon.amazonvideo.livingroom",
        "com.google.android.youtube.tv",
        "in.startv.hotstar",
    ],
    "fill_dock": True,
    "hidden_apps": ["com.mediatek.wwtv.tvcenter", "com.mitv.gallery"],
    "columns": 4,
    "rows_below_dock": 0,
    "clock_format": "system",
}
KEYS = tuple(BUILT_IN)

# Settings that make up a theme's look. Anything on the TV that is neither here nor in KEYS is about that TV
# or its owner (remote buttons, inputs, language), and is carried over when the look changes.
LOOK = frozenset(
    """
    background_color sky_intensity wallpaper wallpaper_rotation_minutes wallpaper_order wallpaper_dim
    wallpaper_captions wallpaper_moods wallpaper_true_color dock_title dock_row dock_opacity dock_glass dock_band
    dock_even_padding dock_band_all single_row ambient_glow app_glow glow_style glow_snap glass_style fade_rows
    focus_overshoot animations advanced_effects reduced_motion icon_only_buttons icon_only_inputs icon_only_vpn
    show_greeting header_white date_below_clock wifi_status_color wifi_label_width show_network_pill
    always_show_names uniform_tiles tile_menu app_library library_button library_ok_opens show_library_pill
    cinematic_home cinematic_dots cinematic_white_focus cinematic_scrim cinematic_art home_idle_clock_minutes
    back_opens_clock clock_wallpaper clock_wallpaper_dim clock_glow festival seasonal_skin festival_until greeting
    accent_color
    """.split()
)


def _packages(value) -> list[str] | None:
    if not isinstance(value, list) or len(value) > 200:
        return None
    names = [name for name in value if isinstance(name, str) and re.fullmatch(PACKAGE, name)]
    return list(dict.fromkeys(names)) if len(names) == len(value) else None


def _whole(value, low, high):
    return value if type(value) is int and low <= value <= high else None


_CHECK = {
    "dock_apps": _packages,
    "fill_dock": lambda value: value if isinstance(value, bool) else None,
    "hidden_apps": _packages,
    "columns": lambda value: _whole(value, 1, 8),
    "rows_below_dock": lambda value: _whole(value, 0, 3),
    "clock_format": lambda value: value if value in ("system", "12", "24") else None,
}


def from_config(config: dict) -> dict:
    """The layout a theme file produces: its own valid values, and the launcher's for the rest."""
    found = {}
    for key, standard in BUILT_IN.items():
        value = _CHECK[key](config.get(key)) if key in config else None
        found[key] = standard if value is None else value
    return found


def validate(values: dict) -> dict:
    """A layout from the screen or a file, or ValueError naming what is wrong."""
    clean = {}
    for key in KEYS:
        clean[key] = _CHECK[key](values.get(key)) if isinstance(values, dict) else None
        if clean[key] is None:
            raise ValueError(f"The layout has a value that can't be used for {key.replace('_', ' ')}.")
    return clean


def compose(look: dict, layout: dict | None, current: dict) -> dict:
    """A theme file from a look, your layout (or None for the look's own) and what is specific to this TV."""
    result = {key: value for key, value in look.items() if layout is None or key not in KEYS}
    result |= layout or {}
    result |= {key: value for key, value in current.items() if key not in LOOK and key not in KEYS}
    return result


def load(folder) -> dict | None:
    path = folder / "layout.json"
    if not path.exists():
        return None
    try:
        saved = json.loads(path.read_text("utf-8"))
        if saved["format"] > FORMAT:
            raise StorageError("The saved layout was written by a newer version of this app.")
        return validate(saved["layout"])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise StorageError(f"The saved layout could not be read: {path}") from error


def save(folder, layout: dict) -> None:
    body = json.dumps({"format": FORMAT, "layout": validate(layout)}, indent=2)
    write_private(folder / "layout.json", body.encode())
