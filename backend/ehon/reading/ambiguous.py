"""Step 5 of reading generation: pick a reading for words that can be read more than one way."""

import json
from dataclasses import replace
from functools import cache
from pathlib import Path
from typing import Protocol

from ehon.reading.analyzer import Token

AMBIGUOUS_WORDS_PATH = Path(__file__).with_name("ambiguous_words.json")

_ADJECTIVE_POS = "形容詞"
_SENTENCE_ENDS = frozenset({"。", "!", "?", "！", "？"})


class AmbiguityResolver(Protocol):
    """Chooses one reading of word from candidates, looking at the sentence it is in."""

    def resolve(self, word: str, sentence: str, candidates: list[str]) -> str: ...


class DefaultResolver:
    """Always picks the first candidate, which is the most common reading."""

    def resolve(self, word: str, sentence: str, candidates: list[str]) -> str:
        return candidates[0]


@cache
def load_ambiguous_words(path: Path = AMBIGUOUS_WORDS_PATH) -> dict[str, list[str]]:
    """Words and their candidate readings. The first candidate is the default."""
    words: dict[str, list[str]] = json.loads(path.read_text(encoding="utf-8"))
    return words


def _sentences(tokens: list[Token]) -> list[list[int]]:
    """Token indexes grouped by sentence."""
    groups: list[list[int]] = [[]]
    for i, token in enumerate(tokens):
        groups[-1].append(i)
        if token.surface in _SENTENCE_ENDS:
            groups.append([])
    return [group for group in groups if group]


def _match(token: Token, words: dict[str, list[str]]) -> str | None:
    """The word token is a form of, if any. Adjectives also match when inflected (辛かった)."""
    if token.surface in words:
        return token.surface
    if token.pos == _ADJECTIVE_POS:
        for word in words:
            if word.endswith("い") and token.surface.startswith(word[:-1]):
                return word
    return None


def _kana_for(token: Token, word: str, reading: str) -> str:
    if token.surface == word:
        return reading
    # An inflected adjective: keep the kana ending of the surface (辛かった -> から + かっ).
    return reading[:-1] + token.surface[len(word) - 1 :]


def resolve_ambiguous(
    tokens: list[Token],
    resolver: AmbiguityResolver,
    words: dict[str, list[str]],
    number_tokens: frozenset[int] = frozenset(),
) -> tuple[list[Token], list[str]]:
    """Set the reading of each ambiguous word and list a warning for each one.

    number_tokens holds the indexes of tokens made by the number step. Their reading
    was chosen from context (一日 after a month is ついたち), so it is kept when it is
    one of the candidates, and the resolver is not asked.

    Returns the new tokens and warnings such as 今日: きょう（候補: きょう、こんにち）.
    The same warning is listed only once.
    """
    result = list(tokens)
    warnings: list[str] = []
    for group in _sentences(tokens):
        sentence = "".join(tokens[i].surface for i in group)
        for i in group:
            word = _match(tokens[i], words)
            if word is None:
                continue
            candidates = words[word]
            if i in number_tokens and tokens[i].kana in candidates:
                reading = tokens[i].kana
            else:
                reading = resolver.resolve(word, sentence, list(candidates))
                result[i] = replace(tokens[i], kana=_kana_for(tokens[i], word, reading))
            warning = f"{word}: {reading}（候補: {'、'.join(candidates)}）"
            if warning not in warnings:
                warnings.append(warning)
    return result, warnings
