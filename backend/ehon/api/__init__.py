"""HTTP API of the generation server."""

import threading
from collections import Counter
from dataclasses import dataclass, field

from fastapi import Request

from ehon.config import Settings
from ehon.models.factory import Engines
from ehon.pipeline.jobs import JobManager
from ehon.storage.books import BookStore

PageKey = tuple[str, int]


@dataclass(frozen=True)
class AppState:
    """What every route uses: settings, saved books, engines and the job queue.

    ``page_jobs`` counts the queued or running jobs of each page (book id, index).
    A job keeps its own copy of the page and saves it whole after each stage, so
    a page with a job left must not be edited. ``plan_jobs`` gives the id of the
    queued or running job that makes the plan of a draft, by book id. Hold
    ``page_lock`` to read or change ``page_jobs`` and ``plan_jobs``.
    """

    settings: Settings
    store: BookStore
    engines: Engines
    jobs: JobManager
    page_lock: threading.Lock = field(default_factory=threading.Lock)
    page_jobs: Counter[PageKey] = field(default_factory=Counter)
    plan_jobs: dict[str, str] = field(default_factory=dict)

    def start_page_job(self, book_id: str, index: int) -> None:
        """Count one more job of the page. Call it before the job is submitted."""
        with self.page_lock:
            self.page_jobs[(book_id, index)] += 1

    def end_page_job(self, book_id: str, index: int) -> None:
        """Count one job of the page less. Call it when the job ends, failed or not."""
        with self.page_lock:
            key = (book_id, index)
            self.page_jobs[key] -= 1
            if self.page_jobs[key] <= 0:
                del self.page_jobs[key]

    def end_plan_job(self, book_id: str, index: int) -> None:
        """End the job of the plan of a draft, counted at ``index`` of page_jobs."""
        with self.page_lock:
            self.plan_jobs.pop(book_id, None)
            key = (book_id, index)
            self.page_jobs[key] -= 1
            if self.page_jobs[key] <= 0:
                del self.page_jobs[key]


def get_state(request: Request) -> AppState:
    """The AppState of the app that got ``request``."""
    state: AppState = request.app.state.ehon
    return state
