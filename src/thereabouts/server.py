"""The web server: serves the page, writes down speech, and turns directions into dots and a pin.

    uv run uvicorn thereabouts.server:app --reload

Directions and recordings are never stored or logged, because they may describe someone's home.
"""

import asyncio
import hashlib
import hmac
import math
import os
import secrets
import time
from collections import deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from functools import cache
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

import httpx
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .areas import AREAS, HOME, Area
from .clear import check
from .engine import Answer, MapEngine, Spot
from .parse import to_steps
from .questions import MOST_QUESTIONS, Questions, Reply, a_kind, in_english, landmarks_in, whereabouts, wording
from .retell import LANGUAGES, retell
from .sarvam import MAX_KEYTERMS, SAMPLE_RATE, Sarvam, SarvamError, SpentToday, TooLong, load_key
from .spotting import Spotter
from .steps import Directions, End, Landmark, Move
from .streets import HALF_RIGHT, StreetMap
from .way import way
from .whatsapp import BOTH, FOUND, HELP, ROUGH, SORRY, TOO_LONG, UNKNOWN, VAGUE, Message, WhatsApp, trip_link

PAGE = Path(__file__).resolve().parents[2] / "web" / "dist"
LIKELY = 0.8            # the circle holds this much of the score
FAINTEST = 0.02         # leave out dots with less than this much of the best dot's score: nobody can see them
SMALLEST_CIRCLE = 40    # metres. The engine treats places closer than this as one
SURE_CIRCLE = 150       # metres. A larger circle is too unsure to draw the way to the pin
TOO_WIDE = 500          # metres. A link to a larger circle than this would help nobody on WhatsApp
LONGEST = 45            # seconds of speech
QUIET = 10              # seconds without any audio before we stop waiting
PER_VISITOR = 20        # requests a minute. Speaking once takes two
EVERYONE = 3000         # requests an hour. More than one visitor can make, so that nobody can shut out the rest
CREDITS_A_DAY = 100     # so that strangers cannot use them all up. About 300 tries. Set CREDITS_A_DAY to change it
VOICES_KEPT = 200       # spoken questions kept in memory, so that each is paid for once
ALIKE = 0.1             # two areas fit equally well if the names match this closely in both
ORDINAL = {1: "First", 2: "Second", 3: "Third"}


BUSY = "Too many requests just now. Wait a minute and try again."


class InArea(BaseModel):
    area: Literal[*AREAS] = HOME.key


class Said(InArea):
    text: str = Field(min_length=3, max_length=400)


# The steps we understood go to the page and come back with each reply, so that nothing is kept here.
Words = Annotated[str, Field(max_length=100)]
Metres = Annotated[float, Field(ge=0, le=100_000)]


class Mark(BaseModel):
    kind: Words | None
    name: Words | None


class Turn(BaseModel):
    turn: Literal["left", "right", "straight"]
    after: Mark | None
    nth: Annotated[int, Field(ge=0, le=100)] | None
    metres: Metres | None


class Last(BaseModel):
    near: Mark | None
    side: Literal["opposite", "beside", "behind"] | None
    metres: Metres | None


class Steps(BaseModel):
    start: Mark | None
    moves: list[Turn] = Field(max_length=20)
    end: Last | None


class OneReply(Mark):
    yes: bool | None


class Aloud(InArea, Mark):
    pass


class Replies(InArea):
    steps: Steps
    replies: list[OneReply] = Field(min_length=1, max_length=MOST_QUESTIONS)


class Ready(InArea):
    """Directions with their final pin."""

    steps: Steps
    pin: tuple[Annotated[float, Field(ge=-90, le=90)], Annotated[float, Field(ge=-180, le=180)]]


class Opened(Ready):
    """What a link for the rider holds."""

    add: Mark | None = None
    sure: bool                      # whether the pin is our own and close enough to draw the way to it


class Retell(InArea):
    steps: Steps
    add: Mark | None = None
    language: Literal[*LANGUAGES]


class Retold(BaseModel):
    language: Literal[*LANGUAGES]
    text: str = Field(max_length=2500)
    ticket: str = Field(max_length=64)


class Limit:
    """Counts requests in memory. Enough for one small server."""

    def __init__(self):
        self.recent: deque[tuple[float, str]] = deque()

    def allows(self, visitor: str) -> bool:
        now = time.monotonic()
        while self.recent and now - self.recent[0][0] > 3600:
            self.recent.popleft()
        lately = sum(who == visitor and now - at < 60 for at, who in self.recent)
        if lately >= PER_VISITOR or len(self.recent) >= EVERYONE:
            return False
        self.recent.append((now, visitor))
        return True


class Guide:
    """Everything that knows one area."""

    def __init__(self, area: Area):
        self.area = area
        self.engine = MapEngine(StreetMap.load(area))
        self.questions = Questions(self.engine.map)


@cache
def guide(key: str) -> Guide:
    return Guide(AREAS[key])


@asynccontextmanager
async def _lifespan(app: FastAPI):
    for key in AREAS:
        guide(key)                  # now, so that nobody waits for it later
    try:
        load_key()
    except SarvamError as error:
        print(error)                # the page still opens, but it cannot understand anything
    app.state.voice = {}            # landmark -> the question about it, spoken
    app.state.limit = Limit()
    app.state.checks = Limit()      # these use no credits, so they do not count towards the other limit
    app.state.secret = secrets.token_bytes(32)
    app.state.sarvam = None
    app.state.whatsapp = WhatsApp.from_env()
    app.state.seen = deque(maxlen=1000)     # messages we have answered, because Meta may send one twice
    yield
    if app.state.whatsapp:
        await app.state.whatsapp.http.aclose()
    if app.state.sarvam:
        await app.state.sarvam.__aexit__()


app = FastAPI(title="Thereabouts", lifespan=_lifespan)
app.add_middleware(GZipMiddleware)      # the page is a quarter of the size, which matters on a phone


@app.exception_handler(SpentToday)
async def _spent_today(_: Request, error: SpentToday) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, 429)


@app.get("/api/start")
def start(area: str = HOME.key) -> dict:
    """Every junction, because before anyone speaks the place could be anywhere."""
    here = guide(_area(area))
    streets = here.engine.map
    return {
        "area": here.area.key,
        "areas": [{"key": other.key, "name": other.name} for other in AREAS.values()],
        "centre": streets.centre,
        "dots": [_rounded(*streets.to_lat_lon(*streets.points[p]))
                 for p, links in enumerate(streets.links) if len(links) > 2],
        "examples": here.area.examples,
    }


@app.post("/api/locate")
async def locate(said: Said, request: Request) -> dict:
    state = request.app.state
    if not state.limit.allows(_visitor(request)):
        raise HTTPException(429, BUSY)
    try:
        directions = await to_steps(_sarvam(state), said.text)
    except (SarvamError, httpx.HTTPError, ValueError, KeyError) as error:
        print(f"locate failed: {type(error).__name__}")      # never the directions themselves
        raise HTTPException(502, "Could not reach the language service. Try again in a moment.") from None
    found = await asyncio.to_thread(_first_answer, guide(said.area), directions)
    if not found["stages"]:
        raise HTTPException(422, "No landmark or turn found in that. Start from a place you know, then add the turns.")
    return {**found, "steps": asdict(directions)}


@app.post("/api/answer")
async def answer(body: Replies, request: Request) -> dict:
    """The new dots and pin after a reply, and the next question if one would still help."""
    state = request.app.state
    if not state.limit.allows(_visitor(request)):
        raise HTTPException(429, BUSY)
    here = guide(body.area)
    said = Directions.from_dict(body.steps.model_dump())
    replies = tuple(Reply(_ours(here, r), r.yes) for r in body.replies)
    return await asyncio.to_thread(_next_answer, here, said, replies)


@app.post("/api/say")
async def say(mark: Aloud, request: Request) -> Response:
    """Speaks one of our own questions. It takes a landmark, not a sentence, so nobody can make it say other things.

    A POST, because addresses end up in server logs, and a shop or street could show where someone lives.
    """
    state = request.app.state
    about = _ours(guide(mark.area), mark)
    audio = state.voice.get(about)
    if not audio:
        if not state.limit.allows(_visitor(request)):
            raise HTTPException(429, BUSY)
        try:
            audio = await _sarvam(state).speak(wording(about), "hi-IN")
        except (SarvamError, httpx.HTTPError, ValueError, KeyError) as error:
            print(f"say failed: {type(error).__name__}")
            raise HTTPException(502, "Could not reach the language service.") from None
        if len(state.voice) >= VOICES_KEPT:
            state.voice.pop(next(iter(state.voice)), None)      # the oldest
        state.voice[about] = audio
    return Response(audio, media_type="audio/wav")


@app.post("/api/clear")
async def clear(body: Ready, request: Request) -> dict:
    """Whether the words alone lead to the pin, and a landmark to add if they do not."""
    if not request.app.state.checks.allows(_visitor(request)):
        raise HTTPException(429, BUSY)
    here = guide(body.area)
    said = Directions.from_dict(body.steps.model_dump())
    found = await asyncio.to_thread(check, here.engine, here.questions, said, body.pin)
    return {"clear": found.clear, "places": found.places,
            "add": found.add and {**asdict(found.add), "english": whereabouts(found.add)}}


@app.post("/api/open")
async def open_link(body: Opened, request: Request) -> dict:
    """The phrases and the way for someone who was sent a link. The link holds the directions, so we keep nothing."""
    if not request.app.state.checks.allows(_visitor(request)):
        raise HTTPException(429, BUSY)
    here = guide(body.area)
    add = _ours(here, body.add) if body.add else None
    said = Directions.from_dict(body.steps.model_dump())
    phrases = [phrase for phrase, _ in _phrases(said)] + ([_capital(whereabouts(add))] if add else [])
    return {"phrases": phrases, "way": await asyncio.to_thread(way, here.engine, said, Spot(*body.pin, 1.0), body.sure)}


@app.post("/api/retell")
async def retell_it(body: Retell, request: Request) -> dict:
    """The directions in another language. The ticket lets the page ask for this text to be spoken."""
    state = request.app.state
    add = _ours(guide(body.area), body.add) if body.add else None
    if not state.limit.allows(_visitor(request)):
        raise HTTPException(429, BUSY)
    said = Directions.from_dict(body.steps.model_dump())
    try:
        text = await retell(_sarvam(state), said, add, LANGUAGES[body.language])
    except (SarvamError, httpx.HTTPError, ValueError, KeyError) as error:
        print(f"retell failed: {type(error).__name__}")
        raise HTTPException(502, "Could not reach the language service. Try again in a moment.") from None
    if not text:
        raise HTTPException(422, "Could not translate this without losing a turn or a name.")
    return {"text": text, "ticket": _ticket(state, body.language, text)}


@app.post("/api/retell/voice")
async def retell_aloud(body: Retold, request: Request) -> Response:
    """Speaks a translation that we made. Nothing is kept, so the page brings the text back with its ticket."""
    state = request.app.state
    if not hmac.compare_digest(_ticket(state, body.language, body.text).encode(), body.ticket.encode()):
        raise HTTPException(422, "That is not one of our translations.")
    if not state.limit.allows(_visitor(request)):
        raise HTTPException(429, BUSY)
    language = LANGUAGES[body.language]
    try:
        audio = await _sarvam(state).speak(body.text, language.code, language.voice, "mp3")
    except (SarvamError, httpx.HTTPError, ValueError, KeyError) as error:
        print(f"voice failed: {type(error).__name__}")
        raise HTTPException(502, "Could not reach the language service. Try again in a moment.") from None
    return Response(audio, media_type="audio/mpeg")


def _ticket(state, language: str, text: str) -> str:
    """Only we can make one, so nobody can have other sentences spoken on our credits."""
    return hmac.new(state.secret, f"{language}\n{text}".encode(), hashlib.sha256).hexdigest()


@app.get("/api/whatsapp")
def whatsapp_check(request: Request) -> PlainTextResponse:
    """Meta asks this once, to see that the address is ours."""
    chat, asked = request.app.state.whatsapp, request.query_params
    if not chat or not hmac.compare_digest(asked.get("hub.verify_token", "").encode(), chat.verify_word.encode()):
        raise HTTPException(403)
    return PlainTextResponse(asked.get("hub.challenge", ""))


@app.post("/api/whatsapp")
async def whatsapp(request: Request, later: BackgroundTasks) -> dict:
    """Takes messages from Meta. The answers go out afterwards, because Meta sends a message again if we are slow."""
    state = request.app.state
    body = await request.body()
    if not state.whatsapp or not state.whatsapp.is_from_meta(body, request.headers.get("x-hub-signature-256", "")):
        raise HTTPException(403)
    for message in state.whatsapp.messages(body):
        if message.id not in state.seen:
            state.seen.append(message.id)
            later.add_task(_answer_message, state, message)
    return {}


async def _answer_message(state, message: Message) -> None:
    # Their number is not kept, not even in memory
    who = hmac.new(state.secret, message.sender.encode(), hashlib.sha256).hexdigest()
    link = None
    try:
        text, link = await _found_for(state, message) if state.limit.allows(who) else (BUSY, None)
    except TooLong:
        text = TOO_LONG
    except SpentToday as error:
        text = str(error)
    except Exception as error:      # anything else would leave them without an answer
        print(f"whatsapp failed: {type(error).__name__}")
        text = SORRY
    try:
        await state.whatsapp.send(message.to, text, link)
    except httpx.HTTPStatusError as error:
        print(f"whatsapp answer refused: {error.response.status_code}")
    except httpx.HTTPError as error:
        print(f"whatsapp answer failed: {type(error).__name__}")


async def _found_for(state, message: Message) -> tuple[str, str | None]:
    """The answer to one message, and the link for its button."""
    areas = " and ".join(area.name for area in AREAS.values())
    help_them = HELP.format(example=HOME.examples[0], areas=areas), None
    said = message.text
    if message.voice:
        names = [name for area in AREAS.values() for name in area.listen_for[:MAX_KEYTERMS // len(AREAS)]]
        said = await _sarvam(state).transcribe(await state.whatsapp.recording(message.voice), names)
    if len(said.strip()) < 3:
        return help_them
    directions = await to_steps(_sarvam(state), said[:400])
    if not _phrases(directions):
        return help_them
    fitting = _areas_for(directions)
    if not fitting:
        return UNKNOWN.format(areas=areas), None
    links = []
    for here in fitting:
        last = (await asyncio.to_thread(_stages, here.engine, directions))[-1]
        if last["best"] and last["radius"] <= TOO_WIDE:
            links.append((here, last["radius"], trip_link(state.whatsapp.site, here.area.key, directions,
                                                          last["best"], last["radius"])))
    if not links:
        return VAGUE.format(areas=areas), None
    if len(fitting) > 1:
        return "\n\n".join([BOTH, *(f"{here.area.name}: {link}" for here, _, link in links)]), None
    _, radius, link = links[0]
    understood = "\n".join(f"{i}. {phrase}" for i, (phrase, _) in enumerate(_phrases(directions), 1))
    return f"{(FOUND if radius <= SURE_CIRCLE else ROUGH).format(radius=radius)}\n\n{understood}", link


def _areas_for(said: Directions) -> list[Guide]:
    """The area whose map fits the names best. Every area if there were none, such as "mandir se left"."""
    named = [landmark for landmark in landmarks_in(said) if landmark.name]
    maps = {key: guide(key).engine.map for key in AREAS}
    fits = {key: sum(_fit(streets, one) for one in named if streets.has_name(one)) for key, streets in maps.items()}
    best = max(fits.values())
    return [] if named and not best else [guide(key) for key, fit in fits.items() if fit > best - ALIKE]


@app.websocket("/api/listen")
async def listen(socket: WebSocket) -> None:
    """Takes 16 kHz mono 16-bit audio, then the text "stop". Sends back the words as they are heard.

    "heard" holds the landmarks that are new in them, from our own map, for the page to light up.
    """
    ours = socket.headers.get("host"), socket.headers.get("x-forwarded-host")      # a host may pass on the second
    if urlsplit(socket.headers.get("origin", "")).netloc not in ours:
        await socket.close(1008)                                # another website is using our server
        return
    await socket.accept()
    state = socket.app.state
    area = _area(socket.query_params.get("area"))
    names = AREAS[area].listen_for
    spotter = Spotter(guide(area).engine.map)
    heard: dict[int, str] = {}
    if not state.limit.allows(_visitor(socket)):
        await socket.send_json({"problem": BUSY})
        await socket.close()
        return
    try:
        async with asyncio.timeout(LONGEST + 15):
            async for event in _sarvam(state).transcribe_live(_microphone(socket), keyterms=names):
                heard[event.get("utterance_idx", 0)] = event.get("text", "")
                text = _joined(heard)
                await socket.send_json({"text": text, "heard": await asyncio.to_thread(spotter.new, text)})
        await socket.send_json({"text": _joined(heard), "done": True})
    except WebSocketDisconnect:
        return
    except Exception as error:      # anything else would leave the page waiting for ever
        print(f"listen failed: {type(error).__name__}")
        spent = isinstance(error, SpentToday)
        problem = str(error) if spent else "Could not hear that. Try again, or type the directions."
        try:
            await socket.send_json({"problem": problem})
        except (WebSocketDisconnect, RuntimeError):
            return
    await socket.close()


async def _microphone(socket: WebSocket) -> AsyncIterator[bytes]:
    left = LONGEST * SAMPLE_RATE * 2
    while left > 0:
        try:
            message = await asyncio.wait_for(socket.receive(), QUIET)
        except TimeoutError:
            return
        audio = message.get("bytes")
        if not audio:               # "stop", or the page was closed
            return
        yield audio[:left]
        left -= len(audio)


def _joined(heard: dict[int, str]) -> str:
    return " ".join(heard[i].strip() for i in sorted(heard)).strip()


def _sarvam(state) -> Sarvam:
    if state.sarvam is None:
        state.sarvam = Sarvam.from_env()
        state.sarvam.a_day = float(os.environ.get("CREDITS_A_DAY") or CREDITS_A_DAY)
    return state.sarvam


def _area(key: str | None) -> str:
    """The first area for an old or mistyped link, which is better than an error."""
    return key if key in AREAS else HOME.key


def _ours(here: Guide, mark: Mark) -> Landmark:
    """The landmark, if it is one that we ask about."""
    about = Landmark(mark.kind, mark.name)
    if about not in here.questions.ours:
        raise HTTPException(422, "That is not one of our questions.")
    return about


def _visitor(connection: Request | WebSocket) -> str:
    """On Railway everyone arrives through its proxy, which puts their own address in a header.

    Anywhere else we ignore the header, because a visitor could make it up.
    """
    if "RAILWAY_ENVIRONMENT_NAME" in os.environ and (address := connection.headers.get("x-real-ip")):
        return address
    return connection.client.host if connection.client else ""


def _first_answer(here: Guide, said: Directions) -> dict:
    stages = _stages(here.engine, said)
    if not stages:
        return {"stages": []}
    now = here.engine.locate(said)
    return {"stages": stages, "way": _way(here.engine, said, now), "question": _question(here.questions.next(now, said))}


def _way(engine: MapEngine, said: Directions, now: Answer) -> dict:
    if not now.best:
        return {"line": [], "landmarks": []}
    return way(engine, said, now.best, circle(engine.map, now) <= SURE_CIRCLE)


def _next_answer(here: Guide, said: Directions, replies: tuple[Reply, ...]) -> dict:
    now = here.questions.narrow(here.engine.locate(said), replies)
    about = replies[-1].about
    where = "near" if about.kind else "on"
    phrase = f"{where.capitalize() if replies[-1].yes else f'Not {where}'} {describe(about)}"
    return {"stage": _stage(here.engine.map, phrase, True, now),
            "way": _way(here.engine, said, now),
            "question": _question(here.questions.next(now, said, replies))}


def _question(about: Landmark | None) -> dict | None:
    return about and {**asdict(about), "hindi": wording(about), "english": in_english(about)}


def _phrases(said: Directions) -> list[tuple[str, Directions]]:
    """Each phrase in words, with everything said up to it."""
    parts: list[tuple[str, Directions]] = []
    if said.start:
        parts.append((f"From {describe(said.start)}", Directions(said.start)))
    for i, move in enumerate(said.moves, 1):
        parts.append((describe_move(move), Directions(said.start, said.moves[:i])))
    if said.end and (said.end.near or said.end.metres):
        parts.append((describe_end(said.end), said))
    return parts


def _stages(engine: MapEngine, said: Directions) -> list[dict]:
    """The answer after each phrase, so the page can show the doubt shrinking."""
    streets = engine.map
    return [_stage(streets, phrase, _known(streets, so_far), engine.locate(so_far)) for phrase, so_far in _phrases(said)]


def _stage(streets: StreetMap, phrase: str, known: bool, answer: Answer) -> dict:
    enough = FAINTEST * max((s.share for s in answer.spots), default=0.0)
    return {
        "phrase": phrase,
        "known": known,
        "spots": [[*_rounded(s.lat, s.lon), round(s.share, 5)] for s in answer.spots if s.share >= enough],
        "best": answer.best and _rounded(answer.best.lat, answer.best.lon),
        "radius": circle(streets, answer),
    }


def _known(streets: StreetMap, so_far: Directions) -> bool:
    """False if the newest phrase names a landmark that the map does not have."""
    if so_far.end:
        newest = so_far.end.near
    else:
        newest = so_far.moves[-1].after if so_far.moves else so_far.start
    if newest is None:
        return True
    # A named hotel that we do not have still finds every other hotel, but with a low score.
    return _fit(streets, newest) > HALF_RIGHT


def _fit(streets: StreetMap, landmark: Landmark) -> float:
    return max((streets.find(landmark) or {}).values(), default=0.0)


def circle(streets: StreetMap, answer: Answer) -> int:
    """Metres around the pin that hold most of the score."""
    if not answer.best:
        return 0
    pin = streets.to_metres(answer.best.lat, answer.best.lon)
    away = sorted((math.dist(pin, streets.to_metres(s.lat, s.lon)), s.share) for s in answer.spots)
    needed, held = LIKELY * sum(share for _, share in away), 0.0
    for metres, share in away:
        held += share
        if held >= needed:
            return max(SMALLEST_CIRCLE, math.ceil(metres / 10) * 10)
    return SMALLEST_CIRCLE


def describe(landmark: Landmark) -> str:
    return landmark.name or a_kind(landmark.kind)


def describe_move(move: Move) -> str:
    words = [ORDINAL.get(move.nth, f"{move.nth}th"), move.turn] if move.nth else [move.turn.capitalize()]
    if move.metres:
        words.append(f"in {move.metres:.0f} m" if move.turn != "straight" else f"{move.metres:.0f} m")
    if move.after:
        words.append(f"{'to' if move.turn == 'straight' else 'after'} {describe(move.after)}")
    return " ".join(words)


def describe_end(end: End) -> str:
    words = [f"{end.metres:.0f} m on"] if end.metres else []
    if end.near:
        words.append(f"{end.side or 'near'} {describe(end.near)}")
    return _capital(", ".join(words))


def _capital(text: str) -> str:
    return text[0].upper() + text[1:]


def _rounded(lat: float, lon: float) -> list[float]:
    return [round(lat, 6), round(lon, 6)]


if PAGE.exists():
    app.mount("/", StaticFiles(directory=PAGE, html=True))
