# Where things stand

Updated 29 December 2026.

Person A (vibhav-14) has the map engine. Person B (architjagadeb) has the voice and web page.

- Step 1 (repository and environment) is done. Sarvam 105B and Bulbul have been called with a real key.
  Saaras has only been tested against a fake server.
- Steps 2 and 3 (map data and map engine) are done.
- Step 5 (sentences to steps) works, in `parse.py`. Two versions were built at the same time and
  combined. See below for how reliable it is.
- The live map page, voice input and spoken questions are built. See `web/README.md`.
- There are two areas, Indiranagar and Lajpat Nagar in Delhi. See "Areas" below.
- The pin can be dragged, the words are checked, and directions go out in Kannada or Hindi. See "Sending" below.
- The app is ready to go online, see "Public link" below. Someone has to sign in to Railway and add the key.
- Next: directions from real people in both areas, which architjagadeb collects. The accuracy test is ready for them.

## Using the engine from the web page

```python
from thereabouts.engine import MapEngine
from thereabouts.streets import StreetMap

engine = MapEngine(StreetMap.load())        # once, when the server starts. load(AREAS["lajpat-nagar"]) for Delhi
answer = engine.locate(directions)          # again after every phrase, with everything said so far
answer.spots                                # the dots: lat, lon, share
answer.best                                 # the pin, or None
```

The words Sarvam 105B should use for a landmark's kind are `TOLD` in `landmarks.py`. The engine knows more
kinds than that (`KINDS`).

## Public link

The steps are in the README. Railway was the best free host on 27 December: no card, a whole processor, always awake
during its 30-day trial, and servers in Singapore. Render and Koyeb give a tenth of a processor, which would make an
answer take about 6 seconds. Hugging Face now wants a paid plan for apps like this.

- The server needs about 190 MB of memory. Limited to one processor on our own computer, 15 replies at the same moment
  took under 4 seconds.
- One try costs about 0.3 credits: mostly the speech, then the spoken questions. Reading a sentence costs 0.02.
- `Sarvam` counts what every call costs and stops at `CREDITS_A_DAY`. New calls to Sarvam that go through `_post` are
  counted by themselves, if their text is in `text` or `input`, or they report `usage`.
- After the trial, the free plan sleeps when nobody visits and may not allow choosing Singapore. If a deployment fails
  then, take `multiRegionConfig` out of `railway.json`.
- The container itself has not been built on our computers. Its steps were run one by one in a clean folder.

## Sending

- `clear.py` checks whether the words alone lead to the pin, because the person who gets them has not answered our
  questions. They are clear when 60% of the score is within 100 m of the pin (`CLEAR`, `IN_SIGHT`). Otherwise it
  suggests a landmark, but only one that really helps (`HELPS`). It uses no credits, so it has its own request limit.
- `retell.py` translates the steps we understood, not what was said. `is_safe` then looks for every turn, count,
  distance, side and name. If one is lost it tries once more with codes for the names, and then gives up.
- Directions with a count past "fifth" are not translated, because we could not check them.
- The server only speaks a translation that comes with its own ticket, so nobody can have other sentences spoken on
  our credits. Tickets stop working when the server restarts, and would not work across several copies of it.
- The WhatsApp message also has a link for the rider (`link.ts`, `Ride.tsx`, `/api/open`). The understood steps, the pin
  and the language are in the link, after the `#`. The sender's exact words are not. A link is about 330 letters long.
- Opening a link in Kannada or Hindi translates the steps again, so it costs credits. If they have run out, the rider
  still gets the English steps, the map and the pin.
- Changing the order of the list in `link.ts` breaks links that were already sent.
- Translating and speaking both count towards `CREDITS_A_DAY`, at 0.002 credits a letter.

## The WhatsApp bot

`whatsapp.py` talks to Meta, and `/api/whatsapp` in `server.py` answers. The setup steps are in the README. It has been
tried with a pretend Meta and the real Sarvam, but **not yet with real WhatsApp messages**.

- It remembers nothing between messages, so it does not ask our yes and no questions. It asks for a better description.
- Nobody says which area they mean. The names decide (`_areas_for`). If both fit, it sends a link for each.
- A circle wider than 500 m (`TOO_WIDE`) gets no link.
- Voice notes go to Saaras as a whole file, which allows 30 seconds. The website allows 45.
- `trip_link` writes the same link as `tripLink` in `link.ts`. A test compares them.
- To let anyone use it, register a phone number of our own with Meta. Meta's rules also ask for a way to reach a person.

## Voice notes

The browser opens the file (`note.ts`) and sends it through `/api/listen`, like the microphone but 8 times faster. The
server cannot tell the difference. On one made-up sentence in WhatsApp's format (Ogg Opus), Saaras wrote the same words
at 1, 2, 4 and 8 times the speed and all at once. It has not been tried on a real person's voice note yet.

- Only the first 45 seconds are used. `LONGEST` is in both `note.ts` and `server.py`.
- Older iPhones may not open Ogg Opus. The page then says that it could not open the file.

## Areas

`areas.py` describes each area: centre, example directions, names for Saaras to listen for, and `known_as` for streets
and places that people call something else ("Mahatma Gandhi Marg" is the Ring Road). The page, the server and the
accuracy test pick up a new area by themselves. `bench` and `questions_check` take `--area`.

Lajpat Nagar was added on 26 December. Of the 12 parts of Delhi we looked at, it is one of the best covered, and people
know its markets. Rajouri Garden and Dwarka have under 350 places each, too few to use. The part around GTB Nagar
(Hudson Lane, Kamla Nagar) is as good, if we ever need students' directions.

| Made-up routes, 600 each | Typical error | Within 50 m | After questions | Circle held the place |
|---|---|---|---|---|
| Indiranagar | 37 m | 60% | 60% to 71% | 91% |
| Lajpat Nagar | 52 m | 49% | 56% to 60% | 89% |

The first two columns are from `bench` (seed 7) and the others from `questions_check` (seed 77), which uses other routes.

- Questions help less in Delhi because only 13% of its street sections have a name on the map, against 51%. "Is it on
  this street?" is our most useful question. People there say blocks instead ("C Block"), which we do not ask about.
- Delhi words we added: red light, lal batti, barat ghar, Def Col, GK, South Ex, LSR. The words are for every area.
- "Lajpat Nagar metro gate 2" used to find gate 2 of Kailash Colony, so the number of a metro gate is now ignored.
- A different block letter or number rules a name out: "GK M Block market" is not N Block market.
- A U-turn is dropped, because the steps only have left, right and straight.
- Amar Colony market and most colonies are not on the map as landmarks.

## Matching landmarks

- A name with a kind ("Toit", bar) means that place. Other bars get almost nothing. `sharpen` in the server did
  this before and is gone, because `StreetMap.find` now does it.
- When we do not know the name, places of the kind still count a little. "Raj Medical" is some pharmacy.
- Everyday words are never names: "tea stall", "statue", "water tank". Add missing ones to `ALIASES`.
- The last word of a name can differ from the map: "SBI bank", "Shirdi Saibaba mandir".
- "BDA Complex" and "Leela Palace" used to match any complex or palace. Our map data has neither. The page says
  so, unless 105B also gave a kind, such as hotel. Then every hotel counts a little.
- The map now has flyovers, water tanks, roundabouts and railway crossings. There is no fire station here.
- 105B is not told about all the kinds (`TOLD`). It writes "water tank" as the name, and we understand that.
  Sentences are read as well as before: 3 to 5 mistakes in 54 check sentences over three runs, 3 or 4 before.

On 420 made-up routes where people say a name with a kind, the pin is within 50 m in 62%, the same as with
`sharpen` and against 57% without either (210 of those routes). The gain is in the words, which made-up routes
do not use.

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

## How much to trust each clue

The settings at the top of `engine.py` say how much a mistake counts against a route. On 26 December we moved each
one up and down on 300 made-up routes from careful, typical and careless people. Nothing clearly put more pins
within 50 m, so they stayed as they were. Two of them might gain a little if lowered (`MISSED`, `FORGOTTEN`), but
that would trust landmarks more, and we do not know how many of the shops people mention are missing from our map.
Real directions should settle it. When to stop asking (`SURE`) and how far to believe a reply made no clear
difference either.

One setting is new. `ELSEWHERE`: when someone starts from "a bank", or from a bank whose name we do not have, there
is a 10% chance that it is one our map lacks. Before, the engine was certain it was one of ours.

| Start is not on our map | Before | Now | Routes |
|---|---|---|---|
| Within 50 m, no questions | 20% | 25% | 60 |
| Within 50 m, after questions | 25% | 31% | 48 |

These are few routes, so the gain is only roughly known. Starts that are on our map came out the same, give or take
one route. A start with a name that we know is still trusted fully.

The circle on the page aims to hold the place 80% of the time (`LIKELY` in `server.py`). After questions it held it on:

- 91% of the 600 routes in the README.
- 82% for typical people and 77% for careless ones on a harder set of 100 routes each, where people also miscount
  turns and name shops that our map does not have. When the circle was 150 m or less, 91% and 78%.

`questions_check` prints the first of these. The page no longer gets dots with under 2% of the best dot's score
(`FAINTEST`), because they were too faint to see but made the map look dusty.

## The accuracy test on real people

`accuracy.py` reads directions and their real spots from text files, and prints a table for the README. `--chart`
draws the chart. No real directions have been tested yet.

1. Copy `directions/example.txt` to `directions/first.txt` and put the first 10 directions in it. Run it with
   `--show`, which lists each one, what was understood, and a map link from the real spot to the pin. Use these to
   fix problems.
2. Put the rest in `directions/rest.txt`. Do not look at them one by one or tune on them. Near the end, run it
   once on that file alone, without `--show`. That is the figure to publish.

To combine both people's files, name them all in one command. Git ignores everything in `directions/` except the
example, so send files to each other some other way.

- Replies from 105B are kept in `out/replies.json`, so only new sentences cost anything. Changing the instructions
  in `parse.py` asks again for all of them. Delete the file after the hackathon, along with the directions.
- It compares us with searching for the starting landmark and with searching for the last one. The last one is a
  fair rival: when someone ends with "Toit ke paas", searching for Toit is hard to beat.
- The row "after its questions" uses the same pretend person as `questions_check`, five times per direction.
- It starts from typed text, so mistakes in hearing speech are not measured.

## Known gaps

- "Opposite", "beside" and "behind" all count as "near".
- "Left after the post office" and "start at the post office, then left" can give pins far apart when there
  are several post offices.
- 105B sometimes calls "chai ki dukaan" or "nai ki dukaan" a grocery shop, and "theka" a bar.
- Routes ignore one-way streets.
- The accuracy test has no speech mistakes in it. Step 8 is the honest test.

Commit every day between 5:30 AM and midnight IST. Final submission is the night of 29 December.
