"""Decide where text goes in the band: line breaks, font size and band height."""

import math
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache

import budoux

from ehon.schemas import Ruby

# Characters that must not start a line (Japanese kinsoku).
NO_LINE_START = frozenset(
    "、。，．,.・：；:;！？!?ー～〜…‥）」』】〕〉》〙〗”’)]}ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ"
)

# Spaces dropped from the start and end of each line (half and full width).
SPACES = frozenset(" \t\u3000")
# A hard line break: \r\n, \r or \n.
_NEWLINE = re.compile(r"\r\n|\r|\n")
# Furigana is drawn only over kanji and digits.
_NEEDS_RUBY = re.compile(r"[0-9々〆㐀-䶿一-鿿豈-﫿]")

MAX_FONT_SIZE = 44
MIN_FONT_SIZE = 24
FONT_SIZE_STEP = 2
RUBY_SCALE = 0.45
LINE_HEIGHT_WITH_RUBY = 1.9
LINE_HEIGHT_WITHOUT_RUBY = 1.5
MIN_BAND_RATIO = 0.25
MAX_BAND_RATIO = 0.40
SIDE_MARGIN = 48
# Not fixed by the issue. Kept small so 200 characters with furigana fit in
# six lines of 24px on a 1024x768 picture (40% band: 307px).
VERTICAL_PADDING = 12

# Width in pixels of a string drawn at a font size.
Measure = Callable[[str, int], float]


class TextDoesNotFitError(ValueError):
    """The text is too long for the largest band at the smallest font size."""


@dataclass(frozen=True)
class RubySpan:
    """Furigana drawn above text[start:end]."""

    start: int
    end: int
    kana: str


@dataclass(frozen=True)
class Line:
    """One line of text: text[start:end], without spaces or line breaks at either end."""

    start: int
    end: int


@dataclass(frozen=True)
class Layout:
    font_size: int
    ruby_size: int
    line_height: float
    band_height: int
    lines: list[Line]


@cache
def _parser() -> budoux.Parser:
    return budoux.load_default_japanese_parser()


def _strip_okurigana(surface: str, kana: str) -> tuple[int, int, str]:
    """Drop kana shared by the start and end of surface and kana.

    Returns the offsets inside surface that the remaining kana covers, so the
    furigana of 作っ (つくっ) sits on 作 only.
    """
    head = 0
    while head < min(len(surface), len(kana)) - 1 and surface[head] == kana[head]:
        head += 1
    tail = 0
    while (
        tail < min(len(surface), len(kana)) - head - 1
        and surface[len(surface) - 1 - tail] == kana[len(kana) - 1 - tail]
    ):
        tail += 1
    return head, len(surface) - tail, kana[head : len(kana) - tail]


def _normalized_with_offsets(text: str) -> tuple[str, list[int]]:
    """NFKC of text, one character at a time, and each result character's source offset.

    The reading generator looks words up after NFKC, so a furigana surface such
    as 12月 is found in text written as １２月.
    """
    chars: list[str] = []
    offsets: list[int] = []
    for i, char in enumerate(text):
        normalized = unicodedata.normalize("NFKC", char)
        chars.append(normalized)
        offsets.extend([i] * len(normalized))
    return "".join(chars), offsets


def locate_ruby(text: str, ruby: list[Ruby]) -> list[RubySpan]:
    """Find each furigana's word in text, in order. Words not found are skipped.

    Words with no kanji or digit left after dropping okurigana get no furigana.
    """
    normalized, offsets = _normalized_with_offsets(text)
    spans: list[RubySpan] = []
    position = 0
    for item in ruby:
        if not item.surface or not item.kana:
            continue
        found = normalized.find(item.surface, position)
        if found < 0:
            continue
        position = found + len(item.surface)
        head, tail, kana = _strip_okurigana(item.surface, item.kana)
        if not kana or not _NEEDS_RUBY.search(item.surface[head:tail]):
            continue
        start = offsets[found + head]
        end = offsets[found + tail - 1] + 1
        spans.append(RubySpan(start=start, end=end, kana=kana))
    return spans


def _inside_span(offset: int, spans: list[RubySpan]) -> bool:
    return any(span.start < offset < span.end for span in spans)


def _skip_spaces(text: str, offset: int, end: int) -> int:
    while offset < end and text[offset] in SPACES:
        offset += 1
    return offset


def _trim(text: str, start: int, end: int) -> tuple[int, int]:
    """Move start and end inside the spaces at either end of text[start:end]."""
    start = _skip_spaces(text, start, end)
    while end > start and text[end - 1] in SPACES:
        end -= 1
    return start, end


def _can_break(text: str, offset: int, end: int, spans: list[RubySpan]) -> bool:
    """Whether a line may end at offset inside a paragraph ending at end."""
    first = _skip_spaces(text, offset, end)
    return first < end and text[first] not in NO_LINE_START and not _inside_span(offset, spans)


def paragraphs(text: str) -> list[tuple[int, int]]:
    """Offsets of the parts of text between hard line breaks."""
    parts: list[tuple[int, int]] = []
    start = 0
    for match in _NEWLINE.finditer(text):
        parts.append((start, match.start()))
        start = match.end()
    parts.append((start, len(text)))
    return parts


def phrase_breaks(
    text: str, spans: list[RubySpan], start: int = 0, end: int | None = None
) -> list[int]:
    """Offsets where a line may break in text[start:end]: allowed BudouX phrase boundaries."""
    end = len(text) if end is None else end
    breaks: list[int] = []
    offset = start
    for phrase in _parser().parse(text[start:end])[:-1]:
        offset += len(phrase)
        if _can_break(text, offset, end, spans):
            breaks.append(offset)
    return breaks


def _break_paragraph(
    text: str,
    start: int,
    end: int,
    spans: list[RubySpan],
    max_width: float,
    width: Callable[[str], float],
) -> list[Line]:
    text_breaks = phrase_breaks(text, spans, start, end)

    def trimmed_width(a: int, b: int) -> float:
        a, b = _trim(text, a, b)
        return width(text[a:b])

    lines: list[Line] = []
    start = _skip_spaces(text, start, end)
    while start < end:
        candidates = [b for b in text_breaks if b > start] + [end]
        line_end = candidates[0]
        for candidate in candidates:
            if trimmed_width(start, candidate) > max_width:
                break
            line_end = candidate
        if trimmed_width(start, line_end) > max_width:
            # Even the first phrase is too wide: break between characters.
            char_breaks = [b for b in range(start + 1, line_end) if _can_break(text, b, end, spans)]
            fitting = [b for b in char_breaks if trimmed_width(start, b) <= max_width]
            if fitting:
                line_end = fitting[-1]
            elif char_breaks:
                line_end = char_breaks[0]
        line_start, trimmed_end = _trim(text, start, line_end)
        if line_start < trimmed_end:
            lines.append(Line(start=line_start, end=trimmed_end))
        start = _skip_spaces(text, line_end, end)
    return lines


def break_lines(
    text: str, spans: list[RubySpan], max_width: float, width: Callable[[str], float]
) -> list[Line]:
    """Fill lines greedily, breaking only between phrases.

    A line break in text always starts a new line; it is not part of any line,
    and no empty line is made. Spaces at either end of a line are left out. A
    phrase wider than a line is broken between characters instead, still never
    before punctuation or inside a word with furigana.
    """
    lines: list[Line] = []
    for start, end in paragraphs(text):
        lines.extend(_break_paragraph(text, start, end, spans, max_width, width))
    return lines


def fit(
    text: str,
    spans: list[RubySpan],
    image_width: int,
    image_height: int,
    show_ruby: bool,
    measure: Measure,
) -> Layout:
    """Pick the largest font size that fits the band, widening the band if needed.

    The band starts at 25% of the image height. When even the smallest size does
    not fit, the band grows to the height the smallest size needs, up to 40%.
    """
    max_width = image_width - 2 * SIDE_MARGIN
    ratio = LINE_HEIGHT_WITH_RUBY if show_ruby else LINE_HEIGHT_WITHOUT_RUBY
    min_band = round(image_height * MIN_BAND_RATIO)
    max_band = int(image_height * MAX_BAND_RATIO)

    def layout_at(size: int) -> Layout:
        lines = break_lines(text, spans, max_width, lambda s: measure(s, size))
        line_height = size * ratio
        needed = math.ceil(len(lines) * line_height + 2 * VERTICAL_PADDING)
        return Layout(
            font_size=size,
            ruby_size=max(1, round(size * RUBY_SCALE)),
            line_height=line_height,
            band_height=max(min_band, needed),
            lines=lines,
        )

    def fits_width(layout: Layout) -> bool:
        return all(
            measure(text[line.start : line.end], layout.font_size) <= max_width
            for line in layout.lines
        )

    for size in range(MAX_FONT_SIZE, MIN_FONT_SIZE, -FONT_SIZE_STEP):
        layout = layout_at(size)
        if fits_width(layout) and layout.band_height <= min_band:
            return layout
    smallest = layout_at(MIN_FONT_SIZE)
    if fits_width(smallest) and smallest.band_height <= max_band:
        return smallest
    raise TextDoesNotFitError(f"本文が長すぎて帯に収まりません（{len(text)}文字）")
