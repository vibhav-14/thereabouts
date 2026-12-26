"""Spots landmarks in directions while they are still being spoken, so that the page can light them up.

It only looks words up in our own map, and it would rather miss a landmark than light up a wrong one.
Sarvam 105B still reads the whole sentence at the end, and only that decides where the pin goes.
"""

import re
from functools import lru_cache

from .landmarks import known_kind, sound_words
from .steps import Landmark
from .streets import StreetMap

LONGEST_NAME = 4        # words
GOOD = 0.9              # how well a name must fit
SHORT = 5               # letters. A single word shorter than this must be written as a name
SAME_NAME = 3           # a word that fits more names than this says too little
# Words that are never part of a landmark, so a name cannot run across them.
BETWEEN = set("""
    a aa aage aao aana aaja aaiye and at after aur ahead bagal baad baaye baayein baayi baen bahar bas behind beside
    chalo chalna chaliye daaye daayein daayi daen dahine doosra dusra dusri doosri second first third pehla pehle pehli
    from gali gate ghar go going hai hain haath hath in into is it ja jaake jaakar jaana jao jaiye jo ka kar karke ke ki ko
    le left lena lo lijiye me mein metre metres meter meters mil milega mod modo mud mudo mudna mudke near next nikal nikalke
    off on one opposite paas par pass pe past peeche pichhe phir fir place place's right road's saamne samne se seedha
    seedhe sidha side start straight take teesra teesri tisra the then there to turn turning ulta ulte uske us wahan wahin
    walk where with yahan you your
    से के की का को पर में है और फिर बाद बाएं बाएँ बायें दाएं दाएँ दायें लेफ्ट राइट सीधा सीधे सामने पास पीछे बगल आगे मीटर
    लो लेना आओ जाओ चलो मुड़ो मुड़ना पहला दूसरा तीसरा वहाँ वहां
""".split())
# Speech often comes back in Hindi script. These are the kinds people name most.
IN_HINDI = {
    "सिग्नल": "traffic_signal", "मेट्रो": "metro_station", "मेट्रो स्टेशन": "metro_station", "मंदिर": "temple", "टेंपल": "temple", "मस्जिद": "mosque",
    "चर्च": "church", "गुरुद्वारा": "gurudwara", "बैंक": "bank", "एटीएम": "atm", "स्कूल": "school", "अस्पताल": "hospital",
    "हॉस्पिटल": "hospital", "फार्मेसी": "pharmacy", "मेडिकल": "pharmacy", "पेट्रोल पंप": "petrol_pump", "पार्क": "park",
    "होटल": "hotel", "बस स्टॉप": "bus_stop", "बेकरी": "bakery", "जिम": "gym", "कैफे": "cafe",
}


_OWNED = re.compile(r"(\w+) (ki|ka|ke) (?=(\w+))", re.IGNORECASE)      # "dawai ki dukaan", "paani ki tanki"


def spot(streets: StreetMap, text: str) -> list[Landmark]:
    """The landmarks in the words so far, in order. A name we know, or else a kind such as "temple"."""
    found: list[Landmark] = []
    text = _OWNED.sub(lambda m: f"{m[1]}_{m[2]}_" if known_kind(f"{m[1]} {m[3]}") else m[0], text)
    for part in re.split(r"[,.;:!?।|]+|\s-\s", text):
        run: list[str] = []
        for word in [*part.split(), ""]:
            if word and word.lower() not in BETWEEN:
                run.append(word)
                continue
            found += _in_run(streets, run)
            run = []
    return list(dict.fromkeys(found))


def _in_run(streets: StreetMap, run: list[str]) -> list[Landmark]:
    at, found = 0, []
    while at < len(run):
        for size in range(min(LONGEST_NAME, len(run) - at), 0, -1):
            if landmark := _known(streets, " ".join(run[at:at + size])):
                found.append(landmark)
                at += size
                break
        else:
            at += 1
    return found


@lru_cache(maxsize=5000)
def _known(streets: StreetMap, words: str) -> Landmark | None:
    if kind := IN_HINDI.get(words) or known_kind(words):
        return Landmark(kind=kind)
    sounds = sound_words(words)
    if not any(len(word) >= 3 and word.isalpha() for word in sounds):       # "100" in "100 metre"
        return None
    if len(sounds) == 1 and len(words) < SHORT and not words[0].isupper():  # "Toit", but not "rahe"
        return None
    landmark = Landmark(name=words)
    places, roads = streets.matches(landmark)
    names = {streets.places[i].name for i, score in places.items() if score >= GOOD}
    names |= {road for road, score in roads.items() if score >= GOOD}
    return landmark if 0 < len(names) <= SAME_NAME else None


class Spotter:
    """Follows one person speaking, and gives each landmark once."""

    def __init__(self, streets: StreetMap):
        self.map = streets
        self.last = ""
        self.places: set[int] = set()       # already given
        self.given: set[Landmark] = set()

    def new(self, text: str) -> list[dict]:
        # The last word may be half said, "bar" of "barabar", until it stays the same or a full stop follows.
        settled = text if text == self.last or text[-1:] in ".?!।" else " ".join(text.split()[:-1])
        self.last = text
        return [found for landmark in spot(self.map, settled) if (found := self._first_time(landmark))]

    def _first_time(self, landmark: Landmark) -> dict | None:
        if landmark in self.given:
            return None
        self.given.add(landmark)
        scores, roads = self.map.matches(landmark)
        places = {i for i, score in scores.items() if score >= GOOD}
        if landmark.name and not places:
            street = max(roads, key=roads.get)
            return {"name": street, "at": [self._rounded(*self.map.points[p]) for p in sorted(self.map.junctions)
                                           if street in self.map.streets[p]]}
        # "Sai Baba temple" may come back later as "टेंपल", which must not light up every other temple.
        if places <= self.places or landmark.kind and any(landmark.kind in self.map.places[i].kinds for i in self.places):
            return None
        if landmark.name:
            self.places |= places
        spots = [self.map.places[i] for i in sorted(places)]
        return {"name": spots[0].name if landmark.name else None, "at": [self._rounded(p.x, p.y) for p in spots]}

    def _rounded(self, x: float, y: float) -> list[float]:
        lat, lon = self.map.to_lat_lon(x, y)
        return [round(lat, 5), round(lon, 5)]
