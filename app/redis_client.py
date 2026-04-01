import redis

from app.config import settings

_redis: redis.Redis | None = None

COUNTER_KEY = "url_shortener:seq"
CACHE_PREFIX = "url_shortener:cache:"
HITS_ZSET = "url_shortener:hits"


def get_redis() -> redis.Redis:
    if _redis is None:
        raise RuntimeError("Redis not initialized")
    return _redis


def init_redis() -> None:
    global _redis
    _redis = redis.from_url(settings.redis_url, decode_responses=True)


def shutdown_redis() -> None:
    global _redis
    if _redis is not None:
        _redis.close()
        _redis = None


def ping() -> bool:
    return bool(get_redis().ping())


def next_id() -> int:
    return int(get_redis().incr(COUNTER_KEY))


def cache_get(short_id: str) -> str | None:
    return get_redis().get(CACHE_PREFIX + short_id)


def cache_set(short_id: str, long_url: str) -> None:
    get_redis().setex(
        CACHE_PREFIX + short_id,
        settings.cache_ttl_seconds,
        long_url,
    )


def cache_refresh_ttl(short_id: str) -> None:
    key = CACHE_PREFIX + short_id
    r = get_redis()
    if r.exists(key):
        r.expire(key, settings.cache_ttl_seconds)


def record_hit(short_id: str) -> None:
    get_redis().zincrby(HITS_ZSET, 1, short_id)


def top_hits(limit: int) -> list[tuple[str, int]]:
    rows = get_redis().zrevrange(HITS_ZSET, 0, limit - 1, withscores=True)
    return [(str(m), int(s)) for m, s in rows]
