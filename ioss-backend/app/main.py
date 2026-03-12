import uvicorn
from fastapi import FastAPI
from app.routers import alerts
from app.config import settings
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(
    title="Incident Manager Modular API",
    root_path=settings.ROOT_PATH
)

app.add_middleware(
    CORSMiddleware,
    #allow_origins=settings.CORS_ORIGINS,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register Routers
app.include_router(alerts.router)


@app.get("/")
def health_check():
    return {"status": "ok", "service": "Incident Manager"}


if __name__ == "__main__":
    uvicorn.run("app.main:app", host=settings.HOST, port=settings.PORT, reload=True)
