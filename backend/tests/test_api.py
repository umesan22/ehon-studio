import json
import re
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from ehon.api import AppState
from ehon.api.app import create_app
from ehon.api.routes_system import (
    MODELS,
    ModelSpec,
    _byte_counter,
    download_events,
    download_model,
    is_downloaded,
)
from ehon.config import Settings
from ehon.models.fakes import FAKE_SCENE_PROMPT
from ehon.pipeline.progress import EventFn, ProgressEvent
from ehon.schemas import Book, Page, PageStatus
from ehon.storage.books import BookStore

TIMEOUT = 5.0

BOOK_DEFAULTS = {
    "age_range": "3-5",
    "art_style": "watercolor",
    "narration": True,
    "page_count": 5,
    "aspect": "landscape",
}


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def client(data_dir: Path) -> TestClient:
    return TestClient(create_app(Settings(data_dir=data_dir, fake_models=True)))


def create_book(client: TestClient, **body: object) -> dict[str, Any]:
    response = client.post("/books", json={"request_text": "キツネの絵本", **body})
    assert response.status_code == 201
    return response.json()


def read_events(client: TestClient, job_id: str) -> list[dict[str, Any]]:
    """The events of a job, checking that every non-empty line is one data: line."""
    with client.stream("GET", f"/jobs/{job_id}/events") as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        lines = [line for line in response.iter_lines() if line]
    assert all(line.startswith("data: ") for line in lines)
    return [json.loads(line.removeprefix("data: ")) for line in lines]


def make_pages(client: TestClient, book_id: str) -> dict[str, Any]:
    response = client.post(f"/books/{book_id}/generate")
    assert response.status_code == 202
    events = read_events(client, response.json()["job_id"])
    assert events[-1]["stage"] == "done"
    return response.json()


# Books


def test_create_book_uses_defaults(client: TestClient) -> None:
    book = create_book(client)
    assert book["request_text"] == "キツネの絵本"
    assert {key: book[key] for key in BOOK_DEFAULTS} == BOOK_DEFAULTS
    assert book["pages"] == []


def test_create_book_keeps_given_settings(client: TestClient) -> None:
    book = create_book(client, age_range="6-8", art_style="crayon", narration=False)
    assert (book["age_range"], book["art_style"], book["narration"]) == ("6-8", "crayon", False)


@pytest.mark.parametrize("body", [{"request_text": ""}, {"request_text": "  "}, {}])
def test_create_book_without_request_text_is_422(client: TestClient, body: dict[str, str]) -> None:
    assert client.post("/books", json=body).status_code == 422


@pytest.mark.parametrize("page_count", [3, 12])
def test_create_book_keeps_the_page_count(
    client: TestClient, data_dir: Path, page_count: int
) -> None:
    book = create_book(client, page_count=page_count)
    assert book["page_count"] == page_count
    saved = json.loads((data_dir / "books" / book["id"] / "book.json").read_text(encoding="utf-8"))
    assert saved["page_count"] == page_count


@pytest.mark.parametrize("page_count", [2, 13, 3.5, "5", None])
def test_create_book_with_a_wrong_page_count_is_422(client: TestClient, page_count: object) -> None:
    response = client.post("/books", json={"request_text": "キツネ", "page_count": page_count})
    assert response.status_code == 422


def test_create_book_with_unknown_style_is_422(client: TestClient) -> None:
    response = client.post("/books", json={"request_text": "キツネ", "art_style": "pixel"})
    assert response.status_code == 422


def test_create_book_with_unknown_aspect_is_422(client: TestClient) -> None:
    response = client.post("/books", json={"request_text": "キツネ", "aspect": "square"})
    assert response.status_code == 422


def picture_size(data_dir: Path, book_id: str, name: str) -> tuple[int, int]:
    with Image.open(data_dir / "books" / book_id / name) as picture:
        return picture.size


def test_portrait_book_draws_every_picture_tall(client: TestClient, data_dir: Path) -> None:
    book = create_book(client, aspect="portrait", page_count=3)
    assert book["aspect"] == "portrait"

    make_pages(client, book["id"])

    saved = client.get(f"/books/{book['id']}").json()
    assert saved["aspect"] == "portrait"
    names = [saved["reference_image"]]
    for page in saved["pages"]:
        names += [page["image"], page["image_with_text"]]
    assert len(names) == 7
    for name in names:
        assert picture_size(data_dir, book["id"], name) == (768, 1024)


def test_landscape_book_draws_every_picture_wide(client: TestClient, data_dir: Path) -> None:
    book = create_book(client, page_count=3)

    make_pages(client, book["id"])

    saved = client.get(f"/books/{book['id']}").json()
    assert picture_size(data_dir, book["id"], saved["reference_image"]) == (1024, 768)
    for page in saved["pages"]:
        assert picture_size(data_dir, book["id"], page["image_with_text"]) == (1024, 768)


def test_book_saved_without_aspect_is_landscape(client: TestClient, data_dir: Path) -> None:
    book = create_book(client)
    path = data_dir / "books" / book["id"] / "book.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    del saved["aspect"]
    path.write_text(json.dumps(saved), encoding="utf-8")

    assert client.get(f"/books/{book['id']}").json()["aspect"] == "landscape"


def test_book_saved_without_draft_is_not_a_draft(client: TestClient, data_dir: Path) -> None:
    book = create_book(client)
    path = data_dir / "books" / book["id"] / "book.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    del saved["draft"]
    path.write_text(json.dumps(saved), encoding="utf-8")

    assert client.get(f"/books/{book['id']}").json()["draft"] is False
    assert summary_of(client, book["id"])["status"] != "draft"


@pytest.mark.parametrize("target", ["image", "all"])
def test_regenerated_picture_of_portrait_book_stays_tall(
    client: TestClient, data_dir: Path, target: str
) -> None:
    book = create_book(client, aspect="portrait", page_count=3)
    make_pages(client, book["id"])
    for name in ("page_001.png", "page_001_text.png"):
        (data_dir / "books" / book["id"] / name).unlink()

    job = client.post(f"/books/{book['id']}/pages/1/regenerate", json={"target": target}).json()
    assert read_events(client, job["job_id"])[-1]["stage"] == "done"

    for name in ("page_001.png", "page_001_text.png"):
        assert picture_size(data_dir, book["id"], name) == (768, 1024)


def test_get_book(client: TestClient) -> None:
    first = create_book(client)
    create_book(client, request_text="雨の日の話")
    assert client.get(f"/books/{first['id']}").json() == {**first, "plan_job_id": None}


SUMMARY_KEYS = {
    "id",
    "title",
    "request_text",
    "age_range",
    "art_style",
    "page_count",
    "cover",
    "status",
    "created_at",
}


def save_pages(data_dir: Path, book_id: str, *pages: Page) -> None:
    store = BookStore(data_dir)
    for page in pages:
        store.save_page(book_id, page)


def summary_of(client: TestClient, book_id: str) -> dict[str, Any]:
    return next(b for b in client.get("/books").json() if b["id"] == book_id)


def test_list_books_returns_summaries_newest_first(client: TestClient, data_dir: Path) -> None:
    store = BookStore(data_dir)
    old = create_book(client, page_count=3)
    make_pages(client, old["id"])
    new = create_book(client, request_text="雨の日の話", age_range="6-8", art_style="crayon")
    # Set the times, so the order does not depend on how fast the books were made.
    for book_id, created_at in [
        (old["id"], datetime(2026, 1, 1, tzinfo=UTC)),
        (new["id"], datetime(2026, 2, 1, tzinfo=UTC)),
    ]:
        book = store.get(book_id)
        assert book is not None
        store.save_book(book.model_copy(update={"created_at": created_at}))
    made = store.get(old["id"])
    assert made is not None

    listed = client.get("/books").json()
    assert [b["id"] for b in listed] == [new["id"], old["id"]]
    assert all(set(b) == SUMMARY_KEYS for b in listed)
    assert listed[0] == {
        "id": new["id"],
        "title": "",
        "request_text": "雨の日の話",
        "age_range": "6-8",
        "art_style": "crayon",
        "page_count": 0,
        "cover": None,
        "status": "making",
        "created_at": "2026-02-01T00:00:00Z",
    }
    assert listed[1]["title"] == made.title
    assert listed[1]["page_count"] == 3
    assert listed[1]["cover"] == "page_001_text.png"
    assert listed[1]["status"] == "done"


@pytest.mark.parametrize(
    ("image_with_text", "image", "cover"),
    [
        ("page_001_text.png", "page_001.png", "page_001_text.png"),
        (None, "page_001.png", "page_001.png"),
        (None, None, None),
    ],
)
def test_list_books_cover_is_the_first_page(
    client: TestClient,
    data_dir: Path,
    image_with_text: str | None,
    image: str | None,
    cover: str | None,
) -> None:
    book = create_book(client)
    save_pages(
        data_dir,
        book["id"],
        Page(index=2, image="page_002.png", image_with_text="page_002_text.png", status="done"),
        Page(index=1, image=image, image_with_text=image_with_text, status="done"),
    )
    assert summary_of(client, book["id"])["cover"] == cover


@pytest.mark.parametrize(
    ("statuses", "status"),
    [
        (["done", "running", "failed"], "making"),
        (["done", "pending"], "making"),
        (["done", "failed"], "failed"),
        (["done", "failed", "canceled"], "canceled"),
        (["canceled", "running"], "making"),
        (["done", "done"], "done"),
        ([], "making"),
    ],
)
def test_list_books_status(
    client: TestClient, data_dir: Path, statuses: list[PageStatus], status: str
) -> None:
    book = create_book(client)
    pages = [Page(index=i, status=s) for i, s in enumerate(statuses, start=1)]
    save_pages(data_dir, book["id"], *pages)
    summary = summary_of(client, book["id"])
    assert summary["status"] == status
    assert summary["page_count"] == len(statuses)


def test_list_books_skips_unreadable_book(client: TestClient, data_dir: Path) -> None:
    good = create_book(client)
    broken = create_book(client, request_text="雨の日の話")
    (data_dir / "books" / broken["id"] / "page_001.json").write_text("{", encoding="utf-8")

    assert [b["id"] for b in client.get("/books").json()] == [good["id"]]


@pytest.mark.parametrize("book_id", ["0000abcd", "not-an-id"])
def test_unknown_book_is_404(client: TestClient, book_id: str) -> None:
    assert client.get(f"/books/{book_id}").status_code == 404
    assert client.post(f"/books/{book_id}/generate").status_code == 404


# Pages and events


def test_generate_makes_every_page_and_ends_with_done(client: TestClient) -> None:
    book = create_book(client, page_count=3)
    response = client.post(f"/books/{book['id']}/generate")
    assert response.status_code == 202
    assert set(response.json()) == {"job_id"}

    events = read_events(client, response.json()["job_id"])
    assert events[-1]["stage"] == "done"
    assert events[-1]["overall_percent"] == 100
    overall = [e["overall_percent"] for e in events]
    assert overall == sorted(overall)
    assert {e["stage"] for e in events} >= {"plan", "story", "reading", "image", "textlayer", "tts"}
    assert {e["pages"] for e in events} == {3}
    assert "おはなしを考えています（2/3ページ）" in {e["label"] for e in events}

    pages = client.get(f"/books/{book['id']}").json()["pages"]
    assert [p["index"] for p in pages] == [1, 2, 3]
    assert {p["status"] for p in pages} == {"done"}
    assert (pages[0]["image"], pages[0]["image_with_text"], pages[0]["audio"]) == (
        "page_001.png",
        "page_001_text.png",
        "page_001.wav",
    )


def test_generate_twice_is_409(client: TestClient) -> None:
    book = create_book(client)
    release = block_jobs(client)
    try:
        job = client.post(f"/books/{book['id']}/generate")
        assert job.status_code == 202
        # The job waits in the queue; its pending pages are saved already.
        pages = client.get(f"/books/{book['id']}").json()["pages"]
        assert [(p["index"], p["status"]) for p in pages] == [(i, "pending") for i in range(1, 6)]
        assert client.post(f"/books/{book['id']}/generate").status_code == 409
    finally:
        release.set()
    assert read_events(client, job.json()["job_id"])[-1]["stage"] == "done"
    assert client.post(f"/books/{book['id']}/generate").status_code == 409


def test_generate_without_narration_makes_no_audio(client: TestClient) -> None:
    book = create_book(client, narration=False, page_count=3)
    make_pages(client, book["id"])
    pages = client.get(f"/books/{book['id']}").json()["pages"]
    assert [(p["narration"], p["audio"], p["status"]) for p in pages] == [(False, None, "done")] * 3


def test_adding_one_page_is_gone(client: TestClient) -> None:
    book = create_book(client)
    assert client.post(f"/books/{book['id']}/pages").status_code in (404, 405)


def test_unknown_job_is_404(client: TestClient) -> None:
    assert client.get("/jobs/nope/events").status_code == 404


def test_events_of_a_finished_job_are_sent_again(client: TestClient) -> None:
    book = create_book(client)
    job_id = make_pages(client, book["id"])["job_id"]
    events = read_events(client, job_id)
    assert events[-1] == {**events[-1], "stage": "done", "overall_percent": 100}


# Editing and making again


def test_edit_page_makes_the_reading_again_but_not_the_files(
    client: TestClient, data_dir: Path
) -> None:
    book = create_book(client)
    make_pages(client, book["id"])
    folder = data_dir / "books" / book["id"]
    files = {name: (folder / name).stat().st_mtime_ns for name in ("page_001.png", "page_001.wav")}

    response = client.patch(f"/books/{book['id']}/pages/1", json={"text": "犬が 3匹 いました。"})
    assert response.status_code == 200
    page = response.json()
    assert page["text"] == "犬が 3匹 いました。"
    assert "さんびき" in page["reading"]
    assert {"surface": "犬", "kana": "いぬ"} in page["ruby"]
    assert page["image"] == "page_001.png"
    assert page["audio"] == "page_001.wav"
    assert {name: (folder / name).stat().st_mtime_ns for name in files} == files
    saved = client.get(f"/books/{book['id']}").json()["pages"][0]
    assert saved["reading"] == page["reading"]


def test_edit_page_uses_the_books_dictionary_over_the_apps(client: TestClient) -> None:
    book = create_book(client)
    make_pages(client, book["id"])
    app_entry = {"surface": "子狐", "kana": "こきつね", "note": ""}
    book_entry = {"surface": "子狐", "kana": "こぎつね", "note": "お話に出てくる動物"}
    assert client.put("/dictionary", json=[app_entry]).status_code == 200
    assert client.put(f"/books/{book['id']}/dictionary", json=[book_entry]).status_code == 200

    page = client.patch(f"/books/{book['id']}/pages/1", json={"text": "子狐が走る。"}).json()
    assert "こぎつね" in page["reading"]
    assert "こきつね" not in page["reading"]


def block_jobs(client: TestClient) -> threading.Event:
    """Submit a job that holds the queue until the returned event is set."""
    release = threading.Event()

    def blocker(emit: EventFn) -> None:
        assert release.wait(TIMEOUT)

    app = client.app
    assert isinstance(app, FastAPI)
    state = app.state.ehon
    assert isinstance(state, AppState)
    state.jobs.submit(blocker)
    return release


def test_edit_page_with_a_queued_job_is_409(client: TestClient) -> None:
    book = create_book(client)
    release = block_jobs(client)
    job = client.post(f"/books/{book['id']}/generate").json()
    try:
        response = client.patch(f"/books/{book['id']}/pages/1", json={"text": "犬が いました。"})
        assert response.status_code == 409
        assert response.json()["detail"] == "page is being generated"
    finally:
        release.set()
    assert read_events(client, job["job_id"])[-1]["stage"] == "done"


def test_edit_page_after_its_job_is_saved(client: TestClient) -> None:
    book = create_book(client)
    release = block_jobs(client)
    job = client.post(f"/books/{book['id']}/generate").json()
    release.set()
    assert read_events(client, job["job_id"])[-1]["stage"] == "done"

    response = client.patch(f"/books/{book['id']}/pages/1", json={"text": "犬が いました。"})
    assert response.status_code == 200
    page = client.get(f"/books/{book['id']}").json()["pages"][0]
    assert page["text"] == "犬が いました。"


def test_edit_page_while_it_is_made_again_is_409(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = create_book(client)
    make_pages(client, book["id"])
    started = threading.Event()
    release = threading.Event()

    def slow_regenerate(*args: object, **kwargs: object) -> None:
        started.set()
        assert release.wait(TIMEOUT)

    monkeypatch.setattr("ehon.api.routes_books.regenerate_page", slow_regenerate)
    url = f"/books/{book['id']}/pages/1"
    job = client.post(f"{url}/regenerate", json={"target": "audio"}).json()
    try:
        assert started.wait(TIMEOUT)
        assert client.patch(url, json={"text": "犬が いました。"}).status_code == 409
    finally:
        release.set()
    assert read_events(client, job["job_id"])[-1]["stage"] == "done"
    assert client.patch(url, json={"text": "犬が いました。"}).status_code == 200


def test_delete_book(client: TestClient, data_dir: Path) -> None:
    book = create_book(client)
    make_pages(client, book["id"])
    other = create_book(client, request_text="雨の日の話")

    response = client.delete(f"/books/{book['id']}")
    assert response.status_code == 204
    assert response.content == b""
    assert client.get(f"/books/{book['id']}").status_code == 404
    assert not (data_dir / "books" / book["id"]).exists()
    assert [b["id"] for b in client.get("/books").json()] == [other["id"]]


@pytest.mark.parametrize("book_id", ["0000abcd", "not-an-id"])
def test_delete_unknown_book_is_404(client: TestClient, book_id: str) -> None:
    response = client.delete(f"/books/{book_id}")
    assert response.status_code == 404
    assert response.json()["detail"] == "book not found"


def test_delete_book_with_a_queued_page_is_409(client: TestClient) -> None:
    book = create_book(client)
    release = block_jobs(client)
    job = client.post(f"/books/{book['id']}/generate").json()
    try:
        assert client.delete(f"/books/{book['id']}").status_code == 409
        assert client.get(f"/books/{book['id']}").status_code == 200
    finally:
        release.set()
    assert read_events(client, job["job_id"])[-1]["stage"] == "done"
    assert client.delete(f"/books/{book['id']}").status_code == 204


def test_delete_book_while_a_page_is_made_again_is_409(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = create_book(client)
    make_pages(client, book["id"])
    started = threading.Event()
    release = threading.Event()

    def slow_regenerate(*args: object, **kwargs: object) -> None:
        started.set()
        assert release.wait(TIMEOUT)

    monkeypatch.setattr("ehon.api.routes_books.regenerate_page", slow_regenerate)
    url = f"/books/{book['id']}"
    job = client.post(f"{url}/pages/1/regenerate", json={"target": "audio"}).json()
    try:
        assert started.wait(TIMEOUT)
        assert client.delete(url).status_code == 409
        assert client.get(url).status_code == 200
    finally:
        release.set()
    assert read_events(client, job["job_id"])[-1]["stage"] == "done"
    assert client.delete(url).status_code == 204


def book_files(data_dir: Path, book_id: str) -> dict[str, bytes]:
    folder = data_dir / "books" / book_id
    return {path.name: path.read_bytes() for path in sorted(folder.iterdir()) if path.is_file()}


def test_edit_book_changes_only_the_title(client: TestClient, data_dir: Path) -> None:
    book = create_book(client, page_count=3)
    make_pages(client, book["id"])
    before = book_files(data_dir, book["id"])
    saved_before = json.loads(before.pop("book.json"))

    response = client.patch(f"/books/{book['id']}", json={"title": "あめの ひの きつね"})

    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "あめの ひの きつね"
    assert [p["index"] for p in body["pages"]] == [1, 2, 3]
    after = book_files(data_dir, book["id"])
    saved_after = json.loads(after.pop("book.json"))
    assert saved_after == {**saved_before, "title": "あめの ひの きつね"}
    assert after == before
    assert client.get(f"/books/{book['id']}").json() == {**body, "plan_job_id": None}


def test_edit_book_strips_the_title(client: TestClient, data_dir: Path) -> None:
    book = create_book(client)
    response = client.patch(f"/books/{book['id']}", json={"title": "　 きつねの さんぽ \n"})
    assert response.status_code == 200
    assert response.json()["title"] == "きつねの さんぽ"
    saved = json.loads((data_dir / "books" / book["id"] / "book.json").read_text(encoding="utf-8"))
    assert saved["title"] == "きつねの さんぽ"


@pytest.mark.parametrize("title", ["あ", "あ" * 40, " " + "あ" * 40 + " "])
def test_edit_book_keeps_a_title_of_1_to_40_characters(client: TestClient, title: str) -> None:
    book = create_book(client)
    response = client.patch(f"/books/{book['id']}", json={"title": title})
    assert response.status_code == 200
    assert response.json()["title"] == title.strip()


@pytest.mark.parametrize("body", [{"title": ""}, {"title": " 　\n"}, {"title": "あ" * 41}, {}])
def test_edit_book_with_a_wrong_title_is_422(
    client: TestClient, data_dir: Path, body: dict[str, str]
) -> None:
    book = create_book(client)
    path = data_dir / "books" / book["id"] / "book.json"
    before = path.read_bytes()
    assert client.patch(f"/books/{book['id']}", json=body).status_code == 422
    assert path.read_bytes() == before


def test_edit_unknown_book_is_404(client: TestClient) -> None:
    response = client.patch("/books/0000abcd", json={"title": "きつね"})
    assert response.status_code == 404
    assert response.json()["detail"] == "book not found"


def test_edit_book_with_a_queued_page_is_409(client: TestClient, data_dir: Path) -> None:
    book = create_book(client)
    release = block_jobs(client)
    job = client.post(f"/books/{book['id']}/generate").json()
    try:
        response = client.patch(f"/books/{book['id']}", json={"title": "あたらしい だいめい"})
        assert response.status_code == 409
        assert response.json()["detail"] == "book is being generated"
    finally:
        release.set()
    assert read_events(client, job["job_id"])[-1]["stage"] == "done"
    assert client.get(f"/books/{book['id']}").json()["title"] != "あたらしい だいめい"
    response = client.patch(f"/books/{book['id']}", json={"title": "あたらしい だいめい"})
    assert response.status_code == 200


def test_edit_book_while_a_page_is_made_again_is_409(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = create_book(client)
    make_pages(client, book["id"])
    started = threading.Event()
    release = threading.Event()

    def slow_regenerate(*args: object, **kwargs: object) -> None:
        started.set()
        assert release.wait(TIMEOUT)

    monkeypatch.setattr("ehon.api.routes_books.regenerate_page", slow_regenerate)
    url = f"/books/{book['id']}"
    job = client.post(f"{url}/pages/1/regenerate", json={"target": "all"}).json()
    try:
        assert started.wait(TIMEOUT)
        response = client.patch(url, json={"title": "あたらしい だいめい"})
        assert response.status_code == 409
        assert response.json()["detail"] == "book is being generated"
    finally:
        release.set()
    assert read_events(client, job["job_id"])[-1]["stage"] == "done"
    assert client.patch(url, json={"title": "あたらしい だいめい"}).status_code == 200


def test_edited_title_is_shown_in_the_list_and_the_pdf_name(client: TestClient) -> None:
    book = create_book(client, page_count=3)
    make_pages(client, book["id"])

    assert client.patch(f"/books/{book['id']}", json={"title": "あめの ひ"}).status_code == 200

    summaries = client.get("/books").json()
    assert [(s["id"], s["title"]) for s in summaries] == [(book["id"], "あめの ひ")]
    disposition = client.get(f"/books/{book['id']}/pdf").headers["content-disposition"]
    assert disposition.endswith("filename*=UTF-8''%E3%81%82%E3%82%81%E3%81%AE%20%E3%81%B2.pdf")


@pytest.mark.parametrize("age_range", ["0-2", "3-5"])
def test_edit_book_keeps_kanji_for_young_children(client: TestClient, age_range: str) -> None:
    book = create_book(client, age_range=age_range)
    response = client.patch(f"/books/{book['id']}", json={"title": "雨の日の子狐"})
    assert response.status_code == 200
    assert response.json()["title"] == "雨の日の子狐"
    assert client.get(f"/books/{book['id']}").json()["title"] == "雨の日の子狐"


def test_edit_unknown_page_is_404(client: TestClient) -> None:
    book = create_book(client)
    assert client.patch(f"/books/{book['id']}/pages/1", json={"text": "あ"}).status_code == 404


@pytest.mark.parametrize("target", ["image", "text", "audio", "all"])
def test_regenerate_runs_a_job(client: TestClient, target: str) -> None:
    book = create_book(client)
    make_pages(client, book["id"])
    response = client.post(f"/books/{book['id']}/pages/1/regenerate", json={"target": target})
    assert response.status_code == 202
    assert set(response.json()) == {"job_id"}
    events = read_events(client, response.json()["job_id"])
    assert events[-1]["stage"] == "done"
    assert events[-1]["overall_percent"] == 100


def test_regenerate_audio_adds_audio_to_a_page_without_it(client: TestClient) -> None:
    book = create_book(client, narration=False)
    make_pages(client, book["id"])
    job = client.post(f"/books/{book['id']}/pages/1/regenerate", json={"target": "audio"}).json()
    read_events(client, job["job_id"])
    page = client.get(f"/books/{book['id']}").json()["pages"][0]
    assert page["audio"] == "page_001.wav"


def test_regenerate_checks_target_and_page(client: TestClient) -> None:
    book = create_book(client)
    make_pages(client, book["id"])
    url = f"/books/{book['id']}/pages"
    assert client.post(f"{url}/1/regenerate", json={"target": "voice"}).status_code == 422
    assert client.post(f"{url}/6/regenerate", json={"target": "all"}).status_code == 404


# Files


@pytest.mark.parametrize(
    ("name", "media_type"),
    [
        ("page_001.png", "image/png"),
        ("page_001_text.png", "image/png"),
        ("page_001.wav", "audio/"),
    ],
)
def test_files_returns_pictures_and_audio(client: TestClient, name: str, media_type: str) -> None:
    book = create_book(client)
    make_pages(client, book["id"])
    response = client.get(f"/books/{book['id']}/files/{name}")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith(media_type)


def test_files_returns_the_reference_picture(client: TestClient, data_dir: Path) -> None:
    book = create_book(client)
    (data_dir / "books" / book["id"] / "reference.png").write_bytes(b"png")
    response = client.get(f"/books/{book['id']}/files/reference.png")
    assert response.status_code == 200
    assert response.content == b"png"


@pytest.mark.parametrize(
    "name",
    [
        "../book.json",
        "..%2Fbook.json",
        "%2E%2E%2Fbook.json",
        "book.json",
        "page_001.json",
        "dictionary.json",
        "page_1.png",
        "page_009.png",
    ],
)
def test_files_refuses_other_names(client: TestClient, name: str) -> None:
    book = create_book(client)
    make_pages(client, book["id"])
    assert client.get(f"/books/{book['id']}/files/{name}").status_code == 404


def test_files_are_not_reused_by_the_browser(client: TestClient) -> None:
    book = create_book(client)
    make_pages(client, book["id"])
    response = client.get(f"/books/{book['id']}/files/page_001.png")
    assert response.headers["cache-control"] == "no-cache"


def test_files_of_unknown_book_is_404(client: TestClient) -> None:
    assert client.get("/books/0000abcd/files/page_001.png").status_code == 404


# PDF


def test_pdf_of_a_finished_book(client: TestClient) -> None:
    book = create_book(client, page_count=3)
    make_pages(client, book["id"])

    response = client.get(f"/books/{book['id']}/pdf")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["cache-control"] == "no-store"
    assert response.content.startswith(b"%PDF")
    # The cover and three pages.
    assert b"/Count 4" in response.content


def test_pdf_of_a_portrait_book_has_portrait_a4_sheets(client: TestClient) -> None:
    book = create_book(client, aspect="portrait", page_count=3)
    make_pages(client, book["id"])

    response = client.get(f"/books/{book['id']}/pdf")

    assert response.status_code == 200
    boxes = re.findall(rb"/MediaBox \[ 0 0 ([\d.]+) ([\d.]+) \]", response.content)
    assert len(boxes) == 4
    for width, height in boxes:
        # A4 portrait in points.
        assert (float(width), float(height)) == pytest.approx((595.28, 841.89), abs=1.0)


def test_pdf_is_downloaded_with_the_title_as_its_name(client: TestClient, data_dir: Path) -> None:
    book = create_book(client, page_count=3)
    make_pages(client, book["id"])
    store = BookStore(data_dir)
    saved = store.get(book["id"])
    assert saved is not None
    saved.title = "きつね/の さんぽ"
    store.save_book(saved)

    disposition = client.get(f"/books/{book['id']}/pdf").headers["content-disposition"]

    assert disposition == (
        f'attachment; filename="ehon-{book["id"]}.pdf"; '
        "filename*=UTF-8''%E3%81%8D%E3%81%A4%E3%81%AD%E3%81%AE%20%E3%81%95%E3%82%93%E3%81%BD.pdf"
    )


def test_pdf_of_a_book_without_pages_is_409(client: TestClient) -> None:
    book = create_book(client)
    assert client.get(f"/books/{book['id']}/pdf").status_code == 409


@pytest.mark.parametrize("status", ["pending", "running", "failed"])
def test_pdf_of_an_unfinished_book_is_409(
    client: TestClient, data_dir: Path, status: PageStatus
) -> None:
    book = create_book(client, page_count=3)
    make_pages(client, book["id"])
    store = BookStore(data_dir)
    saved = store.get(book["id"])
    assert saved is not None
    page = saved.pages[1]
    page.status = status
    store.save_page(book["id"], page)

    assert client.get(f"/books/{book['id']}/pdf").status_code == 409


def test_pdf_while_a_page_is_made_again_is_409(client: TestClient) -> None:
    book = create_book(client, page_count=3)
    make_pages(client, book["id"])
    release = block_jobs(client)
    job = client.post(f"/books/{book['id']}/pages/1/regenerate", json={"target": "image"}).json()
    try:
        response = client.get(f"/books/{book['id']}/pdf")
        assert response.status_code == 409
        assert response.json()["detail"] == "book is being generated"
    finally:
        release.set()
    assert read_events(client, job["job_id"])[-1]["stage"] == "done"
    assert client.get(f"/books/{book['id']}/pdf").status_code == 200


def test_pdf_is_made_holding_the_page_lock(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = create_book(client, page_count=3)
    make_pages(client, book["id"])
    app = client.app
    assert isinstance(app, FastAPI)
    state = app.state.ehon
    assert isinstance(state, AppState)
    held: list[bool] = []

    def fake_build(book: Book, folder: Path) -> bytes:
        held.append(state.page_lock.locked())
        return b"%PDF-fake"

    monkeypatch.setattr("ehon.api.routes_books.build_book_pdf", fake_build)

    response = client.get(f"/books/{book['id']}/pdf")

    assert response.status_code == 200
    assert held == [True]


def test_pdf_of_unknown_book_is_404(client: TestClient) -> None:
    assert client.get("/books/0000abcd/pdf").status_code == 404


# Reading and dictionaries


def test_reading_preview(client: TestClient) -> None:
    response = client.post("/reading/preview", json={"text": "犬が 3匹 いました。"})
    assert response.status_code == 200
    result = response.json()
    assert "さんびき" in result["reading"]
    assert set(result) == {"reading", "ruby", "warnings"}


def test_reading_preview_uses_the_apps_dictionary(client: TestClient) -> None:
    client.put("/dictionary", json=[{"surface": "子狐", "kana": "こきつね", "note": ""}])
    result = client.post("/reading/preview", json={"text": "子狐が走る。"}).json()
    assert "こきつね" in result["reading"]


def test_app_dictionary_is_saved_to_data(client: TestClient, data_dir: Path) -> None:
    assert client.get("/dictionary").json() == []
    entries = [{"surface": "子狐", "kana": "こぎつね", "note": "お話に出てくる動物"}]
    assert client.put("/dictionary", json=entries).json() == entries
    assert client.get("/dictionary").json() == entries
    saved = json.loads((data_dir / "dictionary.json").read_text(encoding="utf-8"))
    assert saved == entries


def test_book_dictionary_is_saved_in_the_book(client: TestClient, data_dir: Path) -> None:
    book = create_book(client)
    url = f"/books/{book['id']}/dictionary"
    assert client.get(url).json() == []
    entries = [{"surface": "コン", "kana": "こん", "note": ""}]
    assert client.put(url, json=entries).json() == entries
    assert client.get(url).json() == entries
    assert (data_dir / "books" / book["id"] / "dictionary.json").is_file()
    assert client.get("/dictionary").json() == []


def test_dictionary_refuses_blank_entries(client: TestClient) -> None:
    response = client.put("/dictionary", json=[{"surface": " ", "kana": "あ", "note": ""}])
    assert response.status_code == 422


def test_dictionary_of_unknown_book_is_404(client: TestClient) -> None:
    assert client.get("/books/0000abcd/dictionary").status_code == 404
    assert client.put("/books/0000abcd/dictionary", json=[]).status_code == 404


# System and models


def test_system_reports_device_memory_and_models(client: TestClient) -> None:
    info = client.get("/system").json()
    assert info["device"] in ("cuda", "mps", "cpu")
    assert info["memory_gb"] > 0
    assert info["fake_models"] is True
    assert info["models"] == [
        {"name": "story", "downloaded": True},
        {"name": "image", "downloaded": True},
        {"name": "tts", "downloaded": True},
    ]


def test_download_with_fake_models_finishes_at_once(client: TestClient) -> None:
    response = client.post("/models/download", json={"name": "image"})
    assert response.status_code == 202
    assert set(response.json()) == {"job_id"}
    events = read_events(client, response.json()["job_id"])
    assert events[-1]["stage"] == "done"
    assert events[-1]["overall_percent"] == 100


def test_download_of_unknown_model_is_422(client: TestClient) -> None:
    assert client.post("/models/download", json={"name": "qwen3-tts"}).status_code == 422


def hub_style_update(bar: Any, n_after: int, total: int) -> None:
    """Read and set ``total`` the way huggingface_hub 2.6's xet progress reporter does."""
    current_total = getattr(bar, "total", 0) or 0
    if n_after > 0 and current_total < n_after:
        bar.total = max(current_total, int(n_after * 1.25) + 1)
    bar.total = max(bar.total or 0, total)


def test_byte_counter_takes_hubs_total_handling() -> None:
    received: list[int] = []
    bar_class = _byte_counter(received.append)
    bar = bar_class(total=100, initial=0)

    current_total = getattr(bar, "total", 0) or 0
    assert current_total < 200
    bar.total = max(current_total, int(200 * 1.25) + 1)
    bar.total = max(bar.total or 0, 100)
    assert bar.total == 251

    bar.update(40)
    bar.set_postfix_str("1 MB/s")
    bar.refresh()
    assert received[-1] == 40
    assert not hasattr(bar, "update_transfer")


def test_byte_counter_takes_the_largest_bar_and_negative_updates() -> None:
    received: list[int] = []
    bar_class = _byte_counter(received.append)
    written = bar_class(total=100, initial=30)
    transfer = bar_class(total=100)
    transfer.update(10)
    assert received[-1] == 30
    # A failed resume rolls the bar back by the resumed bytes.
    written.update(-30)
    assert received[-1] == 10
    written.update(60)
    assert received[-1] == 60


@dataclass
class FileInfo:
    filename: str
    file_size: int
    will_download: bool
    commit_hash: str = "abc"


class FakeHub:
    """Stands in for huggingface_hub: each download reports its bytes in chunks."""

    def __init__(self, files: list[FileInfo], resumed: int = 0, chunk: int = 25) -> None:
        self.files = files
        self.resumed = resumed
        self.chunk = chunk
        self.downloaded: list[str] = []
        self.snapshots: list[dict[str, Any]] = []
        self.cached = False

    def snapshot_download(self, repo_id: str, **kwargs: Any) -> Any:
        self.snapshots.append(kwargs)
        if kwargs.get("dry_run"):
            return self.files
        if kwargs.get("local_files_only") and not self.cached:
            raise FileNotFoundError(repo_id)
        return "/cache"

    def hf_hub_download(self, repo_id: str, filename: str, **kwargs: Any) -> Any:
        size = next(f.file_size for f in self.files if f.filename == filename)
        # Like an interrupted download, the first file goes on from ``resumed`` bytes.
        initial = self.resumed if not self.downloaded else 0
        with kwargs["tqdm_class"](total=size, initial=initial, unit="B") as bar:
            # A second bar of the bytes received counts less and must not lower the progress.
            kwargs["tqdm_class"](total=size, initial=0).update(1)
            done = initial
            while done < size:
                step = min(self.chunk, size - done)
                hub_style_update(bar, done + step, size)
                bar.update(step)
                done += step
            bar.close()
        self.downloaded.append(filename)
        return f"/cache/{filename}"


def test_download_model_reports_bytes_of_all_files() -> None:
    files = [
        FileInfo("config.json", 100, will_download=False),
        FileInfo("model.bin", 200, will_download=True),
        FileInfo("voice.pt", 100, will_download=True),
    ]
    hub = FakeHub(files, resumed=50)
    progress: list[tuple[int, int]] = []

    download_model(MODELS[2], lambda done, total: progress.append((done, total)), hub)

    assert hub.downloaded == ["model.bin", "voice.pt"]
    assert {total for _, total in progress} == {400}
    received = [done for done, _ in progress]
    assert received[0] == 100
    # The resumed bytes count as received from the start of the file.
    assert received[1] == 150
    assert received == sorted(received)
    assert received[-1] == 400
    # The last call records the snapshot without downloading.
    assert hub.snapshots[-1] == {"allow_patterns": list(MODELS[2].allow_patterns or ())}


def test_download_model_downloads_nothing_when_cached() -> None:
    hub = FakeHub([FileInfo("model.bin", 10, will_download=False)])
    progress: list[tuple[int, int]] = []
    download_model(MODELS[0], lambda done, total: progress.append((done, total)), hub)
    assert hub.downloaded == []
    assert progress == [(10, 10)]
    assert hub.snapshots[0]["allow_patterns"] is None


def test_download_events_send_each_percent_once_below_100() -> None:
    events: list[ProgressEvent] = []
    on_progress = download_events(events.append)
    for done in (0, 1, 2, 50, 50, 30, 333, 400):
        on_progress(done, 400)
    assert [e.overall_percent for e in events] == [0, 12, 83, 99]
    assert {e.stage for e in events} == {"download"}
    assert all(e.stage_percent == e.overall_percent for e in events)


def test_is_downloaded_checks_the_cache_only() -> None:
    hub = FakeHub([])
    spec = ModelSpec("tts", "repo", ("a.json",))
    assert is_downloaded(spec, hub) is False
    hub.cached = True
    assert is_downloaded(spec, hub) is True
    assert hub.snapshots[-1] == {"allow_patterns": ["a.json"], "local_files_only": True}


# Canceling and going on


def test_cancel_a_queued_book_saves_its_pages_as_canceled(client: TestClient) -> None:
    book = create_book(client, page_count=3)
    release = block_jobs(client)
    try:
        job_id = client.post(f"/books/{book['id']}/generate").json()["job_id"]
        assert client.post(f"/jobs/{job_id}/cancel").status_code == 202
        events = read_events(client, job_id)
    finally:
        release.set()

    assert [(e["stage"], e["label"]) for e in events] == [("canceled", "やめました")]
    pages = client.get(f"/books/{book['id']}").json()["pages"]
    assert [(p["status"], p["failed_stage"]) for p in pages] == [("canceled", "plan")] * 3
    assert summary_of(client, book["id"])["status"] == "canceled"
    url = f"/books/{book['id']}"
    assert client.patch(f"{url}/pages/1", json={"text": "犬が いました。"}).status_code == 200
    assert client.patch(url, json={"title": "いぬの えほん"}).status_code == 200


def test_resume_makes_the_canceled_pages(client: TestClient) -> None:
    book = create_book(client, page_count=3)
    release = block_jobs(client)
    try:
        job_id = client.post(f"/books/{book['id']}/generate").json()["job_id"]
        client.post(f"/jobs/{job_id}/cancel")
    finally:
        release.set()

    response = client.post(f"/books/{book['id']}/resume")
    assert response.status_code == 202
    assert read_events(client, response.json()["job_id"])[-1]["stage"] == "done"
    pages = client.get(f"/books/{book['id']}").json()["pages"]
    assert [(p["status"], p["failed_stage"]) for p in pages] == [("done", None)] * 3
    assert all(p["image_with_text"] and p["audio"] for p in pages)
    assert client.post(f"/books/{book['id']}/resume").status_code == 409


def test_resume_while_a_page_is_made_is_409(client: TestClient, data_dir: Path) -> None:
    book = create_book(client, page_count=3)
    save_pages(data_dir, book["id"], Page(index=1, status="canceled", failed_stage="plan"))
    release = block_jobs(client)
    try:
        first = client.post(f"/books/{book['id']}/resume")
        assert first.status_code == 202
        assert client.post(f"/books/{book['id']}/resume").status_code == 409
        assert client.delete(f"/books/{book['id']}").status_code == 409
    finally:
        release.set()
    assert read_events(client, first.json()["job_id"])[-1]["stage"] == "done"


def test_resume_while_another_page_is_made_is_202(client: TestClient, data_dir: Path) -> None:
    book = create_book(client, page_count=3)
    make_pages(client, book["id"])
    save_pages(data_dir, book["id"], Page(index=1, status="canceled", failed_stage="image"))
    release = block_jobs(client)
    try:
        url = f"/books/{book['id']}"
        regenerate = client.post(f"{url}/pages/2/regenerate", json={"target": "audio"})
        assert regenerate.status_code == 202
        resume = client.post(f"{url}/resume")
        assert resume.status_code == 202
    finally:
        release.set()
    assert read_events(client, regenerate.json()["job_id"])[-1]["stage"] == "done"
    assert read_events(client, resume.json()["job_id"])[-1]["stage"] == "done"


def test_resume_a_book_without_canceled_pages_is_409(client: TestClient) -> None:
    book = create_book(client, page_count=3)
    make_pages(client, book["id"])
    assert client.post(f"/books/{book['id']}/resume").status_code == 409
    assert client.post("/books/nope/resume").status_code == 404


def test_cancel_a_queued_resume_leaves_the_pages(client: TestClient, data_dir: Path) -> None:
    book = create_book(client, page_count=3)
    save_pages(data_dir, book["id"], Page(index=1, status="canceled", failed_stage="image"))
    release = block_jobs(client)
    try:
        job_id = client.post(f"/books/{book['id']}/resume").json()["job_id"]
        assert client.post(f"/jobs/{job_id}/cancel").status_code == 202
    finally:
        release.set()
    assert read_events(client, job_id)[-1]["stage"] == "canceled"
    page = client.get(f"/books/{book['id']}").json()["pages"][0]
    assert (page["status"], page["failed_stage"]) == ("canceled", "image")
    assert client.delete(f"/books/{book['id']}").status_code == 204


def test_cancel_a_queued_regenerate_leaves_the_page(client: TestClient) -> None:
    book = create_book(client, page_count=3)
    make_pages(client, book["id"])
    before = client.get(f"/books/{book['id']}").json()["pages"][0]
    release = block_jobs(client)
    url = f"/books/{book['id']}/pages/1"
    try:
        job_id = client.post(f"{url}/regenerate", json={"target": "image"}).json()["job_id"]
        assert client.post(f"/jobs/{job_id}/cancel").status_code == 202
    finally:
        release.set()
    assert read_events(client, job_id)[-1]["stage"] == "canceled"
    assert client.get(f"/books/{book['id']}").json()["pages"][0] == before
    assert client.patch(url, json={"text": "犬が いました。"}).status_code == 200


def test_cancel_a_running_book_sets_stop(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = create_book(client, page_count=3)
    started = threading.Event()
    seen: list[bool] = []

    def waiting_generate(*args: object, stop: threading.Event, **kwargs: object) -> None:
        started.set()
        seen.append(stop.wait(TIMEOUT))
        raise RuntimeError("stopped")

    monkeypatch.setattr("ehon.api.routes_books.generate_book", waiting_generate)
    job_id = client.post(f"/books/{book['id']}/generate").json()["job_id"]
    assert started.wait(TIMEOUT)
    assert client.post(f"/jobs/{job_id}/cancel").status_code == 202

    assert read_events(client, job_id)[-1]["stage"] == "canceled"
    assert seen == [True]
    assert client.delete(f"/books/{book['id']}").status_code == 204


def test_cancel_an_ended_job_is_409(client: TestClient) -> None:
    book = create_book(client, page_count=3)
    job_id = make_pages(client, book["id"])["job_id"]
    assert client.post(f"/jobs/{job_id}/cancel").status_code == 409


def test_cancel_a_download_is_409(client: TestClient) -> None:
    release = block_jobs(client)
    try:
        job_id = client.post("/models/download", json={"name": "image"}).json()["job_id"]
        assert client.post(f"/jobs/{job_id}/cancel").status_code == 409
    finally:
        release.set()
    assert read_events(client, job_id)[-1]["stage"] == "done"


def test_cancel_unknown_job_is_404(client: TestClient) -> None:
    assert client.post("/jobs/nope/cancel").status_code == 404


# Drafts: the synopsis is checked before the pages are made


def create_draft(client: TestClient, **body: object) -> dict[str, Any]:
    return create_book(client, draft=True, page_count=3, **body)


def save_plan(client: TestClient, book_id: str, **body: object) -> Any:
    plan = {"title": "", "character_name": "", "synopsis": ["", "", ""], **body}
    return client.put(f"/books/{book_id}/plan", json=plan)


def test_create_a_draft_without_request_text(client: TestClient) -> None:
    book = create_draft(client, request_text="")
    assert (book["draft"], book["request_text"], book["pages"]) == (True, "", [])
    assert summary_of(client, book["id"])["status"] == "draft"
    assert create_book(client)["draft"] is False


def test_make_the_plan_of_a_draft(client: TestClient) -> None:
    book = create_draft(client)
    response = client.post(f"/books/{book['id']}/plan")
    assert response.status_code == 202
    events = read_events(client, response.json()["job_id"])
    assert events[-1]["stage"] == "done"
    assert {e["stage"] for e in events[:-1]} == {"plan"}

    saved = client.get(f"/books/{book['id']}").json()
    assert saved["title"] and saved["character_sheet"]
    assert len(saved["synopsis"].splitlines()) == 3
    assert (saved["draft"], saved["pages"]) == (True, [])
    assert summary_of(client, book["id"])["status"] == "draft"


def test_get_a_draft_gives_the_job_making_its_plan(client: TestClient, data_dir: Path) -> None:
    book = create_draft(client)
    assert client.get(f"/books/{book['id']}").json()["plan_job_id"] is None
    release = block_jobs(client)
    try:
        job_id = client.post(f"/books/{book['id']}/plan").json()["job_id"]
        assert client.get(f"/books/{book['id']}").json()["plan_job_id"] == job_id
        other = create_draft(client)
        assert client.get(f"/books/{other['id']}").json()["plan_job_id"] is None
    finally:
        release.set()
    assert read_events(client, job_id)[-1]["stage"] == "done"

    assert client.get(f"/books/{book['id']}").json()["plan_job_id"] is None
    saved = json.loads((data_dir / "books" / book["id"] / "book.json").read_text(encoding="utf-8"))
    assert "plan_job_id" not in saved


def test_the_job_of_a_plan_ends_before_its_last_event(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = client.app
    assert isinstance(app, FastAPI)
    state = app.state.ehon
    assert isinstance(state, AppState)
    seen: list[tuple[dict[str, str], bool]] = []

    def fake_plan_draft(book_id: str, *, on_event: EventFn, **_: object) -> None:
        on_event(ProgressEvent(stage="done", label="", stage_percent=100, overall_percent=100))
        with state.page_lock:
            seen.append((dict(state.plan_jobs), bool(state.page_jobs)))

    monkeypatch.setattr("ehon.api.routes_books.plan_draft", fake_plan_draft)
    book = create_draft(client)
    job_id = client.post(f"/books/{book['id']}/plan").json()["job_id"]
    assert read_events(client, job_id)[-1]["stage"] == "done"
    assert seen == [({}, False)]
    assert save_plan(client, book["id"]).status_code == 200


def test_get_a_draft_whose_plan_job_ends_meanwhile_gives_the_job(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The job is read before the book, so a plan saved meanwhile is not missed."""
    app = client.app
    assert isinstance(app, FastAPI)
    state = app.state.ehon
    assert isinstance(state, AppState)
    book = create_draft(client)
    state.plan_jobs[book["id"]] = "j1"
    read_book = state.store.get

    def get(book_id: str) -> Book | None:
        # The job saves the plan and ends while the book is read.
        state.plan_jobs.pop(book_id, None)
        return read_book(book_id)

    monkeypatch.setattr(state.store, "get", get)
    assert client.get(f"/books/{book['id']}").json()["plan_job_id"] == "j1"


def test_plan_of_a_draft_without_request_text_is_409(client: TestClient) -> None:
    book = create_draft(client, request_text="")
    response = client.post(f"/books/{book['id']}/plan")
    assert response.status_code == 409
    assert response.json()["detail"] == "book has no request text"


def test_plan_of_a_book_that_is_not_a_draft_is_409(client: TestClient) -> None:
    book = create_book(client, page_count=3)
    assert client.post(f"/books/{book['id']}/plan").status_code == 409
    assert save_plan(client, book["id"]).status_code == 409
    assert client.post("/books/nope/plan").status_code == 404


def test_save_the_plan_of_a_draft_as_it_is_typed(client: TestClient) -> None:
    book = create_draft(client, age_range="0-2")
    response = save_plan(
        client,
        book["id"],
        title=" 森の花 ",
        character_name="小丸",
        synopsis=["小丸が森に入る。", "", " 家に帰った。 "],
    )
    assert response.status_code == 200
    saved = client.get(f"/books/{book['id']}").json()
    assert saved["title"] == "森の花"
    assert saved["character_sheet"] == "小丸: "
    assert saved["synopsis"] == "1. 小丸が森に入る。\n2. \n3. 家に帰った。"


def test_save_the_name_keeps_the_look_of_a_made_plan(client: TestClient) -> None:
    book = create_draft(client)
    job = client.post(f"/books/{book['id']}/plan").json()
    read_events(client, job["job_id"])
    look = client.get(f"/books/{book['id']}").json()["character_sheet"].split(": ", 1)[1]

    save_plan(client, book["id"], character_name="ポン", synopsis=["a", "b", "c"])

    assert client.get(f"/books/{book['id']}").json()["character_sheet"] == f"ポン: {look}"


@pytest.mark.parametrize(
    "body",
    [
        {"synopsis": ["", ""]},
        {"synopsis": ["", "", "", ""]},
        {"synopsis": ["あ" * 101, "", ""]},
        {"title": "あ" * 41},
        {"character_name": "あ" * 21},
        {"synopsis": ["a\nb", "c", "d"]},
        {"synopsis": ["a\rb", "c", "d"]},
        {"title": "a\nb"},
        {"character_name": "a\nb"},
        {"character_name": "A: B"},
    ],
)
def test_save_a_wrong_plan_is_422(client: TestClient, body: dict[str, Any]) -> None:
    book = create_draft(client)
    assert save_plan(client, book["id"], **body).status_code == 422


def test_save_a_name_with_a_full_width_colon(client: TestClient) -> None:
    book = create_draft(client)
    assert save_plan(client, book["id"], character_name="A：B").status_code == 200
    assert client.get(f"/books/{book['id']}").json()["character_sheet"] == "A：B: "


def test_generate_a_made_and_saved_plan_runs_no_plan_model(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = create_draft(client)
    read_events(client, client.post(f"/books/{book['id']}/plan").json()["job_id"])
    made = client.get(f"/books/{book['id']}").json()
    name = made["character_sheet"].split(": ", 1)[0]
    lines = [re.sub(r"^\d+\.\s?", "", line) for line in made["synopsis"].split("\n")]

    app = client.app
    assert isinstance(app, FastAPI)
    state = app.state.ehon
    assert isinstance(state, AppState)
    calls: list[str] = []
    for method in ("plan_book", "plan_from_synopsis"):

        def record(*args: object, _method: str = method, **kwargs: object) -> None:
            calls.append(_method)
            raise AssertionError(f"{_method} must not run")

        monkeypatch.setattr(state.engines.story, method, record)

    saved = save_plan(client, book["id"], title=made["title"], character_name=name, synopsis=lines)
    assert saved.status_code == 200
    make_pages(client, book["id"])

    done = client.get(f"/books/{book['id']}").json()
    assert [page["status"] for page in done["pages"]] == ["done"] * 3
    assert (done["title"], done["character_sheet"]) == (made["title"], made["character_sheet"])
    assert calls == []


def test_generate_counts_its_jobs_before_a_plan_can_be_saved(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A PUT /plan after generate read the book waits and is 409, so it is not saved over."""
    app = client.app
    assert isinstance(app, FastAPI)
    state = app.state.ehon
    assert isinstance(state, AppState)
    book = create_draft(client)
    save_plan(client, book["id"], synopsis=["a", "b", "c"])
    read_book = state.store.get
    answers: list[int] = []
    threads: list[threading.Thread] = []

    def get(book_id: str) -> Book | None:
        if not threads:
            # Another request comes while generate holds the book it read.
            def put() -> None:
                answers.append(save_plan(client, book_id, synopsis=["x", "y", "z"]).status_code)

            thread = threading.Thread(target=put)
            threads.append(thread)
            thread.start()
            thread.join(0.5)
        return read_book(book_id)

    release = block_jobs(client)
    try:
        monkeypatch.setattr(state.store, "get", get)
        job_id = client.post(f"/books/{book['id']}/generate").json()["job_id"]
        monkeypatch.setattr(state.store, "get", read_book)
        threads[0].join(TIMEOUT)
    finally:
        release.set()
    read_events(client, job_id)

    assert answers == [409]
    assert client.get(f"/books/{book['id']}").json()["synopsis"] == "1. a\n2. b\n3. c"


def test_generate_a_draft_with_an_empty_line_is_409(client: TestClient) -> None:
    book = create_draft(client)
    save_plan(client, book["id"], synopsis=["a", "", "c"])
    response = client.post(f"/books/{book['id']}/generate")
    assert response.status_code == 409
    assert response.json()["detail"] == "synopsis has an empty line"
    assert client.post(f"/books/{create_draft(client)['id']}/generate").status_code == 409


def test_generate_a_written_draft_keeps_the_synopsis(client: TestClient) -> None:
    book = create_draft(client, request_text="", age_range="3-5")
    lines = ["小丸が森に入る。", "花を見つけた。", "家に帰った。"]
    save_plan(client, book["id"], title="森の花", synopsis=lines)

    make_pages(client, book["id"])

    saved = client.get(f"/books/{book['id']}").json()
    assert saved["draft"] is False
    assert saved["title"] == "森の花"
    assert saved["synopsis"] == "1. 小丸が森に入る。\n2. 花を見つけた。\n3. 家に帰った。"
    # The name the model decided is used.
    assert saved["character_sheet"].startswith("コン: ")
    assert [p["status"] for p in saved["pages"]] == ["done"] * 3
    assert summary_of(client, book["id"])["status"] == "done"
    assert client.post(f"/books/{book['id']}/plan").status_code == 409


def test_plan_job_blocks_the_draft(client: TestClient) -> None:
    book = create_draft(client)
    release = block_jobs(client)
    url = f"/books/{book['id']}"
    try:
        job = client.post(f"{url}/plan").json()
        assert client.post(f"{url}/plan").status_code == 409
        assert save_plan(client, book["id"]).status_code == 409
        assert client.post(f"{url}/generate").status_code == 409
        assert client.patch(url, json={"title": "あ"}).status_code == 409
        assert client.delete(url).status_code == 409
    finally:
        release.set()
    assert read_events(client, job["job_id"])[-1]["stage"] == "done"
    assert client.delete(url).status_code == 204


def test_cancel_the_plan_of_a_draft_keeps_it(client: TestClient) -> None:
    book = create_draft(client)
    save_plan(client, book["id"], title="まえの だいめい", synopsis=["a", "b", "c"])
    release = block_jobs(client)
    try:
        job_id = client.post(f"/books/{book['id']}/plan").json()["job_id"]
        assert client.post(f"/jobs/{job_id}/cancel").status_code == 202
    finally:
        release.set()
    assert read_events(client, job_id)[-1]["stage"] == "canceled"
    saved = client.get(f"/books/{book['id']}").json()
    assert (saved["title"], saved["synopsis"]) == ("まえの だいめい", "1. a\n2. b\n3. c")
    assert saved["plan_job_id"] is None
    assert save_plan(client, book["id"]).status_code == 200


def test_cancel_a_queued_draft_and_resume_keeps_the_synopsis(client: TestClient) -> None:
    book = create_draft(client)
    save_plan(client, book["id"], synopsis=["a", "b", "c"])
    release = block_jobs(client)
    try:
        job_id = client.post(f"/books/{book['id']}/generate").json()["job_id"]
        client.post(f"/jobs/{job_id}/cancel")
    finally:
        release.set()
    read_events(client, job_id)
    assert summary_of(client, book["id"])["status"] == "canceled"

    response = client.post(f"/books/{book['id']}/resume")
    assert read_events(client, response.json()["job_id"])[-1]["stage"] == "done"
    assert client.get(f"/books/{book['id']}").json()["synopsis"] == "1. a\n2. b\n3. c"


# Synopsis of a book whose pages are made


def test_save_synopsis_line_changes_only_that_line(client: TestClient, data_dir: Path) -> None:
    book = create_book(client, page_count=3)
    make_pages(client, book["id"])
    before = book_files(data_dir, book["id"])
    saved_before = json.loads(before.pop("book.json"))
    lines = saved_before["synopsis"].split("\n")

    response = client.put(f"/books/{book['id']}/synopsis/2", json={"line": " 雨の日に川へ行く。 "})

    assert response.status_code == 200
    body = response.json()
    expected = "\n".join([lines[0], "2. 雨の日に川へ行く。", lines[2]])
    assert body["synopsis"] == expected
    after = book_files(data_dir, book["id"])
    saved_after = json.loads(after.pop("book.json"))
    assert saved_after == {**saved_before, "synopsis": expected}
    assert after == before


@pytest.mark.parametrize("age_range", ["0-2", "3-5"])
def test_save_synopsis_line_keeps_kanji_for_young_children(
    client: TestClient, age_range: str
) -> None:
    book = create_book(client, age_range=age_range, page_count=3)
    make_pages(client, book["id"])
    response = client.put(f"/books/{book['id']}/synopsis/1", json={"line": "子狐が森で遊ぶ。"})
    assert response.status_code == 200
    saved = client.get(f"/books/{book['id']}").json()
    assert saved["synopsis"].split("\n")[0] == "1. 子狐が森で遊ぶ。"


def test_save_synopsis_line_does_not_start_a_job(client: TestClient) -> None:
    book = create_book(client, page_count=3)
    make_pages(client, book["id"])
    pages_before = client.get(f"/books/{book['id']}").json()["pages"]

    assert client.put(f"/books/{book['id']}/synopsis/1", json={"line": "あ"}).status_code == 200

    app = client.app
    assert isinstance(app, FastAPI)
    assert not app.state.ehon.page_jobs
    assert client.get(f"/books/{book['id']}").json()["pages"] == pages_before


def test_save_synopsis_line_fills_a_short_synopsis(client: TestClient, data_dir: Path) -> None:
    book = create_book(client, page_count=3)
    make_pages(client, book["id"])
    store = BookStore(data_dir)
    saved = store.get(book["id"])
    assert saved is not None
    saved.synopsis = ""
    store.save_book(saved)

    response = client.put(f"/books/{book['id']}/synopsis/2", json={"line": "かわへ いく。"})

    assert response.status_code == 200
    assert response.json()["synopsis"] == "1. \n2. かわへ いく。\n3. "


@pytest.mark.parametrize(
    "body",
    [
        {"line": ""},
        {"line": " 　"},
        {"line": "あ" * 101},
        {"line": "あ\nい"},
        {"line": "あ\rい"},
        {},
    ],
)
def test_save_synopsis_line_with_a_wrong_line_is_422(
    client: TestClient, data_dir: Path, body: dict[str, str]
) -> None:
    book = create_book(client, page_count=3)
    make_pages(client, book["id"])
    path = data_dir / "books" / book["id"] / "book.json"
    before = path.read_bytes()
    assert client.put(f"/books/{book['id']}/synopsis/1", json=body).status_code == 422
    assert path.read_bytes() == before


def test_save_synopsis_line_keeps_a_line_of_100_characters(client: TestClient) -> None:
    book = create_book(client, page_count=3)
    make_pages(client, book["id"])
    response = client.put(f"/books/{book['id']}/synopsis/2", json={"line": "あ" * 100})
    assert response.status_code == 200
    assert response.json()["synopsis"].split("\n")[1] == "2. " + "あ" * 100


@pytest.mark.parametrize("index", [0, 4])
def test_save_synopsis_line_of_a_page_not_in_the_book_is_404(
    client: TestClient, index: int
) -> None:
    book = create_book(client, page_count=3)
    make_pages(client, book["id"])
    response = client.put(f"/books/{book['id']}/synopsis/{index}", json={"line": "あ"})
    assert response.status_code == 404
    assert response.json()["detail"] == "page not found"


def test_save_synopsis_line_of_an_unknown_book_is_404(client: TestClient) -> None:
    response = client.put("/books/0000abcd/synopsis/1", json={"line": "あ"})
    assert response.status_code == 404
    assert response.json()["detail"] == "book not found"


def test_save_synopsis_line_of_a_draft_is_409(client: TestClient) -> None:
    book = create_book(client, draft=True, page_count=3)
    response = client.put(f"/books/{book['id']}/synopsis/1", json={"line": "あ"})
    assert response.status_code == 409
    assert response.json()["detail"] == "book is a draft"


def test_save_synopsis_line_while_a_page_is_made_again_is_409(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = create_book(client, page_count=3)
    make_pages(client, book["id"])
    started = threading.Event()
    release = threading.Event()

    def slow_regenerate(*args: object, **kwargs: object) -> None:
        started.set()
        assert release.wait(TIMEOUT)

    monkeypatch.setattr("ehon.api.routes_books.regenerate_page", slow_regenerate)
    url = f"/books/{book['id']}"
    job = client.post(f"{url}/pages/2/regenerate", json={"target": "image"}).json()
    try:
        assert started.wait(TIMEOUT)
        response = client.put(f"{url}/synopsis/1", json={"line": "あ"})
        assert response.status_code == 409
        assert response.json()["detail"] == "book is being generated"
    finally:
        release.set()
    assert read_events(client, job["job_id"])[-1]["stage"] == "done"
    assert client.put(f"{url}/synopsis/1", json={"line": "あ"}).status_code == 200


def test_regenerate_image_prompt_keeps_the_text(client: TestClient) -> None:
    book = create_book(client, page_count=3)
    make_pages(client, book["id"])
    url = f"/books/{book['id']}"
    assert (
        client.patch(f"{url}/pages/1", json={"text": "コンは かわへ いきました。"}).status_code
        == 200
    )

    job = client.post(f"{url}/pages/1/regenerate", json={"target": "image_prompt"}).json()
    events = read_events(client, job["job_id"])

    assert events[-1]["stage"] == "done"
    assert {e["stage"] for e in events} - {"loading", "done"} == {"scene", "image", "textlayer"}
    page = client.get(url).json()["pages"][0]
    assert page["text"] == "コンは かわへ いきました。"
    assert page["image_prompt"] == FAKE_SCENE_PROMPT


def test_regenerate_all_after_the_synopsis_line_is_saved_uses_the_new_line(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = create_book(client, page_count=3)
    make_pages(client, book["id"])
    url = f"/books/{book['id']}"
    app = client.app
    assert isinstance(app, FastAPI)
    story = app.state.ehon.engines.story
    synopses: list[str] = []
    write_page = story.write_page

    def recording_write_page(book: Book, page_index: int, on_progress: object) -> object:
        synopses.append(book.synopsis)
        return write_page(book, page_index, on_progress)

    monkeypatch.setattr(story, "write_page", recording_write_page)
    assert (
        client.put(f"{url}/synopsis/2", json={"line": "コンが かわで さかなに あう。"}).status_code
        == 200
    )

    job = client.post(f"{url}/pages/2/regenerate", json={"target": "all"}).json()
    events = read_events(client, job["job_id"])

    assert events[-1]["stage"] == "done"
    assert {e["stage"] for e in events} - {"loading", "done"} == {
        "story",
        "reading",
        "image",
        "textlayer",
        "tts",
    }
    assert len(synopses) == 1
    assert synopses[0].split("\n")[1] == "2. コンが かわで さかなに あう。"
