"""Text rules of one page for each age range."""

import re
from dataclasses import dataclass

from ehon.schemas import AgeRange

_SPACES = re.compile(r"\s")


@dataclass(frozen=True)
class AgeRule:
    """How long a page is and which characters it uses."""

    label: str
    min_sentences: int
    max_sentences: int
    max_chars: int
    script: str


AGE_RULES: dict[AgeRange, AgeRule] = {
    "0-2": AgeRule(
        label="0〜2歳",
        min_sentences=1,
        max_sentences=1,
        max_chars=20,
        script="ひらがなのみ。擬音やくり返しを中心にする",
    ),
    "3-5": AgeRule(
        label="3〜5歳",
        min_sentences=1,
        max_sentences=2,
        max_chars=50,
        script="ひらがなとカタカナ",
    ),
    "6-8": AgeRule(
        label="6〜8歳",
        min_sentences=2,
        max_sentences=3,
        max_chars=100,
        script="やさしい漢字にふりがなを付ける",
    ),
    "9-11": AgeRule(
        label="9〜11歳",
        min_sentences=3,
        max_sentences=4,
        max_chars=150,
        script="漢字にふりがなを付ける",
    ),
    "12+": AgeRule(
        label="12歳〜",
        min_sentences=4,
        max_sentences=5,
        max_chars=200,
        script="漢字を使う。ふりがなは難しい語だけ",
    ),
}


def count_chars(text: str) -> int:
    """Number of characters of a page text, not counting spaces and line breaks."""
    return len(_SPACES.sub("", text))
