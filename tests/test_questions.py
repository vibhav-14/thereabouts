"""Tests for the questions, on a tiny map with two likely places. No key or network needed."""

import pytest

from thereabouts.engine import Answer, Spot
from thereabouts.landmarks import KINDS
from thereabouts.questions import MOST_QUESTIONS, SPOKEN, Questions, Reply, in_english, wording
from thereabouts.steps import Directions, End, Landmark
from thereabouts.streets import StreetMap

WEST, EAST = (12.97, 77.63), (12.97, 77.64)         # about a kilometre apart
TEMPLE, BANK = Landmark("temple"), Landmark("bank")


@pytest.fixture(scope="module")
def questions():
    def place(where, **tags):
        return {"lat": where[0], "lon": where[1], "tags": tags}

    return Questions(StreetMap({
        "centre": list(WEST),
        "nodes": {"1": list(WEST), "2": list(EAST)},
        "roads": [{"name": "Main Road", "nodes": [1, 2]}],
        "places": [place(WEST, religion="hindu"), place(WEST, amenity="bank"), place(EAST, amenity="bank")],
    }))


def answer(west=0.5, east=0.45):
    spots = tuple(sorted((Spot(*WEST, west), Spot(*EAST, east)), key=lambda s: -s.share))
    return Answer(spots, spots[0])


def test_asks_what_tells_the_places_apart(questions):
    assert questions.next(answer(), Directions()) == TEMPLE         # both places have a bank


def test_does_not_ask_when_sure_or_when_nothing_was_found(questions):
    assert questions.next(answer(0.9, 0.05), Directions()) is None
    assert questions.next(Answer((), None), Directions()) is None


@pytest.mark.parametrize("said, replies", [
    (Directions(end=End(TEMPLE)), ()),                              # they already told us about it
    (Directions(), (Reply(TEMPLE, None),)),                         # we already asked
    (Directions(), (Reply(BANK, True),) * MOST_QUESTIONS),
])
def test_does_not_repeat_itself_or_go_on_for_ever(questions, said, replies):
    assert questions.next(answer(), said, replies) is None


def test_the_reply_moves_the_pin_but_rules_nothing_out(questions):
    yes = questions.narrow(answer(0.4, 0.5), (Reply(TEMPLE, True),))
    no = questions.narrow(answer(), (Reply(TEMPLE, False),))
    assert (yes.best.lat, yes.best.lon) == WEST and (no.best.lat, no.best.lon) == EAST
    for after in (yes, no):
        assert len(after.spots) == 2 and after.spots[1].share > 0
        assert sum(s.share for s in after.spots) == pytest.approx(1)


def test_not_sure_changes_nothing(questions):
    assert questions.narrow(answer(), (Reply(TEMPLE, None),)) == answer()


def test_the_wording_in_both_languages():
    assert set(SPOKEN) <= set(KINDS)
    assert "मंदिर" in wording("temple")
    assert in_english("atm") == "Is there an ATM near the place?"
    assert in_english("petrol_pump") == "Is there a petrol pump near the place?"
