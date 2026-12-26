"""Measures how far the engine's answer is from the real place, on made-up routes.

    uv run python -m thereabouts.bench --routes 300 --missing 0.2

Each route is a real walk through the streets, described with the mistakes people make: vague or
unknown landmarks, wrong distances and the odd wrong turn. The descriptions come from a program and
skip speech altogether, so expect real people to be harder.
"""

import argparse
import math
import random
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from statistics import median

from .areas import AREAS, HOME
from .engine import MapEngine
from .landmarks import KINDS
from .steps import Directions, End, Landmark, Move
from .streets import Place, StreetMap

SAYS_LANDMARK = 0.7
SAYS_NAME = 0.5             # otherwise only the kind, such as "a temple"
SAYS_COUNT = 0.4
SAYS_DISTANCE = 0.3
MIXES_UP_SIDES = 0.03
DISTANCE_ERROR = 0.35       # typical size of a wrong guess, as a log ratio
JUST_PASSED = 60            # metres back along the street that a landmark still gets mentioned
UNKNOWN = Landmark(name="Zyxgarh Qwopbhai")     # stands for a landmark the map does not have


@dataclass(frozen=True)
class Route:
    start: Place
    directions: Directions
    end: int                # the point where the walk really ends


class RouteMaker:
    def __init__(self, streets: StreetMap, seed: int, missing: float):
        self.map = streets
        self.random = random.Random(seed)
        self.missing = missing
        self.starts = [i for i, p in enumerate(streets.places) if p.name]

    def make(self) -> Route:
        while True:
            route = self._try()
            if route:
                return route

    def _try(self) -> Route | None:
        pick = self.random.choice
        start = pick(self.starts)
        u = max(self.map.beside[start], key=self.map.beside[start].get)
        v = pick(sorted(self.map.links[u]))
        moves = []
        for _ in range(pick((2, 3))):
            walk = self.map.walk(u, v, 450)
            options = [(i, side, w) for i, (a, b, metres) in enumerate(walk) if metres > 25
                       for side, w in self.map.turns(a, b)]
            if not options:
                return None
            at, side, onto = pick(options[:6])
            moves.append(self._describe_turn(walk[:at + 1], side))
            u, v = walk[at][1], onto
        walk = self.map.walk(u, v, 250)
        if not walk:
            return None
        _, end, metres = pick(walk)
        near = self._mention([end])
        guess = self._guess(metres) if near is None or self.random.random() < 0.5 else None
        place = self.map.places[start]
        return Route(place, Directions(Landmark(name=place.name), tuple(moves), End(near, None, guess)), end)

    def _describe_turn(self, walk, side: str) -> Move:
        metres = walk[-1][2]
        after = self._mention([here for _, here, m in walk if metres - m <= JUST_PASSED])
        count = sum(any(s == side for s, _ in self.map.turns(a, b)) for a, b, _ in walk)
        said = {"left": "right", "right": "left"}[side] if self.random.random() < MIXES_UP_SIDES else side
        return Move(said, after,
                    count if count <= 3 and self.random.random() < SAYS_COUNT else None,
                    self._guess(metres) if self.random.random() < SAYS_DISTANCE else None)

    def _mention(self, points: list[int]) -> Landmark | None:
        around = sorted({i for p in points for i in self.map.around[p]})
        if not around or self.random.random() > SAYS_LANDMARK:
            return None
        if self.random.random() < self.missing:
            return UNKNOWN
        place = self.map.places[self.random.choice(around)]
        kinds = [k for k in KINDS if k in place.kinds]
        if place.name and (not kinds or self.random.random() < SAYS_NAME):
            return Landmark(name=place.name)
        return Landmark(kind=self.random.choice(kinds))

    def _guess(self, metres: float) -> float:
        return round(metres * math.exp(self.random.gauss(0, DISTANCE_ERROR)))


def errors(seed: int, routes: int, missing: float, area: str = HOME.key) -> list[tuple[float, float]]:
    """For each route, metres off for the engine and for only searching the starting landmark."""
    streets = StreetMap.load(AREAS[area])
    engine = MapEngine(streets)
    maker = RouteMaker(streets, seed, missing)
    found = []
    for _ in range(routes):
        route = maker.make()
        end = streets.points[route.end]
        by_start = math.dist((route.start.x, route.start.y), end)
        best = engine.locate(route.directions).best
        by_engine = math.dist(streets.to_metres(best.lat, best.lon), end) if best else by_start
        found.append((by_engine, by_start))
    return found


def summary(name: str, metres: list[float]) -> str:
    within = " ".join(f"{sum(m <= limit for m in metres) / len(metres):>8.0%}" for limit in (50, 100))
    return f"{name:<28}{median(metres):>8.0f} m {within}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--routes", type=int, default=300)
    parser.add_argument("--missing", type=float, default=0.2,
                        help="share of landmarks the map does not have")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--area", choices=AREAS, default=HOME.key)
    args = parser.parse_args()

    workers = 3
    share = [args.routes // workers + (i < args.routes % workers) for i in range(workers)]
    with ProcessPoolExecutor(workers) as pool:
        jobs = [pool.submit(errors, args.seed * 1000 + i, n, args.missing, args.area)
                for i, n in enumerate(share) if n]
        found = [pair for job in jobs for pair in job.result()]
    print(f"{len(found)} routes, {args.missing:.0%} of landmarks missing from the map")
    print(f"{'':<28}{'median':>10} {'in 50 m':>8} {'in 100 m':>8}")
    print(summary("Starting landmark only", [start for _, start in found]))
    print(summary("Map engine", [engine for engine, _ in found]))


if __name__ == "__main__":
    main()
