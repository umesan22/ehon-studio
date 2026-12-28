"""Common shapes of the story, image and speech engines."""

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel

from ehon.schemas import AgeRange, ArtStyle, Aspect, Book

ProgressFn = Callable[[int, int], None]
"""Progress callback: (finished count, total count)."""


class BookPlan(BaseModel):
    """The plan of a whole book made before writing pages."""

    title: str
    character_sheet: str
    synopsis: str
    reference_prompt: str


class PageDraft(BaseModel):
    """The text and the illustration prompt of one page."""

    text: str
    image_prompt: str


class StoryEngine(Protocol):
    """Writes the plan and the pages of a book."""

    def plan_book(
        self,
        request_text: str,
        age_range: AgeRange,
        page_count: int,
        on_progress: ProgressFn | None = None,
    ) -> BookPlan:
        """Decide the title, the main character and one synopsis line per page.

        An exception raised by ``on_progress`` is not caught: it stops the plan.
        """
        ...

    def plan_from_synopsis(
        self,
        synopsis: str,
        age_range: AgeRange,
        title: str,
        name: str,
        on_progress: ProgressFn | None = None,
    ) -> BookPlan:
        """Decide the title and the main character of a book whose synopsis is given.

        ``synopsis`` is one "N. ..." line per page and is returned as it is. A
        ``title`` or ``name`` that is not empty is used as it is. An exception
        raised by ``on_progress`` is not caught: it stops the plan.
        """
        ...

    def write_page(
        self, book: Book, page_index: int, on_progress: ProgressFn | None
    ) -> PageDraft: ...

    def write_image_prompt(
        self, book: Book, page_index: int, on_progress: ProgressFn | None
    ) -> str:
        """Write only the image prompt of page ``page_index``, which is in ``book.pages``.

        It follows the synopsis line of the page and the page's text as it is now.
        """
        ...


class ImageEngine(Protocol):
    """Draws one illustration."""

    def generate(
        self,
        prompt: str,
        style: ArtStyle,
        reference: Path | None,
        out: Path,
        seed: int,
        on_step: ProgressFn | None,
        aspect: Aspect,
    ) -> Path: ...


class TTSEngine(Protocol):
    """Reads a kana reading aloud into a wav file."""

    name: str

    def is_available(self) -> bool: ...

    def synthesize(self, reading: str, out: Path, on_progress: ProgressFn | None) -> Path: ...
