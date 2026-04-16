import faulthandler
import logging
import os
import signal
import sys
import time
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request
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
logger = logging.getLogger(__name__)


def enable_runtime_diagnostics() -> None:
    if not faulthandler.is_enabled():
        faulthandler.enable(file=sys.stderr, all_threads=True)

    try:
        faulthandler.register(signal.SIGUSR1, file=sys.stderr, all_threads=True, chain=False)
    except (RuntimeError, ValueError):
        logger.debug("faulthandler signal already registered pid=%s", os.getpid())


def log_worker_startup() -> None:
    logger.info(
        "Backend worker startup pid=%s host=%s port=%s root_path=%s redis_enabled=%s tracing_enabled=%s profiling_enabled=%s slow_request_ms=%s log_health_checks=%s",
        os.getpid(),
        settings.HOST,
        settings.PORT,
        settings.ROOT_PATH or "/",
        bool(settings.REDIS_URL),
        bool(os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")),
        bool(os.getenv("PYROSCOPE_SERVER_ADDRESS")),
        settings.SLOW_REQUEST_LOG_THRESHOLD_MS,
        settings.LOG_HEALTH_CHECKS,
    )


enable_runtime_diagnostics()
log_worker_startup()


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


@app.middleware("http")
async def log_request_timing(request: Request, call_next):
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
        logger.exception(
            "Request failed pid=%s method=%s path=%s query=%s elapsed_ms=%s",
            os.getpid(),
            request.method,
            request.url.path,
            request.url.query,
            elapsed_ms,
        )
        raise

    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    if (
        elapsed_ms >= settings.SLOW_REQUEST_LOG_THRESHOLD_MS
        or response.status_code >= 500
        or (settings.LOG_HEALTH_CHECKS and request.url.path == "/")
    ):
        logger.info(
            "Request completed pid=%s method=%s path=%s status=%s elapsed_ms=%s",
            os.getpid(),
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
        )

    return response


# Register Routers
app.include_router(alerts.router)
app.include_router(incidents.router)
app.include_router(seed.router)
app.include_router(teams.router)
app.include_router(users.router)


@app.get("/")
def health_check():
    logger.info("Health check handler pid=%s", os.getpid())
    return {"status": "ok", "service": "Incident Manager"}


if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=_env_flag("UVICORN_RELOAD", False),
        workers=int(os.getenv("UVICORN_WORKERS", "2")),
    )
