"""Testes unitários sem subir a app HTTP."""

from __future__ import annotations

import pytest

from app.main import _is_reasonable_url


@pytest.mark.parametrize(
    ("url", "ok"),
    [
        ("https://example.com/path", True),
        ("http://localhost:8080", True),
        ("https://a.b.co", True),
        ("ftp://example.com", False),
        ("https://", False),
        ("not-a-url", False),
        ("", False),
    ],
)
def test_is_reasonable_url(url: str, ok: bool) -> None:
    assert _is_reasonable_url(url) is ok
