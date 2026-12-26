"""Tests for finding a spoken landmark, on the real map. No key or network needed."""

import math

import pytest

from thereabouts.areas import AREAS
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
    (Landmark(name="C M H Road"), "CMH Road"),
    (Landmark(name="Chinmaya Mission Hospital Road"), "CMH Road"),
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


@pytest.fixture(scope="module")
def delhi():
    return StreetMap.load(AREAS["lajpat-nagar"])


@pytest.mark.parametrize("said, street", [
    ("Ring Road", "Ring Road"), ("Mahatma Gandhi Marg", "Ring Road"), ("Ring Road", "Lajpat Nagar Flyover"),
    ("BRT", "BRT Road"), ("LLR Marg", "Lala Lajpat Rai Marg"), ("Alankar Cinema Road", "Feroze Gandhi Road"),
])
def test_streets_are_known_by_their_other_names(delhi, said, street):
    found = delhi.find(Landmark(None, said))
    assert max(found[p] for p, here in enumerate(delhi.streets) if street in here and p in found) > 0.95


def test_the_official_name_of_a_street_is_not_used_in_questions(delhi):
    assert not any("Mahatma Gandhi Marg" in here for here in delhi.streets)


@pytest.mark.parametrize("said, name", [
    ("LSR college", "Lady Shri Ram College"), ("Def Col market", "Defence Colony Market"),
    ("defcol market", "Defence Colony Market"), ("GK M Block market", "GK 1 M Block Market"),
    ("GK 1 N Block market", "GK 1 N Block Market"), ("M Block Market", "GK 1 M Block Market"),
])
def test_short_names_in_delhi(delhi, said, name):
    assert share_near(delhi, Landmark(None, said), name) > 0.5


def test_a_gate_of_one_metro_station_is_not_taken_for_another(delhi):
    there = Landmark("metro_station", "Lajpat Nagar metro gate number 2")
    assert share_near(delhi, there, "Kailash Colony Metro Station Gate Number 2") < 0.05
    assert share_near(delhi, there, "Lajpat Nagar (Pink Line)", 250) > 0.4
