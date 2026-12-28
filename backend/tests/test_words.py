from app.game.core import normalise
from app.game.room import GUESS_OPTIONS, _gives_away
from app.game.words import PACKS


def test_packs_are_playable():
    for words in PACKS.values():
        assert len(words) >= GUESS_OPTIONS
        for word, clues in words.items():
            assert len(clues) >= 6
            for clue in clues:
                assert not _gives_away(clue, word), (word, clue)
                assert len(clue) <= 32 and len(clue.split()) <= 5


def test_gives_away():
    assert _gives_away("stand up!", "Stand-up")
    assert _gives_away("printers", "Printer")
    assert _gives_away("hr people", "HR")
    assert not _gives_away("three days", "HR")
    assert normalise("Stand-up") == "standup"
