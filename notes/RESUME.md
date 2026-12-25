# Where things stand

Updated 25 December 2026, night.

Person A (vibhav-14) has the map engine. Person B (architjagadeb) has the voice and web page.

- Step 1 (repository and environment) is done. Sarvam 105B and Bulbul have been called with a real key.
  Saaras has only been tested against a fake server.
- Steps 2 and 3 (map data and map engine) are built on the `map-engine` branch.
- Step 5 (sentences to steps) works, in `parse.py`. Two versions were built at the same time and
  combined. See below for how reliable it is.
- Next: step 4 (live map page), then voice input.

## Using the engine from the web page

```python
from thereabouts.engine import MapEngine
from thereabouts.streets import StreetMap

engine = MapEngine(StreetMap.load())        # once, when the server starts
answer = engine.locate(directions)          # again after every phrase, with everything said so far
answer.spots                                # the dots: lat, lon, share
answer.best                                 # the pin, or None
```

The words Sarvam 105B should use for a landmark's kind are the keys of `KINDS` in `landmarks.py`.

## Accuracy

Median error on our computer-made routes, 20% of landmarks missing: 37 m (600 routes, seed 7) and 38 m
(300 routes, seed 31, first used after the last change). With 50% missing: 53 m (300 routes, seed 8).

The build plan asked for about the prototype's 28 m, and this is not there yet. On 200 fresh routes
made the prototype's way, the engine scored 47 m and the prototype 32 m. The prototype matches names and
kinds letter for letter, exactly as its routes write them. With that matching the engine scored 35 m.
We keep the forgiving matching, because speech will not be spelled the way the map is. Compare again
on real recordings before tuning any further.

## How well 105B reads directions

Use `await to_steps(sarvam, said)` from `parse.py`, with everything said so far.

Measured on the real service, 25 December, on 22 sentences that neither version was tuned on, 3 runs each:

| | Pin within 50 m of the correct steps' pin | Every step right |
|---|---|---|
| `parse.py` (kept) | 54 of 66 | 55 of 66 |
| `sentences.py` (replaced) | 45 of 66 | 34 of 66 |

- We wrote the sentences ourselves, so expect real people to be harder. A few runs of each failed because
  the test sent requests too fast and hit Sarvam's rate limit.
- The same sentence can get different answers, even at temperature 0 (4 of the 22 sentences).
- What helped: more examples, light thinking, and letting 105B name a landmark that is not in `KINDS`.
- Known mistakes: "ATM ke peeche" on its own is read as the start, and a turn is sometimes lost.
- Not tried yet: asking two or three times and taking the majority. It costs more and may hit the limit.

To measure again: `uv run python -m thereabouts.parse_check` (43 small requests).

## Known gaps

- "Opposite", "beside" and "behind" all count as "near".
- Routes ignore one-way streets.
- The accuracy test has no speech mistakes in it. Step 8 is the honest test.

Commit every day between 5:30 AM and midnight IST. Final submission is the night of 29 December.
