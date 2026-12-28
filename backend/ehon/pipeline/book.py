"""Plan a book, make all its pages together, and the limits of a book.

The plan (title, main character, synopsis) is saved in book.json, and the
reference picture of the main character is drawn once. Every page is drawn with
that picture, so the main character looks the same across the pages.

generate_book makes every page of a new book one stage at a time: the text of
all the pages, then their readings, the pictures, the text layers and the
audio. Each model is then loaded once for the whole book. resume_book makes the
pages of a book that was stopped the same way, from the stage each page was
stopped at.
"""

import re
import threading

from ehon.models import prompts
from ehon.models.base import BookPlan, ProgressFn
from ehon.models.factory import Engines
from ehon.pipeline.progress import (
    PLAN_STAGE,
    SCENE_STAGE,
    STAGE_ORDER,
    STAGES,
    EventFn,
    ProgressTracker,
    Stage,
)
from ehon.reading.kana import kana_lines, kana_text
from ehon.schemas import AgeRange, Book, Page
from ehon.storage.books import REFERENCE_IMAGE, BookStore

MIN_PAGES = 3
MAX_PAGES = 12
PLAN_UNITS = 20
REFERENCE_UNITS = 80


def reference_seed(book_id: str) -> int:
    """Seed of the reference picture. Each page uses a different one (page_seed)."""
    return int(book_id, 16)


def needs_plan(book: Book) -> bool:
    return book.reference_image is None


def kana_plan(plan: BookPlan, age_range: AgeRange) -> BookPlan:
    """``plan`` with its title, character name and synopsis in kana for 0 to 5 years.

    The character sheet is "name: look"; only the name is changed, because the look
    is English. The page number at the start of each synopsis line is kept.
    """
    name, colon, look = plan.character_sheet.partition(": ")
    sheet = f"{kana_text(name, age_range)}{colon}{look}" if colon else plan.character_sheet
    return plan.model_copy(
        update={
            "title": kana_text(plan.title, age_range),
            "character_sheet": sheet,
            "synopsis": kana_lines(plan.synopsis, age_range),
        }
    )


def split_character(character_sheet: str) -> tuple[str, str]:
    """The name and the look of a character sheet "name: look".

    A sheet without ": " is all look, with no name.
    """
    name, colon, look = character_sheet.partition(": ")
    if not colon:
        return "", character_sheet.strip()
    return name.strip(), look.strip()


def with_character_name(character_sheet: str, name: str) -> str:
    """``character_sheet`` with its name changed to ``name``. The look stays."""
    _, look = split_character(character_sheet)
    return f"{name}: {look}"


def synopsis_lines(synopsis: str) -> list[str]:
    """The lines of a synopsis saved as "N. ..." lines, without their page numbers."""
    return [re.sub(r"^\d+\.\s?", "", line) for line in synopsis.split("\n")] if synopsis else []


def join_synopsis(lines: list[str]) -> str:
    """A synopsis of "N. ..." lines, one for each of ``lines``."""
    return "\n".join(f"{i}. {line}" for i, line in enumerate(lines, 1))


def plan_needed(book: Book) -> bool:
    """Whether the plan stage has something to decide: a synopsis, a title, a look or a name.

    The name is missing only in a sheet "name: look" with an empty name, such as
    one whose name was cleared on the draft. A sheet without ": " has no name to
    decide.
    """
    name, look = split_character(book.character_sheet)
    no_name = ": " in book.character_sheet and not name
    return not book.synopsis.strip() or not book.title.strip() or not look or no_name


def plan_story(
    store: BookStore, engines: Engines, book: Book, on_progress: ProgressFn | None = None
) -> BookPlan:
    """Decide the plan of ``book`` for its ``page_count`` pages and save it in book.json.

    The reference picture is not drawn (draw_reference). Nothing is saved when
    ``on_progress`` raises.
    """
    plan = engines.story.plan_book(book.request_text, book.age_range, book.page_count, on_progress)
    plan = kana_plan(plan, book.age_range)
    book.title = plan.title
    book.character_sheet = plan.character_sheet
    book.synopsis = plan.synopsis
    store.save_book(book)
    return plan


def make_plan(
    store: BookStore, engines: Engines, book: Book, on_progress: ProgressFn | None = None
) -> BookPlan:
    """The plan of ``book``, decided by the model only for what it does not have yet.

    A book without a synopsis is planned whole (plan_story). A book with a synopsis,
    such as one checked or written before its pages were made, keeps it as it is,
    and its title, character name and look when they are not empty. The model
    decides the others (plan_from_synopsis); only what it decides is made kana for
    0 to 5 years. A book that has them all is not given to the model.
    The plan is saved in book.json, except when ``on_progress`` raises.
    """
    if not book.synopsis.strip():
        return plan_story(store, engines, book, on_progress)
    if plan_needed(book):
        name, look = split_character(book.character_sheet)
        plan = engines.story.plan_from_synopsis(
            book.synopsis, book.age_range, book.title, name, on_progress
        )
        model_name, model_look = split_character(plan.character_sheet)
        book.title = book.title or kana_text(plan.title, book.age_range)
        name = name or kana_text(model_name, book.age_range)
        book.character_sheet = f"{name}: {look or model_look}"
        store.save_book(book)
    elif on_progress is not None:
        on_progress(1, 1)
    return BookPlan(
        title=book.title,
        character_sheet=book.character_sheet,
        synopsis=book.synopsis,
        reference_prompt=prompts.reference_prompt(book.character_sheet),
    )


def plan_draft(
    book_id: str,
    *,
    store: BookStore | None = None,
    engines: Engines | None = None,
    on_event: EventFn | None = None,
    stop: threading.Event | None = None,
) -> Book:
    """Make the title, the main character and the synopsis of a draft book, all again.

    Only the "plan" stage runs (plan_story). Nothing is saved when it fails or
    ``stop`` is set: a "failed" or "canceled" event is sent and StageError or
    Canceled is raised.

    Raises ValueError when the book is not a draft or has pages.
    """
    from ehon.pipeline.page import Canceled, StageError, attempt_stage, defaults, load_book

    store, engines = defaults(store, engines)
    book = load_book(store, book_id)
    if not book.draft or book.pages:
        raise ValueError(f"book {book_id!r} is not a draft")
    tracker = ProgressTracker((PLAN_STAGE,), on_event)
    try:
        attempt_stage(
            tracker,
            PLAN_STAGE,
            lambda on_progress: plan_story(store, engines, book, on_progress),
            stop=stop,
        )
    except Canceled as canceled:
        tracker.canceled(canceled.stage)
        raise
    except StageError as error:
        tracker.failed(error.stage, str(error.__cause__))
        raise
    tracker.done()
    return book


def draw_reference(
    store: BookStore, engines: Engines, book: Book, prompt: str, on_progress: ProgressFn
) -> None:
    """Draw the reference picture of the main character and save its name in book.json."""
    out = store.book_dir(book.id) / REFERENCE_IMAGE
    engines.image.generate(
        prompt, book.art_style, None, out, reference_seed(book.id), on_progress, book.aspect
    )
    book.reference_image = out.name
    store.save_book(book)


def plan_book(store: BookStore, engines: Engines, book: Book, on_progress: ProgressFn) -> None:
    """Decide the plan of ``book``, draw its reference picture and save both in book.json.

    Used when a page is made by itself. The plan is made by make_plan, so a book
    that has a plan already, such as one whose reference picture failed in
    generate_book, keeps it: only the reference picture is drawn, from the
    character sheet, so the plan stays in line with the pages already written.
    Progress is reported in PLAN_UNITS + REFERENCE_UNITS units.
    """
    total = PLAN_UNITS + REFERENCE_UNITS

    def on_text(done: int, units: int) -> None:
        # Within PLAN_UNITS, so the progress does not go back at on_progress(PLAN_UNITS).
        on_progress(PLAN_UNITS * min(done, units) // units if units > 0 else 0, total)

    prompt = make_plan(store, engines, book, on_text).reference_prompt
    on_progress(PLAN_UNITS, total)

    def on_step(done: int, steps: int) -> None:
        if steps > 0:
            on_progress(PLAN_UNITS + REFERENCE_UNITS * min(done, steps) // steps, total)

    draw_reference(store, engines, book, prompt, on_step)
    on_progress(total, total)


def generate_book(
    book_id: str,
    *,
    store: BookStore | None = None,
    engines: Engines | None = None,
    on_event: EventFn | None = None,
    stop: threading.Event | None = None,
) -> Book:
    """Make every page of a saved book, one stage at a time over all the pages.

    The order is plan (make_plan), then the story of every page from the first one, their
    readings, the reference picture and the pictures of every page, their text
    layers and, for a book read aloud, their audio. ``page_count`` pages are
    saved as pending first, and each page is saved after each of its stages.

    A stage that fails twice makes its page "failed"; the other stages of that
    page are skipped and the other pages go on. When the plan fails, every page
    fails at "plan". When the reference picture fails, every page that is left
    fails at "image". The job ends with a "done" event when at least one page is
    done; otherwise a "failed" event is sent and StageError is raised.

    When ``stop`` is set, every page that is not failed is saved as "done" if all
    its stages are finished, else as "canceled" with the first stage it did not
    finish ("plan" when the plan was not finished). A "canceled" event is sent and
    Canceled is raised.

    Raises ValueError when the book has a page that is not pending.
    """
    from ehon.pipeline.page import defaults, load_book, stages_for

    store, engines = defaults(store, engines)
    book = load_book(store, book_id)
    if any(page.status != "pending" for page in book.pages):
        raise ValueError(f"book {book_id!r} already has pages")
    book.pages = [Page(index=i, narration=book.narration) for i in range(1, book.page_count + 1)]
    for page in book.pages:
        store.save_page(book.id, page)
    page_stages = stages_for(STAGES, book.narration)
    return _make_pages(
        store,
        engines,
        book,
        {page.index: page_stages for page in book.pages},
        plan_first=True,
        on_event=on_event,
        stop=stop,
    )


def resume_stages(page: Page) -> tuple[Stage, ...]:
    """The stages of a "canceled" page, from the one it was stopped at to the last.

    A page stopped at "plan" starts from "story", or from "image" when it has a
    text and an image prompt already, as a page whose picture was being made
    again: its text, maybe edited, is kept. The audio is left out of a page
    without narration, unless the page was stopped while its audio was made.
    A page stopped at "scene" writes its image prompt again before its picture.
    """
    stopped = page.failed_stage
    if stopped == PLAN_STAGE and page.text.strip() and page.image_prompt.strip():
        stopped = "image"
    if stopped == SCENE_STAGE:
        stages: tuple[Stage, ...] = (SCENE_STAGE, *STAGES[STAGES.index("image") :])
    else:
        first = STAGES.index(stopped) if stopped in STAGES else 0
        stages = STAGES[first:]
    if not page.narration and stopped != "tts":
        stages = tuple(s for s in stages if s != "tts")
    return stages


def resume_book(
    book_id: str,
    *,
    store: BookStore | None = None,
    engines: Engines | None = None,
    on_event: EventFn | None = None,
    stop: threading.Event | None = None,
) -> Book:
    """Make the "canceled" pages of a saved book from the stage each was stopped at.

    The pages are made like in generate_book, one stage at a time over all the
    pages, each from its own stage (resume_stages) to the last one. The book is
    planned first (make_plan) when its plan is not finished, and the reference picture is drawn at
    the start of the "image" stage when it is missing. Failures and ``stop`` are
    handled like in generate_book. The other pages are not changed.

    Raises ValueError when the book has no "canceled" page.
    """
    from ehon.pipeline.page import defaults, load_book

    store, engines = defaults(store, engines)
    book = load_book(store, book_id)
    pages = [page for page in book.pages if page.status == "canceled"]
    if not pages:
        raise ValueError(f"book {book_id!r} has no canceled page")
    page_stages = {page.index: resume_stages(page) for page in pages}
    # Shown as being made from the start, not only when their first stage comes.
    for page in pages:
        page.status = "running"
        page.failed_stage = None
        store.save_page(book.id, page)
    return _make_pages(
        store,
        engines,
        book,
        page_stages,
        plan_first=plan_needed(book),
        on_event=on_event,
        stop=stop,
    )


def _make_pages(
    store: BookStore,
    engines: Engines,
    book: Book,
    page_stages: dict[int, tuple[Stage, ...]],
    *,
    plan_first: bool,
    on_event: EventFn | None,
    stop: threading.Event | None,
) -> Book:
    """Run ``page_stages`` (stages of each page index) one stage at a time over the pages.

    With ``plan_first``, the book is planned before them. The reference picture is
    drawn before the first picture when the book has none.
    """
    # pipeline/page.py imports this module for the plan of a page made by itself.
    from ehon.pipeline.page import Canceled, PageRun, StageError, attempt_stage, stopped_stage

    stages = tuple(s for s in STAGE_ORDER if any(s in st for st in page_stages.values()))
    tracker = ProgressTracker(
        (PLAN_STAGE, *stages) if plan_first else stages, on_event, pages=book.page_count
    )
    runs = [
        PageRun(store, engines, book, page, tracker, stop)
        for page in book.pages
        if page.index in page_stages
    ]
    left = {run.page.index: list(page_stages[run.page.index]) for run in runs}

    def fail_all(error: StageError) -> None:
        for run in runs:
            if run.page.status != "failed":
                run.page.status = "failed"
                run.page.failed_stage = error.stage
                run.save()

    def cancel_all(stage: Stage) -> None:
        for run in runs:
            if run.page.status == "failed":
                continue
            stages_left = left[run.page.index]
            if not stages_left:
                run.page.status = "done"
                run.save()
            else:
                # A page that writes its image prompt again keeps "scene" when stopped in the plan.
                run.cancel(
                    stopped_stage(stage, tuple(stages_left))
                    if stage == PLAN_STAGE
                    else stages_left[0]
                )
        tracker.canceled(stage)

    reference_prompt = (
        prompts.reference_prompt(book.character_sheet) if book.character_sheet else ""
    )
    first_error: StageError | None = None
    try:
        if plan_first:
            try:
                plan = attempt_stage(
                    tracker,
                    PLAN_STAGE,
                    lambda on_progress: make_plan(store, engines, book, on_progress),
                    stop=stop,
                )
            except StageError as error:
                fail_all(error)
                tracker.failed(error.stage, str(error.__cause__))
                raise
            reference_prompt = plan.reference_prompt

        for stage in stages:
            todo = [
                r for r in runs if r.page.status != "failed" and left[r.page.index][:1] == [stage]
            ]
            if not todo:
                continue
            if stage == "image" and book.reference_image is None:
                try:
                    attempt_stage(
                        tracker,
                        "image",
                        lambda on_progress: draw_reference(
                            store, engines, book, reference_prompt, on_progress
                        ),
                        loading=True,
                        stop=stop,
                    )
                except StageError as error:
                    fail_all(error)
                    first_error = first_error or error
                    break
            first = True
            for run in todo:
                if run.page.status != "running":
                    run.page.status = "running"
                    run.page.failed_stage = None
                    run.save()
                try:
                    # The model of the stage is loaded once, before its first page.
                    run.run_stage(stage, show_loading=first and stage != "image")
                except StageError as error:
                    first_error = first_error or error
                else:
                    left[run.page.index].pop(0)
                first = False
    except Canceled as canceled:
        cancel_all(canceled.stage)
        raise

    for run in runs:
        if run.page.status != "failed":
            run.page.status = "done"
            run.save()
    failed = [run.page.index for run in runs if run.page.status == "failed"]
    if first_error is not None and len(failed) == len(runs):
        tracker.failed(first_error.stage, str(first_error.__cause__))
        raise first_error
    message = "、".join(f"{i}ページ目" for i in failed)
    tracker.done(f"{message}をうまく作れませんでした" if failed else "")
    return book
