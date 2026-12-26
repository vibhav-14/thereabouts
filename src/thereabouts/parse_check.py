"""Measures how often sentences become the right steps. Uses credits: one 105B request per sentence.

    uv run python -m thereabouts.parse_check                    all of them, about two minutes
    uv run python -m thereabouts.parse_check practice final     only the sets named: tuned, unseen,
                                                                practice, final, distances,
                                                                distances_final
"""

import asyncio
import sys
from dataclasses import replace

import httpx

from .landmarks import known_kind, sound_words
from .parse import to_steps
from .phrases import DISTANCES, DISTANCES_FINAL, FINAL, PRACTICE
from .sarvam import Sarvam, SarvamError
from .steps import Directions, End, Landmark, Move

L, M = Landmark, Move
# Used while improving the instructions. None of these sentences may appear in the instructions in parse.py.
CASES = [
    ("metro se seedha aao, medical shop ke baad left, phir temple ke saamne",
     Directions(L("metro_station"), (M("left", L("pharmacy")),), End(L("temple"), "opposite"))),
    ("Indiranagar metro se 100 metre chalo aur pehla right le lo",
     Directions(L("metro_station", "Indiranagar"), (M("right", nth=1, metres=100),))),
    ("petrol pump se left, phir second right, masjid ke peeche",
     Directions(L("petrol_pump"), (M("left"), M("right", nth=2)), End(L("mosque"), "behind"))),
    ("start from Apollo Pharmacy, take the third left, it is next to a gym",
     Directions(L("pharmacy", "Apollo Pharmacy"), (M("left", nth=3),), End(L("gym"), "beside"))),
    ("मेट्रो स्टेशन से सीधा आओ, मंदिर के बाद दाएं, फिर बैंक के सामने",
     Directions(L("metro_station"), (M("right", L("temple")),), End(L("bank"), "opposite"))),
    ("अपोलो फार्मेसी से बाएं मुड़ो और 150 मीटर आगे",
     Directions(L("pharmacy", "Apollo Pharmacy"), (M("left"),), End(None, None, 150))),
    ("signal se left lo, dawai ki dukaan ke baad right, school ke paas hai",
     Directions(L("traffic_signal"), (M("left"), M("right", L("pharmacy"))), End(L("school"), "beside"))),
    ("police station ke bagal mein",
     Directions(None, (), End(L("police_station"), "beside"))),
    ("metro se nikalke ulte haath, phir seedhe haath, cafe ke saamne",
     Directions(L("metro_station"), (M("left"), M("right")), End(L("cafe"), "opposite"))),
    ("bus stand se seedha aao, paani ki tanki ke baad left",
     Directions(L("bus_stop"), (M("left", L(None, "water tank")),))),
    ("from the hospital go right, then left after the ATM, then 200 metres",
     Directions(L("hospital"), (M("right"), M("left", L("atm"))), End(None, None, 200))),
]
# Also used while improving the instructions.
MORE = [
    ("mandir se seedha jaake doosra right, phir bakery ke bagal mein",
     Directions(L("temple"), (M("right", nth=2),), End(L("bakery"), "beside"))),
    ("Corner House se right lo, phir 80 metre baad left",
     Directions(L(None, "Corner House"), (M("right"), M("left", metres=80)))),
    ("gurudwara ke baad baayein mudna, uske baad 300 metre seedha",
     Directions(None, (M("left", L("gurudwara")),), End(None, None, 300))),
    ("स्कूल से दाएं, फिर दूसरा बाएं, अस्पताल के पीछे",
     Directions(L("school"), (M("right"), M("left", nth=2)), End(L("hospital"), "behind"))),
    ("take a right at the signal, then a left after the supermarket, opposite the park",
     Directions(None, (M("right", L("traffic_signal")), M("left", L("supermarket"))), End(L("park"), "opposite"))),
    ("kirane ki dukaan se left, phir daaru ki dukaan ke saamne",
     Directions(L("grocery_shop"), (M("left"),), End(L("wine_shop"), "opposite"))),
    ("Punjab National Bank ke baad right, 100 metre aage",
     Directions(None, (M("right", L("bank", "Punjab National Bank")),), End(None, None, 100))),
    ("metro station se bahar nikal ke right, flyover ke baad left, post office ke paas",
     Directions(L("metro_station"), (M("right"), M("left", L(None, "flyover"))), End(L("post_office"), "beside"))),
    ("library se teesra left",
     Directions(L("library"), (M("left", nth=3),))),
    ("CMH Road se left lo, phir cinema hall ke peeche",
     Directions(L(None, "CMH Road"), (M("left"),), End(L("cinema"), "behind"))),
]
# Never used to improve the instructions. Keep it that way, or this score stops meaning anything.
UNSEEN = [
    ("hospital se left, phir pharmacy ke baad doosra right, mandir ke bagal mein",
     Directions(L("hospital"), (M("left"), M("right", L("pharmacy"), nth=2)), End(L("temple"), "beside"))),
    ("park ke gate se seedha chalo, bakery ke baad daayein, phir 120 metre",
     Directions(L("park"), (M("right", L("bakery")),), End(None, None, 120))),
    ("bus stop se right, phir petrol bunk se left, gym ke saamne",
     Directions(L("bus_stop"), (M("right"), M("left", L("petrol_pump"))), End(L("gym"), "opposite"))),
    ("बस स्टॉप से बाएं, फिर मस्जिद के बाद दाएं",
     Directions(L("bus_stop"), (M("left"), M("right", L("mosque"))))),
    ("start at the church, go straight and take the second right, it is behind the school",
     Directions(L("church"), (M("right", nth=2),), End(L("school"), "behind"))),
    ("Cafe Coffee Day se 250 metre seedha jaake left, bank ke paas",
     Directions(L("cafe", "Cafe Coffee Day"), (M("left", metres=250),), End(L("bank"), "beside"))),
    ("100 Feet Road se right lo, phir chashme ki dukaan ke baad left",
     Directions(L(None, "100 Feet Road"), (M("right"), M("left", L(None, "optical shop"))))),
    ("school se nikal ke pehla left, phir teesra right",
     Directions(L("school"), (M("left", nth=1), M("right", nth=3)))),
    ("ATM ke peeche",
     Directions(None, (), End(L("atm"), "behind"))),
    ("फायर स्टेशन से सीधा, सिग्नल से बाएं, होटल के सामने",
     Directions(L(None, "fire station"), (M("left", L("traffic_signal")),), End(L("hotel"), "opposite"))),
    ("temple se left, phir bank ke baad right",
     Directions(L("temple"), (M("left"), M("right", L("bank"))))),
    ("metro station se seedha aao, signal se right, phir pehla left, clinic ke saamne",
     Directions(L("metro_station"), (M("right", L("traffic_signal")), M("left", nth=1)), End(L("clinic"), "opposite"))),
    ("from the mosque take the second left, then right after the bakery",
     Directions(L("mosque"), (M("left", nth=2), M("right", L("bakery"))))),
    ("mall ke saamne se right, phir 200 metre baad left, park ke paas",
     Directions(L("mall"), (M("right"), M("left", metres=200)), End(L("park"), "beside"))),
    ("पेट्रोल पंप से दाएं, फिर स्कूल के बाद बाएं, मंदिर के पास",
     Directions(L("petrol_pump"), (M("right"), M("left", L("school"))), End(L("temple"), "beside"))),
    ("बैंक से दूसरा दाएं, फिर 100 मीटर आगे",
     Directions(L("bank"), (M("right", nth=2),), End(None, None, 100))),
    ("Apollo Pharmacy se right lo aur gym ke baad left, church ke peeche",
     Directions(L("pharmacy", "Apollo Pharmacy"), (M("right"), M("left", L("gym"))), End(L("church"), "behind"))),
    ("police station se seedha, hospital ke baad left, phir doosra right",
     Directions(L("police_station"), (M("left", L("hospital")), M("right", nth=2)))),
    ("start from the bus stop, turn left at the petrol pump, the place is opposite the pharmacy",
     Directions(L("bus_stop"), (M("left", L("petrol_pump")),), End(L("pharmacy"), "opposite"))),
    ("80 Feet Road se left, phir supermarket ke baad right",
     Directions(L(None, "80 Feet Road"), (M("left"), M("right", L("supermarket"))))),
    ("cafe se right, phir right, phir left, salon ke bagal mein",
     Directions(L("cafe"), (M("right"), M("right"), M("left")), End(L("salon"), "beside"))),
    ("post office ke baad left mudo, 50 metre aage bank hai uske saamne",
     Directions(None, (M("left", L("post_office")),), End(L("bank"), "opposite", 50))),
]

SETS = {"tuned": CASES + MORE, "unseen": UNSEEN, "practice": PRACTICE, "final": FINAL,
        "distances": DISTANCES, "distances_final": DISTANCES_FINAL}
GAP = 1.05          # seconds between requests. Sarvam allows 60 a minute


def _plain(landmark: Landmark | None):
    if landmark is None:
        return None
    if ordinary := known_kind(landmark.name):       # named "optical shop" or of kind optician, the map finds the same
        landmark = Landmark(landmark.kind or ordinary)
    # "Ganesh" and "Ganesh temple" are the same name for a temple.
    generic = set(sound_words((landmark.kind or "").replace("_", " ")))
    return landmark.kind, tuple(w for w in sound_words(landmark.name or "") if w not in generic)


def differences(got: Directions, want: Directions) -> list[str]:
    def flat(d: Directions) -> dict:
        if d.start is None and d.moves and d.moves[0].after:    # "bank ke baad left" starts at the bank
            d = replace(d, start=d.moves[0].after, moves=(replace(d.moves[0], after=None), *d.moves[1:]))
        parts = {"start": _plain(d.start), "turns": tuple(m.turn for m in d.moves)}
        for i, m in enumerate(d.moves, 1):
            parts |= {f"turn {i} after": _plain(m.after), f"turn {i} nth": m.nth, f"turn {i} metres": m.metres}
        end = d.end or End()
        side = end.side or ("beside" if end.near else None)     # no side said means near it
        return parts | {"end near": _plain(end.near), "end side": side, "end metres": end.metres}

    a, b = flat(got), flat(want)
    return [f"{k}: got {a.get(k)}, wanted {b.get(k)}" for k in {**b, **a} if a.get(k) != b.get(k)]


async def main(names: list[str]) -> int:
    if unknown := set(names) - set(SETS):
        print(f"No set called {', '.join(sorted(unknown))}. Choose from {', '.join(SETS)}.", file=sys.stderr)
        return 1
    chosen = {name: SETS[name] for name in names or SETS}
    cases = [case for part in chosen.values() for case in part]

    async def one(sarvam: Sarvam, turn: int, said: str, want: Directions) -> list[str]:
        await asyncio.sleep(turn * GAP)
        try:
            return differences(await to_steps(sarvam, said), want)
        except (SarvamError, ValueError, httpx.HTTPError) as error:
            return [f"failed: {error or type(error).__name__}"]

    async with Sarvam.from_env() as sarvam:
        results = await asyncio.gather(*(one(sarvam, i, *case) for i, case in enumerate(cases)))
    for (said, _), wrong in zip(cases, results):
        print("ok   " if not wrong else "WRONG", said)
        for line in wrong:
            print("       ", line)
    for name, part in chosen.items():
        done, results = results[:len(part)], results[len(part):]
        print(f"{name}: {sum(not w for w in done)} of {len(part)} completely right")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
