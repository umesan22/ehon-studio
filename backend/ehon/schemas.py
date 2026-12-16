"""Data structures for books and pages."""

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field

AgeRange = Literal["0-2", "3-5", "6-8", "9-11", "12+"]
ArtStyle = Literal["watercolor", "crayon", "colored_pencil", "paper_cutout", "anime", "oil"]
PageStatus = Literal["pending", "running", "done", "failed"]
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
    # The pipeline stage that failed, such as "image", when status is "failed".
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
    title: str = ""
    character_sheet: str = ""
    synopsis: str = ""
    reference_image: str | None = None
    created_at: datetime = Field(default_factory=_now)
    pages: list[Page] = Field(default_factory=list)
