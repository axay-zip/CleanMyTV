"""Installing the launcher, going back, and newer TVs that need pairing."""

import hashlib
import json
import sys

import pytest
from test_changes import Bench, fail_once

from tvmanager import appchanges, googleadb, launcher, storage
from tvmanager.api import Api
from tvmanager.device import LAUNCHER, ConnectError, Query
from tvmanager.simulator import STOCK_HOME, SimulatedTransport, new_tv_answers


@pytest.fixture(autouse=True)
def private_home(tmp_path, monkeypatch):
    monkeypatch.setenv("TVMANAGER_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(appchanges, "RECORDS", tmp_path / "none")
    monkeypatch.setattr(launcher, "launcher_file", lambda: launcher.LauncherFile(b"apk" * 9000, "3.7", 26))


@pytest.fixture
def bench():
    return Bench(new_tv_answers())


def home_of(bench):
    return bench.sim.replies[Query.HOME].split()[-1].split("/")[0]


def is_original(bench):
    apps = {app["package"]: app["enabled"] for app in bench.api.apps()["apps"]}
    return home_of(bench) == STOCK_HOME and apps[STOCK_HOME] and LAUNCHER not in apps


@pytest.mark.parametrize("easy", [False, True])
def test_install_use_a_look_and_go_back(bench, easy):
    bench.sim.easy_home = easy
    assert bench.api.home()["installable"]
    result = bench.use(bench.api.preview_launcher())
    assert result["ok"] and home_of(bench) == LAUNCHER and bench.sim.staged == {}
    assert (STOCK_HOME in bench.sim.replies[Query.DISABLED]) is not easy  # turned off only when needed
    assert bench.use(bench.api.preview_theme("aurora", True))["ok"]
    assert bench.use(bench.api.preview_undo(result["point"]))["ok"]
    assert is_original(bench)


def test_the_new_launcher_opens_before_the_original_is_touched(bench):
    bench.use(bench.api.preview_launcher())
    sent = [c for c in bench.sim.sent if c.startswith(("pm install", "am start", "pm disable", "cmd package set-home"))]
    assert sent[0].startswith("pm install") and sent[1].startswith("am start -W -n com.gathin.tvhome")
    assert next(i for i, c in enumerate(sent) if "disable" in c) > 1


@pytest.mark.parametrize(
    "step", ["pm install", "am start -W", "cmd package set-home-activity", "pm disable-user", "am start -a"]
)
def test_a_failure_at_any_step_brings_the_original_back(bench, step):
    fail_once(bench, step)
    result = bench.use(bench.api.preview_launcher())
    assert result["code"] == "change" and "original home screen is back" in result["message"]
    assert is_original(bench) and bench.api.home()["unfinished"] is None


def test_a_refused_install_says_why(bench):
    bench.sim.install_answer = "Failure [INSTALL_FAILED_INSUFFICIENT_STORAGE]"
    assert "INSUFFICIENT_STORAGE" in bench.use(bench.api.preview_launcher())["message"]
    assert is_original(bench) and not any("pm disable-user" in c for c in bench.sim.sent)


def test_a_launcher_that_crashes_never_becomes_home(bench):
    del bench.sim.replies[Query.LAUNCHER_PROCESS]
    assert not bench.use(bench.api.preview_launcher())["ok"]
    assert is_original(bench) and not any("pm disable-user" in c for c in bench.sim.sent)


def test_a_lost_tv_can_go_back_later(bench):
    lost = []

    def fault(what):
        if lost or "pm disable-user" in what:
            lost.append(1)
            raise ConnectionError

    bench.fault = fault
    assert bench.use(bench.api.preview_launcher())["code"] == "unfinished"
    bench.fault = lambda _what: None
    bench.api.connect("192.168.1.50")
    left = bench.api.home()["unfinished"]
    assert left["kind"] == "launcher"
    assert bench.use(bench.api.preview_undo(left["id"]))["ok"] and is_original(bench)
    assert bench.api.home()["unfinished"] is None


@pytest.mark.parametrize(
    "changes, words",
    [
        ({Query.HOME: f"{launcher.GOOGLE_TV}/.home.HomeActivity"}, "restarting"),
        ({Query.HOME: "com.vendor.home/.Main"}, "well enough"),
        ({Query.HOME: "android/com.android.internal.app.ResolverActivity"}, "well enough"),
        ({Query.USERS: "UserInfo{0:Owner:13}\nUserInfo{10:Kids:1030}"}, "user profile"),
        ({Query.SDK: "25"}, "Android 8"),
    ],
)
def test_tvs_it_is_not_proven_on_are_refused(changes, words):
    bench = Bench(new_tv_answers() | changes)
    result = bench.api.preview_launcher()
    assert not result["ok"] and words in result["message"]
    assert bench.api.home()["installable"] is False


def test_a_copy_without_the_launcher_says_so(bench, monkeypatch):
    monkeypatch.setattr(launcher, "launcher_file", lambda: None)
    assert "doesn't include" in bench.api.preview_launcher()["message"]


def test_a_damaged_launcher_file_is_not_used(tmp_path, monkeypatch):
    monkeypatch.undo()
    (tmp_path / "data").mkdir()
    about = {"sha256": hashlib.sha256(b"good").hexdigest(), "version": "1", "min_sdk": 26}
    (tmp_path / "data" / "launcher.json").write_text(json.dumps(about))
    monkeypatch.setattr(launcher.resources, "files", lambda _name: tmp_path)
    assert launcher.launcher_file() is None
    (tmp_path / "data" / "launcher.apk").write_bytes(b"bad")
    with pytest.raises(launcher.ChangeError):
        launcher.launcher_file()


def test_only_known_home_screens_reach_a_command():
    for bad in ("com.gathin.tvhome/.A; reboot", "com.vendor.home/.Main", "x"):
        with pytest.raises(ValueError):
            launcher._set_home(bad)
        with pytest.raises(ValueError):
            launcher._switch_app(False, bad)


# ---- pairing -------------------------------------------------------------------------------------

needs_unix = pytest.mark.skipif(sys.platform == "win32", reason="the stand-in for adb is a shell script")


@pytest.fixture
def fake_adb(tmp_path, monkeypatch):
    path = tmp_path / "adb"
    path.write_text(
        f'#!/bin/sh\necho "$@" >> "{tmp_path}/log"\ncase "$1" in\n'
        f'pair) cat > "{tmp_path}/code"; grep -q 123456 "{tmp_path}/code" && echo "Successfully paired to $2";;\n'
        'connect) echo "connected to $2";;\n'
        'disconnect) ;;\n-s) shift 2; case "$1" in get-state) echo device;; shell) sh -c "$3";; esac;;\nesac\n'
    )
    path.chmod(0o755)
    monkeypatch.setattr(googleadb, "find_adb", lambda: str(path))
    return tmp_path


@needs_unix
def test_pairing_keeps_the_code_off_the_command_line(fake_adb):
    api = Api()
    assert api.pair("192.168.1.50:37123", "123456")["ok"]
    assert (fake_adb / "log").read_text() == "pair 192.168.1.50:37123\n"
    assert api.pair("192.168.1.50:37123", "654321")["code"] == "pairing"
    assert api.pair("192.168.1.50:37123", "12 34")["code"] == "pairing"
    assert api.pair("8.8.8.8:37123", "123456")["code"] == "address"


@needs_unix
def test_an_encrypted_port_uses_googles_adb(fake_adb):
    transport = googleadb.GoogleAdbTransport("192.168.1.50", 40001)
    assert transport.shell("echo hello; echo tvhm-done:$?") == "hello\ntvhm-done:0\n"
    transport.close()
    log = (fake_adb / "log").read_text().splitlines()
    assert log[0] == "connect 192.168.1.50:40001" and log[-1] == "disconnect 192.168.1.50:40001"
    assert all("-s 192.168.1.50:40001" in line for line in log[1:-1])


def test_only_other_ports_fall_back_to_it():
    def encrypted(*_args):
        raise ConnectError("protocol", "no")

    used = []

    def wireless(host, port):
        used.append((host, port))
        return SimulatedTransport()

    api = Api(transport=encrypted, wireless=wireless)
    assert api.connect("192.168.1.50")["code"] == "protocol"
    assert api.connect("192.168.1.50:40001")["ok"]
    assert used == [("192.168.1.50", 40001)]
    assert storage.load_tvs()[0]["address"] == "192.168.1.50:40001"


def test_without_adb_it_says_what_to_install(monkeypatch):
    monkeypatch.setattr(googleadb, "find_adb", lambda: None)
    assert Api().pair("192.168.1.50:37123", "123456")["code"] == "no_adb"


def test_googleadb_keeps_stderr_out_of_shell_and_read(monkeypatch):
    seen = []

    def fake_run(command, **options):
        seen.append((command, options["stderr"]))

        class Done:
            stdout = b"connected to 192.168.1.50:40001\n" if "connect" in command else b"device\n"

        return Done()

    monkeypatch.setattr(googleadb, "find_adb", lambda: "adb")
    monkeypatch.setattr(googleadb.subprocess, "run", fake_run)
    transport = googleadb.GoogleAdbTransport("192.168.1.50", 40001)
    transport.shell("getprop ro.product.model")
    transport.read("/sdcard/Android/data/com.gathin.tvhome/files/config.json")
    assert seen[0][1] == googleadb.subprocess.STDOUT  # connect
    assert seen[1][1] == googleadb.subprocess.PIPE  # get-state
    assert seen[2][1] == googleadb.subprocess.PIPE  # shell
    assert seen[3][1] == googleadb.subprocess.PIPE  # exec-out read
