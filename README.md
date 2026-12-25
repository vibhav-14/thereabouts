# Thereabouts

Say roughly where a place is, the way people in India give directions, and it finds the spot on a map.

> "Metro se seedha aao, medical shop ke baad left, phir temple ke saamne."

Every place you could mean starts as a dot on the map. Each phrase removes the dots that don't fit.
If more than one is left, it asks a short question aloud, such as "Do you pass a petrol pump?"

We are building this for the Sarvam Year-End Hackathon, 25 to 29 December 2026.

## Status

Working now:

- the environment, tests and Sarvam connection code
- the map data: 1,292 street sections and 2,480 places around Indiranagar, Bengaluru
- the map engine, which takes directions as steps and returns the likely places with a score for each
- the format that the voice side and the map engine share (`src/thereabouts/steps.py`)

Working, but still being improved: turning Hinglish, Hindi and English sentences into steps with
Sarvam 105B. On 22 sentences it was not tuned on, run 3 times each, the pin landed within 50 m of where
the correct steps lead in 54 of 66 runs. We wrote those sentences, so expect real people to be harder.

Still to build: the live map page, voice input and the spoken questions.

On 600 computer-made routes, with a fifth of the landmarks missing from the map, the engine's typical
(median) error is 37 m, against 255 m for just searching the starting landmark. Speech is not part of
this test, so expect real directions to be harder. To run it yourself:

```
uv run python -m thereabouts.bench --routes 600 --seed 7
```

## Set up

You need Git and [uv](https://docs.astral.sh/uv/). On Windows, `winget install astral-sh.uv` installs uv.

```
git clone https://github.com/vibhav-14/thereabouts.git
cd thereabouts
uv sync
uv run pytest
```

The tests need no key. To use the Sarvam services, copy `.env.example` to `.env`, paste your key into it,
and run the check. It makes one small request to Sarvam 105B and one to Bulbul. If it says that 105B
misread the directions, your key is fine. That step still makes mistakes.

```
uv run python -m thereabouts.check
```

## How it works

| Part | Uses |
|---|---|
| Speech to text, with local place names as hints | Saaras v4 |
| Sentences to steps | Sarvam 105B |
| Steps to places on the street map | our own engine |
| Spoken follow-up questions | Bulbul v4 |

## Files

- `src/thereabouts/sarvam.py`: the calls to Sarvam
- `src/thereabouts/steps.py`: the shared format
- `src/thereabouts/parse.py`: turns what someone said into steps
- `src/thereabouts/parse_check.py`: measures how often those steps are right (uses credits)
- `src/thereabouts/phrases.py`: 40 of the sentences it uses, with their correct steps
- `src/thereabouts/landmarks.py`: matches what people say to kinds and names of places
- `src/thereabouts/streets.py`: the street network
- `src/thereabouts/engine.py`: follows and scores the routes that fit
- `src/thereabouts/bench.py`: the accuracy test
- `src/thereabouts/fetch_map.py`: downloads a fresh copy of the map
- `src/thereabouts/check.py`: checks your key
- `data/indiranagar.json`: the saved map

## Map data

The map in `data/` is © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) and is
available under the Open Database License. Phone numbers, emails and other contact details are removed.
