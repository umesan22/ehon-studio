"""Plan a book before its first page, and the limits of a book.

The plan (title, main character, synopsis) is saved in book.json, and the
reference picture of the main character is drawn once. Every page is drawn with
that picture, so the main character looks the same across the pages.
"""

from ehon.models.base import ProgressFn
from ehon.models.factory import Engines
from ehon.schemas import Book
from ehon.storage.books import REFERENCE_IMAGE, BookStore

MAX_PAGES = 12
PLAN_UNITS = 20
REFERENCE_UNITS = 80


def reference_seed(book_id: str) -> int:
    """Seed of the reference picture. Each page uses a different one (page_seed)."""
    return int(book_id, 16)


def needs_plan(book: Book) -> bool:
    return book.reference_image is None


def plan_book(store: BookStore, engines: Engines, book: Book, on_progress: ProgressFn) -> None:
    """Decide the plan of ``book``, draw its reference picture and save both in book.json.

    Progress is reported in PLAN_UNITS + REFERENCE_UNITS units.
    """
    total = PLAN_UNITS + REFERENCE_UNITS
    plan = engines.story.plan_book(book.request_text, book.age_range)
    book.title = plan.title
    book.character_sheet = plan.character_sheet
    book.synopsis = plan.synopsis
    store.save_book(book)
    on_progress(PLAN_UNITS, total)

    def on_step(done: int, steps: int) -> None:
        if steps > 0:
            on_progress(PLAN_UNITS + REFERENCE_UNITS * min(done, steps) // steps, total)

    out = store.book_dir(book.id) / REFERENCE_IMAGE
    engines.image.generate(
        plan.reference_prompt, book.art_style, None, out, reference_seed(book.id), on_step
    )
    book.reference_image = out.name
    store.save_book(book)
    on_progress(total, total)
