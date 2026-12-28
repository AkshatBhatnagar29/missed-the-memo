"""Where game state lives. Two implementations of one small contract:

- `commit` is compare-and-swap on a version number, and in the same atomic step
  schedules the next timer and announces the change to every node.
- `claim_due` hands a due timer to exactly one node, under a short lease, so a
  node that dies mid-tick only delays that timer.
"""

from __future__ import annotations

import asyncio
import contextlib
import heapq
import logging
import time
from collections.abc import Callable
from typing import Protocol

import redis.asyncio as redis
from redis.exceptions import RedisError

log = logging.getLogger("memo.store")

TTL_SECONDS = 6 * 3600
LEASE_SECONDS = 5.0


class Store(Protocol):
    on_change: Callable[[str], None]
    on_resync: Callable[[], None]

    async def start(self) -> None: ...
    async def stop(self) -> None: ...
    async def ping(self) -> None: ...
    async def create(self, code: str, data: str, wake: float | None) -> bool: ...
    async def load(self, code: str) -> tuple[int, str] | None: ...
    async def commit(self, code: str, version: int, data: str, wake: float | None) -> bool: ...
    async def claim_due(self, now: float, limit: int) -> list[str]: ...
    async def watch(self, code: str) -> None: ...
    async def unwatch(self, code: str) -> None: ...


class MemoryStore:
    """Single process, no dependencies. For development and tests."""

    def __init__(self) -> None:
        self.on_change: Callable[[str], None] = lambda code: None
        self.on_resync: Callable[[], None] = lambda: None
        self._data: dict[str, tuple[int, str, float]] = {}
        self._wake: dict[str, float] = {}
        self._heap: list[tuple[float, str]] = []

    async def start(self) -> None: ...
    async def stop(self) -> None: ...
    async def ping(self) -> None: ...
    async def watch(self, code: str) -> None: ...
    async def unwatch(self, code: str) -> None: ...

    def _schedule(self, code: str, wake: float | None) -> None:
        if wake is None:
            self._wake.pop(code, None)
        else:
            self._wake[code] = wake
            heapq.heappush(self._heap, (wake, code))

    async def create(self, code: str, data: str, wake: float | None) -> bool:
        now = time.time()
        for old in [c for c, (_, _, expires) in self._data.items() if expires < now]:
            del self._data[old]
            self._wake.pop(old, None)
        if code in self._data:
            return False
        self._data[code] = (1, data, now + TTL_SECONDS)
        self._schedule(code, wake)
        return True

    async def load(self, code: str) -> tuple[int, str] | None:
        row = self._data.get(code)
        return (row[0], row[1]) if row else None

    async def commit(self, code: str, version: int, data: str, wake: float | None) -> bool:
        row = self._data.get(code)
        if not row or row[0] != version:
            return False
        self._data[code] = (version + 1, data, time.time() + TTL_SECONDS)
        self._schedule(code, wake)
        self.on_change(code)
        return True

    async def claim_due(self, now: float, limit: int) -> list[str]:
        due: list[str] = []
        while self._heap and self._heap[0][0] <= now and len(due) < limit:
            wake, code = heapq.heappop(self._heap)
            if self._wake.get(code) == wake:  # Otherwise it was rescheduled since.
                self._schedule(code, now + LEASE_SECONDS)
                due.append(code)
        return due


CREATE = """
if redis.call('EXISTS', KEYS[1]) == 1 then return 0 end
redis.call('HSET', KEYS[1], 'v', 1, 'd', ARGV[1])
redis.call('EXPIRE', KEYS[1], ARGV[3])
if ARGV[2] ~= '' then redis.call('ZADD', KEYS[2], ARGV[2], ARGV[4]) end
return 1
"""

COMMIT = """
if redis.call('HGET', KEYS[1], 'v') ~= ARGV[1] then return 0 end
redis.call('HSET', KEYS[1], 'v', ARGV[1] + 1, 'd', ARGV[2])
redis.call('EXPIRE', KEYS[1], ARGV[4])
if ARGV[3] ~= '' then redis.call('ZADD', KEYS[2], ARGV[3], ARGV[5])
else redis.call('ZREM', KEYS[2], ARGV[5]) end
redis.call('PUBLISH', 'memo:ch:' .. ARGV[5], ARGV[1] + 1)
return 1
"""

CLAIM = """
local due = redis.call('ZRANGEBYSCORE', KEYS[1], '-inf', ARGV[1], 'LIMIT', 0, ARGV[2])
for _, code in ipairs(due) do redis.call('ZADD', KEYS[1], ARGV[3], code) end
return due
"""

TIMERS = "memo:timers"
CONTROL = "memo:control"


def _key(code: str) -> str:
    return f"memo:game:{code}"


class RedisStore:
    """Shared state, so any node can serve any player and a dead node loses nothing."""

    def __init__(self, url: str) -> None:
        self.on_change: Callable[[str], None] = lambda code: None
        self.on_resync: Callable[[], None] = lambda: None
        self._r = redis.from_url(url, decode_responses=True, health_check_interval=20, max_connections=100)
        self._create = self._r.register_script(CREATE)
        self._commit = self._r.register_script(COMMIT)
        self._claim = self._r.register_script(CLAIM)
        self._pubsub = self._r.pubsub(ignore_subscribe_messages=True)
        self._listener: asyncio.Task | None = None

    async def start(self) -> None:
        await self._r.ping()
        await self._pubsub.subscribe(CONTROL)  # Keeps the connection open while no game is being watched.
        self._listener = asyncio.create_task(self._listen())

    async def stop(self) -> None:
        if self._listener:
            self._listener.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._listener
        await self._pubsub.aclose()
        await self._r.aclose()

    async def ping(self) -> None:
        await self._r.ping()

    async def _listen(self) -> None:
        while True:
            try:
                msg = await self._pubsub.get_message(timeout=5.0)
                if msg and msg["type"] == "message":
                    self.on_change(msg["channel"].removeprefix("memo:ch:"))
            except (RedisError, OSError) as exc:
                log.warning("pub/sub lost: %s", exc)
                await asyncio.sleep(1)
                self.on_resync()  # The client resubscribes by itself, but messages in between are gone.

    async def create(self, code: str, data: str, wake: float | None) -> bool:
        return bool(await self._create([_key(code), TIMERS], [data, "" if wake is None else wake, TTL_SECONDS, code]))

    async def load(self, code: str) -> tuple[int, str] | None:
        version, data = await self._r.hmget(_key(code), "v", "d")
        return (int(version), data) if version else None

    async def commit(self, code: str, version: int, data: str, wake: float | None) -> bool:
        args = [version, data, "" if wake is None else wake, TTL_SECONDS, code]
        return bool(await self._commit([_key(code), TIMERS], args))

    async def claim_due(self, now: float, limit: int) -> list[str]:
        return await self._claim([TIMERS], [now, limit, now + LEASE_SECONDS])

    async def watch(self, code: str) -> None:
        await self._pubsub.subscribe(f"memo:ch:{code}")

    async def unwatch(self, code: str) -> None:
        await self._pubsub.unsubscribe(f"memo:ch:{code}")
