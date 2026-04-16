import os
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.events.dispatcher import IncidentEventDispatcher
from app.events.sse_manager import SSEConnectionManager
from app.logging_setup import configure_logging
from app.profiling import setup_profiling
from app.routers import alerts, incidents, seed, teams, users
from app.tracing import setup_tracing
from app.workers.incident_event_logger import log_stream_event

configure_logging()


def _env_flag(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.lower() in {"1", "true", "yes", "on"}


def start_incident_event_dispatcher() -> None:
    if not settings.REDIS_URL:
        return

    dispatcher = IncidentEventDispatcher(config=settings)
    sse_manager = SSEConnectionManager(config=settings)
    logging_listener_id = dispatcher.add_listener(log_stream_event)
    sse_listener_id = dispatcher.add_listener(sse_manager.broadcast_stream_event)
    dispatcher.start()
    app.state.incident_event_dispatcher = dispatcher
    app.state.incident_event_sse_manager = sse_manager
    app.state.incident_event_logging_listener_id = logging_listener_id
    app.state.incident_event_sse_listener_id = sse_listener_id


def stop_incident_event_dispatcher() -> None:
    dispatcher = getattr(app.state, "incident_event_dispatcher", None)
    logging_listener_id = getattr(app.state, "incident_event_logging_listener_id", None)
    sse_listener_id = getattr(app.state, "incident_event_sse_listener_id", None)

    if dispatcher is None:
        return

    if logging_listener_id is not None:
        dispatcher.remove_listener(logging_listener_id)
    if sse_listener_id is not None:
        dispatcher.remove_listener(sse_listener_id)
    dispatcher.stop()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    start_incident_event_dispatcher()
    try:
        yield
    finally:
        stop_incident_event_dispatcher()


app = FastAPI(
    title="Incident Manager Modular API",
    root_path=settings.ROOT_PATH,
    lifespan=lifespan,
)
setup_tracing(app)
setup_profiling()

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register Routers
app.include_router(alerts.router)
app.include_router(incidents.router)
app.include_router(seed.router)
app.include_router(teams.router)
app.include_router(users.router)


@app.get("/")
def health_check():
    return {"status": "ok", "service": "Incident Manager"}


if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=_env_flag("UVICORN_RELOAD", False),
        workers=int(os.getenv("UVICORN_WORKERS", "2")),
    )
