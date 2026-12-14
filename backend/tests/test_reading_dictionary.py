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
            {"surface": "子狐", "kana": "こぎつね", "note": ""},
            {"surface": "子狐丸", "kana": "こぎつねまる", "note": ""},
        ],
    )
    segments = UserDictionary.load([path]).apply("子狐丸と子狐")
    assert segments == [
        Segment("子狐丸", "こぎつねまる", "dict"),
        Segment("と"),
        Segment("子狐", "こぎつね", "dict"),
    ]


def test_unmatched_text_stays_undecided(tmp_path: Path) -> None:
    path = write_dict(tmp_path / "d.json", [{"surface": "子狐", "kana": "こぎつね", "note": ""}])
    segments = UserDictionary.load([path]).apply("子狐は120杯のラーメンを作った。")
    assert segments == [
        Segment("子狐", "こぎつね", "dict"),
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
        [{"surface": "子狐", "kana": "こぎつね"}, {"surface": "ぽんた", "kana": "ぽんた"}],
    )
    segments = UserDictionary.load([path]).apply("子狐子狐ぽんた")
    assert [s.surface for s in segments] == ["子狐", "子狐", "ぽんた"]
    assert all(s.source == "dict" for s in segments)


def test_empty_text_and_empty_dictionary() -> None:
    assert UserDictionary().apply("") == []
    assert UserDictionary().apply("むかし") == [Segment("むかし")]


@pytest.mark.parametrize(
    "entries",
    [
        [{"surface": "", "kana": "から"}],
        [{"surface": "子狐", "kana": " "}],
        [{"surface": "子狐"}],
        {"surface": "子狐", "kana": "こぎつね"},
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
    path = write_dict(tmp_path / "d.json", [{"surface": "子狐", "kana": " こぎつね \n"}])
    assert UserDictionary.load([path]).apply("子狐") == [Segment("子狐", "こぎつね", "dict")]


def test_same_surface_after_normalize_later_line_wins(tmp_path: Path) -> None:
    path = write_dict(
        tmp_path / "d.json",
        [{"surface": "Ｋ太", "kana": "けーた"}, {"surface": "K太", "kana": "けいた"}],
    )
    assert UserDictionary.load([path]).apply("K太") == [Segment("K太", "けいた", "dict")]
