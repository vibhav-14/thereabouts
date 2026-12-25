"""Checks your Sarvam key with one small request to 105B and one to Bulbul."""

import asyncio
import sys
from pathlib import Path

import httpx

from .sarvam import Sarvam, SarvamError
from .sentences import understand
from .steps import Directions, End, Landmark, Move

EXAMPLE = "metro se seedha aao, medical shop ke baad left, phir temple ke saamne"
EXPECTED = Directions(
    start=Landmark("metro_station"),
    moves=(Move("left", after=Landmark("pharmacy")),),
    end=End(near=Landmark("temple"), side="opposite"),
)


async def main() -> int:
    try:
        async with Sarvam.from_env() as sarvam:
            understood = await understand(sarvam, EXAMPLE)
            audio = await sarvam.speak("क्या रास्ते में पेट्रोल पंप आता है?", "hi-IN")
    except (SarvamError, httpx.HTTPError) as error:
        print(error or type(error).__name__, file=sys.stderr)
        return 1
    out = Path("out")
    out.mkdir(exist_ok=True)
    (out / "question.wav").write_bytes(audio)
    print(f"Bulbul works: out/question.wav ({len(audio)} bytes)")
    if understood != EXPECTED:
        print(f"Sarvam 105B answered, but misread the directions.\n  said: {EXAMPLE}\n"
              f"  expected: {EXPECTED}\n  got: {understood}", file=sys.stderr)
        return 1
    print("Sarvam 105B works, and understood the example directions")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
