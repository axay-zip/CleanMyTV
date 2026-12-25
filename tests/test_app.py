import re
from importlib import resources

import pytest

from tvmanager import storage
from tvmanager.api import Api
from tvmanager.app import build_page, create_window
from tvmanager.device import ConnectError, Query
from tvmanager.simulator import SimulatedTransport, answers


@pytest.fixture(autouse=True)
def private_home(tmp_path, monkeypatch):
    monkeypatch.setenv("TVMANAGER_HOME", str(tmp_path / "home"))


def api_for(replies=None):
    return Api(transport=lambda host, port, signer, on_prompt: SimulatedTransport(replies))


def test_connect_lists_apps_and_saves_the_tv():
    api = api_for()
    result = api.connect("192.168.1.50")
    assert result["ok"] and result["tv"]["name"] == "TCL Simulated TV"
    assert len(api.apps()["apps"]) > 40
    assert api.start()["tvs"][0]["address"] == "192.168.1.50"
    api.disconnect()
    assert api.apps()["code"] == "not_connected"


def test_a_different_tv_at_a_known_address_is_pointed_out():
    assert api_for().connect("192.168.1.50")["different_tv"] == ""
    other = answers() | {Query.SERIAL: "ANOTHER"}
    assert api_for(other).connect("192.168.1.50")["different_tv"] == "TCL Simulated TV"


def test_failures_come_back_as_answers_and_free_the_connection():
    def refuse(*_args):
        raise ConnectError("refused", "no")

    api = Api(transport=refuse)
    assert api.connect("192.168.1.50") == {"ok": False, "code": "refused", "message": "no"}
    assert api.connect("192.168.1.50")["code"] == "refused"
    assert api.connect("8.8.8.8")["code"] == "address"
    assert api.start()["tvs"] == []


def test_the_simulated_tv_is_never_saved():
    api = Api()
    assert api.connect_simulated()["ok"] and api.apps()["ok"]
    assert storage.load_tvs() == []


def test_only_known_links_open():
    opened = []
    api = Api(open_link=opened.append)
    api.open_link("cleanyourtv")
    api.open_link("https://evil.example")
    assert opened == ["https://github.com/Gathin23/cleanyourtv"]


def test_the_page_cannot_load_or_run_anything_from_outside():
    page = build_page()
    assert "NONCE" not in page and "OUTFIT_DATA" not in page and "/*SCRIPT*/" not in page
    assert "default-src 'none'" in page and "unsafe-inline" not in page
    assert not re.search(r"""(src|href)=["']?(https?:)?//""", page)
    script = resources.files("tvmanager").joinpath("ui", "app.js").read_text("utf-8")
    for risky in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
        assert risky not in script


def test_the_page_reaches_only_the_named_functions():
    window = create_window(Api())
    assert window._js_api is None
    assert set(window._functions) == {name for name in vars(Api) if not name.startswith("_")}


@pytest.mark.parametrize(
    "answer, state",
    [(None, "on"), ("refused", "off"), ("timeout", "unknown"), ("unreachable", "unknown"), ("network", "unknown")],
)
def test_finish_safely_only_believes_a_refusal(answer, state):
    asked = []

    def check(host, port, _timeout):
        asked.append((host, port))
        if answer:
            raise ConnectError(answer, "")

    api = Api(transport=lambda *_: SimulatedTransport(), check=check)
    api.connect("192.168.1.50:5556")
    assert api.check_off() == {"ok": True, "state": state}
    assert asked == [("192.168.1.50", 5556)]
    assert api.apps()["code"] == "not_connected"
    assert api.check_off()["state"] == state  # can be checked again
