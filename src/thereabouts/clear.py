"""Checks whether the directions alone would lead someone to the pin, and finds a landmark that would help.

The person who gets the directions has not answered our questions, so only the words count here. The pin
can be ours or one that the person placed.
"""

import math
from dataclasses import dataclass, replace

from .engine import SAME_PLACE, Answer, MapEngine, Spot
from .questions import NEAR, Questions, Reply, already_told, landmarks_in
from .steps import Directions, End, Landmark

IN_SIGHT = 100          # metres. Someone this close can see the place, or ask anyone there
CLEAR = 0.6             # the share of the score that must be in sight of the pin
RIVAL = 0.25            # another place counts if it is at least this likely, next to the likeliest one
MOST_PLACES = 5         # more than this is "many"
HELPS = 0.15            # how much a landmark must add to the share in sight of the pin
TRIED = 2               # landmarks that look best, which are then followed through the streets


@dataclass(frozen=True)
class Check:
    clear: bool
    places: int                 # how many separate places the words fit
    add: Landmark | None        # what to add, if something would really help


def check(engine: MapEngine, questions: Questions, said: Directions, pin: tuple[float, float]) -> Check:
    alone = engine.locate(said)
    share = in_sight(engine, alone, pin)
    places = _places(engine, alone)
    if share >= CLEAR:
        return Check(True, 1, None)
    told = landmarks_in(said)
    here = engine.map.points[engine.map.nearest(*pin)]
    around = questions.around(Spot(*engine.map.to_lat_lon(*here), 1.0))
    helpful = {about: in_sight(engine, questions.narrow(alone, (Reply(about, True),)), pin)
               for about, metres in around.items()
               if metres <= NEAR and not any(already_told(about, landmark) for landmark in told)}
    # Following a vague route takes up to a second, so the quick estimate above picks which ones to follow.
    for about in sorted(helpful, key=lambda about: (-helpful[about], str(about)))[:TRIED]:
        if in_sight(engine, with_landmark(engine, questions, said, alone, about), pin) >= share + HELPS:
            return Check(False, places, about)
    return Check(False, places, None)


def with_landmark(engine: MapEngine, questions: Questions, said: Directions, alone: Answer, about: Landmark) -> Answer:
    """Where the directions lead once they also end near this landmark."""
    end = said.end or End()
    if end.near:                # the end already has one, so both must fit
        return questions.narrow(alone, (Reply(about, True),))
    return engine.locate(replace(said, end=replace(end, near=about)))


def in_sight(engine: MapEngine, answer: Answer, pin: tuple[float, float]) -> float:
    """How much of the score is close to the pin."""
    at = engine.map.to_metres(*pin)
    total = sum(s.share for s in answer.spots)
    near = sum(s.share for s in answer.spots if math.dist(at, engine.map.to_metres(s.lat, s.lon)) <= IN_SIGHT)
    return near / total if total else 0.0


def _places(engine: MapEngine, answer: Answer) -> int:
    """How many places the words fit about as well, up to one more than MOST_PLACES."""
    left = [(engine.map.to_metres(s.lat, s.lon), s.share) for s in answer.spots]
    first, count = 0.0, 0
    while left and count <= MOST_PLACES:
        middle = max(left[:60], key=lambda one: sum(p for at, p in left if math.dist(one[0], at) <= SAME_PLACE))[0]
        share = sum(p for at, p in left if math.dist(middle, at) <= IN_SIGHT)
        first = first or share
        if share < RIVAL * first:
            break
        count += 1
        left = [(at, p) for at, p in left if math.dist(middle, at) > IN_SIGHT]
    return count
