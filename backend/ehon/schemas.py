"""Data structures for books and pages."""

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field

AgeRange = Literal["0-2", "3-5", "6-8", "9-11", "12+"]
ArtStyle = Literal["watercolor", "crayon", "colored_pencil", "paper_cutout", "anime", "oil"]
PageStatus = Literal["pending", "running", "done", "failed", "canceled"]
Aspect = Literal["landscape", "portrait"]
IMAGE_SIZES: dict[Aspect, tuple[int, int]] = {"landscape": (1024, 768), "portrait": (768, 1024)}
DEFAULT_PAGE_COUNT = 5


class Ruby(BaseModel):
    """Furigana for one word shown above the text."""

    surface: str
    kana: str


class Page(BaseModel):
    """One page of a book. File fields hold names inside the book folder."""

    index: int = Field(ge=1)
    text: str = ""
    reading: str = ""
    ruby: list[Ruby] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    image_prompt: str = ""
    image: str | None = None
    image_with_text: str | None = None
    narration: bool = True
    audio: str | None = None
    tts_engine: str | None = None
    status: PageStatus = "pending"
    # The pipeline stage that failed, such as "image", when status is "failed", or the
    # first stage that was not finished when status is "canceled".
    failed_stage: str | None = None


def _now() -> datetime:
    return datetime.now(UTC)


class Book(BaseModel):
    """A picture book and its pages."""

    id: str
    request_text: str
    age_range: AgeRange = "3-5"
    art_style: ArtStyle = "watercolor"
    narration: bool = True
    # Pages the book is made with. A book saved before it was added keeps its pages as they are.
    page_count: int = DEFAULT_PAGE_COUNT
    # A book saved before it was added is landscape, the only aspect it could have.
    aspect: Aspect = "landscape"
    title: str = ""
    character_sheet: str = ""
    synopsis: str = ""
    reference_image: str | None = None
    # True while the synopsis is checked before the pages are made. A book saved
    # before it was added is not.
    draft: bool = False
    created_at: datetime = Field(default_factory=_now)
    pages: list[Page] = Field(default_factory=list)


BookStatus = Literal["draft", "making", "done", "failed", "canceled"]


class BookSummary(BaseModel):
    """What the list of books shows of one book, without the contents of its pages."""

    id: str
    title: str
    request_text: str
    age_range: AgeRange
    art_style: ArtStyle
    # Pages that are saved, not Book.page_count.
    page_count: int
    cover: str | None
    status: BookStatus
    created_at: datetime

    @classmethod
    def from_book(cls, book: Book) -> "BookSummary":
        first = min(book.pages, key=lambda p: p.index, default=None)
        cover = (first.image_with_text or first.image) if first is not None else None
        statuses = {page.status for page in book.pages}
        status: BookStatus
        if book.draft and not book.pages:
            status = "draft"
        elif not statuses or statuses & {"pending", "running"}:
            status = "making"
        elif "canceled" in statuses:
            status = "canceled"
        elif "failed" in statuses:
            status = "failed"
        else:
            status = "done"
        return cls(
            id=book.id,
            title=book.title,
            request_text=book.request_text,
            age_range=book.age_range,
            art_style=book.art_style,
            page_count=len(book.pages),
            cover=cover,
            status=status,
            created_at=book.created_at,
        )
