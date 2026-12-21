"""Books, their pages and the files of the pages."""

import re
import threading
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field, StringConstraints

from ehon.api import AppState, get_state
from ehon.api.routes_reading import dictionary_paths
from ehon.export.pdf import BookNotReadyError, build_book_pdf
from ehon.pipeline.book import MAX_PAGES, MIN_PAGES, generate_book, resume_book
from ehon.pipeline.page import RegenerateTarget, regenerate_page
from ehon.pipeline.progress import PLAN_STAGE, EventFn
from ehon.reading.pipeline import generate_reading
from ehon.schemas import DEFAULT_PAGE_COUNT, AgeRange, ArtStyle, Aspect, Book, BookSummary, Page

router = APIRouter()

State = Annotated[AppState, Depends(get_state)]
# The only files of a book folder that are served: pictures, audio and the reference picture.
FILE_NAME_PATTERN = re.compile(r"page_\d{3,}(?:\.png|_text\.png|\.wav)|reference\.png")

# Left out of the name of a downloaded file: path separators, characters Windows
# does not allow and control characters.
_UNSAFE_FILE_NAME_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]')

# Two requests must not both start making the pages of the same book.
_generate_lock = threading.Lock()


class CreateBookRequest(BaseModel):
    request_text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    age_range: AgeRange = "3-5"
    art_style: ArtStyle = "watercolor"
    narration: bool = True
    # strict: 3.5 or "5" is not a page count.
    page_count: Annotated[int, Field(strict=True, ge=MIN_PAGES, le=MAX_PAGES)] = DEFAULT_PAGE_COUNT
    aspect: Aspect = "landscape"


class EditBookRequest(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class EditPageRequest(BaseModel):
    text: str


class RegenerateRequest(BaseModel):
    target: RegenerateTarget


class JobResponse(BaseModel):
    job_id: str


def _book(state: AppState, book_id: str) -> Book:
    book = state.store.get(book_id)
    if book is None:
        raise HTTPException(status_code=404, detail="book not found")
    return book


def _page(book: Book, index: int) -> Page:
    page = next((p for p in book.pages if p.index == index), None)
    if page is None:
        raise HTTPException(status_code=404, detail="page not found")
    return page


@router.post("/books", status_code=201)
def create_book(body: CreateBookRequest, state: State) -> Book:
    book = state.store.create(body.request_text, body.age_range, body.art_style, body.narration)
    book.page_count = body.page_count
    book.aspect = body.aspect
    state.store.save_book(book)
    return book


@router.get("/books")
def list_books(state: State) -> list[BookSummary]:
    return [BookSummary.from_book(book) for book in state.store.list()]


@router.get("/books/{book_id}")
def get_book(book_id: str, state: State) -> Book:
    return _book(state, book_id)


@router.patch("/books/{book_id}")
def edit_book(book_id: str, body: EditBookRequest, state: State) -> Book:
    """Change the title of a book. Nothing else of the book, its pages or files changes.

    The title is saved as it is given, without making it kana. 409 while a job of
    one of its pages is left: the job would save its own copy of book.json over it.
    page_lock is held until book.json is written, so no job is submitted in between.
    """
    with state.page_lock:
        book = _book(state, book_id)
        if any(key[0] == book_id for key in state.page_jobs):
            raise HTTPException(status_code=409, detail="book is being generated")
        book.title = body.title
        state.store.save_book(book)
    return book


@router.delete("/books/{book_id}", status_code=204)
def delete_book(book_id: str, state: State) -> Response:
    """Remove a book and its files. 409 while a job of one of its pages is left.

    _generate_lock keeps the pages from being started, and page_lock keeps a
    job from being counted or a page from being edited, until the folder is gone.
    """
    with _generate_lock, state.page_lock:
        _book(state, book_id)
        if any(key[0] == book_id for key in state.page_jobs):
            raise HTTPException(status_code=409, detail="book is being generated")
        state.store.delete(book_id)
    return Response(status_code=204)


@router.post("/books/{book_id}/generate", status_code=202)
def generate(book_id: str, state: State) -> JobResponse:
    """Queue the job that makes every page of the book (generate_book).

    Its ``page_count`` pages are saved as pending right away, so the book shows
    them while the job waits. 409 when the book already has pages or a job of
    one of its pages is left. A job canceled while it waits saves its pages as
    "canceled" at "plan".
    """
    with _generate_lock:
        book = _book(state, book_id)
        with state.page_lock:
            busy = any(key[0] == book_id for key in state.page_jobs)
        if book.pages or busy:
            raise HTTPException(status_code=409, detail="book already has pages")
        indexes = range(1, book.page_count + 1)
        # Counted before the pending pages are saved, so a PATCH never sees them without the job.
        for index in indexes:
            state.start_page_job(book_id, index)
        try:
            for index in indexes:
                state.store.save_page(book_id, Page(index=index, narration=book.narration))
        except BaseException:
            for index in indexes:
                state.end_page_job(book_id, index)
            raise

    stop = threading.Event()

    def job(emit: EventFn) -> None:
        try:
            generate_book(
                book_id, store=state.store, engines=state.engines, on_event=emit, stop=stop
            )
        finally:
            for index in indexes:
                state.end_page_job(book_id, index)

    def skip() -> None:
        try:
            for index in indexes:
                state.store.save_page(
                    book_id,
                    Page(
                        index=index,
                        narration=book.narration,
                        status="canceled",
                        failed_stage=PLAN_STAGE,
                    ),
                )
        finally:
            for index in indexes:
                state.end_page_job(book_id, index)

    return JobResponse(job_id=state.jobs.submit(job, stop=stop, on_skip=skip))


@router.post("/books/{book_id}/resume", status_code=202)
def resume(book_id: str, state: State) -> JobResponse:
    """Queue the job that makes the "canceled" pages from where they stopped (resume_book).

    409 when the book has no "canceled" page or a job of one of those pages is
    left. A job canceled while it waits leaves the pages as they are.
    """
    with _generate_lock:
        book = _book(state, book_id)
        with state.page_lock:
            indexes = [page.index for page in book.pages if page.status == "canceled"]
            busy = any(state.page_jobs[(book_id, index)] > 0 for index in indexes)
            if busy or not indexes:
                raise HTTPException(status_code=409, detail="book has no page to resume")
            for index in indexes:
                state.page_jobs[(book_id, index)] += 1

    def end() -> None:
        for index in indexes:
            state.end_page_job(book_id, index)

    stop = threading.Event()

    def job(emit: EventFn) -> None:
        try:
            resume_book(book_id, store=state.store, engines=state.engines, on_event=emit, stop=stop)
        finally:
            end()

    return JobResponse(job_id=state.jobs.submit(job, stop=stop, on_skip=end))


@router.patch("/books/{book_id}/pages/{index}")
def edit_page(book_id: str, index: int, body: EditPageRequest, state: State) -> Page:
    """Change the text and make its reading again. The picture and the audio stay.

    409 while a job of the page is queued or running: the job would save its own
    copy of the page over the edit. The saved status is not used for this, so a
    page left "running" by a server that stopped can still be edited.
    """
    # Held until the page is saved, so no job of the page is submitted in between.
    with state.page_lock:
        if state.page_jobs[(book_id, index)] > 0:
            raise HTTPException(status_code=409, detail="page is being generated")
        book = _book(state, book_id)
        page = _page(book, index)
        result = generate_reading(body.text, dictionary_paths(state, book_id))
        page.text = body.text
        page.reading = result.reading
        page.ruby = result.ruby
        page.warnings = result.warnings
        state.store.save_page(book_id, page)
    return page


@router.post("/books/{book_id}/pages/{index}/regenerate", status_code=202)
def regenerate(book_id: str, index: int, body: RegenerateRequest, state: State) -> JobResponse:
    """Queue the job that makes part of a page again (regenerate_page).

    A job canceled while it waits leaves the page as it is.
    """
    _page(_book(state, book_id), index)
    state.start_page_job(book_id, index)
    stop = threading.Event()

    def end() -> None:
        state.end_page_job(book_id, index)

    def job(emit: EventFn) -> None:
        try:
            regenerate_page(
                book_id,
                index,
                body.target,
                store=state.store,
                engines=state.engines,
                on_event=emit,
                stop=stop,
            )
        finally:
            end()

    return JobResponse(job_id=state.jobs.submit(job, stop=stop, on_skip=end))


@router.get("/books/{book_id}/files/{name}")
def get_file(book_id: str, name: str, state: State) -> FileResponse:
    if not FILE_NAME_PATTERN.fullmatch(name):
        raise HTTPException(status_code=404, detail="file not found")
    path = state.store.book_dir(_book(state, book_id).id) / name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="file not found")
    # A page made again keeps its file names, so the browser must not reuse an old copy.
    return FileResponse(path, headers={"Cache-Control": "no-cache"})


def _pdf_disposition(book: Book) -> str:
    """attachment with an ASCII name for old clients and the title for the others."""
    title = _UNSAFE_FILE_NAME_CHARS.sub("", book.title or book.request_text).strip() or (
        f"ehon-{book.id}"
    )
    return f"attachment; filename=\"ehon-{book.id}.pdf\"; filename*=UTF-8''{quote(title)}.pdf"


@router.get("/books/{book_id}/pdf")
def get_pdf(book_id: str, state: State) -> Response:
    """A PDF of the book: a cover, then every page's picture with text.

    409 when the book has no pages, a page that is not done or has no picture
    with text, or a job of one of its pages is left. page_lock is held while the
    book is read and the PDF is made: a job is counted under it before it starts,
    so no job writes a picture while the PDF reads it.
    """
    with state.page_lock:
        book = _book(state, book_id)
        if any(key[0] == book_id for key in state.page_jobs):
            raise HTTPException(status_code=409, detail="book is being generated")
        try:
            pdf = build_book_pdf(book, state.store.book_dir(book.id))
        except BookNotReadyError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    return Response(
        pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": _pdf_disposition(book), "Cache-Control": "no-store"},
    )
