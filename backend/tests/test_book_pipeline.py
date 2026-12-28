import json
import threading
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ehon.api.app import create_app
from ehon.config import Settings
from ehon.models import prompts
from ehon.models.base import BookPlan, PageDraft, ProgressFn
from ehon.models.factory import Engines
from ehon.models.fakes import FAKE_SCENE_PROMPT, FakeImageEngine, FakeStoryEngine, FakeTTSEngine
from ehon.pipeline.book import (
    PLAN_UNITS,
    REFERENCE_UNITS,
    generate_book,
    join_synopsis,
    make_plan,
    plan_draft,
    plan_needed,
    reference_seed,
    resume_book,
    resume_stages,
    split_character,
    synopsis_lines,
    with_character_name,
)
from ehon.pipeline.page import (
    Canceled,
    StageError,
    generate_page,
    page_seed,
    regenerate_page,
)
from ehon.pipeline.progress import PLAN_SHARE, ProgressEvent, stage_shares
from ehon.schemas import AgeRange, ArtStyle, Aspect, Book, Page
from ehon.storage.books import REFERENCE_IMAGE, BookStore


class RecordingStoryEngine(FakeStoryEngine):
    """Counts plan_book calls and keeps the book given to each write_page call."""

    def __init__(self) -> None:
        self.plans = 0
        self.books: list[Book] = []

    def plan_book(
        self,
        request_text: str,
        age_range: AgeRange,
        page_count: int,
        on_progress: ProgressFn | None = None,
    ) -> BookPlan:
        self.plans += 1
        return super().plan_book(request_text, age_range, page_count, on_progress)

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
        aspect: Aspect,
    ) -> Path:
        self.calls.append(ImageCall(prompt, reference, out, seed))
        if len(self.calls) <= self.failures:
            raise RuntimeError("out of memory")
        return super().generate(prompt, style, reference, out, seed, on_step, aspect)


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
    assert first.prompt == FakeStoryEngine().plan_book("", "3-5", 5).reference_prompt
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
    plan = FakeStoryEngine().plan_book("", "3-5", 5)
    assert (saved.title, saved.character_sheet, saved.synopsis) == (
        plan.title,
        plan.character_sheet,
        plan.synopsis,
    )
    assert saved.reference_image == REFERENCE_IMAGE


class KanjiPlanStoryEngine(RecordingStoryEngine):
    """Plans a book with kanji in its title, character name and synopsis."""

    def plan_book(
        self,
        request_text: str,
        age_range: AgeRange,
        page_count: int,
        on_progress: ProgressFn | None = None,
    ) -> BookPlan:
        plan = super().plan_book(request_text, age_range, page_count, on_progress)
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

    synopsis = FakeStoryEngine().plan_book("", "3-5", 5).synopsis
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
    # The plan saved by the first try is kept: the retry and "all" only draw the reference.
    assert story.plans == 1
    assert image.calls[-1].reference == store.book_dir(book.id) / REFERENCE_IMAGE


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def client(data_dir: Path) -> TestClient:
    return TestClient(create_app(Settings(data_dir=data_dir, fake_models=True)))


def read_events(client: TestClient, job_id: str) -> list[dict[str, object]]:
    with client.stream("GET", f"/jobs/{job_id}/events") as response:
        lines = [line for line in response.iter_lines() if line]
    return [json.loads(line.removeprefix("data: ")) for line in lines]


def test_book_has_a_title_after_its_pages_are_made(client: TestClient) -> None:
    book = client.post("/books", json={"request_text": "キツネの えほん"}).json()
    assert book["title"] == ""
    job = client.post(f"/books/{book['id']}/generate").json()
    assert read_events(client, job["job_id"])[-1]["stage"] == "done"

    saved = client.get(f"/books/{book['id']}").json()
    assert saved["title"] == FakeStoryEngine().plan_book("", "3-5", 5).title
    assert saved["reference_image"] == REFERENCE_IMAGE


# Making every page of a book together (generate_book)


@dataclass
class CallLog:
    """The engine calls of every engine, in the order they were made."""

    calls: list[str] = field(default_factory=list)


class LoggedStoryEngine(RecordingStoryEngine):
    def __init__(self, log: CallLog, plan_failures: int = 0) -> None:
        super().__init__()
        self.log = log
        self.plan_failures = plan_failures

    def plan_book(
        self,
        request_text: str,
        age_range: AgeRange,
        page_count: int,
        on_progress: ProgressFn | None = None,
    ) -> BookPlan:
        self.log.calls.append("plan")
        if self.plans < self.plan_failures:
            self.plans += 1
            raise RuntimeError("no usable plan")
        return super().plan_book(request_text, age_range, page_count, on_progress)

    def write_page(self, book: Book, page_index: int, on_progress: ProgressFn | None) -> PageDraft:
        self.log.calls.append(f"story {page_index}")
        return super().write_page(book, page_index, on_progress)


@dataclass
class LoggedImageEngine(RecordingImageEngine):
    """Fails every call that writes a file named in ``failing``."""

    log: CallLog = field(default_factory=CallLog)
    failing: frozenset[str] = frozenset()

    def generate(
        self,
        prompt: str,
        style: ArtStyle,
        reference: Path | None,
        out: Path,
        seed: int,
        on_step: ProgressFn | None,
        aspect: Aspect,
    ) -> Path:
        self.log.calls.append(f"image {out.name}")
        if out.name in self.failing:
            raise RuntimeError("out of memory")
        return super().generate(prompt, style, reference, out, seed, on_step, aspect)


class LoggedTTSEngine(FakeTTSEngine):
    def __init__(self, log: CallLog) -> None:
        self.log = log

    def synthesize(self, reading: str, out: Path, on_progress: ProgressFn | None) -> Path:
        self.log.calls.append(f"tts {out.name}")
        return super().synthesize(reading, out, on_progress)


def logged_engines(
    log: CallLog, failing: frozenset[str] = frozenset(), plan_failures: int = 0
) -> Engines:
    return Engines(
        story=LoggedStoryEngine(log, plan_failures),
        image=LoggedImageEngine(log=log, failing=failing),
        tts=LoggedTTSEngine(log),
    )


def new_book(store: BookStore, page_count: int, narration: bool = True) -> str:
    book = store.create("キツネの えほん", narration=narration)
    book.page_count = page_count
    store.save_book(book)
    return book.id


@pytest.mark.parametrize("page_count", [3, 5, 12])
def test_generate_book_makes_every_page(tmp_path: Path, page_count: int) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, page_count)

    generate_book(book_id, store=store, engines=make_engines())

    saved = store.get(book_id)
    assert saved is not None
    assert [p.index for p in saved.pages] == list(range(1, page_count + 1))
    assert {p.status for p in saved.pages} == {"done"}
    assert all(p.image_with_text and p.audio for p in saved.pages)
    assert len(saved.synopsis.splitlines()) == page_count
    assert saved.reference_image == REFERENCE_IMAGE


def test_generate_book_runs_each_model_over_every_page(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, 3)
    log = CallLog()

    generate_book(book_id, store=store, engines=logged_engines(log))

    assert log.calls == [
        "plan",
        "story 1",
        "story 2",
        "story 3",
        "image reference.png",
        "image page_001.png",
        "image page_002.png",
        "image page_003.png",
        "tts page_001.wav",
        "tts page_002.wav",
        "tts page_003.wav",
    ]


def test_generate_book_gives_each_page_the_earlier_texts(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, 3)
    story = RecordingStoryEngine()

    generate_book(book_id, store=store, engines=make_engines(story))

    assert [[(p.index, p.text) for p in book.pages] for book in story.books] == [
        [],
        [(1, "いちページめの おはなし。")],
        [(1, "いちページめの おはなし。"), (2, "にページめの おはなし。")],
    ]
    assert story.books[0].page_count == 3


def test_generate_book_without_narration_reads_nothing_aloud(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, 3, narration=False)
    log = CallLog()

    generate_book(book_id, store=store, engines=logged_engines(log))

    saved = store.get(book_id)
    assert saved is not None
    assert [(p.status, p.audio) for p in saved.pages] == [("done", None)] * 3
    assert not any(call.startswith("tts") for call in log.calls)


def test_a_page_whose_picture_fails_twice_fails_alone(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, 3)
    log = CallLog()
    events: list[ProgressEvent] = []

    generate_book(
        book_id,
        store=store,
        engines=logged_engines(log, failing=frozenset({"page_002.png"})),
        on_event=events.append,
    )

    saved = store.get(book_id)
    assert saved is not None
    assert [(p.status, p.failed_stage) for p in saved.pages] == [
        ("done", None),
        ("failed", "image"),
        ("done", None),
    ]
    assert log.calls.count("image page_002.png") == 2
    assert "tts page_002.wav" not in log.calls
    assert saved.pages[1].image_with_text is None
    assert "tts page_003.wav" in log.calls
    assert events[-1].stage == "done"
    assert events[-1].message == "2ページ目をうまく作れませんでした"
    assert "failed" not in {e.stage for e in events}


def test_a_failed_plan_fails_every_page(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, 3)
    log = CallLog()
    events: list[ProgressEvent] = []

    with pytest.raises(StageError) as raised:
        generate_book(
            book_id,
            store=store,
            engines=logged_engines(log, plan_failures=2),
            on_event=events.append,
        )

    assert raised.value.stage == "plan"
    assert log.calls == ["plan", "plan"]
    saved = store.get(book_id)
    assert saved is not None
    assert [(p.status, p.failed_stage) for p in saved.pages] == [("failed", "plan")] * 3
    assert events[-1].stage == "failed"
    assert events[-1].message.startswith("plan: ")


def test_a_plan_that_fails_once_is_tried_again(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, 3)

    generate_book(book_id, store=store, engines=logged_engines(CallLog(), plan_failures=1))

    saved = store.get(book_id)
    assert saved is not None
    assert {p.status for p in saved.pages} == {"done"}


def test_a_failed_reference_fails_every_picture(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, 3)
    log = CallLog()
    events: list[ProgressEvent] = []

    with pytest.raises(StageError) as raised:
        generate_book(
            book_id,
            store=store,
            engines=logged_engines(log, failing=frozenset({REFERENCE_IMAGE})),
            on_event=events.append,
        )

    assert raised.value.stage == "image"
    assert log.calls.count("image reference.png") == 2
    assert not any(call.startswith(("image page", "tts")) for call in log.calls)
    saved = store.get(book_id)
    assert saved is not None
    assert [(p.status, p.failed_stage) for p in saved.pages] == [("failed", "image")] * 3
    assert all(p.text for p in saved.pages)
    assert events[-1].stage == "failed"


def test_a_page_of_the_book_can_be_made_again(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, 3)
    image = LoggedImageEngine(failing=frozenset({"page_002.png"}))
    engines = Engines(story=RecordingStoryEngine(), image=image, tts=FakeTTSEngine())
    generate_book(book_id, store=store, engines=engines)

    image.failing = frozenset()
    page = regenerate_page(book_id, 2, "image", store=store, engines=engines)

    assert (page.status, page.failed_stage) == ("done", None)
    assert page.image_with_text == "page_002_text.png"


def test_generate_book_saves_pending_pages_first(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, 3)
    seen: list[list[str]] = []

    class PeekingStoryEngine(RecordingStoryEngine):
        def plan_book(
            self,
            request_text: str,
            age_range: AgeRange,
            page_count: int,
            on_progress: ProgressFn | None = None,
        ) -> BookPlan:
            saved = store.get(book_id)
            assert saved is not None
            seen.append([p.status for p in saved.pages])
            return super().plan_book(request_text, age_range, page_count, on_progress)

    generate_book(book_id, store=store, engines=make_engines(PeekingStoryEngine()))

    assert seen == [["pending"] * 3]


def test_generate_book_refuses_a_book_with_pages(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, 3)
    store.save_page(book_id, Page(index=1, status="done"))

    with pytest.raises(ValueError, match="already has pages"):
        generate_book(book_id, store=store, engines=make_engines())


def test_book_progress_shows_the_stage_and_the_page(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, 3)
    events: list[ProgressEvent] = []

    generate_book(book_id, store=store, engines=make_engines(), on_event=events.append)

    overall = [e.overall_percent for e in events]
    assert overall == sorted(overall)
    assert events[-1].stage == "done"
    assert events[-1].overall_percent == 100
    assert {e.pages for e in events} == {3}
    labels = [e.label for e in events]
    assert "主人公を考えています" in labels
    assert "おはなしを考えています（1/3ページ）" in labels
    assert "主人公の絵を描いています" in labels
    assert "絵を描いています（3/3ページ）" in labels
    assert "読み上げを録音しています（2/3ページ）" in labels
    story = [e for e in events if e.stage == "story"]
    assert [e.page for e in story if e.stage_percent == 100] == [1, 2, 3]
    assert [e.label for e in events if e.stage == "loading"] == [
        "おはなしのモデルを準備しています",
        "絵のモデルを準備しています",
        "声のモデルを準備しています",
    ]
    # Plan takes PLAN_SHARE; story then grows by a third of its share per page.
    shares = stage_shares(["plan", "story", "reading", "image", "textlayer", "tts"])
    first_story = next(e for e in story if e.page == 1 and e.stage_percent == 100)
    assert first_story.overall_percent == int(PLAN_SHARE + shares["story"] / 3)


def test_a_page_of_a_book_without_a_reference_keeps_its_plan(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, 3)
    with pytest.raises(StageError):
        generate_book(
            book_id,
            store=store,
            engines=logged_engines(CallLog(), failing=frozenset({REFERENCE_IMAGE})),
        )
    before = store.get(book_id)
    assert before is not None
    assert before.reference_image is None
    log = CallLog()
    image = LoggedImageEngine(log=log)
    events: list[ProgressEvent] = []

    page = regenerate_page(
        book_id,
        1,
        "image",
        store=store,
        engines=logged_engines_with(log, image),
        on_event=events.append,
    )

    assert log.calls == ["image reference.png", "image page_001.png"]
    assert image.calls[0].prompt == prompts.reference_prompt(before.character_sheet)
    assert page.status == "done"
    saved = store.get(book_id)
    assert saved is not None
    assert saved.reference_image == REFERENCE_IMAGE
    assert (saved.title, saved.character_sheet, saved.synopsis) == (
        before.title,
        before.character_sheet,
        before.synopsis,
    )
    assert saved.pages[0].text == before.pages[0].text
    assert image.calls[1].reference == store.book_dir(book_id) / REFERENCE_IMAGE
    plan = [e for e in events if e.stage == "plan"]
    assert plan[-1].stage_percent == 100
    assert events[-1].stage == "done"


def logged_engines_with(log: CallLog, image: LoggedImageEngine) -> Engines:
    return Engines(story=LoggedStoryEngine(log), image=image, tts=LoggedTTSEngine(log))


# Stopping and going on from where the pages stopped


class StopAt(list[str]):
    """A call log that sets ``stop`` when the call ``label`` is made.

    The engine goes on with the call, so the next progress report sees ``stop``.
    """

    def __init__(self, label: str, stop: threading.Event) -> None:
        super().__init__()
        self.label = label
        self.stop = stop

    def append(self, call: str) -> None:
        super().append(call)
        if call == self.label:
            self.stop.set()


def stopping_engines(label: str) -> tuple[Engines, CallLog, threading.Event]:
    stop = threading.Event()
    log = CallLog(calls=StopAt(label, stop))
    return logged_engines(log), log, stop


def statuses(store: BookStore, book_id: str) -> list[tuple[str, str | None]]:
    saved = store.get(book_id)
    assert saved is not None
    return [(p.status, p.failed_stage) for p in saved.pages]


def test_a_book_stopped_in_a_picture_keeps_the_stage_of_each_page(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, 3)
    engines, log, stop = stopping_engines("image page_002.png")
    events: list[ProgressEvent] = []

    with pytest.raises(Canceled):
        generate_book(book_id, store=store, engines=engines, on_event=events.append, stop=stop)

    assert statuses(store, book_id) == [
        ("canceled", "textlayer"),
        ("canceled", "image"),
        ("canceled", "image"),
    ]
    assert (events[-1].stage, events[-1].label, events[-1].message) == (
        "canceled",
        "やめました",
        "image: ",
    )
    assert "image page_003.png" not in log.calls


def test_resume_book_makes_each_page_from_where_it_stopped(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, 3)
    engines, _, stop = stopping_engines("image page_002.png")
    with pytest.raises(Canceled):
        generate_book(book_id, store=store, engines=engines, stop=stop)
    log = CallLog()
    events: list[ProgressEvent] = []

    resume_book(book_id, store=store, engines=logged_engines(log), on_event=events.append)

    assert log.calls == [
        "image page_002.png",
        "image page_003.png",
        "tts page_001.wav",
        "tts page_002.wav",
        "tts page_003.wav",
    ]
    assert statuses(store, book_id) == [("done", None)] * 3
    saved = store.get(book_id)
    assert saved is not None
    assert all(p.image_with_text and p.audio for p in saved.pages)
    assert events[-1].stage == "done"
    percents = [e.overall_percent for e in events]
    assert percents == sorted(percents)


def test_a_book_stopped_in_the_last_stage_keeps_its_finished_pages(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, 3)
    engines, _, stop = stopping_engines("tts page_002.wav")

    with pytest.raises(Canceled):
        generate_book(book_id, store=store, engines=engines, stop=stop)

    assert statuses(store, book_id) == [("done", None), ("canceled", "tts"), ("canceled", "tts")]
    log = CallLog()
    resume_book(book_id, store=store, engines=logged_engines(log))
    assert log.calls == ["tts page_002.wav", "tts page_003.wav"]
    assert statuses(store, book_id) == [("done", None)] * 3


def test_a_book_stopped_in_its_story_is_not_planned_again(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, 3)
    engines, _, stop = stopping_engines("story 1")

    with pytest.raises(Canceled):
        generate_book(book_id, store=store, engines=engines, stop=stop)

    assert statuses(store, book_id) == [("canceled", "story")] * 3
    log = CallLog()
    resume_book(book_id, store=store, engines=logged_engines(log))
    assert log.calls[:2] == ["story 1", "story 2"]
    assert "plan" not in log.calls
    assert "image reference.png" in log.calls
    assert statuses(store, book_id) == [("done", None)] * 3


def test_a_book_stopped_before_its_plan_is_planned_when_it_goes_on(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, 3)
    for index in range(1, 4):
        store.save_page(book_id, Page(index=index, status="canceled", failed_stage="plan"))
    log = CallLog()

    resume_book(book_id, store=store, engines=logged_engines(log))

    assert log.calls[:3] == ["plan", "story 1", "story 2"]
    assert statuses(store, book_id) == [("done", None)] * 3
    saved = store.get(book_id)
    assert saved is not None
    assert saved.title and saved.reference_image == REFERENCE_IMAGE


def test_resume_book_leaves_the_other_pages(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, 3)
    engines, _, stop = stopping_engines("tts page_002.wav")
    with pytest.raises(Canceled):
        generate_book(book_id, store=store, engines=engines, stop=stop)
    saved = store.get(book_id)
    assert saved is not None
    third = saved.pages[2].model_copy(update={"status": "failed", "failed_stage": "tts"})
    store.save_page(book_id, third)
    log = CallLog()

    resume_book(book_id, store=store, engines=logged_engines(log))

    assert log.calls == ["tts page_002.wav"]
    assert statuses(store, book_id) == [("done", None), ("done", None), ("failed", "tts")]


def test_resume_book_without_a_canceled_page(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, 3)
    generate_book(book_id, store=store, engines=make_engines())

    with pytest.raises(ValueError, match="no canceled page"):
        resume_book(book_id, store=store, engines=make_engines())


def test_a_page_made_again_and_stopped_is_canceled(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, 3)
    generate_book(book_id, store=store, engines=make_engines())
    engines, _, stop = stopping_engines("image page_002.png")
    events: list[ProgressEvent] = []

    with pytest.raises(Canceled):
        regenerate_page(
            book_id, 2, "image", store=store, engines=engines, on_event=events.append, stop=stop
        )

    assert statuses(store, book_id)[1] == ("canceled", "image")
    assert events[-1].stage == "canceled"
    log = CallLog()
    resume_book(book_id, store=store, engines=logged_engines(log))
    assert log.calls == ["image page_002.png", "tts page_002.wav"]
    assert statuses(store, book_id) == [("done", None)] * 3


def test_a_stage_that_fails_because_it_was_stopped_is_not_tried_again(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, 3)
    generate_book(book_id, store=store, engines=make_engines())
    stop = threading.Event()
    log = CallLog()

    class WrappingImageEngine(LoggedImageEngine):
        def generate(self, *args: Any, **kwargs: Any) -> Path:
            self.log.calls.append("image")
            stop.set()
            # Like a library that turns the error of its callback into its own.
            raise RuntimeError("callback failed")

    engines = logged_engines_with(log, WrappingImageEngine(log=log))
    with pytest.raises(Canceled):
        regenerate_page(book_id, 1, "image", store=store, engines=engines, stop=stop)
    assert log.calls == ["image"]
    assert statuses(store, book_id)[0] == ("canceled", "image")


@pytest.mark.parametrize(
    ("narration", "stopped", "text", "image_prompt", "stages"),
    [
        (True, "plan", "", "", ("story", "reading", "image", "textlayer", "tts")),
        (True, "image", "", "", ("image", "textlayer", "tts")),
        (False, "image", "", "", ("image", "textlayer")),
        (False, "tts", "", "", ("tts",)),
        # A picture made again and stopped in the plan keeps its text.
        (True, "plan", "きつねが いました。", "a fox", ("image", "textlayer", "tts")),
        (
            True,
            "plan",
            "きつねが いました。",
            " ",
            ("story", "reading", "image", "textlayer", "tts"),
        ),
        (True, "plan", "", "a fox", ("story", "reading", "image", "textlayer", "tts")),
        # A picture made again to fit the text writes its image prompt first.
        (True, "scene", "きつねが いました。", "a fox", ("scene", "image", "textlayer", "tts")),
        (False, "scene", "きつねが いました。", "a fox", ("scene", "image", "textlayer")),
    ],
)
def test_resume_stages(
    narration: bool, stopped: str, text: str, image_prompt: str, stages: tuple[str, ...]
) -> None:
    page = Page(
        index=1,
        narration=narration,
        status="canceled",
        failed_stage=stopped,
        text=text,
        image_prompt=image_prompt,
    )
    assert resume_stages(page) == stages


def test_a_picture_stopped_in_the_plan_goes_on_without_writing_the_text_again(
    tmp_path: Path,
) -> None:
    store = BookStore(tmp_path)
    book = store.create("キツネの えほん")
    store.save_page(book.id, Page(index=1, text="いぬが いました。", image_prompt="a dog"))
    stop = threading.Event()
    with pytest.raises(Canceled):
        regenerate_page(
            book.id,
            1,
            "image",
            store=store,
            engines=make_engines(StoppingPlanEngine(stop)),
            stop=stop,
        )
    log = CallLog()

    resume_book(book.id, store=store, engines=logged_engines(log))

    assert log.calls == ["plan", "image reference.png", "image page_001.png", "tts page_001.wav"]
    saved = store.get(book.id)
    assert saved is not None
    assert (saved.pages[0].status, saved.pages[0].text) == ("done", "いぬが いました。")


def test_a_picture_fitted_to_the_text_stopped_in_the_plan_writes_its_image_prompt(
    tmp_path: Path,
) -> None:
    store = BookStore(tmp_path)
    book = store.create("キツネの えほん")
    store.save_page(book.id, Page(index=1, text="いぬが いました。", image_prompt="a dog"))
    stop = threading.Event()
    with pytest.raises(Canceled):
        regenerate_page(
            book.id,
            1,
            "image_prompt",
            store=store,
            engines=make_engines(StoppingPlanEngine(stop)),
            stop=stop,
        )
    stopped = store.get(book.id)
    assert stopped is not None
    assert (stopped.pages[0].status, stopped.pages[0].failed_stage) == ("canceled", "scene")
    assert stopped.pages[0].image_prompt == "a dog"
    log = CallLog()

    resume_book(book.id, store=store, engines=logged_engines(log))

    assert log.calls == ["plan", "image reference.png", "image page_001.png", "tts page_001.wav"]
    saved = store.get(book.id)
    assert saved is not None
    page = saved.pages[0]
    assert (page.status, page.text) == ("done", "いぬが いました。")
    # Written by the "scene" stage, not the image prompt from before.
    assert page.image_prompt == FAKE_SCENE_PROMPT


def test_a_picture_fitted_to_the_text_stopped_in_the_plan_twice_still_writes_its_image_prompt(
    tmp_path: Path,
) -> None:
    store = BookStore(tmp_path)
    book = store.create("キツネの えほん")
    store.save_page(book.id, Page(index=1, text="いぬが いました。", image_prompt="a dog"))
    stop = threading.Event()
    with pytest.raises(Canceled):
        regenerate_page(
            book.id,
            1,
            "image_prompt",
            store=store,
            engines=make_engines(StoppingPlanEngine(stop)),
            stop=stop,
        )
    # Stopped in the plan again, while it goes on.
    stop_again = threading.Event()
    with pytest.raises(Canceled):
        resume_book(
            book.id,
            store=store,
            engines=make_engines(StoppingPlanEngine(stop_again)),
            stop=stop_again,
        )
    stopped = store.get(book.id)
    assert stopped is not None
    assert (stopped.pages[0].status, stopped.pages[0].failed_stage) == ("canceled", "scene")

    resume_book(book.id, store=store, engines=make_engines(RecordingStoryEngine()))

    saved = store.get(book.id)
    assert saved is not None
    page = saved.pages[0]
    assert (page.status, page.text) == ("done", "いぬが いました。")
    assert page.image_prompt == FAKE_SCENE_PROMPT


def test_a_page_stopped_in_the_plan_while_it_goes_on_keeps_the_plan(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book = store.create("キツネの えほん")
    store.save_page(
        book.id,
        Page(
            index=1,
            text="いぬが いました。",
            image_prompt="a dog",
            status="canceled",
            failed_stage="image",
        ),
    )
    stop = threading.Event()
    with pytest.raises(Canceled):
        resume_book(book.id, store=store, engines=make_engines(StoppingPlanEngine(stop)), stop=stop)
    saved = store.get(book.id)
    assert saved is not None
    assert (saved.pages[0].status, saved.pages[0].failed_stage) == ("canceled", "plan")


class StoppingPlanEngine(RecordingStoryEngine):
    """Sets ``stop`` at the first progress report of the plan, then reports more."""

    def __init__(self, stop: threading.Event) -> None:
        super().__init__()
        self.stop = stop
        self.finished = False

    def plan_book(
        self,
        request_text: str,
        age_range: AgeRange,
        page_count: int,
        on_progress: ProgressFn | None = None,
    ) -> BookPlan:
        assert on_progress is not None
        on_progress(1, 4)
        self.stop.set()
        on_progress(2, 4)
        self.finished = True
        return super().plan_book(request_text, age_range, page_count, on_progress)


def test_a_book_stopped_in_its_plan_saves_no_plan(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, 3)
    stop = threading.Event()
    story = StoppingPlanEngine(stop)
    events: list[ProgressEvent] = []

    with pytest.raises(Canceled):
        generate_book(
            book_id, store=store, engines=make_engines(story), on_event=events.append, stop=stop
        )

    assert not story.finished
    assert statuses(store, book_id) == [("canceled", "plan")] * 3
    saved = store.get(book_id)
    assert saved is not None
    assert (saved.title, saved.character_sheet, saved.synopsis) == ("", "", "")
    assert (events[-1].stage, events[-1].message) == ("canceled", "plan: ")


def test_a_page_stopped_in_its_plan_is_canceled_at_plan(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book = store.create("キツネの えほん")
    store.save_page(book.id, Page(index=1, text="きつねが いました。", image_prompt="a fox"))
    stop = threading.Event()
    story = StoppingPlanEngine(stop)

    with pytest.raises(Canceled):
        regenerate_page(book.id, 1, "image", store=store, engines=make_engines(story), stop=stop)

    assert not story.finished
    assert statuses(store, book.id) == [("canceled", "plan")]
    saved = store.get(book.id)
    assert saved is not None
    assert (saved.title, saved.character_sheet) == ("", "")


class SteppedPlanEngine(RecordingStoryEngine):
    """Reports the plan in four steps."""

    def plan_book(
        self,
        request_text: str,
        age_range: AgeRange,
        page_count: int,
        on_progress: ProgressFn | None = None,
    ) -> BookPlan:
        assert on_progress is not None
        for done in range(1, 5):
            on_progress(done, 4)
        return super().plan_book(request_text, age_range, page_count)


def test_the_plan_of_a_page_reports_its_text_within_its_own_units(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    events: list[ProgressEvent] = []

    make_pages(store, make_engines(SteppedPlanEngine()), 1, events)

    plan = [e.stage_percent for e in events if e.stage == "plan"]
    # The text of the plan takes PLAN_UNITS of PLAN_UNITS + REFERENCE_UNITS, then the
    # reference picture the rest.
    share = 100 * PLAN_UNITS // (PLAN_UNITS + REFERENCE_UNITS)
    assert plan[:5] == [0, share // 4, share // 2, share * 3 // 4, share]
    assert plan == sorted(plan)
    assert plan[-1] == 100
    overall = [e.overall_percent for e in events]
    assert overall == sorted(overall)


# Drafts: a synopsis checked or written before the pages are made


class SynopsisPlanEngine(RecordingStoryEngine):
    """Keeps the arguments of each plan_from_synopsis call. Answers in kanji."""

    def __init__(self) -> None:
        super().__init__()
        self.synopsis_plans: list[tuple[str, str, str]] = []

    def plan_from_synopsis(
        self,
        synopsis: str,
        age_range: AgeRange,
        title: str,
        name: str,
        on_progress: ProgressFn | None = None,
    ) -> BookPlan:
        self.synopsis_plans.append((synopsis, title, name))
        plan = super().plan_from_synopsis(synopsis, age_range, title, name, on_progress)
        return plan.model_copy(
            update={
                "title": title or "森の 花",
                "character_sheet": f"{name or '小丸'}: a small orange fox, with a red hat",
            }
        )


WRITTEN = join_synopsis(["小丸が森に入る。", "花を見つけた。", "家に帰った。"])


def draft_book(
    store: BookStore, *, title: str = "", sheet: str = "", synopsis: str = WRITTEN
) -> Book:
    book = store.create("", age_range="3-5")
    book.page_count = 3
    book.draft = True
    book.title = title
    book.character_sheet = sheet
    book.synopsis = synopsis
    store.save_book(book)
    return book


def test_split_character_and_change_its_name() -> None:
    assert split_character("コン: a fox") == ("コン", "a fox")
    assert split_character("a fox named Kon") == ("", "a fox named Kon")
    assert split_character(": a fox") == ("", "a fox")
    assert with_character_name("コン: a fox", "ポン") == "ポン: a fox"
    assert with_character_name("", "ポン") == "ポン: "
    assert with_character_name("a fox named Kon", "ポン") == "ポン: a fox named Kon"


def test_synopsis_lines_drop_the_page_numbers() -> None:
    assert synopsis_lines("1. きつねが いた。\n2. \n10. おわり。") == [
        "きつねが いた。",
        "",
        "おわり。",
    ]
    assert synopsis_lines("") == []
    assert join_synopsis(["a", "", "c"]) == "1. a\n2. \n3. c"


def test_plan_needed() -> None:
    full = Book(
        id="00000001", request_text="", title="t", character_sheet="コン: a fox", synopsis="1. a"
    )
    assert not plan_needed(full)
    assert plan_needed(full.model_copy(update={"synopsis": ""}))
    assert plan_needed(full.model_copy(update={"title": " "}))
    assert plan_needed(full.model_copy(update={"character_sheet": "コン: "}))
    assert plan_needed(full.model_copy(update={"character_sheet": ": a fox"}))
    # A sheet without a name part, as the fake engine makes, has nothing to decide.
    assert not plan_needed(full.model_copy(update={"character_sheet": "a fox named Kon"}))


def test_make_plan_decides_only_what_a_written_synopsis_lacks(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    story = SynopsisPlanEngine()
    book = draft_book(store)

    plan = make_plan(store, make_engines(story), book)

    assert story.plans == 0
    assert story.synopsis_plans == [(WRITTEN, "", "")]
    saved = store.get(book.id)
    assert saved is not None
    # The synopsis stays in kanji as written; what the model decided is made kana.
    assert saved.synopsis == WRITTEN
    assert saved.title == "もりの はな"
    assert saved.character_sheet == "こまる: a small orange fox, with a red hat"
    assert plan.reference_prompt == prompts.reference_prompt(saved.character_sheet)


def test_make_plan_keeps_a_given_title_name_and_look(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    story = SynopsisPlanEngine()
    book = draft_book(store, title="森の花", sheet="小丸: a white cat")

    make_plan(store, make_engines(story), book)

    assert story.synopsis_plans == []
    saved = store.get(book.id)
    assert saved is not None
    assert (saved.title, saved.character_sheet) == ("森の花", "小丸: a white cat")


def test_make_plan_asks_only_the_missing_name(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    story = SynopsisPlanEngine()
    book = draft_book(store, title="森の花", sheet=": a white cat")

    make_plan(store, make_engines(story), book)

    assert story.synopsis_plans == [(WRITTEN, "森の花", "")]
    saved = store.get(book.id)
    assert saved is not None
    assert (saved.title, saved.character_sheet) == ("森の花", "こまる: a white cat")


def test_make_plan_without_a_synopsis_plans_the_whole_book(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    story = SynopsisPlanEngine()
    book = draft_book(store, synopsis="")

    make_plan(store, make_engines(story), book)

    assert (story.plans, story.synopsis_plans) == (1, [])


def test_generate_book_keeps_a_written_synopsis(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    story = SynopsisPlanEngine()
    book = draft_book(store, title="森の花", sheet="小丸: a white cat")

    generate_book(book.id, store=store, engines=make_engines(story))

    saved = store.get(book.id)
    assert saved is not None
    assert (saved.title, saved.character_sheet, saved.synopsis) == (
        "森の花",
        "小丸: a white cat",
        WRITTEN,
    )
    assert (story.plans, story.synopsis_plans) == (0, [])
    assert [p.status for p in saved.pages] == ["done"] * 3
    assert story.books[0].synopsis == WRITTEN


def test_resume_a_draft_stopped_at_plan_keeps_its_synopsis(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    story = SynopsisPlanEngine()
    book = draft_book(store)
    for index in range(1, 4):
        store.save_page(book.id, Page(index=index, status="canceled", failed_stage="plan"))

    resume_book(book.id, store=store, engines=make_engines(story))

    saved = store.get(book.id)
    assert saved is not None
    assert saved.synopsis == WRITTEN
    assert story.plans == 0
    assert len(story.synopsis_plans) == 1


def test_plan_draft_makes_the_plan_and_reports_only_plan(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    story = SynopsisPlanEngine()
    book = draft_book(store, title="まえの だいめい")
    events: list[ProgressEvent] = []

    plan_draft(book.id, store=store, engines=make_engines(story), on_event=events.append)

    saved = store.get(book.id)
    assert saved is not None
    assert story.plans == 1
    assert saved.title == "コンと どんぐり"
    assert len(synopsis_lines(saved.synopsis)) == 3
    assert saved.draft and saved.pages == []
    assert {e.stage for e in events[:-1]} == {"plan"}
    assert (events[-1].stage, events[-1].overall_percent) == ("done", 100)


def test_plan_draft_stopped_keeps_the_book(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book = draft_book(store, title="まえの だいめい")
    stop = threading.Event()
    story = StoppingPlanEngine(stop)
    events: list[ProgressEvent] = []

    with pytest.raises(Canceled):
        plan_draft(
            book.id, store=store, engines=make_engines(story), on_event=events.append, stop=stop
        )

    saved = store.get(book.id)
    assert saved is not None
    assert (saved.title, saved.synopsis) == ("まえの だいめい", WRITTEN)
    assert events[-1].stage == "canceled"


def test_plan_draft_of_a_book_that_is_not_a_draft_raises(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book_id = new_book(store, 3)
    with pytest.raises(ValueError, match="not a draft"):
        plan_draft(book_id, store=store, engines=make_engines())


def test_stage_shares_of_plan_alone() -> None:
    assert stage_shares(["plan"]) == {"plan": Fraction(100)}
