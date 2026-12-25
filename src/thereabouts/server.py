"""The web server: serves the page, writes down speech, and turns directions into dots and a pin.

    uv run uvicorn thereabouts.server:app --reload

Directions and recordings are never stored or logged, because they may describe someone's home.
"""

import asyncio
import math
import time
from collections import deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict, replace
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .engine import Answer, MapEngine
from .parse import to_steps
from .questions import MOST_QUESTIONS, Questions, Reply, a_kind, in_english, wording
from .sarvam import SAMPLE_RATE, Sarvam, SarvamError
from .steps import Directions, End, Landmark, Move
from .streets import StreetMap

PAGE = Path(__file__).resolve().parents[2] / "web" / "dist"
LIKELY = 0.8            # the circle holds this much of the score
SMALLEST_CIRCLE = 40    # metres. The engine treats places closer than this as one
EXAMPLES = (                # real walks through the saved map
    "Shirdi Sai Baba Temple se teesra right, phir pharmacy ke baad left, mobile shop ke saamne",
    "मिरांडा पब्लिक स्कूल से सीधा, कैम्ब्रिज स्कूल के बाद बाएं, फिर शिव सदन के बाद बाएं, सबरी कैफे के पास",
    "Methodist Church se left, phir Wildcraft ke baad right, King Burger Cafeteria ke paas",
)
LONGEST = 45            # seconds of speech
QUIET = 10              # seconds without any audio before we stop waiting
PER_VISITOR = 20        # requests a minute. Speaking once takes two
EVERYONE = 600          # requests an hour, so that strangers cannot use up our credits
# Names people are likely to say here. Saaras listens out for them, and takes up to 50.
LOCAL_NAMES = [
    "Indiranagar Metro Station", "Swami Vivekananda Road", "CMH Road", "100 Feet Road", "80 Feet Road",
    "12th Main Road", "Indiranagar Double Road", "Jeevan Bhima Nagar", "Halasuru", "Doopanahalli",
    "Defence Colony", "HAL 2nd Stage", "Thippasandra", "Toit", "Corner House",
    "Chinmaya Mission Hospital", "ESI Hospital", "Shirdi Sai Baba Temple", "Muthyalamma Temple",
    "Raghavendra Swamy Mutt", "Sri Krishna Temple", "Methodist Church", "Miranda Public School",
    "New Horizon Public School", "Cambridge School", "Indiranagar Police Station",
    "Indiranagar Post Office", "Indiranagar Club", "BDA Complex", "Empire", "Truffles",
    "Glen's Bakehouse", "Third Wave Coffee", "Starbucks", "Cafe Coffee Day", "Domino's",
    "Apollo Pharmacy", "MedPlus", "Wildcraft", "The Humming Tree", "Max Mueller Bhavan",
    "King Burger Cafeteria", "Sabari Cafe", "Shiv Sadan", "Anjappar", "Fatty Bao",
    "Hole in the Wall Cafe", "Adyar Ananda Bhavan", "Leela Palace", "Sri Udupi Park",
]
VOICES_KEPT = 200       # spoken questions kept in memory, so that each is paid for once
ORDINAL = {1: "First", 2: "Second", 3: "Third"}


BUSY = "Too many requests just now. Wait a minute and try again."


class Said(BaseModel):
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


class Replies(BaseModel):
    steps: Steps
    replies: list[OneReply] = Field(min_length=1, max_length=MOST_QUESTIONS)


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


@asynccontextmanager
async def _lifespan(app: FastAPI):
    app.state.engine = MapEngine(StreetMap.load())
    app.state.questions = Questions(app.state.engine.map)
    app.state.voice = {}            # landmark -> the question about it, spoken
    app.state.limit = Limit()
    app.state.sarvam = None
    yield
    if app.state.sarvam:
        await app.state.sarvam.__aexit__()


app = FastAPI(title="Thereabouts", lifespan=_lifespan)


@app.get("/api/start")
def start(request: Request) -> dict:
    """Every junction, because before anyone speaks the place could be anywhere."""
    streets = request.app.state.engine.map
    return {
        "centre": streets.centre,
        "dots": [_rounded(*streets.to_lat_lon(*streets.points[p]))
                 for p, links in enumerate(streets.links) if len(links) > 2],
        "examples": EXAMPLES,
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
    stages, question = await asyncio.to_thread(_first_answer, state, directions)
    if not stages:
        raise HTTPException(422, "No landmark or turn found in that. Start from a place you know, then add the turns.")
    return {"stages": stages, "steps": asdict(directions), "question": question}


@app.post("/api/answer")
async def answer(body: Replies, request: Request) -> dict:
    """The new dots and pin after a reply, and the next question if one would still help."""
    state = request.app.state
    if not state.limit.allows(_visitor(request)):
        raise HTTPException(429, BUSY)
    said = Directions.from_dict(body.steps.model_dump())
    replies = tuple(Reply(_ours(state, r), r.yes) for r in body.replies)
    return await asyncio.to_thread(_next_answer, state, said, replies)


@app.post("/api/say")
async def say(mark: Mark, request: Request) -> Response:
    """Speaks one of our own questions. It takes a landmark, not a sentence, so nobody can make it say other things.

    A POST, because addresses end up in server logs, and a shop or street could show where someone lives.
    """
    state = request.app.state
    about = _ours(state, mark)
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


@app.websocket("/api/listen")
async def listen(socket: WebSocket) -> None:
    """Takes 16 kHz mono 16-bit audio, then the text "stop". Sends back the words as they are heard."""
    if urlsplit(socket.headers.get("origin", "")).netloc != socket.headers.get("host"):
        await socket.close(1008)                                # another website is using our server
        return
    await socket.accept()
    state = socket.app.state
    heard: dict[int, str] = {}
    if not state.limit.allows(_visitor(socket)):
        await socket.send_json({"problem": BUSY})
        await socket.close()
        return
    try:
        async with asyncio.timeout(LONGEST + 15):
            async for event in _sarvam(state).transcribe_live(_microphone(socket), keyterms=LOCAL_NAMES):
                heard[event.get("utterance_idx", 0)] = event.get("text", "")
                await socket.send_json({"text": _joined(heard)})
        await socket.send_json({"text": _joined(heard), "done": True})
    except WebSocketDisconnect:
        return
    except Exception as error:      # anything else would leave the page waiting for ever
        print(f"listen failed: {type(error).__name__}")
        try:
            await socket.send_json({"problem": "Could not hear that. Try again, or type the directions."})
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
    return state.sarvam


def _ours(state, mark: Mark) -> Landmark:
    """The landmark, if it is one that we ask about."""
    about = Landmark(mark.kind, mark.name)
    if about not in state.questions.ours:
        raise HTTPException(422, "That is not one of our questions.")
    return about


def _visitor(connection: Request | WebSocket) -> str:
    return connection.client.host if connection.client else ""


def sharpen(streets: StreetMap, said: Directions) -> Directions:
    """Looks up named landmarks by name alone when the map has that name.

    With a kind as well, "Toit, a bar" also gives every other bar some of the score. There can be so many
    that they drown out the real Toit. The kind only helps to choose between places that share a name.
    """
    def by_name(landmark: Landmark | None) -> Landmark | None:
        if not (landmark and landmark.name and landmark.kind) or not streets.find(Landmark(name=landmark.name)):
            return landmark
        find = streets._place_names.find
        named = find(landmark.name)
        said = landmark.name.lower().split()
        full = " ".join([landmark.name, *(w for w in landmark.kind.split("_") if w not in said)])
        hits = find(full)
        if hits and all(i in named for i in hits):      # "Indiranagar" and "metro station"
            return Landmark(name=full)
        names = {streets.places[i].name for i in named if landmark.kind in streets.places[i].kinds}
        return Landmark(name=names.pop() if len(names) == 1 else landmark.name)

    return replace(
        said, start=by_name(said.start),
        moves=tuple(replace(m, after=by_name(m.after)) for m in said.moves),
        end=said.end and replace(said.end, near=by_name(said.end.near)))


def _first_answer(state, said: Directions) -> tuple[list[dict], dict | None]:
    stages = _stages(state.engine, said)
    find = sharpen(state.engine.map, said)
    return stages, _question(state.questions.next(state.engine.locate(find), said)) if stages else None


def _next_answer(state, said: Directions, replies: tuple[Reply, ...]) -> dict:
    now = state.questions.narrow(state.engine.locate(sharpen(state.engine.map, said)), replies)
    about = replies[-1].about
    where = "near" if about.kind else "on"
    phrase = f"{where.capitalize() if replies[-1].yes else f'Not {where}'} {describe(about)}"
    return {"stage": _stage(state.engine.map, phrase, True, now),
            "question": _question(state.questions.next(now, said, replies))}


def _question(about: Landmark | None) -> dict | None:
    return about and {**asdict(about), "hindi": wording(about), "english": in_english(about)}


def _stages(engine: MapEngine, said: Directions) -> list[dict]:
    """The answer after each phrase, so the page can show the doubt shrinking."""
    find = sharpen(engine.map, said)
    parts: list[tuple[str, Directions]] = []
    if said.start:
        parts.append((f"From {describe(said.start)}", Directions(find.start)))
    for i, move in enumerate(said.moves, 1):
        parts.append((describe_move(move), Directions(find.start, find.moves[:i])))
    if said.end and (said.end.near or said.end.metres):
        parts.append((describe_end(said.end), find))
    streets = engine.map
    return [_stage(streets, phrase, _known(streets, so_far), engine.locate(so_far)) for phrase, so_far in parts]


def _stage(streets: StreetMap, phrase: str, known: bool, answer: Answer) -> dict:
    return {
        "phrase": phrase,
        "known": known,
        "spots": [[*_rounded(s.lat, s.lon), round(s.share, 5)] for s in answer.spots],
        "best": answer.best and _rounded(answer.best.lat, answer.best.lon),
        "radius": circle(streets, answer),
    }


def _known(streets: StreetMap, so_far: Directions) -> bool:
    """False if the newest phrase names a landmark that the map does not have."""
    if so_far.end:
        newest = so_far.end.near
    else:
        newest = so_far.moves[-1].after if so_far.moves else so_far.start
    return newest is None or streets.find(newest) is not None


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
    text = ", ".join(words)
    return text[0].upper() + text[1:]


def _rounded(lat: float, lon: float) -> list[float]:
    return [round(lat, 6), round(lon, 6)]


if PAGE.exists():
    app.mount("/", StaticFiles(directory=PAGE, html=True))
