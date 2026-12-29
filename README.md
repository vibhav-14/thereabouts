# Thereabouts

Say roughly where a place is, the way people in India give directions, and it finds the spot on a map.

> "Metro se seedha aao, medical shop ke baad left, phir temple ke saamne."

Every place you could mean starts as a small light on the map. Each phrase puts out the ones that don't fit, until a
pin lands on the likeliest spot. If it is still unsure, it asks a short question aloud, such as "Is there a
petrol pump near the place?"

![The page after typing directions in Hindi: a pin on the map with a circle around it](docs/page.png)

We are building this for the Sarvam Year-End Hackathon, 25 to 29 December 2026.

## What it does

- **Speak or type** directions in Hindi, English or a mix. The words appear while you talk, and the landmarks you
  name light up on the map straight away.
- **Add a voice note** that someone sent you, such as one from WhatsApp, and get the place. It uses the first 45 seconds.
- **Ask on WhatsApp.** Send our number a voice note or a text, and it answers with a button that shows the way. For now
  it runs on a test number, which only five phones can use.
- **Watch the doubt shrink.** After each phrase, the places that no longer fit fade away.
- **See how sure it is.** The circle around the pin is small when it is confident and large when it is not.
- **See the way.** When it is sure enough, a line shows the route it understood, past the landmarks you named.
- **Drag the pin** to your exact gate if it is a little off.
- **Know if they could get lost.** It checks whether your words alone lead to the pin. If they fit several places, it
  suggests a landmark to add.
- **Send it in Kannada or Hindi,** as text or a voice clip. Every turn, count and name is checked after translating.
- **Send it.** One tap opens WhatsApp with your directions, the pin and a link written out. You choose who gets it.
- **The rider sees the way.** The link shows them the pin, the route and the steps in English, Kannada or Hindi, and can
  read them aloud. It works even though we store nothing, because the directions travel inside the link.
- **Answer up to three questions**, by tapping or by saying "haan", "nahi" or "pata nahi".

It covers two areas so far, each about 3 km across. Switch between them at the top of the page.

- **Indiranagar, Bengaluru:** 1,292 street sections and 2,511 places
- **Lajpat Nagar, Delhi**, with Defence Colony, Amar Colony, Kailash Colony and the Greater Kailash 1 markets: 1,921
  street sections and 1,976 places

## How well it works

We have not tested it on real people's directions yet. These results come from routes made by a program and
sentences we wrote ourselves, so expect real people to be harder.

- **Finding the place:** on 600 made-up routes, with a fifth of the landmarks missing from the map, the typical
  (median) error is 37 m. Just searching for the starting landmark gives 243 m.
- **Asking questions:** on 600 other made-up routes, the pin was within 50 m of the real place in 60% before
  any question and 71% after up to three. The answers came from a pretend person who is sometimes wrong.
- **Knowing how sure it is:** the circle around the final pin held the real place on 91% of those 600 routes. When
  the page said "It should be here", which was on 56% of them, the circle held the place 92% of the time.
- **In Delhi:** all of the above is for Indiranagar, where we chose our settings. On the same tests in Lajpat Nagar the
  typical error is 52 m, against 181 m for the starting landmark. Questions take it from 56% to 60% within 50 m,
  and the circle held the place on 89%. Few of the lanes there have a name on the map, which makes it harder.
- **Understanding sentences:** on 42 sentences kept only for checking, the pin landed within 50 m of where the
  correct steps lead for 39, in one run.

All but the last need no key, so you can run them yourself. Add `--area lajpat-nagar` for Delhi:

```
uv run python -m thereabouts.bench --routes 600 --seed 7
uv run python -m thereabouts.questions_check --routes 600 --seed 77
```

To test it on directions from real people, write them down as in `directions/example.txt` and run this. One file can
mix both areas. It needs a key, and prints the results table. Add `--chart results.svg` for a chart. Git ignores your own files in
`directions/`, and we only publish the figures.

```
uv run python -m thereabouts.accuracy directions/example.txt --show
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

## Run it

You also need [Node](https://nodejs.org) 22 or newer, and your Sarvam key in `.env`.

```
cd web && npm install && npm run build && cd ..
uv run uvicorn thereabouts.server:app
```

Then open http://localhost:8000. [web/README.md](web/README.md) has more about the page and the server.

To cover another area, describe it in `src/thereabouts/areas.py` and download its map. The page will offer it.

```
uv run python -m thereabouts.fetch_map its-key
```

## Put it online

The `Dockerfile` holds the whole app: page, server and maps. We host it on [Railway](https://railway.com), which reads
the rest of its settings from `railway.json`.

1. Choose New Project, then Deploy from GitHub repo, and pick this repository.
2. Under Variables, add `SARVAM_API_KEY`. The key stays there and never goes into Git.
3. Under Settings, Networking, choose Generate Domain. That is the public link.

After that, everything merged into `main` goes online by itself.

The server stops calling Sarvam once it has spent about 100 credits in a day, so that strangers cannot use them all up.
Set `CREDITS_A_DAY` to change that. A restart sets the count back to zero. Each visitor also gets 20 requests a minute.
On a host other than Railway, change `_visitor` in `server.py` to read the header that holds the visitor's address.
Otherwise everyone shares one limit.

## Answer on WhatsApp

This is optional. Without these settings the bot is off, and everything else works.

1. At [developers.facebook.com](https://developers.facebook.com), create an app with the WhatsApp use case. It comes with a
   test number, which can answer up to five phones that you add.
2. Add these next to `SARVAM_API_KEY`: `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_ID` (its ID, not the number itself),
   `WHATSAPP_APP_SECRET`, and `WHATSAPP_VERIFY_TOKEN`, which is any long word that you make up.
3. On a host other than Railway, set `PUBLIC_URL` to the address of the site.
4. In the app's webhook settings, enter `https://your-site/api/whatsapp` and the same word. Subscribe to `messages`.

The token that Meta shows first stops working within hours.

## How it works

| Part | Uses |
|---|---|
| Speech to text, with local place names as hints | Saaras v4 |
| Sentences to steps | Sarvam 105B |
| Steps to places on the street map | our own engine |
| Choosing the question that helps most | our own code |
| Asking it aloud | Bulbul v4 |

## Privacy

Directions can describe someone's home, so our server does not store or log them, or any recordings. Speech and
directions are sent to Sarvam to be understood. A link for a rider holds the directions after its `#`, a part that
browsers do not send to servers. The rider's page then sends the steps to our server to draw the way, which keeps nothing.
Anyone who has the link can see the place.

Messages to the WhatsApp bot pass through Meta. We do not store or log them, or the numbers that they come from.

## Files

- `src/thereabouts/sarvam.py`: the calls to Sarvam
- `src/thereabouts/steps.py`: the shared format
- `src/thereabouts/parse.py`: turns what someone said into steps
- `src/thereabouts/parse_check.py`: measures how often those steps are right (uses credits)
- `src/thereabouts/phrases.py`: most of the sentences it uses, with their correct steps
- `src/thereabouts/landmarks.py`: matches what people say to kinds and names of places
- `src/thereabouts/streets.py`: the street network
- `src/thereabouts/engine.py`: follows and scores the routes that fit
- `src/thereabouts/bench.py`: measures how close the pin lands on made-up routes
- `src/thereabouts/accuracy.py`: measures how close it lands on real people's directions (uses credits)
- `src/thereabouts/questions.py`: picks the question to ask, and moves the pin after the answer
- `src/thereabouts/questions_check.py`: measures how much the questions help
- `src/thereabouts/server.py`: the web server
- `src/thereabouts/whatsapp.py`: the WhatsApp bot
- `web/`: the page
- `src/thereabouts/areas.py`: the areas we cover, with their example directions and local names
- `src/thereabouts/fetch_map.py`: downloads a fresh copy of an area's map
- `src/thereabouts/check.py`: checks your key
- `data/`: the saved map of each area
- `directions/example.txt`: how to write down directions for the accuracy test

## Map data

The map in `data/` is © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) and is
available under the Open Database License. Phone numbers, emails and other contact details are removed.
The street picture in `web/public/map/` is a cutout of the [Protomaps](https://protomaps.com) map, made from the same
data under the same license. Its Noto Sans fonts are under the SIL Open Font License, included there.
