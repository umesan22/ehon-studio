"""Run every step of reading generation on a page's text."""

import re
from pathlib import Path

from pydantic import BaseModel, Field

from ehon.reading.ambiguous import (
    AmbiguityResolver,
    DefaultResolver,
    load_ambiguous_words,
    resolve_ambiguous,
)
from ehon.reading.analyzer import (
    CONTENT_POS,
    PREFIX_POS,
    SYMBOL_POS,
    Token,
    analyze,
)
from ehon.reading.dictionary import DEFAULT_DICTIONARY_PATH, Segment, UserDictionary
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


def number_token_indexes(segments: list[Segment], tokens: list[Token]) -> frozenset[int]:
    """Indexes of the tokens made from number segments.

    A segment with a reading becomes exactly one token, so start positions match.
    """
    starts: set[int] = set()
    position = 0
    for segment in segments:
        if segment.source == "number":
            starts.add(position)
        position += len(segment.surface)
    indexes: set[int] = set()
    position = 0
    for i, token in enumerate(tokens):
        if position in starts:
            indexes.add(i)
        position += len(token.surface)
    return frozenset(indexes)


def generate_reading(
    text: str,
    dictionaries: list[Path] | None = None,
    resolver: AmbiguityResolver | None = None,
) -> ReadingResult:
    """Make the reading text, furigana, and warnings for text.

    dictionaries are read after the app's default dictionary, so they override it.
    resolver picks readings of ambiguous words; DefaultResolver when None.
    """
    dictionary = UserDictionary.load([DEFAULT_DICTIONARY_PATH, *(dictionaries or [])])
    segments = convert_numbers(dictionary.apply(normalize(text)))
    tokens = analyze(segments)
    # A word registered in a dictionary already has the reading the user chose.
    words = {
        word: candidates
        for word, candidates in load_ambiguous_words().items()
        if word not in dictionary.entries
    }
    tokens, warnings = resolve_ambiguous(
        tokens, resolver or DefaultResolver(), words, number_token_indexes(segments, tokens)
    )
    return ReadingResult(reading=build_reading(tokens), ruby=build_ruby(tokens), warnings=warnings)
