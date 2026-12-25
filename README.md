# Thereabouts

Say roughly where a place is, the way people in India give directions, and it finds the spot on a map.

> "Metro se seedha aao, medical shop ke baad left, phir temple ke saamne."

Every place you could mean starts as a dot on the map. Each phrase removes the dots that don't fit.
If more than one is left, it asks a short question aloud, such as "Do you pass a petrol pump?"

We are building this for the Sarvam Year-End Hackathon, 25 to 29 December 2026.

## Status

Working now:

- the environment, tests and Sarvam connection code
- the map data: 1,292 street sections and 2,291 named places around Indiranagar, Bengaluru
- the format that the voice side and the map engine share (`src/thereabouts/steps.py`)

Still to build: the map engine, the live map page, voice input and the spoken questions.

An early prototype of the map engine was tested on 300 computer-made routes in this area. Its typical
(median) error was 28 m, against 233 m for just searching the starting landmark. Speech was not part of
that test, so expect real directions to be harder.

## Set up

You need Git and [uv](https://docs.astral.sh/uv/). On Windows, `winget install astral-sh.uv` installs uv.

```
git clone https://github.com/vibhav-14/thereabouts.git
cd thereabouts
uv sync
uv run pytest
```

The tests need no key. To use the Sarvam services, copy `.env.example` to `.env`, paste your key into it,
and run the check. It makes one small request to Sarvam 105B and one to Bulbul.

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
- `src/thereabouts/fetch_map.py`: downloads a fresh copy of the map
- `src/thereabouts/check.py`: checks your key
- `data/indiranagar.json`: the saved map

## Map data

The map in `data/` is © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) and is
available under the Open Database License. Phone numbers, emails and other contact details are removed.
