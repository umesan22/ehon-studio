import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from ehon.reading.dictionary import DEFAULT_DICTIONARY_PATH, Segment, UserDictionary


def write_dict(path: Path, entries: list[dict[str, Any]]) -> Path:
    path.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")
    return path


def test_longer_word_wins(tmp_path: Path) -> None:
    path = write_dict(
        tmp_path / "d.json",
        [
            {"surface": "健二", "kana": "けんじ", "note": ""},
            {"surface": "健二郎", "kana": "けんじろう", "note": ""},
        ],
    )
    segments = UserDictionary.load([path]).apply("健二郎と健二")
    assert segments == [
        Segment("健二郎", "けんじろう", "dict"),
        Segment("と"),
        Segment("健二", "けんじ", "dict"),
    ]


def test_unmatched_text_stays_undecided(tmp_path: Path) -> None:
    path = write_dict(tmp_path / "d.json", [{"surface": "健二", "kana": "けんじ", "note": ""}])
    segments = UserDictionary.load([path]).apply("健二は120杯のラーメンを作った。")
    assert segments == [
        Segment("健二", "けんじ", "dict"),
        Segment("は120杯のラーメンを作った。", None, None),
    ]


def test_later_file_overrides_earlier(tmp_path: Path) -> None:
    common = write_dict(tmp_path / "common.json", [{"surface": "上手", "kana": "じょうず"}])
    book = write_dict(tmp_path / "book.json", [{"surface": "上手", "kana": "かみて"}])
    dictionary = UserDictionary.load([common, book])
    assert dictionary.apply("上手") == [Segment("上手", "かみて", "dict")]


def test_note_is_optional_and_kept(tmp_path: Path) -> None:
    path = write_dict(
        tmp_path / "d.json",
        [
            {"surface": "ぽんた", "kana": "ぽんた"},
            {"surface": "コン", "kana": "こん", "note": "きつね"},
        ],
    )
    dictionary = UserDictionary.load([path])
    assert dictionary.entries["ぽんた"].note == ""
    assert dictionary.entries["コン"].note == "きつね"


def test_surface_is_normalized_on_load(tmp_path: Path) -> None:
    path = write_dict(tmp_path / "d.json", [{"surface": "Ｋ太", "kana": "けーた"}])
    assert UserDictionary.load([path]).apply("K太") == [Segment("K太", "けーた", "dict")]


def test_repeated_and_adjacent_words(tmp_path: Path) -> None:
    path = write_dict(
        tmp_path / "d.json",
        [{"surface": "健二", "kana": "けんじ"}, {"surface": "ぽんた", "kana": "ぽんた"}],
    )
    segments = UserDictionary.load([path]).apply("健二健二ぽんた")
    assert [s.surface for s in segments] == ["健二", "健二", "ぽんた"]
    assert all(s.source == "dict" for s in segments)


def test_empty_text_and_empty_dictionary() -> None:
    assert UserDictionary().apply("") == []
    assert UserDictionary().apply("むかし") == [Segment("むかし")]


@pytest.mark.parametrize(
    "entries",
    [
        [{"surface": "", "kana": "から"}],
        [{"surface": "健二", "kana": " "}],
        [{"surface": "健二"}],
        {"surface": "健二", "kana": "けんじ"},
    ],
)
def test_invalid_file_is_rejected(tmp_path: Path, entries: Any) -> None:
    path = tmp_path / "d.json"
    path.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValidationError):
        UserDictionary.load([path])


def test_default_dictionary_loads() -> None:
    UserDictionary.load([DEFAULT_DICTIONARY_PATH])


def test_kana_surrounding_spaces_are_dropped(tmp_path: Path) -> None:
    path = write_dict(tmp_path / "d.json", [{"surface": "健二", "kana": " けんじ \n"}])
    assert UserDictionary.load([path]).apply("健二") == [Segment("健二", "けんじ", "dict")]


def test_same_surface_after_normalize_later_line_wins(tmp_path: Path) -> None:
    path = write_dict(
        tmp_path / "d.json",
        [{"surface": "Ｋ太", "kana": "けーた"}, {"surface": "K太", "kana": "けいた"}],
    )
    assert UserDictionary.load([path]).apply("K太") == [Segment("K太", "けいた", "dict")]
