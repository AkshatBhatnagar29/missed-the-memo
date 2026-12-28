import random

import pytest

from app.game.core import Ctx, GameError
from app.game.room import Room
from app.game.tournament import Tournament, seats_to_advance, table_count


def test_every_table_has_four_to_eight_seats_and_a_final_is_reached():
    for n in range(4, 301):
        stages, left = 0, n
        while True:
            tables = table_count(left)
            assert left // tables >= 4 and -(-left // tables) <= 8, left
            stages += 1
            if tables == 1:
                break
            left = tables * seats_to_advance(tables)
        assert stages <= 3


def build(humans, bots=0, seed=3):
    ctx = Ctx(now=1000.0, rng=random.Random(seed))
    t = Tournament(code="ABCDE", created_at=0, title="Cup", organiser_id="org")
    for i in range(humans):
        t.join(f"p{i}", f"P{i}", i, ctx)
        t.connect(f"p{i}", "c", ctx)
    if bots:
        t.command("org", {"type": "add_bot", "count": bots}, ctx)
    return t, ctx


def play(t, ctx, duplicate=False):
    """Deliver effects by hand, playing every table on its timers. Returns each stage's tables."""
    stages = []
    while t.phase != "finished":
        if t.phase == "break":
            t.command("org", {"type": "next"}, ctx)
        rooms = {e.target: Room.model_validate(e.payload) for e in t.outbox}
        t.ack({e.id for e in t.outbox})
        stages.append(list(rooms.values()))
        for room in rooms.values():
            for i in room.players:
                room.connect(i, "c", ctx)
            while room.phase != "finished":
                ctx.now = max(ctx.now, room.next_wake(ctx.now))
                room.tick(ctx)
                for e in room.outbox:
                    t.table_update(e.payload, ctx)
                    if duplicate:
                        t.table_update(e.payload, ctx)
                room.outbox.clear()
    return stages


def test_whole_event():
    t, ctx = build(26)
    t.command("org", {"type": "start"}, ctx)
    stages = play(t, ctx, duplicate=True)
    assert [len(s) for s in stages] == [4, 1]
    assert len(stages[1][0].players) == 8
    # Table mates from stage one are not all in one block, and nobody is seated twice.
    seated = [i for room in stages[0] for i in room.players]
    assert sorted(seated) == sorted(t.players)
    assert t.is_final and t.tables[0].done


def test_large_event():
    t, ctx = build(200)
    t.command("org", {"type": "start"}, ctx)
    assert [len(s) for s in play(t, ctx)] == [33, 6, 1]


def test_bots_never_knock_out_a_person():
    t, ctx = build(6, bots=18)
    t.command("org", {"type": "start"}, ctx)
    play(t, ctx)
    assert all(not t.players[f"p{i}"].out for i in range(6))


def test_only_organiser_controls_and_no_late_entry():
    t, ctx = build(8)
    with pytest.raises(GameError):
        t.command("p0", {"type": "start"}, ctx)
    t.command("org", {"type": "start"}, ctx)
    with pytest.raises(GameError, match="already started"):
        t.join("x", "Late", 0, ctx)


def test_phone_view_is_small():
    t, ctx = build(200)
    t.command("org", {"type": "start"}, ctx)
    assert len(t.view("p1", 0)["tables"]) == 1
    assert len(t.view(None, 0)["tables"]) == 33
