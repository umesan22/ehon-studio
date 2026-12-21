"""Progress of a job as Server-Sent Events."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response, StreamingResponse

from ehon.api import AppState, get_state
from ehon.pipeline.jobs import JobNotCancelable

router = APIRouter()

State = Annotated[AppState, Depends(get_state)]


@router.get("/jobs/{job_id}/events")
def job_events(job_id: str, state: State) -> StreamingResponse:
    """Every ProgressEvent of the job, one ``data:`` line each, until done, failed or canceled."""
    try:
        state.jobs.status(job_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="job not found") from None

    async def stream() -> AsyncIterator[str]:
        async for event in state.jobs.events(job_id):
            yield f"data: {event.model_dump_json()}\n\n"

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )


@router.post("/jobs/{job_id}/cancel", status_code=202)
def cancel_job(job_id: str, state: State) -> Response:
    """Cancel a queued or running job. Its events end with a ``canceled`` event.

    404 for an unknown job, 409 for a job that cannot be canceled, such as a
    model download, or one that has ended.
    """
    try:
        state.jobs.cancel(job_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="job not found") from None
    except JobNotCancelable:
        raise HTTPException(status_code=409, detail="job cannot be canceled") from None
    return Response(status_code=202)
