"""The real connection code against a small stand-in that speaks the ADB protocol on this computer."""

import base64
import re
import socket
import struct
import threading

import pytest

from tvmanager import storage
from tvmanager.api import Api
from tvmanager.device import AdbTransport, ConnectError, Query, QueryError, Tv

CNXN, AUTH, OPEN, OKAY, CLSE, WRTE = (
    int.from_bytes(n, "little") for n in (b"CNXN", b"AUTH", b"OPEN", b"OKAY", b"CLSE", b"WRTE")
)


class FakeTv(threading.Thread):
    def __init__(self, *, knows_key=False, allows=True, reply=b"Example TV\r\ntvhm-done:0\r\n", greeting=None):
        super().__init__(daemon=True)
        self.knows_key, self.allows, self.reply, self.greeting = knows_key, allows, reply, greeting
        self.commands, self.public_key = [], b""
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        self.start()

    def _read(self, connection):
        header = connection.recv(24, socket.MSG_WAITALL)
        if len(header) < 24:
            raise ConnectionError
        command, arg0, _arg1, size, _sum, _magic = struct.unpack("<6I", header)
        return command, arg0, connection.recv(size, socket.MSG_WAITALL) if size else b""

    def _send(self, connection, command, arg0, arg1, data=b""):
        connection.sendall(struct.pack("<6I", command, arg0, arg1, len(data), sum(data), command ^ 0xFFFFFFFF) + data)

    def run(self):
        self.server.accept()[0].close()  # the app's own check that the port is open
        connection, _ = self.server.accept()
        try:
            self._serve(connection)
        except OSError:
            pass

    def _serve(self, connection):
        self._read(connection)
        if self.greeting:
            connection.sendall(self.greeting)
            return
        self._send(connection, AUTH, 1, 0, b"t" * 20)
        self._read(connection)
        if not self.knows_key:
            self._send(connection, AUTH, 1, 0, b"t" * 20)
            _, _, self.public_key = self._read(connection)
            if not self.allows:
                connection.recv(1)
                return
        self._send(connection, CNXN, 0x01000000, 4096, b"device::\0")
        while True:
            _, local, service = self._read(connection)
            self.commands.append(service.rstrip(b"\0").decode())
            self._send(connection, OKAY, 7, local)
            self._send(connection, WRTE, 7, local, self.reply)
            self._read(connection)
            self._send(connection, CLSE, 7, local)
            self._read(connection)


@pytest.fixture(autouse=True)
def private_home(tmp_path, monkeypatch):
    monkeypatch.setenv("TVMANAGER_HOME", str(tmp_path / "home"))


def test_first_connection_waits_for_allow_then_asks_exactly_one_command():
    fake, prompts = FakeTv(), []
    tv = Tv(AdbTransport("127.0.0.1", fake.port, storage.load_signer(), lambda: prompts.append(1)))
    assert tv.ask(Query.MODEL) == "Example TV"
    tv.close()
    assert prompts == [1]
    assert fake.public_key.rstrip(b"\0").endswith(b" tv-home-manager")
    assert fake.commands == ["shell:getprop ro.product.model; echo tvhm-done:$?"]


def test_a_known_computer_is_not_asked_again():
    fake, prompts = FakeTv(knows_key=True), []
    tv = Tv(AdbTransport("127.0.0.1", fake.port, storage.load_signer(), lambda: prompts.append(1)))
    assert tv.ask(Query.MODEL) == "Example TV"
    assert prompts == []


def test_an_ignored_prompt_is_explained():
    fake = FakeTv(allows=False)
    with pytest.raises(ConnectError) as error:
        AdbTransport("127.0.0.1", fake.port, storage.load_signer(), prompt_timeout=0.5)
    assert error.value.code == "not_allowed"


def test_something_that_is_not_a_tv_is_explained():
    fake = FakeTv(greeting=b"HTTP/1.1 400 Bad Request\r\n\r\n")
    with pytest.raises(ConnectError) as error:
        AdbTransport("127.0.0.1", fake.port, storage.load_signer(), prompt_timeout=0.5)
    assert error.value.code == "protocol"


def test_a_failed_command_is_an_error():
    fake = FakeTv(knows_key=True, reply=b"not found\r\ntvhm-done:127\r\n")
    with pytest.raises(QueryError):
        Tv(AdbTransport("127.0.0.1", fake.port, storage.load_signer())).ask(Query.HOME)


def test_files_are_sent_whole_in_short_commands():
    fake, data = FakeTv(knows_key=True, reply=b""), bytes(range(256)) * 300
    Tv(AdbTransport("127.0.0.1", fake.port, storage.load_signer())).send_staged(data, "/data/local/tmp/tvhm/0")
    start, *pieces = fake.commands
    assert start == "shell:: > /data/local/tmp/tvhm/0"
    sent = [re.fullmatch(r"shell:echo (\S+) \| base64 -d >> /data/local/tmp/tvhm/0", piece)[1] for piece in pieces]
    assert b"".join(base64.b64decode(piece) for piece in sent) == data
    assert max(map(len, pieces)) < 34_000


def test_an_encrypted_port_is_passed_to_googles_adb():
    stls = int.from_bytes(b"STLS", "little")
    fake = FakeTv(greeting=struct.pack("<6I", stls, 0x01000000, 0, 0, 0, stls ^ 0xFFFFFFFF))
    used = []

    def wireless(host, port):
        used.append((host, port))
        raise ConnectError("not_paired", "Pair first.")

    api = Api(transport=lambda _h, _p, *rest: AdbTransport("127.0.0.1", fake.port, *rest), wireless=wireless)
    assert api.connect("192.168.1.50:40001")["code"] == "not_paired"
    assert used == [("192.168.1.50", 40001)]
