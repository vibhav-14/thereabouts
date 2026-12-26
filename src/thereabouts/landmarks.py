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
from itertools import groupby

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
    "market": {"amenity": {"marketplace"}, "landuse": {"retail", "commercial"}},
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
    "optician": {"shop": {"optician"}},
    "garage": {"shop": {"car_repair", "tyres", "motorcycle_repair", "car_parts"}},
    "lab": {"healthcare": {"laboratory"}},
}
# The kinds 105B chooses from. We keep its list short. It does not need the ones below, because it writes
# "water tank" or "gift shop" as the name, which known_kind understands.
TOLD = tuple(KINDS)
KINDS |= {
    "laundry": {"shop": {"laundry", "dry_cleaning"}},
    "car_showroom": {"shop": {"car"}},
    "copy_shop": {"shop": {"copyshop"}},
    "gift_shop": {"shop": {"gift"}},
    "watch_shop": {"shop": {"watches"}},
    "sports_shop": {"shop": {"sports"}},
    "pet_shop": {"shop": {"pet"}},
    "milk_shop": {"shop": {"dairy"}},
    "juice_shop": {"shop": {"beverages"}, "amenity": {"juice_bar"}},
    "travel_agency": {"shop": {"travel_agency"}, "office": {"travel_agent"}},
    "flyover": {"bridge": {"yes", "viaduct"}},
    "water_tank": {"man_made": {"water_tower"}},
    "roundabout": {"junction": {"roundabout", "circular"}, "highway": {"mini_roundabout"}},
    "railway_crossing": {"railway": {"level_crossing"}},
    "statue": {"historic": {"memorial", "monument"}},
}

ALIASES = {
    "mandir": "temple", "masjid": "mosque", "gurdwara": "gurudwara",
    "signal": "traffic_signal", "traffic_light": "traffic_signal", "red_light": "traffic_signal",
    "redlight": "traffic_signal", "lal_batti": "traffic_signal", "bus_stand": "bus_stop",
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
    "devasthana": "temple", "devasthanam": "temple", "kovil": "temple", "koil": "temple", "dargah": "mosque",
    "dawai_shop": "pharmacy", "dava_shop": "pharmacy", "dawa_shop": "pharmacy", "medicine_shop": "pharmacy",
    "dawakhana": "pharmacy", "aspatal": "hospital", "nursing_home": "hospital",
    "dental_clinic": "clinic", "diagnostic_shop": "lab", "diagnostic_lab": "lab", "laboratory": "lab",
    "atm_machine": "atm", "thana": "police_station", "dak_ghar": "post_office", "preschool": "school",
    "play_school": "school", "nursery_school": "school", "bazaar": "market", "bazar": "market",
    "barat_ghar": "community_hall", "baraat_ghar": "community_hall", "function_hall": "community_hall", "wedding_hall": "community_hall", "choultry": "community_hall",
    "kalyana_mantapa": "community_hall", "kalyana_mandapa": "community_hall",
    "dhaba": "restaurant", "darshini": "restaurant", "mess": "restaurant", "canteen": "restaurant",
    "eatery": "restaurant", "guest_house": "hotel", "chai_shop": "cafe", "tapri": "cafe", "chai_tapri": "cafe",
    "cake_shop": "bakery", "mithai_shop": "sweet_shop", "kirane_shop": "grocery_shop",
    "provision_shop": "grocery_shop", "provisions_shop": "grocery_shop", "super_market": "supermarket",
    "sabzi_shop": "vegetable_shop", "sabji_shop": "vegetable_shop", "fruit_shop": "vegetable_shop",
    "chicken_shop": "meat_shop", "mutton_shop": "meat_shop", "fish_shop": "meat_shop",
    "theka": "wine_shop", "daru_shop": "wine_shop", "sharab_shop": "wine_shop",
    "departmental_shop": "mall", "department_shop": "mall", "kapde_shop": "clothes_shop",
    "garment_shop": "clothes_shop", "saree_shop": "clothes_shop", "footwear_shop": "shoe_shop",
    "footwear": "shoe_shop", "chappal_shop": "shoe_shop", "jeweller": "jewellery_shop", "jeweler": "jewellery_shop",
    "jewelry_shop": "jewellery_shop", "gold_shop": "jewellery_shop", "phone_shop": "mobile_shop",
    "barber_shop": "salon", "nai_shop": "salon", "beauty_parlor": "salon", "parlour": "salon", "parlor": "salon",
    "spa": "salon", "darzi": "tailor", "tailor_shop": "tailor", "bike_showroom": "bike_shop", "ground": "playground",
    "maidan": "playground", "optical": "optician", "optical_shop": "optician", "optics_shop": "optician",
    "chashme_shop": "optician", "chashma_shop": "optician", "spectacles_shop": "optician",
    "eyewear_shop": "optician", "dry_cleaner": "laundry", "dry_cleaning_shop": "laundry", "dhobi": "laundry",
    "mechanic": "garage", "puncture_shop": "garage", "tyre_shop": "garage", "car_repair_shop": "garage",
    "xerox": "copy_shop", "xerox_shop": "copy_shop", "photocopy_shop": "copy_shop", "print_shop": "copy_shop",
    "milk_booth": "milk_shop", "milk_parlour": "milk_shop", "dairy": "milk_shop", "doodh_shop": "milk_shop",
    "travel_agent": "travel_agency", "bridge": "flyover", "pul": "flyover", "overbridge": "flyover",
    "paani_tanki": "water_tank", "pani_tanki": "water_tank", "water_tower": "water_tank",
    "overhead_tank": "water_tank", "circle": "roundabout", "chowk": "roundabout", "gol_chakkar": "roundabout",
    "railway_phatak": "railway_crossing", "phatak": "railway_crossing", "railway_gate": "railway_crossing",
    "level_crossing": "railway_crossing", "monument": "statue", "murti": "statue",
}
# "Chai ki dukaan", "chai stall" and "chai wala" all become "chai shop".
SHOP = {"shop", "store", "stall", "dukaan", "dukan", "centre", "center", "wala", "wale", "vala"}


def kinds_of(tags: dict[str, str]) -> frozenset[str]:
    return frozenset(kind for kind, rules in KINDS.items()
                     if any(tags.get(key) in values for key, values in rules.items()))


def known_kind(word: str | None) -> str | None:
    """Turns the kind we were given into one of KINDS, or None if we have no such kind."""
    words = [w for w in re.split(r"[\s_-]+", (word or "").lower()) if w and w not in ("ki", "ka", "ke")]
    if not words:
        return None
    as_shop = [*words[:-1], "shop"] if words[-1] in SHOP else words
    for form in (words, [*words[:-1], words[-1].removesuffix("s")], as_shop):
        kind = "_".join(form)
        kind = ALIASES.get(kind, kind)
        if kind in KINDS:
            return kind
    return None


def split_name(name: str) -> tuple[str, str | None]:
    """"SBI bank" is "SBI" and a bank, "Raj medical shop" is "Raj" and a pharmacy. Without such an ending, no kind."""
    words = name.split()
    for size in (2, 1):
        if len(words) > size and (kind := known_kind(" ".join(words[-size:]))):
            return " ".join(words[:-size]), kind
    return name, None


_GATE = re.compile(r"\bgate\s*(no\.?|number|num)?\s*\d*", re.IGNORECASE)


def plain(kind: str | None, name: str | None) -> tuple[str | None, str | None]:
    """The kind if we know it, and the name without the number of a metro gate.

    The map has names for only a few gates, so "Lajpat Nagar metro gate 2" would find gate 2 of another station.
    """
    kind = known_kind(kind)
    if name and (kind == "metro_station" or "metro" in name.lower()):
        name = " ".join(_GATE.sub(" ", name).split()) or None
    return kind, name


SPELLINGS = {"rd": "road", "st": "saint", "ft": "feet", "foot": "feet", "opp": "opposite",
             "shri": "sri", "shree": "sri", "sree": "sri", "def": "defence", "col": "colony", "ex": "extension",
             "defcol": "defence colony", "gk": "greater kailash"}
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
    for word in " ".join(SPELLINGS.get(word, word) for word in text.split()).split():
        number = re.fullmatch(r"(\d+)(st|nd|rd|th)?", word)
        if number:
            word = number[1]
        elif word.isascii() and word.isalpha():
            for pattern, sound in SOUNDS:
                word = pattern.sub(sound, word)
        words.append(word)
    return tuple(_join_initials(words))


def _join_initials(words: list[str]) -> list[str]:
    """"C M H Road" is "CMH Road"."""
    joined = []
    for letters, run in groupby(words, key=lambda w: len(w) == 1 and w.isalpha()):
        joined += ["".join(run)] if letters else run
    return joined


_SHOP_SOUNDS = {sound for word in SHOP for sound in sound_words(word)}


def _joined(words: tuple[str, ...]) -> list[tuple[str, ...]]:
    """The words as given, then with each neighbouring pair joined: "indira nagar", "indiranagar"."""
    return [words] + [
        (*words[:i], words[i] + words[i + 1], *words[i + 2:])
        for i in range(len(words) - 1) if words[i].isalpha() and words[i + 1].isalpha()
    ]


def _labels(words: tuple[str, ...]) -> frozenset[str]:
    """The letters and numbers that tell "M Block" from "N Block", and "Gate 2" from "Gate 4"."""
    return frozenset(w for w in words if len(w) == 1 or w.isdigit())


class NameIndex:
    """Finds which of a fixed list of things a heard name could be."""

    GOOD_WORD = 0.8         # how alike two words must be
    GOOD_JOINED = 0.9       # the same for two words joined. "bdacomplex" is not "complex"
    EXACT = 3               # words this short, such as "SBI", must be the same
    GOOD_NAME = 0.75        # how much of what was heard must be found in the name

    def __init__(self, names: Iterable[Iterable[str]]):
        """names[i] holds every known name of thing i."""
        self.names = [[(words, _labels(said)) for said in map(sound_words, options) for words in _joined(said) if words]
                      for options in names]
        self.holders: dict[str, set[int]] = {}
        for i, options in enumerate(self.names):
            for word in {w for words, _ in options for w in words}:
                self.holders.setdefault(word, set()).add(i)
        self.counts = Counter({w: len(h) for w, h in self.holders.items()})

    def _weight(self, word: str) -> float:
        """Rare words say more: "Apollo" matters more than "Pharmacy". "Shop" says next to nothing."""
        if word in _SHOP_SOUNDS:
            return 0.1
        return math.log((len(self.names) + 1) / (self.counts[word] + 0.5)) + 0.1

    def _alike(self, heard: str, good: float) -> dict[str, float]:
        if not heard.isalpha() or len(heard) <= self.EXACT:     # so must numbers
            return {heard: 1.0} if heard in self.holders else {}
        found = {}
        matcher = SequenceMatcher(b=heard, autojunk=False)
        for word in self.holders:
            if abs(len(word) - len(heard)) > 3 or not word.isalpha():
                continue
            matcher.set_seq1(word)
            if matcher.real_quick_ratio() >= good and matcher.quick_ratio() >= good:
                ratio = matcher.ratio()
                if ratio >= good:
                    found[word] = ratio
        return found

    def find(self, heard: str) -> dict[int, float]:
        """Things whose name fits, with a score from GOOD_NAME to 1."""
        found: dict[int, float] = {}
        as_heard = sound_words(heard)
        for words in _joined(as_heard):
            if words:
                for i, score in self._find(words, as_heard).items():
                    found[i] = max(score, found.get(i, 0.0))
        return found

    def _find(self, words: tuple[str, ...], as_heard: tuple[str, ...]) -> dict[int, float]:
        weights = [self._weight(w) for w in words]
        alike = [self._alike(w, self.GOOD_WORD if w in as_heard else self.GOOD_JOINED) for w in words]
        near = {i for matches in alike for w in matches for i in self.holders[w]}
        ours = _labels(as_heard)
        found = {}
        for i in near:
            best = max((
                sum(weight * max((m.get(w, 0.0) for w in name), default=0.0)
                    for weight, m in zip(weights, alike))
                for name, theirs in self.names[i] if not (ours - theirs and theirs - ours)
            ), default=0.0) / sum(weights)
            if best >= self.GOOD_NAME:
                found[i] = min(best, 1.0)
        return found
