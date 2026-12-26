"""The way drawn on the map, and the landmarks that light up during speech. The real map, no network."""

import math

import pytest
from test_engine import PHARMACY, START, town

from thereabouts import server
from thereabouts.areas import AREAS
from thereabouts.bench import RouteMaker
from thereabouts.engine import MapEngine
from thereabouts.spotting import Spotter, spot
from thereabouts.steps import Directions, End, Landmark, Move
from thereabouts.way import _joined, way

METRO = Landmark("metro_station", "Metro")


def drawn(engine, said, sure=True):
    found = way(engine, said, engine.locate(said).best, sure)
    return [engine.map.to_metres(*at) for at in found["line"]], [(m["phrase"], m["name"]) for m in found["landmarks"]]


def test_the_way_turns_after_the_landmark():
    engine = MapEngine(town(START, (-190, -610, PHARMACY)))
    line, landmarks = drawn(engine, Directions(METRO, (Move("left", Landmark("pharmacy")),), End(None, None, 200)))
    assert math.dist(line[0], (-600, -600)) < 1 and math.dist(line[-1], (-200, -400)) < 30
    assert any(math.dist(at, (-200, -600)) < 1 for at in line)          # the corner by the pharmacy
    assert landmarks == [(0, "Metro"), (1, "Apollo")]


@pytest.mark.parametrize("said", [
    Directions(METRO),
    Directions(METRO, (Move("straight"),)),
    Directions(METRO, (Move("straight", metres=400), Move("left")), End(None, None, 100)),
    Directions(METRO, (Move("straight", Landmark("pharmacy")),)),
])
def test_the_line_has_no_jumps_and_never_doubles_back(said):
    line, _ = drawn(MapEngine(town(START, (-190, -610, PHARMACY))), said)
    assert len(line) >= 2 and len(set(line)) == len(line)
    assert max(math.dist(a, b) for a, b in zip(line, line[1:])) < 41


def test_an_unsure_answer_has_no_line_and_only_the_landmarks_that_were_named():
    engine = MapEngine(town(START, (-190, -610, PHARMACY)))
    for landmark, names in ((Landmark("pharmacy"), []), (Landmark(name="Apollo"), [(1, "Apollo")])):
        assert drawn(engine, Directions(METRO, (Move("left", landmark),)), sure=False) == ([], names)


def test_no_line_without_a_start_that_we_know():
    engine = MapEngine(town(START, (-190, -610, PHARMACY)))
    for start in (None, Landmark(name="Zyxgarh Qwopbhai")):
        line, landmarks = drawn(engine, Directions(start, (Move("left", Landmark("pharmacy")),)))
        assert line == [] and landmarks == [(1 if start else 0, "Apollo")]


@pytest.mark.parametrize("key", AREAS)
def test_ways_on_the_real_map_follow_streets_to_the_pin(key):
    engine = server.guide(key).engine
    streets, maker = engine.map, RouteMaker(server.guide(key).engine.map, 3, 0.2)
    for said in [maker.make().directions for _ in range(12)]:
        pin = engine.locate(said).best
        line = _joined(engine.way(said, streets.nearest(pin.lat, pin.lon)))
        assert line[-1] == streets.nearest(pin.lat, pin.lon)
        assert all(b in streets.links[a] for a, b in zip(line, line[1:]))


@pytest.mark.parametrize("said, names", [
    ("Toit se left, phir 100 metre baad right", ["Toit"]),
    ("Metro se seedha aao, medical shop ke baad left, phir temple ke saamne", ["metro_station", "pharmacy", "temple"]),
    ("dawai ki dukaan ke baad teesra right", ["pharmacy"]),
    ("मंदिर से बाएं, फिर बैंक के सामने", ["temple", "bank"]),
    ("haan hello, sun rahe ho? wahan se seedha aa jao", []),
])
def test_landmarks_are_spotted_among_ordinary_words(said, names):
    assert [m.name or m.kind for m in spot(server.guide("indiranagar").engine.map, said)] == names


def test_each_landmark_lights_up_once_and_not_while_it_is_half_said():
    spotter = Spotter(server.guide("indiranagar").engine.map)
    assert spotter.new("Shirdi") == []                  # it may not be finished
    assert [m["name"] for m in spotter.new("Shirdi Sai Baba temple se")] == ["Shirdi Sai Baba Temple"]
    assert spotter.new("Shirdi Sai Baba temple se teesra") == []
    assert spotter.new("शिरडी साईं बाबा टेंपल से तीसरा।") == []         # not every other temple
    [pharmacies] = spotter.new("Shirdi Sai Baba temple se teesra right, pharmacy ke")
    assert pharmacies["name"] is None and len(pharmacies["at"]) > 10
