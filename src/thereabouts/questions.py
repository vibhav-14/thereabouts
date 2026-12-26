"""Picks a short question that narrows down the place, and moves the pin after the answer.

A question is about a landmark. With only a kind it is any temple, with a name as well it is that temple,
and with only a name it is a street, because streets have no kind.

It works on the engine's answer: the places the directions could lead to, and how likely each one is.
A reply makes places more or less likely but never rules one out, because the map misses shops and
people forget them.
"""

import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from .engine import SAME_PLACE, Answer, Spot
from .landmarks import known_kind, sound_words
from .steps import Directions, Landmark
from .streets import Place, StreetMap

NEAR = 60               # a landmark this close is "right near the place"
FAR = 140               # and beyond this it is not. In between, people could say either
SAYS_YES_NEAR = 0.85    # how often we expect a yes when the map has one there
SAYS_YES_FAR = 0.12     # and when it does not
SURE = 0.6              # no questions once this much of the score is around the pin
WORTH_ASKING = 0.02     # how much a question must be expected to add to the score around the pin
SHORTLIST = 12          # kinds that tell places apart best, which are then compared properly
PINS = 40               # how many of the likeliest places could become the pin
MOST_QUESTIONS = 3
WORTH_COMPARING = 0.03  # a landmark near less of the score than this cannot help much
# How often people can answer, compared with a question about a kind. Our judgement, not measured.
KNOWS_NAME = 0.8
KNOWS_STREET = 0.9
LONGEST_NAME = 40       # letters. Anything longer is hard to follow when spoken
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
        # Square of the map -> places in it, and what we could ask about each
        self._places: dict[tuple[int, int], list[tuple[Place, list[Landmark]]]] = defaultdict(list)
        for place in streets.places:
            if about := _askable(place):
                self._places[int(place.x // FAR), int(place.y // FAR)].append((place, about))
        called = _what_people_call({street for here in streets.streets for street in here})
        self._streets = {streets.to_lat_lon(*xy): {Landmark(name=called[street]) for street in here}
                         for xy, here in zip(streets.points, streets.streets) if here}
        self._seen: dict[tuple[float, float], dict[Landmark, float]] = {}
        # Everything we could ever ask about. Nobody can make Bulbul say anything else.
        self.ours = {about for places in self._places.values() for _, some in places for about in some} | {
            street for here in self._streets.values() for street in here}

    def next(self, answer: Answer, said: Directions, replies: tuple[Reply, ...] = ()) -> Landmark | None:
        """The landmark to ask about, or None if the pin is sure enough or no question would help."""
        if not answer.best or answer.best.share >= SURE or len(replies) >= MOST_QUESTIONS:
            return None
        shares = [s.share for s in answer.spots]
        nearby: dict[Landmark, float] = defaultdict(float)
        for spot in answer.spots:
            for about in self.around(spot):
                nearby[about] += spot.share
        told, asked = landmarks_in(said), {r.about for r in replies}
        chances = {about: [self._says_yes(s, about) for s in answer.spots] for about, share in nearby.items()
                   if share >= WORTH_COMPARING * sum(shares) and about not in asked
                   and not any(already_told(about, landmark) for landmark in told)}
        if not chances:
            return None
        shortlist = sorted(chances, key=lambda about: -_knows(about) * _tells_apart(shares, chances[about]))[:SHORTLIST]
        close = self._close(answer.spots[:PINS], answer.spots)

        def pin(scores: list[float]) -> float:
            return max(sum(scores[i] for i in group) for group in close)

        now = pin(shares)

        def gain(about: Landmark) -> float:
            """How much the reply should add to the score around the pin, over both replies."""
            after = (pin([p * yes for p, yes in zip(shares, chances[about])])
                     + pin([p * (1 - yes) for p, yes in zip(shares, chances[about])]))
            return _knows(about) * (after - now)

        gains = {about: gain(about) for about in shortlist}
        best = max(gains, key=gains.__getitem__)
        return best if gains[best] >= WORTH_ASKING * sum(shares) else None

    def narrow(self, answer: Answer, replies: tuple[Reply, ...]) -> Answer:
        """The same places after the replies, best first."""
        replies = tuple(r for r in replies if r.yes is not None)
        if not answer.best or not replies:
            return answer
        scores = []
        for spot in answer.spots:
            score = spot.share
            for reply in replies:
                yes = self._says_yes(spot, reply.about)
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

    def is_on(self, spot: Spot, street: Landmark) -> bool:
        return street in self._streets.get((spot.lat, spot.lon), ())

    def _says_yes(self, spot: Spot, about: Landmark) -> float:
        """How likely someone standing there would say that it is right near, or that they are on that street."""
        metres = self.around(spot).get(about, math.inf)
        closeness = min(1.0, max(0.0, (FAR - metres) / (FAR - NEAR)))
        return SAYS_YES_FAR + (SAYS_YES_NEAR - SAYS_YES_FAR) * closeness

    def around(self, spot: Spot) -> dict[Landmark, float]:
        """What we could ask about within FAR, with the distance to the closest one. The street is at 0."""
        key = (spot.lat, spot.lon)
        if key not in self._seen:
            x, y = self.map.to_metres(*key)
            column, row = int(x // FAR), int(y // FAR)
            found = dict.fromkeys(self._streets.get(key, ()), 0.0)
            for i in range(column - 1, column + 2):
                for j in range(row - 1, row + 2):
                    for place, askable in self._places.get((i, j), ()):
                        metres = math.dist((x, y), (place.x, place.y))
                        if metres < FAR:
                            for about in askable:
                                found[about] = min(metres, found.get(about, FAR))
            self._seen[key] = found                 # one entry for each point of the map at most
        return self._seen[key]


def wording(about: Landmark) -> str:
    """The question in Hindi, the way people say it, so that Bulbul reads it naturally."""
    if not about.name:
        return f"क्या उस जगह के पास कोई {SPOKEN[about.kind]} है?"
    return f"क्या वो जगह {about.name} {'के पास' if about.kind else 'पर'} है?"


def in_english(about: Landmark) -> str:
    if not about.name:
        return f"Is there {a_kind(about.kind)} near the place?"
    return f"Is the place {whereabouts(about)}?"


def whereabouts(about: Landmark) -> str:
    """"near HDFC Bank", "near a park" or "on 16th Cross Road"."""
    return f"{'near' if about.kind else 'on'} {about.name or a_kind(about.kind)}"


def a_kind(kind: str) -> str:
    """"a petrol pump", "an ATM"."""
    name = "ATM" if kind == "atm" else kind.replace("_", " ")
    return f"{'an' if name[0].lower() in 'aeiou' else 'a'} {name}"


def _askable(place: Place) -> list[Landmark]:
    kinds = [kind for kind in SPOKEN if kind in place.kinds]
    about = [Landmark(kind) for kind in kinds]
    # A temple called just "Temple" is no use as a name, and Bulbul may not manage every script.
    if kinds and place.name and place.name.isascii() and len(place.name) <= LONGEST_NAME and not known_kind(place.name):
        about.append(Landmark(kinds[0], place.name))
    return about


def _what_people_call(streets: set[str]) -> dict[str, str]:
    """The map's name -> the name to use. The map has both "13th A Main" and "13th A Main Road" for one street."""
    return {street: f"{street} Road" if f"{street} Road" in streets else street
            for street in streets}


def _knows(about: Landmark) -> float:
    return 1.0 if not about.name else KNOWS_NAME if about.kind else KNOWS_STREET


def already_told(about: Landmark, said: Landmark) -> bool:
    """Whether they told us this themselves. After "a bank", it still helps to ask if it is HDFC Bank."""
    heard = set(sound_words(said.name or ""))
    if not about.name:          # "Ganesh Temple" is a temple, even when no kind came with it
        return about.kind == known_kind(said.kind) or set(sound_words(about.kind.replace("_", " "))) <= heard
    asked = set(sound_words(about.name))
    return bool(heard) and (heard <= asked or asked <= heard)


def landmarks_in(said: Directions) -> list[Landmark]:
    return [m for m in (said.start, *(m.after for m in said.moves), said.end and said.end.near) if m]


def _tells_apart(shares: list[float], chances: list[float]) -> float:
    """How much the reply is expected to tell us about where the place is, in bits."""
    total = sum(shares)
    yes = sum(p * y for p, y in zip(shares, chances)) / total
    return _doubt(yes) - sum(p * _doubt(y) for p, y in zip(shares, chances)) / total


def _doubt(chance: float) -> float:
    return -sum(p * math.log2(p) for p in (chance, 1 - chance) if p > 0)
