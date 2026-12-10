import json
from pathlib import Path
from typing import Any

import pytest

from ehon.reading.ambiguous import (
    DefaultResolver,
    load_ambiguous_words,
    resolve_ambiguous,
)
from ehon.reading.analyzer import Token
from ehon.reading.pipeline import generate_reading
from ehon.schemas import Ruby

CASES_PATH = Path(__file__).with_name("reading_cases.json")

TARGET_WORDS = (
    "今日 明日 昨日 一日 上手 下手 人気 大人気 今年 何人 "
    "一人 二人 生物 最中 風車 市場 色紙 大事 見物 辛い"
).split()


def load_cases(section: str) -> list[dict[str, Any]]:
    data = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    cases: list[dict[str, Any]] = data[section]
    return cases


AMBIGUOUS_CASES = load_cases("ambiguous")
PICTURE_BOOK_CASES = load_cases("picture_book")


class RecordingResolver:
    """Picks the last candidate and remembers what it was asked."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, list[str]]] = []

    def resolve(self, word: str, sentence: str, candidates: list[str]) -> str:
        self.calls.append((word, sentence, candidates))
        return candidates[-1]


def test_word_list_has_the_twenty_words() -> None:
    words = load_ambiguous_words()
    assert list(words) == TARGET_WORDS
    assert all(len(candidates) >= 2 for candidates in words.values())


def test_case_counts() -> None:
    assert len(AMBIGUOUS_CASES) >= 20
    assert len(PICTURE_BOOK_CASES) >= 20


def test_ambiguous_cases_cover_every_word() -> None:
    texts = "".join(case["text"] for case in AMBIGUOUS_CASES)
    assert [w for w in TARGET_WORDS if w not in texts] == []


@pytest.mark.parametrize("case", AMBIGUOUS_CASES, ids=[c["text"] for c in AMBIGUOUS_CASES])
def test_ambiguous_case(case: dict[str, Any]) -> None:
    result = generate_reading(case["text"])
    assert result.reading == case["reading"]
    assert result.warnings


@pytest.mark.parametrize("case", PICTURE_BOOK_CASES, ids=[c["text"] for c in PICTURE_BOOK_CASES])
def test_picture_book_case(case: dict[str, Any]) -> None:
    assert generate_reading(case["text"]).reading == case["reading"]


def test_acceptance_example() -> None:
    result = generate_reading("今日は120杯作った。")
    assert result.reading == "きょうは ひゃくにじゅっぱい つくった。"
    assert result.warnings == ["今日: きょう（候補: きょう、こんにち）"]
    assert result.ruby[0] == Ruby(surface="今日", kana="きょう")


def test_default_resolver_returns_first_candidate() -> None:
    assert DefaultResolver().resolve("今日", "今日は晴れ。", ["きょう", "こんにち"]) == "きょう"


def test_default_reading_overrides_analyzer() -> None:
    # SudachiPy reads these as つらい, かざぐるま, しじょう, あす.
    result = generate_reading("辛い風車の市場は明日。")
    assert result.reading == "からい ふうしゃの いちばは あした。"
    assert result.warnings == [
        "辛い: からい（候補: からい、つらい）",
        "風車: ふうしゃ（候補: ふうしゃ、かざぐるま）",
        "市場: いちば（候補: いちば、しじょう）",
        "明日: あした（候補: あした、あす、みょうにち）",
    ]


def test_inflected_adjective() -> None:
    result = generate_reading("カレーが辛かった。")
    assert result.reading == "カレーが からかった。"
    assert result.ruby == [Ruby(surface="辛かっ", kana="からかっ")]
    assert result.warnings == ["辛い: からい（候補: からい、つらい）"]


def test_same_warning_listed_once() -> None:
    result = generate_reading("今日も今日とて、今日は休み。")
    assert result.warnings == ["今日: きょう（候補: きょう、こんにち）"]


def test_resolver_gets_word_sentence_and_candidates() -> None:
    resolver = RecordingResolver()
    result = generate_reading("また明日。今日は晴れ。", resolver=resolver)
    assert resolver.calls == [
        ("明日", "また明日。", ["あした", "あす", "みょうにち"]),
        ("今日", "今日は晴れ。", ["きょう", "こんにち"]),
    ]
    assert result.reading == "また みょうにち。こんにちは はれ。"
    assert result.warnings == [
        "明日: みょうにち（候補: あした、あす、みょうにち）",
        "今日: こんにち（候補: きょう、こんにち）",
    ]


def test_dictionary_word_is_not_checked(tmp_path: Path) -> None:
    path = tmp_path / "book.json"
    path.write_text(json.dumps([{"surface": "今日", "kana": "こんにち"}]), encoding="utf-8")
    result = generate_reading("今日の天気。", [path])
    assert result.reading == "こんにちの てんき。"
    assert result.warnings == []


def test_no_warning_without_target_words() -> None:
    assert generate_reading("ねこが3匹、木の上で寝た。").warnings == []


def test_resolve_ambiguous_on_tokens() -> None:
    tokens = [
        Token("今日", "こんにち", "名詞"),
        Token("は", "は", "助詞"),
        Token("木", "き", "名詞"),
    ]
    resolved, warnings = resolve_ambiguous(tokens, DefaultResolver(), load_ambiguous_words())
    assert resolved == [
        Token("今日", "きょう", "名詞"),
        Token("は", "は", "助詞"),
        Token("木", "き", "名詞"),
    ]
    assert warnings == ["今日: きょう（候補: きょう、こんにち）"]
    # The input list is left as it was.
    assert tokens[0].kana == "こんにち"


def test_resolve_ambiguous_keeps_number_reading() -> None:
    tokens = [Token("一日", "ついたち", "名詞"), Token("一日", "ついたち", "名詞")]
    resolved, warnings = resolve_ambiguous(
        tokens, DefaultResolver(), load_ambiguous_words(), frozenset({0})
    )
    # Only the token from the number step keeps its reading.
    assert [t.kana for t in resolved] == ["ついたち", "いちにち"]
    assert warnings == [
        "一日: ついたち（候補: いちにち、ついたち、いちじつ）",
        "一日: いちにち（候補: いちにち、ついたち、いちじつ）",
    ]


def test_number_reading_is_kept() -> None:
    result = generate_reading("3月一日は晴れ。")
    assert result.reading == "さんがつ ついたちは はれ。"
    assert result.warnings == ["一日: ついたち（候補: いちにち、ついたち、いちじつ）"]
    assert Ruby(surface="一日", kana="ついたち") in result.ruby


def test_number_reading_and_default_reading_in_one_text() -> None:
    result = generate_reading("三月一日、一日中雨。")
    assert result.reading == "さんがつ ついたち、いちにちちゅう あめ。"
    assert result.warnings == [
        "一日: ついたち（候補: いちにち、ついたち、いちじつ）",
        "一日: いちにち（候補: いちにち、ついたち、いちじつ）",
    ]


def test_resolver_not_asked_for_number_reading() -> None:
    resolver = RecordingResolver()
    result = generate_reading("3月一日は晴れ。", resolver=resolver)
    assert resolver.calls == []
    assert result.reading == "さんがつ ついたちは はれ。"
