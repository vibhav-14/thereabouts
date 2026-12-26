import pytest

from thereabouts.landmarks import NameIndex, kinds_of, known_kind, plain, split_name


@pytest.mark.parametrize("said, kind", [
    ("medical shop", "pharmacy"), ("Petrol Bunk", "petrol_pump"), ("mandir", "temple"),
    ("signal", "traffic_signal"), ("temples", "temple"), ("kirana store", "grocery_shop"),
    ("metro_station", "metro_station"), ("spaceship", None), (None, None),
    ("dawai ki dukaan", "pharmacy"), ("chai shop", "cafe"), ("tea stall", "cafe"), ("chai ki tapri", "cafe"),
    ("optical shop", "optician"), ("chashme ki dukaan", "optician"), ("cake shop", "bakery"),
    ("bridge", "flyover"), ("paani ki tanki", "water_tank"), ("circle", "roundabout"),
    ("railway phatak", "railway_crossing"), ("xerox shop", "copy_shop"), ("dry cleaners", "laundry"),
    ("puncture shop", "garage"), ("statue", "statue"), ("red light", "traffic_signal"),
    ("lal batti", "traffic_signal"), ("baraat ghar", "community_hall"),
])
def test_everyday_words_become_map_kinds(said, kind):
    assert known_kind(said) == kind


@pytest.mark.parametrize("name, parts", [
    ("SBI bank", ("SBI", "bank")), ("Raj medical shop", ("Raj", "pharmacy")), ("Toit", ("Toit", None)),
    ("Temple", ("Temple", None)), ("Krishna Temple Road", ("Krishna Temple Road", None)),
])
def test_the_kind_at_the_end_of_a_name(name, parts):
    assert split_name(name) == parts


@pytest.mark.parametrize("said, meant", [
    (("metro_station", "Lajpat Nagar metro gate number 2"), ("metro_station", "Lajpat Nagar metro")),
    ((None, "Moolchand Metro Gate No. 1"), (None, "Moolchand Metro")),
    (("metro", "gate 2"), ("metro_station", None)), ((None, "Gate No 5"), (None, "Gate No 5")),
    ((None, "India Gate"), (None, "India Gate")), (("bank", None), ("bank", None)),
])
def test_the_number_of_a_metro_gate_is_left_out(said, meant):
    assert plain(*said) == meant


def test_kinds_come_from_map_tags():
    assert kinds_of({"amenity": "place_of_worship", "religion": "hindu"}) == {
        "temple", "place_of_worship"}


@pytest.mark.parametrize("heard, name", [
    ("Apolo Farmacy", "Apollo Pharmacy"),
    ("Shree Krishna Bhawan", "Sri Krishna Bhavan"),
    ("Indira Nagar", "Indiranagar"),
    ("Indiranagar", "Indira Nagar"),
    ("80 ft road", "80 Feet Road"),
    ("C M H Road", "CMH Road"),
    ("H.D.F.C. Bank", "HDFC Bank"),
    ("GK M Block Market", "Greater Kailash 1 M Block Market"),
    ("Def Col", "Defence Colony"),
    ("D Mart", "DMart"),
    ("H. D. F. C. Bank", "HDFC Bank"),
    ("ಇಂದಿರಾನಗರ", "ಇಂದಿರಾನಗರ"),
])
def test_same_name_spelled_differently(heard, name):
    assert 0 in NameIndex([[name], ["Something Else"], ["Third Place"]]).find(heard)


@pytest.mark.parametrize("heard, name", [
    ("12th Main Road", "13th Main Road"),
    ("Apollo Pharmacy", "Medplus Pharmacy"),
    ("BDA Complex", "Ashwini Complex"),
    ("Raj Medical", "Ramdev Medical"),
    ("KFC", "KC Das"),
    ("Greater Kailash M Block Market", "Greater Kailash 1 N Block Market"),
    ("Kailash Colony Metro Gate 2", "Kailash Colony Metro Gate 1"),
])
def test_different_places_are_kept_apart(heard, name):
    assert NameIndex([[name], ["Apollo Clinic"], ["City Pharmacy"], ["1st Cross"]]).find(heard).get(0) is None


def test_blank_name_matches_nothing():
    assert NameIndex([["Apollo"]]).find(" ... ") == {}
