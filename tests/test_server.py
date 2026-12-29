"""The web server with a fake 105B and the real map. No network, no key."""

import math

import pytest
from fastapi import WebSocketDisconnect
from fastapi.testclient import TestClient

from thereabouts import server
from thereabouts.areas import AREAS, HOME
from thereabouts.engine import MapEngine
from thereabouts.sarvam import MAX_KEYTERMS, SarvamError, SpentToday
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


@pytest.mark.parametrize("asked, given", [("lajpat-nagar", "lajpat-nagar"), ("", "indiranagar"), ("atlantis", "indiranagar")])
def test_start_gives_the_area_asked_for(page, asked, given):
    body = page[0].get("/api/start", params={"area": asked}).json()
    assert body["area"] == given and body["centre"] == list(AREAS[given].centre)
    assert body["examples"] == list(AREAS[given].examples)
    assert [a["key"] for a in body["areas"]] == list(AREAS)


def test_directions_and_replies_use_the_chosen_area(page):
    client, answers = page
    answers(Directions(Landmark("market", "Defence Colony Market")))
    here = {"text": "Defence Colony market se...", "area": "lajpat-nagar"}
    found = client.post("/api/locate", json=here).json()
    assert found["stages"][0]["known"] and round(found["stages"][0]["best"][0]) == 29      # Delhi, not Bengaluru
    street = {"kind": None, "name": "Ring Road", "yes": True}
    reply = {"steps": found["steps"], "replies": [street]}
    assert client.post("/api/answer", json={**reply, "area": "lajpat-nagar"}).json()["stage"]["phrase"] == "On Ring Road"
    assert client.post("/api/answer", json=reply).status_code == 422                        # not a street in Indiranagar
    assert client.post("/api/locate", json={**here, "area": "atlantis"}).status_code == 422


def test_each_phrase_gets_its_own_answer(page):
    client, answers = page
    answers(Directions(Landmark("bar", "Toit"), (Move("left", Landmark("pharmacy"), 2),),
                       End(Landmark("temple"), "opposite")))
    found = client.post("/api/locate", json={"text": "Toit se..."}).json()
    stages = found["stages"]
    assert found["way"]["landmarks"][0]["name"] == "Toit"
    assert [s["phrase"] for s in stages] == ["From Toit", "Second left after a pharmacy", "Opposite a temple"]
    assert all(s["known"] and s["best"] and s["radius"] >= server.SMALLEST_CIRCLE for s in stages)


def test_a_landmark_missing_from_the_map_is_marked(page):
    client, answers = page
    unknown = [Landmark(None, "Zyxgarh Qwop"), Landmark("hotel", "Leela Palace")]
    answers(Directions(Landmark("bar", "Toit"), tuple(Move("left", mark) for mark in unknown), End(Landmark("bank"))))
    stages = client.post("/api/locate", json={"text": "Toit se..."}).json()["stages"]
    assert [s["known"] for s in stages] == [True, False, False, True]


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
    answer = engine.locate(said)
    pin = engine.map.to_metres(answer.best.lat, answer.best.lon)
    assert math.dist(pin, (toit.x, toit.y)) < 100
    assert server.circle(engine.map, answer) < 150


@pytest.mark.parametrize("start", [Landmark("metro_station"), Landmark("temple", "Shirdi Sai Baba Temple")])
def test_dots_too_faint_to_see_are_not_sent(engine, start):
    answer = engine.locate(Directions(start))
    sent = [share for *_, share in server._stage(engine.map, "", True, answer)["spots"]]
    assert 0 < len(sent) < len(answer.spots) / 2
    assert min(sent) >= 0.99 * server.FAINTEST * max(sent)


def test_too_many_requests_are_refused(page, monkeypatch):
    client, answers = page
    answers(Directions(Landmark("temple")))
    monkeypatch.setattr(server, "PER_VISITOR", 2)
    replies = [client.post("/api/locate", json={"text": "mandir se"}).status_code for _ in range(3)]
    assert replies == [200, 200, 429]
    with client.websocket_connect("/api/listen", headers={"origin": "http://testserver"}) as socket:
        assert socket.receive_json() == {"problem": server.BUSY}
        assert socket.receive()["type"] == "websocket.close"


@pytest.mark.parametrize("on_railway, last", [(True, 200), (False, 429)])
def test_visitors_are_told_apart_only_where_the_header_can_be_trusted(page, monkeypatch, on_railway, last):
    client, answers = page
    answers(Directions(Landmark("temple")))
    monkeypatch.setattr(server, "PER_VISITOR", 1)
    if on_railway:
        monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "production")
    else:
        monkeypatch.delenv("RAILWAY_ENVIRONMENT_NAME", raising=False)
    replies = [client.post("/api/locate", json={"text": "mandir se"}, headers={"x-real-ip": address}).status_code
               for address in ("1.1.1.1", "2.2.2.2")]
    assert replies == [200, last]


def test_one_visitor_cannot_use_up_the_requests_of_everyone():
    assert server.PER_VISITOR * 60 < server.EVERYONE


OURS = {"origin": "http://testserver"}


def test_visitors_are_told_when_the_credits_for_today_are_used_up(page, monkeypatch):
    client, _ = page
    monkeypatch.setenv("CREDITS_A_DAY", "0")
    told = str(SpentToday())
    reply = client.post("/api/locate", json={"text": "mandir ke saamne"})
    assert reply.status_code == 429 and reply.json() == {"detail": told}
    with client.websocket_connect("/api/listen", headers=OURS) as socket:
        assert socket.receive_json() == {"problem": told}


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


@pytest.mark.parametrize("link, names", [("", HOME.listen_for), ("?area=lajpat-nagar", AREAS["lajpat-nagar"].listen_for)])
def test_speech_is_written_down_as_it_is_heard(page, monkeypatch, link, names):
    got = fake_speech(monkeypatch,
                      {"event": "transcript.partial", "utterance_idx": 0, "text": "Toit"},
                      {"event": "transcript.final", "utterance_idx": 0, "text": "Toit se left"},
                      {"event": "transcript.final", "utterance_idx": 1, "text": "phir right"})
    with page[0].websocket_connect(f"/api/listen{link}", headers=OURS) as socket:
        socket.send_bytes(b"\1\2" * 100)
        socket.send_text("stop")
        replies = [socket.receive_json() for _ in range(4)]
    assert [r["text"] for r in replies] == ["Toit", "Toit se left"] + ["Toit se left phir right"] * 2
    if not link:
        assert [[m["name"] for m in r["heard"]] for r in replies[:3]] == [[], ["Toit"], []]
    assert replies[-1]["done"] and got[1:] == [b"\1\2" * 100]
    assert got[0] == list(names)


@pytest.mark.parametrize("key", AREAS)
def test_every_name_we_listen_for_is_on_the_map(key):
    names, streets = AREAS[key].listen_for, server.guide(key).engine.map
    assert len(names) <= MAX_KEYTERMS
    assert [name for name in names if not streets.find(Landmark(name=name))] == []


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
    for headers in ({"origin": "https://example.com"}, {}):
        with pytest.raises(WebSocketDisconnect):
            with page[0].websocket_connect("/api/listen", headers=headers):
                pass


def test_the_microphone_line_works_behind_a_host_that_renames_us(page, monkeypatch):
    fake_speech(monkeypatch)
    names = {"origin": "https://thereabouts.example", "x-forwarded-host": "thereabouts.example"}
    with page[0].websocket_connect("/api/listen", headers=names) as socket:
        socket.send_text("stop")
        assert socket.receive_json()["done"]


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


TOLD = {"start": {"kind": None, "name": "Toit"}, "moves": [{"turn": "left", "after": None, "nth": None, "metres": None}], "end": None}


def test_the_words_are_checked_against_the_pin(page):
    ask = {"steps": {**TOLD, "moves": []}, "pin": [12.979, 77.6406]}
    found = page[0].post("/api/clear", json=ask).json()
    assert found["clear"] and found["add"] is None
    vague = {"steps": {**TOLD, "start": {"kind": "temple", "name": None}}, "pin": [12.9716, 77.6412]}
    found = page[0].post("/api/clear", json=vague).json()
    assert not found["clear"] and (found["add"] is None or found["add"]["english"].startswith(("near ", "on ")))
    assert page[0].post("/api/clear", json={**ask, "pin": [912, 77]}).status_code == 422


SENT = Directions(Landmark("bar", "Toit"), (Move("left", Landmark("pharmacy"), 2),), End(Landmark("temple"), "opposite"))


def test_a_link_shows_the_rider_the_same_way(page):
    client, answers = page
    answers(SENT)
    found = client.post("/api/locate", json={"text": "Toit se..."}).json()
    link = {"steps": found["steps"], "pin": found["stages"][-1]["best"], "sure": bool(found["way"]["line"])}
    opened = client.post("/api/open", json=link).json()
    assert opened == {"phrases": [s["phrase"] for s in found["stages"]], "way": found["way"]}
    add = {"kind": None, "name": "CMH Road"}
    assert client.post("/api/open", json={**link, "add": add}).json()["phrases"][-1] == "On CMH Road"


def test_a_link_has_no_line_to_a_pin_that_someone_placed(page):
    link = {"steps": {**TOLD, "moves": []}, "pin": [12.979, 77.6406]}
    assert page[0].post("/api/open", json={**link, "sure": True}).json()["way"]["line"]
    assert page[0].post("/api/open", json={**link, "sure": False}).json()["way"]["line"] == []


@pytest.mark.parametrize("change", [
    {"pin": [912, 77]}, {"pin": None}, {"area": "atlantis"}, {"add": {"kind": None, "name": "Say something rude"}},
    {"steps": {**TOLD, "start": {"kind": None, "name": "x" * 101}}},
])
def test_broken_links_are_refused(page, change):
    assert page[0].post("/api/open", json={"steps": TOLD, "pin": [12.979, 77.6406], "sure": True, **change}).status_code == 422


def test_opening_links_does_not_use_up_the_requests_that_cost_credits(page, monkeypatch):
    monkeypatch.setattr(server, "PER_VISITOR", 2)
    client, answers = page
    answers(SENT)
    link = {"steps": TOLD, "pin": [12.979, 77.6406], "sure": True}
    assert [client.post("/api/open", json=link).status_code for _ in range(3)] == [200, 200, 429]
    assert client.post("/api/locate", json={"text": "Toit se..."}).status_code == 200


def test_only_our_own_translations_are_spoken(page, monkeypatch):
    spoken = []

    async def translate(self, text, language):
        return "Toit-ನಿಂದ start ಮಾಡಿ. Left turn ತಗೊಳ್ಳಿ."

    async def speak(self, text, language, speaker, codec):
        spoken.append((text, language, speaker, codec))
        return b"mp3"

    monkeypatch.setattr(server.Sarvam, "translate", translate)
    monkeypatch.setattr(server.Sarvam, "speak", speak)
    client = page[0]
    told = client.post("/api/retell", json={"steps": TOLD, "language": "kannada"}).json()
    ours = {"language": "kannada", **told}
    voice = client.post("/api/retell/voice", json=ours)
    assert voice.content == b"mp3" and voice.headers["content-type"] == "audio/mpeg"
    for change in ({"text": "Say something rude"}, {"language": "hindi"}, {"ticket": "0" * 64}, {"ticket": "ಕ"}):
        assert client.post("/api/retell/voice", json={**ours, **change}).status_code == 422
    assert spoken == [(told["text"], "kn-IN", "sahana_kn_customer", "mp3")]


def test_translations_and_their_voice_stop_when_the_credits_are_used_up(page, monkeypatch):
    monkeypatch.setenv("CREDITS_A_DAY", "0")
    client = page[0]
    ticket = server._ticket(client.app.state, "kannada", "Toit")
    for path, body in (("/api/retell", {"steps": TOLD, "language": "kannada"}),
                       ("/api/retell/voice", {"language": "kannada", "text": "Toit", "ticket": ticket})):
        reply = client.post(path, json=body)
        assert reply.status_code == 429 and reply.json()["detail"] == str(SpentToday())


def test_an_unsafe_translation_is_refused(page, monkeypatch):
    async def translate(self, text, language):
        return "Toit-ನಿಂದ start ಮಾಡಿ. Right turn ತಗೊಳ್ಳಿ."

    monkeypatch.setattr(server.Sarvam, "translate", translate)
    reply = page[0].post("/api/retell", json={"steps": TOLD, "language": "kannada"})
    assert reply.status_code == 422 and "without losing" in reply.json()["detail"]


@pytest.mark.parametrize("change", [
    {"language": "klingon"}, {"add": {"kind": None, "name": "Say something rude"}},
    {"steps": {**TOLD, "start": {"kind": None, "name": "x" * 101}}},
])
def test_other_languages_landmarks_and_long_names_are_refused(page, change):
    assert page[0].post("/api/retell", json={"steps": TOLD, "language": "kannada", **change}).status_code == 422
