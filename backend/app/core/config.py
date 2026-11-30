from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "MineSage AI API"
    environment: str = "development"
    database_url: str = "postgresql+psycopg://minesage:minesage@localhost:5432/minesage"
    redis_url: str = "redis://localhost:6379/0"
    task_dispatch_mode: str = "celery"
    storage_backend: str = "local"
    storage_root: str = "./storage"
    s3_endpoint_url: str | None = None
    s3_bucket: str | None = None
    s3_access_key_id: str | None = None
    s3_secret_access_key: str | None = None
    s3_region: str = "auto"
    s3_addressing_style: str = "virtual"
    max_upload_bytes: int = 52428800
    chunk_size: int = 2400
    chunk_overlap: int = 200
    ocr_enabled: bool = False
    tesseract_cmd: str = "tesseract"
    embedding_provider: str = "local_hash"
    embedding_model: str = "local-hash-384-v1"
    embedding_dimensions: int = 384
    embedding_api_key: str | None = None
    embedding_base_url: str = "https://api.openai.com/v1"
    llm_provider: str = "none"
    llm_model: str = ""
    llm_api_key: str | None = None
    llm_base_url: str = "https://api.openai.com/v1"
    llm_temperature: float = 0.1
    llm_max_output_tokens: int = 1400
    llm_timeout_seconds: int = 45
    assistant_top_k: int = 6
    assistant_context_chars: int = 18000
    secret_key: str = "replace-with-at-least-32-random-bytes"
    access_token_minutes: int = 15
    refresh_token_days: int = 14
    frontend_origin: str = "http://localhost:3000"
    cookie_secure: bool = False

    @field_validator("secret_key")
    @classmethod
    def validate_secret_key(cls, value: str) -> str:
        if len(value) < 32 or "replace-with" in value.lower() or "dev-only" in value.lower():
            raise ValueError("SECRET_KEY must be a unique random value of at least 32 characters")
        return value

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        # Railway's PostgreSQL plugin exposes postgres:// or postgresql:// URLs;
        # this project uses psycopg 3 explicitly through SQLAlchemy.
        if isinstance(value, str):
            if value.startswith("postgres://"):
                return "postgresql+psycopg://" + value.removeprefix("postgres://")
            if value.startswith("postgresql://"):
                return "postgresql+psycopg://" + value.removeprefix("postgresql://")
        return value

    @field_validator("embedding_dimensions")
    @classmethod
    def validate_embedding_dimensions(cls, value: int) -> int:
        if value != 384:
            raise ValueError("The current pgvector schema requires EMBEDDING_DIMENSIONS=384")
        return value

    @field_validator("embedding_provider")
    @classmethod
    def validate_embedding_provider(cls, value: str) -> str:
        if value not in {"local_hash", "openai_compatible", "gemini"}:
            raise ValueError("EMBEDDING_PROVIDER must be local_hash, openai_compatible, or gemini")
        return value

    @field_validator("task_dispatch_mode")
    @classmethod
    def validate_task_dispatch_mode(cls, value: str) -> str:
        if value not in {"celery", "inline"}:
            raise ValueError("TASK_DISPATCH_MODE must be celery or inline")
        return value

    @field_validator("storage_backend")
    @classmethod
    def validate_storage_backend(cls, value: str) -> str:
        if value not in {"local", "s3"}:
            raise ValueError("STORAGE_BACKEND must be local or s3")
        return value

    @field_validator("s3_addressing_style")
    @classmethod
    def validate_s3_addressing_style(cls, value: str) -> str:
        if value not in {"virtual", "path"}:
            raise ValueError("S3_ADDRESSING_STYLE must be virtual or path")
        return value

    @field_validator("llm_provider")
    @classmethod
    def validate_llm_provider(cls, value: str) -> str:
        if value not in {"none", "openai_compatible", "gemini"}:
            raise ValueError("LLM_PROVIDER must be none, openai_compatible, or gemini")
        return value

    @field_validator("llm_temperature")
    @classmethod
    def validate_llm_temperature(cls, value: float) -> float:
        if not 0 <= value <= 1:
            raise ValueError("LLM_TEMPERATURE must be between 0 and 1")
        return value

    @field_validator("llm_max_output_tokens")
    @classmethod
    def validate_llm_tokens(cls, value: int) -> int:
        if not 128 <= value <= 8192:
            raise ValueError("LLM_MAX_OUTPUT_TOKENS must be between 128 and 8192")
        return value

    @field_validator("llm_timeout_seconds")
    @classmethod
    def validate_llm_timeout(cls, value: int) -> int:
        if not 5 <= value <= 120:
            raise ValueError("LLM_TIMEOUT_SECONDS must be between 5 and 120")
        return value

    @field_validator("chunk_size")
    @classmethod
    def validate_chunk_size(cls, value: int) -> int:
        if not 256 <= value <= 20000:
            raise ValueError("CHUNK_SIZE must be between 256 and 20000 characters")
        return value

    @field_validator("chunk_overlap")
    @classmethod
    def validate_chunk_overlap(cls, value: int) -> int:
        if value < 0:
            raise ValueError("CHUNK_OVERLAP cannot be negative")
        return value

    @field_validator("assistant_top_k")
    @classmethod
    def validate_assistant_top_k(cls, value: int) -> int:
        if not 1 <= value <= 20:
            raise ValueError("ASSISTANT_TOP_K must be between 1 and 20")
        return value

    @field_validator("assistant_context_chars")
    @classmethod
    def validate_assistant_context_chars(cls, value: int) -> int:
        if not 2000 <= value <= 60000:
            raise ValueError("ASSISTANT_CONTEXT_CHARS must be between 2000 and 60000")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
