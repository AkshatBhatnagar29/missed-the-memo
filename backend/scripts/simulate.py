"""Plays a whole tournament with real WebSocket clients and reports what happened.

    python scripts/simulate.py --players 200 --url http://localhost:8001 --url http://localhost:8002

With several --url values, players are spread over the nodes. Run the servers with
TIME_SCALE=0.1 to finish quickly.
"""

import argparse
import asyncio
import json
import random
import time
from collections import Counter

import httpx
import websockets

stats = Counter()
latencies: list[float] = []


class Client:
    def __init__(self, urls, code, token):
        self.urls, self.code, self.token = urls, code, token
        self.state, self.version = None, 0

    async def run(self, on_state, until, on_pong=lambda: None, on_drop=lambda: None):
        """Follow one game, reconnecting to another node whenever the socket drops."""
        n = random.randrange(len(self.urls))
        while not until(self.state):
            url = self.urls[n % len(self.urls)].replace("http", "ws", 1)
            n += 1
            try:
                async with websockets.connect(f"{url}/ws/{self.code}", open_timeout=10) as ws:
                    await ws.send(json.dumps({"type": "hello", "token": self.token}))
                    stats["connections"] += 1
                    async for raw in ws:
                        msg = json.loads(raw)
                        stats["messages"] += 1
                        stats["bytes"] += len(raw)
                        if msg["type"] == "pong":
                            on_pong()
                        if msg["type"] == "error":
                            stats["error: " + msg["message"]] += 1
                        if msg["type"] == "gone":
                            stats["gone"] += 1
                            return
                        if msg["type"] == "state":
                            if msg["v"] < self.version:
                                stats["went backwards"] += 1
                            self.version, self.state = msg["v"], msg["state"]
                            await on_state(ws, self.state)
                            if until(self.state):
                                return
            except (OSError, websockets.WebSocketException, TimeoutError):
                stats["reconnects"] += 1
                on_drop()
                await asyncio.sleep(random.uniform(0.1, 0.6))


async def play_table(urls, code, token, scale):
    acted = set()
    sent = []

    async def act(ws, s):
        r, me = s["round"], s["you"]
        if not r or not r["role"]:
            return
        if s["phase"] not in ("reveal", "finished") and r["role"] == "impostor" and r["word"]:
            stats["LEAK"] += 1
        key = (s["phase"], s["round_no"], len(r["clues"]))
        if key in acted:
            return
        others = [i for i in r["order"] if i != me]
        cmd = None
        if s["phase"] in ("briefing", "discussion", "reveal"):
            cmd = {"type": "ready", "phase": s["phase"]}
        elif s["phase"] == "clues" and r["current"] == me:
            cmd = {"type": "clue", "text": f"clue {random.randrange(10**6)}"}
        elif s["phase"] == "voting":
            cmd = {"type": "vote", "target": random.choice(others)}
        elif s["phase"] == "guess" and r["options"]:
            cmd = {"type": "guess", "word": random.choice(r["options"])}
        if cmd:
            acted.add(key)
            await asyncio.sleep(random.uniform(0.5, 4) * scale)
            await ws.send(json.dumps(cmd))
            # A socket's messages are handled in order, so this pong means the action was committed.
            sent.append(time.perf_counter())
            await ws.send("ping")
            stats["actions"] += 1

    await Client(urls, code, token).run(
        act, lambda s: s and s["phase"] == "finished",
        on_pong=lambda: latencies.append(time.perf_counter() - sent.pop()) if sent else None,
        on_drop=sent.clear,
    )


async def player(http, urls, code, n, scale):
    r = await http.post(f"{random.choice(urls)}/api/games/{code}/join", json={"name": f"Player {n}", "avatar": n % 12})
    r.raise_for_status()
    token = r.json()["token"]
    tables = {}

    async def follow(ws, s):
        table = s["me"] and s["me"]["table"]
        if table and not s["me"]["out"] and s["phase"] == "stage" and table not in tables:
            tables[table] = asyncio.create_task(play_table(urls, table, token, scale))

    await Client(urls, code, token).run(follow, lambda s: s and s["phase"] == "finished")
    await asyncio.gather(*tables.values())
    stats["players finished"] += 1


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", action="append", required=True)
    ap.add_argument("--players", type=int, default=24)
    ap.add_argument("--rounds", type=int, default=2)
    ap.add_argument("--scale", type=float, default=0.1, help="match the server's TIME_SCALE")
    a = ap.parse_args()
    began = time.time()
    async with httpx.AsyncClient(timeout=30, limits=httpx.Limits(max_connections=100), trust_env=False) as http:
        t = (await http.post(f"{a.url[0]}/api/tournaments", json={"title": "Load test"})).json()
        players = [asyncio.create_task(player(http, a.url, t["code"], n, a.scale)) for n in range(a.players)]
        done_starting = False

        async def organise(ws, s):
            nonlocal done_starting
            if s["phase"] == "lobby" and s["present"] == a.players and not done_starting:
                done_starting = True
                stats["seconds to seat everyone"] = round(time.time() - began, 1)
                await ws.send(json.dumps({"type": "settings", "rounds": a.rounds, "pack": "Mixed"}))
                await ws.send(json.dumps({"type": "start"}))
            elif s["phase"] == "break":
                print(f"{time.time() - began:6.1f}s stage {s['stage']} done, {len(s['tables'])} tables", flush=True)
                await ws.send(json.dumps({"type": "next"}))
            elif s["phase"] == "finished":
                winner = s["tables"][0]["players"][0]
                print(f"{time.time() - began:6.1f}s winner: {winner['name']} with {winner['score']}", flush=True)

        await Client(a.url, t["code"], t["token"]).run(organise, lambda s: s and s["phase"] == "finished")
        await asyncio.gather(*players)
    for key, value in sorted(stats.items()):
        print(f"{key:>34}: {value}")
    latencies.sort()
    if latencies:
        print(f"{'action committed p50 / p99 ms':>34}: {latencies[len(latencies) // 2] * 1000:.0f} / {latencies[int(len(latencies) * .99)] * 1000:.0f}")


asyncio.run(main())
