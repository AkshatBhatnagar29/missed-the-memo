"""Runs the rules: load, apply, commit, deliver. Everything stateful about a game goes through here."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import random
import time
from collections.abc import Callable
from typing import Annotated
from weakref import WeakValueDictionary

from pydantic import Field, TypeAdapter

from .game.core import Ctx, Effect, GameError
from .game.room import Room
from .game.tournament import Tournament
from .store import Store

log = logging.getLogger("memo.runtime")

Game = Room | Tournament
_parse = TypeAdapter(Annotated[Game, Field(discriminator="kind")])

MAX_RETRIES = 40


class NotFound(GameError):
    pass


class Runtime:
    def __init__(self, store: Store, tick_seconds: float = 0.2) -> None:
        self.store = store
        self.tick_seconds = tick_seconds
        self._locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()
        self._tasks: set[asyncio.Task] = set()
        self._clock: asyncio.Task | None = None

    async def start(self) -> None:
        self._clock = asyncio.create_task(self._run_clock())

    async def stop(self) -> None:
        if self._clock:
            self._clock.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._clock
        if self._tasks:
            await asyncio.wait(self._tasks, timeout=3)

    async def create(self, game: Game) -> bool:
        return await self.store.create(game.code, game.model_dump_json(), game.next_wake(time.time()))

    async def load(self, code: str) -> tuple[int, Game]:
        row = await self.store.load(code)
        if not row:
            raise NotFound("No game with that code. Check it and try again.")
        return row[0], _parse.validate_json(row[1])

    async def apply(self, code: str, change: Callable[[Game, Ctx], None]) -> Game:
        """Apply one change atomically.

        The lock queues changes made on this node; the version check catches those from
        other nodes, in which case the pure rules simply run again on fresh state.
        """
        lock = self._locks.setdefault(code, asyncio.Lock())
        async with lock:
            for attempt in range(MAX_RETRIES):
                version, game = await self.load(code)
                now = time.time()
                change(game, Ctx(now))
                if await self.store.commit(code, version, game.model_dump_json(), game.next_wake(now)):
                    break
                await asyncio.sleep(random.uniform(0, 0.01 * min(attempt + 1, 10)))
            else:
                raise GameError("The server is busy. Try that again.")
        if game.outbox:
            self._spawn(self._deliver(code, list(game.outbox)))
        return game

    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _deliver(self, source: str, effects: list[Effect]) -> None:
        """Deliver, then acknowledge. If this node dies in between, the source's timer delivers again."""
        done: set[str] = set()
        for effect in effects:
            try:
                if effect.kind == "create_room":
                    await self.create(Room.model_validate(effect.payload))  # False means it already exists.
                else:
                    await self.apply(effect.target, lambda g, ctx, e=effect: g.table_update(e.payload, ctx))
                done.add(effect.id)
            except NotFound:
                done.add(effect.id)
            except Exception:
                log.exception("effect %s will be retried", effect.id)
        if done:
            try:
                await self.apply(source, lambda g, ctx: g.ack(done))
            except Exception:
                log.exception("ack for %s will be retried", source)

    async def _run_clock(self) -> None:
        while True:
            try:
                for code in await self.store.claim_due(time.time(), 200):
                    self._spawn(self._tick(code))
            except Exception:
                log.exception("clock")
                await asyncio.sleep(1)
            await asyncio.sleep(self.tick_seconds)

    async def _tick(self, code: str) -> None:
        with contextlib.suppress(NotFound):
            try:
                await self.apply(code, lambda g, ctx: g.tick(ctx))
            except NotFound:
                raise
            except Exception:
                log.exception("tick %s", code)
