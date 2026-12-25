"""Turns what someone said into steps, using Sarvam 105B."""

import json
from dataclasses import replace

from .landmarks import KINDS, known_kind
from .sarvam import Sarvam
from .steps import SCHEMA, Directions, Landmark

INSTRUCTIONS = f"""\
You turn spoken directions in India into JSON steps. The speaker may use Hindi, Hinglish or English.

start: the landmark the route begins from ("metro se" = from the metro). null if none is said.
moves: every turn, in the order said. Include each left and right, even one with no landmark.
  turn: left (baayein, left), right (daayein, right) or straight (seedha). Add a straight move only \
if a landmark or a distance is said for it.
  after: the landmark passed just before turning ("bank ke baad left" = left after the bank). null \
if none.
  nth: 2 for "second left" or "doosra left". null if no count is said.
  metres: only if a distance is said for this move, otherwise null.
end: where the place is, once the last turn is done. null if not said.
  near: the landmark beside the place.
  side: opposite (saamne), beside (bagal mein, paas) or behind (peeche). null if none is said.
  metres: only if a distance is said after the last turn, otherwise null.

A landmark has a kind and a name. kind is one of: {", ".join(KINDS)}; null if none fits.
name is only for a proper name, such as "Apollo Pharmacy" or "80 Feet Road"; otherwise null.
Never add a landmark, turn, count or distance that was not said."""


def _steps(start, moves, end) -> str:
    def landmark(kind=None, name=None):
        return {"kind": kind, "name": name} if kind or name else None

    return json.dumps({
        "start": landmark(*start),
        "moves": [{"turn": turn, "after": landmark(*after), "nth": nth, "metres": metres}
                  for turn, after, nth, metres in moves],
        "end": end and {"near": landmark(*end[0]), "side": end[1], "metres": end[2]},
    })


EXAMPLES = (
    ("Bank se right lo, phir school ke baad teesra left, 300 metre aage park ke peeche",
     _steps(["bank"], [("right", [], None, None), ("left", ["school"], 3, None)],
            (["park"], "behind", 300))),
    ("Corner House se seedha 200 metre, phir left, aur church ke baad right",
     _steps([None, "Corner House"],
            [("straight", [], None, 200), ("left", [], None, None), ("right", ["church"], None, None)],
            None)),
)


async def understand(sarvam: Sarvam, said: str) -> Directions:
    """Pass everything said so far, not only the newest phrase."""
    reply = await sarvam.ask_json(INSTRUCTIONS, said, "directions", SCHEMA, EXAMPLES)
    return tidy(Directions.from_dict(reply))


def tidy(directions: Directions) -> Directions:
    """Uses only kinds the map knows, and drops "go straight" when nothing else was said about it."""
    return Directions(
        start=_known(directions.start),
        moves=tuple(replace(m, after=_known(m.after)) for m in directions.moves
                    if m.turn != "straight" or m.after or m.metres),
        end=directions.end and replace(directions.end, near=_known(directions.end.near)),
    )


def _known(landmark: Landmark | None) -> Landmark | None:
    if landmark is None:
        return None
    kind, name = known_kind(landmark.kind), landmark.name
    # 105B sometimes puts a proper name such as "Toit" in the kind, or "medical shop" in the name.
    if known_kind(name):
        kind, name = kind or known_kind(name), None
    return Landmark(kind, name or (None if kind else landmark.kind))
