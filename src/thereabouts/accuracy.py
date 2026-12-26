"""Measures how close the pin lands to the real place, on directions that people gave.

    uv run python -m thereabouts.accuracy directions/first.txt --show
    uv run python -m thereabouts.accuracy directions/first.txt directions/rest.txt --chart docs/accuracy.svg

Write each one as in directions/example.txt: what the person said, then the real spot on the next line.
One file can hold directions from every area we cover. The real spot tells which area each one is in.
--show lists every direction, worst first. Leave it out for directions you want to keep unseen.
Each new sentence is one small request to Sarvam. Replies are kept in out/, so running it again is free.
"""

import argparse
import asyncio
import hashlib
import json
import math
import random
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from html import escape
from pathlib import Path
from statistics import mean, median

import httpx

from .areas import AREAS
from .engine import Answer, MapEngine
from .parse import to_steps
from .questions import Questions, Reply
from .questions_check import CLOSE, answer_for
from .sarvam import Sarvam, SarvamError
from .server import _known, circle, describe, describe_end, describe_move
from .steps import Directions, Landmark
from .streets import StreetMap

REPLIES = Path(__file__).resolve().parents[2] / "out" / "replies.json"
GAP = 1.05              # seconds between requests. Sarvam allows 60 a minute
OFF_THE_MAP = 150       # metres. A spot this far from every street we have is outside our area
PRETEND = 5             # pretend people who answer the questions for each direction

START = "Search for the starting landmark"
LAST = "Search for the last landmark"
OURS = "Thereabouts"
ASKED = "Thereabouts, after its questions*"
WAYS = (START, LAST, OURS, ASKED)
NOTE = "* A pretend person who knows the real place answered the questions, and was sometimes wrong."


@dataclass(frozen=True)
class Case:
    said: str
    lat: float
    lon: float
    source: str = field(default="", compare=False)      # the file and line, for messages


@dataclass(frozen=True)
class Result:
    metres: dict[str, list[float]]      # how far off each way was. Infinite if it found nothing
    held: bool                          # the circle around the first pin held the real place
    pin: tuple[float, float] | None


# Reading the file

_NUMBER = r"(-?\d{1,3}\.\d+)"
_PIN = re.compile(rf"!3d{_NUMBER}!4d{_NUMBER}")
_QUERY = re.compile(rf"[?&](?:q|query|destination)=(?:loc:)?{_NUMBER}(?:,|%2C)\+?{_NUMBER}", re.IGNORECASE)
_PLAIN = re.compile(rf"\(?{_NUMBER}\s*,\s*{_NUMBER}\)?")


def spot(text: str) -> tuple[float, float]:
    """Coordinates, or a long Google Maps link. The @ part of a link is only the middle of the screen."""
    text = text.strip()
    if found := _PIN.findall(text) or _QUERY.findall(text):
        return float(found[-1][0]), float(found[-1][1])
    if plain := _PLAIN.fullmatch(text):
        return float(plain[1]), float(plain[2])
    if "goo.gl" in text:
        raise ValueError("a short link hides the spot. Open it in a browser and copy the long link from the top")
    if text.startswith("http"):
        raise ValueError("this link has no pin. Click the exact spot on the map first, or copy its coordinates")
    raise ValueError("the last line should be the real spot, such as 12.97941, 77.64063")


def read(path: Path) -> list[Case]:
    """Directions are set apart by an empty line. Lines that start with # are notes."""
    cases, block = [], []
    for number, line in enumerate([*path.read_text(encoding="utf-8-sig").splitlines(), ""], 1):
        line = line.strip()
        if line.startswith("#"):
            continue
        if line:
            block.append((number, line))
        elif block:
            *said, (at, last) = block
            source = f"{path.name} line {at}"
            if not said:
                raise ValueError(f"{source}: this needs two lines, what they said and then the real spot")
            try:
                cases.append(Case(" ".join(words for _, words in said), *spot(last), source))
            except ValueError as error:
                raise ValueError(f"{source}: {error}") from None
            block = []
    return cases


def nearest(streets: StreetMap, case: Case) -> tuple[int, float]:
    """The closest point on a street, and how far away it is."""
    here = streets.to_metres(case.lat, case.lon)
    point = min(range(len(streets.points)), key=lambda p: math.dist(streets.points[p], here))
    return point, math.dist(streets.points[point], here)


def sort_out(maps: dict[str, StreetMap], cases: list[Case]) -> dict[str, list[Case]]:
    """The directions in each area. The ones outside every map are left out, and we say so."""
    found = {key: [] for key in maps}
    for case in cases:
        away, key = min((nearest(streets, case)[1], key) for key, streets in maps.items())
        if away <= OFF_THE_MAP:
            found[key].append(case)
        else:
            print(f"{case.source}: left out, because the spot is outside our maps", file=sys.stderr)
    return found


# Sentences to steps

class Saved:
    """Stands in for Sarvam and keeps its replies. A changed instruction counts as a new request."""

    def __init__(self, sarvam: Sarvam, path: Path = REPLIES, gap: float = GAP):
        self.sarvam, self.path, self.gap = sarvam, path, gap
        self.replies = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        self.next = 0.0

    async def ask_json(self, *request, **options) -> dict:
        key = hashlib.sha256(json.dumps([request, options], sort_keys=True).encode()).hexdigest()
        if key not in self.replies:
            wait = max(0.0, self.next - time.monotonic())
            self.next = max(self.next, time.monotonic()) + self.gap
            await asyncio.sleep(wait)
            self.replies[key] = await self.sarvam.ask_json(*request, **options)
            self.path.parent.mkdir(exist_ok=True)
            self.path.write_text(json.dumps(self.replies), encoding="utf-8")
        return self.replies[key]


async def all_steps(sarvam: Sarvam | Saved, cases: list[Case]) -> list[Directions | None]:
    async def one(case: Case) -> Directions | None:
        try:
            return await to_steps(sarvam, case.said)
        except (SarvamError, ValueError, httpx.HTTPError) as error:
            print(f"{case.source}: no steps from Sarvam ({str(error)[:120] or type(error).__name__})", file=sys.stderr)
            return None

    return await asyncio.gather(*(one(case) for case in cases))


# Finding the places

def measure(streets: StreetMap, case: Case, said: Directions | None) -> Result:
    if said is None:
        return Result({way: [math.inf] for way in WAYS}, False, None)
    engine, questions = MapEngine(streets), Questions(streets)
    real = streets.to_metres(case.lat, case.lon)

    def off(answer: Answer) -> float:
        return math.dist(streets.to_metres(answer.best.lat, answer.best.lon), real) if answer.best else math.inf

    def search(landmark: Landmark | None) -> float:
        return off(engine.locate(Directions(landmark))) if streets.find(landmark) else math.inf

    named = [mark for mark in (said.start, *(m.after for m in said.moves), said.end and said.end.near) if mark]
    first = engine.locate(said)
    asked = []
    point, _ = nearest(streets, case)
    for person in range(PRETEND if first.best else 0):
        chance = random.Random(f"{case.said} {person}")
        near, replies, answer = chance.uniform(*CLOSE), (), first
        while about := questions.next(answer, said, replies):
            replies += (Reply(about, answer_for(questions, point, about, near, chance)),)
            answer = questions.narrow(first, replies)
        asked.append(off(answer))
    return Result({START: [search(said.start)], LAST: [search(named[-1] if named else None)],
                   OURS: [off(first)], ASKED: asked or [math.inf]},
                  bool(first.best) and off(first) <= circle(streets, first),
                  first.best and (first.best.lat, first.best.lon))


def measure_all(work: list[tuple[str, Case, Directions | None]]) -> list[Result]:
    maps = {key: StreetMap.load(AREAS[key]) for key in {key for key, *_ in work}}
    return [measure(maps[key], case, said) for key, case, said in work]


# The results

def within(results: list[Result], way: str, limit: float) -> float:
    return mean(mean(m <= limit for m in r.metres[way]) for r in results)


def doubt(results: list[Result]) -> int:
    """How many percentage points a share could be off by, only because there are so few directions."""
    return math.ceil(98 / math.sqrt(len(results)))


def table(results: list[Result]) -> str:
    """In Markdown, ready for the README."""
    lines = ["| | Typical error | Within 50 m | Within 100 m |", "|---|---|---|---|"]
    for way in WAYS:
        typical = median(m for r in results for m in r.metres[way])
        lines.append(f"| {way.replace('*', '\\*')} | {f'{typical:.0f} m' if math.isfinite(typical) else 'not found'} "
                     f"| {within(results, way, 50):.0%} | {within(results, way, 100):.0%} |")
    return "\n".join([
        *lines, "",
        f"{len(results)} directions. With this many, each percentage could be off by up to {doubt(results)} points. "
        f"The circle around the first pin held the real place for {mean(r.held for r in results):.0%}.", "",
        NOTE.replace("*", "\\*")])


INK, QUIET, PAPER = "#191919", "#666666", "#ffffff"
ACCENT, REST, LINE = "#257de0", "#b9b9b9", "#d9d9d9"


def chart(results: list[Result]) -> str:
    """Bars for the share of directions within 50 m and 100 m, as an SVG picture."""
    names, wide, gap, thick, row, top = 262, 190, 62, 20, 38, 104
    bottom = top + row * len(WAYS)
    parts = []

    def text(x: float, y: float, words: str, size: int = 14, colour: str = INK, weight: int = 400) -> None:
        parts.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{colour}" font-weight="{weight}">{escape(words)}</text>')

    text(24, 36, "How close the pin lands", 20, weight=600)
    text(24, 60, f"Share of {len(results)} directions where the pin was this close to the real place", colour=QUIET)
    for i, way in enumerate(WAYS):
        text(24, top + row * i + 24, way, weight=600 if way in (OURS, ASKED) else 400)
    for panel, limit in enumerate((50, 100)):
        left = 24 + names + panel * (wide + gap)
        text(left, top - 8, f"Within {limit} m", weight=600)
        for i, way in enumerate(WAYS):
            share, y = within(results, way, limit), top + row * i + 9
            if share:
                long = max(4.0, share * wide)
                parts.append(f'<path d="M{left} {y}h{long - 4:.1f}q4 0 4 4v{thick - 8}q0 4 -4 4h-{long - 4:.1f}z" '
                             f'fill="{ACCENT if way in (OURS, ASKED) else REST}"/>')
            text(round(left + share * wide + 8, 1), y + 15, f"{share:.0%}")
        parts.append(f'<path d="M{left} {top}V{bottom + 2}" stroke="{LINE}"/>')
    text(24, bottom + 34, f"With {len(results)} directions, each share could be off by up to {doubt(results)} points.", 12, QUIET)
    text(24, bottom + 52, NOTE, 12, QUIET)
    width, height = 24 + names + 2 * wide + gap + 66, bottom + 70
    summary = "; ".join(f"{way.strip('*')}: {within(results, way, 50):.0%} within 50 m, {within(results, way, 100):.0%} "
                        "within 100 m" for way in WAYS)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'role="img" font-family="system-ui, -apple-system, Segoe UI, Roboto, sans-serif">\n'
            f'<title>How close the pin lands</title>\n<desc>{escape(summary)}</desc>\n'
            f'<rect width="100%" height="100%" fill="{PAPER}"/>\n' + "\n".join(parts) + "\n</svg>\n")


def show(streets: StreetMap, case: Case, said: Directions | None, result: Result) -> str:
    metres = result.metres[OURS][0]
    lines = [f"{f'{metres:.0f} m off' if math.isfinite(metres) else 'nothing found'}: {case.said}   ({case.source})"]
    if said:
        parts = [(f"from {describe(said.start)}", Directions(said.start))] if said.start else []
        parts += [(describe_move(move), Directions(said.start, said.moves[:i])) for i, move in enumerate(said.moves, 1)]
        if said.end and (said.end.near or said.end.metres):
            parts.append((describe_end(said.end), said))
        lines.append("    understood: " + ", ".join(
            words + ("" if _known(streets, so_far) else " (not on our map)") for words, so_far in parts))
    if result.pin:
        lines.append(f"    real spot to pin: https://www.google.com/maps/dir/{case.lat},{case.lon}/"
                     f"{result.pin[0]:.5f},{result.pin[1]:.5f}")
    return "\n".join(lines)


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--show", action="store_true", help="list every direction, worst first")
    parser.add_argument("--chart", type=Path, help="also draw the chart, such as docs/accuracy.svg")
    args = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):     # so that Hindi can be saved to a file on Windows
        stream.reconfigure(encoding="utf-8")
    try:
        cases = list(dict.fromkeys(case for path in args.files for case in read(path)))
    except (ValueError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    maps = {key: StreetMap.load(area) for key, area in AREAS.items()}
    inside = [(key, case) for key, here in sort_out(maps, cases).items() for case in here]
    if not inside:
        print("No directions to measure.", file=sys.stderr)
        return 1
    async with Sarvam.from_env() as sarvam:
        steps = await all_steps(Saved(sarvam), [case for _, case in inside])
    work = [(key, case, said) for (key, case), said in zip(inside, steps)]
    workers = min(3, len(work))
    with ProcessPoolExecutor(workers) as pool:
        parts = list(pool.map(measure_all, [work[i::workers] for i in range(workers)]))
    results = [parts[i % workers][i // workers] for i in range(len(work))]
    if args.show:
        for (key, case, said), result in sorted(zip(work, results), key=lambda pair: -pair[1].metres[OURS][0]):
            print(show(maps[key], case, said, result))
        print()
    print(table(results))
    if len(keys := dict.fromkeys(key for key, _ in inside)) > 1:
        for key in keys:
            print(f"\n**{AREAS[key].name}**\n")
            print(table([result for (here, *_), result in zip(work, results) if here == key]))
    if failed := steps.count(None):
        print(f"\n{failed} got no steps from Sarvam and count as not found. Run it again to retry them.")
    if args.chart:
        args.chart.write_text(chart(results), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
