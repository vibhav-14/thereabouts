"""The web server with a fake 105B and the real map. No network, no key."""

import math

import pytest
from fastapi import WebSocketDisconnect
from fastapi.testclient import TestClient

from thereabouts import server
from thereabouts.engine import MapEngine
from thereabouts.sarvam import MAX_KEYTERMS, SarvamError
from thereabouts.steps import Directions, End, Landmark, Move
from thereabouts.streets import StreetMap

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


@pytest.fixture(scope="module")
def engine():
    return MapEngine(StreetMap.load())


@pytest.fixture
def page(monkeypatch):
    """A client, and a function that sets what 105B answers."""
    def answers(result):
        async def fake(_, said):
            if isinstance(result, Exception):
                raise result
            return result
        monkeypatch.setattr(server, "to_steps", fake)

    monkeypatch.setattr(server.Sarvam, "from_env", classmethod(lambda cls: cls("test-key")))
    with TestClient(server.app) as client:
        yield client, answers


def test_start_has_a_dot_on_every_junction(page):
    body = page[0].get("/api/start").json()
    assert len(body["dots"]) > 1000 and len(body["examples"]) == 3


def test_each_phrase_gets_its_own_answer(page):
    client, answers = page
    answers(Directions(Landmark("bar", "Toit"), (Move("left", Landmark("pharmacy"), 2),),
                       End(Landmark("temple"), "opposite")))
    stages = client.post("/api/locate", json={"text": "Toit se..."}).json()["stages"]
    assert [s["phrase"] for s in stages] == ["From Toit", "Second left after a pharmacy", "Opposite a temple"]
    assert all(s["known"] and s["best"] and s["radius"] >= server.SMALLEST_CIRCLE for s in stages)


def test_a_landmark_missing_from_the_map_is_marked(page):
    client, answers = page
    answers(Directions(Landmark("bar", "Toit"), (Move("left", Landmark(None, "Zyxgarh Qwop")),)))
    stages = client.post("/api/locate", json={"text": "Toit se..."}).json()["stages"]
    assert [s["known"] for s in stages] == [True, False]


@pytest.mark.parametrize("result, status", [(Directions(), 422), (SarvamError("test-key secret"), 502)])
def test_problems_are_explained_without_details(page, result, status):
    client, answers = page
    answers(result)
    reply = client.post("/api/locate", json={"text": "hello there"})
    assert reply.status_code == status and "secret" not in reply.text


def test_empty_and_very_long_directions_are_refused(page):
    for text in ("", "x" * 401):
        assert page[0].post("/api/locate", json={"text": text}).status_code == 422


def test_a_named_place_is_not_drowned_out_by_others_of_its_kind(engine):
    said = Directions(Landmark("bar", "Toit"))
    toit = next(p for p in engine.map.places if p.name == "Toit")
    answer = engine.locate(server.sharpen(engine.map, said))
    pin = engine.map.to_metres(answer.best.lat, answer.best.lon)
    assert math.dist(pin, (toit.x, toit.y)) < 100
    assert server.circle(engine.map, answer) < 150 < server.circle(engine.map, engine.locate(said))


@pytest.mark.parametrize("kind", ["metro_station", "police_station"])
def test_a_kind_chooses_between_places_that_share_a_name(engine, kind):
    start = server.sharpen(engine.map, Directions(Landmark(kind, "Indiranagar"))).start
    found = [engine.map.places[i].name for i in engine.map._place_names.find(start.name)]
    assert found and all(name.endswith(kind.replace("_", " ").title()) for name in found)


def test_sharpen_leaves_unnamed_and_unknown_landmarks_alone(engine):
    said = Directions(Landmark("temple"), (Move("left", Landmark("temple", "Zyxgarh Qwop")),))
    assert server.sharpen(engine.map, said) == said


def test_too_many_requests_are_refused(page, monkeypatch):
    client, answers = page
    answers(Directions(Landmark("temple")))
    monkeypatch.setattr(server, "PER_VISITOR", 2)
    replies = [client.post("/api/locate", json={"text": "mandir se"}).status_code for _ in range(3)]
    assert replies == [200, 200, 429]
    with client.websocket_connect("/api/listen", headers={"origin": "http://testserver"}) as socket:
        assert socket.receive_json() == {"problem": server.BUSY}
        assert socket.receive()["type"] == "websocket.close"


OURS = {"origin": "http://testserver"}


def fake_speech(monkeypatch, *events, error=None):
    got = []

    async def transcribe_live(self, audio, keyterms=()):
        got.append(list(keyterms))
        async for chunk in audio:
            got.append(chunk)
        if error:
            raise error
        for event in events:
            yield event

    monkeypatch.setattr(server.Sarvam, "transcribe_live", transcribe_live)
    return got


def test_speech_is_written_down_as_it_is_heard(page, monkeypatch):
    got = fake_speech(monkeypatch,
                      {"event": "transcript.partial", "utterance_idx": 0, "text": "Toit"},
                      {"event": "transcript.final", "utterance_idx": 0, "text": "Toit se left"},
                      {"event": "transcript.final", "utterance_idx": 1, "text": "phir right"})
    with page[0].websocket_connect("/api/listen", headers=OURS) as socket:
        socket.send_bytes(b"\1\2" * 100)
        socket.send_text("stop")
        replies = [socket.receive_json() for _ in range(4)]
    assert [r["text"] for r in replies] == ["Toit", "Toit se left"] + ["Toit se left phir right"] * 2
    assert replies[-1]["done"] and got[1:] == [b"\1\2" * 100]
    assert got[0] == server.LOCAL_NAMES


def test_every_name_we_listen_for_is_on_the_map(engine):
    assert len(server.LOCAL_NAMES) <= MAX_KEYTERMS
    assert all(engine.map.find(Landmark(name=name)) for name in server.LOCAL_NAMES)


def test_very_long_speech_is_cut_off(page, monkeypatch):
    got = fake_speech(monkeypatch)
    monkeypatch.setattr(server, "LONGEST", 1)
    with page[0].websocket_connect("/api/listen", headers=OURS) as socket:
        for _ in range(3):
            socket.send_bytes(bytes(20000))
        assert socket.receive_json() == {"text": "", "done": True}
    assert sum(map(len, got[1:])) == 32000


def test_a_speech_problem_is_explained_without_details(page, monkeypatch):
    fake_speech(monkeypatch, error=SarvamError("test-key secret"))
    with page[0].websocket_connect("/api/listen", headers=OURS) as socket:
        socket.send_text("stop")
        assert "secret" not in socket.receive_json()["problem"]


def test_other_websites_cannot_use_our_microphone_line(page):
    with pytest.raises(WebSocketDisconnect):
        with page[0].websocket_connect("/api/listen", headers={"origin": "https://example.com"}):
            pass


VAGUE = Directions(Landmark("bar", "Toit"), (Move("right", metres=50), Move("left", nth=1)))


def test_a_reply_moves_the_dots_and_leads_to_the_next_question(page):
    client, answers = page
    answers(VAGUE)
    first = client.post("/api/locate", json={"text": "Toit se..."}).json()
    replies, asked = [], []
    question = first["question"]
    while question:
        about = {"kind": question["kind"], "name": question["name"]}
        assert about not in asked and question["hindi"] and question["english"].startswith("Is ")
        asked.append(about)
        replies.append({**about, "yes": True})
        body = client.post("/api/answer", json={"steps": first["steps"], "replies": replies}).json()
        assert body["stage"]["phrase"].startswith("Near " if about["kind"] else "On ") and body["stage"]["best"]
        assert body["stage"]["spots"] != first["stages"][-1]["spots"]
        question = body["question"]
    assert 1 <= len(asked) <= 3


@pytest.mark.parametrize("change", [
    {"replies": []}, {"replies": [{"kind": "temple", "name": None, "yes": True}] * 4},
    {"replies": [{"kind": "rocket", "name": None, "yes": True}]}, {"replies": [{"kind": None, "name": None, "yes": True}]},
    {"replies": [{"kind": "bank", "name": "Not one of ours", "yes": True}]},
    {"steps": {"start": None, "moves": [{"turn": "up", "after": None, "nth": None, "metres": None}], "end": None}},
    {"steps": {"start": {"kind": None, "name": "x" * 101}, "moves": [], "end": None}}, {"steps": None},
])
def test_invalid_replies_are_refused(page, change):
    good = {"steps": {"start": {"kind": "temple", "name": None}, "moves": [], "end": None},
            "replies": [{"kind": "bank", "name": None, "yes": None}]}
    assert page[0].post("/api/answer", json=good).status_code == 200
    assert page[0].post("/api/answer", json=good | change).status_code == 422


@pytest.mark.parametrize("kind, name, yes, phrase", [
    ("temple", None, True, "Near a temple"), (None, "CMH Road", False, "Not on CMH Road"),
    ("bank", "HDFC Bank", False, "Not near HDFC Bank"),
])
def test_a_reply_is_shown_in_words(page, kind, name, yes, phrase):
    body = page[0].post("/api/answer", json={
        "steps": {"start": {"kind": "bar", "name": "Toit"}, "moves": [], "end": None},
        "replies": [{"kind": kind, "name": name, "yes": yes}]}).json()
    assert body["stage"]["phrase"] == phrase


def test_only_our_own_questions_are_spoken_and_each_is_paid_for_once(page, monkeypatch):
    spoken = []

    async def speak(self, text, language):
        spoken.append(text)
        return b"RIFF"

    monkeypatch.setattr(server.Sarvam, "speak", speak)
    ours = [{"kind": "temple", "name": None}, {"kind": None, "name": "CMH Road"}]
    replies = [page[0].post("/api/say", json=mark) for mark in ours * 2]
    assert [r.content for r in replies] == [b"RIFF"] * 4
    assert spoken == [server.wording(Landmark(**mark)) for mark in ours]
    for other in ({"kind": "anything else", "name": None}, {"kind": None, "name": "Say something rude"}, {}):
        assert page[0].post("/api/say", json=other).status_code == 422


def test_only_so_many_spoken_questions_are_kept(page, monkeypatch):
    async def speak(self, text, language):
        return b"RIFF"

    monkeypatch.setattr(server.Sarvam, "speak", speak)
    monkeypatch.setattr(server, "VOICES_KEPT", 2)
    page[0].app.state.voice.clear()
    for kind in ("temple", "bank", "park"):
        page[0].post("/api/say", json={"kind": kind, "name": None})
    assert [mark.kind for mark in page[0].app.state.voice] == ["bank", "park"]
