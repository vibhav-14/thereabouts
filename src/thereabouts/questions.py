"""Picks a short question that narrows down the place, and moves the pin after the answer.

It works on the engine's answer: the places the directions could lead to, and how likely each one is.
A reply makes places more or less likely but never rules one out, because the map misses shops and
people forget them.
"""

import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from .engine import SAME_PLACE, Answer, Spot
from .steps import Directions, Landmark
from .streets import StreetMap

NEAR = 60               # a landmark this close is "right near the place"
FAR = 140               # and beyond this it is not. In between, people could say either
SAYS_YES_NEAR = 0.85    # how often we expect a yes when the map has one there
SAYS_YES_FAR = 0.12     # and when it does not
SURE = 0.6              # no questions once this much of the score is around the pin
WORTH_ASKING = 0.02     # how much a question must be expected to add to the score around the pin
SHORTLIST = 12          # kinds that tell places apart best, which are then compared properly
PINS = 40               # how many of the likeliest places could become the pin
MOST_QUESTIONS = 3
# What we ask about: only places that people notice and remember. Asking about every kind, tailors and
# shoe shops too, put just 1 more route in 100 within 50 m.
SPOKEN = {
    "temple": "मंदिर", "mosque": "मस्जिद", "church": "चर्च", "gurudwara": "गुरुद्वारा",
    "traffic_signal": "ट्रैफिक सिग्नल", "bus_stop": "बस स्टॉप", "metro_station": "मेट्रो स्टेशन",
    "petrol_pump": "पेट्रोल पंप", "pharmacy": "मेडिकल शॉप", "hospital": "हॉस्पिटल", "bank": "बैंक",
    "school": "स्कूल", "college": "कॉलेज", "police_station": "पुलिस स्टेशन", "post_office": "पोस्ट ऑफिस",
    "cinema": "सिनेमा हॉल", "mall": "मॉल", "supermarket": "सुपरमार्केट", "park": "पार्क", "cafe": "कैफे",
    "bar": "बार", "bakery": "बेकरी",
}


@dataclass(frozen=True)
class Reply:
    about: Landmark
    yes: bool | None        # None when they are not sure


class Questions:
    def __init__(self, streets: StreetMap):
        self.map = streets
        self._places = defaultdict(list)            # square of the map -> places in it
        for place in streets.places:
            self._places[int(place.x // FAR), int(place.y // FAR)].append(place)
        self._seen: dict[tuple[float, float], dict[str, float]] = {}

    def next(self, answer: Answer, said: Directions, replies: tuple[Reply, ...] = ()) -> Landmark | None:
        """The landmark to ask about, or None if the pin is sure enough or no question would help."""
        if not answer.best or answer.best.share >= SURE or len(replies) >= MOST_QUESTIONS:
            return None
        known = {r.about.kind for r in replies} | {m.kind for m in _landmarks(said)}
        chances = {kind: [self._says_yes(s, kind) for s in answer.spots]
                   for kind in SPOKEN if kind not in known}
        shares = [s.share for s in answer.spots]
        shortlist = sorted(chances, key=lambda kind: -_tells_apart(shares, chances[kind]))[:SHORTLIST]
        close = self._close(answer.spots[:PINS], answer.spots)

        def pin(scores: list[float]) -> float:
            return max(sum(scores[i] for i in group) for group in close)

        def expected(kind: str) -> float:
            """The score around the pin after the reply, over both replies."""
            return (pin([p * yes for p, yes in zip(shares, chances[kind])])
                    + pin([p * (1 - yes) for p, yes in zip(shares, chances[kind])]))

        kind = max(shortlist, key=expected)
        return Landmark(kind) if expected(kind) - pin(shares) >= WORTH_ASKING * sum(shares) else None

    def narrow(self, answer: Answer, replies: tuple[Reply, ...]) -> Answer:
        """The same places after the replies, best first."""
        replies = tuple(r for r in replies if r.yes is not None)
        if not answer.best or not replies:
            return answer
        scores = []
        for spot in answer.spots:
            score = spot.share
            for reply in replies:
                yes = self._says_yes(spot, reply.about.kind)
                score *= yes if reply.yes else 1 - yes
            scores.append(score)
        total = sum(scores)
        spots = sorted((Spot(s.lat, s.lon, score / total) for s, score in zip(answer.spots, scores)),
                       key=lambda s: -s.share)
        return Answer(tuple(spots), self._best(spots))

    def _best(self, spots: list[Spot]) -> Spot:
        """The pin, chosen the way the engine does: the spot with the most score close around it."""
        together = [sum(spots[i].share for i in group) for group in self._close(spots[:150], spots)]
        best = max(range(len(together)), key=together.__getitem__)
        return Spot(spots[best].lat, spots[best].lon, together[best])

    def _close(self, pins: Sequence[Spot], spots: Sequence[Spot]) -> list[list[int]]:
        """For each possible pin, the spots that count as the same place."""
        at = [self.map.to_metres(s.lat, s.lon) for s in spots]
        return [[i for i, there in enumerate(at) if math.dist(self.map.to_metres(p.lat, p.lon), there) <= SAME_PLACE]
                for p in pins]

    def _says_yes(self, spot: Spot, kind: str) -> float:
        """How likely someone standing there would say that this kind of place is right near."""
        metres = self._around(spot).get(kind, math.inf)
        closeness = min(1.0, max(0.0, (FAR - metres) / (FAR - NEAR)))
        return SAYS_YES_FAR + (SAYS_YES_NEAR - SAYS_YES_FAR) * closeness

    def _around(self, spot: Spot) -> dict[str, float]:
        """Each kind of place within FAR, with the distance to the closest one."""
        key = (spot.lat, spot.lon)
        if key not in self._seen:
            x, y = self.map.to_metres(*key)
            column, row = int(x // FAR), int(y // FAR)
            found: dict[str, float] = {}
            for i in range(column - 1, column + 2):
                for j in range(row - 1, row + 2):
                    for place in self._places.get((i, j), ()):
                        metres = math.dist((x, y), (place.x, place.y))
                        for kind in place.kinds:
                            found[kind] = min(metres, found.get(kind, FAR))
            self._seen[key] = found                 # one entry for each point of the map at most
        return self._seen[key]


def wording(kind: str) -> str:
    """The question in Hindi, the way people say it, so that Bulbul reads it naturally."""
    return f"क्या उस जगह के पास कोई {SPOKEN[kind]} है?"


def in_english(kind: str) -> str:
    return f"Is there {a_kind(kind)} near the place?"


def a_kind(kind: str) -> str:
    """"a petrol pump", "an ATM"."""
    name = "ATM" if kind == "atm" else kind.replace("_", " ")
    return f"{'an' if name[0].lower() in 'aeiou' else 'a'} {name}"


def _landmarks(said: Directions) -> list[Landmark]:
    return [m for m in (said.start, *(m.after for m in said.moves), said.end and said.end.near) if m]


def _tells_apart(shares: list[float], chances: list[float]) -> float:
    """How much the reply is expected to tell us about where the place is, in bits."""
    total = sum(shares)
    yes = sum(p * y for p, y in zip(shares, chances)) / total
    return _doubt(yes) - sum(p * _doubt(y) for p, y in zip(shares, chances)) / total


def _doubt(chance: float) -> float:
    return -sum(p * math.log2(p) for p in (chance, 1 - chance) if p > 0)
