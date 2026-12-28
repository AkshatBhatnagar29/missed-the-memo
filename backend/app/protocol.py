"""Everything a client may send. Anything else is rejected before it reaches the rules."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, TypeAdapter

Id = Annotated[str, Field(max_length=40)]
Word = Annotated[str, Field(max_length=60)]


class CreateRoom(BaseModel):
    name: str = Field(max_length=60)
    avatar: int = Field(default=0, ge=0, le=99)


class CreateTournament(BaseModel):
    title: str = Field(min_length=1, max_length=40)


class Join(CreateRoom):
    pass


class Hello(BaseModel):
    type: Literal["hello"]
    token: str | None = Field(default=None, max_length=200)


class Simple(BaseModel):
    type: Literal["start", "next", "again", "leave"]


class Ready(BaseModel):
    type: Literal["ready"]
    phase: str = Field(max_length=20)


class SetSettings(BaseModel):
    type: Literal["settings"]
    rounds: int = Field(ge=1, le=8)
    pack: str = Field(max_length=40)
    custom_words: list[Word] = Field(default_factory=list, max_length=60)


class AddBot(BaseModel):
    type: Literal["add_bot"]
    count: int = Field(default=1, ge=1, le=50)


class Target(BaseModel):
    type: Literal["kick", "point", "vote"]
    target: Id


class SendClue(BaseModel):
    type: Literal["clue"]
    text: str = Field(max_length=80)


class Guess(BaseModel):
    type: Literal["guess"]
    word: Word


Command = Annotated[
    Simple | Ready | SetSettings | AddBot | Target | SendClue | Guess, Field(discriminator="type")
]
parse_command = TypeAdapter(Command)
