"""Run every step of reading generation on a page's text."""

import re
from pathlib import Path

from pydantic import BaseModel, Field

from ehon.reading.analyzer import CONTENT_POS, PREFIX_POS, SYMBOL_POS, Token, analyze
from ehon.reading.dictionary import DEFAULT_DICTIONARY_PATH, UserDictionary
from ehon.reading.normalize import normalize
from ehon.reading.numbers import convert_numbers
from ehon.schemas import Ruby

_KANJI = re.compile(r"[々㐀-䶿一-鿿豈-﫿]")
_NEEDS_RUBY = re.compile(r"[0-9々㐀-䶿一-鿿豈-﫿]")


class ReadingResult(BaseModel):
    """The kana text for speech synthesis, furigana, and words to check."""

    reading: str
    ruby: list[Ruby] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def _needs_space(previous: Token | None, token: Token) -> bool:
    if previous is None or previous.pos in SYMBOL_POS:
        return False
    if token.pos in CONTENT_POS:
        # A prefix such as お in おじいさん stays joined to the word after it.
        return previous.pos != PREFIX_POS
    # The space for a prefixed word goes before the prefix instead.
    return token.pos == PREFIX_POS


def build_reading(tokens: list[Token]) -> str:
    """Join kana, putting a half width space before each content word."""
    parts: list[str] = []
    previous: Token | None = None
    for token in tokens:
        if _needs_space(previous, token):
            parts.append(" ")
        parts.append(token.kana)
        previous = token
    return "".join(parts)


def build_ruby(tokens: list[Token]) -> list[Ruby]:
    """Furigana for tokens that contain kanji or digits, in order.

    Tokens whose kana still has kanji (the analyzer had no reading) are left out.
    """
    return [
        Ruby(surface=t.surface, kana=t.kana)
        for t in tokens
        if _NEEDS_RUBY.search(t.surface) and not _KANJI.search(t.kana)
    ]


def generate_reading(text: str, dictionaries: list[Path] | None = None) -> ReadingResult:
    """Make the reading text and furigana for text.

    dictionaries are read after the app's default dictionary, so they override it.
    """
    dictionary = UserDictionary.load([DEFAULT_DICTIONARY_PATH, *(dictionaries or [])])
    segments = convert_numbers(dictionary.apply(normalize(text)))
    tokens = analyze(segments)
    return ReadingResult(reading=build_reading(tokens), ruby=build_ruby(tokens))
