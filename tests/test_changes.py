"""Backups, layout and changing the home screen, on the simulated TV and in a real shell."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tvmanager import backup, layout, storage, themes, tvfiles
from tvmanager.api import Api
from tvmanager.device import STAGE_DIR, THEME_DIR, Change, Query, QueryError, Tv
from tvmanager.simulator import SimulatedTransport, answers

ROOT = Path(__file__).resolve().parents[1]
MINE = {
    "dock_apps": ["org.videolan.vlc", "com.netflix.ninja"],
    "fill_dock": False,
    "hidden_apps": ["com.tcl.tv"],
    "columns": 5,
    "rows_below_dock": 2,
    "clock_format": "24",
}


@pytest.fixture(autouse=True)
def private_home(tmp_path, monkeypatch):
    monkeypatch.setenv("TVMANAGER_HOME", str(tmp_path / "home"))


class Bench:
    """The app connected to a simulated TV whose failures a test can choose."""

    def __init__(self, replies=None):
        self.fault = lambda _what: None
        self.sim = SimulatedTransport(replies, before=lambda what: self.fault(what))
        self.api = Api(transport=lambda *_args: self.sim, pause=lambda _seconds: None)
        assert self.api.connect("192.168.1.50")["ok"]

    def use(self, preview):
        assert preview["ok"], preview
        return self.api.apply(preview["plan"])

    def config(self):
        return json.loads(self.sim.theme["config.json"])

    def without_revision(self):
        return {name: data for name, data in self.sim.theme.items() if name != "theme_revision"}


@pytest.fixture
def bench():
    return Bench()


# ---- themes and layout ---------------------------------------------------------------------------


def test_every_gallery_theme_can_be_used():
    assert len(themes.gallery()) == 35
    known = layout.LOOK | set(layout.KEYS)
    for theme in themes.gallery().values():
        assert theme.config.keys() <= known, theme.id
        assert theme.description and themes.screenshot(theme.id).startswith(b"\xff\xd8")
        names = [*theme.files, "config.json", "theme_revision"]
        tvfiles.swap_command(names, names, 28)
        tvfiles.swap_command(names, names, 34)


def test_built_in_layout_matches_the_launcher():
    text = (ROOT / "vendor/cleanyourtv/launcher/app/src/main/res/values/config.xml").read_text("utf-8")
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    for key in ("dock_apps", "hidden_apps"):
        block = re.search(rf'<string-array name="{key}">(.*?)</string-array>', text, re.DOTALL)[1]
        assert re.findall(r"<item>(.*?)</item>", block) == layout.BUILT_IN[key]
    for key in ("columns", "rows_below_dock"):
        assert int(re.search(rf'name="{key}"[^>]*>(\d+)<', text)[1]) == layout.BUILT_IN[key]
    assert re.search(r'name="fill_dock"[^>]*>true<', text)


def test_your_layout_survives_every_theme():
    for theme in themes.gallery().values():
        result = layout.compose(theme.config, MINE, {"locale": "hi", "columns": 8, "dock_glass": True})
        assert layout.from_config(result) == MINE
        assert result["locale"] == "hi"  # about this TV, so kept
        assert result.get("dock_glass") == theme.config.get("dock_glass")  # the old look goes


@pytest.mark.parametrize(
    "key, value",
    [
        ("columns", 0),
        ("columns", 9),
        ("columns", True),
        ("rows_below_dock", 4),
        ("clock_format", "13"),
        ("dock_apps", ["a b"]),
        ("dock_apps", ["x; reboot"]),
        ("hidden_apps", "com.tcl.tv"),
        ("fill_dock", 1),
    ],
)
def test_bad_layouts_are_refused(key, value):
    with pytest.raises(ValueError):
        layout.validate(MINE | {key: value})


def test_theme_folders_are_checked(tmp_path):
    folder = tmp_path / "bad"
    (folder / "wallpapers").mkdir(parents=True)
    for body in (b"[]", b"{", b'{"a":' + b"1" * 70_000 + b"}"):
        (folder / "config.json").write_bytes(body)
        with pytest.raises(themes.ThemeError):
            themes.load_folder(folder)
    (folder / "config.json").write_text("{}")
    for name, data in (("a b.jpg", b"\xff\xd8\xff"), ("run.sh", b"#!"), ("page.jpg", b"<html>")):
        (folder / "wallpapers" / name).write_bytes(data)
        with pytest.raises(themes.ThemeError):
            themes.load_folder(folder)
        (folder / "wallpapers" / name).unlink()
    themes.load_folder(folder)


# ---- a change that works -------------------------------------------------------------------------


def test_theme_layout_then_undo_brings_back_the_exact_files(bench):
    original = dict(bench.sim.theme)
    assert bench.use(bench.api.preview_layout(MINE))["ok"]
    assert layout.from_config(bench.config()) == MINE
    preview = bench.api.preview_theme("aerial", True)
    assert bench.use(preview)["ok"]
    assert layout.from_config(bench.config()) == MINE
    assert sum(name.startswith("wallpapers/") for name in bench.sim.theme) == 11
    home = bench.api.home()
    assert home["current"] == "aerial" and home["layout"] == MINE and home["unfinished"] is None
    assert bench.use(bench.api.preview_theme("minimal", True))["ok"]
    assert not any(name.startswith("wallpapers/") for name in bench.sim.theme)

    first = home["points"][-1]
    assert first["first"]
    assert bench.use(bench.api.preview_undo(first["id"]))["ok"]
    assert bench.without_revision() == original
    assert bench.api.home()["layout"] == layout.from_config(json.loads(original["config.json"]))
    assert bench.sim.staged == {}


def test_the_themes_own_layout_does_not_replace_yours(bench):
    bench.use(bench.api.preview_layout(MINE))
    assert bench.use(bench.api.preview_theme("minimal", False))["ok"]
    assert bench.config()["columns"] == 5 and bench.config()["rows_below_dock"] == 1
    assert bench.api.home()["layout"] == MINE


def test_every_change_gets_a_new_revision_and_a_restart(bench):
    bench.use(bench.api.preview_theme("aurora", True))
    first = bench.sim.theme["theme_revision"]
    assert bench.api.preview_theme("aurora", True)["unchanged"]
    bench.use(bench.api.preview_theme("aurora", True))
    assert re.fullmatch(rb"[0-9a-f]{32}", first) and bench.sim.theme["theme_revision"] != first
    assert bench.sim.restarts == 2


def test_a_preview_changes_nothing(bench):
    before = dict(bench.sim.theme)
    bench.api.preview_theme("aerial", True)
    bench.api.preview_layout(MINE)
    assert bench.sim.theme == before and bench.sim.staged == {} and bench.sim.restarts == 0
    assert bench.api.home()["points"] == []


# ---- changes that must not start -----------------------------------------------------------------


def test_only_the_last_preview_can_be_applied_and_only_once(bench):
    old = bench.api.preview_theme("aerial", True)["plan"]
    new = bench.api.preview_theme("aurora", True)["plan"]
    assert bench.api.apply(old)["code"] == "change"
    assert bench.api.apply(new)["code"] == "change"  # a wrong id also withdraws the preview
    assert bench.sim.restarts == 0


def test_a_tv_changed_since_the_preview_is_left_alone(bench):
    preview = bench.api.preview_theme("aerial", True)
    bench.sim.theme["config.json"] = b'{"columns": 3}'
    assert "changed since" in bench.use(preview)["message"]
    assert bench.config() == {"columns": 3} and bench.api.home()["points"] == []


@pytest.mark.parametrize(
    "answer, words",
    [
        ("locked", "backed up"),
        ("d41d8cd98f00b204e9800998ecf8427e  config.json", "incomplete"),
        ("d41d8cd98f00b204e9800998ecf8427e  wallpapers/my photo.jpg\nend", "can't handle"),
    ],
)
def test_a_theme_that_cannot_be_backed_up_stops_everything(bench, monkeypatch, answer, words):
    shell = bench.sim.shell
    monkeypatch.setattr(
        bench.sim, "shell", lambda c: f"{answer}\ntvhm-done:0" if c.startswith(Query.THEME_FILES.value) else shell(c)
    )
    result = bench.api.preview_theme("aerial", True)
    assert not result["ok"] and words in result["message"]


def test_another_launcher_is_never_touched():
    bench = Bench(answers() | {Query.HOME: "com.google.android.tvlauncher/.MainActivity"})
    assert bench.api.home()["unsupported"]
    assert bench.api.preview_theme("aerial", True)["code"] == "change"


def test_nothing_is_sent_when_the_backup_fails(bench):
    preview = bench.api.preview_theme("aerial", True)

    seen = []
    original = bench.sim.theme["config.json"]

    def fault(what):
        seen.append(what)
        if what.startswith(Query.KEYBOARD.value):
            raise ConnectionError

    bench.fault = fault
    assert not bench.use(preview)["ok"]
    bench.fault = lambda _what: None
    assert not any(what.startswith(("send", "D=", f"rm -rf {STAGE_DIR}")) for what in seen)
    assert bench.sim.theme == {"config.json": original} and bench.api.home()["points"] == []


# ---- changes that fail part way ------------------------------------------------------------------


def fail_once(bench, start, action=None):
    done = []

    def fault(what):
        if not done and start in what:
            done.append(1)
            if action:
                action()
            else:
                raise ConnectionError

    bench.fault = fault


def test_a_failure_while_sending_changes_nothing(bench):
    before = dict(bench.sim.theme)
    fail_once(bench, f"send {STAGE_DIR}/3")
    result = bench.use(bench.api.preview_theme("aerial", True))
    assert result["code"] == "change" and "Nothing was changed" in result["message"]
    assert bench.sim.theme == before and bench.sim.restarts == 0
    assert bench.api.home()["points"][0]["status"] == "reverted"


def test_a_file_damaged_on_the_way_is_not_used(bench):
    before = dict(bench.sim.theme)
    fail_once(bench, f"cd {STAGE_DIR} && md5sum", lambda: bench.sim.staged.update({"0": b"broken"}))
    assert "Nothing was changed" in bench.use(bench.api.preview_theme("aerial", True))["message"]
    assert bench.sim.theme == before


@pytest.mark.parametrize("step", [f"D={THEME_DIR}", "am force-stop", "am start"])
def test_a_failure_during_the_swap_is_undone(bench, step):
    before = dict(bench.sim.theme)
    fail_once(bench, step)
    result = bench.use(bench.api.preview_theme("aerial", True))
    assert result["code"] == "change" and "put back" in result["message"]
    assert bench.without_revision() == before
    home = bench.api.home()
    assert home["points"][0]["status"] == "reverted" and home["unfinished"] is None
    assert home["layout"] == layout.from_config(json.loads(before["config.json"]))


def test_a_home_screen_that_keeps_crashing_is_undone(bench):
    before = dict(bench.sim.theme)
    numbers = iter(range(1000))

    def fault(what):
        broken = "wallpaper_captions" in bench.sim.theme["config.json"].decode()
        bench.sim.replies[Query.LAUNCHER_PROCESS] = str(next(numbers)) if broken else "77"

    bench.fault = fault
    assert "put back" in bench.use(bench.api.preview_theme("aerial", True))["message"]
    assert bench.without_revision() == before


def test_a_lost_tv_is_remembered_and_can_be_put_back_later(bench):
    before = dict(bench.sim.theme)
    lost = []

    def fault(what):
        if lost or "am force-stop" in what:
            lost.append(1)
            raise ConnectionError

    bench.fault = fault
    result = bench.use(bench.api.preview_theme("aerial", True))
    assert result["code"] == "unfinished"
    assert bench.without_revision() != before
    bench.fault = lambda _what: None
    bench.api.connect("192.168.1.50")
    unfinished = bench.api.home()["unfinished"]["id"]
    assert unfinished and bench.use(bench.api.preview_undo(unfinished))["ok"]
    assert bench.without_revision() == before
    assert bench.api.home()["unfinished"] is None


# ---- backups -------------------------------------------------------------------------------------


def test_a_damaged_backup_is_refused(bench):
    bench.use(bench.api.preview_theme("aurora", True))
    point = bench.api.home()["points"][0]["id"]
    folder = next((storage.data_dir() / "tvs").glob(f"*/backups/{point}"))
    (folder / "files" / "config.json").write_bytes(b"{}")
    assert "damaged" in bench.api.preview_undo(point)["message"]
    assert bench.api.preview_undo("../../adbkey")["code"] == "storage"
    (folder / "point.json").write_text("{}")
    assert bench.api.home()["damaged"] == 1


def test_a_backup_cannot_name_files_outside_the_theme(bench):
    bench.use(bench.api.preview_theme("aurora", True))
    path = next((storage.data_dir() / "tvs").glob("*/backups/*/point.json"))
    data = json.loads(path.read_text())
    data["files"]["../../../adbkey"] = "0" * 32
    path.write_text(json.dumps(data))
    assert bench.api.preview_undo(path.parent.name)["code"] == "storage"


def test_a_backup_with_unknown_kind_or_bad_launcher_is_refused(bench):
    bench.use(bench.api.preview_theme("aurora", True))
    path = next((storage.data_dir() / "tvs").glob("*/backups/*/point.json"))
    data = json.loads(path.read_text())
    data["kind"] = "unknown"
    path.write_text(json.dumps(data))
    assert bench.api.preview_undo(path.parent.name)["code"] == "storage"
    data["kind"] = backup.LAUNCHER_SWITCH
    data["launcher"] = {"stock": "invalid/Main", "installed": False}
    path.write_text(json.dumps(data))
    assert bench.api.preview_undo(path.parent.name)["code"] == "storage"


def test_old_backups_go_but_the_first_stays(bench, monkeypatch):
    monkeypatch.setattr(backup, "KEEP", 3)
    for number in range(8):
        assert bench.use(bench.api.preview_theme(["aurora", "minimal"][number % 2], True))["ok"]
    points = bench.api.home()["points"]
    assert len(points) == 4 and points[-1]["first"]


def test_every_backup_is_complete_after_others_are_removed(bench, monkeypatch):
    monkeypatch.setattr(backup, "KEEP", 2)
    for name in ("aerial", "aurora", "aerial", "aurora", "aerial"):
        bench.use(bench.api.preview_theme(name, True))
    root = next((storage.data_dir() / "tvs").iterdir())
    for point in backup.list_points(root)[0]:
        point.read()
    if os.name != "nt":
        assert (root / "backups").stat().st_mode & 0o077 == 0


# ---- commands ------------------------------------------------------------------------------------


def test_only_checked_names_reach_a_command():
    transport = SimulatedTransport()
    tv = Tv(transport)
    for name in (
        "a'; reboot; '.jpg",
        "wallpapers/../../x.jpg",
        "wallpapers/$(id).jpg",
        "/etc/hosts",
        "wallpapers/.x.jpg",
    ):
        with pytest.raises(ValueError):
            tvfiles.swap_command([name], [], 28)
        with pytest.raises(ValueError):
            tvfiles.swap_command([], [name], 28)
        with pytest.raises(ValueError):
            tv.read_theme_file(name)
    with pytest.raises(ValueError):
        tv.send_staged(b"", "/data/local/tmp/tvhm/../x")
    with pytest.raises(TypeError):
        tv.change("reboot")
    assert transport.sent == []


def test_the_restart_code_is_an_unchanged_copy():
    copy = (ROOT / "src/tvmanager/vendored/theme_restart.py").read_text("utf-8")
    assert copy == (ROOT / "vendor/cleanyourtv/tools/theme_restart.py").read_text("utf-8")


@pytest.mark.skipif(sys.platform == "win32", reason="needs a Unix shell")
@pytest.mark.parametrize("sdk", [28, 34])
@pytest.mark.parametrize("fails", [False, True])
def test_the_swap_command_in_a_real_shell(tmp_path, sdk, fails):
    stage, folder, tools = tmp_path / "stage", tmp_path / "files", tmp_path / "bin"
    for path in (stage, folder / "wallpapers", tools):
        path.mkdir(parents=True)
    (folder / "wallpapers/old.jpg").write_text("old")
    (folder / "config.json").write_text("old")
    # A stand-in for Android's `content`, writing where the launcher's ThemeProvider would.
    (tools / "content").write_text(
        f'#!/bin/sh\nn="${{3#content://com.gathin.tvhome.theme/}}"\n'
        f'[ "$1" = write ] && mkdir -p "$(dirname "{folder}/$n")" && cat > "{folder}/$n"\nexit 0\n'
    )
    (tools / "content").chmod(0o755)
    names = ["config.json", "theme_revision", "wallpapers/new.jpg"]
    for number, name in enumerate(names):
        if not (fails and name.endswith("new.jpg")):
            (stage / str(number)).write_text(f"new {name}")
    command = tvfiles.swap_command(names, ["wallpapers/old.jpg"], sdk).command
    command = command.replace(THEME_DIR, str(folder)).replace(STAGE_DIR, str(stage))
    environment = {"PATH": f"{tools}:{os.environ['PATH']}"}
    result = subprocess.run(["/bin/sh", "-c", command], env=environment, capture_output=True, check=False)  # noqa: S603
    assert (result.returncode != 0) is fails
    if not fails:
        found = {p.relative_to(folder).as_posix(): p.read_text() for p in folder.rglob("*") if p.is_file()}
        assert found == {name: f"new {name}" for name in names}


def test_a_change_the_tv_refuses_is_an_error():
    with pytest.raises(QueryError):
        Tv(SimulatedTransport()).change(Change("something the simulated TV doesn't know"))
