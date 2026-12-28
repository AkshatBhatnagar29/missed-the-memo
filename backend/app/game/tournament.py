"""An office-wide event: seats everyone at tables, collects results, repeats until one final table.

The tournament never runs a table itself. It emits `create_room` effects and each
table reports back with `table_update`, so tables can live on different servers.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from .core import AVATARS, OUTBOX_RETRY_SECONDS, Aggregate, Ctx, GameError, Person, check_name_free, clean_name, make_bots
from .room import MIN_PLAYERS, MIXED, Player, Room, Settings
from .words import PACKS

MAX_ENTRANTS = 300
FINAL_SIZE = 8
TABLE_SIZE = 6
BREAK_SECONDS = 90


class Entrant(Person):
    out: bool = False
    table: str | None = None


class Table(BaseModel):
    code: str
    label: str
    player_ids: list[str]
    seq: int = -1
    round_no: int = 0
    done: bool = False
    standings: list[dict[str, Any]] = Field(default_factory=list)
    advancing: list[str] = Field(default_factory=list)


def table_count(n: int) -> int:
    """How many tables for n people. Every table ends up with 4 to 8 seats."""
    return 1 if n <= FINAL_SIZE else max(2, round(n / TABLE_SIZE))


def seats_to_advance(tables: int) -> int:
    """Top two go through while they still fit one final table; in bigger fields, winners only."""
    return 2 if tables * 2 <= FINAL_SIZE else 1


class Tournament(Aggregate):
    kind: Literal["tournament"] = "tournament"
    title: str
    organiser_id: str
    organiser_conn: str | None = None
    players: dict[str, Entrant] = Field(default_factory=dict)
    rounds: int = 3
    pack: str = MIXED
    phase: Literal["lobby", "stage", "break", "finished"] = "lobby"
    deadline: float | None = None
    stage: int = 0
    entered: int = 0
    tables: list[Table] = Field(default_factory=list)
    time_scale: float = 1.0

    @property
    def is_final(self) -> bool:
        return self.stage > 0 and len(self.tables) == 1

    def next_wake(self, now: float) -> float | None:
        times = [self.deadline, now + OUTBOX_RETRY_SECONDS if self.outbox else None]
        return min((t for t in times if t is not None), default=None)

    # ------------------------------------------------------------- membership

    def join(self, player_id: str, name: str, avatar: int, ctx: Ctx) -> None:
        if self.phase != "lobby":
            raise GameError("This tournament has already started. You can still watch the big screen.")
        name = clean_name(name)
        if len(self.players) >= MAX_ENTRANTS:
            raise GameError("This tournament is full.")
        check_name_free(name, list(self.players.values()))
        self.players[player_id] = Entrant(id=player_id, name=name, avatar=avatar % AVATARS)

    def connect(self, player_id: str, conn: str, ctx: Ctx) -> None:
        if player_id == self.organiser_id:
            self.organiser_conn = conn
        elif player_id in self.players:
            self.players[player_id].conn = conn

    def disconnect(self, player_id: str, conn: str, ctx: Ctx) -> None:
        if player_id == self.organiser_id and self.organiser_conn == conn:
            self.organiser_conn = None
        elif player_id in self.players and self.players[player_id].conn == conn:
            self.players[player_id].conn = None

    # --------------------------------------------------------------- commands

    def command(self, player_id: str, cmd: dict[str, Any], ctx: Ctx) -> None:
        if cmd["type"] == "leave" and player_id in self.players and self.phase == "lobby":
            del self.players[player_id]
            return
        if player_id != self.organiser_id:
            raise GameError("Only the organiser can do that.")
        match cmd["type"]:
            case "settings":
                self._need("lobby")
                if cmd["pack"] not in (*PACKS, MIXED):
                    raise GameError("Tournaments use the built-in word packs.")
                self.rounds, self.pack = cmd["rounds"], cmd["pack"]
            case "add_bot":
                self._need("lobby")
                room_left = MAX_ENTRANTS - len(self.players)
                for bot in make_bots(min(cmd.get("count", 1), room_left), list(self.players.values()), ctx):
                    self.players[bot.id] = Entrant(**bot.model_dump())
            case "kick":
                self._need("lobby")
                self.players.pop(cmd["target"], None)
            case "start":
                self._need("lobby")
                present = [p for p in self.players.values() if p.present]
                if len(present) < MIN_PLAYERS:
                    raise GameError(f"You need at least {MIN_PLAYERS} players to start.")
                self.players = {p.id: p for p in present}
                self.entered = len(present)
                ctx.rng.shuffle(present)
                present.sort(key=lambda p: p.bot)  # Spread practice bots evenly over the tables.
                self._open_stage([p.id for p in present], ctx)
            case "next":
                self._need("break")
                self._next_stage(ctx)
            case _:
                raise GameError("That is not something you can do here.")

    def _need(self, phase: str) -> None:
        if self.phase != phase:
            raise GameError("Too late, the tournament has moved on.")

    def tick(self, ctx: Ctx) -> None:
        if self.phase == "break" and self.deadline is not None and ctx.now >= self.deadline:
            self._next_stage(ctx)

    # ----------------------------------------------------------------- stages

    def _next_stage(self, ctx: Ctx) -> None:
        # Table mates are adjacent here, and dealing puts neighbours at different tables.
        self._open_stage([i for t in self.tables for i in t.advancing], ctx)

    def _open_stage(self, ids: list[str], ctx: Ctx) -> None:
        self.stage += 1
        self.phase = "stage"
        self.deadline = None
        count = table_count(len(ids))
        self.tables = []
        for n in range(count):
            seats = ids[n::count]
            ctx.rng.shuffle(seats)  # Seating order is the last tie-break, so it must be random.
            code = f"{self.code}-{self.stage}-{n + 1}"
            label = "Final table" if count == 1 else f"Table {n + 1}"
            self.tables.append(Table(code=code, label=label, player_ids=seats))
            people = {i: self.players[i] for i in seats}
            room = Room(
                code=code, created_at=ctx.now, tournament=self.code, label=label, phase="gathering",
                deadline=ctx.now + 15 * self.time_scale, time_scale=self.time_scale,
                players={
                    i: Player(id=i, name=p.name, avatar=p.avatar, bot=p.bot) for i, p in people.items()
                },
                settings=Settings(rounds=self.rounds, pack=self.pack, tie_break=count == 1),
            )
            for i in seats:
                self.players[i].table = code
            self.emit("create_room", code, room.model_dump(mode="json"))

    def table_update(self, cmd: dict[str, Any], ctx: Ctx) -> None:
        """Report from a table. May arrive twice or out of order; `seq` makes that harmless."""
        table = next((t for t in self.tables if t.code == cmd["table"]), None)
        if not table or cmd["seq"] <= table.seq or self.phase != "stage":
            return
        table.seq, table.round_no, table.done = cmd["seq"], cmd["round_no"], cmd["done"]
        table.standings = cmd["standings"]
        if all(t.done for t in self.tables):
            self._close_stage(ctx)

    def _close_stage(self, ctx: Ctx) -> None:
        if self.is_final:
            self.phase = "finished"
            return
        places = seats_to_advance(len(self.tables))
        for table in self.tables:
            ranked = [row["id"] for row in table.standings]
            # A practice bot can never knock a person out.
            ranked.sort(key=lambda i: self.players[i].bot)
            table.advancing = ranked[:places]
            for i in ranked[places:]:
                self.players[i].out = True
        self.phase = "break"
        self.deadline = ctx.now + BREAK_SECONDS * self.time_scale

    # ------------------------------------------------------------------- view

    def view(self, viewer: str | None, now: float) -> dict[str, Any]:
        me = self.players.get(viewer) if viewer else None
        organiser = viewer is not None and viewer == self.organiser_id
        big_screen = me is None
        out: dict[str, Any] = {
            "kind": "tournament", "code": self.code, "title": self.title, "phase": self.phase,
            "stage": self.stage, "is_final": self.is_final, "rounds": self.rounds, "pack": self.pack,
            "packs": [MIXED, *PACKS] if organiser else [],
            "you": viewer if me or organiser else None, "organiser": organiser,
            "ends_in": max(0, round((self.deadline - now) * 1000)) if self.deadline else None,
            "joined": len(self.players), "present": sum(p.present for p in self.players.values()),
            "entered": self.entered,
            "advance": seats_to_advance(len(self.tables)) if self.tables else None,
            "me": None if not me else {"name": me.name, "avatar": me.avatar, "out": me.out, "table": me.table},
            "final_table": self.tables[0].code if self.is_final else None,
        }
        # Phones only get their own table, so a 200-person event doesn't send 200 names to 200 phones.
        shown = self.tables if big_screen else [t for t in self.tables if t.code == me.table or self.is_final]
        out["tables"] = [
            {"code": t.code, "label": t.label, "round_no": t.round_no, "done": t.done,
             "advancing": t.advancing,
             "players": [
                 {**self._card(row["id"]), "score": row["score"]}
                 for row in (t.standings or [{"id": i, "score": 0} for i in t.player_ids])
             ]}
            for t in shown
        ]
        if big_screen and self.phase == "lobby":
            out["people"] = [self._card(i) for i in self.players]
        return out

    def _card(self, i: str) -> dict[str, Any]:
        p = self.players[i]
        return {"id": p.id, "name": p.name, "avatar": p.avatar, "bot": p.bot, "present": p.present}
