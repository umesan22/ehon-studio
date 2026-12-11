"""Store each book as a folder of JSON, images and audio under data/books/<id>/."""

import builtins
import json
import logging
import os
import re
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Literal

from ehon.schemas import AgeRange, ArtStyle, Book, Page

logger = logging.getLogger(__name__)

PageFileKind = Literal["json", "image", "image_with_text", "audio"]

BOOK_FILE = "book.json"
REFERENCE_IMAGE = "reference.png"

_PAGE_SUFFIXES: dict[str, str] = {
    "json": ".json",
    "image": ".png",
    "image_with_text": "_text.png",
    "audio": ".wav",
}
_BOOK_ID_PATTERN = re.compile(r"^[0-9a-f]{8}$")
_PAGE_JSON_PATTERN = re.compile(r"^page_(\d{3,})\.json$")


def new_book_id() -> str:
    """Return the first 8 characters of a uuid4."""
    return uuid.uuid4().hex[:8]


def page_file_name(index: int, kind: PageFileKind) -> str:
    """Return e.g. page_001.png for index 1 and kind "image"."""
    if index < 1:
        raise ValueError(f"page index must be 1 or more: {index}")
    return f"page_{index:03d}{_PAGE_SUFFIXES[kind]}"


def _write_json_atomic(path: Path, data: str) -> None:
    # Write to a temp file and rename so readers never see a half written file.
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


class BookStore:
    """Save and load books under <data_dir>/books/."""

    def __init__(self, data_dir: Path) -> None:
        self.root = Path(data_dir) / "books"

    def book_dir(self, book_id: str) -> Path:
        """Return the folder of a book. Raises ValueError for a malformed id."""
        if not _BOOK_ID_PATTERN.fullmatch(book_id):
            raise ValueError(f"invalid book id: {book_id!r}")
        return self.root / book_id

    def page_path(self, book_id: str, index: int, kind: PageFileKind) -> Path:
        """Return the path of a page file such as page_001_text.png."""
        return self.book_dir(book_id) / page_file_name(index, kind)

    def create(
        self,
        request_text: str,
        age_range: AgeRange = "3-5",
        art_style: ArtStyle = "watercolor",
        narration: bool = True,
    ) -> Book:
        """Create a new book folder with book.json and return the book."""
        self.root.mkdir(parents=True, exist_ok=True)
        while True:
            book_id = new_book_id()
            try:
                self.book_dir(book_id).mkdir()
            except FileExistsError:
                continue
            break
        book = Book(
            id=book_id,
            request_text=request_text,
            age_range=age_range,
            art_style=art_style,
            narration=narration,
        )
        self.save_book(book)
        return book

    def get(self, book_id: str) -> Book | None:
        """Load a book with its pages, or None if it does not exist."""
        try:
            folder = self.book_dir(book_id)
        except ValueError:
            return None
        book_file = folder / BOOK_FILE
        if not book_file.is_file():
            return None
        data = json.loads(book_file.read_text(encoding="utf-8"))
        data["pages"] = [
            json.loads(path.read_text(encoding="utf-8")) for path in self._page_files(folder)
        ]
        return Book.model_validate(data)

    def list(self) -> builtins.list[Book]:
        """Return all books, newest first."""
        if not self.root.is_dir():
            return []
        books: builtins.list[Book] = []
        for folder in self.root.iterdir():
            if not folder.is_dir():
                continue
            try:
                book = self.get(folder.name)
            except (ValueError, TypeError) as exc:
                # ValueError covers JSONDecodeError, UnicodeDecodeError and
                # pydantic's ValidationError; TypeError covers a non-object book.json.
                # One broken book must not hide the others.
                logger.warning("skipping unreadable book %s: %s", folder.name, exc)
                continue
            if book is not None:
                books.append(book)
        return sorted(books, key=lambda b: b.created_at, reverse=True)

    def delete(self, book_id: str) -> bool:
        """Remove the folder of a book. False when there is no such book."""
        try:
            folder = self.book_dir(book_id)
        except ValueError:
            return False
        if not folder.is_dir():
            return False
        # Move it aside first so readers never see a half removed book. The new
        # name does not match a book id, so get() and list() ignore it.
        trash = self.root / f".deleted-{book_id}-{uuid.uuid4().hex}"
        folder.rename(trash)
        shutil.rmtree(trash)
        return True

    def save_book(self, book: Book) -> None:
        """Write book.json only. Pages are written by save_page."""
        folder = self.book_dir(book.id)
        folder.mkdir(parents=True, exist_ok=True)
        _write_json_atomic(
            folder / BOOK_FILE,
            book.model_dump_json(exclude={"pages"}, indent=2),
        )

    def save_page(self, book_id: str, page: Page) -> None:
        """Write page_NNN.json for one page."""
        path = self.page_path(book_id, page.index, "json")
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_json_atomic(path, page.model_dump_json(indent=2))

    @staticmethod
    def _page_files(folder: Path) -> builtins.list[Path]:
        matches = [
            (int(m.group(1)), path)
            for path in folder.iterdir()
            if (m := _PAGE_JSON_PATTERN.fullmatch(path.name))
        ]
        return [path for _, path in sorted(matches)]
