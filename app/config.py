from functools import lru_cache
import json
from typing import Any
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_SERVICE_KEYWORD_MAP: dict[str, list[str]] = {
    "facial_deep_clean": ["فیشال", "پاکسازی", "facial"],
    "laser_therapy": ["لیزر", "laser"],
    "skin_consultation": ["مشاوره", "consult"],
}

DEFAULT_SERVICE_LABELS: dict[str, dict[str, str]] = {
    "facial_deep_clean": {
        "fa": "فیشال و پاکسازی عمقی",
        "en": "Deep Cleansing Facial",
    },
    "laser_therapy": {
        "fa": "لیزر درمانی",
        "en": "Laser Therapy",
    },
    "skin_consultation": {
        "fa": "مشاوره تخصصی پوست",
        "en": "Specialist Skin Consultation",
    },
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_name: str = Field(default="Omnichannel Booking Assistant", alias="APP_NAME")
    app_env: str = Field(default="development", alias="APP_ENV")
    app_host: str = Field(default="0.0.0.0", alias="APP_HOST")
    app_port: int = Field(default=8000, alias="APP_PORT")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    default_locale: str = Field(default="fa", alias="DEFAULT_LOCALE")

    # Localization & Service Mapping
    service_keyword_map: dict[str, list[str]] = Field(
        default_factory=lambda: dict(DEFAULT_SERVICE_KEYWORD_MAP),
        alias="SERVICE_KEYWORD_MAP",
    )
    service_labels: dict[str, dict[str, str]] = Field(
        default_factory=lambda: {k: dict(v) for k, v in DEFAULT_SERVICE_LABELS.items()},
        alias="SERVICE_LABELS",
    )

    # PostgreSQL
    postgres_user: str = Field(default="booking_user", alias="POSTGRES_USER")
    postgres_password: str = Field(default="booking_pass", alias="POSTGRES_PASSWORD")
    postgres_db: str = Field(default="booking_db", alias="POSTGRES_DB")
    postgres_host: str = Field(default="localhost", alias="POSTGRES_HOST")
    postgres_port: int = Field(default=5432, alias="POSTGRES_PORT")
    database_url: str | None = Field(default=None, alias="DATABASE_URL")

    # Cloud LLM API
    llm_provider: str = Field(default="github_models", alias="LLM_PROVIDER")
    llm_model: str = Field(default="gpt-4o-mini", alias="LLM_MODEL")
    llm_api_key: str = Field(default="", alias="LLM_API_KEY")
    llm_base_url: str = Field(
        default="https://models.inference.ai.azure.com",
        alias="LLM_BASE_URL",
    )

    # Channel Webhooks
    whatsapp_verify_token: str = Field(
        default="dev_wa_verify_token",
        alias="WHATSAPP_VERIFY_TOKEN",
    )
    whatsapp_app_secret: str = Field(default="", alias="WHATSAPP_APP_SECRET")
    instagram_verify_token: str = Field(
        default="dev_ig_verify_token",
        alias="INSTAGRAM_VERIFY_TOKEN",
    )
    instagram_app_secret: str = Field(default="", alias="INSTAGRAM_APP_SECRET")

    @field_validator("service_keyword_map", mode="before")
    @classmethod
    def _parse_service_keyword_map(cls, value: Any) -> Any:
        if isinstance(value, str) and value.strip():
            return json.loads(value)
        return value

    @field_validator("service_labels", mode="before")
    @classmethod
    def _parse_service_labels(cls, value: Any) -> Any:
        if isinstance(value, str) and value.strip():
            return json.loads(value)
        return value

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return (
            f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
