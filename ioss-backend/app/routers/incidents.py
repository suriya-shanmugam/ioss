import asyncio
from collections.abc import AsyncIterator
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from opentelemetry import trace

from app.auth import get_current_user
from app.config import settings
from app.events.dispatcher import compare_stream_ids
from app.models import (
    AuthenticatedUser,
    IncidentDetail,
    IncidentListResponse,
)
from app.repositories.incidents import get_incident_detail, list_incidents
from app.tracing_utils import traced

router = APIRouter(prefix="/incidents", tags=["Incidents"])
tracer = trace.get_tracer(__name__)


async def _stream_events(
    request: Request,
    *,
    last_event_id: str | None,
) -> AsyncIterator[str]:
    dispatcher = getattr(request.app.state, "incident_event_dispatcher", None)
    sse_manager = getattr(request.app.state, "incident_event_sse_manager", None)
    if dispatcher is None or sse_manager is None:
        raise HTTPException(status_code=503, detail="Incident event stream is unavailable")

    if last_event_id:
        earliest_stream_id = dispatcher.get_earliest_stream_id()
        if earliest_stream_id is not None:
            try:
                if compare_stream_ids(last_event_id, earliest_stream_id) < 0:
                    yield sse_manager.format_reset_required("cursor_trimmed")
                    return
            except ValueError:
                yield sse_manager.format_reset_required("invalid_cursor")
                return

        replay_events = dispatcher.replay_from(
            last_event_id,
            count=settings.SSE_REPLAY_MAX_EVENTS,
        )
        for stream_event in replay_events:
            yield sse_manager.format_stream_event(stream_event)

    client_id, client = sse_manager.add_client()
    try:
        while True:
            if client.closed.is_set() and client.queue.empty():
                break

            if await request.is_disconnected():
                break

            try:
                stream_event = await asyncio.wait_for(
                    client.queue.get(),
                    timeout=settings.SSE_HEARTBEAT_SECONDS,
                )
            except TimeoutError:
                yield sse_manager.format_heartbeat()
                continue

            if stream_event is None:
                if client.closed.is_set() and client.queue.empty():
                    break
                continue

            yield sse_manager.format_stream_event(stream_event)
    finally:
        sse_manager.remove_client(client_id)


@router.get("", response_model=IncidentListResponse)
@traced(
    "list_incident_records",
    attrs={
        "status": ("incident.filter_status", lambda value: value or ""),
        "limit": "incident.limit",
        "next_token": ("incident.has_next_token", bool),
    },
)
def list_incident_records(
    current_user: AuthenticatedUser = Depends(get_current_user),
    status: Optional[str] = Query(
        None,
        description="Filter by status (new/analyzing/executing/verifying/resolved/escalated/failed). Enables sorting.",
    ),
    limit: int = Query(10, le=50),
    next_token: Optional[str] = None,
):
    try:
        _ = current_user
        return list_incidents(status=status, limit=limit, next_token=next_token)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/events")
async def stream_incident_events(
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
):
    _ = current_user
    return StreamingResponse(
        _stream_events(request, last_event_id=last_event_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/{incident_id}", response_model=IncidentDetail)
@traced(
    "get_incident_records_detail",
    attrs={"incident_id": "incident.id"},
    result_attrs=lambda result: {
        "incident.found": True,
        "incident.status": result.status.value,
    },
)
def get_incident_records_detail(
    incident_id: str, current_user: AuthenticatedUser = Depends(get_current_user)
):
    _ = current_user
    span = trace.get_current_span()
    item = get_incident_detail(incident_id)
    if not item:
        span.set_attribute("incident.found", False)
        raise HTTPException(status_code=404, detail="Incident not found")
    return item
