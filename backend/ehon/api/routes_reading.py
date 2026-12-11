"""Reading preview and the two dictionaries: the app's and each book's."""

import os
import tempfile
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, TypeAdapter

from ehon.api import AppState, get_state
from ehon.reading.dictionary import DictionaryEntry
from ehon.reading.pipeline import ReadingResult, generate_reading

router = APIRouter()

DICTIONARY_FILE = "dictionary.json"

State = Annotated[AppState, Depends(get_state)]
_ENTRIES = TypeAdapter(list[DictionaryEntry])


class PreviewRequest(BaseModel):
    text: str


def app_dictionary_path(state: AppState) -> Path:
    """data/dictionary.json, used for every book."""
    return state.settings.data_dir / DICTIONARY_FILE


def book_dictionary_path(state: AppState, book_id: str) -> Path:
    """data/books/<id>/dictionary.json. Raises 404 when the book does not exist."""
    if state.store.get(book_id) is None:
        raise HTTPException(status_code=404, detail="book not found")
    return state.store.book_dir(book_id) / DICTIONARY_FILE


def dictionary_paths(state: AppState, book_id: str | None = None) -> list[Path]:
    """The dictionary files that exist, the app's first so the book's overrides it."""
    paths = [app_dictionary_path(state)]
    if book_id is not None:
        paths.append(book_dictionary_path(state, book_id))
    return [path for path in paths if path.is_file()]


def read_entries(path: Path) -> list[DictionaryEntry]:
    """The entries of a dictionary file; none when it does not exist."""
    if not path.is_file():
        return []
    return _ENTRIES.validate_json(path.read_bytes())


def write_entries(path: Path, entries: list[DictionaryEntry]) -> None:
    """Replace a dictionary file, so readers never see a half written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = _ENTRIES.dump_json(entries, indent=2).decode("utf-8")
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


@router.post("/reading/preview")
def preview_reading(body: PreviewRequest, state: State) -> ReadingResult:
    return generate_reading(body.text, dictionary_paths(state))


@router.get("/dictionary")
def get_app_dictionary(state: State) -> list[DictionaryEntry]:
    return read_entries(app_dictionary_path(state))


@router.put("/dictionary")
def put_app_dictionary(entries: list[DictionaryEntry], state: State) -> list[DictionaryEntry]:
    write_entries(app_dictionary_path(state), entries)
    return entries


@router.get("/books/{book_id}/dictionary")
def get_book_dictionary(book_id: str, state: State) -> list[DictionaryEntry]:
    return read_entries(book_dictionary_path(state, book_id))


@router.put("/books/{book_id}/dictionary")
def put_book_dictionary(
    book_id: str, entries: list[DictionaryEntry], state: State
) -> list[DictionaryEntry]:
    write_entries(book_dictionary_path(state, book_id), entries)
    return entries
