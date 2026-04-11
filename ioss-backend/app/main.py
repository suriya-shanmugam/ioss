import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.logging_setup import configure_logging
from app.profiling import setup_profiling
from app.routers import alerts, incidents, seed, teams, users
from app.tracing import setup_tracing

configure_logging()

app = FastAPI(title="Incident Manager Modular API", root_path=settings.ROOT_PATH)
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
    uvicorn.run("app.main:app", host=settings.HOST, port=settings.PORT, reload=True)
