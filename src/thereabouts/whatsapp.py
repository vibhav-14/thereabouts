"""Talks to WhatsApp through Meta's Cloud API: reads what people send us, and answers with a link that shows the way.

Nothing here is stored or logged, because messages may describe someone's home.
"""

import base64
import hashlib
import hmac
import json
import os
import time
from collections.abc import Iterator
from dataclasses import dataclass, field

import httpx

from .steps import Directions, Landmark

GRAPH = "https://graph.facebook.com/v27.0"
SETTINGS = ("WHATSAPP_TOKEN", "WHATSAPP_PHONE_ID", "WHATSAPP_APP_SECRET", "WHATSAPP_VERIFY_TOKEN")
LARGEST = 2_000_000     # bytes. 30 seconds of a voice note is about 100,000
TOO_OLD = 600           # seconds. Meta keeps trying for days, but nobody wants an answer that late
LONGEST_BODY = 1024     # letters above a button
ANSWERED = {"text", "audio", "image", "video", "document", "location", "sticker", "contacts"}   # not reactions

HELP = ("Send me the way to a place, as a voice note or a text, and I will find it on the map. For example:\n\n"
        "\"{example}\"\n\nI know {areas}. Voice notes can be up to 30 seconds long.")
FOUND = "Found it, likely within {radius} m of the pin. Forward this to whoever is coming."
ROUGH = ("This is only a rough guess, within about {radius} m. Add a landmark near the place, or another turn, "
         "and send it again.")
BOTH = "This could be in more than one area. Say a name that people there know, or pick one:"
UNKNOWN = "I could not find those names on my map. I know {areas}. Start from a well-known place there."
VAGUE = ("That fits too many places. Start from a landmark with a name, then add each turn and what is near the place. "
         "I know {areas}.")
TOO_LONG = "That voice note is too long. Please keep it under 30 seconds, or type the way."
SORRY = "Something went wrong on our side. Please try again in a minute."


@dataclass(frozen=True)
class Message:
    id: str
    sender: str = field(repr=False)
    to: dict = field(repr=False)        # how to address the answer
    text: str = field(default="", repr=False)
    voice: str | None = None            # Meta's number for the recording


class WhatsApp:
    def __init__(self, token: str, phone_id: str, app_secret: str, verify_word: str, site: str,
                 transport: httpx.AsyncBaseTransport | None = None):
        self.phone_id = phone_id
        self.app_secret = app_secret
        self.verify_word = verify_word
        self.site = site
        self.http = httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=20, transport=transport)

    @classmethod
    def from_env(cls) -> "WhatsApp | None":
        """None if it is not set up. The rest of the server works without it."""
        settings = [os.environ.get(name, "") for name in SETTINGS]
        host = os.environ.get("RAILWAY_PUBLIC_DOMAIN")
        site = os.environ.get("PUBLIC_URL", "").rstrip("/") or (f"https://{host}" if host else "")
        if all(settings) and site:
            return cls(*settings, site)
        if any(settings):
            missing = [name for name, value in zip(SETTINGS, settings) if not value] + ([] if site else ["PUBLIC_URL"])
            print(f"WhatsApp is off. Missing: {', '.join(missing)}")
        return None

    def is_from_meta(self, body: bytes, signature: str) -> bool:
        ours = "sha256=" + hmac.new(self.app_secret.encode(), body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(ours.encode(), signature.encode())

    def messages(self, body: bytes) -> Iterator[Message]:
        """What people sent us. Meta also reports that our answers were delivered and read, which we skip."""
        for entry in json.loads(body).get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})
                if value.get("metadata", {}).get("phone_number_id") != self.phone_id:
                    continue
                for one in value.get("messages", []):
                    # Someone with a username may keep their number to themselves
                    number, user = one.get("from"), one.get("from_user_id")
                    old = time.time() - float(one.get("timestamp", 0)) > TOO_OLD
                    if one.get("type") not in ANSWERED or old or not (number or user):
                        continue
                    yield Message(one["id"], number or user, {"to": number} if number else {"recipient": user},
                                  one.get("text", {}).get("body", ""), one.get("audio", {}).get("id"))

    async def recording(self, media: str) -> bytes:
        about = await self.http.get(f"{GRAPH}/{media}", params={"phone_number_id": self.phone_id})
        about.raise_for_status()
        if int(about.json().get("file_size", 0)) > LARGEST:
            raise ValueError("too large")
        sound = await self.http.get(about.json()["url"])
        sound.raise_for_status()
        return sound.content

    async def send(self, to: dict, text: str, link: str | None = None) -> None:
        """Text, with a button under it if there is a link."""
        if link:
            what = {"type": "interactive", "interactive": {
                "type": "cta_url", "body": {"text": text[:LONGEST_BODY]},
                "action": {"name": "cta_url", "parameters": {"display_text": "See the way", "url": link}}}}
        else:
            what = {"type": "text", "text": {"body": text, "preview_url": False}}
        reply = await self.http.post(f"{GRAPH}/{self.phone_id}/messages", json={
            "messaging_product": "whatsapp", "recipient_type": "individual", **to, **what})
        reply.raise_for_status()


def trip_link(site: str, area: str, said: Directions, pin: tuple[float, float], radius: int) -> str:
    """The same link as `tripLink` in web/src/link.ts, which also reads it. Change both together."""
    packed = [area, pin, radius, 0, None, _pack(said.start),
              [[move.turn, _pack(move.after), move.nth, move.metres] for move in said.moves],
              said.end and [_pack(said.end.near), said.end.side, said.end.metres], None]
    letters = json.dumps(packed, ensure_ascii=False, separators=(",", ":")).encode()
    return f"{site}/#to={base64.urlsafe_b64encode(letters).decode().rstrip('=')}"


def _pack(landmark: Landmark | None) -> list | None:
    return landmark and [landmark.kind, landmark.name]
