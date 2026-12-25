"""The format shared by both halves: the voice side writes it, the map engine reads it.

"metro se seedha aao, medical shop ke baad left, phir temple ke saamne" becomes
start = a metro station, one left turn after a pharmacy, end = opposite a temple.
"""

from dataclasses import dataclass

TURNS = ("left", "right", "straight")
SIDES = ("opposite", "beside", "behind")


@dataclass(frozen=True)
class Landmark:
    kind: str | None = None        # "pharmacy", "temple"
    name: str | None = None        # "Apollo Pharmacy"


@dataclass(frozen=True)
class Move:
    turn: str
    after: Landmark | None = None
    nth: int | None = None         # 2 for "second left"
    metres: float | None = None


@dataclass(frozen=True)
class End:
    near: Landmark | None = None
    side: str | None = None
    metres: float | None = None


@dataclass(frozen=True)
class Directions:
    start: Landmark | None = None
    moves: tuple[Move, ...] = ()
    end: End | None = None

    @classmethod
    def from_dict(cls, data: dict) -> "Directions":
        end = data["end"]
        return cls(
            start=_landmark(data["start"]),
            moves=tuple(
                Move(_one_of(m["turn"], TURNS), _landmark(m["after"]), m["nth"], m["metres"])
                for m in data["moves"]
            ),
            end=end and End(
                _landmark(end["near"]),
                end["side"] and _one_of(end["side"], SIDES),
                end["metres"],
            ),
        )


def _landmark(data: dict | None) -> Landmark | None:
    if not data or not (data["kind"] or data["name"]):
        return None
    return Landmark(data["kind"], data["name"])


def _one_of(value: str, allowed: tuple[str, ...]) -> str:
    if value not in allowed:
        raise ValueError(f"{value!r} is not one of {', '.join(allowed)}")
    return value


def _object(nullable: bool = False, **fields) -> dict:
    return {
        "type": ["object", "null"] if nullable else "object",
        "properties": fields,
        "required": list(fields),
        "additionalProperties": False,
    }


_TEXT = {"type": ["string", "null"]}
_NUMBER = {"type": ["number", "null"]}
_LANDMARK = _object(nullable=True, kind=_TEXT, name=_TEXT)

# Sent to Sarvam 105B so that its reply always has this shape.
SCHEMA = _object(
    start=_LANDMARK,
    moves={"type": "array", "items": _object(
        turn={"type": "string", "enum": list(TURNS)},
        after=_LANDMARK,
        nth={"type": ["integer", "null"]},
        metres=_NUMBER,
    )},
    end=_object(
        nullable=True,
        near=_LANDMARK,
        side={"type": ["string", "null"], "enum": [*SIDES, None]},
        metres=_NUMBER,
    ),
)
