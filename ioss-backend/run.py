import os
import sys

import uvicorn


def _env_flag(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.lower() in {"1", "true", "yes", "on"}


if __name__ == "__main__":
    # This ensures the current directory is added to Python's path
    sys.path.append(os.path.dirname(os.path.abspath(__file__)))

    from app.config import settings

    # Run Uvicorn
    # "app.main:app" means:
    # Look for folder 'app', file 'main.py', object 'app'
    uvicorn.run(
        "app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=_env_flag("UVICORN_RELOAD", False),
        workers=int(os.getenv("UVICORN_WORKERS", "2")),
    )
