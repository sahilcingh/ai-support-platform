"""Settings loaded from environment variables or a .env file."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # extra="ignore" so unrelated variables in .env do not crash startup.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    kafka_bootstrap: str = "localhost:9092"
    # Every Kafka call waits at most this long, so a dead broker fails fast.
    kafka_timeout_s: float = 10.0
    lag_threshold: int = 100

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.6-flash"
    # Used once if the main model is overloaded or out of quota (each model has its own free-tier quota).
    gemini_fallback_model: str = "gemini-3.5-flash-lite"
    gemini_embedding_model: str = "gemini-embedding-001"
    llm_timeout_s: float = 30.0

    runbooks_dir: str = "runbooks"
    chroma_path: str = "chroma_db"


settings = Settings()


def kafka_client_config(**extra: object) -> dict[str, object]:
    """Base config for every Kafka client (tools, simulator, seed script).

    broker.address.family=v4: "localhost" also resolves to IPv6 (::1). On Docker Desktop
    for Windows the IPv6 port forward hangs instead of refusing, so clients stall for
    10-20 seconds before falling back to IPv4. Forcing IPv4 avoids that.
    """
    return {"bootstrap.servers": settings.kafka_bootstrap, "broker.address.family": "v4", **extra}
