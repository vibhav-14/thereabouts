"""Checks your Sarvam key with one small request to 105B and one to Bulbul."""

import asyncio
import sys
from pathlib import Path

import httpx

from .sarvam import Sarvam, SarvamError
from .steps import SCHEMA, Directions

EXAMPLE = "metro se seedha aao, medical shop ke baad left, phir temple ke saamne"
INSTRUCTIONS = (
    "Turn spoken directions from India into steps. The kind of a landmark is a short English "
    "noun such as pharmacy, temple or metro_station. Leave out anything the speaker did not say."
)


async def main() -> int:
    try:
        async with Sarvam.from_env() as sarvam:
            reply = await sarvam.ask_json(INSTRUCTIONS, EXAMPLE, "directions", SCHEMA)
            print("Sarvam 105B works:", Directions.from_dict(reply))
            audio = await sarvam.speak("क्या रास्ते में पेट्रोल पंप आता है?", "hi-IN")
    except (SarvamError, httpx.HTTPError) as error:
        print(error or type(error).__name__, file=sys.stderr)
        return 1
    out = Path("out")
    out.mkdir(exist_ok=True)
    (out / "question.wav").write_bytes(audio)
    print(f"Bulbul works: out/question.wav ({len(audio)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
