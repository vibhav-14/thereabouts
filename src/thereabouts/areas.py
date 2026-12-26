"""The areas we cover.

To add one, describe it here and run `uv run python -m thereabouts.fetch_map its-key`.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "data"


@dataclass(frozen=True)
class Area:
    key: str
    name: str
    centre: tuple[float, float]
    examples: tuple[str, ...]           # real walks through the saved map
    # Names people are likely to say here. Saaras listens out for them, and takes up to 50.
    listen_for: tuple[str, ...]
    # Streets and places that people know by another name than the one on the map
    known_as: Mapping[str, str] = field(default_factory=dict, hash=False)

    @property
    def file(self) -> Path:
        return DATA / f"{self.key}.json"


INDIRANAGAR = Area(
    "indiranagar", "Indiranagar, Bengaluru", (12.9784, 77.6408),
    examples=(
        "Shirdi Sai Baba Temple se teesra right, phir pharmacy ke baad left, mobile shop ke saamne",
        "मिरांडा पब्लिक स्कूल से सीधा, कैम्ब्रिज स्कूल के बाद बाएं, फिर शिव सदन के बाद बाएं, सबरी कैफे के पास",
        "Methodist Church se left, phir Wildcraft ke baad right, King Burger Cafeteria ke paas",
    ),
    listen_for=(
        "Indiranagar Metro Station", "Swami Vivekananda Road", "CMH Road", "100 Feet Road", "80 Feet Road",
        "12th Main Road", "Indiranagar Double Road", "Jeevan Bhima Nagar", "Halasuru", "Doopanahalli",
        "Defence Colony", "HAL 2nd Stage", "Thippasandra", "Toit", "Corner House",
        "Chinmaya Mission Hospital", "ESI Hospital", "Shirdi Sai Baba Temple", "Muthyalamma Temple",
        "Raghavendra Swamy Mutt", "Sri Krishna Temple", "Methodist Church", "Miranda Public School",
        "New Horizon Public School", "Cambridge School", "Indiranagar Police Station",
        "Indiranagar Post Office", "Indiranagar Club", "Empire", "Truffles",
        "Glen's Bakehouse", "Third Wave Coffee", "Starbucks", "Cafe Coffee Day", "Domino's",
        "Apollo Pharmacy", "MedPlus", "Wildcraft", "The Humming Tree", "Max Mueller Bhavan",
        "King Burger Cafeteria", "Sabari Cafe", "Shiv Sadan", "Anjappar", "Fatty Bao",
        "Hole in the Wall Cafe", "Adyar Ananda Bhavan", "Sri Udupi Park",
    ),
    known_as={"Chinmaya Mission Hospital Road": "CMH Road"},
)

# Between Lajpat Nagar and Kailash Colony metro stations, so that Defence Colony, Amar Colony and the
# Greater Kailash 1 markets are inside too.
LAJPAT_NAGAR = Area(
    "lajpat-nagar", "Lajpat Nagar, Delhi", (28.5632, 77.2392),
    examples=(
        "Kailash Colony metro se doosra left, phir Durga Mandir ke baad left, gurudwara ke saamne",
        "हल्दीराम से जगदीश स्टोर के बाद दाएं, फिर दूसरा दाएं, अर्जुन पार्क के सामने",
        "Central Market se pehla left, phir Levi's ke baad left, Chat Bhandar ke saamne",
    ),
    listen_for=(
        "Lajpat Nagar Metro Station", "Moolchand Metro Station", "Kailash Colony Metro Station",
        "Vinobapuri Metro Station", "Ring Road", "BRT Road", "Lala Lajpat Rai Marg", "Feroze Gandhi Road",
        "Captain Gaur Marg", "August Kranti Marg", "Siri Fort Road", "Moolchand Flyover",
        "Defence Colony Flyover", "Lajpat Nagar Flyover", "Central Market", "Defence Colony Market",
        "Kailash Colony Market", "GK M Block Market", "GK N Block Market", "Amar Colony", "Andrews Ganj",
        "Sadiq Nagar", "Sant Nagar", "Garhi Village", "Zamrudpur", "Greater Kailash", "Moolchand Hospital",
        "Moolchand Parantha", "Lady Shri Ram College", "LSR College", "PGDAV College", "Cambridge School",
        "Frank Anthony Public School", "Ansal Plaza", "Archana Shopping Complex", "Gupta Market",
        "Pushpa Market", "Haldiram", "Sagar Ratna", "Nirula's", "Mother Dairy", "Bikanervala",
        "Dolma Aunty Momos", "Golden Fiesta", "The Big Chill", "Fabindia", "Apollo Pharmacy",
        "McDonald's", "Starbucks",
    ),
    known_as={
        "Mahatma Gandhi Marg": "Ring Road", "Josip Broz Tito Marg": "BRT Road",
        "M Block Market": "GK 1 M Block Market", "N Block Market": "GK 1 N Block Market",
    },
)

AREAS = {area.key: area for area in (INDIRANAGAR, LAJPAT_NAGAR)}
HOME = INDIRANAGAR                      # used when nobody chose
