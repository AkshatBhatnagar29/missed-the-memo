import random

from app.game.core import Ctx
from app.game.room import Room


class Sim:
    """A room with a hand-cranked clock."""

    def __init__(self, humans=5, bots=0, seed=1, **settings):
        self.ctx = Ctx(now=1000.0, rng=random.Random(seed))
        self.room = Room(code="ABCDE", created_at=self.ctx.now)
        self.ids = [f"p{i}" for i in range(humans)]
        for n, i in enumerate(self.ids):
            self.room.join(i, f"Player {n}", n, self.ctx)
            self.room.connect(i, f"c{i}", self.ctx)
        if settings:
            self.do(self.ids[0], "settings", **{"rounds": 3, "pack": "Pantry", "custom_words": [], **settings})
        for _ in range(bots):
            self.do(self.ids[0], "add_bot")

    @property
    def rnd(self):
        return self.room.round

    @property
    def impostor(self):
        return self.rnd.impostor_id

    @property
    def crew(self):
        return [i for i in self.rnd.order if i != self.impostor]

    def do(self, who, type, **kw):
        self.room.command(who, {"type": type, **kw}, self.ctx)

    def wait(self):
        """Jump to the next timer and fire it."""
        self.ctx.now = max(self.ctx.now, self.room.next_wake(self.ctx.now))
        self.room.tick(self.ctx)

    def ready_all(self):
        phase = self.room.phase
        for i in self.rnd.order:
            if self.room.phase == phase:
                self.do(i, "ready", phase=phase)

    def give_clues(self):
        n = 0
        while self.room.phase == "clues":
            self.do(self.rnd.current, "clue", text=f"zzz {n}")
            n += 1

    def to_voting(self):
        self.do(self.room.host_id, "start")
        self.ready_all()
        self.give_clues()
        self.ready_all()
        assert self.room.phase == "voting"

    def all_vote(self, target):
        for i in list(self.rnd.order):
            self.do(i, "vote", target=target if i != target else next(j for j in self.rnd.order if j != target))
