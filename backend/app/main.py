from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from . import config, identity, protocol
from .game.core import GameError
from .game.room import Room
from .game.tournament import Tournament
from .hub import Connection, Hub
from .runtime import NotFound, Runtime
from .store import MemoryStore, RedisStore

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("memo")

HELLO_TIMEOUT = 10
MAX_MESSAGE = 8_000
RATE, BURST = 8.0, 25.0


class Bucket:
    def __init__(self, rate: float, burst: float) -> None:
        self.rate, self.burst, self.level, self.at = rate, burst, burst, time.monotonic()

    def take(self) -> bool:
        now = time.monotonic()
        self.level = min(self.burst, self.level + (now - self.at) * self.rate)
        self.at = now
        if self.level < 1:
            return False
        self.level -= 1
        return True


def create_app(cfg: config.Config | None = None) -> FastAPI:
    cfg = cfg or config.load()
    store = RedisStore(cfg.redis_url) if cfg.redis_url else MemoryStore()
    runtime = Runtime(store, tick_seconds=max(0.02, 0.2 * min(1.0, cfg.time_scale)))
    hub = Hub(store, runtime)
    # Per node, not per IP: a whole office usually shares one address.
    creations = Bucket(rate=2, burst=40)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await store.start()
        await runtime.start()
        await hub.start()
        log.info("ready, state in %s", "redis" if cfg.redis_url else "memory")
        yield
        await hub.stop()
        await runtime.stop()
        await store.stop()

    app = FastAPI(title="Missed the Memo", lifespan=lifespan)

    @app.exception_handler(GameError)
    async def game_error(request: Request, exc: GameError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=404 if isinstance(exc, NotFound) else 409)

    @app.get("/healthz")
    async def healthz() -> dict:
        await store.ping()
        return {"ok": True, "connections": sum(len(c) for c in hub.conns.values())}

    async def create(make) -> str:
        if not creations.take():
            raise HTTPException(429, "Lots of games are starting right now. Try again in a moment.")
        for _ in range(10):
            game = make(identity.new_code())
            if await runtime.create(game):
                return game.code
        raise HTTPException(503, "Could not find a free code. Try again.")

    def seat(code: str, player_id: str, kind: str) -> dict:
        return {"code": code, "kind": kind, "player_id": player_id, "token": identity.issue(cfg.secret_key, code, player_id)}

    @app.post("/api/rooms")
    async def create_room(body: protocol.CreateRoom) -> dict:
        host = identity.new_player_id()

        def make(code: str) -> Room:
            room = Room(code=code, created_at=time.time(), time_scale=cfg.time_scale)
            room.join(host, body.name, body.avatar, None)
            return room

        return seat(await create(make), host, "room")

    @app.post("/api/tournaments")
    async def create_tournament(body: protocol.CreateTournament) -> dict:
        organiser = identity.new_player_id()
        title = " ".join(body.title.split()) or "Office tournament"
        code = await create(lambda code: Tournament(
            code=code, created_at=time.time(), title=title, organiser_id=organiser, time_scale=cfg.time_scale,
        ))
        return seat(code, organiser, "tournament")

    @app.get("/api/games/{code}")
    async def peek(code: str) -> dict:
        _, game = await runtime.load(code.upper())
        return {"code": game.code, "kind": game.kind, "phase": game.phase, "title": getattr(game, "title", None)}

    @app.post("/api/games/{code}/join")
    async def join(code: str, body: protocol.Join) -> dict:
        player_id = identity.new_player_id()
        game = await runtime.apply(code.upper(), lambda g, ctx: g.join(player_id, body.name, body.avatar, ctx))
        return seat(game.code, player_id, game.kind)

    @app.websocket("/ws/{code}")
    async def socket(ws: WebSocket, code: str) -> None:
        await ws.accept()
        code = code.upper()
        try:
            # The token travels in the first message, not the URL, so it stays out of access logs.
            hello = protocol.Hello.model_validate_json(await asyncio.wait_for(ws.receive_text(), HELLO_TIMEOUT))
        except (TimeoutError, ValidationError, WebSocketDisconnect, KeyError):
            with contextlib.suppress(RuntimeError):
                await ws.close(1008)
            return
        player_id = identity.verify(cfg.secret_key, code, hello.token)
        conn = Connection(ws, code, player_id)
        pump = asyncio.create_task(conn.pump())
        await hub.add(conn)
        try:
            if player_id:
                await runtime.apply(code, lambda g, ctx: g.connect(player_id, conn.id, ctx))
            await _receive(conn, ws)
        except NotFound:
            with contextlib.suppress(Exception):
                await ws.send_json({"type": "gone"})
                await ws.close(1000)
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            pump.cancel()
            await hub.remove(conn)
            if player_id:
                with contextlib.suppress(GameError):
                    await runtime.apply(code, lambda g, ctx: g.disconnect(player_id, conn.id, ctx))

    async def _receive(conn: Connection, ws: WebSocket) -> None:
        bucket = Bucket(RATE, BURST)
        while True:
            raw = await ws.receive_text()
            if raw == "ping":
                conn.reply({"type": "pong"})
                continue
            if not bucket.take():
                conn.reply({"type": "error", "message": "Slow down a little."})
                continue
            if not conn.player_id:
                conn.reply({"type": "error", "message": "You are watching, not playing."})
                continue
            try:
                if len(raw) > MAX_MESSAGE:
                    raise GameError("That message is too long.")
                cmd = protocol.parse_command.validate_json(raw).model_dump()
                await runtime.apply(conn.code, lambda g, ctx: g.command(conn.player_id, cmd, ctx))
            except ValidationError:
                conn.reply({"type": "error", "message": "That didn't look right. Try again."})
            except NotFound:
                raise
            except GameError as exc:
                conn.reply({"type": "error", "message": str(exc)})

    if cfg.static_dir:
        _serve_frontend(app, Path(cfg.static_dir))
    return app


def _serve_frontend(app: FastAPI, root: Path) -> None:
    app.mount("/assets", StaticFiles(directory=root / "assets"), name="assets")

    @app.middleware("http")
    async def cache_headers(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/assets/") and response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response

    @app.get("/{path:path}", include_in_schema=False)
    async def page(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(404)
        file = (root / path).resolve()
        if path and file.is_file() and file.is_relative_to(root.resolve()):
            return FileResponse(file)
        return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})
