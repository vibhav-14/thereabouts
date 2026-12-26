"""Works out where directions lead, by following every route that could fit and scoring each one.

A poor match lowers a route's score but never removes it outright, because people misjudge
distances, mix up left and right, and name landmarks that the map does not have.
"""

import math
from collections import defaultdict
from dataclasses import dataclass

from .steps import Directions, End, Landmark, Move
from .streets import Step, StreetMap

STRETCH = 1000          # how far someone may go between two turns, in metres
LAST_STRETCH = 280      # and after the last turn
UNREMARKABLE = 400      # people tend to mention the distance when a stretch is longer than this
FURTHEST = 3000         # when they name a distance, look up to twice as far, within this limit
MISSED = 0.04           # the landmark is not where this route needs it
ELSEWHERE = 0.1         # they start from "a bank", but from one that is not on our map
WRONG_SIDE = 0.03       # they said left but meant right
WRONG_COUNT = 0.08      # they said "second left" but it is the third
LATER_TURN = 0.6        # each side street passed without mention makes a turn less likely
FORGOTTEN = 150         # a landmark counts less the further back it was when the turn comes
KEEP_ROUTES = 2500
SAME_PLACE = 40         # places this close together count as one answer
SHOWN = 0.95            # the share of the total score that the listed spots cover
MAX_SPOTS = 400

Routes = dict[tuple[int, int], float]       # (came from, now at) -> score


@dataclass(frozen=True)
class Spot:
    lat: float
    lon: float
    share: float        # how likely, from 0 to 1


@dataclass(frozen=True)
class Answer:
    spots: tuple[Spot, ...]     # every likely place, best first
    best: Spot | None           # its share covers everything within SAME_PLACE


class MapEngine:
    def __init__(self, streets: StreetMap):
        self.map = streets

    def locate(self, directions: Directions) -> Answer:
        """Works on part of the directions too, so call it again after every phrase."""
        routes = self._begin(directions.start)
        for move in directions.moves:
            routes = _strongest(self._follow(routes, move), KEEP_ROUTES)
        if directions.end:
            places = self._finish(routes, directions.end)
        else:
            places = defaultdict(float)
            for (_, here), score in routes.items():
                places[here] += score
        return self._answer(places)

    def _begin(self, start: Landmark | None) -> Routes:
        """Someone leaving the landmark could set off either way along the street."""
        beside = self.map.find(start)
        if beside is None:      # no usable start, so begin at every junction
            beside = dict.fromkeys(self.map.junctions, 1.0)
        elif not self.map.has_name(start):
            # Shared out over the junctions, so that they cannot drown out the only metro station.
            each = ELSEWHERE / (1 - ELSEWHERE) * sum(beside.values()) / len(self.map.junctions)
            beside = {p: beside.get(p, 0.0) + (each if p in self.map.junctions else 0.0)
                      for p in beside.keys() | self.map.junctions}
        return {(p, q): score for p, score in beside.items() for q in self.map.links[p]}

    def _follow(self, routes: Routes, move: Move) -> Routes:
        beside = self.map.find(move.after)
        if move.turn == "straight" and beside is None and not move.metres:
            return routes       # "seedha jao" on its own rules nothing out
        found: Routes = defaultdict(float)
        for route, score in routes.items():
            for onward, fit in self._next(route, move, beside):
                found[onward] += score * fit
        return found

    def _next(self, route: tuple[int, int], move: Move, beside: dict[int, float] | None):
        """Everywhere one route could be after a move, with how well each fits what was said."""
        walk = self.map.walk(*route, _reach(STRETCH, move.metres))
        if move.turn != "straight":
            yield from self._turn_fits(walk, move, beside)
            return
        for came, here, metres in walk:
            yield (came, here), _distance_fit(move.metres, metres) * _landmark_fit(beside, here)

    def way(self, directions: Directions, to: int) -> list[list[int]]:
        """The likeliest way to a point, as the points passed in each move and then at the end. Empty if none leads there."""
        after = [self._begin(directions.start)]             # the routes after each move
        for move in directions.moves:
            after.append(_strongest(self._follow(after[-1], move), KEEP_ROUTES))
        if directions.end:
            beside = self.map.find(directions.end.near)
            reach = _reach(LAST_STRETCH, directions.end.metres)
            ends = {route: score * fit for route, score in after[-1].items()
                    for _, here, metres in self.map.walk(*route, reach) if here == to
                    for fit in [_landmark_fit(beside, here) * _distance_fit(directions.end.metres, metres)]}
        else:
            reach, ends = math.inf, {route: score for route, score in after[-1].items() if route[1] == to}
        if not ends:
            return []
        at = max(ends, key=ends.get)
        legs = [self._passed(at, to, reach)]
        for move, before in zip(reversed(directions.moves), reversed(after[:-1])):      # back from the pin
            beside = self.map.find(move.after)
            if move.turn == "straight" and beside is None and not move.metres:
                legs.append([at[0]])
                continue
            best, came = 0.0, None
            for route, score in sorted(before.items(), key=lambda item: -item[1]):
                if 1.02 * score <= best:    # no fit is higher, so no later route can do better
                    break
                for onward, fit in self._next(route, move, beside):
                    if onward == at and score * fit > best:
                        best, came = score * fit, route
            if came is None:
                return []
            turned_at = at[1] if move.turn == "straight" else at[0]
            at = came
            legs.append(self._passed(at, turned_at, _reach(STRETCH, move.metres)))
        return legs[::-1]

    def _passed(self, route: tuple[int, int], to: int, reach: float) -> list[int]:
        points = [route[0]]
        for _, here, _ in self.map.walk(*route, min(reach, FURTHEST)):
            points.append(here)
            if here == to:
                break
        return points

    def _turn_fits(self, walk: tuple[Step, ...], move: Move, beside: dict[int, float] | None):
        """Every turn along one walk, with how well it fits what was said."""
        passed = 0                      # side streets so far on the side they said
        # Side streets passed before the landmark -> how well it matched, and where.
        seen: dict[int, tuple[float, float]] = {}
        for came, here, metres in walk:
            if beside is not None and here in beside:
                seen[passed] = max(seen.get(passed, (0.0, 0.0)), (beside[here], metres))
            turns = self.map.turns(came, here)
            if not turns:
                continue
            if any(side == move.turn for side, _ in turns):
                passed += 1
            count = max(passed, 1)
            fit = _count_fit(move.nth, count)
            if beside is not None:
                # "Medical ke baad second left" may count from the shop or from the last turn.
                fit = max([MISSED * fit] + [
                    match * max(_count_fit(move.nth, max(count - before, 1)),
                                fit if move.nth else 0.0)
                    * math.exp(-max(0.0, metres - at - SAME_PLACE) / FORGOTTEN)
                    for before, (match, at) in seen.items()])
            fit *= _distance_fit(move.metres, metres)
            for side, onto in turns:
                yield (here, onto), fit if side == move.turn else fit * WRONG_SIDE

    def _finish(self, routes: Routes, end: End) -> dict[int, float]:
        """"Opposite", "beside" and "behind" are all treated as near the landmark for now."""
        beside = self.map.find(end.near)
        places: dict[int, float] = defaultdict(float)
        reach = _reach(LAST_STRETCH, end.metres)
        for (u, v), score in routes.items():
            for _, here, metres in self.map.walk(u, v, reach):
                places[here] += (score * _landmark_fit(beside, here)
                                 * _distance_fit(end.metres, metres))
        return places

    def _answer(self, places: dict[int, float]) -> Answer:
        total = sum(places.values())
        if not total:
            return Answer((), None)
        ranked = sorted(places.items(), key=lambda item: -item[1])
        shown, covered = [], 0.0
        for point, score in ranked[:MAX_SPOTS]:
            shown.append(self._spot(point, score / total))
            covered += score / total
            if covered >= SHOWN:
                break
        together = {
            point: sum(places.get(q, 0.0) for q in self.map.points_near(point, SAME_PLACE))
            for point, _ in ranked[:150]
        }
        best = max(together, key=together.get)
        return Answer(tuple(shown), self._spot(best, together[best] / total))

    def _spot(self, point: int, share: float) -> Spot:
        return Spot(*self.map.to_lat_lon(*self.map.points[point]), share)


def _strongest(routes: Routes, keep: int) -> Routes:
    if len(routes) <= keep:
        return routes
    return dict(sorted(routes.items(), key=lambda item: -item[1])[:keep])


def _reach(usual: float, said: float | None) -> float:
    return min(max(usual, 2 * (said or 0)), FURTHEST)


def _landmark_fit(beside: dict[int, float] | None, point: int) -> float:
    if beside is None:          # nothing said, or a landmark the map does not know
        return 1.0
    return max(MISSED, beside.get(point, 0.0))


def _count_fit(said: int | None, count: int) -> float:
    if said is None:
        return LATER_TURN ** (count - 1)
    return 1.0 if said == count else WRONG_COUNT


def _distance_fit(said: float | None, metres: float) -> float:
    """People are often out by half, so only a large mismatch counts strongly against a route."""
    if not said or said <= 0:
        return math.exp(-max(0.0, metres - UNREMARKABLE) / 300)
    return math.exp(-0.5 * (math.log(max(metres, 1.0) / said) / 0.4) ** 2) + 0.02
