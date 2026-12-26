"""Tests for the questions, on a tiny map with two likely places. No key or network needed."""

import pytest

from thereabouts.engine import Answer, Spot
from thereabouts.landmarks import KINDS, known_kind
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


@pytest.fixture(scope="module")
def named():
    """The two places have the same kinds nearby, on streets that do not meet."""
    def place(where, **tags):
        return {"lat": where[0], "lon": where[1], "tags": tags}

    north = [(lat + 0.003, lon) for lat, lon in (WEST, EAST)]
    return Questions(StreetMap({
        "centre": list(WEST),
        "nodes": {"1": list(WEST), "2": north[0], "3": list(EAST), "4": north[1]},
        "roads": [{"name": "CMH Road", "nodes": [1, 2]}, {"name": None, "nodes": [3, 4]}],
        "places": [place(WEST, amenity="bank", name="Bank"), place(EAST, amenity="bank", name="HDFC Bank")],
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


HDFC, CMH = Landmark("bank", "HDFC Bank"), Landmark(name="CMH Road")


def test_asks_about_names_and_streets_when_the_kinds_are_the_same(named):
    assert named.ours == {BANK, HDFC, CMH}                          # "Bank" is no use as a name
    first = named.next(answer(), Directions())
    second = named.next(answer(), Directions(), (Reply(first, None),))
    assert {first, second} == {HDFC, CMH}


@pytest.mark.parametrize("about, place", [(HDFC, EAST), (CMH, WEST)])
def test_a_reply_about_a_name_or_street_moves_the_pin(named, about, place):
    other = {EAST: WEST, WEST: EAST}[place]
    for yes, expected in ((True, place), (False, other)):
        pin = named.narrow(answer(), (Reply(about, yes),)).best
        assert (pin.lat, pin.lon) == expected


@pytest.mark.parametrize("said, never, still", [
    (Landmark("bank"), BANK, HDFC),                                 # which bank is still worth asking
    (Landmark(name="HDFC bank"), HDFC, CMH),
    (Landmark(name="C M H Road"), None, HDFC),
    (Landmark(name="CMH Road"), CMH, HDFC),
])
def test_does_not_ask_what_they_already_said(named, said, never, still):
    asked, replies = [], ()
    while (about := named.next(answer(), Directions(end=End(said)), replies)):
        asked.append(about)
        replies += (Reply(about, None),)
    assert never not in asked and still in asked


def test_streets_have_the_names_people_use():
    questions = Questions(StreetMap({
        "centre": list(WEST),
        "nodes": {"1": list(WEST), "2": [12.971, 77.63], "3": [12.972, 77.63], "4": [12.973, 77.63]},
        "roads": [{"name": "13th A Main", "nodes": [1, 2]}, {"name": "13th A Main Road", "nodes": [2, 3]},
                  {"name": "Chinmaya Mission Hospital Road", "nodes": [3, 4]}],
        "places": [],
    }, {"Chinmaya Mission Hospital Road": "CMH Road"}))
    assert questions.ours == {Landmark(name="13th A Main Road"), CMH}


def test_a_name_that_says_the_kind_counts_as_saying_it(questions):
    assert questions.next(answer(), Directions(end=End(Landmark(name="Ganesh Temple")))) is None


def test_the_wording_in_both_languages():
    assert set(SPOKEN) <= set(KINDS) and all(known_kind(kind) == kind for kind in SPOKEN)
    assert "मंदिर" in wording(TEMPLE)
    assert in_english(Landmark("atm")) == "Is there an ATM near the place?"
    assert in_english(Landmark("petrol_pump")) == "Is there a petrol pump near the place?"
    assert wording(HDFC) == "क्या वो जगह HDFC Bank के पास है?" and in_english(HDFC) == "Is the place near HDFC Bank?"
    assert wording(CMH) == "क्या वो जगह CMH Road पर है?" and in_english(CMH) == "Is the place on CMH Road?"
