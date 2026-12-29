"""Checks our requests against the shapes in Sarvam's docs. No network, no key."""

import asyncio
import base64
import json
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import websockets

from thereabouts.sarvam import Sarvam, SarvamError, SpentToday, TooLong
from thereabouts.steps import SCHEMA


def client(handler):
    return Sarvam("test-key", httpx.MockTransport(handler), backoff=0)


def chat_reply(content, finish="stop"):
    return httpx.Response(200, json={
        "choices": [{"message": {"content": content}, "finish_reason": finish}]})


def test_105b_is_asked_for_the_fixed_format():
    def handler(request):
        body = json.loads(request.content)
        assert request.url.path == "/v2/chat/completions"
        assert request.headers["api-subscription-key"] == "test-key"
        assert body["model"] == "sarvam-105b"
        assert body["reasoning_effort"] is None
        assert body["response_format"] == {"type": "json_schema", "json_schema": {
            "name": "directions", "strict": True, "schema": SCHEMA}}
        assert body["messages"][-1] == {"role": "user", "content": "seedha jao"}
        return chat_reply('{"moves": []}')

    reply = asyncio.run(client(handler).ask_json("rules", "seedha jao", "directions", SCHEMA))
    assert reply == {"moves": []}


@pytest.mark.parametrize("content, finish", [(None, "stop"), ('{"moves": [', "length")])
def test_incomplete_105b_reply_is_an_error(content, finish):
    with pytest.raises(SarvamError, match="no complete answer"):
        asyncio.run(client(lambda r: chat_reply(content, finish)).ask_json("", "x", "d", SCHEMA))


def test_retries_when_busy_then_succeeds():
    replies = [429, 503, 200]

    def handler(request):
        assert json.loads(request.content)["model"] == "bulbul:v4-flash"
        return httpx.Response(replies.pop(0), json={"audios": [base64.b64encode(b"ok").decode()]})

    assert asyncio.run(client(handler).speak("hi", "en-IN")) == b"ok"
    assert replies == []


def test_bad_key_fails_at_once_without_leaking_it():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(403, json={"error": {"code": "invalid_api_key_error"}})

    with pytest.raises(SarvamError) as error:
        asyncio.run(client(handler).speak("hi", "en-IN"))
    assert len(calls) == 1 and "test-key" not in str(error.value)


def test_each_call_adds_what_it_costs():
    def handler(request):
        if request.url.path == "/text-to-speech":
            return httpx.Response(200, json={"audios": [""]})
        reply = chat_reply("{}").json()
        return httpx.Response(200, json={**reply, "usage": {"prompt_tokens": 1000, "completion_tokens": 100}})

    async def both(sarvam):
        await sarvam.speak("x" * 50, "hi-IN")
        await sarvam.ask_json("", "x", "d", SCHEMA)

    sarvam = client(handler)
    asyncio.run(both(sarvam))
    assert sarvam.spent == pytest.approx(0.1 + 0.0125)


def test_a_translation_counts_towards_the_limit():
    async def twice(sarvam):
        assert await sarvam.translate("x" * 50, "kn-IN") == "ok"
        with pytest.raises(SpentToday):
            await sarvam.translate("x", "kn-IN")

    sarvam = client(lambda request: httpx.Response(200, json={"translated_text": "ok"}))
    sarvam.a_day = 0.1
    asyncio.run(twice(sarvam))
    assert sarvam.spent == pytest.approx(0.1)


def test_a_voice_note_is_sent_as_a_file_and_counted():
    def handler(request):
        assert request.url.path == "/speech-to-text" and b"audio/ogg\r\n" in request.content
        assert b"saaras:v4" in request.content and "मंदिर".encode() in request.content
        return httpx.Response(200, json={"transcript": "mandir ke peeche"})

    sarvam = client(handler)
    assert asyncio.run(sarvam.transcribe(b"sound", ["मंदिर"])) == "mandir ke peeche"
    assert sarvam.spent == pytest.approx(0.245)


@pytest.mark.parametrize("message, kind", [
    ("Audio duration exceeds the maximum limit of 30 seconds. Please use the batch API", TooLong), ("Failed", SarvamError)])
def test_a_voice_note_that_is_too_long_can_be_told_apart(message, kind):
    with pytest.raises(SarvamError) as error:
        asyncio.run(client(lambda _: httpx.Response(400, json={"error": {"message": message}})).transcribe(b"sound"))
    assert type(error.value) is kind


def test_nothing_is_sent_after_the_limit_until_the_next_day(monkeypatch):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"audios": [""]})

    def at(utc):
        monkeypatch.setattr("thereabouts.sarvam.time.time", lambda: utc)

    async def scenario():
        sarvam = client(handler)
        sarvam.a_day = 0.1
        at(18 * 3600)                           # 11:30 at night in India
        await sarvam.speak("x" * 50, "hi-IN")   # costs 0.1
        with pytest.raises(SpentToday):
            await sarvam.speak("x", "hi-IN")
        with pytest.raises(SpentToday):
            async for _ in sarvam.transcribe_live(None):
                pass
        assert len(calls) == 1
        at(18.75 * 3600)                        # 15 minutes past midnight
        await sarvam.speak("x", "hi-IN")

    asyncio.run(scenario())
    assert len(calls) == 2


def run_against_fake_stt(server_events, audio, keyterms=(), sarvam=None):
    async def scenario():
        received = []

        async def server(ws):
            received.append(ws.request.path)
            async for raw in ws:
                message = json.loads(raw)
                received.append(message)
                if message["event"] == "end":
                    for event in server_events:
                        await ws.send(json.dumps(event))

        async def microphone():
            yield audio

        async with websockets.serve(server, "127.0.0.1", 0) as running:
            port = running.sockets[0].getsockname()[1]
            events = [e async for e in (sarvam or Sarvam("k")).transcribe_live(
                microphone(), keyterms=keyterms, url=f"ws://127.0.0.1:{port}")]
        return received, events

    return asyncio.run(asyncio.wait_for(scenario(), 10))


def test_live_transcript_round_trip():
    received, events = run_against_fake_stt([
        {"event": "vad.speech_start", "utterance_idx": 0},
        {"event": "transcript.partial", "utterance_idx": 0, "text": "mandir"},
        {"event": "transcript.final", "utterance_idx": 0, "text": "mandir ke peeche"},
        {"event": "session.end"},
    ], b"\x01\x02" * 4000, keyterms=["ಇಂದಿರಾನಗರ", "80 Feet Road"])
    query = parse_qs(urlsplit(received[0]).query)
    assert query["model"] == ["saaras:v4"] and query["sample_rate"] == ["16000"]
    assert json.loads(query["keyterms"][0]) == ["ಇಂದಿರಾನಗರ", "80 Feet Road"]
    sent = b"".join(base64.b64decode(m["audio"]) for m in received[1:] if m["event"] == "audio_input")
    assert sent == b"\x01\x02" * 4000
    assert [e["text"] for e in events] == ["mandir", "mandir ke peeche"]


def test_speech_is_paid_for_by_the_minute():
    sarvam = Sarvam("k")
    run_against_fake_stt([{"event": "session.end"}], bytes(32000 * 30), sarvam=sarvam)
    assert sarvam.spent == pytest.approx(0.49 / 2)


def test_too_many_keyterms_are_refused_before_connecting():
    with pytest.raises(ValueError, match="50 keyterms"):
        run_against_fake_stt([], b"\0\0", keyterms=["x"] * 51)


def test_fatal_stt_error_is_raised():
    with pytest.raises(SarvamError, match="no credits"):
        run_against_fake_stt([{"event": "error", "is_fatal": True, "message": "no credits"}], b"\0\0")
