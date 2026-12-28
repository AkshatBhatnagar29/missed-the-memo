"""Shared building blocks for the two aggregates (Room and Tournament).

An aggregate is plain data plus pure rules. It never does I/O: the current time
and randomness are passed in through `Ctx`, and anything that must happen to
another aggregate is appended to `outbox`, which the runtime delivers.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field

BOT_NAMES = [
    "Asha", "Bilal", "Chitra", "Dev", "Esha", "Farhan", "Gita", "Harsh", "Ira", "Jai", "Kavya", "Lalit",
    "Meera", "Nikhil", "Ojas", "Pia", "Qadir", "Ritu", "Sahil", "Tara", "Uma", "Varun", "Waris", "Yash", "Zoya",
]
AVATARS = 12
OUTBOX_RETRY_SECONDS = 3.0


class GameError(Exception):
    """A rule was broken. The message is safe to show to the player."""


@dataclass
class Ctx:
    now: float
    rng: random.Random = field(default_factory=random.SystemRandom)


class Effect(BaseModel):
    """Work for another aggregate. Delivered at least once, so targets must be idempotent."""

    id: str
    kind: str  # "create_room" or "command"
    target: str
    payload: dict[str, Any]


class Person(BaseModel):
    id: str
    name: str
    avatar: int = 0
    bot: bool = False
    # Id of the newest live connection. A late disconnect of an older one is ignored.
    conn: str | None = None

    @property
    def present(self) -> bool:
        return self.bot or self.conn is not None


class Aggregate(BaseModel):
    code: str
    created_at: float
    outbox: list[Effect] = Field(default_factory=list)
    effect_seq: int = 0

    def emit(self, kind: str, target: str, payload: dict[str, Any]) -> None:
        self.effect_seq += 1
        self.outbox.append(Effect(id=f"{self.code}:{self.effect_seq}", kind=kind, target=target, payload=payload))

    def ack(self, effect_ids: set[str]) -> None:
        self.outbox = [e for e in self.outbox if e.id not in effect_ids]


def clean_name(raw: str) -> str:
    name = re.sub(r"\s+", " ", "".join(c for c in raw if c.isprintable())).strip()
    if not 1 <= len(name) <= 16:
        raise GameError("Names need 1 to 16 characters.")
    return name


def check_name_free(name: str, people: list[Person]) -> None:
    if any(p.name.casefold() == name.casefold() for p in people):
        raise GameError(f"Someone here is already called {name}. Add an initial?")


def make_bots(count: int, people: list[Person], ctx: Ctx) -> list[Person]:
    taken = {p.name.casefold() for p in people}
    bots: list[Person] = []
    n = 0
    names = ctx.rng.sample(BOT_NAMES, len(BOT_NAMES))
    while len(bots) < count:
        suffix = "" if n < len(names) else f" {n // len(names) + 1}"
        name = f"{names[n % len(names)]}{suffix}"
        n += 1
        if name.casefold() in taken:
            continue
        bots.append(Person(id=f"b{ctx.rng.getrandbits(48):012x}", name=name, avatar=ctx.rng.randrange(AVATARS), bot=True))
    return bots


def normalise(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.casefold())
