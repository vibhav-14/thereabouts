"""The way to the pin, for the page to draw: the streets walked and the landmarks passed."""

import math

from .engine import FORGOTTEN, MapEngine, Spot
from .steps import Directions, Landmark
from .streets import HALF_RIGHT, Place, StreetMap


def way(engine: MapEngine, said: Directions, pin: Spot, sure: bool) -> dict:
    """An unsure answer has no line, and only landmarks that were named: we cannot tell which temple was meant."""
    streets = engine.map
    to = streets.nearest(pin.lat, pin.lon)
    legs = engine.way(said, to)
    if not legs:
        return {"line": [], "landmarks": []}
    # The landmark of each phrase with the points it could be beside, numbered like the phrases on the page.
    phrases = [(said.start, legs[0][:1])] if said.start else []
    phrases += [(move.after, leg) for move, leg in zip(said.moves, legs)]
    phrases += [(said.end and said.end.near, [to])]
    landmarks = []
    for i, (landmark, points) in enumerate(phrases):
        if landmark and (sure or streets.has_name(landmark)) and (place := _place(streets, landmark, points)):
            landmarks.append({"phrase": i, "name": place.name or landmark.kind.replace("_", " ").capitalize(),
                              "at": _lat_lon(streets, place.x, place.y)})
    starts = streets.find(said.start) or {}
    line = _joined(legs) if sure and starts.get(legs[0][0], 0.0) > HALF_RIGHT else []
    return {"line": [_lat_lon(streets, *streets.points[p]) for p in line], "landmarks": landmarks}


def _place(streets: StreetMap, landmark: Landmark, points: list[int]) -> Place | None:
    """The place that fits best beside the points, preferring the end of them, where the turn is."""
    fits = {i: score for i, score in streets.matches(landmark)[0].items() if score > HALF_RIGHT}
    found, back = {}, 0.0
    for after, point in zip([None, *reversed(points)], reversed(points)):
        back += streets.distance(after, point) if after is not None else 0.0
        for i in streets.around[point]:
            if i in fits:
                found[i] = max(found.get(i, 0.0), fits[i] * streets.beside[i][point] * math.exp(-back / FORGOTTEN))
    return streets.places[max(found, key=found.get)] if found else None


def _joined(legs: list[list[int]]) -> list[int]:
    """One line. A leg starts where the last one ended, or one point before that if there was no turn."""
    line: list[int] = []
    for leg in legs:
        overlap = 2 if len(leg) > 1 and line[-2:] == leg[:2] else 1 if line[-1:] == leg[:1] else 0
        line += leg[overlap:] if len(leg) > 1 or not line else []
    return line


def _lat_lon(streets: StreetMap, x: float, y: float) -> list[float]:
    lat, lon = streets.to_lat_lon(x, y)
    return [round(lat, 6), round(lon, 6)]
