"""Decides which places on the map a spoken landmark could mean.

Kinds are the words people use ("medical shop"), tied to the tags OpenStreetMap uses.
Names are compared by sound, because the same name is spelled many ways in English letters.
"""

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from difflib import SequenceMatcher
from functools import lru_cache

KINDS: dict[str, dict[str, set[str]]] = {
    "temple": {"religion": {"hindu", "jain", "buddhist"}},
    "mosque": {"religion": {"muslim"}},
    "church": {"religion": {"christian"}},
    "gurudwara": {"religion": {"sikh"}},
    "place_of_worship": {"amenity": {"place_of_worship"}},
    "traffic_signal": {"highway": {"traffic_signals"}},
    "bus_stop": {"highway": {"bus_stop"}, "amenity": {"bus_station"}},
    "metro_station": {"railway": {"station", "subway_entrance"}},
    "petrol_pump": {"amenity": {"fuel"}},
    "pharmacy": {"amenity": {"pharmacy"}, "healthcare": {"pharmacy"}, "shop": {"chemist"}},
    "hospital": {"amenity": {"hospital"}, "healthcare": {"hospital"}},
    "clinic": {"amenity": {"clinic", "doctors", "dentist"},
               "healthcare": {"clinic", "doctor", "dentist"}},
    "bank": {"amenity": {"bank"}},
    "atm": {"amenity": {"atm"}},
    "school": {"amenity": {"school", "kindergarten"}},
    "college": {"amenity": {"college", "university"}},
    "library": {"amenity": {"library"}},
    "police_station": {"amenity": {"police"}},
    "post_office": {"amenity": {"post_office"}},
    "cinema": {"amenity": {"cinema", "theatre"}},
    "market": {"amenity": {"marketplace"}},
    "community_hall": {"amenity": {"community_centre", "events_venue"}},
    "restaurant": {"amenity": {"restaurant", "fast_food", "food_court"}},
    # In south India "hotel" often means a place to eat.
    "hotel": {"tourism": {"hotel", "hostel", "guest_house"}, "amenity": {"restaurant"}},
    "cafe": {"amenity": {"cafe"}, "shop": {"coffee", "tea"}},
    "bar": {"amenity": {"bar", "pub"}},
    "bakery": {"shop": {"bakery", "pastry"}},
    "sweet_shop": {"shop": {"confectionery", "pastry"}},
    "ice_cream_shop": {"amenity": {"ice_cream"}, "shop": {"ice_cream"}},
    "grocery_shop": {"shop": {"convenience", "supermarket", "general", "grocery"}},
    "supermarket": {"shop": {"supermarket"}},
    "vegetable_shop": {"shop": {"greengrocer"}},
    "meat_shop": {"shop": {"butcher", "seafood"}},
    "wine_shop": {"shop": {"alcohol", "wine"}},
    "mall": {"shop": {"mall", "department_store"}},
    "clothes_shop": {"shop": {"clothes", "boutique", "fabric"}},
    "shoe_shop": {"shop": {"shoes"}},
    "jewellery_shop": {"shop": {"jewelry"}},
    "mobile_shop": {"shop": {"mobile_phone"}},
    "electronics_shop": {"shop": {"electronics", "computer", "appliance"}},
    "furniture_shop": {"shop": {"furniture"}},
    "hardware_shop": {"shop": {"hardware", "doityourself", "paint", "electrical"}},
    "book_shop": {"shop": {"books", "stationery"}},
    "salon": {"shop": {"beauty", "hairdresser"}, "amenity": {"spa"}},
    "tailor": {"shop": {"tailor"}},
    "bike_shop": {"shop": {"motorcycle", "motorcycle_repair", "bicycle"}},
    "gym": {"leisure": {"fitness_centre"}},
    "park": {"leisure": {"park", "garden"}},
    "playground": {"leisure": {"playground", "pitch"}},
}

ALIASES = {
    "mandir": "temple", "masjid": "mosque", "gurdwara": "gurudwara",
    "signal": "traffic_signal", "traffic_light": "traffic_signal", "bus_stand": "bus_stop",
    "metro": "metro_station", "subway_station": "metro_station", "railway_station": "metro_station",
    "petrol_station": "petrol_pump", "petrol_bunk": "petrol_pump", "gas_station": "petrol_pump",
    "fuel_station": "petrol_pump", "chemist": "pharmacy", "medical": "pharmacy",
    "medical_shop": "pharmacy", "medical_store": "pharmacy", "drug_store": "pharmacy",
    "dentist": "clinic", "doctor": "clinic", "university": "college", "police": "police_station",
    "theatre": "cinema", "kirana": "grocery_shop", "kirana_shop": "grocery_shop",
    "general_store": "grocery_shop", "grocery_store": "grocery_shop", "coffee_shop": "cafe",
    "tea_shop": "cafe", "pub": "bar", "butcher": "meat_shop", "liquor_shop": "wine_shop",
    "beauty_parlour": "salon", "barber": "salon", "stationery_shop": "book_shop",
    "shopping_mall": "mall", "marriage_hall": "community_hall", "garden": "park",
}


def kinds_of(tags: dict[str, str]) -> frozenset[str]:
    return frozenset(kind for kind, rules in KINDS.items()
                     if any(tags.get(key) in values for key, values in rules.items()))


def known_kind(word: str | None) -> str | None:
    """Turns the kind we were given into one of KINDS, or None if we have no such kind."""
    word = re.sub(r"[\s-]+", "_", (word or "").strip().lower())
    for form in (word, word.removesuffix("s"), word.replace("_store", "_shop")):
        form = ALIASES.get(form, form)
        if form in KINDS:
            return form
    return None


SPELLINGS = {"rd": "road", "st": "saint", "ft": "feet", "foot": "feet", "opp": "opposite",
             "shri": "sri", "shree": "sri", "sree": "sri"}
# Applied in order. They merge common ways of writing one Indian sound in English letters.
SOUNDS = [(re.compile(a), b) for a, b in (
    (r"ph", "f"), (r"([bcdgjkt])h", r"\1"), (r"sh", "s"), (r"ee|ii|ea", "i"), (r"oo|uu|ou", "u"),
    (r"w", "v"), (r"z", "j"), (r"ck|q", "k"), (r"y$", "i"), (r"(.)\1+", r"\1"), (r"(?<=..)a$", ""),
)]


@lru_cache(maxsize=20000)
def sound_words(text: str) -> tuple[str, ...]:
    """The words of a name, reduced to roughly how they sound. Indian scripts are left as written."""
    text = unicodedata.normalize("NFKD", text.lower())
    text = re.sub("[\u0300-\u036f'\u2019.]", "", text)          # accents, apostrophes, full stops
    # Vowel signs in Indian scripts are marks (M), which \\w would wrongly split on.
    text = "".join(c if unicodedata.category(c)[0] in "LNM" else " " for c in text)
    words = []
    for word in text.split():
        word = SPELLINGS.get(word, word)
        number = re.fullmatch(r"(\d+)(st|nd|rd|th)?", word)
        if number:
            word = number[1]
        elif word.isascii() and word.isalpha():
            for pattern, sound in SOUNDS:
                word = pattern.sub(sound, word)
        words.append(word)
    return tuple(words)


def _joined(words: tuple[str, ...]) -> list[tuple[str, ...]]:
    """The words as given, then with each neighbouring pair joined: "indira nagar", "indiranagar"."""
    return [words] + [
        (*words[:i], words[i] + words[i + 1], *words[i + 2:])
        for i in range(len(words) - 1) if words[i].isalpha() and words[i + 1].isalpha()
    ]


class NameIndex:
    """Finds which of a fixed list of things a heard name could be."""

    GOOD_WORD = 0.8         # how alike two words must be
    GOOD_NAME = 0.75        # how much of what was heard must be found in the name

    def __init__(self, names: Iterable[Iterable[str]]):
        """names[i] holds every known name of thing i."""
        self.names = [[words for option in options for words in _joined(sound_words(option)) if words]
                      for options in names]
        self.holders: dict[str, set[int]] = {}
        for i, options in enumerate(self.names):
            for word in {w for words in options for w in words}:
                self.holders.setdefault(word, set()).add(i)
        self.counts = Counter({w: len(h) for w, h in self.holders.items()})

    def _weight(self, word: str) -> float:
        """Rare words say more: "Apollo" matters more than "Pharmacy"."""
        return math.log((len(self.names) + 1) / (self.counts[word] + 0.5)) + 0.1

    def _alike(self, heard: str) -> dict[str, float]:
        if not heard.isalpha() or len(heard) < 3:               # numbers must match exactly
            return {heard: 1.0} if heard in self.holders else {}
        found = {}
        matcher = SequenceMatcher(b=heard, autojunk=False)
        for word in self.holders:
            if abs(len(word) - len(heard)) > 3 or not word.isalpha():
                continue
            matcher.set_seq1(word)
            if matcher.real_quick_ratio() >= self.GOOD_WORD and matcher.quick_ratio() >= self.GOOD_WORD:
                ratio = matcher.ratio()
                if ratio >= self.GOOD_WORD:
                    found[word] = ratio
        return found

    def find(self, heard: str) -> dict[int, float]:
        """Things whose name fits, with a score from GOOD_NAME to 1."""
        found: dict[int, float] = {}
        for words in _joined(sound_words(heard)):
            if words:
                for i, score in self._find(words).items():
                    found[i] = max(score, found.get(i, 0.0))
        return found

    def _find(self, words: tuple[str, ...]) -> dict[int, float]:
        weights = [self._weight(w) for w in words]
        alike = [self._alike(w) for w in words]
        near = {i for matches in alike for w in matches for i in self.holders[w]}
        found = {}
        for i in near:
            best = max(
                sum(weight * max((m.get(w, 0.0) for w in name), default=0.0)
                    for weight, m in zip(weights, alike))
                for name in self.names[i]
            ) / sum(weights)
            if best >= self.GOOD_NAME:
                found[i] = min(best, 1.0)
        return found
