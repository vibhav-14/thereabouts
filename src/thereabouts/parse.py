"""Turns a sentence of directions into steps, using Sarvam 105B."""

import json
from dataclasses import replace

from .landmarks import ALIASES, KINDS, TOLD, known_kind
from .sarvam import Sarvam
from .steps import SCHEMA, Directions, End, Landmark, Move


def _example(said: str, start=None, moves=(), end=None) -> tuple[str, str]:
    return said, json.dumps({"start": start, "moves": list(moves), "end": end})


def _mark(kind: str | None, name: str | None = None) -> dict:
    return {"kind": kind, "name": name}


def _move(turn: str, after: dict | None = None, nth: int | None = None, metres: int | None = None) -> dict:
    return {"turn": turn, "after": after, "nth": nth, "metres": metres}


def _end(near: dict | None, side: str | None = None, metres: int | None = None) -> dict:
    return {"near": near, "side": side, "metres": metres}


EXAMPLES = (
    _example("bus stop se seedha jao, bank ke baad right, phir school ke bagal mein",
             _mark("bus_stop"), [_move("right", _mark("bank"))], _end(_mark("school"), "beside")),
    _example("Sharma Bakery se 200 metre aage jaake doosra left lo",
             _mark("bakery", "Sharma Bakery"), [_move("left", nth=2, metres=200)]),
    _example("church ke saamne se left, phir signal se right, hospital ke peeche wali gali",
             _mark("church"), [_move("left"), _move("right", _mark("traffic_signal"))],
             _end(_mark("hospital"), "behind")),
    _example("पार्क से सीधा चलो, राज मेडिकल तक, फिर बाएं",
             _mark("park"), [_move("left", _mark("pharmacy", "Raj Medical"))]),
    _example("go straight till the big banyan tree and it is 50 metres ahead", None,
             [_move("straight", _mark(None, "banyan tree"))], _end(None, None, 50)),
    _example("sabzi ki dukaan se left lo, bade ped ke baad right, phir 60 metre seedha",
             _mark("vegetable_shop"), [_move("left"), _move("right", _mark(None, "big tree"))],
             _end(None, None, 60)),
    _example("थाने से दाएं मुड़ो और 90 मीटर आगे, लाइब्रेरी के सामने",
             _mark("police_station"), [_move("right")], _end(_mark("library"), "opposite", 90)),
    _example("Lakshmi Nivas se right, nala paar karke left, Gupta ji ke ghar ke paas",
             _mark(None, "Lakshmi Nivas"), [_move("right"), _move("left", _mark(None, "drain"))],
             _end(_mark(None, "Gupta ji house"), "beside")),
    _example("mandir se pehla left, phir 70 metre baad right, hotel ke saamne",
             _mark("temple"), [_move("left", nth=1), _move("right", metres=70)],
             _end(_mark("hotel"), "opposite")),
    _example("market se 350 metre chalo, bank se right, 40 metre aage cinema",
             _mark("market"), [_move("right", _mark("bank"), metres=350)], _end(_mark("cinema"), None, 40)),
    _example("MG Road se left, theke ke baad right",
             _mark(None, "MG Road"), [_move("left"), _move("right", _mark("wine_shop"))]),
)

INSTRUCTIONS = f"""You turn spoken directions from India into steps. The speaker may use Hindi, English or a mix.

start: the landmark they set off from, or null if they did not say one.
moves: one item for each turn they said, in order. Never add a turn they did not say.
- turn: left (baayein, ulte haath), right (daayein, seedhe haath) or straight.
- after: the landmark where the turn comes ("medical ke baad left", "signal se right"), or null.
- nth: 1 for "first left" or "pehla left", 2 for "second left" or "doosra left". null if they gave no number.
- metres: the distance they walk before this turn, or null. In "100 metre baad left", "100 metre pe left" and "go 100 metres and turn left", the 100 metres belong to the left. "100 Feet Road" is the name of a road, not a distance.
- "seedha jao" before a turn is part of that turn. Use a straight move only when they go straight up to a landmark or for a distance and no turn follows there.
end: where the place is compared with the last landmark or turn, or null if they did not say.
- side: opposite (saamne), beside (bagal mein, paas) or behind (peeche), or null.
- Whatever comes after the last left or right belongs in end, not in moves: a landmark there is near, and a distance there is metres.
- A distance said before the last turn stays with that turn, even when a landmark comes after it.

A landmark has a kind and a name.
- kind: one of these words, or null if none of them is what the speaker meant: {", ".join(TOLD)}.
- name: a proper name, such as "Raj Medical", always in English letters. null when the speaker used ordinary words in any language, such as "mandir", "medical shop" or "sabzi ki dukaan".
- If no kind fits, kind is null and name is the ordinary words in English, such as "big tree". Never pick a kind that is only similar.
- If they only said a proper name, do not guess its kind. Roads have no kind."""


async def to_steps(sarvam: Sarvam, said: str) -> Directions:
    reply = await sarvam.ask_json(INSTRUCTIONS, said, "directions", SCHEMA, EXAMPLES, effort="low")
    return tidy(Directions.from_dict(reply))


def tidy(steps: Directions) -> Directions:
    """Fixes small habits of 105B, such as keeping "go straight" apart from the turn it leads to."""
    start = _tidy(steps.start)
    end = steps.end and replace(steps.end, near=_tidy(steps.end.near))
    moves: list[Move] = []
    for move in steps.moves:
        move = replace(move, after=_tidy(move.after))
        if not moves and start and move.after == start:         # heard once, written twice
            move = replace(move, after=None)
        if moves and moves[-1].turn == "straight" and move.turn != "straight":
            if stretch := _one_stretch(moves[-1], move.after, move.metres):
                moves.pop()
                move = replace(move, after=stretch[0], metres=stretch[1])
        if move.turn != "straight" or move.after or move.metres:    # a bare "seedha jao" rules nothing out
            moves.append(move)
    if moves and moves[-1].turn == "straight":                  # no turn follows, so it leads to the end
        last = end or End()
        if stretch := _one_stretch(moves[-1], last.near, last.metres):
            moves.pop()
            end = replace(last, near=stretch[0], metres=stretch[1])
    return Directions(start, tuple(moves), end)


def _one_stretch(ahead: Move, after: Landmark | None, metres: float | None):
    """The landmark and distance of "go straight" and what follows it, or None if they are two stretches.

    "Go 200 metres, then left at the bank" is one: a left after the bank, 200 metres on.
    "Go to the signal, then left after 100 metres" is two, because the 100 metres start at the signal.
    """
    if ahead.after and ahead.after != after and (after or metres not in (None, ahead.metres)):
        return None
    if ahead.metres and metres not in (None, ahead.metres):
        return None
    return after or ahead.after, metres or ahead.metres


# "cinema hall" and "medical store" are made only of these, so they are not proper names.
_EVERYDAY = {w for kind in (*KINDS, *ALIASES) for w in kind.split("_")} | {"hall", "ki", "ka", "dukaan"}
_EVERYDAY -= {"lal"}                            # also a person's name: "Lal Medical"


def _tidy(landmark: Landmark | None) -> Landmark | None:
    if not landmark:
        return None
    kind, name = known_kind(landmark.kind), landmark.name
    if not kind and not name:                   # a kind the map does not know may still be a name
        return Landmark(None, landmark.kind.replace("_", " "))
    if name and set(name.lower().split()) <= _EVERYDAY and (kind := kind or known_kind(name)):
        return Landmark(kind)
    return Landmark(kind, name)
