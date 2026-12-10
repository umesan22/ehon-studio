"""Step 4 of reading generation: read the remaining text with morphological analysis."""

import re
import threading
from dataclasses import dataclass
from functools import cache

from sudachipy import Dictionary, Morpheme, SplitMode, Tokenizer

from ehon.reading.dictionary import Segment

# Parts of speech that start a word in the reading text (a space goes before them).
# Sudachi splits pronouns and na-adjective stems out of nouns, so they are listed too.
CONTENT_POS = frozenset(
    {"名詞", "代名詞", "形状詞", "動詞", "形容詞", "副詞", "連体詞", "接続詞", "感動詞"}
)
# Parts of speech after which no space is put.
SYMBOL_POS = frozenset({"補助記号", "記号", "空白"})
PREFIX_POS = "接頭辞"
SUFFIX_POS = "接尾辞"
# Dictionary words and numbers are read as one noun.
SEGMENT_POS = "名詞"
# A noun that can be a counter, such as % or メートル, joins a number right before it.
_COUNTER_SUBTYPE = "助数詞可能"

_KATAKANA_WORD = re.compile(r"[ァ-ヺー]+")
_KATAKANA_TO_HIRAGANA = {code: code - 0x60 for code in range(ord("ァ"), ord("ヶ") + 1)}

_local = threading.local()


@dataclass(frozen=True)
class Token:
    """A word with its kana reading and its top level part of speech."""

    surface: str
    kana: str
    pos: str


def to_hiragana(text: str) -> str:
    """Turn katakana into hiragana. The long vowel mark and other characters stay."""
    return text.translate(_KATAKANA_TO_HIRAGANA)


@cache
def _dictionary() -> Dictionary:
    return Dictionary(dict="core")


def _tokenizer() -> Tokenizer:
    """A tokenizer for the current thread. One instance cannot be used concurrently."""
    tokenizer: Tokenizer | None = getattr(_local, "tokenizer", None)
    if tokenizer is None:
        tokenizer = _dictionary().tokenizer(SplitMode.C)
        _local.tokenizer = tokenizer
    return tokenizer


def _part_kana(surface: str, reading: str) -> str:
    if _KATAKANA_WORD.fullmatch(surface):
        return surface
    return to_hiragana(reading or surface)


def _morpheme_token(morpheme: Morpheme, *, after_number: bool) -> Token:
    surface = morpheme.surface()
    pos_info = morpheme.part_of_speech()
    pos = pos_info[0]
    if pos in SYMBOL_POS:
        return Token(surface, surface, pos)
    # Apply the katakana rule to each short part, so アメリカ人 becomes アメリカじん.
    parts = list(morpheme.split(SplitMode.A))
    if len(parts) > 1:
        kana = "".join(_part_kana(p.surface(), p.reading_form()) for p in parts)
    else:
        kana = _part_kana(surface, morpheme.reading_form())
    if after_number and pos_info[2] == _COUNTER_SUBTYPE:
        pos = SUFFIX_POS
    return Token(surface, kana, pos)


def _tokens_between(
    text: str, start: int, end: int, morphemes: list[Morpheme], *, after_number: bool
) -> list[Token]:
    """Tokens for text[start:end] taken from morphemes of the whole text.

    A morpheme that crosses start or end is replaced by a fresh analysis of the part
    inside the range. A morpheme that crosses start, like 人組 in 3人|組んで, would leave
    the words after it split for the wrong context, so the whole range is analyzed
    again instead.
    """
    if any(m.begin() < start < m.end() for m in morphemes):
        morphemes = list(_tokenizer().tokenize(text[start:end]))
        text, end, start = text[start:end], end - start, 0
    tokens: list[Token] = []
    for morpheme in morphemes:
        begin, finish = morpheme.begin(), morpheme.end()
        if finish <= start or begin >= end:
            continue
        if start <= begin and finish <= end:
            pieces: list[Morpheme] = [morpheme]
        else:
            pieces = list(_tokenizer().tokenize(text[max(begin, start) : min(finish, end)]))
        for piece in pieces:
            tokens.append(_morpheme_token(piece, after_number=after_number and not tokens))
    return tokens


def analyze(segments: list[Segment]) -> list[Token]:
    """Split segments into tokens. Segments that already have a reading stay whole.

    The whole text is analyzed at once, so words next to a dictionary word or a number
    keep their context (健二君 reads くん, not きみ).
    """
    text = "".join(segment.surface for segment in segments)
    morphemes: list[Morpheme] = []
    if any(segment.kana is None for segment in segments):
        morphemes = list(_tokenizer().tokenize(text))
    tokens: list[Token] = []
    start = 0
    previous: Segment | None = None
    for segment in segments:
        end = start + len(segment.surface)
        if segment.kana is not None:
            tokens.append(Token(segment.surface, segment.kana, SEGMENT_POS))
        else:
            after_number = previous is not None and previous.source == "number"
            tokens += _tokens_between(text, start, end, morphemes, after_number=after_number)
        previous = segment
        start = end
    return tokens
