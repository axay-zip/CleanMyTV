import json
import re
import socket
import sys
from pathlib import Path

import pytest

from tvmanager import device, packages, safety, storage
from tvmanager.device import ConnectError, Query, QueryError, Tv, parse_address
from tvmanager.simulator import SimulatedTransport, answers

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def private_home(tmp_path, monkeypatch):
    monkeypatch.setenv("TVMANAGER_HOME", str(tmp_path / "home"))


def tv_with(**changes):
    replies = answers()
    for name, reply in changes.items():
        if reply is None:
            del replies[Query[name]]
        else:
            replies[Query[name]] = reply
    return Tv(SimulatedTransport(replies))


def apps(tv):
    return {app["package"]: app for app in packages.list_apps(tv, "TCL")["apps"]}


# ---- read-only promise ------------------------------------------------------------------------


def test_every_command_is_on_the_read_only_list():
    allowed = re.compile(
        r"getprop [\w.]+"
        r"|pm list packages -[s3di]"
        r"|settings get secure \w+"
        r"|dumpsys (webviewupdate|tv_input|window \| grep mCurrentFocus|power \| grep mWakefulness=)"
        r"|pidof [\w.]+"
        r"|pm list users"
        r"|cmd package (resolve-activity|query-activities) --brief( -[adct] [\w.:/-]+)+"
    )
    for query in Query:
        if query is Query.THEME_FILES:  # longer, so checked word by word
            assert not re.search(
                r"\b(rm|mv|cp|put|write|mkdir|touch|am|pm|settings|content|exit)\b|>(?!/dev/null|&1)", query.value
            )
        else:
            assert allowed.fullmatch(query.value), query


def test_only_a_query_can_be_sent():
    transport = SimulatedTransport()
    with pytest.raises(TypeError):
        Tv(transport).ask("pm disable-user com.netflix.ninja")
    assert transport.sent == []


def test_only_one_place_in_the_code_talks_to_the_tv():
    source = "".join(p.read_text("utf-8") for p in (ROOT / "src/tvmanager").glob("*.py"))
    assert len(re.findall(r"transport\.shell\(", source)) == 2  # _run and restart_home
    for call in ("_device.shell(", "_device.exec_out("):
        assert source.count(call) == 1
    for path in (ROOT / "src/tvmanager").glob("*.py"):
        assert path.name == "googleadb.py" or "subprocess" not in path.read_text("utf-8"), path
        assert path.name in ("tvfiles.py", "appchanges.py", "launcher.py", "device.py") or not re.search(
            r"\bChange\(", path.read_text("utf-8")
        ), path
    for call in ("_device.push(", ".reboot(", ".root(", "streaming_shell(", "shell=True", "os.system"):
        assert call not in source


# ---- addresses --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, expected",
    [("192.168.1.50", ("192.168.1.50", 5555)), (" 10.0.0.9:37001 ", ("10.0.0.9", 37001))],
)
def test_home_addresses_are_accepted(text, expected):
    assert parse_address(text) == expected


@pytest.mark.parametrize(
    "text",
    ["", "tv.local", "8.8.8.8", "127.0.0.1", "169.254.1.1", "192.168.1.50:", "192.168.1.50:0",
     "192.168.1.50:99999", "192.168.1.50:55 55", "192.168.1.50;reboot", "192.168.1", "http://192.168.1.2"],
)  # fmt: skip
def test_other_addresses_are_refused(text):
    with pytest.raises(ConnectError) as error:
        parse_address(text)
    assert error.value.code == "address"


@pytest.mark.parametrize(
    "raised, code",
    [(ConnectionRefusedError(), "refused"), (TimeoutError(), "timeout"),
     (OSError(device.errno.EHOSTUNREACH, "No route to host"), "unreachable"), (OSError(1, "odd"), "network")],
)  # fmt: skip
def test_connection_failures_are_told_apart(monkeypatch, raised, code):
    def fail(*_args, **_kwargs):
        raise raised

    monkeypatch.setattr(socket, "create_connection", fail)
    with pytest.raises(ConnectError) as error:
        device.check_port("192.168.1.50", 5555, 1)
    assert error.value.code == code


# ---- answers from the TV ----------------------------------------------------------------------


def test_a_cut_off_answer_is_an_error():
    class Cut(SimulatedTransport):
        def shell(self, command):
            return "package:android\npackage:com.andr"

    with pytest.raises(QueryError):
        Tv(Cut()).ask(Query.PREINSTALLED)


def test_a_dropped_connection_is_an_error():
    class Gone(SimulatedTransport):
        def shell(self, command):
            raise OSError("gone")

    with pytest.raises(QueryError):
        Tv(Gone()).ask(Query.MODEL)


@pytest.mark.parametrize("bad", ["package:a b", "package:com.x;reboot", "package:<img src=x>", "Error: nope"])
def test_unreadable_package_lines_stop_the_list(bad):
    with pytest.raises(QueryError):
        packages.parse_packages(f"package:android\n{bad}")


def test_an_empty_app_list_is_not_shown_as_a_clean_tv():
    with pytest.raises(QueryError):
        packages.list_apps(tv_with(PREINSTALLED=""), "TCL")


# ---- groups -----------------------------------------------------------------------------------


def test_groups_on_the_simulated_tv():
    found = apps(tv_with())
    expected = {
        "android": "protected", "com.tcl.tvinput": "protected", "com.gathin.tvhome": "protected",
        "com.tcl.inputmethod.international": "protected", "com.google.android.webview": "protected",
        "com.google.android.katniss": "job", "com.netflix.ninja": "app", "com.example.weather": "app",
        "com.tcl.messagebox": "junk", "com.example.regionservice": "unknown",
    }  # fmt: skip
    assert {package: found[package]["group"] for package in expected} == expected
    assert found["com.tcl.bi"]["enabled"] is False
    assert found["com.tcl.messagebox"]["enabled"] is True
    assert found["com.example.weather"]["preinstalled"] is False
    assert all(app["reason"] and app["evidence"] for app in found.values())


def test_apps_from_outside_a_store_say_so():
    found = apps(tv_with())
    assert "Google Play" in found["org.videolan.vlc"]["origin"]
    assert "not from an app store" in found["com.example.weather"]["origin"]
    assert apps(tv_with(SOURCES=None))["com.example.weather"]["origin"] == "Installed later"


def test_whatever_is_home_is_protected_even_if_catalogued_otherwise():
    found = apps(tv_with(HOME="com.google.android.videos/.Main"))
    assert found["com.google.android.videos"]["group"] == "protected"


def test_a_home_chooser_protects_every_home_app():
    found = apps(
        tv_with(
            HOME="android/com.android.internal.app.ResolverActivity",
            HOME_APPS="  com.gathin.tvhome/.MainActivity\n  com.google.android.tvlauncher/.MainActivity",
        )
    )
    assert found["com.gathin.tvhome"]["group"] == "protected"
    assert found["com.google.android.tvlauncher"]["group"] == "protected"


@pytest.mark.parametrize(
    "query, package",
    [("KEYBOARD", "com.tcl.inputmethod.international"), ("WEBVIEW", "com.google.android.webview"),
     ("TV_INPUTS", "com.tcl.tvinput"), ("LIVE_TV", "com.tcl.tv")],
)  # fmt: skip
@pytest.mark.parametrize("reply", [None, "null"])
def test_an_unanswered_check_locks_its_candidates(query, package, reply):
    result = packages.list_apps(tv_with(**{query: reply}), "TCL")
    found = {app["package"]: app for app in result["apps"]}
    assert found[package]["group"] == "protected"
    assert result["unconfirmed"]


def test_unread_home_locks_home_screens():
    found = apps(tv_with(HOME=None, HOME_APPS=None))
    assert found["com.google.android.tvlauncher"]["group"] == "protected"
    assert found["com.gathin.tvhome"]["group"] == "protected"


def test_an_active_accessibility_service_is_never_junk():
    found = apps(tv_with(ACCESSIBILITY="com.tcl.messagebox/.Svc:com.x.y/.Z"))
    assert found["com.tcl.messagebox"]["group"] == "job"


def test_channel_apps_are_not_mistaken_for_hdmi():
    text = "com.tcl.tvinput/.Pass/HW5: x\n  com.example.weather/.ChannelService: x"
    assert apps(tv_with(TV_INPUTS=text))["com.example.weather"]["group"] == "app"


# ---- catalogue and evidence -------------------------------------------------------------------


def test_catalogue_is_well_formed():
    entries = packages._data("catalogue.json")["apps"]
    assert len({e["package"] for e in entries}) == len(entries)
    for entry in entries:
        assert safety.PACKAGE.fullmatch(entry["package"])
        assert entry["group"] in packages.GROUPS and entry["name"] and entry["description"]
        if entry["group"] in ("protected", "job"):
            assert entry["stops"], f"{entry['package']} must say what stops working"
        if entry["group"] == "junk":
            assert not safety.fixed_reason(entry["package"])


def test_popular_with_cleaners_is_not_enough_to_be_junk():
    checks = safety.LiveChecks()
    seen = 0
    for package, count in packages.evidence()["packages"].items():
        if package not in packages.catalogue() and count["off"] > 20:
            app = packages.classify(package, enabled=True, preinstalled=True, brand="TCL", checks=checks)
            assert app.group != "junk"
            seen += 1
    assert seen


def test_our_protected_list_is_at_least_as_strict_as_cleanyourtv():
    tools = ROOT / "vendor/cleanyourtv/tools"
    if not tools.exists() or not any(tools.iterdir()):
        pytest.skip("run: git submodule update --init")
    sys.path.insert(0, str(tools))
    import recovery

    samples = set(packages.evidence()["packages"]) | set(packages.catalogue())
    # The upstream pattern spelled out, so names no device list mentions are compared as well.
    samples |= {
        f"com.{google}android.{part}"
        for google in ("", "google.")
        for part in ("sdksandbox", "permissioncontroller", "packageinstaller", "ext.services", "ext.shared",
                     "modulemetadata", "systemui", "shell", "phone", "settings", "tv.settings",
                     "providers.x", "overlay.modules.x", "location.fused")
    } | {"android", "android.ext.services", "android.ext.shared", "com.cltv.mal", "com.mediatek.tis",
         "com.mediatek.tv.service", "com.mediatek.tv.agent"}  # fmt: skip
    core = recovery.core_packages(sorted(samples))
    assert len(core) > 20
    assert [name for name in core if not safety.fixed_reason(name)] == []
    assert recovery.CORE_RE.pattern == f"^({safety.FIXED.pattern})$", "cleanyourtv's rule changed: review ours"


# ---- files on this computer -------------------------------------------------------------------


def test_the_key_is_private_and_does_not_name_this_computer():
    signer = storage.load_signer()
    private, public = storage._key_paths()
    assert signer.GetPublicKey().endswith(" tv-home-manager")
    assert socket.gethostname() not in public.read_text()
    if sys.platform != "win32":
        assert private.stat().st_mode & 0o777 == 0o600
        assert private.parent.stat().st_mode & 0o777 == 0o700
    before = private.read_bytes()
    storage.load_signer()
    assert private.read_bytes() == before
    assert storage.forget_key() is True
    assert not private.exists() and not public.exists()


def test_saved_tvs_follow_the_tv_when_its_address_changes():
    one = storage.tv_identity("SERIAL-1")
    storage.remember_tv("192.168.1.50", "Living room", one)
    storage.remember_tv("192.168.1.30", "Living room", one)
    assert [tv["address"] for tv in storage.load_tvs()] == ["192.168.1.30"]
    assert "SERIAL-1" not in (storage.data_dir() / "tvs.json").read_text()
    storage.forget_tv("192.168.1.30")
    assert storage.load_tvs() == []


@pytest.mark.parametrize("body", ["{", "[]", json.dumps({"format": 99, "tvs": []})])
def test_a_damaged_or_newer_file_is_reported_and_left_alone(body):
    path = storage.data_dir() / "tvs.json"
    path.write_text(body)
    with pytest.raises(storage.StorageError):
        storage.remember_tv("192.168.1.50", "TV", "")
    assert path.read_text() == body
