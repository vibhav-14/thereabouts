"""Checks the parts around Sarvam 105B. No network, no key. parse_check.py measures 105B itself."""

import asyncio
import json

import httpx
import pytest

from thereabouts.landmarks import KINDS, known_kind
from thereabouts.parse import EXAMPLES, INSTRUCTIONS, _tidy, tidy, to_steps
from thereabouts.parse_check import CASES, MORE, SETS, differences
from thereabouts.phrases import DISTANCES, DISTANCES_FINAL, FINAL, PRACTICE
from thereabouts.sarvam import Sarvam
from thereabouts.steps import Directions, End, Landmark, Move


def test_a_sentence_becomes_steps():
    def handler(request):
        body = json.loads(request.content)
        assert "bank se left" in body["messages"][-1]["content"]
        assert body["messages"][2] == {"role": "assistant", "content": EXAMPLES[0][1]}
        reply = {"start": {"kind": "bank", "name": None}, "end": None,
                 "moves": [{"turn": "left", "after": None, "nth": None, "metres": None}]}
        return httpx.Response(200, json={"choices": [
            {"message": {"content": json.dumps(reply)}, "finish_reason": "stop"}]})

    steps = asyncio.run(to_steps(Sarvam("k", httpx.MockTransport(handler)), "bank se left"))
    assert steps == Directions(Landmark("bank"), (Move("left"),))


def test_everyday_words_are_not_names():
    steps = tidy(Directions(Landmark("pharmacy", "medical shop"),
                            (Move("left", Landmark(None, "mandir")),),
                            End(Landmark("pharmacy", "Apollo Pharmacy"))))
    assert steps == Directions(Landmark("pharmacy"), (Move("left", Landmark("temple")),),
                               End(Landmark("pharmacy", "Apollo Pharmacy")))


def test_lal_is_a_name_unless_it_is_lal_batti():
    assert _tidy(Landmark("pharmacy", "Lal Medical")) == Landmark("pharmacy", "Lal Medical")
    assert known_kind(_tidy(Landmark(None, "lal batti")).name) == "traffic_signal"


def test_proper_name_given_as_a_kind_becomes_a_name():
    said = Directions(moves=(Move("left", after=Landmark("Toit")),), end=End(Landmark("medical_shop")))
    assert tidy(said) == Directions(
        moves=(Move("left", after=Landmark(name="Toit")),), end=End(Landmark("pharmacy")))


BANK, SIGNAL = Landmark("bank"), Landmark("traffic_signal")


def test_only_bare_go_straight_is_dropped():
    assert tidy(Directions(moves=(Move("straight"), Move("left")))).moves == (Move("left"),)


@pytest.mark.parametrize("ahead, turn, joined", [
    # "300 metre seedha, phir left", "bank tak seedha, phir left", "300 metre seedha, bank se left"
    (Move("straight", metres=300), Move("left"), Move("left", metres=300)),
    (Move("straight", BANK), Move("left", nth=2), Move("left", BANK, nth=2)),
    (Move("straight", metres=300), Move("left", BANK), Move("left", BANK, metres=300)),
    (Move("straight", BANK, metres=300), Move("left"), Move("left", BANK, metres=300)),
    # The same distance or landmark given twice
    (Move("straight", metres=300), Move("left", metres=300), Move("left", metres=300)),
    (Move("straight", BANK), Move("left", BANK), Move("left", BANK)),
])
def test_go_straight_joins_the_turn_it_leads_to(ahead, turn, joined):
    assert tidy(Directions(moves=(ahead, turn))).moves == (joined,)


@pytest.mark.parametrize("ahead, turn", [
    (Move("straight", SIGNAL), Move("left", BANK)),             # to the signal, then on to the bank
    (Move("straight", SIGNAL), Move("left", metres=100)),       # the 100 metres start at the signal
    (Move("straight", metres=300), Move("left", metres=100)),
])
def test_two_separate_stretches_stay_apart(ahead, turn):
    assert tidy(Directions(moves=(ahead, turn))).moves == (ahead, turn)


@pytest.mark.parametrize("ahead, end, moves, joined", [
    # "left, phir 150 metre, bank ke saamne"
    (Move("straight", metres=150), End(BANK, "opposite"), (), End(BANK, "opposite", 150)),
    (Move("straight", BANK), End(BANK, "beside"), (), End(BANK, "beside")),
    # "signal tak seedha, phir 50 metre" and "signal tak seedha, bank ke paas"
    (Move("straight", SIGNAL), End(None, None, 50), (Move("straight", SIGNAL),), End(None, None, 50)),
    (Move("straight", SIGNAL), End(BANK), (Move("straight", SIGNAL),), End(BANK)),
])
def test_a_last_go_straight_joins_the_end_only_if_it_leads_there(ahead, end, moves, joined):
    assert tidy(Directions(None, (Move("left"), ahead), end)) == Directions(None, (Move("left"), *moves), joined)


def test_a_last_straight_move_becomes_the_end():
    steps = tidy(Directions(None, (Move("left"), Move("straight", metres=200))))
    assert steps == Directions(None, (Move("left"),), End(None, None, 200))


def test_a_kind_the_map_does_not_know_is_kept_as_a_name():
    steps = tidy(Directions(Landmark("big_tree"), (Move("left", Landmark("fire_station", "Main Fire Station")),)))
    assert steps == Directions(Landmark(None, "big tree"), (Move("left", Landmark(None, "Main Fire Station")),))


def test_105b_chooses_from_the_short_list_only():
    assert "optician" in INSTRUCTIONS and "water_tank" in KINDS and "water_tank" not in INSTRUCTIONS


def test_examples_are_valid_and_kept_apart_from_the_check():
    for _, reply in EXAMPLES:
        steps = Directions.from_dict(json.loads(reply))
        marks = [steps.start, *(m.after for m in steps.moves), steps.end and steps.end.near]
        assert all(known_kind(m.kind) == m.kind for m in marks if m and m.kind)
    assert not {said for said, _ in EXAMPLES} & {said for part in SETS.values() for said, _ in part}


def test_phrases_kept_for_checking_are_not_used_for_improving():
    improving = {said for said, _ in CASES + MORE + PRACTICE + DISTANCES}
    for name in ("unseen", "final", "distances_final"):
        assert not improving & {said for said, _ in SETS[name]}


def test_forty_phrases_each_match_only_their_own_answer():
    phrases = PRACTICE + FINAL
    assert len(PRACTICE) == len(FINAL) == 20 and len({said for said, _ in phrases}) == 40
    routes = [want for _, want in phrases if want != Directions()]
    assert len(routes) == 38                    # each set has one with no directions in it
    for i, got in enumerate(routes):
        assert [j for j, want in enumerate(routes) if not differences(got, want)] == [i]
    for want in routes + [want for _, want in DISTANCES + DISTANCES_FINAL]:
        for mark in (want.start, *(m.after for m in want.moves), want.end and want.end.near):
            assert not mark or known_kind(mark.kind) == mark.kind


def test_differences_ignore_spelling_but_not_turns():
    want = Directions(Landmark("park", "Shree Park"), (Move("left"),))
    assert differences(Directions(Landmark("park", "Sri Park"), (Move("left"),)), want) == []
    assert differences(Directions(Landmark("park", "Shree Park"), (Move("right"),)), want)


def test_differences_ignore_the_two_things_that_never_move_the_pin():
    want = Directions(None, (Move("left"),), End(Landmark("temple", "Ganesh"), "beside"))
    assert differences(Directions(None, (Move("left"),), End(Landmark("temple", "Ganesh temple"))), want) == []
    assert differences(Directions(None, (Move("left"),), End(Landmark("temple", "Krishna temple"))), want)
    assert differences(Directions(None, (Move("left"),), End(Landmark("temple", "Ganesh"), "behind")), want)
