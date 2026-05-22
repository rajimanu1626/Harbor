from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    search_backend: str = "duckduckgo"
    brave_api_key: str = ""

    ollama_base_url: str = "http://localhost:11434"
    ollama_llm_model: str = "llama3.2"
    ollama_embed_model: str = "nomic-embed-text"

    redis_url: str = "redis://localhost:6379"
    cache_ttl: int = 3600

    max_results: int = 5
    max_content_chars: int = 3000

    sentry_dsn: str = ""
    sentry_environment: str = "development"
    sentry_send_pii: bool = False
    sentry_traces_sample_rate: float = 1.0
    sentry_profiles_sample_rate: float = 1.0
    sentry_capture_startup_event: bool = False
    enable_debug_routes: bool = False
    log_level: str = "INFO"


settings = Settings()
