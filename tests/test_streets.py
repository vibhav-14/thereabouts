"""Tests for finding a spoken landmark, on the real map. No key or network needed."""

import math

import pytest

from thereabouts.steps import Landmark
from thereabouts.streets import StreetMap


@pytest.fixture(scope="module")
def streets():
    return StreetMap.load()


def share_near(streets, landmark, name, metres=100):
    """How much of the score is around places with this name."""
    found = streets.find(landmark)
    there = [(p.x, p.y) for p in streets.places if p.name == name]
    near = sum(score for point, score in found.items()
               if any(math.dist(streets.points[point], at) < metres for at in there))
    return near / sum(found.values())


@pytest.mark.parametrize("kind, name", [
    ("bar", "Toit"),
    ("restaurant", "Toit"),             # 105B can guess the wrong kind for a name
    ("metro_station", "Indiranagar"),   # many places here have Indiranagar in their name
])
def test_a_name_with_a_kind_is_not_drowned_out(streets, kind, name):
    assert share_near(streets, Landmark(kind, name), name) > 0.5


def test_a_name_we_do_not_know_still_leaves_its_kind(streets):
    temples, unknown = streets.find(Landmark("temple")), streets.find(Landmark("temple", "Zyxgarh Qwop"))
    assert temples.keys() == unknown.keys()


@pytest.mark.parametrize("words, kind", [
    ("tea stall", "cafe"), ("statue", "statue"), ("flyover", "flyover"), ("water tank", "water_tank"),
])
def test_ordinary_words_in_place_of_a_name_mean_the_kind(streets, words, kind):
    assert streets.find(Landmark(name=words)) == streets.find(Landmark(kind))


@pytest.mark.parametrize("kind", ["optician", "flyover", "water_tank", "roundabout", "railway_crossing", "laundry"])
def test_the_map_has_these_landmarks(streets, kind):
    assert streets.find(Landmark(kind))


@pytest.mark.parametrize("said, name", [
    (Landmark(name="C M H Road"), "Chinmaya Mission Hospital Road"),
    (Landmark(name="CMH Road"), "Chinmaya Mission Hospital Road"),
])
def test_a_street_by_its_initials(streets, said, name):
    found = streets.find(said)
    right = sum(score for point, score in found.items() if name in streets.streets[point])
    assert right / sum(found.values()) > 0.8


@pytest.mark.parametrize("said, name", [
    ("SBI bank", "State Bank of India"), ("Shirdi Saibaba mandir", "Shirdi Sai Baba Temple"),
    ("Indira nagar metro", "Indiranagar"),
])
def test_the_map_may_use_another_word_for_the_kind(streets, said, name):
    assert share_near(streets, Landmark(name=said), name) > 0.5


@pytest.mark.parametrize("kind", ["metro_station", "police_station"])
def test_a_kind_chooses_between_places_that_share_a_name(streets, kind):
    found = streets.find(Landmark(kind, "Indiranagar"))
    right = {point for place, beside in zip(streets.places, streets.beside) if kind in place.kinds for point in beside}
    assert sum(found[point] for point in right if point in found) / sum(found.values()) > 0.7


def test_an_eye_hospital_called_an_optician_is_still_a_hospital(streets):
    found = streets.find(Landmark("optician", "Zyxgarh eye hospital"))
    assert streets.find(Landmark("hospital")).keys() <= found.keys()


def test_an_unknown_medical_is_still_a_pharmacy(streets):
    assert streets.find(Landmark(name="Raj Medical")).keys() == streets.find(Landmark("pharmacy")).keys()


def names_found(streets, said):
    return {streets.places[i].name for i, score in streets._place_names.find(said).items() if score > 0.9}


@pytest.mark.parametrize("said, name", [
    ("SBI", "State Bank of India"), ("PNB", "Punjab National Bank"), ("CMH", "Chinmaya Mission Hospital"),
])
def test_well_known_initials(streets, said, name):
    assert name in names_found(streets, said)


def test_initials_are_not_used_for_every_shop(streets):
    assert "Kolkata Famous Chats" not in names_found(streets, "KFC")


def test_shop_says_little_in_a_name(streets):
    found = names_found(streets, "biryani shop")
    assert len(found) > 5 and all("bir" in name.lower() for name in found)


@pytest.mark.parametrize("landmark, known", [
    (Landmark("metro_station", "Indiranagar"), True), (Landmark(None, "CMH Road"), True),
    (Landmark("temple", "Shirdi Sai Baba Temple"), True), (Landmark("bank"), False),
    (Landmark("bank", "Zyx Qwop"), False), (Landmark(None, "tea stall"), False)])
def test_names_the_map_has(streets, landmark, known):
    assert streets.has_name(landmark) is known
