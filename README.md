# Encurtador de URL

Serviço de encurtamento com **Redis** (contador `INCR` + cache), **Apache Cassandra** (persistência), **Hashids** (IDs curtos) e interface web em **FastAPI**.

## Arquitetura

Visão lógica alinhada ao desenho clássico de encurtador escalável: clientes atrás de um balanceador (opcional em produção), aplicação stateless e dados em Redis + Cassandra.

No **Docker Compose** local o tráfego entra pelo **Nginx** (porta **8000**), que reparte pedidos entre duas réplicas **`api1`** e **`api2`**. A configuração está em [`nginx/nginx.conf`](nginx/nginx.conf).

### Componentes

![Arquitetura de componentes](docs/architecture.png)

### Fluxo de dados (criar e resolver)

![Fluxo de dados - sequência](docs/architecture-sequence.png)

Fontes editáveis em [`docs/architecture.mmd`](docs/architecture.mmd) e [`docs/architecture-sequence.mmd`](docs/architecture-sequence.mmd). Para regenerar os PNG (requer Node/npm):

```bash
npx --yes @mermaid-js/mermaid-cli@11.4.0 -i docs/architecture.mmd -o docs/architecture.png -b white -w 2200 -H 1400
npx --yes @mermaid-js/mermaid-cli@11.4.0 -i docs/architecture-sequence.mmd -o docs/architecture-sequence.png -b white -w 2400 -H 1600
```

## Subir tudo com Docker

Requer Docker e Docker Compose.

```bash
docker compose up --build
```

Aguarde o Cassandra ficar saudável (pode levar 1–2 minutos na primeira vez). Depois:

- Interface: [http://localhost:8000/](http://localhost:8000/)
- API OpenAPI: [http://localhost:8000/docs](http://localhost:8000/docs)
- Health (Redis + Cassandra): [http://localhost:8000/health](http://localhost:8000/health) — retorna `503` se alguma dependência falhar.

Variáveis partilhadas das réplicas estão no bloco `x-api` em `docker-compose.yml`. Ajuste `BASE_URL` se publicar atrás de outro host ou HTTPS.

## Load balancer (como funciona e onde configurar)

**Função:** o balanceador recebe todos os pedidos HTTP na porta exposta ao utilizador e **encaminha cada pedido** para uma das instâncias da aplicação (réplicas). Assim aumentas **taxa de pedidos paralelos** sem um único processo ser o gargalo.

**Porque funciona com este encurtador:** a API é **stateless**; o estado está em **Redis** (contador, cache, hits) e **Cassandra** (URLs). Qualquer réplica pode servir qualquer pedido; o `INCR` no Redis continua **atómico** mesmo com vários containers.

**Algoritmo:** no `nginx.conf`, o bloco `upstream api_backends` usa **round-robin** por omissão (1.º pedido → `api1`, 2.º → `api2`, 3.º → `api1`, …). Para **least_conn** (enviar para a réplica com menos ligações ativas), descomenta a linha `least_conn;` dentro desse `upstream`.

**Ficheiros:**
| Ficheiro | Papel |
|----------|--------|
| [`nginx/nginx.conf`](nginx/nginx.conf) | `upstream` com `server api1:8000` e `server api2:8000`, cabeçalhos `X-Forwarded-*`, timeouts |
| `docker-compose.yml` | Serviços `api1` e `api2` (mesma imagem), `nginx` com volume para o `.conf` e `ports: "8000:80"` |

Para **mais réplicas**, adiciona `api3` no Compose (copiando o bloco), inclui `server api3:8000;` no `upstream`, e garante que o Nginx só sobe depois de estarem saudáveis (`depends_on` com `condition: service_healthy`).

## Desenvolvimento local (sem Docker da API)

1. Suba Redis e Cassandra (por exemplo só esses serviços no Compose):

   ```bash
   docker compose up -d redis cassandra
   ```

2. Copie `.env.example` para `.env` e ajuste se necessário.

3. Crie o ambiente e instale dependências:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

4. Rode a API:

   ```bash
   uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
   ```

## Testes

**Unitários + API (sem Docker):** [fakeredis](https://pypi.org/project/fakeredis/) e armazém em memória no lugar do Cassandra.

```bash
pip install -r requirements.txt
pytest
```

**Integração (API real na porta 8000):** com `docker compose up` a correr:

```bash
RUN_INTEGRATION=1 pytest tests/test_integration.py -v
```

Opcional: `INTEGRATION_BASE_URL=http://127.0.0.1:8000`.

## API rápida

Encurtar:

```bash
curl -s -X POST http://localhost:8000/urls \
  -H "Content-Type: application/json" \
  -d '{"url":"https://example.com/path"}'
```

Redirecionar (navegador ou `curl -I`):

`GET http://localhost:8000/{short_id}` → `302` para a URL original.

Ranking de cliques (Redis sorted set) e priorização de cache: `GET http://localhost:8000/stats/top?limit=20` — lista `short_id`, `hits` e `long_url` dos mais acessados.

## Teste de carga (sintético)

Script em Python (stdlib) que dispara muitos `POST /urls` e, opcionalmente, `GET` nos IDs criados:

```bash
python3 scripts/load_test.py --base-url http://localhost:8000 --workers 50 --requests 1000
python3 scripts/load_test.py --base-url http://localhost:8000 --workers 40 --requests 500 --gets 2000
```

Mostra duração, req/s aproximado e latências (p50/p95/p99). Os `GET` medem só a resposta **302 da API** (sem seguir o redirect até `example.com`), para o teste não depender do destino externo.

Com **duas** réplicas por detrás do Nginx, o limite já reflecte paralelismo real; monitore erros e p99 ao subir `--workers` no script ou ao acrescentar mais `apiN` no Compose.

## Stack

| Peça        | Função                                                                 |
|------------|-------------------------------------------------------------------------|
| Redis      | Sequência (`INCR`), cache com TTL, ranking de cliques (sorted set)      |
| Cassandra  | Tabela `urls (short_id, long_url)`                                    |
| Hashids    | Codifica o inteiro do contador em `short_id`                           |

O driver Python usa o pacote **scylla-driver**, compatível com Cassandra e com wheels para Linux/macOS.
