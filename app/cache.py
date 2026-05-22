import hashlib
import json

import redis.asyncio as aioredis

from app.config import settings
from app.log import logger

log = logger(__name__)

_redis: aioredis.Redis | None = None


async def _get_redis() -> aioredis.Redis:
    global _redis
    if _redis is None:
        log.info("Connecting to Redis", redis_url=settings.redis_url)
        _redis = aioredis.from_url(settings.redis_url)
    return _redis


def _key(query: str) -> str:
    return "search:" + hashlib.md5(query.lower().strip().encode()).hexdigest()


async def get_cached(query: str) -> dict | None:
    if settings.cache_ttl <= 0:
        log.debug("Cache disabled (ttl=0)", query=query)
        return None
    r = await _get_redis()
    val = await r.get(_key(query))
    if val:
        data = json.loads(val)
        log.debug(
            "Cache get hit",
            query=query,
            result_count=len(data.get("results", [])),
        )
        return data
    log.debug("Cache get miss", query=query)
    return None


async def set_cached(query: str, data: dict) -> None:
    if settings.cache_ttl <= 0:
        return
    r = await _get_redis()
    await r.setex(_key(query), settings.cache_ttl, json.dumps(data))
    log.debug(
        "Cache set",
        query=query,
        ttl_seconds=settings.cache_ttl,
        result_count=len(data.get("results", [])),
    )
