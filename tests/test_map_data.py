"""Checks the saved map before anything is built on it."""

import json
import math

from thereabouts.fetch_map import CENTRE, KEEP, MAP_FILE, RADIUS_M, STREET_LANDMARKS, trim

MAP = json.loads(MAP_FILE.read_text(encoding="utf-8"))


def metres(a, b):
    east = (a[1] - b[1]) * 111320 * math.cos(math.radians(CENTRE[0]))
    return math.hypot(east, (a[0] - b[0]) * 110540)


def test_map_is_detailed_enough():
    assert len(MAP["roads"]) > 1200
    assert len(MAP["places"]) > 2200
    assert "OpenStreetMap" in MAP["source"] and "ODbL" in MAP["licence"]


def test_every_street_has_known_points():
    for road in MAP["roads"]:
        assert len(road["nodes"]) >= 2
        assert all(str(n) in MAP["nodes"] for n in road["nodes"])


def test_places_are_inside_the_area():
    # Large places such as parks are listed when their edge is inside, so allow some slack.
    far = [p for p in MAP["places"] if metres((p["lat"], p["lon"]), CENTRE) > RADIUS_M + 700]
    assert far == []


def test_known_place_is_there():
    assert any("raghavendra hotel" in p["tags"].get("name", "").lower() for p in MAP["places"])


def test_a_flyover_is_both_a_street_and_a_landmark():
    data = trim({"osm3s": {"timestamp_osm_base": "2026-12-25"}, "elements": [
        {"type": "way", "id": 5, "nodes": [1, 2], "center": {"lat": 12.9, "lon": 77.6},
         "tags": {"highway": "primary", "name": "Old Madras Road", "bridge": "yes"}},
        {"type": "node", "id": 1, "lat": 12.9, "lon": 77.6}, {"type": "node", "id": 2, "lat": 12.91, "lon": 77.6}]})
    assert data["roads"][0]["name"] == "Old Madras Road"
    assert data["places"] == [{"id": "way/5", "lat": 12.9, "lon": 77.6, "tags": {"bridge": "yes"}}]


def test_contact_details_are_dropped():
    raw = {"osm3s": {"timestamp_osm_base": "2026-12-25"}, "elements": [
        {"type": "node", "id": 1, "lat": 12.9, "lon": 77.6, "tags": {
            "name": "Shop", "shop": "tailor", "phone": "000", "email": "a@example.com",
            "contact:whatsapp": "000"}}]}
    assert trim(raw)["places"][0]["tags"] == {"name": "Shop", "shop": "tailor"}
    assert all(set(p["tags"]) <= {*KEEP, *STREET_LANDMARKS} for p in MAP["places"])
