"""The WhatsApp bot with a fake Meta, a fake Sarvam and the real maps. No network, no key."""

import base64
import hashlib
import hmac
import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from thereabouts import server
from thereabouts.sarvam import SarvamError, SpentToday, TooLong
from thereabouts.steps import Directions, End, Landmark, Move
from thereabouts.whatsapp import HELP, SETTINGS, SORRY, TOO_LONG, UNKNOWN, VAGUE, WhatsApp, trip_link

NUMBER = "919800000001"
TOIT = Directions(Landmark("bar", "Toit"), end=End(Landmark("pharmacy"), "opposite"))


class Meta:
    """Remembers what we sent, and hands out one recording."""

    def __init__(self):
        self.sent, self.status = [], 200

    def __call__(self, request):
        assert request.headers["authorization"] == "Bearer token"
        if request.method == "POST":
            assert request.url.path == "/v27.0/555/messages"
            self.sent.append(json.loads(request.content))
            return httpx.Response(self.status, json={})
        if request.url.path == "/v27.0/voice-1":
            return httpx.Response(200, json={"url": "https://media.example/voice", "file_size": 5})
        return httpx.Response(200, content=b"sound")


@pytest.fixture
def chat(monkeypatch):
    """Sends a message as Meta would, and gives what we answered."""
    meta = Meta()
    chat = WhatsApp("token", "555", "secret", "word", "https://x.example", httpx.MockTransport(meta))
    monkeypatch.setattr(server.WhatsApp, "from_env", classmethod(lambda cls: chat))
    monkeypatch.setattr(server.Sarvam, "from_env", classmethod(lambda cls: cls("test-key")))
    with TestClient(server.app) as client:
        def say(id="1", signature=None, **message):
            message = {"id": id, "from": NUMBER, "timestamp": str(int(time.time())), "type": "text", **message}
            value = {"metadata": {"phone_number_id": "555"}, "messages": [message]}
            body = json.dumps({"entry": [{"changes": [{"field": "messages", "value": value}]}]}).encode()
            ours = "sha256=" + hmac.new(b"secret", body, hashlib.sha256).hexdigest()
            meta.sent.clear()
            reply = client.post("/api/whatsapp", content=body, headers={"x-hub-signature-256": signature or ours})
            return reply.status_code, list(meta.sent)
        say.client, say.meta = client, meta
        yield say


@pytest.fixture
def understood(monkeypatch):
    """Sets what 105B answers, and remembers what it was asked."""
    asked = []

    def answers(result):
        async def fake(_, said):
            asked.append(said)
            if isinstance(result, Exception):
                raise result
            return result
        monkeypatch.setattr(server, "to_steps", fake)
        return asked
    return answers


def text(words):
    return {"text": {"body": words}}


def area_of(link):
    letters = link.split("#to=")[1]
    return json.loads(base64.urlsafe_b64decode(letters + "=" * (-len(letters) % 4)))[0]


def said_back(sent):
    [message] = sent
    return message["text"]["body"] if message["type"] == "text" else message["interactive"]["body"]["text"]


def test_meta_can_check_that_the_address_is_ours(chat):
    ask = {"hub.mode": "subscribe", "hub.challenge": "42", "hub.verify_token": "word"}
    assert chat.client.get("/api/whatsapp", params=ask).text == "42"
    assert chat.client.get("/api/whatsapp", params={**ask, "hub.verify_token": "guess"}).status_code == 403


def test_a_text_gets_a_button_that_shows_the_way(chat, understood):
    understood(TOIT)
    status, [answer] = chat(**text("Toit ke paas, medical ke saamne"))
    assert status == 200 and answer["to"] == NUMBER and answer["interactive"]["type"] == "cta_url"
    button = answer["interactive"]["action"]["parameters"]
    assert button["url"].startswith("https://x.example/#to=") and len(button["display_text"]) <= 20
    assert "1. From Toit\n2. Opposite a pharmacy" in said_back([answer])


def test_a_voice_note_is_written_down_first(chat, understood, monkeypatch):
    async def transcribe(self, recording, keyterms):
        assert recording == b"sound" and 0 < len(keyterms) <= 50
        return "Toit se left"
    monkeypatch.setattr(server.Sarvam, "transcribe", transcribe)
    asked = understood(TOIT)
    _, sent = chat(type="audio", audio={"id": "voice-1", "voice": True})
    assert asked == ["Toit se left"] and sent[0]["type"] == "interactive"


def test_someone_with_a_username_gets_an_answer_without_their_number(chat, understood):
    understood(TOIT)
    _, [answer] = chat(**{"from": None}, from_user_id="IN.1", **text("Toit se left"))
    assert answer["recipient"] == "IN.1" and "to" not in answer


def test_only_meta_can_send_us_messages(chat, understood):
    asked = understood(TOIT)
    assert chat(signature="sha256=0", **text("Toit se left")) == (403, [])
    assert chat(signature="ಕ".encode(), **text("Toit se left")) == (403, [])
    assert asked == []


def test_a_message_that_comes_twice_is_answered_once(chat, understood):
    understood(TOIT)
    assert len(chat(id="same", **text("Toit se left"))[1]) == 1
    assert chat(id="same", **text("Toit se left")) == (200, [])


def test_old_messages_and_reactions_are_left_alone(chat, understood):
    understood(TOIT)
    assert chat(id="a", timestamp=str(int(time.time()) - 3600), **text("Toit se left")) == (200, [])
    assert chat(id="b", type="reaction", reaction={"emoji": "👍"}) == (200, [])


@pytest.mark.parametrize("message", [text("hi"), text("hello there"), {"type": "image", "image": {"id": "9"}}])
def test_anything_else_gets_help(chat, understood, message):
    understood(Directions())
    assert said_back(chat(**message)[1]).startswith(HELP[:40])


@pytest.mark.parametrize("problem, answer", [
    (SpentToday(), str(SpentToday())), (SarvamError("secret 9800000001"), SORRY), (TooLong("30"), TOO_LONG)])
def test_problems_are_explained_and_nothing_private_is_logged(chat, understood, capsys, problem, answer):
    understood(problem)
    assert said_back(chat(**text("Sharma ji ke ghar se left"))[1]) == answer
    logged = capsys.readouterr().out
    assert not any(private in logged for private in ("98000", "Sharma", "secret"))


def test_an_answer_that_meta_refuses_does_not_break_anything(chat, understood, capsys):
    understood(TOIT)
    chat.meta.status = 400
    assert chat(**text("Toit se left"))[0] == 200
    assert "refused: 400" in capsys.readouterr().out


def test_a_guess_that_is_too_wide_gets_no_link(chat, understood):
    understood(Directions(Landmark("temple"), (Move("left"),)))
    assert said_back(chat(**text("mandir se left"))[1]).startswith(VAGUE[:30])


def test_the_area_comes_from_the_names(chat, understood, monkeypatch):
    understood(Directions(Landmark("metro_station", "Kailash Colony metro"), (Move("left", nth=2),)))
    [answer] = chat(id="1", **text("Kailash Colony metro se doosra left"))[1]
    assert area_of(answer["interactive"]["action"]["parameters"]["url"]) == "lajpat-nagar"
    understood(TOIT)                # which looks a little like "Kidz Toy Box" in Delhi
    [answer] = chat(id="4", **text("Toit se left"))[1]
    assert area_of(answer["interactive"]["action"]["parameters"]["url"]) == "indiranagar"
    understood(Directions(Landmark("temple"), (Move("left"),)))
    monkeypatch.setattr(server, "TOO_WIDE", 9999)
    both = said_back(chat(id="2", **text("mandir se left"))[1])
    assert both.count("https://x.example/#to=") == 2 and "Delhi" in both and "Bengaluru" in both
    understood(Directions(Landmark(None, "Zzyqx Vvrk")))
    assert said_back(chat(id="3", **text("Zzyqx Vvrk se left"))[1]).startswith(UNKNOWN[:30])


def test_one_person_cannot_use_up_the_credits(chat, understood, monkeypatch):
    monkeypatch.setattr(server, "PER_VISITOR", 1)
    asked = understood(TOIT)
    assert "1. From Toit" in said_back(chat(id="1", **text("Toit se left"))[1])
    assert said_back(chat(id="2", **text("Toit se left"))[1]) == server.BUSY and len(asked) == 1


def test_the_link_is_the_one_that_the_page_writes():
    """The text comes from `tripLink` in web/src/link.ts, run with the same directions."""
    said = Directions(Landmark(None, "हल्दीराम"), (Move("left", nth=2), Move("right", Landmark("temple"), metres=50)),
                      End(Landmark("gurudwara"), "opposite"))
    assert trip_link("https://x.example", "lajpat-nagar", said, (28.555612, 77.23899), 40) == (
        "https://x.example/#to=WyJsYWpwYXQtbmFnYXIiLFsyOC41NTU2MTIsNzcuMjM4OTldLDQwLDAsbnVsbCxbbnVsbCwi4KS54K"
        "Sy4KWN4KSm4KWA4KSw4KS-4KSuIl0sW1sibGVmdCIsbnVsbCwyLG51bGxdLFsicmlnaHQiLFsidGVtcGxlIixudWxsXSxudWxsLD"
        "UwXV0sW1siZ3VydWR3YXJhIixudWxsXSwib3Bwb3NpdGUiLG51bGxdLG51bGxd")


def test_the_bot_is_off_without_its_settings(monkeypatch, capsys):
    for name in (*SETTINGS, "PUBLIC_URL", "RAILWAY_PUBLIC_DOMAIN"):
        monkeypatch.delenv(name, raising=False)
    assert WhatsApp.from_env() is None and capsys.readouterr().out == ""
    monkeypatch.setenv("WHATSAPP_TOKEN", "hidden-token")
    assert WhatsApp.from_env() is None
    told = capsys.readouterr().out
    assert "WHATSAPP_PHONE_ID" in told and "hidden-token" not in told
    with TestClient(server.app) as client:
        assert client.post("/api/whatsapp", content=b"{}").status_code == 403
        assert client.get("/api/start").status_code == 200
    for name in SETTINGS:
        monkeypatch.setenv(name, "x")
    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "x.up.railway.app")
    assert WhatsApp.from_env().site == "https://x.up.railway.app"
