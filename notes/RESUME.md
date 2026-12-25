# Where things stand

Updated 26 December 2026.

Person A (vibhav-14) has the map engine. Person B (architjagadeb) has the voice and web page.

- Step 1 (repository and environment) is done. Sarvam 105B and Bulbul have been called with a real key.
  Saaras has only been tested against a fake server.
- Steps 2 and 3 (map data and map engine) are done.
- Step 5 (sentences to steps) works, in `parse.py`. Two versions were built at the same time and
  combined. See below for how reliable it is.
- The live map page, voice input and spoken questions are built. See `web/README.md`.
- Next: the accuracy test on real people's directions.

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
- Asking three times and taking the majority is not worth it. On `sentences.py` it gave 19.3 of 20 instead
  of 19.0, for three times the requests. It has not been tried on `parse.py`.

**Distances.** 105B often gave a distance said before a turn to the end of the route ("50 metre pe left"),
and "go straight" was kept apart from the turn it leads to, so the engine lost the distance. The instructions
now cover this, and `tidy` joins the two. Old and new version, run at the same time:

| Sets kept only for checking | Every step right | Pin within 50 m |
|---|---|---|
| `DISTANCES_FINAL` (12), 3 runs, before | 30 of 36 | 32 of 36 |
| `DISTANCES_FINAL` (12), 3 runs, now | 36 of 36 | 36 of 36 |
| `UNSEEN` and `FINAL` (42), 1 run, before | 34 of 42 | 35 of 42 |
| `UNSEEN` and `FINAL` (42), 1 run, now | 39 of 42 | 39 of 42 |

Of the 40 phrases from the build plan (`PRACTICE` and `FINAL` in `phrases.py`), 37 were completely right in
one run, against 32 before. The plan asks for 36. This is one run, and `PRACTICE` was used for improving. Two
distance mistakes in `UNSEEN` and `FINAL` are how we found the problem, so those sets are no longer quite
blind for distances. `DISTANCES_FINAL` is.

Still wrong: "ulte haath, phir seedhe haath" loses the second turn, "ATM ke peeche" on its own is read as the
start, and 105B sometimes guesses a kind for a proper name ("Corner House" as a cafe).

Improve the instructions using `CASES`, `MORE`, `PRACTICE` and `DISTANCES`. Leave the others for checking.
To measure again: `uv run python -m thereabouts.parse_check` (107 small requests, about two minutes), or name
the sets to run, such as `parse_check practice`. It sends one request a second to stay under the limit.

## Questions when the pin is unsure

`questions.py` picks them. A question can be about a kind of place ("a temple"), a place by name ("HDFC Bank")
or a street ("CMH Road"). At most three are asked.

Measured on 720 made-up routes with a fifth of the landmarks missing (seeds 81 to 89), same routes and same
pretend person for both. Seeds 81 to 86 were run before the street names were tidied up (`CALLED`).

| Pin within 50 m | No question | After 1 | After 2 | After 3 | Questions per route |
|---|---|---|---|---|---|
| Kinds only (before) | 56% | 61% | 65% | 67% | 1.5 |
| With names and streets | 56% | 63% | 68% | 71% | 1.7 |

After three questions, names and streets put 49 routes within 50 m that kinds alone did not, and lost 20.

- The pretend person is not sure about 12% of kinds, 30% of names and 20% of streets, and is sometimes wrong.
  Those numbers are our guesses. Real people decide how much the questions really help.
- Streets that people do not call by the map's name go in `CALLED`. So far that is only CMH Road.
- `uv run python -m thereabouts.questions_check` measures again. It needs no key.

## Known gaps

- "Opposite", "beside" and "behind" all count as "near".
- "Left after the post office" and "start at the post office, then left" can give pins far apart when there
  are several post offices.
- "CMH Road" is found, but "C M H Road" is not.
- Routes ignore one-way streets.
- The accuracy test has no speech mistakes in it. Step 8 is the honest test.

Commit every day between 5:30 AM and midnight IST. Final submission is the night of 29 December.
