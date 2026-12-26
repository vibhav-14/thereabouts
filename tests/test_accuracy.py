"""The accuracy test on real directions, with a fake 105B. No network, no key."""

import asyncio
import math
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import pytest

from thereabouts.accuracy import (
    ASKED, LAST, OFF_THE_MAP, OURS, START, WAYS, Case, Result, Saved, all_steps, chart, measure, nearest, read, sort_out,
    spot, table,
)
from thereabouts.areas import AREAS
from thereabouts.sarvam import SarvamError
from thereabouts.steps import Directions, End, Landmark, Move
from thereabouts.streets import StreetMap

EXAMPLE = Path(__file__).resolve().parents[1] / "directions" / "example.txt"
CAFETERIA = Case("Methodist Church se left...", 12.96687, 77.64161)


@pytest.fixture(scope="module")
def streets():
    return StreetMap.load()


@pytest.mark.parametrize("text", [
    "12.97941, 77.64063", " (12.97941,77.64063) ",
    # The @ part is the middle of the screen, 280 m from the pin.
    "https://www.google.com/maps/place/Toit/@12.97941,77.63805,17z/data=!3m1!4b1!4m6!8m2!3d12.97941!4d77.64063!16s",
    "https://www.google.com/maps?q=12.97941,77.64063&z=17",
    "https://www.google.com/maps/search/?api=1&query=12.97941%2C77.64063"])
def test_the_real_spot_can_be_written_in_these_ways(text):
    assert spot(text) == (12.97941, 77.64063)


@pytest.mark.parametrize("text, reason", [
    ("https://maps.app.goo.gl/AbCdEf123", "short link"), ("Toit ke paas", "last line"),
    ("https://www.google.com/maps/@12.97941,77.63805,17z", "no pin")])
def test_other_spots_are_refused_with_a_reason(text, reason):
    with pytest.raises(ValueError, match=reason):
        spot(text)


def test_a_file_of_directions(tmp_path):
    file = tmp_path / "first.txt"
    file.write_text("# a note\n\nToit se left,\nphir bank ke baad right\n12.97, 77.64\n\n\n# another\n"
                    "मंदिर से दाएं\n12.98, 77.63", encoding="utf-8-sig")      # Notepad may add this mark
    assert read(file) == [Case("Toit se left, phir bank ke baad right", 12.97, 77.64), Case("मंदिर से दाएं", 12.98, 77.63)]


@pytest.mark.parametrize("text, reason", [
    ("Toit se left\n\n12.97, 77.64\n", "first.txt line 1: this needs two lines"),
    ("Toit se left\n12.97, 77.64\n\nToit se right\nnext to the bank\n", "first.txt line 5: the last line")])
def test_a_mistake_in_the_file_is_reported_with_its_line(tmp_path, text, reason):
    file = tmp_path / "first.txt"
    file.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match=reason):
        read(file)


def test_the_example_file_is_on_our_map(streets):
    cases = read(EXAMPLE)
    assert len(cases) == 2 and all(nearest(streets, case)[1] < 40 for case in cases)


def test_a_spot_with_its_numbers_swapped_is_off_our_map(streets):
    assert nearest(streets, Case("", CAFETERIA.lon, CAFETERIA.lat))[1] > OFF_THE_MAP


def test_the_spot_tells_which_area_it_is(streets, capsys):
    delhi, nowhere = Case("", 28.57331, 77.23046), Case("", 26.91, 75.79, "first.txt line 9")
    maps = {"indiranagar": streets, "lajpat-nagar": StreetMap.load(AREAS["lajpat-nagar"])}
    assert sort_out(maps, [delhi, CAFETERIA, nowhere]) == {"indiranagar": [CAFETERIA], "lajpat-nagar": [delhi]}
    assert "first.txt line 9: left out" in capsys.readouterr().err


class Fake105B:
    def __init__(self):
        self.asked = []

    async def ask_json(self, instructions, said, *_, **options):
        self.asked.append(said)
        if said == "fails":
            raise SarvamError("busy")
        return {"start": {"kind": "bar", "name": "Toit"}, "moves": [], "end": None}


def test_replies_are_kept_but_failures_are_not(tmp_path, capsys):
    fake, file = Fake105B(), tmp_path / "out" / "replies.json"
    cases = [Case(said, 0, 0, said) for said in ("Toit se", "fails")]
    for _ in range(2):          # the second time reads the file again
        steps = asyncio.run(all_steps(Saved(fake, file, gap=0), cases))
        assert steps == [Directions(Landmark("bar", "Toit")), None]
    assert fake.asked == ["Toit se", "fails", "fails"]
    assert "fails: no steps from Sarvam (busy)" in capsys.readouterr().err


def test_measuring_one_direction(streets):
    said = Directions(Landmark("church", "Methodist Church"), (Move("left"), Move("right", Landmark(None, "Wildcraft"))),
                      End(Landmark(None, "King Burger Cafeteria"), "beside"))
    result = measure(streets, CAFETERIA, said)
    assert result.held and result.metres[OURS][0] < 50 and result.metres[LAST][0] < 50 < result.metres[START][0]
    assert all(metres < 50 for metres in result.metres[ASKED])


def test_a_landmark_we_do_not_have_is_not_found_by_searching(streets):
    result = measure(streets, CAFETERIA, Directions(None, (Move("left", Landmark(None, "Zyx Qwop")),)))
    assert result.metres[START] == result.metres[LAST] == [math.inf]


def test_no_steps_counts_against_us(streets):
    result = measure(streets, CAFETERIA, None)
    assert not result.held and all(result.metres[way] == [math.inf] for way in WAYS)


def results():
    good = {START: [900.0], LAST: [math.inf], OURS: [30.0], ASKED: [20.0, 20.0, 20.0, 80.0]}
    bad = {START: [900.0], LAST: [math.inf], OURS: [70.0], ASKED: [20.0, 20.0, 20.0, 20.0]}
    return [Result(good, True, (12.97, 77.64)), Result(bad, False, (12.97, 77.64))]


def test_the_table():
    lines = table(results()).splitlines()
    assert lines[3] == "| Search for the last landmark | not found | 0% | 0% |"
    assert lines[4] == "| Thereabouts | 50 m | 50% | 100% |"
    assert lines[5].endswith("| 20 m | 88% | 100% |")
    assert "2 directions" in lines[7] and "for 50%" in lines[7]


def test_the_chart_has_the_same_numbers():
    picture = ElementTree.fromstring(chart(results()))
    words = [text.text for text in picture.iter("{http://www.w3.org/2000/svg}text")]
    assert "Share of 2 directions where the pin was this close to the real place" in words
    assert [w for w in words if w.endswith("%")] == ["0%", "0%", "50%", "88%", "0%", "0%", "100%", "100%"]
    bars = [path for path in picture.iter("{http://www.w3.org/2000/svg}path") if path.get("fill")]
    assert len(bars) == 4
