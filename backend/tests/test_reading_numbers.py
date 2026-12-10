import json
from pathlib import Path
from typing import Any

import pytest

from ehon.reading.dictionary import Segment
from ehon.reading.normalize import normalize
from ehon.reading.numbers import (
    COUNTERS,
    convert_numbers,
    parse_kanji_number,
    read_number,
    read_with_counter,
)

CASES_PATH = Path(__file__).with_name("reading_cases.json")


def load_cases(section: str) -> list[dict[str, Any]]:
    data = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    cases: list[dict[str, Any]] = data[section]
    return cases


NUMBER_CASES = load_cases("numbers")


def test_number_cases_count() -> None:
    assert len(NUMBER_CASES) >= 30
    texts = {case["text"] for case in NUMBER_CASES}
    assert {"120杯", "11時", "百二十杯"} <= texts


@pytest.mark.parametrize("case", NUMBER_CASES, ids=[c["text"] for c in NUMBER_CASES])
def test_number_case(case: dict[str, Any]) -> None:
    segments = convert_numbers([Segment(normalize(case["text"]))])
    assert all(s.source == "number" for s in segments), segments
    assert "".join(s.kana or "" for s in segments) == case["reading"]


@pytest.mark.parametrize(
    ("n", "kana"),
    [
        (0, "ぜろ"),
        (4, "よん"),
        (7, "なな"),
        (9, "きゅう"),
        (10, "じゅう"),
        (11, "じゅういち"),
        (120, "ひゃくにじゅう"),
        (300, "さんびゃく"),
        (600, "ろっぴゃく"),
        (800, "はっぴゃく"),
        (1000, "せん"),
        (3000, "さんぜん"),
        (8000, "はっせん"),
        (10_000, "いちまん"),
        (10_000_000, "いっせんまん"),
        (12_345_678, "いっせんにひゃくさんじゅうよんまんごせんろっぴゃくななじゅうはち"),
        (
            99_999_999,
            "きゅうせんきゅうひゃくきゅうじゅうきゅうまんきゅうせんきゅうひゃくきゅうじゅうきゅう",
        ),
    ],
)
def test_read_number(n: int, kana: str) -> None:
    assert read_number(n) == kana


@pytest.mark.parametrize("n", [-1, 100_000_000])
def test_read_number_out_of_range(n: int) -> None:
    with pytest.raises(ValueError):
        read_number(n)


@pytest.mark.parametrize(
    ("n", "counter", "kana"),
    [
        (100, "杯", "ひゃっぱい"),
        (300, "本", "さんびゃっぽん"),
        (1000, "本", "せんぼん"),
        (10_000, "匹", "いちまんびき"),
        (2, "杯", "にはい"),
        (21, "杯", "にじゅういっぱい"),
        (4, "分", "よんぷん"),
        (1000, "分", "せんぷん"),
        (14, "時", "じゅうよじ"),
        (24, "日", "にじゅうよっか"),
        (17, "日", "じゅうしちにち"),
        (11, "日", "じゅういちにち"),
        (10, "日", "とおか"),
        (4, "人", "よにん"),
        (12, "人", "じゅうににん"),
        (8, "歳", "はっさい"),
        (100, "冊", "ひゃくさつ"),
        (1, "頭", "いっとう"),
        (3, "羽", "さんば"),
        (4, "円", "よえん"),
        (9, "月", "くがつ"),
        (4, "年", "よねん"),
        (5, "枚", "ごまい"),
        (2, "台", "にだい"),
        (1, "番", "いちばん"),
        (8, "回", "はっかい"),
        (1000, "羽", "せんば"),
        (0, "時", "れいじ"),
        (0, "個", "ぜろこ"),
    ],
)
def test_read_with_counter(n: int, counter: str, kana: str) -> None:
    assert read_with_counter(n, counter) == kana


def test_all_counters_in_spec() -> None:
    single = set("杯本匹個冊回分枚台人日時月年歳円番階羽頭つ")
    assert set(COUNTERS) == single | {"年生", "時間", "年間", "人組"}


@pytest.mark.parametrize(
    ("n", "counter", "kana"),
    [
        (1, "年生", "いちねんせい"),
        (3, "時間", "さんじかん"),
        (4, "時間", "よじかん"),
        (2, "年間", "にねんかん"),
        (3, "人組", "さんにんぐみ"),
        (2, "人組", "ふたりぐみ"),
        (9, "時間", "くじかん"),
        (19, "時間", "じゅうくじかん"),
        (7, "時間", "ななじかん"),
    ],
)
def test_read_with_long_counter(n: int, counter: str, kana: str) -> None:
    assert read_with_counter(n, counter) == kana


@pytest.mark.parametrize(
    ("text", "segments"),
    [
        ("1年生", [Segment("1年生", "いちねんせい", "number")]),
        ("三年生", [Segment("三年生", "さんねんせい", "number")]),
        ("3時間目", [Segment("3時間", "さんじかん", "number"), Segment("目")]),
        ("3人組", [Segment("3人組", "さんにんぐみ", "number")]),
        ("3時", [Segment("3時", "さんじ", "number")]),
        ("1年", [Segment("1年", "いちねん", "number")]),
        ("3人", [Segment("3人", "さんにん", "number")]),
    ],
)
def test_longest_counter_wins(text: str, segments: list[Segment]) -> None:
    assert convert_numbers([Segment(text)]) == segments


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("2000年生まれ", Segment("2000年", "にせんねん", "number")),
        ("100年生きたねこ", Segment("100年", "ひゃくねん", "number")),
        ("100年生きられる", Segment("100年", "ひゃくねん", "number")),
        ("千年生きた木", Segment("千年", "せんねん", "number")),
        ("3年生えなかった", Segment("3年", "さんねん", "number")),
        ("3人組んだ", Segment("3人", "さんにん", "number")),
        ("3人組んで踊る", Segment("3人", "さんにん", "number")),
        ("三人組んだ", Segment("三人", "さんにん", "number")),
        ("1年間違えた", Segment("1年", "いちねん", "number")),
        ("一時間違えた", Segment("一時", "いちじ", "number")),
    ],
)
def test_verb_after_long_counter(text: str, number: Segment) -> None:
    segments = convert_numbers([Segment(text)])
    assert segments == [number, Segment(text.removeprefix(number.surface))]


@pytest.mark.parametrize(
    ("text", "counter"),
    [
        ("1年生まで", "1年生"),
        ("1年生も", "1年生"),
        ("1年生か", "1年生"),
        ("1年生みたい", "1年生"),
        ("1年生みんな", "1年生"),
        ("1年生けど", "1年生"),
        ("3人組も", "3人組"),
        ("3人組に", "3人組"),
        ("3人組まで", "3人組"),
        ("3人組みたいだね", "3人組"),
        ("3年間違う場所にいた", "3年間"),
        ("2時間違う", "2時間"),
        ("3年間に", "3年間"),
        ("3時間に", "3時間"),
    ],
)
def test_particle_after_long_counter(text: str, counter: str) -> None:
    assert convert_numbers([Segment(text)])[0].surface == counter


@pytest.mark.parametrize(
    ("text", "n"),
    [("百二十", 120), ("二十", 20), ("十一", 11), ("三千万", 30_000_000), ("一万二千", 12_000)],
)
def test_parse_kanji_number(text: str, n: int) -> None:
    assert parse_kanji_number(text) == n


@pytest.mark.parametrize("text", ["一二", "百百", "十百", "万", "万万"])
def test_parse_kanji_number_malformed(text: str) -> None:
    assert parse_kanji_number(text) is None


def test_number_in_sentence() -> None:
    segments = convert_numbers([Segment("健二は120杯のラーメンを作った。")])
    assert segments == [
        Segment("健二は"),
        Segment("120杯", "ひゃくにじゅっぱい", "number"),
        Segment("のラーメンを作った。"),
    ]


def test_number_without_counter() -> None:
    assert convert_numbers([Segment("あと3で")]) == [
        Segment("あと"),
        Segment("3", "さん", "number"),
        Segment("で"),
    ]


def test_decided_segments_are_kept() -> None:
    decided = Segment("3人組", "さんにんぐみ", "dict")
    assert convert_numbers([decided, Segment("と2人")]) == [
        decided,
        Segment("と"),
        Segment("2人", "ふたり", "number"),
    ]


def test_first_day_after_month_segment() -> None:
    month = Segment("1月", "いちがつ", "dict")
    assert convert_numbers([month, Segment("1日に")]) == [
        month,
        Segment("1日", "ついたち", "number"),
        Segment("に"),
    ]


def test_kanji_numerals_need_a_counter() -> None:
    assert convert_numbers([Segment("一緒に統一した")]) == [Segment("一緒に統一した")]


@pytest.mark.parametrize(
    "text",
    [
        "十分に食べた",
        "三日月が出た",
        "四つ葉のクローバー",
        "三つ葉",
        "四つ角",
        "三つ編み",
        "三つ子",
        "八つ当たり",
        "四つんばい",
        "一回り大きい",
        "二回り",
        "一人前",
        "二人三脚",
        "千羽鶴",
        "五分五分",
    ],
)
def test_kanji_words_are_not_numbers(text: str) -> None:
    assert convert_numbers([Segment(text)]) == [Segment(text)]


def test_tsu_only_after_one_to_nine() -> None:
    assert convert_numbers([Segment("10つ")]) == [
        Segment("10", "じゅう", "number"),
        Segment("つ"),
    ]


@pytest.mark.parametrize("text", ["100000000円", "9" * 5000 + "円"])
def test_too_large_number_stays(text: str) -> None:
    segments = convert_numbers([Segment(text)])
    assert all(s.source is None for s in segments)
    assert "".join(s.surface for s in segments) == text


def test_number_after_kanji_word_prefix_is_kept() -> None:
    assert convert_numbers([Segment("二十分")]) == [Segment("二十分", "にじゅっぷん", "number")]


@pytest.mark.parametrize(
    ("text", "kana"),
    [
        ("3千円", "さんぜんえん"),
        ("3万円", "さんまんえん"),
        ("8千人", "はっせんにん"),
        ("3百円", "さんびゃくえん"),
        ("10万人", "じゅうまんにん"),
        ("3千", "さんぜん"),
        ("1,000円", "せんえん"),
        ("12,345本", "いちまんにせんさんびゃくよんじゅうごほん"),
    ],
)
def test_arabic_with_multiplier_or_commas(text: str, kana: str) -> None:
    assert convert_numbers([Segment(text)]) == [Segment(text, kana, "number")]


def test_multiplier_over_max_stays() -> None:
    assert convert_numbers([Segment("10000万円")]) == [Segment("10000万円")]


def test_commas_need_three_digits() -> None:
    assert convert_numbers([Segment("1,2本")]) == [
        Segment("1", "いち", "number"),
        Segment(","),
        Segment("2本", "にほん", "number"),
    ]


@pytest.mark.parametrize("text", ["〇月〇日", "〇人"])
def test_blank_circle_is_not_zero(text: str) -> None:
    assert convert_numbers([Segment(text)]) == [Segment(text)]


def test_empty_input() -> None:
    assert convert_numbers([]) == []
