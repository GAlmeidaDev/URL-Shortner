"""Testes de API com Redis/Cassandra simulados (ver conftest)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


def test_health_ok(client: TestClient) -> None:
    r = client.get("/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert data["redis"] is True
    assert data["cassandra"] is True


def test_create_short_url(client: TestClient) -> None:
    r = client.post("/urls", json={"url": "https://example.com/foo"})
    assert r.status_code == 200
    body = r.json()
    assert "short_id" in body
    assert body["long_url"] == "https://example.com/foo"
    assert body["short_url"].endswith("/" + body["short_id"])


def test_create_rejects_bad_scheme(client: TestClient) -> None:
    r = client.post("/urls", json={"url": "ftp://example.com/x"})
    assert r.status_code == 422  # Pydantic HttpUrl


def test_resolve_redirect_cache_hit(client: TestClient) -> None:
    create = client.post("/urls", json={"url": "https://example.com/bar"})
    sid = create.json()["short_id"]
    r = client.get(f"/{sid}", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "https://example.com/bar"


def test_resolve_404_unknown(client: TestClient) -> None:
    r = client.get("/unknownidzzzz", follow_redirects=False)
    assert r.status_code == 404


def test_reserved_short_id_paths(client: TestClient) -> None:
    # Rotas reservadas em resolve(); /docs e /openapi.json são da própria FastAPI.
    for path in ("urls", "static", "stats"):
        r = client.get(f"/{path}", follow_redirects=False)
        assert r.status_code == 404, path


def test_stats_top_after_hits(client: TestClient) -> None:
    client.post("/urls", json={"url": "https://a.com"})
    c2 = client.post("/urls", json={"url": "https://b.com"})
    sid_b = c2.json()["short_id"]
    client.get(f"/{sid_b}", follow_redirects=False)
    client.get(f"/{sid_b}", follow_redirects=False)

    r = client.get("/stats/top?limit=10")
    assert r.status_code == 200
    items = r.json()["items"]
    assert len(items) >= 1
    by_id = {x["short_id"]: x for x in items}
    assert by_id[sid_b]["hits"] >= 2
