"""Checks the parts around Sarvam 105B. No network, no key. parse_check.py measures 105B itself."""

import asyncio
import json

import httpx

from thereabouts.landmarks import known_kind
from thereabouts.parse import EXAMPLES, tidy, to_steps
from thereabouts.parse_check import CASES, MORE, SETS, differences
from thereabouts.phrases import FINAL, PRACTICE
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


def test_proper_name_given_as_a_kind_becomes_a_name():
    said = Directions(moves=(Move("left", after=Landmark("Toit")),), end=End(Landmark("medical_shop")))
    assert tidy(said) == Directions(
        moves=(Move("left", after=Landmark(name="Toit")),), end=End(Landmark("pharmacy")))


def test_only_bare_go_straight_is_dropped():
    moves = (Move("straight"), Move("straight", metres=200), Move("straight", Landmark("bank")), Move("left"))
    assert tidy(Directions(moves=moves)).moves == moves[1:]


def test_a_last_straight_move_becomes_the_end():
    steps = tidy(Directions(None, (Move("left"), Move("straight", metres=200))))
    assert steps == Directions(None, (Move("left"),), End(None, None, 200))


def test_a_kind_the_map_does_not_know_is_kept_as_a_name():
    steps = tidy(Directions(Landmark("water_tank"), (Move("left", Landmark("flyover", "Big Flyover")),)))
    assert steps == Directions(Landmark(None, "water tank"), (Move("left", Landmark(None, "Big Flyover")),))


def test_examples_are_valid_and_kept_apart_from_the_check():
    for _, reply in EXAMPLES:
        steps = Directions.from_dict(json.loads(reply))
        marks = [steps.start, *(m.after for m in steps.moves), steps.end and steps.end.near]
        assert all(known_kind(m.kind) == m.kind for m in marks if m and m.kind)
    assert not {said for said, _ in EXAMPLES} & {said for part in SETS.values() for said, _ in part}


def test_phrases_kept_for_checking_are_not_used_for_improving():
    improving = {said for said, _ in CASES + MORE + PRACTICE}
    for name in ("unseen", "final"):
        assert not improving & {said for said, _ in SETS[name]}


def test_forty_phrases_each_match_only_their_own_answer():
    phrases = PRACTICE + FINAL
    assert len(PRACTICE) == len(FINAL) == 20 and len({said for said, _ in phrases}) == 40
    routes = [want for _, want in phrases if want != Directions()]
    assert len(routes) == 38                    # each set has one with no directions in it
    for i, got in enumerate(routes):
        assert [j for j, want in enumerate(routes) if not differences(got, want)] == [i]
    for want in routes:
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
