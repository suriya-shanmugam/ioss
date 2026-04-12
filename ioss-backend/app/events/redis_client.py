from functools import lru_cache

from redis import Redis

from app.config import settings


@lru_cache()
def get_redis_client() -> Redis:
    if not settings.REDIS_URL:
        raise ValueError("REDIS_URL is not configured")
    return Redis.from_url(settings.REDIS_URL, decode_responses=True)
