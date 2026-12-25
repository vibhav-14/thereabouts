"""Checks the parts around Sarvam 105B. No network, no key. parse_check.py measures 105B itself."""

import asyncio
import json

import httpx

from thereabouts.landmarks import known_kind
from thereabouts.parse import EXAMPLES, tidy, to_steps
from thereabouts.parse_check import CASES, MORE, UNSEEN, differences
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
    assert not {said for said, _ in EXAMPLES} & {said for said, _ in CASES + MORE + UNSEEN}


def test_differences_ignore_spelling_but_not_turns():
    want = Directions(Landmark("park", "Shree Park"), (Move("left"),))
    assert differences(Directions(Landmark("park", "Sri Park"), (Move("left"),)), want) == []
    assert differences(Directions(Landmark("park", "Shree Park"), (Move("right"),)), want)
