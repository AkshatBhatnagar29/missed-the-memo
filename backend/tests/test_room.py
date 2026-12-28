import json

import pytest

from app.game.core import GameError
from app.game.room import MAX_PLAYERS, Room

from .helpers import Sim


def test_needs_four_players_and_the_host():
    s = Sim(humans=3)
    with pytest.raises(GameError, match="4 players"):
        s.do("p0", "start")
    s.do("p0", "add_bot")
    with pytest.raises(GameError, match="host"):
        s.do("p1", "start")
    s.do("p0", "start")
    assert s.room.phase == "briefing"


def test_names_and_capacity():
    s = Sim(humans=MAX_PLAYERS)
    with pytest.raises(GameError, match="full"):
        s.room.join("x", "Late", 0, s.ctx)
    s = Sim(humans=2)
    with pytest.raises(GameError, match="already"):
        s.room.join("x", "player 1", 0, s.ctx)
    with pytest.raises(GameError, match="1 to 16"):
        s.room.join("x", " \n ", 0, s.ctx)


def test_caught_impostor_scores():
    s = Sim()
    s.to_voting()
    imp, crew = s.impostor, s.crew
    s.all_vote(imp)
    assert s.room.phase == "guess"
    with pytest.raises(GameError, match="Only the impostor"):
        s.do(crew[0], "guess", word=s.rnd.word)
    s.do(imp, "guess", word=next(w for w in s.rnd.options if w != s.rnd.word))
    assert s.rnd.outcome == "caught"
    assert all(s.room.players[i].score == 3 for i in crew)
    assert s.room.players[imp].score == 0


def test_comeback_and_escape_scores():
    s = Sim()
    s.to_voting()
    imp, crew = s.impostor, s.crew
    s.all_vote(imp)
    s.do(imp, "guess", word=s.rnd.word)
    assert (s.rnd.outcome, s.room.players[imp].score, s.room.players[crew[0]].score) == ("comeback", 2, 2)

    s = Sim()
    s.to_voting()
    imp = s.impostor
    s.all_vote(s.crew[0])
    assert (s.room.phase, s.rnd.outcome) == ("reveal", "escaped")
    assert s.room.players[imp].score == 3


def test_tied_vote_is_an_escape():
    s = Sim(humans=4)
    s.to_voting()
    imp, (a, b, c) = s.impostor, s.crew
    s.do(a, "vote", target=imp)
    s.do(b, "vote", target=imp)
    s.do(c, "vote", target=a)
    s.do(imp, "vote", target=a)
    assert s.rnd.outcome == "escaped"
    assert s.room.players[a].score == 2  # Still rewarded for being right.


def test_clue_rules():
    s = Sim(pack="Pantry")
    s.do("p0", "start")
    s.ready_all()
    first = s.rnd.current
    other = next(i for i in s.rnd.order if i != first)
    with pytest.raises(GameError, match="turn"):
        s.do(other, "clue", text="hello")
    with pytest.raises(GameError, match="four words"):
        s.do(first, "clue", text="one two three four five")
    s.do(first, "clue", text="Hello There")
    with pytest.raises(GameError, match="used"):
        s.do(s.rnd.current, "clue", text="hello there!")
    while s.rnd.current == s.impostor:
        s.do(s.impostor, "clue", text=s.rnd.word)  # No error: an error would tell them the word.
    with pytest.raises(GameError, match="gives away"):
        s.do(s.rnd.current, "clue", text=f"the {s.rnd.word}")


def test_late_tap_cannot_skip_the_next_phase():
    s = Sim()
    s.do("p0", "start")
    s.ready_all()
    s.give_clues()
    with pytest.raises(GameError):
        s.do("p0", "ready", phase="briefing")


@pytest.mark.parametrize("seed", range(25))
def test_secrets_never_leak_and_game_always_finishes(seed):
    """Drive a whole game purely by timers and inspect every view after every step."""
    s = Sim(humans=3, bots=3, seed=seed, rounds=3, pack="Pantry")
    s.do("p0", "start")
    for _ in range(400):
        rnd, phase = s.rnd, s.room.phase
        hidden = phase not in ("reveal", "finished")
        for viewer in [*rnd.order, None, "stranger"]:
            view = s.room.view(viewer, s.ctx.now)
            text = json.dumps(view)
            if hidden and viewer not in s.crew:
                assert view["round"]["word"] is None
                if not (phase == "guess" and viewer == s.impostor):
                    assert json.dumps(rnd.word) not in text or any(c.text == rnd.word for c in rnd.clues)
            if hidden and phase != "guess":
                assert view["round"]["impostor_id"] is None and view["round"]["votes"] is None
            if viewer not in rnd.order:
                assert view["round"]["role"] is None
        if phase == "finished":
            break
        s.wait()
    assert s.room.phase == "finished" and s.room.round_no == 3


def test_dropped_player_does_not_hold_up_voting():
    s = Sim()
    s.to_voting()
    gone = s.crew[0]
    for i in s.rnd.order:
        if i != gone:
            s.do(i, "vote", target=gone)
    assert s.room.phase == "voting"
    s.room.disconnect(gone, f"c{gone}", s.ctx)
    assert s.room.phase == "reveal"


def test_dropping_on_your_turn_shortens_it():
    s = Sim()
    s.do("p0", "start")
    s.ready_all()
    who = s.rnd.current
    s.room.disconnect(who, f"c{who}", s.ctx)
    assert s.room.deadline - s.ctx.now <= 6
    s.wait()
    assert s.rnd.clues[0].text is None and s.rnd.current != who


def test_stale_disconnect_after_reconnect_is_ignored():
    s = Sim()
    s.room.connect("p1", "newer", s.ctx)
    s.room.disconnect("p1", "cp1", s.ctx)
    assert s.room.players["p1"].present


def test_everyone_dropping_does_not_race_ahead():
    s = Sim()
    s.do("p0", "start")
    for i in s.ids:
        s.room.disconnect(i, f"c{i}", s.ctx)
    assert s.room.phase == "briefing"


def test_host_moves_on_after_grace():
    s = Sim()
    s.room.disconnect("p0", "cp0", s.ctx)
    s.ctx.now += 5
    s.room.tick(s.ctx)
    assert s.room.host_id == "p0"
    s.wait()
    assert s.room.host_id == "p1"


def test_everyone_is_impostor_once_before_repeats():
    s = Sim(humans=4, rounds=8)
    seen = []
    s.do("p0", "start")
    while s.room.phase != "finished":
        if s.room.round_no > len(seen):
            seen.append(s.impostor)
        s.wait()
    assert sorted(seen[:4]) == s.ids and sorted(seen[4:]) == s.ids


def test_leaving_mid_game_and_playing_again():
    s = Sim(humans=5, rounds=1)
    s.do("p0", "start")
    s.do("p0", "leave")
    assert s.room.host_id == "p1"
    while s.room.phase != "finished":
        s.wait()
    s.do("p1", "again")
    assert s.room.phase == "lobby" and "p0" not in s.room.players
    assert all(p.score == 0 for p in s.room.players.values())


def test_final_table_plays_on_while_first_place_is_level():
    s = Sim(rounds=1)
    s.room.settings.tie_break = True
    s.do("p0", "start")
    while s.room.phase != "finished":
        s.wait()  # Nobody votes, so only impostors score.
    assert s.room.round_no == 3 or s.room.standings()[0].score > s.room.standings()[1].score

    s = Sim(rounds=1)
    s.room.settings.tie_break = True
    s.to_voting()
    s.all_vote(s.impostor)
    s.do(s.impostor, "guess", word=s.rnd.word)  # Everyone on 2, crew ahead on correct votes but level.
    s.ready_all()
    assert s.room.round_no == 2 and s.room.phase == "briefing"


def test_custom_words():
    s = Sim(rounds=1, pack="Our office", custom_words=["one"])
    with pytest.raises(GameError, match="at least 8"):
        s.do("p0", "start")
    words = [f"Project {c}" for c in "ABCDEFGH"]
    s.do("p0", "settings", rounds=1, pack="Our office", custom_words=[*words, words[0]])
    s.do("p0", "start")
    assert s.rnd.word in words and sorted(s.rnd.options) == words
    assert s.room.view("p1", s.ctx.now)["settings"]["custom_words"] == []


def test_survives_serialisation():
    s = Sim()
    s.to_voting()
    assert Room.model_validate_json(s.room.model_dump_json()) == s.room
