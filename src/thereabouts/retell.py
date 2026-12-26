"""Writes the directions out again in the language of the person who gets them.

It starts from the steps we understood, not from what was said, so "umm" and repeats are gone. Sarvam
translates them, and we then check that every turn, count, distance, side and name is still there. A left
that became a right is worse than no translation.
"""

import re
from dataclasses import dataclass

from .questions import a_kind, landmarks_in, whereabouts
from .sarvam import Sarvam
from .steps import Directions, End, Landmark, Move

ORDINALS = ("first", "second", "third", "fourth", "fifth")


@dataclass(frozen=True)
class Language:
    code: str
    name: str               # in the language itself
    voice: str
    words: dict[str, str]   # what we look for -> how it may be written, as a pattern


# Casual translations keep many English words, such as "right ತಗೊಳ್ಳಿ", because that is how people speak.
LANGUAGES = {
    "kannada": Language("kn-IN", "ಕನ್ನಡ", "sahana_kn_customer", {
        "left": "ಎಡ|ಲೆಫ್ಟ್", "right": "ಬಲ|ರೈಟ್", "straight": "ನೇರ|ಸೀದಾ|ಸ್ಟ್ರೈಟ್",
        "first": "ಮೊದಲ|ಒಂದನೇ|1ನೇ", "second": "ಎರಡನ|2ನೇ", "third": "ಮೂರನ|3ನೇ", "fourth": "ನಾಲ್ಕನ|4ನೇ", "fifth": "ಐದನ|5ನೇ",
        "opposite": "ಎದುರ|ಮುಂದೆ|ಮುಂಭಾಗ", "beside": "ಪಕ್ಕ", "behind": "ಹಿಂದೆ|ಹಿಂಭಾಗ|ಹಿಂದುಗಡೆ",
    }),
    "hindi": Language("hi-IN", "हिन्दी", "shubh_hi_customer", {
        "left": "बाए|बाएँ|बाईं|बायी|बायें|लेफ्ट", "right": "दाए|दाएँ|दाईं|दायी|दायें|दाहिन|राइट", "straight": "सीध|स्ट्रेट",
        "first": "पहल", "second": "दूसर", "third": "तीसर", "fourth": "चौथ", "fifth": "पांचव|पाँचव",
        "opposite": "सामने", "beside": "बगल|पास|साथ", "behind": "पीछे",
    }),
}


async def retell(sarvam: Sarvam, said: Directions, add: Landmark | None, language: Language) -> str | None:
    """The directions in that language, or None if no translation kept everything."""
    if not can_retell(said):
        return None
    english = in_english(said, add)
    told = (await sarvam.translate(english, language.code)).strip()
    if is_safe(told, said, add, language):
        return told
    # "Opposite" sometimes comes back as "beside", but "in front of" survives. Names like "Feminist Approach
    # to Technology" get translated or split up, so they go in as codes.
    english = english.replace("The place is opposite", "The place is in front of")
    codes = {f"QX{i}": name for i, name in enumerate(_names(said, add), 1)}
    for code, name in codes.items():
        english = english.replace(name, code)
    told = (await sarvam.translate(english, language.code)).strip()
    for code, name in reversed(codes.items()):          # QX12 before QX1
        told = told.replace(code, name)
    return told if is_safe(told, said, add, language) else None


def in_english(said: Directions, add: Landmark | None = None) -> str:
    """Short sentences, because those translate best."""
    lines = [f"Start from {_the(said.start)}."] if said.start else []
    lines += [_move(move) for move in said.moves]
    if said.end and (said.end.near or said.end.metres):
        lines.append(_end(said.end))
    if add:
        lines.append(f"The place is {whereabouts(add)}.")
    return "\n".join(lines)


def is_safe(text: str, said: Directions, add: Landmark | None, language: Language) -> bool:
    """Whether the translation still has everything that someone could get lost over."""
    rest = text
    for name in _names(said, add):
        if name.lower() not in text.lower():
            return False
        rest = re.sub(re.escape(name), " ", rest, flags=re.IGNORECASE)     # "Right Aid" is not a turn
    turns = [m.turn for m in said.moves if m.turn != "straight"]
    counts = [ORDINALS[m.nth - 1] for m in said.moves if m.nth]
    if _found(rest, ("left", "right"), language) != turns or _found(rest, ORDINALS, language) != counts:
        return False
    metres = [f"{m.metres:.0f}" for m in (*said.moves, said.end) if m and m.metres]
    if re.findall(r"\d+(?= *(?:m\b|met|ಮೀ|मी))", rest) != metres:
        return False
    side = said.end and said.end.near and said.end.side
    if side and side not in _found(rest, ("opposite", "beside", "behind"), language):
        return False
    straight = sum(m.turn == "straight" for m in said.moves)
    return len(_found(rest, ("straight",), language)) >= straight


def can_retell(said: Directions) -> bool:
    """Counts past fifth are likely mistakes, and we could not check them."""
    return all(m.nth is None or 1 <= m.nth <= len(ORDINALS) for m in said.moves)


def _names(said: Directions, add: Landmark | None) -> list[str]:
    """Longest first, because "Toit" may also be part of "Toit Brewpub"."""
    return sorted({m.name for m in (*landmarks_in(said), add) if m and m.name}, key=lambda name: (-len(name), name))


def _found(text: str, words: tuple[str, ...], language: Language) -> list[str]:
    pattern = "|".join(f"(?P<{word}>{word}|{language.words[word]})" for word in words)
    return [match.lastgroup for match in re.finditer(pattern, text, re.IGNORECASE)]


def _move(move: Move) -> str:
    before = f"After {_the(move.after)}, " if move.after else ""
    if move.turn == "straight":
        far = f" for {move.metres:.0f} metres" if move.metres else ""
        return f"Go straight{far}{f' up to {_the(move.after)}' if move.after else ''}."
    far = f"Go {move.metres:.0f} metres. " if move.metres else ""
    turn = f"take the {ORDINALS[move.nth - 1]} {move.turn}" if move.nth else f"turn {move.turn}"
    text = before + turn
    return f"{far}{text[0].upper()}{text[1:]}."


def _end(end: End) -> str:
    far = f"Go {end.metres:.0f} metres more." if end.metres else ""
    return " ".join(part for part in (far, f"The place is {end.side or 'near'} {_the(end.near)}." if end.near else "") if part)


def _the(landmark: Landmark) -> str:
    return landmark.name or a_kind(landmark.kind)
