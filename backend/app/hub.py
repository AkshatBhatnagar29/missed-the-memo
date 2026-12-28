"""Live connections on this node and the fan-out of state to them.

Clients get whole snapshots, not deltas. A snapshot is a couple of kilobytes, and it
makes reconnecting, missed messages and slow phones the same trivial case: send the latest.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import secrets
import time

from fastapi import WebSocket

from .runtime import NotFound, Runtime
from .store import Store

log = logging.getLogger("memo.hub")

RESYNC_SECONDS = 15.0
ROOM_GAP = 0.03
TOURNAMENT_GAP = 0.25  # 200 people joining at once becomes 4 pushes a second, not 200.


class Connection:
    def __init__(self, ws: WebSocket, code: str, player_id: str | None) -> None:
        self.id = secrets.token_hex(6)
        self.ws = ws
        self.code = code
        self.player_id = player_id
        self.sent_version = 0
        self._snapshot: str | None = None  # Only the newest matters, so a slow phone never builds a queue.
        self._replies: list[str] = []
        self._wake = asyncio.Event()

    def offer(self, version: int, text: str) -> None:
        if version > self.sent_version:
            self.sent_version = version
            self._snapshot = text
            self._wake.set()

    def reply(self, message: dict) -> None:
        if len(self._replies) < 20:
            self._replies.append(json.dumps(message))
            self._wake.set()

    async def pump(self) -> None:
        while True:
            await self._wake.wait()
            self._wake.clear()
            snapshot, self._snapshot = self._snapshot, None
            replies, self._replies = self._replies, []
            for text in replies:
                await self.ws.send_text(text)
            if snapshot:
                await self.ws.send_text(snapshot)


class Hub:
    def __init__(self, store: Store, runtime: Runtime) -> None:
        self.store = store
        self.runtime = runtime
        self.conns: dict[str, set[Connection]] = {}
        self._pending: dict[str, asyncio.Task] = {}
        self._again: set[str] = set()
        self._resync: asyncio.Task | None = None
        store.on_change = self.mark
        store.on_resync = self.mark_all

    async def start(self) -> None:
        self._resync = asyncio.create_task(self._resync_loop())

    async def stop(self) -> None:
        if self._resync:
            self._resync.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._resync

    async def add(self, conn: Connection) -> None:
        group = self.conns.setdefault(conn.code, set())
        group.add(conn)
        if len(group) == 1:
            await self.store.watch(conn.code)
        self.mark(conn.code)

    async def remove(self, conn: Connection) -> None:
        group = self.conns.get(conn.code)
        if not group:
            return
        group.discard(conn)
        if not group:
            del self.conns[conn.code]
            await self.store.unwatch(conn.code)
            if conn.code in self.conns:  # Someone arrived while we were unsubscribing.
                await self.store.watch(conn.code)

    def mark(self, code: str) -> None:
        if code not in self.conns:
            return
        if code in self._pending:
            self._again.add(code)
        else:
            self._pending[code] = asyncio.create_task(self._flush(code))

    def mark_all(self) -> None:
        for code in list(self.conns):
            self.mark(code)

    async def _resync_loop(self) -> None:
        """Pub/sub is fire-and-forget. This heals any message that went missing."""
        while True:
            await asyncio.sleep(RESYNC_SECONDS)
            self.mark_all()

    async def _flush(self, code: str) -> None:
        gap = ROOM_GAP
        try:
            version, game = await self.runtime.load(code)
            if game.kind == "tournament":
                gap = TOURNAMENT_GAP
            now = time.time()
            shared: str | None = None
            for conn in list(self.conns.get(code, ())):
                if conn.sent_version >= version:
                    continue
                if conn.player_id is None and shared:
                    text = shared
                else:
                    text = json.dumps({"type": "state", "v": version, "state": game.view(conn.player_id, now)})
                    if conn.player_id is None:
                        shared = text
                conn.offer(version, text)
        except NotFound:
            for conn in list(self.conns.get(code, ())):
                conn.reply({"type": "gone"})
        except Exception:
            log.exception("flush %s", code)
        await asyncio.sleep(gap)
        del self._pending[code]
        if code in self._again:
            self._again.discard(code)
            self.mark(code)
