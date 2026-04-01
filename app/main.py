import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from hashids import Hashids
from pydantic import BaseModel, HttpUrl

from app import cassandra_store, redis_client
from app.config import settings

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

hashids = Hashids(
    salt=settings.hashids_salt,
    min_length=settings.hashids_min_length,
)


def _wait_cassandra(max_attempts: int = 30, delay: float = 2.0) -> None:
    last: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            cassandra_store.init_cassandra()
            return
        except Exception as e:
            last = e
            log.warning("Cassandra not ready (%s/%s): %s", attempt, max_attempts, e)
            time.sleep(delay)
    raise RuntimeError(f"Cassandra unavailable after {max_attempts} attempts") from last


@asynccontextmanager
async def lifespan(app: FastAPI):
    redis_client.init_redis()
    try:
        _wait_cassandra()
        yield
    finally:
        cassandra_store.shutdown_cassandra()
        redis_client.shutdown_redis()


app = FastAPI(title="URL Shortener", lifespan=lifespan)

STATIC_DIR = Path(__file__).resolve().parent / "static"


class CreateUrlBody(BaseModel):
    url: HttpUrl


class CreateUrlResponse(BaseModel):
    short_id: str
    short_url: str
    long_url: str


class TopUrlRow(BaseModel):
    short_id: str
    hits: int
    long_url: str | None


class TopUrlsResponse(BaseModel):
    items: list[TopUrlRow]


def _is_reasonable_url(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


@app.get("/health")
def health():
    redis_ok = False
    cassandra_ok = False
    try:
        redis_ok = redis_client.ping()
    except Exception as e:
        log.warning("health: redis check failed: %s", e)
    try:
        cassandra_ok = cassandra_store.ping()
    except Exception as e:
        log.warning("health: cassandra check failed: %s", e)

    ok = redis_ok and cassandra_ok
    body = {
        "status": "ok" if ok else "degraded",
        "redis": redis_ok,
        "cassandra": cassandra_ok,
    }
    return JSONResponse(status_code=200 if ok else 503, content=body)


@app.get("/")
def serve_index():
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/stats/top", response_model=TopUrlsResponse)
def stats_top(limit: int = Query(default=20, ge=1, le=200)):
    """Links mais acessados (contador no Redis); útil para priorizar o que vale manter em cache."""
    rows: list[TopUrlRow] = []
    for short_id, hits in redis_client.top_hits(limit):
        long_url = redis_client.cache_get(short_id)
        if long_url is None:
            long_url = cassandra_store.get_long_url(short_id)
        rows.append(TopUrlRow(short_id=short_id, hits=hits, long_url=long_url))
    return TopUrlsResponse(items=rows)


@app.post("/urls", response_model=CreateUrlResponse)
def create_short_url(body: CreateUrlBody):
    long_url = str(body.url).rstrip("/")
    if not _is_reasonable_url(long_url):
        raise HTTPException(status_code=400, detail="URL must be http or https with a host")

    n = redis_client.next_id()
    short_id = hashids.encode(n)
    if not short_id:
        raise HTTPException(status_code=500, detail="Failed to encode id")

    cassandra_store.insert_url(short_id, long_url)
    redis_client.cache_set(short_id, long_url)

    base = settings.base_url.rstrip("/")
    return CreateUrlResponse(
        short_id=short_id,
        short_url=f"{base}/{short_id}",
        long_url=long_url,
    )


@app.get("/{short_id}")
def resolve(short_id: str):
    if short_id in ("urls", "docs", "openapi.json", "redoc", "static", "stats"):
        raise HTTPException(status_code=404, detail="Not found")

    cached = redis_client.cache_get(short_id)
    if cached:
        redis_client.record_hit(short_id)
        redis_client.cache_refresh_ttl(short_id)
        return RedirectResponse(url=cached, status_code=302)

    long_url = cassandra_store.get_long_url(short_id)
    if not long_url:
        raise HTTPException(status_code=404, detail="Short URL not found")

    redis_client.record_hit(short_id)
    redis_client.cache_set(short_id, long_url)
    return RedirectResponse(url=long_url, status_code=302)
