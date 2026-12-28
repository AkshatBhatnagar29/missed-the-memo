"""End to end over real sockets, against both stores. The Redis run uses two nodes."""

import os
import shutil
import socket
import subprocess
import time

import pytest
from fastapi.testclient import TestClient

from app.config import Config
from app.main import create_app


@pytest.fixture(scope="module")
def redis_url():
    if not shutil.which("redis-server"):
        if os.getenv("CI"):
            pytest.fail("redis-server is required in CI")
        pytest.skip("redis-server not installed")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen(["redis-server", "--port", str(port), "--save", ""], stdout=subprocess.DEVNULL)
    time.sleep(0.5)
    yield f"redis://127.0.0.1:{port}"
    proc.terminate()


@pytest.fixture(params=["memory", "redis"])
def nodes(request):
    if request.param == "memory":
        with TestClient(create_app(Config(None, "k", None, 0.01))) as c:
            yield [c, c]
    else:
        url = request.getfixturevalue("redis_url")
        with TestClient(create_app(Config(url, "k", None, 0.01))) as a, TestClient(create_app(Config(url, "k", None, 0.01))) as b:
            yield [a, b]


def until(ws, check):
    for _ in range(400):
        msg = ws.receive_json()
        if msg["type"] == "state" and check(msg["state"]):
            return msg["state"]
    raise AssertionError("never happened")


def test_solo_game_with_bots_across_nodes(nodes):
    a, b = nodes
    host = a.post("/api/rooms", json={"name": "Ana"}).json()
    code = host["code"]
    guest = b.post(f"/api/games/{code.lower()}/join", json={"name": "Ben"}).json()
    assert b.post(f"/api/games/{code}/join", json={"name": "ben"}).status_code == 409
    with a.websocket_connect(f"/ws/{code}") as wa, b.websocket_connect(f"/ws/{code}") as wb:
        wa.send_json({"type": "hello", "token": host["token"]})
        wb.send_json({"type": "hello", "token": guest["token"]})
        until(wa, lambda s: sum(p["present"] for p in s["players"]) == 2)
        wa.send_json({"type": "add_bot"})
        wa.send_json({"type": "add_bot"})
        wb.send_json({"type": "start"})
        while (msg := wb.receive_json())["type"] != "error":
            pass
        assert "host" in msg["message"]
        wa.send_json({"type": "settings", "rounds": 1, "pack": "Pantry"})
        wa.send_json({"type": "start"})
        end = until(wb, lambda s: s["phase"] == "finished")
        assert end["round"]["outcome"] and len(end["standings"]) == 4


def test_tournament_of_bots_finishes(nodes):
    a, b = nodes
    org = a.post("/api/tournaments", json={"title": "Cup"}).json()
    with b.websocket_connect(f"/ws/{org['code']}") as ws:
        ws.send_json({"type": "hello", "token": org["token"]})
        ws.send_json({"type": "settings", "rounds": 1, "pack": "Mixed"})
        ws.send_json({"type": "add_bot", "count": 12})
        ws.send_json({"type": "start"})
        end = until(ws, lambda s: s["phase"] == "finished")
        assert end["stage"] == 2 and end["is_final"]


def test_bad_input_is_refused(nodes):
    a, _ = nodes
    assert a.get("/api/games/ZZZZZ").status_code == 404
    assert a.post("/api/rooms", json={"name": "x" * 100}).status_code == 422
    room = a.post("/api/rooms", json={"name": "Ana"}).json()
    with a.websocket_connect(f"/ws/{room['code']}") as ws:
        ws.send_json({"type": "hello", "token": room["player_id"] + ".forged"})
        assert until(ws, lambda s: True)["you"] is None
        ws.send_json({"type": "start"})
        assert "watching" in ws.receive_json()["message"]
    with a.websocket_connect(f"/ws/{room['code']}") as ws:
        ws.send_json({"type": "hello", "token": room["token"]})
        for junk in ("{", "[]", '{"type":"table_update"}', '{"type":"vote"}'):
            ws.send_text(junk)
        errors = 0
        while errors < 4:
            errors += ws.receive_json()["type"] == "error"
