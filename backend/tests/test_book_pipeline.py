import json
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ehon.api.app import create_app
from ehon.config import Settings
from ehon.models import prompts
from ehon.models.base import BookPlan, PageDraft, ProgressFn
from ehon.models.factory import Engines
from ehon.models.fakes import FakeImageEngine, FakeStoryEngine, FakeTTSEngine
from ehon.pipeline.book import MAX_PAGES, reference_seed
from ehon.pipeline.page import StageError, generate_page, page_seed, regenerate_page
from ehon.pipeline.progress import PLAN_SHARE, ProgressEvent, stage_shares
from ehon.schemas import AgeRange, ArtStyle, Book, Page
from ehon.storage.books import REFERENCE_IMAGE, BookStore


class RecordingStoryEngine(FakeStoryEngine):
    """Counts plan_book calls and keeps the book given to each write_page call."""

    def __init__(self) -> None:
        self.plans = 0
        self.books: list[Book] = []

    def plan_book(self, request_text: str, age_range: AgeRange) -> BookPlan:
        self.plans += 1
        return super().plan_book(request_text, age_range)

    def write_page(self, book: Book, page_index: int, on_progress: ProgressFn | None) -> PageDraft:
        self.books.append(book)
        draft = super().write_page(book, page_index, on_progress)
        return PageDraft(text=f"{page_index}ページめの おはなし。", image_prompt=draft.image_prompt)


@dataclass
class ImageCall:
    prompt: str
    reference: Path | None
    out: Path
    seed: int


@dataclass
class RecordingImageEngine(FakeImageEngine):
    """Keeps every call. Fails the first ``failures`` calls."""

    failures: int = 0
    calls: list[ImageCall] = field(default_factory=list)

    def generate(
        self,
        prompt: str,
        style: ArtStyle,
        reference: Path | None,
        out: Path,
        seed: int,
        on_step: ProgressFn | None,
    ) -> Path:
        self.calls.append(ImageCall(prompt, reference, out, seed))
        if len(self.calls) <= self.failures:
            raise RuntimeError("out of memory")
        return super().generate(prompt, style, reference, out, seed, on_step)


def make_engines(
    story: FakeStoryEngine | None = None, image: FakeImageEngine | None = None
) -> Engines:
    return Engines(
        story=story if story is not None else RecordingStoryEngine(),
        image=image if image is not None else RecordingImageEngine(),
        tts=FakeTTSEngine(),
    )


def make_pages(
    store: BookStore, engines: Engines, count: int, on_event: list[ProgressEvent] | None = None
) -> str:
    book = store.create("キツネの えほん")
    for index in range(1, count + 1):
        generate_page(
            book.id,
            index,
            store=store,
            engines=engines,
            on_event=on_event.append if on_event is not None else None,
        )
    return book.id


def test_three_pages_plan_once_and_draw_every_page_with_the_reference(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    story, image = RecordingStoryEngine(), RecordingImageEngine()

    book_id = make_pages(store, make_engines(story, image), 3)

    assert story.plans == 1
    reference = store.book_dir(book_id) / REFERENCE_IMAGE
    assert reference.is_file()
    first, *pages = image.calls
    assert first.out == reference
    assert first.reference is None
    assert first.prompt == FakeStoryEngine().plan_book("", "3-5").reference_prompt
    assert [call.out.name for call in pages] == ["page_001.png", "page_002.png", "page_003.png"]
    assert [call.reference for call in pages] == [reference] * 3


def test_reference_and_page_seeds_all_differ(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    image = RecordingImageEngine()

    book_id = make_pages(store, make_engines(image=image), 3)

    seeds = [call.seed for call in image.calls]
    assert len(seeds) == 4
    assert len(set(seeds)) == 4
    assert seeds == [
        reference_seed(book_id),
        page_seed(book_id, 1),
        page_seed(book_id, 2),
        page_seed(book_id, 3),
    ]
    assert reference_seed(book_id) == int(book_id, 16)


def test_plan_is_saved_in_book_json(tmp_path: Path) -> None:
    store = BookStore(tmp_path)

    book_id = make_pages(store, make_engines(), 1)

    saved = store.get(book_id)
    assert saved is not None
    plan = FakeStoryEngine().plan_book("", "3-5")
    assert (saved.title, saved.character_sheet, saved.synopsis) == (
        plan.title,
        plan.character_sheet,
        plan.synopsis,
    )
    assert saved.reference_image == REFERENCE_IMAGE


class KanjiPlanStoryEngine(RecordingStoryEngine):
    """Plans a book with kanji in its title, character name and synopsis."""

    def plan_book(self, request_text: str, age_range: AgeRange) -> BookPlan:
        plan = super().plan_book(request_text, age_range)
        return plan.model_copy(
            update={
                "title": "森の 花",
                "character_sheet": "小丸: a small orange fox, with a big green scarf",
                "synopsis": "1. 小丸が森に入る。\n2. 花を見つけた。",
            }
        )


def test_plan_for_3_to_5_is_saved_in_kana(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    story = KanjiPlanStoryEngine()
    book = store.create("キツネの えほん", age_range="3-5")

    generate_page(book.id, 1, store=store, engines=make_engines(story))

    saved = store.get(book.id)
    assert saved is not None
    assert saved.title == "もりの はな"
    assert saved.character_sheet == "こまる: a small orange fox, with a big green scarf"
    assert saved.synopsis == "1. こまるが もりに はいる。\n2. はなを みつけた。"
    # The page is written from the plan in kana.
    assert story.books[0].synopsis == saved.synopsis


def test_plan_for_6_and_up_keeps_its_kanji(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book = store.create("キツネの えほん", age_range="6-8")

    generate_page(book.id, 1, store=store, engines=make_engines(KanjiPlanStoryEngine()))

    saved = store.get(book.id)
    assert saved is not None
    assert saved.title == "森の 花"
    assert saved.synopsis == "1. 小丸が森に入る。\n2. 花を見つけた。"


def test_later_pages_get_the_synopsis_and_every_earlier_text(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    story = RecordingStoryEngine()

    make_pages(store, make_engines(story), 3)

    synopsis = FakeStoryEngine().plan_book("", "3-5").synopsis
    assert [book.synopsis for book in story.books] == [synopsis] * 3
    assert [[(p.index, p.text) for p in book.pages] for book in story.books] == [
        [],
        [(1, "いちページめの おはなし。")],
        [(1, "いちページめの おはなし。"), (2, "にページめの おはなし。")],
    ]


def test_later_pages_are_not_given_to_a_page(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    story = RecordingStoryEngine()
    engines = make_engines(story)
    book_id = make_pages(store, engines, 2)
    # Page 3 is queued while page 1 is made again.
    store.save_page(book_id, Page(index=3))
    story.books.clear()

    regenerate_page(book_id, 1, "all", store=store, engines=engines)

    assert [book.pages for book in story.books] == [[]]


def test_page_prompt_has_the_earlier_texts() -> None:
    book = Book(
        id="0000000a",
        request_text="キツネの えほん",
        synopsis="1. コンが どんぐりを みつける。",
        pages=[
            Page(index=1, text="コンは もりに いきました。"),
            Page(index=2, text=""),
            Page(index=3, text="コンは どんぐりを みつけました。"),
            Page(index=4, text="まだ かいて いない ページ。"),
        ],
    )

    prompt = prompts.page_user_prompt(book, 4)

    assert "1. コンが どんぐりを みつける。" in prompt
    assert "これまでのページの本文:\n1ページ目: コンは もりに いきました。\n" in prompt
    assert "3ページ目: コンは どんぐりを みつけました。\n書くページ: 4ページ目" in prompt
    assert "2ページ目:" not in prompt
    assert "まだ かいて いない" not in prompt


def test_first_page_prompt_says_there_is_no_earlier_text() -> None:
    book = Book(id="0000000a", request_text="キツネの えほん")

    assert "これまでのページの本文:\nなし\n" in prompts.page_user_prompt(book, 1)


def test_plan_takes_15_of_the_first_page(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    events: list[ProgressEvent] = []

    make_pages(store, make_engines(), 1, events)

    plan = [e for e in events if e.stage == "plan"]
    assert plan[0].label == "主人公を考えています"
    assert plan[0].overall_percent == 0
    assert plan[-1].stage_percent == 100
    assert plan[-1].overall_percent == PLAN_SHARE
    stages = [e.stage for e in events if e.stage not in ("loading", "done")]
    assert list(dict.fromkeys(stages)) == ["plan", "story", "reading", "image", "textlayer", "tts"]
    overall = [e.overall_percent for e in events]
    assert overall == sorted(overall)
    assert events[-1].stage == "done"
    assert events[-1].overall_percent == 100


def test_plan_is_not_shown_as_loading(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    events: list[ProgressEvent] = []

    make_pages(store, make_engines(), 1, events)

    first_story = next(i for i, e in enumerate(events) if e.stage == "story")
    assert [e for e in events[:first_story] if e.stage == "loading"] == []
    assert {e.label for e in events[:first_story]} == {"主人公を考えています"}


def test_later_pages_have_no_plan_stage(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    engines = make_engines()
    book_id = make_pages(store, engines, 1)
    events: list[ProgressEvent] = []

    generate_page(book_id, 2, store=store, engines=engines, on_event=events.append)

    assert "plan" not in {e.stage for e in events}
    story_done = [e for e in events if e.stage == "story" and e.stage_percent == 100]
    assert story_done[-1].overall_percent == 10


def test_stage_shares_with_plan_keep_the_ratio_of_the_rest() -> None:
    every = stage_shares(["plan", "story", "reading", "image", "textlayer", "tts"])
    assert every["plan"] == 15
    assert sum(every.values()) == 100
    assert every["image"] == Fraction(85 * 55, 100)
    assert every["image"] / every["story"] == Fraction(55, 10)

    without_tts = stage_shares(["plan", "story", "reading", "image", "textlayer"])
    assert without_tts["plan"] == 15
    assert sum(without_tts.values()) == 100
    assert without_tts["image"] / without_tts["textlayer"] == Fraction(55, 5)


def test_making_a_page_again_does_not_plan_again(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    story, image = RecordingStoryEngine(), RecordingImageEngine()
    engines = make_engines(story, image)
    book_id = make_pages(store, engines, 1)

    regenerate_page(book_id, 1, "all", store=store, engines=engines)
    regenerate_page(book_id, 1, "image", store=store, engines=engines)

    assert story.plans == 1
    reference = store.book_dir(book_id) / REFERENCE_IMAGE
    # The first page, then the page made again with "all" and with "image".
    assert [call.reference for call in image.calls[1:]] == [reference] * 3


def test_failed_plan_fails_the_page_and_is_made_again_with_it(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    story = RecordingStoryEngine()
    # The reference picture fails twice: the stage and its retry.
    image = RecordingImageEngine(failures=2)
    engines = make_engines(story, image)
    book = store.create("キツネの えほん")
    events: list[ProgressEvent] = []

    with pytest.raises(StageError) as raised:
        generate_page(book.id, 1, store=store, engines=engines, on_event=events.append)

    assert raised.value.stage == "plan"
    saved = store.get(book.id)
    assert saved is not None
    assert saved.reference_image is None
    assert saved.pages[0].failed_stage == "plan"
    assert events[-1].stage == "failed"

    page = regenerate_page(book.id, 1, "all", store=store, engines=engines)

    assert page.status == "done"
    assert story.plans == 3
    assert image.calls[-1].reference == store.book_dir(book.id) / REFERENCE_IMAGE


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def client(data_dir: Path) -> TestClient:
    return TestClient(create_app(Settings(data_dir=data_dir, fake_models=True)))


def test_thirteenth_page_is_409(client: TestClient, data_dir: Path) -> None:
    book_id = client.post("/books", json={"request_text": "キツネの えほん"}).json()["id"]
    store = BookStore(data_dir)
    for index in range(1, MAX_PAGES):
        store.save_page(book_id, Page(index=index, status="done"))

    twelfth = client.post(f"/books/{book_id}/pages")
    assert twelfth.status_code == 202
    assert twelfth.json()["page_index"] == MAX_PAGES

    thirteenth = client.post(f"/books/{book_id}/pages")
    assert thirteenth.status_code == 409
    book = client.get(f"/books/{book_id}").json()
    assert len(book["pages"]) == MAX_PAGES
    assert read_events(client, twelfth.json()["job_id"])[-1]["stage"] == "done"


def read_events(client: TestClient, job_id: str) -> list[dict[str, object]]:
    with client.stream("GET", f"/jobs/{job_id}/events") as response:
        lines = [line for line in response.iter_lines() if line]
    return [json.loads(line.removeprefix("data: ")) for line in lines]


def test_book_has_a_title_after_its_first_page(client: TestClient) -> None:
    book = client.post("/books", json={"request_text": "キツネの えほん"}).json()
    assert book["title"] == ""
    job = client.post(f"/books/{book['id']}/pages").json()
    assert read_events(client, job["job_id"])[-1]["stage"] == "done"

    saved = client.get(f"/books/{book['id']}").json()
    assert saved["title"] == FakeStoryEngine().plan_book("", "3-5").title
    assert saved["reference_image"] == REFERENCE_IMAGE
