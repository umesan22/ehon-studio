"""Turn kanji and digits of a text into kana with its furigana, for books for 0 to 5 years.

Kanji, digits and the alphabet are not used in the saved text of books for these ages.
The story LLM writes ordinary Japanese with kanji and kana, and the furigana of reading
generation turns its kanji and digits into kana. The alphabet is checked on the story
side (models/story_local.py), which asks the LLM to write the page again.
"""

import re
import unicodedata

from ehon.reading.analyzer import Token, analyze, to_hiragana
from ehon.reading.dictionary import DEFAULT_DICTIONARY_PATH, UserDictionary
from ehon.reading.normalize import normalize
from ehon.reading.numbers import convert_numbers
from ehon.reading.pipeline import _needs_space, generate_reading
from ehon.schemas import AgeRange, Ruby

# Ages whose text is written only in kana, and the ones of them only in hiragana.
KANA_AGES: frozenset[AgeRange] = frozenset({"0-2", "3-5"})
HIRAGANA_AGES: frozenset[AgeRange] = frozenset({"0-2"})

_KANJI = re.compile(r"[々㐀-䶿一-鿿豈-﫿]")
_NEEDS_KANA = re.compile(r"[0-9０-９々㐀-䶿一-鿿豈-﫿]")
_NUMBERED_LINE = re.compile(r"(\d+\.\s*)(.*)")


def _find(text: str, surface: str, start: int) -> int:
    """Index of ``surface`` in ``text`` from ``start``, or -1.

    Ruby surfaces come from the normalized text, so a full width digit such as ３
    in ``text`` matches 3 in ``surface``.
    """
    index = text.find(surface, start)
    if index >= 0:
        return index
    for i in range(start, len(text) - len(surface) + 1):
        if unicodedata.normalize("NFKC", text[i : i + len(surface)]) == surface:
            return i
    return -1


def to_kana(text: str, ruby: list[Ruby], hiragana_only: bool) -> str:
    """``text`` with each ruby surface replaced by its kana, from the front in order.

    A surface not found after the previous one is skipped. With ``hiragana_only``,
    katakana becomes hiragana too.
    """
    parts: list[str] = []
    position = 0
    for item in ruby:
        index = _find(text, item.surface, position)
        if index < 0:
            continue
        parts.append(text[position:index])
        parts.append(item.kana)
        position = index + len(item.surface)
    parts.append(text[position:])
    result = "".join(parts)
    return to_hiragana(result) if hiragana_only else result


def _tokens(text: str) -> list[Token]:
    """Tokens of ``text`` split the same way as in reading generation."""
    dictionary = UserDictionary.load([DEFAULT_DICTIONARY_PATH])
    return analyze(convert_numbers(dictionary.apply(normalize(text))))


def space_words(text: str) -> str:
    """``text`` with a half width space at the word breaks next to kanji or digits.

    A kanji shows where a word starts, but its kana does not, so a space goes where
    the reading text has one (before a content word) when the word before or after
    the break has kanji or digits. Spaces already in ``text`` are kept and no other
    space is added.
    """
    breaks: list[int] = []
    position = 0
    previous: Token | None = None
    previous_end = -1
    for token in _tokens(text):
        index = _find(text, token.surface, position)
        if index < 0:
            previous = None
            continue
        if (
            previous is not None
            and previous_end == index > 0
            and not text[index - 1].isspace()
            and _needs_space(previous, token)
            and (_NEEDS_KANA.search(previous.surface) or _NEEDS_KANA.search(token.surface))
        ):
            breaks.append(index)
        previous, previous_end = token, index + len(token.surface)
        position = previous_end
    parts: list[str] = []
    start = 0
    for index in breaks:
        parts += [text[start:index], " "]
        start = index
    parts.append(text[start:])
    return "".join(parts)


def has_kanji(text: str) -> bool:
    return _KANJI.search(text) is not None


def kana_text(text: str, age_range: AgeRange) -> str:
    """``text`` written in kana for ``age_range``. Text for 6 years and up is not changed."""
    if age_range not in KANA_AGES or not text:
        return text
    ruby = generate_reading(text).ruby
    return to_kana(space_words(text), ruby, age_range in HIRAGANA_AGES)


def kana_lines(text: str, age_range: AgeRange) -> str:
    """Each line of ``text`` in kana, keeping a leading number such as "1. "."""
    lines: list[str] = []
    for line in text.split("\n"):
        match = _NUMBERED_LINE.fullmatch(line)
        if match is None:
            lines.append(kana_text(line, age_range))
        else:
            lines.append(match.group(1) + kana_text(match.group(2), age_range))
    return "\n".join(lines)
