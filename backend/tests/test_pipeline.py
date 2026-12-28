import threading
from pathlib import Path
from typing import Literal

import pytest

from ehon.__main__ import main
from ehon.models.base import PageDraft, ProgressFn
from ehon.models.factory import Engines
from ehon.models.fakes import (
    FAKE_SCENE_PROMPT,
    FakeImageEngine,
    FakeStoryEngine,
    FakeTTSEngine,
)
from ehon.pipeline.book import resume_book
from ehon.pipeline.page import (
    KANJI_LEFT_WARNING,
    Canceled,
    StageError,
    generate_page,
    kana_too_long_warning,
    page_seed,
    regenerate_page,
    too_long_warning,
)
from ehon.pipeline.progress import ProgressEvent, ProgressTracker, stage_shares
from ehon.schemas import AgeRange, ArtStyle, Aspect, Book
from ehon.storage.books import REFERENCE_IMAGE, BookStore


class FlakyImageEngine(FakeImageEngine):
    """Fails the first ``failures`` calls after reporting two of the four steps."""

    def __init__(self, failures: int) -> None:
        self.failures = failures
        self.calls = 0
        self.seeds: list[int] = []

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
        self.calls += 1
        self.seeds.append(seed)
        if self.calls <= self.failures:
            if on_step is not None:
                on_step(1, 4)
                on_step(2, 4)
            raise RuntimeError("out of memory")
        return super().generate(prompt, style, reference, out, seed, on_step, aspect)


class CountingTTSEngine(FakeTTSEngine):
    def __init__(self) -> None:
        self.calls = 0

    def synthesize(self, reading: str, out: Path, on_progress: ProgressFn | None) -> Path:
        self.calls += 1
        return super().synthesize(reading, out, on_progress)


class UnusableTTSEngine(FakeTTSEngine):
    def is_available(self) -> bool:
        raise AssertionError("the speech engine must not be used")

    def synthesize(self, reading: str, out: Path, on_progress: ProgressFn | None) -> Path:
        raise AssertionError("the speech engine must not be used")


def make_engines(image: FakeImageEngine | None = None, tts: FakeTTSEngine | None = None) -> Engines:
    return Engines(
        story=FakeStoryEngine(),
        image=image if image is not None else FakeImageEngine(),
        tts=tts if tts is not None else FakeTTSEngine(),
    )


def create_planned_book(store: BookStore) -> Book:
    """A book that already has its reference picture, so its pages have no plan stage."""
    book = store.create("キツネの えほん")
    book.reference_image = REFERENCE_IMAGE
    store.save_book(book)
    return book


def assert_never_decreases(events: list[ProgressEvent]) -> None:
    overall = [event.overall_percent for event in events]
    assert overall == sorted(overall), overall


def test_generate_page_writes_every_file(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book = store.create("キツネの えほん")
    events: list[ProgressEvent] = []

    page = generate_page(book.id, 1, store=store, engines=make_engines(), on_event=events.append)

    folder = store.book_dir(book.id)
    for name in (
        "book.json",
        "reference.png",
        "page_001.json",
        "page_001.png",
        "page_001_text.png",
        "page_001.wav",
    ):
        assert (folder / name).is_file(), name
    assert page.status == "done"
    assert page.failed_stage is None
    assert page.text
    assert page.reading
    assert page.image == "page_001.png"
    assert page.image_with_text == "page_001_text.png"
    assert page.audio == "page_001.wav"
    assert page.tts_engine == "fake"
    saved = store.get(book.id)
    assert saved is not None
    assert saved.pages == [page]

    stages = [event.stage for event in events if event.stage not in ("loading", "done")]
    assert list(dict.fromkeys(stages)) == ["plan", "story", "reading", "image", "textlayer", "tts"]
    assert events[-1].stage == "done"
    assert events[-1].overall_percent == 100
    assert_never_decreases(events)


def test_generate_page_without_narration_skips_tts(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book = store.create("キツネの えほん", narration=False)
    events: list[ProgressEvent] = []

    page = generate_page(
        book.id,
        1,
        store=store,
        engines=make_engines(tts=UnusableTTSEngine()),
        on_event=events.append,
    )

    assert page.audio is None
    assert page.tts_engine is None
    assert not store.page_path(book.id, 1, "audio").exists()
    assert store.page_path(book.id, 1, "image_with_text").is_file()
    assert "tts" not in {event.stage for event in events}
    assert max(event.overall_percent for event in events) == 100
    # The overall percent reaches 100 when textlayer, the last stage, is finished.
    textlayer_done = [e for e in events if e.stage == "textlayer" and e.stage_percent == 100]
    assert textlayer_done[-1].overall_percent == 100
    assert_never_decreases(events)


def test_narration_argument_overrides_the_book(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book = store.create("キツネの えほん", narration=True)

    page = generate_page(
        book.id, 1, narration=False, store=store, engines=make_engines(tts=UnusableTTSEngine())
    )

    assert page.narration is False
    assert page.audio is None


def test_stage_shares_sum_to_100_and_keep_the_ratio() -> None:
    every = stage_shares(["story", "reading", "image", "textlayer", "tts"])
    assert every == {"story": 10, "reading": 5, "image": 55, "textlayer": 5, "tts": 25}

    without_tts = stage_shares(["story", "reading", "image", "textlayer"])
    assert sum(without_tts.values()) == 100
    assert without_tts["image"] / without_tts["story"] == 55 / 10
    assert without_tts["reading"] == without_tts["textlayer"]


def test_tracker_matches_the_example_in_the_issue() -> None:
    events: list[ProgressEvent] = []
    tracker = ProgressTracker(["story", "reading", "image", "textlayer", "tts"], events.append)

    tracker.finish("story")
    tracker.finish("reading")
    tracker.update("image", 3, 4)

    assert events[-1].model_dump() == {
        "stage": "image",
        "label": "絵を描いています",
        "stage_percent": 75,
        "overall_percent": 56,
        "message": "",
        "page": None,
        "pages": None,
    }


def test_loading_keeps_the_percent() -> None:
    events: list[ProgressEvent] = []
    tracker = ProgressTracker(["story", "reading", "image"], events.append)
    tracker.finish("story")
    tracker.finish("reading")

    tracker.loading("image")

    assert events[-1].stage == "loading"
    assert events[-1].label == "絵のモデルを準備しています"
    assert events[-1].overall_percent == events[-2].overall_percent


def test_image_model_loading_is_reported_before_the_steps(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book = store.create("キツネの えほん")
    events: list[ProgressEvent] = []

    generate_page(book.id, 1, store=store, engines=make_engines(), on_event=events.append)

    labels = [event.label for event in events]
    loading = labels.index("絵のモデルを準備しています")
    first_step = next(
        i for i, e in enumerate(events) if e.stage == "image" and e.stage_percent == 25
    )
    assert loading < first_step


def test_overall_percent_never_decreases_across_a_retry(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book = create_planned_book(store)
    events: list[ProgressEvent] = []

    generate_page(
        book.id,
        1,
        store=store,
        engines=make_engines(image=FlakyImageEngine(failures=1)),
        on_event=events.append,
    )

    image = [event for event in events if event.stage == "image"]
    # The retry starts the image stage again from 0 percent...
    assert [e.stage_percent for e in image] == [0, 25, 50, 0, 25, 50, 75, 100]
    # ...but the overall percent does not go back.
    assert_never_decreases(events)
    assert events[-1].overall_percent == 100


def test_image_stage_succeeds_after_one_failure(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book = create_planned_book(store)
    image = FlakyImageEngine(failures=1)

    page = generate_page(book.id, 1, store=store, engines=make_engines(image=image))

    assert image.calls == 2
    assert page.status == "done"
    assert store.page_path(book.id, 1, "image").is_file()


def test_image_stage_fails_after_two_failures(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book = create_planned_book(store)
    image = FlakyImageEngine(failures=2)
    tts = CountingTTSEngine()
    events: list[ProgressEvent] = []

    with pytest.raises(StageError) as raised:
        generate_page(
            book.id,
            1,
            store=store,
            engines=make_engines(image=image, tts=tts),
            on_event=events.append,
        )

    assert raised.value.stage == "image"
    assert image.calls == 2
    assert tts.calls == 0
    saved = store.get(book.id)
    assert saved is not None
    page = saved.pages[0]
    assert page.status == "failed"
    assert page.failed_stage == "image"
    # The stages before the failed one are kept.
    assert page.text
    assert page.reading
    assert events[-1].stage == "failed"
    assert "image" in events[-1].message
    assert_never_decreases(events)


def test_page_seed_differs_from_the_reference_seed() -> None:
    assert page_seed("0000000a", 1) == 12
    assert page_seed("0000000a", 1) != int("0000000a", 16)


def make_page(tmp_path: Path) -> tuple[BookStore, str]:
    store = BookStore(tmp_path)
    book = store.create("キツネの えほん")
    generate_page(book.id, 1, store=store, engines=make_engines())
    return store, book.id


def snapshot(store: BookStore, book_id: str) -> dict[str, tuple[int, bytes]]:
    paths = {kind: store.page_path(book_id, 1, kind) for kind in ("image", "image_with_text")}
    return {kind: (p.stat().st_mtime_ns, p.read_bytes()) for kind, p in paths.items()}


def test_regenerate_audio_leaves_the_images(tmp_path: Path) -> None:
    store, book_id = make_page(tmp_path)
    before = snapshot(store, book_id)
    audio = store.page_path(book_id, 1, "audio")
    audio.unlink()
    image = FlakyImageEngine(failures=0)
    tts = CountingTTSEngine()
    events: list[ProgressEvent] = []

    page = regenerate_page(
        book_id,
        1,
        "audio",
        store=store,
        engines=make_engines(image=image, tts=tts),
        on_event=events.append,
    )

    assert snapshot(store, book_id) == before
    assert image.calls == 0
    assert tts.calls == 1
    assert audio.is_file()
    assert page.status == "done"
    assert {e.stage for e in events} == {"tts", "loading", "done"}
    assert events[-1].overall_percent == 100


def test_regenerate_image_makes_the_picture_and_the_text_layer(tmp_path: Path) -> None:
    store, book_id = make_page(tmp_path)
    store.page_path(book_id, 1, "image").unlink()
    store.page_path(book_id, 1, "image_with_text").unlink()
    image = FlakyImageEngine(failures=0)
    tts = CountingTTSEngine()

    regenerate_page(book_id, 1, "image", store=store, engines=make_engines(image=image, tts=tts))

    assert image.calls == 1
    assert image.seeds == [page_seed(book_id, 1)]
    assert tts.calls == 0
    assert store.page_path(book_id, 1, "image").is_file()
    assert store.page_path(book_id, 1, "image_with_text").is_file()


def test_regenerate_text_makes_only_the_text_layer(tmp_path: Path) -> None:
    store, book_id = make_page(tmp_path)
    picture = store.page_path(book_id, 1, "image")
    before = (picture.stat().st_mtime_ns, picture.read_bytes())
    store.page_path(book_id, 1, "image_with_text").unlink()
    image = FlakyImageEngine(failures=0)
    tts = CountingTTSEngine()

    regenerate_page(book_id, 1, "text", store=store, engines=make_engines(image=image, tts=tts))

    assert (picture.stat().st_mtime_ns, picture.read_bytes()) == before
    assert image.calls == 0
    assert tts.calls == 0
    assert store.page_path(book_id, 1, "image_with_text").is_file()


def test_regenerate_audio_adds_audio_to_a_page_without_narration(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book = store.create("キツネの えほん", narration=False)
    generate_page(book.id, 1, store=store, engines=make_engines(tts=UnusableTTSEngine()))
    before = snapshot(store, book.id)
    events: list[ProgressEvent] = []

    page = regenerate_page(
        book.id, 1, "audio", store=store, engines=make_engines(), on_event=events.append
    )

    assert store.page_path(book.id, 1, "audio").is_file()
    assert page.audio == "page_001.wav"
    assert page.tts_engine == "fake"
    assert page.narration is True
    assert snapshot(store, book.id) == before
    assert events[-1].stage == "done"
    assert events[-1].overall_percent == 100
    saved = store.get(book.id)
    assert saved is not None
    assert saved.narration is False
    assert saved.pages[0].narration is True


def test_failed_audio_keeps_a_page_without_narration(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book = store.create("キツネの えほん", narration=False)
    generate_page(book.id, 1, store=store, engines=make_engines(tts=UnusableTTSEngine()))

    with pytest.raises(StageError):
        regenerate_page(
            book.id, 1, "audio", store=store, engines=make_engines(tts=UnusableTTSEngine())
        )

    saved = store.get(book.id)
    assert saved is not None
    assert saved.pages[0].narration is False
    assert saved.pages[0].audio is None
    assert saved.pages[0].failed_stage == "tts"


def test_regenerate_all_of_a_page_without_narration_skips_tts(tmp_path: Path) -> None:
    store = BookStore(tmp_path)
    book = store.create("キツネの えほん", narration=False)
    generate_page(book.id, 1, store=store, engines=make_engines(tts=UnusableTTSEngine()))

    page = regenerate_page(
        book.id, 1, "all", store=store, engines=make_engines(tts=UnusableTTSEngine())
    )

    assert page.audio is None
    assert page.narration is False
    assert not store.page_path(book.id, 1, "audio").exists()


def test_regenerate_unknown_page(tmp_path: Path) -> None:
    store, book_id = make_page(tmp_path)

    with pytest.raises(KeyError):
        regenerate_page(book_id, 2, "all", store=store, engines=make_engines())


def run_cli(
    args: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> tuple[list[str], Path]:
    monkeypatch.setenv("EHON_FAKE_MODELS", "1")
    monkeypatch.setenv("EHON_DATA_DIR", str(tmp_path))
    main(["generate", "キツネの えほん", *args])
    lines = capsys.readouterr().out.splitlines()
    return lines[:-1], Path(lines[-1])


def test_generate_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    progress, folder = run_cli(
        ["--age", "3-5", "--style", "watercolor", "--narration", "on"],
        tmp_path,
        monkeypatch,
        capsys,
    )

    assert folder.parent == tmp_path / "books"
    for name in ("book.json", "page_001.json", "page_001.png", "page_001_text.png", "page_001.wav"):
        assert (folder / name).is_file(), name
    # The plan stage takes 15, so image starts at 27.75 and its second step ends at 51.
    assert "主人公を考えています 15%" in progress
    assert "絵を描いています 51%" in progress
    assert progress[-1] == "できあがりました 100%"


def test_generate_command_without_narration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    progress, folder = run_cli(["--narration", "off"], tmp_path, monkeypatch, capsys)

    assert not (folder / "page_001.wav").exists()
    store = BookStore(tmp_path)
    book = store.get(folder.name)
    assert book is not None
    assert book.narration is False
    assert book.pages[0].audio is None
    assert progress[-1] == "できあがりました 100%"
    assert not any(line.startswith("読み上げを録音しています") for line in progress)


class TextStoryEngine(FakeStoryEngine):
    """Writes ``text`` on every page."""

    def __init__(self, text: str) -> None:
        self.text = text

    def write_page(self, book: Book, page_index: int, on_progress: ProgressFn | None) -> PageDraft:
        draft = super().write_page(book, page_index, on_progress)
        return PageDraft(text=self.text, image_prompt=draft.image_prompt)


def make_text_page(tmp_path: Path, text: str, age_range: AgeRange) -> tuple[BookStore, str]:
    store = BookStore(tmp_path)
    book = store.create("キツネの えほん", age_range=age_range)
    engines = Engines(story=TextStoryEngine(text), image=FakeImageEngine(), tts=FakeTTSEngine())
    generate_page(book.id, 1, store=store, engines=engines)
    return store, book.id


def test_page_for_3_to_5_is_saved_in_kana(tmp_path: Path) -> None:
    text = "まるが 森に入りました。お花を みつけました。"

    store, book_id = make_text_page(tmp_path, text, "3-5")

    saved = store.get(book_id)
    assert saved is not None
    page = saved.pages[0]
    assert page.text == "まるが もりに はいりました。おはなを みつけました。"
    assert page.reading == "まるが もりに はいりました。おはなを みつけました。"
    assert page.ruby == []
    assert page.warnings == []


def test_page_for_0_to_2_is_saved_in_hiragana(tmp_path: Path) -> None:
    store, book_id = make_text_page(tmp_path, "パンが 3こ。ころころ。", "0-2")

    saved = store.get(book_id)
    assert saved is not None
    assert saved.pages[0].text == "ぱんが さんこ。ころころ。"
    assert saved.pages[0].ruby == []


def test_page_for_6_and_up_keeps_its_text(tmp_path: Path) -> None:
    text = "まるが 森に入りました。お花を みつけました。"

    store, book_id = make_text_page(tmp_path, text, "6-8")

    saved = store.get(book_id)
    assert saved is not None
    assert saved.pages[0].text == text
    assert [r.surface for r in saved.pages[0].ruby] == ["森", "入り", "花"]


def test_kanji_left_after_kana_adds_a_warning(tmp_path: Path) -> None:
    store, book_id = make_text_page(tmp_path, "龘が 森に いた。", "3-5")

    saved = store.get(book_id)
    assert saved is not None
    page = saved.pages[0]
    assert page.status == "done"
    assert page.text == "龘が もりに いた。"
    assert page.warnings == [KANJI_LEFT_WARNING]


def test_kana_page_keeps_the_warnings_of_the_first_reading(tmp_path: Path) -> None:
    store, book_id = make_text_page(tmp_path, "今日は いい 天気です。", "3-5")

    saved = store.get(book_id)
    assert saved is not None
    page = saved.pages[0]
    assert page.text == "きょうは いい てんきです。"
    assert page.ruby == []
    assert page.warnings == ["今日: きょう（候補: きょう、こんにち）"]


def test_kana_page_longer_than_the_limit_gets_a_warning(tmp_path: Path) -> None:
    # 35 characters as written, 52 in kana. The limit of 3 to 5 years is 50.
    text = "森の動物園で、象と虎と熊と鹿と猿と鶏と鳩と鷲を見ました。大喜びでした。"

    store, book_id = make_text_page(tmp_path, text, "3-5")

    saved = store.get(book_id)
    assert saved is not None
    page = saved.pages[0]
    assert page.status == "done"
    assert page.text == (
        "もりの どうぶつえんで、ぞうと とらと くまと しかと さると "
        "にわとりと はとと わしを みました。おおよろこびでした。"
    )
    assert page.warnings == [kana_too_long_warning(52, 50)]
    assert page.warnings == ["かなにすると本文が52文字あり、上限の50文字を超えています"]


def test_kana_page_within_the_limit_gets_no_warning(tmp_path: Path) -> None:
    # 33 characters as written, 49 in kana.
    text = "森の動物園で、象と虎と熊と鹿と猿と鶏と鳩を見ました。大喜びでした。"

    store, book_id = make_text_page(tmp_path, text, "3-5")

    saved = store.get(book_id)
    assert saved is not None
    page = saved.pages[0]
    assert page.text == (
        "もりの どうぶつえんで、ぞうと とらと くまと しかと さると "
        "にわとりと はとを みました。おおよろこびでした。"
    )
    assert page.warnings == []


def test_page_for_0_to_2_longer_than_the_limit_is_done_with_a_warning(tmp_path: Path) -> None:
    # 22 characters. The limit of 0 to 2 years is 20.
    text = "ぽつぽつ ざあざあ あめが いっぱい ふって きたよ。"

    store, book_id = make_text_page(tmp_path, text, "0-2")

    saved = store.get(book_id)
    assert saved is not None
    page = saved.pages[0]
    assert page.status == "done"
    assert page.failed_stage is None
    assert page.image_with_text is not None
    assert page.audio is not None
    assert page.text == text
    assert page.warnings == ["かなにすると本文が22文字あり、上限の20文字を超えています"]


def test_page_for_0_to_2_within_the_limit_gets_no_warning(tmp_path: Path) -> None:
    store, book_id = make_text_page(tmp_path, "ぽつぽつ あめが ふった。", "0-2")

    saved = store.get(book_id)
    assert saved is not None
    assert saved.pages[0].warnings == []


def test_page_for_6_to_8_longer_than_the_limit_is_done_with_a_warning(tmp_path: Path) -> None:
    # 104 characters. The limit of 6 to 8 years is 100.
    text = "まるは もりを あるきました。" * 8

    store, book_id = make_text_page(tmp_path, text, "6-8")

    saved = store.get(book_id)
    assert saved is not None
    page = saved.pages[0]
    assert page.status == "done"
    assert page.failed_stage is None
    assert page.image_with_text is not None
    assert page.audio is not None
    assert page.text == text
    assert page.warnings == [too_long_warning(104, 100)]
    assert page.warnings == ["本文が104文字あり、上限の100文字を超えています"]


def test_page_for_6_to_8_within_the_limit_gets_no_warning(tmp_path: Path) -> None:
    text = "まるは もりを あるきました。" * 7

    store, book_id = make_text_page(tmp_path, text, "6-8")

    saved = store.get(book_id)
    assert saved is not None
    assert saved.pages[0].warnings == []


class FailingStoryEngine(FakeStoryEngine):
    def write_page(self, book: Book, page_index: int, on_progress: ProgressFn | None) -> PageDraft:
        raise RuntimeError("the story model failed")


def make_story_failed_page(tmp_path: Path, narration: bool = True) -> tuple[BookStore, str]:
    """A page whose story stage failed twice, so its text and image prompt are empty."""
    store = BookStore(tmp_path)
    book = store.create("キツネの えほん", narration=narration)
    engines = Engines(story=FailingStoryEngine(), image=FakeImageEngine(), tts=FakeTTSEngine())
    with pytest.raises(StageError):
        generate_page(book.id, 1, store=store, engines=engines)
    saved = store.get(book.id)
    assert saved is not None
    page = saved.pages[0]
    assert (page.status, page.failed_stage, page.text, page.image_prompt) == (
        "failed",
        "story",
        "",
        "",
    )
    return store, book.id


def stages_of(events: list[ProgressEvent]) -> set[str]:
    return {e.stage for e in events} - {"loading", "done"}


@pytest.mark.parametrize("target", ["image", "image_prompt", "text", "audio"])
def test_regenerate_a_story_failed_page_runs_every_stage(
    tmp_path: Path, target: Literal["image", "image_prompt", "text", "audio"]
) -> None:
    store, book_id = make_story_failed_page(tmp_path)
    events: list[ProgressEvent] = []

    page = regenerate_page(
        book_id, 1, target, store=store, engines=make_engines(), on_event=events.append
    )

    assert stages_of(events) == {"story", "reading", "image", "textlayer", "tts"}
    assert page.status == "done"
    assert page.failed_stage is None
    assert page.text.strip()
    assert page.image_prompt.strip()
    for kind in ("image", "image_with_text", "audio"):
        assert store.page_path(book_id, 1, kind).is_file()
    assert page.audio == "page_001.wav"


def clear_image_prompt(store: BookStore, book_id: str) -> None:
    book = store.get(book_id)
    assert book is not None
    page = book.pages[0]
    page.image_prompt = " \n"
    store.save_page(book_id, page)


def test_regenerate_image_of_a_page_without_image_prompt_runs_every_stage(
    tmp_path: Path,
) -> None:
    store, book_id = make_page(tmp_path)
    clear_image_prompt(store, book_id)
    events: list[ProgressEvent] = []

    page = regenerate_page(
        book_id, 1, "image", store=store, engines=make_engines(), on_event=events.append
    )

    assert stages_of(events) == {"story", "reading", "image", "textlayer", "tts"}
    assert page.status == "done"
    assert page.image_prompt.strip()


def test_regenerate_text_of_a_page_without_image_prompt_makes_only_the_text_layer(
    tmp_path: Path,
) -> None:
    store, book_id = make_page(tmp_path)
    clear_image_prompt(store, book_id)
    events: list[ProgressEvent] = []

    page = regenerate_page(
        book_id, 1, "text", store=store, engines=make_engines(), on_event=events.append
    )

    assert stages_of(events) == {"textlayer"}
    assert page.status == "done"
    assert page.image_prompt.strip() == ""


def test_regenerate_audio_of_an_empty_page_without_narration_runs_every_stage(
    tmp_path: Path,
) -> None:
    store, book_id = make_story_failed_page(tmp_path, narration=False)
    events: list[ProgressEvent] = []

    page = regenerate_page(
        book_id, 1, "audio", store=store, engines=make_engines(), on_event=events.append
    )

    assert stages_of(events) == {"story", "reading", "image", "textlayer", "tts"}
    assert page.status == "done"
    assert page.narration is True
    assert page.audio == "page_001.wav"
    assert store.page_path(book_id, 1, "audio").is_file()
    saved = store.get(book_id)
    assert saved is not None
    assert saved.narration is False
    assert saved.pages[0].narration is True


@pytest.mark.parametrize("target", ["image", "text"])
def test_regenerate_an_empty_page_without_narration_skips_tts(
    tmp_path: Path, target: Literal["image", "text"]
) -> None:
    store, book_id = make_story_failed_page(tmp_path, narration=False)
    events: list[ProgressEvent] = []

    page = regenerate_page(
        book_id,
        1,
        target,
        store=store,
        engines=make_engines(tts=UnusableTTSEngine()),
        on_event=events.append,
    )

    assert stages_of(events) == {"story", "reading", "image", "textlayer"}
    assert page.status == "done"
    assert page.narration is False
    assert page.audio is None
    assert not store.page_path(book_id, 1, "audio").exists()
    assert page.text.strip()
    assert page.image_prompt.strip()


def test_regenerate_text_of_a_page_with_blank_text_runs_every_stage(tmp_path: Path) -> None:
    store, book_id = make_page(tmp_path)
    book = store.get(book_id)
    assert book is not None
    blank = book.pages[0]
    blank.text = " \n"
    store.save_page(book_id, blank)
    events: list[ProgressEvent] = []

    page = regenerate_page(
        book_id, 1, "text", store=store, engines=make_engines(), on_event=events.append
    )

    assert stages_of(events) == {"story", "reading", "image", "textlayer", "tts"}
    assert page.status == "done"
    assert page.text.strip()


class RecordingSceneEngine(FakeStoryEngine):
    """Records the book given to write_image_prompt, and stops the job when ``stop`` is given."""

    def __init__(self, stop: threading.Event | None = None) -> None:
        self.books: list[Book] = []
        self.stop = stop

    def write_page(self, book: Book, page_index: int, on_progress: ProgressFn | None) -> PageDraft:
        raise AssertionError("the text must not be written again")

    def write_image_prompt(
        self, book: Book, page_index: int, on_progress: ProgressFn | None
    ) -> str:
        self.books.append(book)
        if self.stop is not None:
            self.stop.set()
            if on_progress is not None:
                on_progress(0, 1)
        return super().write_image_prompt(book, page_index, on_progress)


def edit_text(store: BookStore, book_id: str, text: str) -> None:
    book = store.get(book_id)
    assert book is not None
    page = book.pages[0]
    page.text = text
    store.save_page(book_id, page)


def test_regenerate_image_prompt_keeps_the_text_and_makes_the_picture_again(
    tmp_path: Path,
) -> None:
    store, book_id = make_page(tmp_path)
    edit_text(store, book_id, "コンは かわで さかなを みました。")
    before = store.get(book_id)
    assert before is not None
    audio = store.page_path(book_id, 1, "audio")
    audio_before = (audio.stat().st_mtime_ns, audio.read_bytes())
    story = RecordingSceneEngine()
    image = FlakyImageEngine(failures=0)
    tts = CountingTTSEngine()
    events: list[ProgressEvent] = []

    page = regenerate_page(
        book_id,
        1,
        "image_prompt",
        store=store,
        engines=Engines(story=story, image=image, tts=tts),
        on_event=events.append,
    )

    assert stages_of(events) == {"scene", "image", "textlayer"}
    assert page.status == "done"
    assert page.text == "コンは かわで さかなを みました。"
    assert page.reading == before.pages[0].reading
    assert page.image_prompt == FAKE_SCENE_PROMPT
    assert image.calls == 1
    assert tts.calls == 0
    assert (audio.stat().st_mtime_ns, audio.read_bytes()) == audio_before
    # The model is given the text as it is now.
    assert [p.text for p in story.books[0].pages if p.index == 1] == [
        "コンは かわで さかなを みました。"
    ]
    assert events[-1].overall_percent == 100
    assert_never_decreases(events)


def test_regenerate_image_prompt_stopped_in_the_scene_is_saved_as_canceled(
    tmp_path: Path,
) -> None:
    store, book_id = make_page(tmp_path)
    before = store.get(book_id)
    assert before is not None
    stop = threading.Event()

    with pytest.raises(Canceled):
        regenerate_page(
            book_id,
            1,
            "image_prompt",
            store=store,
            engines=make_engines_with(RecordingSceneEngine(stop)),
            stop=stop,
        )

    saved = store.get(book_id)
    assert saved is not None
    page = saved.pages[0]
    assert (page.status, page.failed_stage) == ("canceled", "scene")
    assert page.image_prompt == before.pages[0].image_prompt
    assert page.text == before.pages[0].text

    events: list[ProgressEvent] = []
    resume_book(book_id, store=store, engines=make_engines(), on_event=events.append)

    resumed = store.get(book_id)
    assert resumed is not None
    page = resumed.pages[0]
    assert (page.status, page.failed_stage) == ("done", None)
    assert page.image_prompt == FAKE_SCENE_PROMPT
    assert page.text == before.pages[0].text
    assert stages_of(events) == {"scene", "image", "textlayer", "tts"}


def make_engines_with(story: FakeStoryEngine) -> Engines:
    return Engines(story=story, image=FakeImageEngine(), tts=FakeTTSEngine())
