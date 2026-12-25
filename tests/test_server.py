"""The web server with a fake 105B and the real map. No network, no key."""

import math

import pytest
from fastapi.testclient import TestClient

from thereabouts import server
from thereabouts.engine import MapEngine
from thereabouts.sarvam import SarvamError
from thereabouts.steps import Directions, End, Landmark, Move
from thereabouts.streets import StreetMap

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


@pytest.fixture(scope="module")
def engine():
    return MapEngine(StreetMap.load())


@pytest.fixture
def page(monkeypatch):
    """A client, and a function that sets what 105B answers."""
    def answers(result):
        async def fake(_, said):
            if isinstance(result, Exception):
                raise result
            return result
        monkeypatch.setattr(server, "to_steps", fake)

    monkeypatch.setattr(server.Sarvam, "from_env", classmethod(lambda cls: cls("test-key")))
    with TestClient(server.app) as client:
        yield client, answers


def test_start_has_a_dot_on_every_junction(page):
    body = page[0].get("/api/start").json()
    assert len(body["dots"]) > 1000 and len(body["examples"]) == 3


def test_each_phrase_gets_its_own_answer(page):
    client, answers = page
    answers(Directions(Landmark("bar", "Toit"), (Move("left", Landmark("pharmacy"), 2),),
                       End(Landmark("temple"), "opposite")))
    stages = client.post("/api/locate", json={"text": "Toit se..."}).json()["stages"]
    assert [s["phrase"] for s in stages] == ["From Toit", "Second left after a pharmacy", "Opposite a temple"]
    assert all(s["known"] and s["best"] and s["radius"] >= server.SMALLEST_CIRCLE for s in stages)


def test_a_landmark_missing_from_the_map_is_marked(page):
    client, answers = page
    answers(Directions(Landmark("bar", "Toit"), (Move("left", Landmark(None, "Zyxgarh Qwop")),)))
    stages = client.post("/api/locate", json={"text": "Toit se..."}).json()["stages"]
    assert [s["known"] for s in stages] == [True, False]


@pytest.mark.parametrize("result, status", [(Directions(), 422), (SarvamError("test-key secret"), 502)])
def test_problems_are_explained_without_details(page, result, status):
    client, answers = page
    answers(result)
    reply = client.post("/api/locate", json={"text": "hello there"})
    assert reply.status_code == status and "secret" not in reply.text


def test_empty_and_very_long_directions_are_refused(page):
    for text in ("", "x" * 401):
        assert page[0].post("/api/locate", json={"text": text}).status_code == 422


def test_a_named_place_is_not_drowned_out_by_others_of_its_kind(engine):
    said = Directions(Landmark("bar", "Toit"))
    toit = next(p for p in engine.map.places if p.name == "Toit")
    answer = engine.locate(server.sharpen(engine.map, said))
    pin = engine.map.to_metres(answer.best.lat, answer.best.lon)
    assert math.dist(pin, (toit.x, toit.y)) < 100
    assert server.circle(engine.map, answer) < 150 < server.circle(engine.map, engine.locate(said))


@pytest.mark.parametrize("kind", ["metro_station", "police_station"])
def test_a_kind_chooses_between_places_that_share_a_name(engine, kind):
    start = server.sharpen(engine.map, Directions(Landmark(kind, "Indiranagar"))).start
    found = [engine.map.places[i].name for i in engine.map._place_names.find(start.name)]
    assert found and all(name.endswith(kind.replace("_", " ").title()) for name in found)


def test_sharpen_leaves_unnamed_and_unknown_landmarks_alone(engine):
    said = Directions(Landmark("temple"), (Move("left", Landmark("temple", "Zyxgarh Qwop")),))
    assert server.sharpen(engine.map, said) == said
