"""Run generation jobs one at a time on a single worker thread.

A job is a function that takes an EventFn and reports its progress through it.
Jobs submitted while one is running wait in a queue. ``events`` gives every
event of a job, from the first one, until its ``done`` or ``failed`` event.
"""

import asyncio
import functools
import logging
import queue
import threading
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Literal

from ehon.pipeline.progress import DONE_LABEL, FAILED_LABEL, EventFn, ProgressEvent

logger = logging.getLogger(__name__)

JobStatus = Literal["queued", "running", "done", "failed"]
JobFn = Callable[[EventFn], object]
_TERMINAL_STAGES = frozenset({"done", "failed"})


@dataclass
class _Job:
    fn: JobFn
    status: JobStatus = "queued"
    events: list[ProgressEvent] = field(default_factory=list)
    # Event queues of the running events() iterators and their loops.
    listeners: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue[ProgressEvent]]] = field(
        default_factory=list
    )


class JobManager:
    """Runs submitted jobs in order on one worker thread."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, _Job] = {}
        self._queue: queue.Queue[str] = queue.Queue()
        self._worker = threading.Thread(target=self._work, name="ehon-jobs", daemon=True)
        self._worker.start()

    def submit(self, fn: JobFn) -> str:
        """Queue ``fn`` and return its job id. ``fn`` gets an EventFn to report progress."""
        job_id = uuid.uuid4().hex
        with self._lock:
            self._jobs[job_id] = _Job(fn)
        self._queue.put(job_id)
        return job_id

    def status(self, job_id: str) -> JobStatus:
        """Status of a job. Raises KeyError for an unknown id."""
        with self._lock:
            return self._jobs[job_id].status

    async def events(self, job_id: str) -> AsyncIterator[ProgressEvent]:
        """Every event of a job, past and new, ending with ``done`` or ``failed``.

        Raises KeyError for an unknown id.
        """
        loop = asyncio.get_running_loop()
        listener: asyncio.Queue[ProgressEvent] = asyncio.Queue()
        with self._lock:
            job = self._jobs[job_id]
            past = list(job.events)
            finished = job.status in ("done", "failed")
            if not finished:
                job.listeners.append((loop, listener))
        try:
            for event in past:
                yield event
            if finished:
                return
            while True:
                event = await listener.get()
                yield event
                if event.stage in _TERMINAL_STAGES:
                    return
        finally:
            with self._lock:
                if (loop, listener) in job.listeners:
                    job.listeners.remove((loop, listener))

    def _publish(self, job_id: str, event: ProgressEvent) -> None:
        with self._lock:
            job = self._jobs[job_id]
            if job.status in ("done", "failed"):
                # Nothing is sent after the last event.
                return
            job.events.append(event)
            if event.stage in _TERMINAL_STAGES:
                job.status = "done" if event.stage == "done" else "failed"
            listeners = list(job.listeners)
        for loop, listener in listeners:
            try:
                loop.call_soon_threadsafe(listener.put_nowait, event)
            except RuntimeError:
                # The listener's loop is closed; nobody reads this queue any more.
                pass

    def _last_overall(self, job_id: str) -> int:
        with self._lock:
            events = self._jobs[job_id].events
            return events[-1].overall_percent if events else 0

    def _work(self) -> None:
        while True:
            job_id = self._queue.get()
            with self._lock:
                job = self._jobs[job_id]
                job.status = "running"
            try:
                job.fn(functools.partial(self._publish, job_id))
            except Exception as error:
                logger.exception("job %s failed", job_id)
                # Ignored when the job already sent its own failed event.
                self._publish(
                    job_id,
                    ProgressEvent(
                        stage="failed",
                        label=FAILED_LABEL,
                        stage_percent=0,
                        overall_percent=self._last_overall(job_id),
                        message=str(error),
                    ),
                )
            else:
                # Ignored when the job already sent its own done event.
                self._publish(
                    job_id,
                    ProgressEvent(
                        stage="done", label=DONE_LABEL, stage_percent=100, overall_percent=100
                    ),
                )
