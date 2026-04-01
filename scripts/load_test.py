#!/usr/bin/env python3
"""
Carga sintética contra a API do encurtador (POST /urls e opcionalmente GET /{id}).

Uso:
  python scripts/load_test.py --base-url http://localhost:8000 --workers 40 --requests 500
  python scripts/load_test.py --base-url http://localhost:8000 --workers 20 --requests 200 --gets 400

Interpretação: RPS e latências dependem de CPU, rede, Docker, Cassandra/Redis e de um único
processo Uvicorn. Para “quantos usuários aguenta” em produção, use várias réplicas atrás de
um load balancer e monitore erro 5xx, filas e latência p99.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
import http.client
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    n = len(sorted_vals)
    if n == 1:
        return sorted_vals[0]
    k = (n - 1) * (p / 100.0)
    lo = int(k)
    hi = min(lo + 1, n - 1)
    w = k - lo
    return sorted_vals[lo] * (1 - w) + sorted_vals[hi] * w


def _summary(name: str, latencies_ms: list[float], errors: int) -> None:
    ok = len(latencies_ms)
    print(f"\n=== {name} ===")
    print(f"  Sucesso: {ok}  Erros: {errors}")
    if not latencies_ms:
        return
    s = sorted(latencies_ms)
    print(f"  Latência (ms)  min={s[0]:.1f}  p50={_percentile(s, 50):.1f}  p95={_percentile(s, 95):.1f}  p99={_percentile(s, 99):.1f}  max={s[-1]:.1f}")
    if ok >= 2:
        print(f"  Média (ms): {statistics.mean(latencies_ms):.1f}")


def _post_create(base: str, seq: int) -> tuple[str, float | None, str | None]:
    """Retorna (status, latency_ms, short_id ou mensagem de erro)."""
    body = json.dumps(
        {"url": f"https://example.com/load/{seq}?t={time.time_ns()}"}
    ).encode()
    req = Request(
        f"{base.rstrip('/')}/urls",
        data=body,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    t0 = time.perf_counter()
    try:
        with urlopen(req, timeout=60) as resp:
            raw = resp.read()
            dt = (time.perf_counter() - t0) * 1000
            if resp.status != 200:
                return "err", dt, f"HTTP {resp.status}"
            data = json.loads(raw.decode())
            sid = data.get("short_id")
            if not sid:
                return "err", dt, "missing short_id"
            return "ok", dt, sid
    except HTTPError as e:
        dt = (time.perf_counter() - t0) * 1000
        return "err", dt, f"HTTP {e.code}"
    except (URLError, TimeoutError, OSError, json.JSONDecodeError) as e:
        dt = (time.perf_counter() - t0) * 1000
        return "err", dt, str(e)


def _get_resolve(base: str, short_id: str) -> tuple[str, float | None, str | None]:
    """
    Só fala com a API local, sem seguir redirect para a URL longa.
    Assim o teste não depende de example.com aguentar milhares de requisições.
    """
    t0 = time.perf_counter()
    p = urlparse(base.rstrip("/"))
    if not p.scheme or not p.hostname:
        dt = (time.perf_counter() - t0) * 1000
        return "err", dt, "invalid --base-url"

    port = p.port
    if port is None:
        port = 443 if p.scheme == "https" else 80

    prefix = p.path.rstrip("/")
    path = f"{prefix}/{short_id}" if prefix else f"/{short_id}"
    if not path.startswith("/"):
        path = "/" + path

    conn: http.client.HTTPConnection | http.client.HTTPSConnection | None = None
    try:
        if p.scheme == "https":
            conn = http.client.HTTPSConnection(p.hostname, port, timeout=60)
        else:
            conn = http.client.HTTPConnection(p.hostname, port, timeout=60)
        conn.request("GET", path)
        resp = conn.getresponse()
        status = resp.status
        resp.read()
        dt = (time.perf_counter() - t0) * 1000
        if status in (301, 302, 303, 307, 308):
            return "ok", dt, None
        return "err", dt, f"HTTP {status}"
    except (TimeoutError, OSError) as e:
        dt = (time.perf_counter() - t0) * 1000
        return "err", dt, str(e)
    finally:
        if conn is not None:
            conn.close()


def main() -> int:
    p = argparse.ArgumentParser(description="Carga sintética no encurtador de URL")
    p.add_argument("--base-url", default="http://localhost:8000", help="URL base da API")
    p.add_argument("--workers", type=int, default=20, help="Concorrência (threads)")
    p.add_argument("--requests", type=int, default=200, help="Quantidade de POST /urls")
    p.add_argument(
        "--gets",
        type=int,
        default=0,
        help="Após os POSTs, quantos GET /{short_id} (amostra aleatória dos IDs criados)",
    )
    args = p.parse_args()
    base = args.base_url.rstrip("/")
    err_get = 0

    print(f"Alvo: {base}")
    print(f"POST /urls: {args.requests} requisições com {args.workers} workers")

    lat_post: list[float] = []
    err_post = 0
    ids_lock = threading.Lock()
    short_ids: list[str] = []

    t_start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {
            ex.submit(_post_create, base, i): i for i in range(args.requests)
        }
        for fut in as_completed(futs):
            status, dt, extra = fut.result()
            if status == "ok" and isinstance(dt, (int, float)) and isinstance(extra, str):
                lat_post.append(float(dt))
                with ids_lock:
                    short_ids.append(extra)
            else:
                err_post += 1

    elapsed = time.perf_counter() - t_start
    rps_post = args.requests / elapsed if elapsed > 0 else 0
    print(f"\nDuração POST: {elapsed:.2f}s  (~{rps_post:.1f} req/s brutos)")
    _summary("POST /urls", lat_post, err_post)

    if args.gets > 0 and short_ids:
        sample = random.choices(short_ids, k=args.gets)
        print(f"\nGET /{{id}}: {args.gets} requisições com {args.workers} workers")
        lat_get: list[float] = []
        t_g0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = {ex.submit(_get_resolve, base, sid): sid for sid in sample}
            for fut in as_completed(futs):
                status, dt, extra = fut.result()
                if status == "ok" and isinstance(dt, (int, float)):
                    lat_get.append(float(dt))
                else:
                    err_get += 1
        elapsed_g = time.perf_counter() - t_g0
        rps_g = args.gets / elapsed_g if elapsed_g > 0 else 0
        print(f"\nDuração GET: {elapsed_g:.2f}s  (~{rps_g:.1f} req/s brutos)")
        _summary("GET redirect", lat_get, err_get)
    elif args.gets > 0:
        print("\n(GETs ignorados: nenhum short_id criado com sucesso.)")

    return 0 if err_post == 0 and (args.gets == 0 or err_get == 0) else 1


if __name__ == "__main__":
    sys.exit(main())
