import asyncio
import threading
import time
from pathlib import Path

import pytest

from ehon.models.factory import Engines
from ehon.models.fakes import FakeImageEngine, FakeStoryEngine, FakeTTSEngine
from ehon.pipeline.jobs import JobManager, JobNotCancelable, JobStatus
from ehon.pipeline.page import generate_page
from ehon.pipeline.progress import EventFn, ProgressEvent
from ehon.storage.books import BookStore

TIMEOUT = 5.0


def collect(manager: JobManager, job_id: str) -> list[ProgressEvent]:
    async def read() -> list[ProgressEvent]:
        return [event async for event in manager.events(job_id)]

    return asyncio.run(asyncio.wait_for(read(), TIMEOUT))


def wait_for_status(manager: JobManager, job_id: str, status: JobStatus) -> None:
    deadline = time.monotonic() + TIMEOUT
    while manager.status(job_id) != status:
        if time.monotonic() > deadline:
            raise AssertionError(f"job {job_id} is {manager.status(job_id)}, not {status}")
        time.sleep(0.01)


def event(stage: str, overall: int) -> ProgressEvent:
    return ProgressEvent.model_validate(
        {"stage": stage, "label": stage, "stage_percent": overall, "overall_percent": overall}
    )


def test_job_runs_and_sends_events_until_done() -> None:
    manager = JobManager()

    def job(emit: EventFn) -> None:
        emit(event("image", 30))
        emit(event("image", 60))

    job_id = manager.submit(job)
    events = collect(manager, job_id)

    assert [e.stage for e in events] == ["image", "image", "done"]
    assert events[-1].overall_percent == 100
    assert manager.status(job_id) == "done"


def test_second_job_waits_in_the_queue() -> None:
    manager = JobManager()
    release = threading.Event()
    started = threading.Event()
    order: list[str] = []

    def first(emit: EventFn) -> None:
        started.set()
        assert release.wait(TIMEOUT)
        order.append("first")

    def second(emit: EventFn) -> None:
        order.append("second")

    first_id = manager.submit(first)
    assert started.wait(TIMEOUT)
    second_id = manager.submit(second)

    assert manager.status(first_id) == "running"
    assert manager.status(second_id) == "queued"
    release.set()
    collect(manager, second_id)
    assert order == ["first", "second"]
    assert manager.status(first_id) == "done"


def test_failed_job_sends_failed() -> None:
    manager = JobManager()

    def job(emit: EventFn) -> None:
        emit(event("image", 40))
        raise RuntimeError("out of memory")

    job_id = manager.submit(job)
    events = collect(manager, job_id)

    assert events[-1].stage == "failed"
    assert events[-1].message == "out of memory"
    # The percent does not go back on failure.
    assert events[-1].overall_percent == 40
    assert manager.status(job_id) == "failed"


def test_a_failed_job_does_not_stop_the_next_one() -> None:
    manager = JobManager()

    def broken(emit: EventFn) -> None:
        raise RuntimeError("broken")

    broken_id = manager.submit(broken)
    next_id = manager.submit(lambda emit: None)

    assert collect(manager, next_id)[-1].stage == "done"
    assert manager.status(broken_id) == "failed"


def test_events_after_the_job_ended_are_replayed() -> None:
    manager = JobManager()
    job_id = manager.submit(lambda emit: emit(event("story", 10)))
    wait_for_status(manager, job_id, "done")

    events = collect(manager, job_id)

    assert [e.stage for e in events] == ["story", "done"]


def test_two_readers_get_the_same_events() -> None:
    manager = JobManager()
    release = threading.Event()

    def job(emit: EventFn) -> None:
        emit(event("story", 10))
        assert release.wait(TIMEOUT)
        emit(event("image", 50))

    job_id = manager.submit(job)

    async def read_both() -> tuple[list[ProgressEvent], list[ProgressEvent]]:
        async def read() -> list[ProgressEvent]:
            return [e async for e in manager.events(job_id)]

        tasks = (asyncio.create_task(read()), asyncio.create_task(read()))
        await asyncio.sleep(0.05)
        release.set()
        return await asyncio.gather(*tasks)

    first, second = asyncio.run(asyncio.wait_for(read_both(), TIMEOUT))

    assert first == second
    assert [e.stage for e in first] == ["story", "image", "done"]


def test_unknown_job() -> None:
    manager = JobManager()

    with pytest.raises(KeyError):
        manager.status("nope")
    with pytest.raises(KeyError):
        collect(manager, "nope")


def test_page_generation_as_a_job(tmp_path: Path) -> None:
    manager = JobManager()
    store = BookStore(tmp_path)
    book = store.create("キツネの えほん")
    engines = Engines(story=FakeStoryEngine(), image=FakeImageEngine(), tts=FakeTTSEngine())

    job_id = manager.submit(
        lambda emit: generate_page(book.id, 1, store=store, engines=engines, on_event=emit)
    )
    events = collect(manager, job_id)

    assert [e.stage for e in events].count("done") == 1
    assert events[-1].overall_percent == 100
    overall = [e.overall_percent for e in events]
    assert overall == sorted(overall)
    assert store.page_path(book.id, 1, "audio").is_file()


# Canceling


def test_a_queued_job_canceled_is_never_run() -> None:
    manager = JobManager()
    release = threading.Event()
    started = threading.Event()
    skipped: list[str] = []
    ran: list[str] = []

    def first(emit: EventFn) -> None:
        started.set()
        assert release.wait(TIMEOUT)

    manager.submit(first)
    assert started.wait(TIMEOUT)
    queued_id = manager.submit(
        lambda emit: ran.append("queued"),
        stop=threading.Event(),
        on_skip=lambda: skipped.append("queued"),
    )
    next_id = manager.submit(lambda emit: ran.append("next"))

    manager.cancel(queued_id)

    assert manager.status(queued_id) == "canceled"
    assert [e.stage for e in collect(manager, queued_id)] == ["canceled"]
    assert skipped == ["queued"]
    release.set()
    assert collect(manager, next_id)[-1].stage == "done"
    assert ran == ["next"]


def test_a_running_job_stops_when_it_sees_stop() -> None:
    manager = JobManager()
    stop = threading.Event()
    started = threading.Event()

    def job(emit: EventFn) -> None:
        emit(event("image", 30))
        started.set()
        assert stop.wait(TIMEOUT)
        raise RuntimeError("stopped")

    job_id = manager.submit(job, stop=stop, on_skip=lambda: pytest.fail("not queued"))
    assert started.wait(TIMEOUT)
    manager.cancel(job_id)
    events = collect(manager, job_id)

    assert [e.stage for e in events] == ["image", "canceled"]
    assert events[-1].label == "やめました"
    assert events[-1].overall_percent == 30
    assert manager.status(job_id) == "canceled"


def test_a_job_that_sends_its_own_canceled_event_keeps_it() -> None:
    manager = JobManager()
    stop = threading.Event()
    started = threading.Event()

    def job(emit: EventFn) -> None:
        started.set()
        assert stop.wait(TIMEOUT)
        emit(event("canceled", 10).model_copy(update={"message": "image: "}))
        raise RuntimeError("stopped")

    job_id = manager.submit(job, stop=stop)
    assert started.wait(TIMEOUT)
    manager.cancel(job_id)

    events = collect(manager, job_id)
    assert [(e.stage, e.message) for e in events] == [("canceled", "image: ")]


def test_a_job_without_stop_cannot_be_canceled() -> None:
    manager = JobManager()
    release = threading.Event()
    job_id = manager.submit(lambda emit: release.wait(TIMEOUT))

    with pytest.raises(JobNotCancelable):
        manager.cancel(job_id)
    release.set()
    assert collect(manager, job_id)[-1].stage == "done"


def test_an_ended_job_cannot_be_canceled() -> None:
    manager = JobManager()
    job_id = manager.submit(lambda emit: None, stop=threading.Event())
    wait_for_status(manager, job_id, "done")

    with pytest.raises(JobNotCancelable):
        manager.cancel(job_id)


def test_cancel_unknown_job() -> None:
    with pytest.raises(KeyError):
        JobManager().cancel("nope")
