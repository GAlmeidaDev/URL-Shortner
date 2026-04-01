import logging
from typing import Optional

from cassandra.cluster import Cluster, Session
from cassandra.policies import RoundRobinPolicy

from app.config import settings

log = logging.getLogger(__name__)

_session: Optional[Session] = None


def _hosts() -> list[str]:
    return [h.strip() for h in settings.cassandra_hosts.split(",") if h.strip()]


def get_session() -> Session:
    if _session is None:
        raise RuntimeError("Cassandra not initialized")
    return _session


def ping() -> bool:
    get_session().execute("SELECT release_version FROM system.local")
    return True


def init_cassandra() -> None:
    global _session
    hosts = _hosts()
    cluster = Cluster(hosts, load_balancing_policy=RoundRobinPolicy())
    session = cluster.connect()

    session.execute(
        f"""
        CREATE KEYSPACE IF NOT EXISTS {settings.cassandra_keyspace}
        WITH replication = {{'class': 'SimpleStrategy', 'replication_factor': 1}};
        """
    )
    session.set_keyspace(settings.cassandra_keyspace)
    session.execute(
        """
        CREATE TABLE IF NOT EXISTS urls (
            short_id text PRIMARY KEY,
            long_url text
        );
        """
    )
    _session = session
    log.info("Cassandra ready (keyspace=%s)", settings.cassandra_keyspace)


def shutdown_cassandra() -> None:
    global _session
    if _session is not None:
        _session.cluster.shutdown()
        _session = None


def insert_url(short_id: str, long_url: str) -> None:
    get_session().execute(
        "INSERT INTO urls (short_id, long_url) VALUES (%s, %s)",
        (short_id, long_url),
    )


def get_long_url(short_id: str) -> Optional[str]:
    row = get_session().execute(
        "SELECT long_url FROM urls WHERE short_id = %s",
        (short_id,),
    ).one()
    return row.long_url if row else None
