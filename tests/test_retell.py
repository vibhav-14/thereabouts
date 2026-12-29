"""Directions in another language. Sarvam is replaced, so these run without credits."""

import asyncio

import pytest

from thereabouts.retell import LANGUAGES, in_english, is_safe, retell
from thereabouts.steps import Directions, End, Landmark, Move

KANNADA = LANGUAGES["kannada"]
SAID = Directions(Landmark("temple", "Shirdi Sai Baba Temple"),
                  (Move("right", nth=3), Move("left", Landmark("pharmacy"), metres=200)),
                  End(Landmark("mobile_shop"), "opposite"))
BANK = Landmark("bank", "HDFC Bank")
GOOD = ("Shirdi Sai Baba Temple-ನಿಂದ start ಮಾಡಿ. ಮೂರನೇ right ತಗೊಳ್ಳಿ. 200 metres ಹೋಗಿ. Pharmacy ಆದ್ಮೇಲೆ, left turn ತಗೊಳ್ಳಿ. "
        "ಆ ಜಾಗ ಒಂದು mobile shop ಎದುರು ಇದೆ. ಆ ಜಾಗ HDFC Bank ಹತ್ರ ಇದೆ.")


class Translator:
    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    async def translate(self, text, language):
        self.asked.append(text)
        return self.answers.pop(0)


def test_the_english_is_short_and_complete():
    assert in_english(SAID, BANK).splitlines() == [
        "Start from Shirdi Sai Baba Temple.", "Take the third right.", "Go 200 metres. After a pharmacy, turn left.",
        "The place is opposite a mobile shop.", "The place is near HDFC Bank."]


def test_a_complete_translation_is_safe():
    assert is_safe(GOOD, SAID, BANK, KANNADA)
    assert is_safe(GOOD.replace("right", "ಬಲಕ್ಕೆ").replace("left", "ಎಡಕ್ಕೆ"), SAID, BANK, KANNADA)


@pytest.mark.parametrize("old, new", [
    ("right", "left"), ("left turn", "turn"), ("ಮೂರನೇ", "ಎರಡನೇ"), ("ಮೂರನೇ ", ""), ("200", "20"), ("ಎದುರು", "ಪಕ್ಕ"),
    ("HDFC Bank", "ಬ್ಯಾಂಕ್"), ("Shirdi", "ಶಿರ್ಡಿ"),
])
def test_a_translation_that_lost_or_changed_something_is_not(old, new):
    assert old in GOOD and not is_safe(GOOD.replace(old, new), SAID, BANK, KANNADA)


def test_left_and_right_the_other_way_round_is_caught():
    swapped = GOOD.replace("right", "?").replace("left", "right").replace("?", "left")
    assert not is_safe(swapped, SAID, BANK, KANNADA)


def test_a_turn_word_inside_a_name_does_not_count():
    said = Directions(Landmark(name="Right Aid"), (Move("left"),))
    assert is_safe("Right Aid-ನಿಂದ start ಮಾಡಿ. Left turn ತಗೊಳ್ಳಿ.", said, None, KANNADA)


def test_names_are_hidden_on_the_second_try_and_put_back():
    said = Directions(Landmark(name="Approach to Technology"), (Move("left"),))
    sarvam = Translator("Technology-ಗೆ approach. Left turn ತಗೊಳ್ಳಿ.", "QX1-ನಿಂದ start ಮಾಡಿ. Left turn ತಗೊಳ್ಳಿ.")
    told = asyncio.run(retell(sarvam, said, None, KANNADA))
    assert told == "Approach to Technology-ನಿಂದ start ಮಾಡಿ. Left turn ತಗೊಳ್ಳಿ."
    assert "Technology" not in sarvam.asked[1]


def test_nothing_is_returned_when_no_try_is_safe():
    assert asyncio.run(retell(Translator("ಸರಿ", "ಸರಿ"), SAID, None, KANNADA)) is None
    never = Translator()
    assert asyncio.run(retell(never, Directions(None, (Move("left", nth=9),)), None, KANNADA)) is None
    assert not never.asked
