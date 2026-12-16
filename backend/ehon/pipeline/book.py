"""Plan a book, make all its pages together, and the limits of a book.

The plan (title, main character, synopsis) is saved in book.json, and the
reference picture of the main character is drawn once. Every page is drawn with
that picture, so the main character looks the same across the pages.

generate_book makes every page of a new book one stage at a time: the text of
all the pages, then their readings, the pictures, the text layers and the
audio. Each model is then loaded once for the whole book.
"""

from ehon.models import prompts
from ehon.models.base import BookPlan, ProgressFn
from ehon.models.factory import Engines
from ehon.pipeline.progress import PLAN_STAGE, STAGES, EventFn, ProgressTracker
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


def plan_story(store: BookStore, engines: Engines, book: Book) -> BookPlan:
    """Decide the plan of ``book`` for its ``page_count`` pages and save it in book.json.

    The reference picture is not drawn (draw_reference).
    """
    plan = engines.story.plan_book(book.request_text, book.age_range, book.page_count)
    plan = kana_plan(plan, book.age_range)
    book.title = plan.title
    book.character_sheet = plan.character_sheet
    book.synopsis = plan.synopsis
    store.save_book(book)
    return plan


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

    Used when a page is made by itself. A book that has a plan already (its
    character sheet is not empty), such as one whose reference picture failed
    in generate_book, keeps it: only the reference picture is drawn, from the
    character sheet, so the plan stays in line with the pages already written.
    Progress is reported in PLAN_UNITS + REFERENCE_UNITS units.
    """
    total = PLAN_UNITS + REFERENCE_UNITS
    if book.character_sheet:
        prompt = prompts.reference_prompt(book.character_sheet)
    else:
        prompt = plan_story(store, engines, book).reference_prompt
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
) -> Book:
    """Make every page of a saved book, one stage at a time over all the pages.

    The order is plan, then the story of every page from the first one, their
    readings, the reference picture and the pictures of every page, their text
    layers and, for a book read aloud, their audio. ``page_count`` pages are
    saved as pending first, and each page is saved after each of its stages.

    A stage that fails twice makes its page "failed"; the other stages of that
    page are skipped and the other pages go on. When the plan fails, every page
    fails at "plan". When the reference picture fails, every page that is left
    fails at "image". The job ends with a "done" event when at least one page is
    done; otherwise a "failed" event is sent and StageError is raised.

    Raises ValueError when the book has a page that is not pending.
    """
    # pipeline/page.py imports this module for the plan of a page made by itself.
    from ehon.pipeline.page import (
        PageRun,
        StageError,
        attempt_stage,
        defaults,
        load_book,
        stages_for,
    )

    store, engines = defaults(store, engines)
    book = load_book(store, book_id)
    if any(page.status != "pending" for page in book.pages):
        raise ValueError(f"book {book_id!r} already has pages")
    book.pages = [Page(index=i, narration=book.narration) for i in range(1, book.page_count + 1)]
    for page in book.pages:
        store.save_page(book.id, page)

    page_stages = stages_for(STAGES, book.narration)
    tracker = ProgressTracker((PLAN_STAGE, *page_stages), on_event, pages=book.page_count)
    runs = [PageRun(store, engines, book, page, tracker) for page in book.pages]

    def fail_all(pages: list[Page], error: StageError) -> None:
        for page in pages:
            page.status = "failed"
            page.failed_stage = error.stage
            store.save_page(book.id, page)

    try:
        plan = attempt_stage(tracker, PLAN_STAGE, lambda _: plan_story(store, engines, book))
    except StageError as error:
        fail_all(book.pages, error)
        tracker.failed(error.stage, str(error.__cause__))
        raise

    first_error: StageError | None = None
    for stage in page_stages:
        if all(page.status == "failed" for page in book.pages):
            break
        if stage == "image":
            try:
                attempt_stage(
                    tracker,
                    "image",
                    lambda on_progress: draw_reference(
                        store, engines, book, plan.reference_prompt, on_progress
                    ),
                    loading=True,
                )
            except StageError as error:
                fail_all([p for p in book.pages if p.status != "failed"], error)
                first_error = first_error or error
                break
        first = True
        for run in runs:
            if run.page.status == "failed":
                continue
            if run.page.status == "pending":
                run.page.status = "running"
                run.save()
            try:
                # The model of the stage is loaded once, before its first page.
                run.run_stage(stage, show_loading=first and stage != "image")
            except StageError as error:
                first_error = first_error or error
            first = False

    for page in book.pages:
        if page.status != "failed":
            page.status = "done"
            store.save_page(book.id, page)
    failed = [page.index for page in book.pages if page.status == "failed"]
    if first_error is not None and len(failed) == len(book.pages):
        tracker.failed(first_error.stage, str(first_error.__cause__))
        raise first_error
    message = "、".join(f"{i}ページ目" for i in failed)
    tracker.done(f"{message}をうまく作れませんでした" if failed else "")
    return book
