"""Make one page in the order story, reading, image, textlayer, tts.

Before the first page of a book made one page at a time, the "plan" stage decides
the plan of the book and draws the reference picture of the main character
(pipeline/book.py). generate_book in pipeline/book.py makes every page of a book
with the same stages, one stage at a time over all the pages.
The page is saved after every stage, so a stage can be made again without the
stages before it. A failed stage is tried once more; when it fails again, the
page is saved with status "failed" and the name of the stage.

A job can be stopped through a ``stop`` event: it is checked before each stage
and at each progress report of a stage, and Canceled is raised when it is set.
A page stopped before its last stage is saved with status "canceled" and the
first stage it did not finish.
"""

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from ehon.config import Settings
from ehon.models.age_rules import AGE_RULES, count_chars
from ehon.models.factory import Engines, get_engines
from ehon.pipeline.book import needs_plan, plan_book
from ehon.pipeline.progress import (
    PLAN_STAGE,
    SCENE_STAGE,
    STAGES,
    EventFn,
    ProgressTracker,
    Stage,
)
from ehon.reading.kana import HIRAGANA_AGES, KANA_AGES, has_kanji, space_words, to_kana
from ehon.reading.pipeline import generate_reading
from ehon.schemas import Book, Page
from ehon.storage.books import BookStore
from ehon.textlayer.render import render_text_layer

logger = logging.getLogger(__name__)

RegenerateTarget = Literal["image", "image_prompt", "text", "audio", "all"]

# One try and one retry.
MAX_ATTEMPTS = 2
REGENERATE_STAGES: dict[RegenerateTarget, tuple[Stage, ...]] = {
    "image": ("image", "textlayer"),
    # The image prompt is written again from the synopsis line and the text, which stays.
    "image_prompt": (SCENE_STAGE, "image", "textlayer"),
    "text": ("textlayer",),
    "audio": ("tts",),
    "all": STAGES,
}
# Stages whose engine loads a model, shown as "loading" until it reports progress.
# "plan" loads models too, but keeps its own label for the whole stage.
_MODEL_STAGES: frozenset[Stage] = frozenset({"story", SCENE_STAGE, "image", "tts"})


class StageError(RuntimeError):
    """A stage failed twice. ``stage`` is its name."""

    def __init__(self, stage: Stage, cause: BaseException) -> None:
        super().__init__(f"{stage} stage failed: {cause}")
        self.stage = stage


class Canceled(Exception):
    """The job was stopped before ``stage`` was finished."""

    def __init__(self, stage: Stage) -> None:
        super().__init__(f"canceled before {stage} was finished")
        self.stage = stage


def check_stop(stop: threading.Event | None, stage: Stage) -> None:
    """Raise Canceled when ``stop`` is set."""
    if stop is not None and stop.is_set():
        raise Canceled(stage)


def page_seed(book_id: str, index: int) -> int:
    """Seed of a page's picture, different from the reference picture's int(book_id, 16)."""
    return int(book_id, 16) + index + 1


Progress = Callable[[int, int], None]


def attempt_stage[T](
    tracker: ProgressTracker,
    stage: Stage,
    step: Callable[[Progress], T],
    *,
    page: int | None = None,
    loading: bool = False,
    stop: threading.Event | None = None,
) -> T:
    """Run ``step`` of ``stage``, once more when it fails, reporting its progress.

    ``page`` is the page given to the tracker. With ``loading``, each try first
    shows that the model of the stage is being loaded. Raises StageError when
    both tries fail, and Canceled, without trying again, when ``stop`` is set
    before the stage or at one of its progress reports.
    """

    def on_progress(done: int, total: int) -> None:
        check_stop(stop, stage)
        tracker.update(stage, done, total, page)

    for attempt in range(1, MAX_ATTEMPTS + 1):
        check_stop(stop, stage)
        tracker.start(stage, page)
        if loading:
            tracker.loading(stage, page)
        try:
            result = step(on_progress)
        except Canceled:
            raise
        except Exception as error:
            if stop is not None and stop.is_set():
                # The stage may have failed because it was stopped, as by a library
                # that wraps the error of a progress report.
                raise Canceled(stage) from error
            if attempt < MAX_ATTEMPTS:
                logger.warning("%s stage failed, trying once more: %s", stage, error)
                continue
            logger.exception("%s stage failed twice", stage)
            raise StageError(stage, error) from error
        tracker.finish(stage, page)
        return result
    raise AssertionError("unreachable")


@dataclass
class PageRun:
    """The stages of one page, saved after each of them."""

    store: BookStore
    engines: Engines
    book: Book
    page: Page
    tracker: ProgressTracker
    stop: threading.Event | None = None

    def save(self) -> None:
        self.store.save_page(self.book.id, self.page)

    def run_stage(self, stage: Stage, show_loading: bool = True) -> None:
        """Run ``stage``, once more when it fails, and save the page.

        When it fails twice, the page is saved as failed and StageError is raised.
        ``show_loading`` shows the loading of the stage's model, if it has one.
        When the job is stopped, Canceled is raised and the page is not saved:
        the caller decides its status.
        """
        step = _STAGE_FUNCTIONS[stage]
        try:
            attempt_stage(
                self.tracker,
                stage,
                lambda on_progress: step(self, on_progress),
                page=self.page.index,
                loading=show_loading and stage in _MODEL_STAGES,
                stop=self.stop,
            )
        except StageError:
            self.page.status = "failed"
            self.page.failed_stage = stage
            self.save()
            raise
        self.save()

    def cancel(self, stage: Stage) -> None:
        """Save the page as stopped before ``stage`` was finished."""
        self.page.status = "canceled"
        self.page.failed_stage = stage
        self.save()

    def run(self, stages: tuple[Stage, ...]) -> Page:
        self.page.status = "running"
        self.page.failed_stage = None
        self.save()
        for stage in stages:
            try:
                self.run_stage(stage)
            except StageError as error:
                self.tracker.failed(error.stage, str(error.__cause__))
                raise
            except Canceled as canceled:
                self.cancel(stopped_stage(canceled.stage, stages))
                self.tracker.canceled(canceled.stage)
                raise
        self.page.status = "done"
        self.save()
        self.tracker.done()
        return self.page


def stopped_stage(stage: Stage, stages: tuple[Stage, ...]) -> Stage:
    """The stage a page stopped at ``stage`` of ``stages`` is saved with.

    A picture made again to fit the text and stopped in the plan is saved as stopped
    at "scene": resume_stages takes a page stopped at "plan" with a text and an image
    prompt for one whose picture is made again with its image prompt, so it would
    skip the image prompt and draw the old one. The plan is made again either way
    when the book needs one (resume_book). Used for the pages stopped together too
    (pipeline/book.py), with the stages each had left.
    """
    if stage == PLAN_STAGE and SCENE_STAGE in stages:
        return SCENE_STAGE
    return stage


def _plan(run: PageRun, on_progress: Progress) -> None:
    plan_book(run.store, run.engines, run.book, on_progress)


def _story(run: PageRun, on_progress: Progress) -> None:
    earlier = [p for p in run.book.pages if p.index < run.page.index]
    book = run.book.model_copy(update={"pages": earlier})
    draft = run.engines.story.write_page(book, run.page.index, on_progress)
    run.page.text = draft.text
    run.page.image_prompt = draft.image_prompt


def _scene(run: PageRun, on_progress: Progress) -> None:
    """Write the image prompt of the page again from its synopsis line and its text."""
    earlier = [p for p in run.book.pages if p.index < run.page.index]
    book = run.book.model_copy(update={"pages": [*earlier, run.page]})
    run.page.image_prompt = run.engines.story.write_image_prompt(book, run.page.index, on_progress)


KANJI_LEFT_WARNING = "かなにできない漢字が本文に残っています。本文を書き直してください。"


def kana_too_long_warning(chars: int, max_chars: int) -> str:
    """Warning for a page text that is longer than ``max_chars`` once turned into kana."""
    return f"かなにすると本文が{chars}文字あり、上限の{max_chars}文字を超えています"


def too_long_warning(chars: int, max_chars: int) -> str:
    """Warning for a page text of 6 years and up that is longer than ``max_chars``."""
    return f"本文が{chars}文字あり、上限の{max_chars}文字を超えています"


def _reading(run: PageRun, on_progress: Progress) -> None:
    """Make the reading and the furigana of the page.

    For 0 to 5 years, the text is written in kana with the furigana first and the
    reading is made again from it, so the saved ruby is empty. The warnings of both
    readings are kept, because a reading guessed for the first one is now the text.
    A text longer than the length limit only gets a warning. For 0 to 5 years it is
    counted on the kana text.
    """
    age_range = run.book.age_range
    max_chars = AGE_RULES[age_range].max_chars
    result = generate_reading(run.page.text)
    warnings = list(result.warnings)
    if age_range in KANA_AGES:
        text = to_kana(space_words(run.page.text), result.ruby, age_range in HIRAGANA_AGES)
        result = generate_reading(text)
        run.page.text = text
        warnings += result.warnings
        if has_kanji(text):
            warnings.append(KANJI_LEFT_WARNING)
        chars = count_chars(text)
        if chars > max_chars:
            warnings.append(kana_too_long_warning(chars, max_chars))
    else:
        chars = count_chars(run.page.text)
        if chars > max_chars:
            warnings.append(too_long_warning(chars, max_chars))
    run.page.reading = result.reading
    run.page.ruby = result.ruby
    run.page.warnings = list(dict.fromkeys(warnings))


def _image(run: PageRun, on_progress: Progress) -> None:
    book, page = run.book, run.page
    out = run.store.page_path(book.id, page.index, "image")
    reference = None
    if book.reference_image is not None:
        reference = run.store.book_dir(book.id) / book.reference_image
    run.engines.image.generate(
        page.image_prompt,
        book.art_style,
        reference,
        out,
        page_seed(book.id, page.index),
        on_progress,
        book.aspect,
    )
    page.image = out.name


def _textlayer(run: PageRun, on_progress: Progress) -> None:
    book, page = run.book, run.page
    if page.image is None:
        raise ValueError(f"page {page.index} has no picture to put text on")
    out = run.store.page_path(book.id, page.index, "image_with_text")
    render_text_layer(run.store.book_dir(book.id) / page.image, page.text, page.ruby, out)
    page.image_with_text = out.name


def _tts(run: PageRun, on_progress: Progress) -> None:
    book, page = run.book, run.page
    out = run.store.page_path(book.id, page.index, "audio")
    run.engines.tts.synthesize(page.reading, out, on_progress)
    page.audio = out.name
    page.tts_engine = run.engines.tts.name
    # A page without narration gets it once its audio is made ("audio" regeneration).
    page.narration = True


_STAGE_FUNCTIONS: dict[Stage, Callable[[PageRun, Progress], None]] = {
    "plan": _plan,
    "story": _story,
    "reading": _reading,
    SCENE_STAGE: _scene,
    "image": _image,
    "textlayer": _textlayer,
    "tts": _tts,
}


def _with_plan(book: Book, stages: tuple[Stage, ...]) -> tuple[Stage, ...]:
    """Put "plan" first when a picture is drawn and the book has no reference picture yet."""
    if "image" in stages and needs_plan(book):
        return (PLAN_STAGE, *stages)
    return stages


def stages_for(stages: tuple[Stage, ...], narration: bool) -> tuple[Stage, ...]:
    """Leave out tts when the page is not read aloud."""
    return stages if narration else tuple(s for s in stages if s != "tts")


def defaults(store: BookStore | None, engines: Engines | None) -> tuple[BookStore, Engines]:
    settings = Settings()
    return (
        store if store is not None else BookStore(settings.data_dir),
        engines if engines is not None else get_engines(settings),
    )


def load_book(store: BookStore, book_id: str) -> Book:
    book = store.get(book_id)
    if book is None:
        raise KeyError(f"book {book_id!r} does not exist")
    return book


def generate_page(
    book_id: str,
    index: int,
    *,
    narration: bool | None = None,
    store: BookStore | None = None,
    engines: Engines | None = None,
    on_event: EventFn | None = None,
) -> Page:
    """Make page ``index`` of a saved book from its story to its audio.

    The book is planned first when it has no reference picture yet.

    ``narration`` comes from the book when None. Without narration the tts stage
    is skipped, the speech engine is not used and ``audio`` is None.
    Raises StageError when a stage fails twice.
    """
    store, engines = defaults(store, engines)
    book = load_book(store, book_id)
    if narration is None:
        narration = book.narration
    page = Page(index=index, narration=narration)
    stages = _with_plan(book, stages_for(STAGES, narration))
    run = PageRun(store, engines, book, page, ProgressTracker(stages, on_event))
    return run.run(stages)


def _effective_target(page: Page, target: RegenerateTarget) -> RegenerateTarget:
    """``all`` when the page has nothing to make ``target`` from, else ``target``.

    A page whose story stage failed has no text and no image prompt, so every
    target makes it from its story. A page without an image prompt has its
    picture made from its story too.
    """
    if not page.text.strip():
        return "all"
    if target == "image" and not page.image_prompt.strip():
        return "all"
    return target


def regenerate_page(
    book_id: str,
    index: int,
    target: RegenerateTarget,
    *,
    store: BookStore | None = None,
    engines: Engines | None = None,
    on_event: EventFn | None = None,
    stop: threading.Event | None = None,
) -> Page:
    """Make part of a saved page again.

    ``image`` makes the picture and the text layer, ``image_prompt`` the image
    prompt (from the synopsis line and the text, which stays), the picture and
    the text layer, ``text`` only the text layer, ``audio`` only the audio and
    ``all`` every stage. Files of the other stages are left as they are.
    Raises StageError when a stage fails twice.

    ``audio`` also adds audio to a page without narration: when the audio is
    made, the page's ``narration`` becomes true; when it fails, it stays false.
    ``all`` on a page without narration skips the audio. The book's
    ``narration`` is not changed.

    A page without text, or ``image`` on a page without an image prompt, is made
    with every stage (_effective_target). ``audio`` then still adds the audio to a
    page without narration.

    When ``stop`` is set, the page is saved as "canceled" with the first stage it
    did not finish, and Canceled is raised.
    """
    store, engines = defaults(store, engines)
    book = load_book(store, book_id)
    page = next((p for p in book.pages if p.index == index), None)
    if page is None:
        raise KeyError(f"book {book_id!r} has no page {index}")
    stages = REGENERATE_STAGES[_effective_target(page, target)]
    if target != "audio":
        stages = stages_for(stages, page.narration)
    stages = _with_plan(book, stages)
    run = PageRun(store, engines, book, page, ProgressTracker(stages, on_event), stop)
    return run.run(stages)
