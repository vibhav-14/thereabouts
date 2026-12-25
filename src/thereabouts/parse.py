"""Turns a sentence of directions into steps, using Sarvam 105B."""

import json
from dataclasses import replace

from .landmarks import ALIASES, KINDS, known_kind
from .sarvam import Sarvam
from .steps import SCHEMA, Directions, End, Landmark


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
    _example("MG Road se left, theke ke baad right",
             _mark(None, "MG Road"), [_move("left"), _move("right", _mark("wine_shop"))]),
)

INSTRUCTIONS = f"""You turn spoken directions from India into steps. The speaker may use Hindi, English or a mix.

start: the landmark they set off from, or null if they did not say one.
moves: one item for each turn they said, in order. Never add a turn they did not say.
- turn: left (baayein, ulte haath), right (daayein, seedhe haath) or straight.
- after: the landmark where the turn comes ("medical ke baad left", "signal se right"), or null.
- nth: 2 for "second left" or "doosra left". null if they gave no number.
- metres: the distance they said before this turn, or null.
- "seedha jao" before a turn is part of that turn. Use a straight move only when they go straight up to a landmark or for a distance and no turn follows there.
end: where the place is compared with the last landmark or turn, or null if they did not say.
- side: opposite (saamne), beside (bagal mein, paas) or behind (peeche), or null.
- Whatever comes after the last left or right belongs in end, not in moves: a landmark there is near, and a distance there is metres.

A landmark has a kind and a name.
- kind: one of these words, or null if none of them is what the speaker meant: {", ".join(KINDS)}.
- name: a proper name, such as "Raj Medical", always in English letters. null when the speaker used ordinary words in any language, such as "mandir", "medical shop" or "sabzi ki dukaan".
- If no kind fits, kind is null and name is the ordinary words in English, such as "big tree". Never pick a kind that is only similar.
- If they only said a proper name, do not guess its kind. Roads have no kind."""


async def to_steps(sarvam: Sarvam, said: str) -> Directions:
    reply = await sarvam.ask_json(INSTRUCTIONS, said, "directions", SCHEMA, EXAMPLES, effort="low")
    return tidy(Directions.from_dict(reply))


def tidy(steps: Directions) -> Directions:
    """Fixes small habits of 105B, such as ending on a straight move or naming a shop "medical shop"."""
    # "Seedha jao" with no landmark or distance rules nothing out.
    moves = tuple(m for m in steps.moves if m.turn != "straight" or m.after or m.metres)
    end = steps.end
    if moves and steps.start and moves[0].after == steps.start:     # heard once, written twice
        moves = (replace(moves[0], after=None), *moves[1:])
    if end is None and moves and moves[-1].turn == "straight":      # nothing follows, so it is the end
        end, moves = End(moves[-1].after, None, moves[-1].metres), moves[:-1]
    return replace(
        steps,
        start=_tidy(steps.start),
        moves=tuple(replace(m, after=_tidy(m.after)) for m in moves),
        end=end and replace(end, near=_tidy(end.near)),
    )


# "cinema hall" and "medical store" are made only of these, so they are not proper names.
_EVERYDAY = {w for kind in (*KINDS, *ALIASES) for w in kind.split("_")} | {"hall", "ki", "ka", "dukaan"}


def _tidy(landmark: Landmark | None) -> Landmark | None:
    if not landmark:
        return None
    kind, name = known_kind(landmark.kind), landmark.name
    if not kind and not name:                   # a kind the map does not know may still be a name
        return Landmark(None, landmark.kind.replace("_", " "))
    if name and set(name.lower().split()) <= _EVERYDAY and (kind := kind or known_kind(name)):
        return Landmark(kind)
    return Landmark(kind, name)
