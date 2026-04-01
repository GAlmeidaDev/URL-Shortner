"""
Integração real contra uma API já em execução (ex.: docker compose).

  RUN_INTEGRATION=1 pytest tests/test_integration.py -v

Opcional: INTEGRATION_BASE_URL=http://127.0.0.1:8000
"""

from __future__ import annotations

import os

import httpx
import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_INTEGRATION") != "1",
    reason="defina RUN_INTEGRATION=1 e suba a stack (nginx/api na porta 8000)",
)


@pytest.fixture(scope="module")
def http_client() -> httpx.Client:
    base = os.environ.get("INTEGRATION_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
    with httpx.Client(base_url=base, timeout=30.0) as c:
        yield c


def test_live_health(http_client: httpx.Client) -> None:
    r = http_client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body.get("redis") is True
    assert body.get("cassandra") is True


def test_live_roundtrip(http_client: httpx.Client) -> None:
    r = http_client.post("/urls", json={"url": "https://example.com/integration-test"})
    assert r.status_code == 200
    sid = r.json()["short_id"]
    redir = http_client.get(f"/{sid}", follow_redirects=False)
    assert redir.status_code == 302
    assert redir.headers.get("location") == "https://example.com/integration-test"
