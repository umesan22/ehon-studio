import json
import logging
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from ehon.config import Settings
from ehon.schemas import Book, Page, Ruby
from ehon.storage.books import REFERENCE_IMAGE, BookStore


@pytest.fixture
def store(tmp_path: Path) -> BookStore:
    return BookStore(tmp_path)


def sample_page(index: int = 1) -> Page:
    return Page(
        index=index,
        text="子狐は120杯のラーメンを作った。",
        reading="こぎつねは ひゃくにじゅっぱいの ラーメンを つくった。",
        ruby=[
            Ruby(surface="子狐", kana="こぎつね"),
            Ruby(surface="120杯", kana="ひゃくにじゅっぱい"),
        ],
        warnings=["今日: きょう（候補: きょう、こんにち）"],
        image_prompt="watercolor picture book, a cook in a ramen shop",
        image=f"page_{index:03d}.png",
        image_with_text=f"page_{index:03d}_text.png",
        narration=True,
        audio=f"page_{index:03d}.wav",
        tts_engine="kokoro",
        status="done",
    )


def test_settings_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("EHON_DATA_DIR", "EHON_FAKE_MODELS", "EHON_KEEP_MODELS_LOADED"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings()
    assert settings.data_dir == Path("./data")
    assert settings.fake_models is False
    assert settings.keep_models_loaded is False


def test_settings_from_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("EHON_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("EHON_FAKE_MODELS", "1")
    monkeypatch.setenv("EHON_KEEP_MODELS_LOADED", "true")
    settings = Settings()
    assert settings.data_dir == tmp_path
    assert settings.fake_models is True
    assert settings.keep_models_loaded is True


def test_schemas_reject_unknown_values() -> None:
    with pytest.raises(ValidationError):
        Book.model_validate({"id": "abcdef01", "request_text": "x", "age_range": "4-6"})
    with pytest.raises(ValidationError):
        Book.model_validate({"id": "abcdef01", "request_text": "x", "art_style": "pixel"})
    with pytest.raises(ValidationError):
        Page.model_validate({"index": 1, "status": "queued"})


def test_create_writes_book_json(store: BookStore, tmp_path: Path) -> None:
    book = store.create("ラーメン屋の話", age_range="6-8", art_style="crayon", narration=False)
    assert re.fullmatch(r"[0-9a-f]{8}", book.id)
    book_file = tmp_path / "books" / book.id / "book.json"
    assert book_file.is_file()
    data = json.loads(book_file.read_text(encoding="utf-8"))
    assert data["request_text"] == "ラーメン屋の話"
    assert data["age_range"] == "6-8"
    assert data["art_style"] == "crayon"
    assert data["narration"] is False
    assert "pages" not in data


def test_create_save_get_round_trip(store: BookStore, tmp_path: Path) -> None:
    book = store.create("ラーメン屋の話")
    book.character_sheet = "白いはちまきの料理人"
    book.synopsis = "子狐がラーメンを作る"
    book.reference_image = "reference.png"
    store.save_book(book)
    for index in (1, 2):
        store.save_page(book.id, sample_page(index))
    book.pages = [sample_page(1), sample_page(2)]

    folder = tmp_path / "books" / book.id
    assert (folder / "page_001.json").is_file()
    assert (folder / "page_002.json").is_file()
    loaded = store.get(book.id)
    assert loaded == book


def test_save_page_updates_one_page(store: BookStore) -> None:
    book = store.create("ラーメン屋の話")
    store.save_page(book.id, Page(index=1, status="running"))
    store.save_page(book.id, sample_page(2))
    store.save_page(book.id, sample_page(1).model_copy(update={"audio": None, "narration": False}))

    loaded = store.get(book.id)
    assert loaded is not None
    assert [p.index for p in loaded.pages] == [1, 2]
    assert loaded.pages[0].status == "done"
    assert loaded.pages[0].narration is False
    assert loaded.pages[0].audio is None
    assert loaded.pages[1] == sample_page(2)


def test_pages_are_loaded_in_index_order(store: BookStore) -> None:
    book = store.create("x")
    for index in (1000, 10, 2, 1):
        store.save_page(book.id, Page(index=index))
    loaded = store.get(book.id)
    assert loaded is not None
    assert [p.index for p in loaded.pages] == [1, 2, 10, 1000]


def test_get_missing_or_invalid_id_returns_none(store: BookStore) -> None:
    assert store.get("00000000") is None
    assert store.get("../books") is None
    assert store.get("") is None


def test_delete_removes_the_book_folder(store: BookStore) -> None:
    book = store.create("キツネの絵本")
    store.save_page(book.id, sample_page())
    other = store.create("雨の日の話")
    folder = store.book_dir(book.id)

    assert store.delete(book.id) is True
    assert not folder.exists()
    assert store.get(book.id) is None
    assert [b.id for b in store.list()] == [other.id]
    assert sorted(p.name for p in store.root.iterdir()) == [other.id]


def test_delete_missing_or_invalid_id_returns_false(store: BookStore, tmp_path: Path) -> None:
    outside = tmp_path / "keep"
    outside.mkdir()
    store.root.mkdir(parents=True)

    assert store.delete("00000000") is False
    assert store.delete("../keep") is False
    assert store.delete("..") is False
    assert store.delete("") is False
    assert outside.is_dir()
    assert store.root.is_dir()


def test_list_returns_newest_first(store: BookStore) -> None:
    assert store.list() == []
    first = store.create("1冊目")
    second = store.create("2冊目")
    first.created_at = first.created_at.replace(year=2000)
    store.save_book(first)
    assert [b.id for b in store.list()] == [second.id, first.id]


def test_page_path(store: BookStore, tmp_path: Path) -> None:
    folder = tmp_path / "books" / "abcdef01"
    assert store.page_path("abcdef01", 1, "json") == folder / "page_001.json"
    assert store.page_path("abcdef01", 1, "image") == folder / "page_001.png"
    assert store.page_path("abcdef01", 1, "image_with_text") == folder / "page_001_text.png"
    assert store.page_path("abcdef01", 12, "audio") == folder / "page_012.wav"


def test_page_path_rejects_bad_input(store: BookStore) -> None:
    with pytest.raises(ValueError):
        store.page_path("../etc", 1, "json")
    with pytest.raises(ValueError):
        store.page_path("abcdef01", 0, "json")


def test_store_writes_only_book_and_page_json(store: BookStore, tmp_path: Path) -> None:
    book = store.create("x")
    store.save_page(book.id, sample_page(1))
    written = {p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file()}
    assert written == {f"books/{book.id}/book.json", f"books/{book.id}/page_001.json"}


def test_save_book_does_not_overwrite_pages(store: BookStore) -> None:
    book = store.create("x")
    store.save_page(book.id, Page(index=1))
    stale = store.get(book.id)
    assert stale is not None
    store.save_page(book.id, Page(index=1, status="done"))
    stale.synopsis = "abc"
    store.save_book(stale)

    loaded = store.get(book.id)
    assert loaded is not None
    assert loaded.synopsis == "abc"
    assert loaded.pages[0].status == "done"


def test_list_skips_unreadable_book(
    store: BookStore, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    good = store.create("good")
    broken = store.create("broken")
    (tmp_path / "books" / broken.id / "page_001.json").write_text("{", encoding="utf-8")

    with caplog.at_level(logging.WARNING, logger="ehon.storage.books"):
        books = store.list()
    assert [b.id for b in books] == [good.id]
    assert broken.id in caplog.text
    with pytest.raises(json.JSONDecodeError):
        store.get(broken.id)


def test_list_skips_book_with_invalid_values(
    store: BookStore, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    good = store.create("good")
    broken = store.create("broken")
    (tmp_path / "books" / broken.id / "page_001.json").write_text(
        '{"index": 1, "status": "queued"}', encoding="utf-8"
    )
    with caplog.at_level(logging.WARNING, logger="ehon.storage.books"):
        books = store.list()
    assert [b.id for b in books] == [good.id]
    assert broken.id in caplog.text
    with pytest.raises(ValidationError):
        store.get(broken.id)


@pytest.mark.parametrize(
    "content",
    [b"[]", b"null", b"\x82\xa0"],
    ids=["list", "null", "not_utf8"],
)
def test_list_skips_book_with_malformed_book_json(
    store: BookStore, tmp_path: Path, caplog: pytest.LogCaptureFixture, content: bytes
) -> None:
    good = store.create("good")
    broken = store.create("broken")
    (tmp_path / "books" / broken.id / "book.json").write_bytes(content)

    with caplog.at_level(logging.WARNING, logger="ehon.storage.books"):
        books = store.list()
    assert [b.id for b in books] == [good.id]
    assert broken.id in caplog.text


def test_list_skips_folder_without_book_json(store: BookStore, tmp_path: Path) -> None:
    good = store.create("good")
    (tmp_path / "books" / "0123abcd").mkdir()
    assert [b.id for b in store.list()] == [good.id]


def test_reference_image_path(store: BookStore, tmp_path: Path) -> None:
    path = store.book_dir("abcdef01") / REFERENCE_IMAGE
    assert path == tmp_path / "books" / "abcdef01" / "reference.png"
