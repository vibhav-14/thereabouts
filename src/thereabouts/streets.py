"""The street network: points along every street, how they join, and which places are beside them."""

import json
import math
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache

from .areas import HOME, Area
from .fetch_map import NAMES
from .landmarks import NameIndex, kinds_of, known_kind, plain, split_name
from .steps import Landmark

SPACING = 20            # metres between points, so places in the middle of a long block count too
BESIDE = 45             # how far along the street a place still counts as "beside" you
OFF_STREET = 120        # places further than this from any street are left out
HALF_RIGHT = 0.35       # "Ganesh temple" matched to another temple, when we know no Ganesh temple
OTHERS = 0.005          # the same when we do know one, because it could still be a different one

# Metro lines, built or planned, and platforms are not landmarks
TRACKS = {"subway", "stop", "proposed", "construction"}
SHORTENED = {"bank", "atm", "hospital", "school", "college"}    # State Bank of India is SBI

Step = tuple[int, int, float]       # came from, now at, metres walked


@dataclass(frozen=True)
class Place:
    name: str
    kinds: frozenset[str]
    x: float
    y: float


class StreetMap:
    def __init__(self, data: dict, known_as: Mapping[str, str] | None = None):
        self.centre = data["centre"]
        self._east = 111320 * math.cos(math.radians(self.centre[0]))
        self.points: list[tuple[float, float]] = []             # metres east and north of the centre
        self.links: list[set[int]] = []
        self.streets: list[set[str]] = []                       # names of the streets through a point
        self._known_as = known_as or {}
        self._other_names: dict[str, set[str]] = defaultdict(set)      # street -> what else it is called
        self._add_streets(data)
        self._grid = defaultdict(list)
        for i, (x, y) in enumerate(self.points):
            self._grid[int(x // BESIDE), int(y // BESIDE)].append(i)

        self.places: list[Place] = []
        self.beside: list[dict[int, float]] = []                # place -> points, closest scoring 1
        self.around: list[list[int]] = [[] for _ in self.points]        # point -> places
        names = []
        for raw in data["places"]:
            self._add_place(raw, names)
        self._place_names = NameIndex(names)
        self._street_list = sorted({s for here in self.streets for s in here})
        self._street_names = NameIndex(
            [name for called in (s, *sorted(self._other_names[s])) for name in (called, *_street_initials(called))]
            for s in self._street_list)
        self.junctions = frozenset(p for p, links in enumerate(self.links) if len(links) > 2)
        self.find = lru_cache(maxsize=2000)(self._find)
        self.matches = lru_cache(maxsize=2000)(self._matches)
        self.walk = lru_cache(maxsize=50000)(self._walk)

    @classmethod
    def load(cls, area: Area = HOME) -> "StreetMap":
        return cls(json.loads(area.file.read_text(encoding="utf-8")), area.known_as)

    def to_metres(self, lat: float, lon: float) -> tuple[float, float]:
        return (lon - self.centre[1]) * self._east, (lat - self.centre[0]) * 110540

    def to_lat_lon(self, x: float, y: float) -> tuple[float, float]:
        return self.centre[0] + y / 110540, self.centre[1] + x / self._east

    def distance(self, a: int, b: int) -> float:
        return math.dist(self.points[a], self.points[b])

    # Building the network

    def _add_point(self, xy: tuple[float, float]) -> int:
        self.points.append(xy)
        self.links.append(set())
        self.streets.append(set())
        return len(self.points) - 1

    def _add_streets(self, data: dict) -> None:
        ids: dict[int, int] = {}
        for road in data["roads"]:
            # Questions use the name people know. The one on the map is still understood.
            street = self._known_as.get(road["name"], road["name"])
            if street:
                others = {road["name"], *(road.get("alt_name") or "").split(";")}
                others |= {self._known_as[other] for other in others if other in self._known_as}
                self._other_names[street] |= {other.strip() for other in others} - {street, ""}
            for node in road["nodes"]:
                if node not in ids:
                    ids[node] = self._add_point(self.to_metres(*data["nodes"][str(node)]))
            for a, b in zip(road["nodes"], road["nodes"][1:]):
                if a != b:
                    self._join(ids[a], ids[b], street)

    def _join(self, a: int, b: int, street: str | None) -> None:
        if b in self.links[a]:
            return
        (ax, ay), (bx, by) = self.points[a], self.points[b]
        parts = max(1, math.ceil(math.dist((ax, ay), (bx, by)) / SPACING))
        chain = [a]
        for i in range(1, parts):
            t = i / parts
            chain.append(self._add_point((ax + (bx - ax) * t, ay + (by - ay) * t)))
        chain.append(b)
        for u, v in zip(chain, chain[1:]):
            self.links[u].add(v)
            self.links[v].add(u)
        if street:
            for u in chain:
                self.streets[u].add(street)

    def _add_place(self, raw: dict, names: list[list[str]]) -> None:
        tags = raw["tags"]
        kinds = kinds_of(tags)
        if tags.get("railway") in TRACKS or not (kinds or "name" in tags):
            return
        x, y = self.to_metres(raw["lat"], raw["lon"])
        close = self._points_near(x, y, OFF_STREET + BESIDE)
        nearest = min(close.values(), default=math.inf)
        if nearest > OFF_STREET:
            return
        place = len(self.places)
        name = tags.get("name", "")
        self.places.append(Place(self._known_as.get(name, name), kinds, x, y))
        called = [tags[k] for k in (*NAMES, "brand") if k in tags]
        if name in self._known_as:
            called.append(self._known_as[name])
        if kinds & SHORTENED:
            called += [letters for name in called for letters in _initials(name)]
        names.append(called)
        # Measured from the nearest point, so that a big mall set back from the road still counts.
        self.beside.append({p: math.exp(-((d - nearest) / BESIDE) ** 2)
                            for p, d in close.items() if d - nearest <= BESIDE})
        for point in self.beside[-1]:
            self.around[point].append(place)

    def _points_near(self, x: float, y: float, radius: float) -> dict[int, float]:
        reach = math.ceil(radius / BESIDE)
        gx, gy = int(x // BESIDE), int(y // BESIDE)
        found = {}
        for i in range(gx - reach, gx + reach + 1):
            for j in range(gy - reach, gy + reach + 1):
                for p in self._grid.get((i, j), ()):
                    d = math.dist(self.points[p], (x, y))
                    if d <= radius:
                        found[p] = d
        return found

    # Reading it

    def _find(self, landmark: Landmark | None) -> dict[int, float] | None:
        """Points beside the landmark, scored up to 1. None if the map knows nothing like it."""
        if landmark is None:
            return None
        places, streets = self.matches(landmark)
        points: dict[int, float] = {}
        for point, here in enumerate(self.streets):
            score = max((streets[s] for s in here if s in streets), default=0.0)
            if score:
                points[point] = score
        for place, score in places.items():
            for point, closeness in self.beside[place].items():
                points[point] = max(points.get(point, 0.0), score * closeness)
        return points or None

    def _matches(self, landmark: Landmark) -> tuple[dict[int, float], dict[str, float]]:
        """The places and the streets that the landmark could be, scored up to 1."""
        kind, name = plain(landmark.kind, landmark.name)
        if ordinary := known_kind(name):                # "tea stall" is not a proper name
            kind, name = kind or ordinary, None
        named = self._place_names.find(name) if name else {}
        kinds = {kind}
        if name:                                        # the map may say "temple" where they said "mandir"
            first, ending = split_name(name)
            if ending:
                named = {i: s for i, s in self._place_names.find(first).items()
                         if ending in self.places[i].kinds} | named
                kind = kind or ending
                kinds = {kind, ending}                  # 105B may call an eye hospital an optician
        streets = {self._street_list[i]: s for i, s in self._street_names.find(name).items()} if name else {}
        if any(kind in self.places[i].kinds for i in named):
            # The kind chooses between things that share a name: the metro station called Indiranagar.
            named = {i: s if kind in self.places[i].kinds else s * OTHERS for i, s in named.items()}
            streets = {street: s * OTHERS for street, s in streets.items()}
        rest = 1.0 if not name else OTHERS if named or streets else HALF_RIGHT
        places = {i: rest for i, p in enumerate(self.places) if kinds & p.kinds}
        for i, score in named.items():
            places[i] = max(score, places.get(i, 0.0))
        return places, streets

    def has_name(self, landmark: Landmark) -> bool:
        """False for "a bank", and for a name that the map does not have."""
        _, name = plain(landmark.kind, landmark.name)
        if not name or known_kind(name):
            return False
        first, ending = split_name(name)
        return bool(self._place_names.find(name) or self._street_names.find(name) or ending and any(
            ending in self.places[i].kinds for i in self._place_names.find(first)))

    def points_near(self, point: int, radius: float) -> dict[int, float]:
        """Points within a straight-line distance, with that distance."""
        return self._points_near(*self.points[point], radius)

    def nearest(self, lat: float, lon: float) -> int:
        at = self.to_metres(lat, lon)
        return min(range(len(self.points)), key=lambda p: math.dist(self.points[p], at))

    def bend(self, u: int, v: int, w: int) -> float:
        """Degrees turned when going u, v, w. Right is positive."""
        (ux, uy), (vx, vy), (wx, wy) = self.points[u], self.points[v], self.points[w]
        change = math.atan2(wx - vx, wy - vy) - math.atan2(vx - ux, vy - uy)
        return (math.degrees(change) + 180) % 360 - 180

    def onward(self, u: int, v: int) -> int | None:
        """The next point if you keep following the street, or None where you would have to turn."""
        ways = [w for w in self.links[v] if w != u]
        if not ways:
            return None
        straightest = min(ways, key=lambda w: abs(self.bend(u, v, w)))
        if len(ways) == 1 or abs(self.bend(u, v, straightest)) < 45:
            return straightest
        return None

    def turns(self, u: int, v: int) -> list[tuple[str, int]]:
        """The side streets at v, as (left or right, next point)."""
        if len(self.links[v]) < 3:
            return []
        bends = [(self.bend(u, v, w), w) for w in self.links[v] if w != u]
        return [("right" if b > 0 else "left", w) for b, w in bends if 40 < abs(b) < 150]

    def _walk(self, u: int, v: int, limit: float) -> tuple[Step, ...]:
        """Every point passed when following the street from u through v."""
        steps, metres = [], self.distance(u, v)
        while metres <= limit:
            steps.append((u, v, metres))
            w = self.onward(u, v)
            if w is None:
                break
            metres += self.distance(v, w)
            u, v = v, w
        return tuple(steps)


def _initials(name: str) -> list[str]:
    words = [w for w in name.split() if w.lower() not in ("of", "and", "the")]
    if len(words) < 3 or not all(w.isascii() and w.isalpha() for w in words):
        return []
    letters = "".join(w[0] for w in words)
    # Lady Shri Ram College is LSR
    return [letters, letters[:-1]] if words[-1].lower() == "college" and len(words) > 3 else [letters]


def _street_initials(street: str) -> list[str]:
    """"Chinmaya Mission Hospital Road" is "CMH Road" to everyone who lives there."""
    *words, last = street.split()
    if len(words) >= 2 and all(w.isalpha() for w in words):
        return ["".join(w[0] for w in words) + " " + last]
    return []
