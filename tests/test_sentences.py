"""Our side of the conversation with 105B. No network, no key."""

import asyncio
import json

import httpx
import pytest

from thereabouts.landmarks import KINDS
from thereabouts.sarvam import Sarvam
from thereabouts.sentences import EXAMPLES, tidy, understand
from thereabouts.steps import Directions, End, Landmark, Move


@pytest.mark.parametrize("said, reply", EXAMPLES)
def test_examples_follow_our_own_rules(said, reply):
    directions = Directions.from_dict(json.loads(reply))
    assert tidy(directions) == directions
    landmarks = [directions.start, *(m.after for m in directions.moves)]
    assert all(place.kind in KINDS or place.name for place in landmarks if place)


def test_everything_said_so_far_is_sent_after_the_examples():
    def handler(request):
        messages = json.loads(request.content)["messages"]
        assert [m["role"] for m in messages] == ["system", *["user", "assistant"] * len(EXAMPLES), "user"]
        assert messages[-1]["content"] == "metro se left"
        reply = {"start": {"kind": "metro", "name": None}, "end": None,
                 "moves": [{"turn": "left", "after": None, "nth": None, "metres": None}]}
        return httpx.Response(200, json={
            "choices": [{"message": {"content": json.dumps(reply)}, "finish_reason": "stop"}]})

    sarvam = Sarvam("test-key", httpx.MockTransport(handler), backoff=0)
    assert asyncio.run(understand(sarvam, "metro se left")) == Directions(
        Landmark("metro_station"), (Move("left"),))


def test_proper_name_given_as_a_kind_becomes_a_name():
    said = Directions(moves=(Move("left", after=Landmark("Toit")),), end=End(Landmark("medical_shop")))
    assert tidy(said) == Directions(
        moves=(Move("left", after=Landmark(name="Toit")),), end=End(Landmark("pharmacy")))


@pytest.mark.parametrize("kind", ["pharmacy", None])
def test_everyday_word_given_as_a_name_is_not_a_name(kind):
    said = Directions(start=Landmark(kind, "medical shop"))
    assert tidy(said).start == Landmark("pharmacy")


def test_real_name_is_kept():
    said = Directions(start=Landmark("pharmacy", "Apollo Pharmacy"))
    assert tidy(said) == said


def test_only_bare_go_straight_is_dropped():
    straights = (Move("straight"), Move("straight", metres=200), Move("straight", Landmark("bank")))
    assert tidy(Directions(moves=straights)).moves == straights[1:]
