"""Progress of a job as Server-Sent Events."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from ehon.api import AppState, get_state

router = APIRouter()

State = Annotated[AppState, Depends(get_state)]


@router.get("/jobs/{job_id}/events")
def job_events(job_id: str, state: State) -> StreamingResponse:
    """Every ProgressEvent of the job, one ``data:`` line each, until done or failed."""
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
