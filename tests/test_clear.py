"""Whether the words alone lead to the pin, and which landmark would help. The real map, no network."""

import pytest

from thereabouts import server
from thereabouts.areas import AREAS
from thereabouts.bench import RouteMaker
from thereabouts.clear import CLEAR, HELPS, check, in_sight, with_landmark
from thereabouts.steps import Directions, Landmark, Move


@pytest.fixture(scope="module")
def here():
    return server.guide("indiranagar")


def test_a_named_place_is_clear_but_not_for_a_pin_far_from_it(here):
    said = Directions(Landmark(name="Toit"))
    best = here.engine.locate(said).best
    found = check(here.engine, here.questions, said, (best.lat, best.lon))
    assert found.clear and found.add is None
    assert not check(here.engine, here.questions, said, (best.lat + 0.01, best.lon)).clear


def test_any_temple_fits_many_places(here):
    said = Directions(Landmark("temple"), (Move("left"),))
    best = here.engine.locate(said).best
    found = check(here.engine, here.questions, said, (best.lat, best.lon))
    assert not found.clear and found.places > 2


@pytest.mark.parametrize("key", AREAS)
def test_a_suggestion_is_near_the_pin_and_really_helps(key):
    here, helped = server.guide(key), 0
    streets, maker = here.engine.map, RouteMaker(here.engine.map, 5, 0.2)
    for _ in range(14):
        route = maker.make()
        said, pin = route.directions, streets.to_lat_lon(*streets.points[route.end])
        found = check(here.engine, here.questions, said, pin)
        alone = here.engine.locate(said)
        before = in_sight(here.engine, alone, pin)
        assert found.clear == (before >= CLEAR)
        if found.add:
            helped += 1
            assert found.add in here.questions.ours
            after = in_sight(here.engine, with_landmark(here.engine, here.questions, said, alone, found.add), pin)
            assert after >= before + HELPS
    assert helped >= 3
