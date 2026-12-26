"""Measures how much closer the pin gets after each question, on the made-up routes from bench.py.

    uv run python -m thereabouts.questions_check --routes 300 --seed 1

The person who answers knows the real place but is not perfect: some shops there are not on our map, some
are gone or go unnoticed, people disagree about how close "near" is, and sometimes they are not sure.
Every number below compares the same routes. Uses no Sarvam credits.
"""

import argparse
import math
import random
from concurrent.futures import ProcessPoolExecutor
from statistics import median

from .areas import AREAS, HOME
from .bench import RouteMaker
from .engine import MapEngine, Spot
from .questions import MOST_QUESTIONS, Questions, Reply
from .server import circle
from .steps import Landmark
from .streets import StreetMap

NOT_SURE = 0.12             # about a kind of place
NOT_SURE_OF_NAME = 0.30     # fewer people know what a place is called
NOT_SURE_OF_STREET = 0.20
UNNOTICED = 0.12            # it is there, but they say no
NOT_ON_MAP = 0.10           # they know of one that the map does not have
SMALL_CIRCLE = 150          # metres. Up to here the page says "It should be here"
CLOSE = (40, 110)           # how far "near" reaches, in metres, differs from person to person


def answer_for(questions: Questions, end: int, about: Landmark, near: float, chance: random.Random) -> bool | None:
    not_sure = NOT_SURE if not about.name else NOT_SURE_OF_NAME if about.kind else NOT_SURE_OF_STREET
    if chance.random() < not_sure:
        return None
    streets = questions.map
    here = streets.points[end]
    if about.name and not about.kind:
        there = questions.is_on(Spot(*streets.to_lat_lon(*here), 1), about)
    else:
        there = any(math.dist(here, (p.x, p.y)) <= near for p in streets.places
                    if (p.name == about.name if about.name else about.kind in p.kinds))
    return chance.random() >= UNNOTICED if there else chance.random() < NOT_ON_MAP


def run(seed: int, routes: int, missing: float, area: str = HOME.key) -> list[tuple[list[float], int, int]]:
    """For each route, metres off after 0, 1, 2 and 3 questions, how many were asked, and the final circle."""
    streets = StreetMap.load(AREAS[area])
    engine, questions = MapEngine(streets), Questions(streets)
    maker, chance = RouteMaker(streets, seed, missing), random.Random(seed + 1)
    found = []
    while len(found) < routes:
        route = maker.make()
        first = answer = engine.locate(route.directions)
        if not first.best:
            continue
        near, replies, off = chance.uniform(*CLOSE), (), []
        for step in range(MOST_QUESTIONS + 1):
            off.append(math.dist(streets.to_metres(answer.best.lat, answer.best.lon), streets.points[route.end]))
            about = questions.next(answer, route.directions, replies)
            if about:
                replies += (Reply(about, answer_for(questions, route.end, about, near, chance)),)
                answer = questions.narrow(first, replies)
        found.append((off, len(replies), circle(streets, answer)))
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--routes", type=int, default=300)
    parser.add_argument("--missing", type=float, default=0.2, help="share of landmarks the map does not have")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--area", choices=AREAS, default=HOME.key)
    args = parser.parse_args()
    workers = 3
    share = [args.routes // workers + (i < args.routes % workers) for i in range(workers)]
    with ProcessPoolExecutor(workers) as pool:
        jobs = [pool.submit(run, args.seed * 1000 + i, n, args.missing, args.area) for i, n in enumerate(share) if n]
        found = [r for job in jobs for r in job.result()]
    asked = [off for off, n, _ in found if n]
    print(f"{len(found)} routes, a question was asked on {len(asked)}, "
          f"{sum(n for _, n, _ in found) / max(1, len(asked)):.1f} questions each")
    for name, rows in (("All routes", [off for off, *_ in found]), ("Routes with a question", asked)):
        print(f"{name:<26}{'median':>9}{'average':>9}{'in 50 m':>9}{'in 100 m':>9}")
        for step in range(MOST_QUESTIONS + 1):
            off = [r[step] for r in rows]
            print(f"  after {step} question{'s' if step != 1 else ' '}      {median(off):>7.0f} m{sum(off) / len(off):>7.0f} m"
                  f"{sum(m <= 50 for m in off) / len(off):>9.0%}{sum(m <= 100 for m in off) / len(off):>9.0%}")
    inside = [(circle, off[-1] <= circle) for off, _, circle in found]
    small = [held for circle, held in inside if circle <= SMALL_CIRCLE]
    print(f"The final circle held the place on {sum(held for _, held in inside) / len(inside):.0%} of routes. "
          f"It was {SMALL_CIRCLE} m or less on {len(small) / len(inside):.0%}, and held the place on "
          f"{sum(small) / max(1, len(small)):.0%} of those.")


if __name__ == "__main__":
    main()
