"""Checks the saved maps before anything is built on it."""

import json
import math

import pytest

from thereabouts.areas import AREAS, HOME
from thereabouts.fetch_map import KEEP, RADIUS_M, STREET_LANDMARKS, trim
from thereabouts.streets import TRACKS

MAPS = {key: json.loads(area.file.read_text(encoding="utf-8")) for key, area in AREAS.items()}


@pytest.fixture(params=AREAS)
def key(request):
    return request.param


def metres(a, b):
    east = (a[1] - b[1]) * 111320 * math.cos(math.radians(b[0]))
    return math.hypot(east, (a[0] - b[0]) * 110540)


def test_map_is_detailed_enough(key):
    assert len(MAPS[key]["roads"]) > 1200
    assert len(MAPS[key]["places"]) > 1900
    assert "OpenStreetMap" in MAPS[key]["source"] and "ODbL" in MAPS[key]["licence"]


def test_every_street_has_known_points(key):
    for road in MAPS[key]["roads"]:
        assert len(road["nodes"]) >= 2
        assert all(str(n) in MAPS[key]["nodes"] for n in road["nodes"])


def test_places_are_inside_the_area(key):
    # Large places such as parks are listed when their edge is inside, so allow some slack.
    # Metro lines are longer still, and are not used as landmarks.
    far = [p for p in MAPS[key]["places"] if p["tags"].get("railway") not in TRACKS
           and metres((p["lat"], p["lon"]), AREAS[key].centre) > RADIUS_M + 700]
    assert far == []


@pytest.mark.parametrize("area, place", [("indiranagar", "raghavendra hotel"), ("lajpat-nagar", "defence colony market")])
def test_known_place_is_there(area, place):
    assert any(place in p["tags"].get("name", "").lower() for p in MAPS[area]["places"])


def test_a_flyover_is_both_a_street_and_a_landmark():
    data = trim({"osm3s": {"timestamp_osm_base": "2026-12-25"}, "elements": [
        {"type": "way", "id": 5, "nodes": [1, 2], "center": {"lat": 12.9, "lon": 77.6},
         "tags": {"highway": "primary", "name": "Old Madras Road", "bridge": "yes"}},
        {"type": "node", "id": 1, "lat": 12.9, "lon": 77.6}, {"type": "node", "id": 2, "lat": 12.91, "lon": 77.6}]}, HOME)
    assert data["roads"][0]["name"] == "Old Madras Road"
    assert data["places"] == [{"id": "way/5", "lat": 12.9, "lon": 77.6, "tags": {"bridge": "yes"}}]


def test_a_named_market_is_kept_but_a_colony_is_not():
    data = trim({"osm3s": {"timestamp_osm_base": "2026-12-25"}, "elements": [
        {"type": "way", "id": i, "nodes": [1], "center": {"lat": 28.5, "lon": 77.2}, "tags": {"name": name, "landuse": use}}
        for i, (name, use) in enumerate([
            ("Defence Colony Market", "retail"), ("Defence Colony", "residential"),
            ("M Block Market", "commercial"), ("Lala Lajpat Rai Bhawan", "commercial")])]}, HOME)
    assert {p["tags"]["name"] for p in data["places"]} == {"Defence Colony Market", "M Block Market"}


def test_contact_details_are_dropped():
    raw = {"osm3s": {"timestamp_osm_base": "2026-12-25"}, "elements": [
        {"type": "node", "id": 1, "lat": 12.9, "lon": 77.6, "tags": {
            "name": "Shop", "shop": "tailor", "phone": "000", "email": "a@example.com",
            "contact:whatsapp": "000"}}]}
    assert trim(raw, HOME)["places"][0]["tags"] == {"name": "Shop", "shop": "tailor"}
    assert all(set(p["tags"]) <= {*KEEP, *STREET_LANDMARKS} for data in MAPS.values() for p in data["places"])
