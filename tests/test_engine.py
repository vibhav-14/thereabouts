"""A small made-up town for the rules, then the real map."""

import math
from statistics import median

import pytest

from thereabouts.bench import errors
from thereabouts.engine import MapEngine
from thereabouts.steps import Directions, End, Landmark, Move
from thereabouts.streets import StreetMap

def street_map(streets, *places):
    """Streets are lists of (x, y) corners in metres. Places are (x, y, tags)."""
    def lat_lon(x, y):
        return y / 110540, x / 111320

    corners = {xy: i for i, xy in enumerate(dict.fromkeys(xy for s in streets for xy in s))}
    return StreetMap({
        "centre": [0, 0],
        "nodes": {str(i): lat_lon(*xy) for xy, i in corners.items()},
        "roads": [{"id": i, "name": f"Street {i}", "nodes": [corners[xy] for xy in s]}
                  for i, s in enumerate(streets)],
        "places": [dict(zip(("lat", "lon"), lat_lon(x, y)), tags=tags) for x, y, tags in places],
    })


def town(*places):
    """Seven streets each way, 200 m apart, with (0, 0) in the middle."""
    line = range(-600, 601, 200)
    return street_map([[(x, y) for y in line] for x in line] + [[(x, y) for x in line] for y in line],
                      *places)


PHARMACY = {"name": "Apollo", "amenity": "pharmacy"}
# In the south-west corner, so the only way to have streets on the left is to walk east.
START = (-600, -610, {"name": "Metro", "railway": "station"})


def metres_off(streets, directions, x, y):
    best = MapEngine(streets).locate(directions).best
    return math.dist(streets.to_metres(best.lat, best.lon), (x, y))


def test_place_in_the_middle_of_a_long_block_is_found():
    streets = town((100, 10, PHARMACY))
    beside = streets.find(Landmark("pharmacy"))
    closest = max(beside, key=beside.get)
    assert math.dist(streets.points[closest], (100, 0)) < 15


def test_right_is_right():
    streets = town()
    at = {(round(x), round(y)): i for i, (x, y) in enumerate(streets.points)}
    going_north = streets.turns(at[0, -20], at[0, 0])
    assert {side: streets.points[p][0] > 0 for side, p in going_north} == {"right": True, "left": False}


def test_left_after_the_pharmacy():
    streets = town(START, (-300, -590, PHARMACY))
    said = Directions(Landmark("metro_station"), (Move("left", Landmark("pharmacy")),),
                      End(None, None, 100))
    assert metres_off(streets, said, -200, -500) < 40


def test_second_left():
    said = Directions(Landmark("metro_station"), (Move("left", nth=2),), End(None, None, 100))
    assert metres_off(town(START), said, -200, -500) < 40


@pytest.mark.parametrize("guess", [None, 400, 800, 1500])
def test_a_long_walk_is_found_even_with_a_bad_guess_at_the_distance(guess):
    streets = town(START, (100, -590, PHARMACY))       # the turn is really 800 m away
    said = Directions(Landmark("metro_station"), (Move("left", Landmark("pharmacy"), metres=guess),),
                      End(None, None, 100))
    assert metres_off(streets, said, 200, -500) < 40


def test_landmark_far_behind_counts_less_than_one_just_passed():
    # Both ways, the first left is 400 m off and after a pharmacy. Going west it is just after it.
    streets = street_map(
        [[(-600, 0), (-400, 0), (0, 0), (400, 0), (600, 0)], [(-400, 0), (-400, -200)],
         [(400, 0), (400, 200)]],
        (0, 5, {"name": "Metro", "railway": "station"}), (-370, 5, PHARMACY), (90, 5, PHARMACY))
    said = Directions(Landmark("metro_station"), (Move("left", Landmark("pharmacy")),))
    share = {"west": 0.0, "east": 0.0}
    for spot in MapEngine(streets).locate(said).spots:
        share["west" if streets.to_metres(spot.lat, spot.lon)[0] < 0 else "east"] += spot.share
    assert share["west"] > 2 * share["east"]


def test_unknown_landmark_is_ignored():
    streets = town(START)
    moves = [Move("left", after, nth=2) for after in (None, Landmark("spaceship", "Zyx Qwop"))]
    plain, with_unknown = (
        MapEngine(streets).locate(Directions(Landmark("metro_station"), (m,))) for m in moves)
    assert plain == with_unknown


def test_a_bank_we_have_may_not_be_the_bank_they_mean():
    """The only bank on the map is too far from the pharmacy for this route."""
    bank = (-600, -610, {"name": "Canara Bank", "amenity": "bank"})
    streets = town(bank, (300, 590, PHARMACY))

    def near_the_pharmacy(start):
        spots = MapEngine(streets).locate(Directions(start, (Move("left", Landmark("pharmacy")),))).spots
        return sum(s.share for s in spots if math.dist(streets.to_metres(s.lat, s.lon), (300, 600)) < 350)

    # Unlikely, but not ruled out. It is ruled out when they name the bank that we have.
    assert near_the_pharmacy(Landmark("bank")) > 0.03
    assert near_the_pharmacy(Landmark("bank", "Zyx Qwop")) > 0.03
    assert near_the_pharmacy(Landmark("bank", "Canara")) == 0


def test_a_shop_called_ganesh_is_not_the_ganesh_temple():
    streets = town((100, 10, {"name": "Ganesh Jewellers", "shop": "jewelry"}),
                   (-300, 10, {"name": "Sri Ganesha", "amenity": "place_of_worship",
                               "religion": "hindu"}))
    assert metres_off(streets, Directions(Landmark("temple", "Ganesh")), -300, 0) < 40


def test_each_phrase_can_be_added_as_it_is_heard():
    streets = town(START, (-300, -590, PHARMACY))
    engine = MapEngine(streets)
    nothing = engine.locate(Directions())
    assert len(nothing.spots) > 40
    for answer in (nothing, engine.locate(Directions(Landmark("metro_station")))):
        shares = [s.share for s in answer.spots]
        assert shares == sorted(shares, reverse=True) and sum(shares) <= 1.0001
        assert 0 < answer.best.share <= 1.0001


@pytest.fixture(scope="module")
def indiranagar():
    return StreetMap.load()


@pytest.mark.parametrize("place, street", [     # streets taken from each place's own address
    ("Anjappar Chettinad Restaurant", "100 Feet Road"),
    ("Pizza Hut", "Chinmaya Mission Hospital Road"),
    ("On The Jungle Floor", "12th Main Road"),
    ("Wanley Restaurant", "Sri Krishna Temple Road"),
])
def test_known_places_are_on_the_right_street(indiranagar, place, street):
    here = [i for i, p in enumerate(indiranagar.places) if p.name == place]
    assert any(street in indiranagar.streets[point] for i in here for point in indiranagar.beside[i])


def test_streets_are_known_by_their_initials(indiranagar):
    points = indiranagar.find(Landmark(name="CMH Road"))
    on_it = [p for p in points if "Chinmaya Mission Hospital Road" in indiranagar.streets[p]]
    assert len(on_it) > 50


def test_engine_beats_searching_for_the_start():
    found = errors(seed=5, routes=30, missing=0.2)
    assert median(engine for engine, _ in found) < 80 < median(start for _, start in found)
