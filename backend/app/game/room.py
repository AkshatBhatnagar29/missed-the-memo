"""One table of players: the rules of Missed the Memo as a timed state machine.

lobby -> briefing -> clues -> discussion -> voting -> [guess] -> reveal -> (next round | finished)

Tournament tables start in `gathering` instead of `lobby`. Every phase after the
lobby has a deadline, so a player who vanishes can never freeze the game.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from .core import (
    AVATARS, OUTBOX_RETRY_SECONDS, Aggregate, Ctx, GameError, Person, check_name_free, clean_name, make_bots, normalise,
)
from .words import GENERIC_CLUES, PACKS, bank

MIN_PLAYERS = 4
MAX_PLAYERS = 12
MIN_TO_CONTINUE = 3
MIN_CUSTOM_WORDS = 8
MAX_TIE_BREAKS = 2
HOST_GRACE = 15.0
ABSENT_TURN = 6.0
BOTS_ONLY = 6.0
GUESS_OPTIONS = 8
CUSTOM_CATEGORY = "Our office"
MIXED = "Mixed"

SECONDS = {
    "gathering": 15, "briefing": 20, "clues": 35, "discussion": 60, "voting": 30, "guess": 25, "reveal": 20,
}

# Points. An escape is worth more than one good vote because it is harder and rarer.
PTS_CORRECT_VOTE = 2
PTS_CREW_WIN = 1
PTS_ESCAPE = 3
PTS_COMEBACK = 2

Phase = Literal[
    "lobby", "gathering", "briefing", "clues", "discussion", "voting", "guess", "reveal", "finished"
]


class Player(Person):
    score: int = 0
    correct_votes: int = 0
    left: bool = False


class Settings(BaseModel):
    rounds: int = Field(default=3, ge=1, le=8)
    pack: str = MIXED
    custom_words: list[str] = Field(default_factory=list)
    tie_break: bool = False  # Extra rounds while first place is level. Used at the final table.


class Clue(BaseModel):
    player_id: str
    text: str | None


class Round(BaseModel):
    word: str
    category: str
    options: list[str]
    impostor_id: str
    order: list[str]
    laps: int
    clues: list[Clue] = Field(default_factory=list)
    ready: list[str] = Field(default_factory=list)
    points: dict[str, str] = Field(default_factory=dict)
    votes: dict[str, str] = Field(default_factory=dict)
    guess: str | None = None
    outcome: Literal["escaped", "comeback", "caught"] | None = None
    deltas: dict[str, int] = Field(default_factory=dict)

    @property
    def current(self) -> str | None:
        n = len(self.clues)
        return self.order[n % len(self.order)] if n < len(self.order) * self.laps else None


class Room(Aggregate):
    kind: Literal["room"] = "room"
    host_id: str | None = None
    host_away_at: float | None = None
    tournament: str | None = None
    label: str | None = None
    players: dict[str, Player] = Field(default_factory=dict)
    settings: Settings = Field(default_factory=Settings)
    phase: Phase = "lobby"
    deadline: float | None = None
    bot_at: float | None = None
    round_no: int = 0
    round: Round | None = None
    used_words: list[str] = Field(default_factory=list)
    been_impostor: list[str] = Field(default_factory=list)
    time_scale: float = 1.0

    # ---------------------------------------------------------------- queries

    def participants(self) -> list[Player]:
        return [self.players[i] for i in self.round.order] if self.round else []

    def standings(self) -> list[Player]:
        """Score, then correct votes, then presence. Remaining ties keep seating order, which is random."""
        return sorted(self.players.values(), key=lambda p: (-p.score, -p.correct_votes, not p.present))

    def next_wake(self, now: float) -> float | None:
        times = [self.deadline, self.bot_at]
        if self.host_away_at is not None:
            times.append(self.host_away_at + HOST_GRACE)
        if self.outbox:
            times.append(now + OUTBOX_RETRY_SECONDS)
        return min((t for t in times if t is not None), default=None)

    # ------------------------------------------------------------- membership

    def join(self, player_id: str, name: str, avatar: int, ctx: Ctx) -> None:
        if self.tournament:
            raise GameError("This table belongs to a tournament. Join with the tournament code.")
        name = clean_name(name)
        here = [p for p in self.players.values() if not p.left]
        if len(here) >= MAX_PLAYERS:
            raise GameError(f"This room is full ({MAX_PLAYERS} players).")
        check_name_free(name, here)
        self.players[player_id] = Player(id=player_id, name=name, avatar=avatar % AVATARS)
        if self.host_id is None:
            self.host_id = player_id

    def connect(self, player_id: str, conn: str, ctx: Ctx) -> None:
        player = self.players.get(player_id)
        if not player or player.left:
            return
        player.conn = conn
        if player_id == self.host_id:
            self.host_away_at = None
        if self.phase == "gathering":
            self._maybe_advance(ctx)

    def disconnect(self, player_id: str, conn: str, ctx: Ctx) -> None:
        player = self.players.get(player_id)
        if not player or player.conn != conn:
            return
        player.conn = None
        self._on_absent(player_id, ctx)

    def _on_absent(self, player_id: str, ctx: Ctx) -> None:
        if player_id == self.host_id:
            self.host_away_at = ctx.now
        if self.phase == "clues" and self.round and self.round.current == player_id and self.deadline:
            self.deadline = min(self.deadline, ctx.now + ABSENT_TURN * self.time_scale)
        self._maybe_advance(ctx)

    # --------------------------------------------------------------- commands

    def command(self, player_id: str, cmd: dict[str, Any], ctx: Ctx) -> None:
        player = self.players.get(player_id)
        if not player or player.left:
            raise GameError("You are watching this table, not playing at it.")
        getattr(self, f"_cmd_{cmd['type']}", self._unknown)(player, cmd, ctx)

    def _unknown(self, player: Player, cmd: dict[str, Any], ctx: Ctx) -> None:
        raise GameError("That is not something you can do here.")

    def _need(self, *phases: Phase) -> None:
        if self.phase not in phases:
            raise GameError("Too late, the game has moved on.")

    def _need_host(self, player: Player) -> None:
        if player.id != self.host_id:
            raise GameError("Only the host can do that.")

    def _need_seat(self, player: Player) -> Round:
        if not self.round or player.id not in self.round.order:
            raise GameError("You join from the next round.")
        return self.round

    def _cmd_settings(self, player: Player, cmd: dict[str, Any], ctx: Ctx) -> None:
        self._need("lobby")
        self._need_host(player)
        words: list[str] = []
        for raw in cmd.get("custom_words") or []:
            word = " ".join(raw.split())[:28]
            if word and normalise(word) and normalise(word) not in {normalise(w) for w in words}:
                words.append(word)
        pack = cmd["pack"]
        if pack not in (*PACKS, MIXED, CUSTOM_CATEGORY):
            raise GameError("Unknown word pack.")
        self.settings = Settings(rounds=cmd["rounds"], pack=pack, custom_words=words[:60])

    def _cmd_add_bot(self, player: Player, cmd: dict[str, Any], ctx: Ctx) -> None:
        self._need("lobby")
        self._need_host(player)
        if len(self.players) >= MAX_PLAYERS:
            raise GameError("The room is full.")
        bot = make_bots(1, list(self.players.values()), ctx)[0]
        self.players[bot.id] = Player(**bot.model_dump())

    def _cmd_kick(self, player: Player, cmd: dict[str, Any], ctx: Ctx) -> None:
        self._need("lobby")
        self._need_host(player)
        if cmd["target"] != player.id:
            self.players.pop(cmd["target"], None)

    def _cmd_leave(self, player: Player, cmd: dict[str, Any], ctx: Ctx) -> None:
        if self.tournament:
            raise GameError("Just close the page to leave a tournament table.")
        player.conn = None
        player.left = True
        self._on_absent(player.id, ctx)
        if player.id == self.host_id:
            self._pass_host()
        if self.phase == "lobby":
            del self.players[player.id]

    def _cmd_start(self, player: Player, cmd: dict[str, Any], ctx: Ctx) -> None:
        self._need("lobby")
        self._need_host(player)
        here = sum(p.present for p in self.players.values())
        if here < MIN_PLAYERS:
            raise GameError(f"You need {MIN_PLAYERS} players. Add practice bots to fill the seats.")
        if self.settings.pack == CUSTOM_CATEGORY and len(self.settings.custom_words) < MIN_CUSTOM_WORDS:
            raise GameError(f"Add at least {MIN_CUSTOM_WORDS} words of your own first.")
        self._start_round(ctx)

    def _cmd_ready(self, player: Player, cmd: dict[str, Any], ctx: Ctx) -> None:
        self._need("briefing", "discussion", "reveal")
        rnd = self._need_seat(player)
        # The phase the player was looking at travels with the tap, so a late one can't skip the next phase.
        if cmd["phase"] != self.phase:
            raise GameError("Too late, the game has moved on.")
        if player.id not in rnd.ready:
            rnd.ready.append(player.id)
        self._maybe_advance(ctx)

    def _cmd_clue(self, player: Player, cmd: dict[str, Any], ctx: Ctx) -> None:
        self._need("clues")
        rnd = self._need_seat(player)
        if rnd.current != player.id:
            raise GameError("It isn't your turn yet.")
        text = " ".join(cmd["text"].split())
        if not normalise(text):
            raise GameError("Write a clue first.")
        if len(text) > 32 or len(text.split()) > 4:
            raise GameError("Keep it to four words.")
        if normalise(text) in {normalise(c.text) for c in rnd.clues if c.text}:
            raise GameError("That clue has been used. Try another.")
        # Only the crew is told off for using the word. Telling the impostor would reveal it.
        if player.id != rnd.impostor_id and _gives_away(text, rnd.word):
            raise GameError("That gives away the word. Be subtler.")
        self._add_clue(text, ctx)

    def _cmd_point(self, player: Player, cmd: dict[str, Any], ctx: Ctx) -> None:
        self._need("discussion")
        rnd = self._need_seat(player)
        self._check_target(player, cmd["target"], rnd)
        rnd.points[player.id] = cmd["target"]

    def _cmd_vote(self, player: Player, cmd: dict[str, Any], ctx: Ctx) -> None:
        self._need("voting")
        rnd = self._need_seat(player)
        self._check_target(player, cmd["target"], rnd)
        rnd.votes[player.id] = cmd["target"]
        self._maybe_advance(ctx)

    @staticmethod
    def _check_target(player: Player, target: str, rnd: Round) -> None:
        if target == player.id:
            raise GameError("You can't pick yourself.")
        if target not in rnd.order:
            raise GameError("That person isn't in this round.")

    def _cmd_guess(self, player: Player, cmd: dict[str, Any], ctx: Ctx) -> None:
        self._need("guess")
        rnd = self._need_seat(player)
        if player.id != rnd.impostor_id:
            raise GameError("Only the impostor guesses.")
        if cmd["word"] not in rnd.options:
            raise GameError("Pick one of the words shown.")
        rnd.guess = cmd["word"]
        self._score_round(ctx)

    def _cmd_again(self, player: Player, cmd: dict[str, Any], ctx: Ctx) -> None:
        self._need("finished")
        self._need_host(player)
        if self.tournament:
            raise GameError("The organiser runs the next stage.")
        self.players = {i: p for i, p in self.players.items() if not p.left}
        for p in self.players.values():
            p.score = p.correct_votes = 0
        self.round = None
        self.round_no = 0
        self._enter("lobby", ctx)

    # ------------------------------------------------------------------ clock

    def tick(self, ctx: Ctx) -> None:
        if self.host_away_at is not None and ctx.now >= self.host_away_at + HOST_GRACE:
            self._pass_host()
        if self.bot_at is not None and ctx.now >= self.bot_at:
            self._bot_act(ctx)
        if self.deadline is not None and ctx.now >= self.deadline:
            self._time_up(ctx)

    def _pass_host(self) -> None:
        self.host_away_at = None
        heir = next((p for p in self.players.values() if p.conn and p.id != self.host_id), None)
        if heir:
            self.host_id = heir.id

    def _time_up(self, ctx: Ctx) -> None:
        match self.phase:
            case "gathering":
                self._start_round(ctx)
            case "briefing":
                self._enter("clues", ctx)
            case "clues":
                self._add_clue(None, ctx)
            case "discussion":
                self._enter("voting", ctx)
            case "voting":
                self._count_votes(ctx)
            case "guess":
                self._score_round(ctx)
            case "reveal":
                self._after_reveal(ctx)

    def _maybe_advance(self, ctx: Ctx) -> None:
        """End a phase early once nobody present still has something to do."""
        if self.phase == "gathering":
            if all(p.present for p in self.players.values()):
                self._start_round(ctx)
            return
        if self.phase not in ("briefing", "discussion", "voting", "reveal") or not self.round:
            return
        rnd = self.round
        people = self.participants()
        humans = [p for p in people if not p.bot]
        if humans and not any(p.present for p in humans):
            return  # Everyone dropped at once (a wifi blip): let the timer run instead of racing ahead.
        if self.phase == "voting":
            if all(p.id in rnd.votes for p in people if p.present):
                self._count_votes(ctx)
        elif humans and all(p.id in rnd.ready for p in humans if p.present):
            self._time_up(ctx)

    # ------------------------------------------------------------ transitions

    def _enter(self, phase: Phase, ctx: Ctx) -> None:
        self.phase = phase
        self.bot_at = None
        seconds = SECONDS.get(phase)
        self.deadline = ctx.now + seconds * self.time_scale if seconds else None
        if not self.round:
            return
        self.round.ready = []
        if phase == "clues":
            current = self.players[self.round.current]
            if not current.present:
                self.deadline = ctx.now + ABSENT_TURN * self.time_scale
        self._schedule_bot(ctx)
        if phase in ("briefing", "discussion", "reveal") and all(p.bot for p in self.participants()):
            self.deadline = ctx.now + BOTS_ONLY * self.time_scale  # Nobody here needs reading time.

    def _start_round(self, ctx: Ctx) -> None:
        active = [p for p in self.players.values() if p.present and not p.left]
        if len(active) < MIN_TO_CONTINUE:
            self._finish(ctx)
            return
        rng = ctx.rng
        word, category, options = self._pick_word(ctx)
        fresh = [p.id for p in active if p.id not in self.been_impostor]
        if not fresh:  # Everyone has had a go, so start a new cycle.
            self.been_impostor = []
            fresh = [p.id for p in active]
        impostor = rng.choice(fresh)
        self.been_impostor.append(impostor)
        order = [p.id for p in active]
        rng.shuffle(order)
        if order[0] == impostor:
            # Opening blind is brutal. One reshuffle makes it rare without making it impossible,
            # because "the first player is always innocent" would be a free tell.
            rng.shuffle(order)
        self.round_no += 1
        self.round = Round(
            word=word, category=category, options=options, impostor_id=impostor, order=order,
            laps=2 if len(order) < 6 else 1,
        )
        self._report()
        self._enter("briefing", ctx)

    def _pick_word(self, ctx: Ctx) -> tuple[str, str, list[str]]:
        pack = self.settings.pack
        if pack == CUSTOM_CATEGORY:
            words = self.settings.custom_words
        else:
            if pack == MIXED:
                pack = ctx.rng.choice(list(PACKS))
            words = list(PACKS[pack])
        unused = [w for w in words if w not in self.used_words]
        if not unused:
            self.used_words = [w for w in self.used_words if w not in words]
            unused = words
        word = ctx.rng.choice(unused)
        self.used_words.append(word)
        options = ctx.rng.sample([w for w in words if w != word], GUESS_OPTIONS - 1) + [word]
        ctx.rng.shuffle(options)
        return word, pack, options

    def _add_clue(self, text: str | None, ctx: Ctx) -> None:
        rnd = self.round
        rnd.clues.append(Clue(player_id=rnd.current, text=text))
        self._enter("clues" if rnd.current else "discussion", ctx)

    def _count_votes(self, ctx: Ctx) -> None:
        rnd = self.round
        tally: dict[str, int] = {}
        for target in rnd.votes.values():
            tally[target] = tally.get(target, 0) + 1
        most = max(tally.values(), default=0)
        accused = [i for i, n in tally.items() if n == most]
        if accused == [rnd.impostor_id]:
            self._enter("guess", ctx)
        else:  # Wrong person, a tie, or no votes at all.
            self._score_round(ctx)

    def _score_round(self, ctx: Ctx) -> None:
        rnd = self.round
        caught = self.phase == "guess"
        rnd.outcome = "escaped" if not caught else "comeback" if rnd.guess == rnd.word else "caught"
        deltas = dict.fromkeys(rnd.order, 0)
        for voter, target in rnd.votes.items():
            if target == rnd.impostor_id:
                deltas[voter] += PTS_CORRECT_VOTE
                self.players[voter].correct_votes += 1
        if rnd.outcome == "escaped":
            deltas[rnd.impostor_id] += PTS_ESCAPE
        elif rnd.outcome == "comeback":
            deltas[rnd.impostor_id] += PTS_COMEBACK
        else:
            for i in rnd.order:
                if i != rnd.impostor_id:
                    deltas[i] += PTS_CREW_WIN
        for i, d in deltas.items():
            self.players[i].score += d
        rnd.deltas = deltas
        self._enter("reveal", ctx)

    def _after_reveal(self, ctx: Ctx) -> None:
        extra = self.settings.tie_break and self.round_no < self.settings.rounds + MAX_TIE_BREAKS and self._level_at_top()
        if self.round_no >= self.settings.rounds and not extra:
            self._finish(ctx)
        else:
            self._start_round(ctx)

    def _level_at_top(self) -> bool:
        first, second = self.standings()[:2]
        return (first.score, first.correct_votes) == (second.score, second.correct_votes)

    def _finish(self, ctx: Ctx) -> None:
        self._enter("finished", ctx)
        self._report()

    def _report(self) -> None:
        if self.tournament:
            self.emit("command", self.tournament, {
                "type": "table_update", "table": self.code, "seq": self.effect_seq,
                "round_no": self.round_no, "done": self.phase == "finished",
                "standings": [{"id": p.id, "score": p.score} for p in self.standings()],
            })

    # ------------------------------------------------------------------- bots

    def _schedule_bot(self, ctx: Ctx) -> None:
        rnd = self.round
        lo, hi = 2.5, 5.0
        match self.phase:
            case "clues":
                waiting = self.players[rnd.current].bot
            case "discussion":
                lo, hi = 2.0, 6.0
                waiting = any(p.bot and p.id not in rnd.points for p in self.participants())
            case "voting":
                lo, hi = 0.8, 2.5
                waiting = any(p.bot and p.id not in rnd.votes for p in self.participants())
            case "guess":
                lo, hi = 4.0, 7.0
                waiting = self.players[rnd.impostor_id].bot
            case _:
                waiting = False
        self.bot_at = ctx.now + ctx.rng.uniform(lo, hi) * self.time_scale if waiting else None

    def _bot_act(self, ctx: Ctx) -> None:
        """Practice bots see only what a human in their seat would see."""
        rnd = self.round
        self.bot_at = None
        match self.phase:
            case "clues":
                self._add_clue(self._bot_clue(rnd.current, ctx), ctx)
                return
            case "discussion":
                bot = next(p.id for p in self.participants() if p.bot and p.id not in rnd.points)
                rnd.points[bot] = self._bot_suspect(bot, ctx)
            case "voting":
                bot = next(p.id for p in self.participants() if p.bot and p.id not in rnd.votes)
                rnd.votes[bot] = self._bot_suspect(bot, ctx)
                self._maybe_advance(ctx)
                if self.phase != "voting":
                    return
            case "guess":
                rnd.guess = self._bot_guess(ctx)
                self._score_round(ctx)
                return
        self._schedule_bot(ctx)

    def _bot_clue(self, bot: str, ctx: Ctx) -> str:
        rnd = self.round
        used = {normalise(c.text) for c in rnd.clues if c.text}
        if bot == rnd.impostor_id:  # Bluff with a clue for some other word in the category.
            source = bank(ctx.rng.choice(rnd.options))
        else:
            source = bank(rnd.word)
        choices = [c for c in source if normalise(c) not in used] or [
            c for c in GENERIC_CLUES if normalise(c) not in used
        ]
        return ctx.rng.choice(choices)

    def _bot_suspect(self, bot: str, ctx: Ctx) -> str:
        rnd = self.round
        others = [i for i in rnd.order if i != bot]
        if bot == rnd.impostor_id:
            return ctx.rng.choice(others)
        fits = {normalise(c) for c in bank(rnd.word)}
        # Crew bots know the word, so clues they don't recognise look a little more suspicious.
        weights = [
            1 + 1.5 * sum(c.player_id == i and normalise(c.text or "") not in fits for c in rnd.clues) for i in others
        ]
        return ctx.rng.choices(others, weights)[0]

    def _bot_guess(self, ctx: Ctx) -> str:
        rnd = self.round
        heard = {normalise(c.text) for c in rnd.clues if c.text}
        best = max(rnd.options, key=lambda w: len(heard & {normalise(c) for c in bank(w)}))
        return best if ctx.rng.random() < 0.4 else ctx.rng.choice(rnd.options)

    # ------------------------------------------------------------------- view

    def view(self, viewer: str | None, now: float) -> dict[str, Any]:
        """What one person may see. This is the only place secrets are filtered."""
        me = self.players.get(viewer) if viewer else None
        if me and me.left:
            me = None
        is_host = me is not None and me.id == self.host_id
        playing = set(self.round.order) if self.round else set()
        out: dict[str, Any] = {
            "kind": "room", "code": self.code, "phase": self.phase, "you": me.id if me else None,
            "host_id": self.host_id, "tournament": self.tournament, "label": self.label,
            "ends_in": max(0, round((self.deadline - now) * 1000)) if self.deadline else None,
            "round_no": self.round_no,
            "settings": {
                "rounds": self.settings.rounds, "pack": self.settings.pack,
                "packs": [MIXED, *PACKS, CUSTOM_CATEGORY] if is_host else [],
                "custom_count": len(self.settings.custom_words),
                "custom_words": self.settings.custom_words if is_host else [],
            },
            "players": [
                {"id": p.id, "name": p.name, "avatar": p.avatar, "bot": p.bot, "present": p.present,
                 "score": p.score, "playing": p.id in playing}
                for p in self.players.values() if not p.left or p.id in playing
            ],
            "standings": [p.id for p in self.standings() if not p.left],
            "round": None,
        }
        rnd = self.round
        if rnd and self.phase != "lobby":
            seated = me is not None and me.id in rnd.order
            is_impostor = seated and me.id == rnd.impostor_id
            over = self.phase in ("reveal", "finished")
            out["round"] = {
                "category": rnd.category, "order": rnd.order, "laps": rnd.laps,
                "current": rnd.current if self.phase == "clues" else None,
                "clues": [c.model_dump() for c in rnd.clues],
                "ready": rnd.ready, "points": rnd.points, "voted": list(rnd.votes),
                "my_vote": rnd.votes.get(me.id) if me else None,
                "role": None if not seated else "impostor" if is_impostor else "crew",
                "word": rnd.word if over or (seated and not is_impostor) else None,
                "impostor_id": rnd.impostor_id if over or self.phase == "guess" else None,
                "votes": rnd.votes if over or self.phase == "guess" else None,
                "options": rnd.options if is_impostor and self.phase == "guess" else None,
                "guess": rnd.guess if over else None,
                "outcome": rnd.outcome, "deltas": rnd.deltas,
            }
        return out


def _gives_away(clue: str, word: str) -> bool:
    whole = normalise(word)
    clue_tokens = {normalise(t) for t in clue.split()}
    # Short words must match a whole token, or "three" would be rejected for "HR".
    if whole in clue_tokens or (len(whole) >= 4 and whole in normalise(clue)):
        return True
    return any(
        len(token) >= 4 and any(t.startswith(token) or (len(t) >= 4 and token.startswith(t)) for t in clue_tokens)
        for token in (normalise(t) for t in word.replace("-", " ").split())
    )
