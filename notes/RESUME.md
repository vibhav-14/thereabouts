# Where things stand

Updated 25 December 2026, night.

Person A (vibhav-14) has the map engine. Person B (architjagadeb) has the voice and web page.

- Step 1 (repository and environment) is done. Sarvam 105B and Bulbul have been called with a real key.
  Saaras has only been tested against a fake server.
- Steps 2 and 3 (map data and map engine) are built on the `map-engine` branch.
- Step 5 (sentences to steps) is started on the `sentences` branch, in `sentences.py`. It is not
  reliable enough yet, see below.
- Next: step 4 (live map page), and finishing step 5.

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

Measured on the real service, 25 December, with very few phrases, so these are rough:

- The example in `check.py` was read correctly in 3 of the last 5 runs. The same sentence can get
  different answers, even at temperature 0. The wrong runs put the left turn after the temple.
- The pin landed within 50 m of where the correct steps put it for 6 of 8 phrases used while writing
  the instructions, and 5 of 9 new ones.
- Answers take about 0.3 seconds.

The build plan asks for 36 of 40 phrases read correctly. Ideas not tried yet: ask two or three times
and take the majority, or send one phrase at a time.

## Known gaps

- "Opposite", "beside" and "behind" all count as "near".
- Routes ignore one-way streets.
- The accuracy test has no speech mistakes in it. Step 8 is the honest test.

Commit every day between 5:30 AM and midnight IST. Final submission is the night of 29 December.
