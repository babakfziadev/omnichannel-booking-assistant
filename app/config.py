from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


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