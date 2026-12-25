"""Turning apps off and on, uninstalling, undo and recovery, on the simulated TV."""

import json

import pytest
from test_changes import Bench, fail_once

from tvmanager import appchanges, backup, packages, storage
from tvmanager.device import Query
from tvmanager.simulator import SimulatedTransport, answers

JUNK = ["com.google.android.feedback", "com.tcl.messagebox"]


@pytest.fixture(autouse=True)
def private_home(tmp_path, monkeypatch):
    monkeypatch.setenv("TVMANAGER_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(appchanges, "RECORDS", tmp_path / "records")
    (tmp_path / "records").mkdir()


@pytest.fixture
def bench():
    return Bench()


def is_on(bench, package):
    return next((app["enabled"] for app in bench.api.apps()["apps"] if app["package"] == package), None)


def sent_changes(bench):
    return [command for command in bench.sim.sent if command.startswith("pm ") and "list packages" not in command]


# ---- what works ----------------------------------------------------------------------------------


def test_turn_off_then_undo(bench):
    result = bench.use(bench.api.preview_apps("off", JUNK))
    assert result["ok"] and result["refused"] == []
    assert [is_on(bench, p) for p in JUNK] == [False, False]
    assert bench.use(bench.api.preview_undo(result["point"]))["ok"]
    assert [is_on(bench, p) for p in JUNK] == [True, True]
    assert bench.api.home()["unfinished"] is None


def test_an_app_that_was_already_off_stays_off_after_undo(bench):
    result = bench.use(bench.api.preview_apps("off", [*JUNK, "com.tcl.bi"]))
    assert not any("com.tcl.bi" in command for command in sent_changes(bench))
    bench.use(bench.api.preview_undo(result["point"]))
    assert is_on(bench, "com.tcl.bi") is False


def test_apps_turned_off_elsewhere_can_be_turned_on(bench):
    assert bench.use(bench.api.preview_apps("on", ["com.tcl.bi"]))["ok"]
    assert is_on(bench, "com.tcl.bi") is True


def test_uninstall_an_added_app(bench):
    preview = bench.api.preview_apps("uninstall", ["com.example.weather"])
    assert "can't be undone" in preview["notes"][0]
    result = bench.use(preview)
    assert result["ok"] and is_on(bench, "com.example.weather") is None
    assert "Play Store" in bench.api.preview_undo(result["point"])["message"]


def test_the_theme_is_not_touched(bench):
    before = dict(bench.sim.theme)
    bench.use(bench.api.preview_apps("off", JUNK))
    assert bench.sim.theme == before and bench.sim.restarts == 0


# ---- what must be refused ------------------------------------------------------------------------


def test_no_protected_app_can_be_forced(bench):
    locked = [app["package"] for app in bench.api.apps()["apps"] if app["group"] == packages.PROTECTED]
    assert {"android", "com.gathin.tvhome", "com.tcl.tvinput", "com.google.android.gms"} <= set(locked)
    for package in locked:
        for action in ("off", "uninstall"):
            assert not bench.api.preview_apps(action, [package])["ok"]
        assert not bench.api.preview_apps("off", [*JUNK, package])["ok"]
    assert sent_changes(bench) == []


@pytest.mark.parametrize(
    "action, chosen",
    [
        ("off", ["x; reboot"]),
        ("off", ["com.not.installed"]),
        ("off", "com.tcl.bi"),
        ("off", []),
        ("off", [None]),
        ("reboot", JUNK),
        ("off", ["com.tcl.bi"]),  # already off
        ("uninstall", JUNK),
        ("uninstall", ["com.google.android.feedback"]),  # came with the TV
        ("uninstall", ["com.example.weather", "org.videolan.vlc"]),
    ],
)
def test_other_requests_that_are_refused(bench, action, chosen):
    assert not bench.api.preview_apps(action, chosen)["ok"]
    assert sent_changes(bench) == [] and bench.api.home()["points"] == []


def test_an_app_that_became_important_since_the_preview_is_left_alone(bench):
    preview = bench.api.preview_apps("off", ["org.videolan.vlc"])
    bench.sim.replies[Query.KEYBOARD] = "org.videolan.vlc/.Keyboard"
    assert "changed since" in bench.use(preview)["message"]
    assert sent_changes(bench) == []


def test_only_package_names_reach_a_command():
    for name in ("a b", "x;y", "$(id)", "", "com.a\nreboot", "-k"):
        with pytest.raises(ValueError):
            appchanges._command("off", name)


# ---- what goes wrong -----------------------------------------------------------------------------


def test_an_app_the_tv_refuses_is_named(bench):
    bench.sim.refuses = {JUNK[0]}
    result = bench.use(bench.api.preview_apps("off", JUNK))
    assert result["ok"] and len(result["refused"]) == 1
    assert [is_on(bench, p) for p in JUNK] == [True, False]
    bench.sim.refuses = {JUNK[0], "com.example.weather"}
    assert "refused" in bench.use(bench.api.preview_apps("off", [JUNK[0]]))["message"]
    assert "refused" in bench.use(bench.api.preview_apps("uninstall", ["com.example.weather"]))["message"]
    assert bench.api.home()["unfinished"] is None


@pytest.mark.parametrize(
    "query, answer",
    [
        (Query.HOME, "com.google.android.tvlauncher/.MainActivity"),
        (Query.FOCUS, "mCurrentFocus=Window{1 u0 com.android.systemui/.Crash}"),
        (Query.TV_INPUTS, "nothing"),
        (Query.KEYBOARD, "null"),
    ],
)
def test_a_tv_that_is_worse_afterwards_is_put_back(bench, query, answer):
    good = bench.sim.replies[query]

    def fault(_what):
        broken = JUNK[1] in bench.sim.replies[Query.DISABLED]
        bench.sim.replies[query] = answer if broken else good

    bench.fault = fault
    result = bench.use(bench.api.preview_apps("off", JUNK))
    assert result["code"] == "change" and "as they were" in result["message"]
    assert [is_on(bench, p) for p in JUNK] == [True, True]
    assert bench.api.home()["points"][0]["status"] == "reverted"


def lose_tv_during(bench, action, chosen, at):
    lost = []

    def fault(what):
        if lost or at in what:
            lost.append(1)
            raise ConnectionError

    preview = bench.api.preview_apps(action, chosen)
    bench.fault = fault
    result = bench.use(preview)
    bench.fault = lambda _what: None
    bench.api.connect("192.168.1.50")
    return result


def test_a_lost_tv_can_be_undone_later(bench):
    result = lose_tv_during(bench, "off", JUNK, f"pm disable-user --user 0 {JUNK[1]}")
    assert result["code"] == "unfinished"
    assert [is_on(bench, p) for p in JUNK] == [False, True]
    left = bench.api.apps()["unfinished"]
    assert left["kind"] == "apps" and left["action"] == "off"
    bench.use(bench.api.preview_theme("aurora", True))  # a new look must not hide it
    assert bench.api.apps()["unfinished"]["id"] == left["id"]
    assert bench.use(bench.api.preview_undo(left["id"]))["ok"]
    assert [is_on(bench, p) for p in JUNK] == [True, True] and bench.api.apps()["unfinished"] is None


def test_a_lost_tv_can_be_finished_or_accepted_later(bench):
    lose_tv_during(bench, "off", JUNK, f"pm disable-user --user 0 {JUNK[1]}")
    left = bench.api.apps()["unfinished"]
    assert bench.use(bench.api.preview_apps("off", left["packages"]))["ok"]
    assert [is_on(bench, p) for p in JUNK] == [False, False]
    assert bench.api.keep_as_it_is(left["id"])["ok"] and bench.api.apps()["unfinished"] is None


def test_an_uninstall_that_finished_before_the_check_failed_says_so(bench):
    fail_once(bench, "am start")
    result = bench.use(bench.api.preview_apps("uninstall", ["com.example.weather"]))
    assert "was uninstalled" in result["message"] and is_on(bench, "com.example.weather") is None
    assert bench.api.apps()["unfinished"] is None


def test_nothing_changes_without_a_backup(bench, monkeypatch):
    preview = bench.api.preview_apps("off", JUNK)
    monkeypatch.setattr(backup, "write_private", lambda *_: (_ for _ in ()).throw(OSError(28, "No space left")))
    assert bench.use(preview)["code"] == "storage"
    assert sent_changes(bench) == []


def test_other_home_screens_are_checked_too():
    stock = "com.google.android.tvlauncher"
    replies = answers() | {
        Query.HOME: f"{stock}/.MainActivity",
        Query.FOCUS: f"mCurrentFocus=Window{{1 u0 {stock}/{stock}.MainActivity}}",
        Query.DISABLED: "",
    }
    del replies[Query.LAUNCHER_PROCESS]
    bench = Bench(replies)
    assert bench.use(bench.api.preview_apps("off", JUNK))["ok"]
    assert not bench.api.preview_apps("off", [stock])["ok"]


# ---- backups and records -------------------------------------------------------------------------


def test_app_backups_say_how_to_undo_by_hand(bench):
    bench.use(bench.api.preview_apps("off", JUNK))
    folder = next((storage.data_dir() / "tvs").glob("*/backups/*"))
    text = (folder / "HOW-TO-UNDO.txt").read_text("utf-8")
    assert all(f"adb shell pm enable {package}" in text for package in JUNK)
    data = json.loads((folder / "point.json").read_text("utf-8"))
    data["apps"]["before"]["x; reboot"] = True
    (folder / "point.json").write_text(json.dumps(data))
    assert bench.api.preview_undo(folder.name)["code"] == "storage"


def write_record(name="recovery-192.168.1.60-0a1b2c3d.json", **changes):
    states = {"com.tcl.bi": "enabled", "com.tcl.bootadservice": "enabled", "com.google.android.tvlauncher": "disabled"}
    record = {"version": 1, "created": "2026-01-02T03:04:05+0000", "host": "192.168.1.60", "packages": states}
    (appchanges.RECORDS / name).write_text(json.dumps(record | changes))


def test_a_cleanyourtv_record_can_be_imported_and_used(bench):
    write_record()
    (found,) = bench.api.home()["records"]
    assert found["off_now"] == 2 and found["host"] == "192.168.1.60"
    assert bench.api.import_record(found["name"])["ok"]
    home = bench.api.home()
    assert home["records"] == [] and home["unfinished"] is None and home["points"][0]["first"]
    assert bench.use(bench.api.preview_undo(home["points"][0]["id"]))["ok"]
    assert is_on(bench, "com.tcl.bi") and is_on(bench, "com.tcl.bootadservice")
    assert is_on(bench, "com.google.android.tvlauncher") is False  # it was off before cleaning


def test_bad_records_are_ignored(bench):
    write_record("recovery-a.json", version=2)
    write_record("recovery-b.json", packages={"x; reboot": "enabled"})
    write_record("recovery-c.json", packages=[])
    write_record("recovery-d.json", created="yesterday")
    write_record("recovery-e.json", packages={"com.not.here": "enabled"})
    (appchanges.RECORDS / "recovery-f.json").write_text("{")
    assert bench.api.home()["records"] == []
    assert not bench.api.import_record("../../secret.json")["ok"]


def test_the_simulated_tv_keeps_its_own_copy():
    replies = answers()
    SimulatedTransport(replies).shell("pm disable-user --user 0 com.tcl.messagebox 2>&1 || true; echo tvhm-done:$?")
    assert replies == answers()
