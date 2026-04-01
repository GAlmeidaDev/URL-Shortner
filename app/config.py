from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    redis_url: str = "redis://localhost:6379/0"
    cassandra_hosts: str = "127.0.0.1"
    cassandra_keyspace: str = "urlshortener"
    hashids_salt: str = "dev-salt"
    hashids_min_length: int = 6
    base_url: str = "http://localhost:8000"
    cache_ttl_seconds: int = 86_400


settings = Settings()
