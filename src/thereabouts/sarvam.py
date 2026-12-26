"""The Sarvam calls we use: chat with a fixed reply format, live speech-to-text, and speech."""

import asyncio
import base64
import json
import os
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from urllib.parse import urlencode

import httpx
import websockets

API = "https://api.sarvam.ai"
STT_URL = "wss://api.sarvam.ai/speech-to-text-realtime/ws"
RETRY = {429, 502, 503}
SAMPLE_RATE = 16000
FRAME_BYTES = 3200        # 100 ms of 16 kHz mono 16-bit audio
MAX_KEYTERMS = 50
MAX_KEYTERM_LENGTH = 64


class SarvamError(RuntimeError):
    pass


def load_key() -> str:
    key = os.environ.get("SARVAM_API_KEY", "")
    env = Path(__file__).resolve().parents[2] / ".env"
    if not key and env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "SARVAM_API_KEY":
                key = value.strip().strip("\"'")
    if not key:
        raise SarvamError("No key found. Copy .env.example to .env and paste your Sarvam key there.")
    return key


class Sarvam:
    def __init__(self, key: str, transport: httpx.AsyncBaseTransport | None = None,
                 backoff: float = 1.0):
        self.key = key
        self.backoff = backoff
        self.http = httpx.AsyncClient(
            base_url=API, headers={"api-subscription-key": key}, timeout=60, transport=transport
        )

    @classmethod
    def from_env(cls) -> "Sarvam":
        return cls(load_key())

    async def __aenter__(self) -> "Sarvam":
        return self

    async def __aexit__(self, *_) -> None:
        await self.http.aclose()

    async def _post(self, path: str, body: dict) -> dict:
        for attempt in range(4):
            response = await self.http.post(path, json=body)
            if response.status_code not in RETRY or attempt == 3:
                break
            await asyncio.sleep(self.backoff * 2 ** attempt)
        if response.is_error:
            raise SarvamError(f"{path} returned {response.status_code}: {response.text[:300]}")
        return response.json()

    async def ask_json(self, instructions: str, text: str, name: str, schema: dict,
                       examples: Sequence[tuple[str, str]] = (), effort: str | None = None) -> dict:
        """Asks Sarvam 105B for a reply that matches a JSON schema.

        examples are (text, reply) pairs. effort None turns thinking off, which keeps replies fast.
        """
        shown = [{"role": role, "content": content} for pair in examples
                 for role, content in zip(("user", "assistant"), pair)]
        data = await self._post("/v2/chat/completions", {
            "model": "sarvam-105b",
            "messages": [{"role": "system", "content": instructions}, *shown,
                         {"role": "user", "content": text}],
            "response_format": {"type": "json_schema", "json_schema": {
                "name": name, "strict": True, "schema": schema}},
            "reasoning_effort": effort,
            "temperature": 0,
            "max_tokens": 1000 if effort is None else 3000,
        })
        choice = data["choices"][0]
        content = choice["message"].get("content")
        if not content or choice.get("finish_reason") == "length":
            raise SarvamError(f"105B gave no complete answer ({choice.get('finish_reason')})")
        return json.loads(content)

    async def speak(self, text: str, language: str, speaker: str = "shubh_hi_customer", codec: str = "wav") -> bytes:
        data = await self._post("/text-to-speech", {
            "text": text, "language_code": language, "model": "bulbul:v4-flash", "speaker": speaker,
            "output_audio_codec": codec})
        return base64.b64decode(data["audios"][0])

    async def translate(self, text: str, language: str) -> str:
        """From English, in the casual way people speak, which keeps names and words like "left" as they are."""
        data = await self._post("/translate", {
            "input": text, "source_language_code": "en-IN", "target_language_code": language,
            "model": "mayura:v1", "mode": "modern-colloquial"})
        return data["translated_text"]

    async def transcribe_live(self, audio: AsyncIterator[bytes], language: str = "auto",
                              keyterms: Sequence[str] = (), url: str = STT_URL
                              ) -> AsyncIterator[dict]:
        """Yields transcript.partial and transcript.final events while audio streams in.

        keyterms are local names to listen for, such as shops and streets.
        """
        if len(keyterms) > MAX_KEYTERMS or any(len(k) > MAX_KEYTERM_LENGTH for k in keyterms):
            raise ValueError(f"Saaras takes up to {MAX_KEYTERMS} keyterms of "
                             f"{MAX_KEYTERM_LENGTH} characters each")
        params = {
            "language_code": language, "model": "saaras:v4", "stream_type": "fast",
            "encoding": "linear16", "sample_rate": SAMPLE_RATE,
        }
        if keyterms:
            params["keyterms"] = json.dumps(list(keyterms), ensure_ascii=False)
        headers = {"API-SUBSCRIPTION-KEY": self.key}
        async with websockets.connect(f"{url}?{urlencode(params)}", additional_headers=headers) as ws:
            sender = asyncio.create_task(_send_audio(ws, audio))
            try:
                async for raw in ws:
                    event = json.loads(raw)
                    kind = event.get("event", "")
                    if kind.startswith("transcript."):
                        yield event
                    elif kind == "error" and event.get("is_fatal"):
                        raise SarvamError(f"speech-to-text: {event.get('message')}")
                    elif kind == "session.end":
                        break
            finally:
                sender.cancel()
                await asyncio.gather(sender, return_exceptions=True)


async def _send_audio(ws, audio: AsyncIterator[bytes]) -> None:
    async for chunk in audio:
        for i in range(0, len(chunk), FRAME_BYTES):
            frame = base64.b64encode(chunk[i: i + FRAME_BYTES]).decode()
            await ws.send(json.dumps({"event": "audio_input", "audio": frame}))
    await ws.send(json.dumps({"event": "end"}))
