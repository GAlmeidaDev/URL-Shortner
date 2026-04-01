"""
Fixtures: Redis em memória (fakeredis) e Cassandra substituído por armazém em dict,
para a API subir sem Docker nos testes automatizados.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import fakeredis
import pytest
from fastapi.testclient import TestClient

# Armazém em memória no lugar da tabela Cassandra (por teste)
_url_store: dict[str, str] = {}


@pytest.fixture(autouse=True)
def _clear_url_store():
    _url_store.clear()
    yield
    _url_store.clear()


@pytest.fixture
def cassandra_memory(monkeypatch: pytest.MonkeyPatch):
    """Substitui init/insert/get/ping/shutdown da camada Cassandra."""
    import app.cassandra_store as cs

    def fake_init() -> None:
        m = MagicMock()
        m.execute.return_value = None
        cs._session = m

    def fake_insert(short_id: str, long_url: str) -> None:
        _url_store[short_id] = long_url

    def fake_get(short_id: str) -> str | None:
        return _url_store.get(short_id)

    def fake_ping() -> bool:
        return True

    def fake_shutdown() -> None:
        cs._session = None

    monkeypatch.setattr(cs, "init_cassandra", fake_init)
    monkeypatch.setattr(cs, "insert_url", fake_insert)
    monkeypatch.setattr(cs, "get_long_url", fake_get)
    monkeypatch.setattr(cs, "ping", fake_ping)
    monkeypatch.setattr(cs, "shutdown_cassandra", fake_shutdown)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, cassandra_memory: None) -> TestClient:
    """Cliente HTTP contra a app com Redis falso e Cassandra em memória."""

    def fake_from_url(*_args, **_kwargs):
        return fakeredis.FakeRedis(decode_responses=True)

    monkeypatch.setattr("app.redis_client.redis.from_url", fake_from_url)

    from app.main import app

    with TestClient(app, raise_server_exceptions=True) as c:
        yield c
