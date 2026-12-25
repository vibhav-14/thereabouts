import pytest

from thereabouts.landmarks import NameIndex, kinds_of, known_kind


@pytest.mark.parametrize("said, kind", [
    ("medical shop", "pharmacy"), ("Petrol Bunk", "petrol_pump"), ("mandir", "temple"),
    ("signal", "traffic_signal"), ("temples", "temple"), ("kirana store", "grocery_shop"),
    ("metro_station", "metro_station"), ("spaceship", None), (None, None),
])
def test_everyday_words_become_map_kinds(said, kind):
    assert known_kind(said) == kind


def test_kinds_come_from_map_tags():
    assert kinds_of({"amenity": "place_of_worship", "religion": "hindu"}) == {
        "temple", "place_of_worship"}


@pytest.mark.parametrize("heard, name", [
    ("Apolo Farmacy", "Apollo Pharmacy"),
    ("Shree Krishna Bhawan", "Sri Krishna Bhavan"),
    ("Indira Nagar", "Indiranagar"),
    ("Indiranagar", "Indira Nagar"),
    ("80 ft road", "80 Feet Road"),
    ("ಇಂದಿರಾನಗರ", "ಇಂದಿರಾನಗರ"),
])
def test_same_name_spelled_differently(heard, name):
    assert 0 in NameIndex([[name], ["Something Else"], ["Third Place"]]).find(heard)


@pytest.mark.parametrize("heard, name", [
    ("12th Main Road", "13th Main Road"),
    ("Apollo Pharmacy", "Medplus Pharmacy"),
])
def test_different_places_are_kept_apart(heard, name):
    assert NameIndex([[name], ["Apollo Clinic"], ["City Pharmacy"], ["1st Cross"]]).find(heard).get(0) is None


def test_blank_name_matches_nothing():
    assert NameIndex([["Apollo"]]).find(" ... ") == {}
