"""Application configuration via pydantic-settings."""

import os
from functools import lru_cache
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Global application settings loaded from environment / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "XACP"
    app_version: str = "0.1.0"
    app_env: str = "development"
    debug: bool = True
    secret_key: str = "change-me-in-production"
    api_v1_prefix: str = "/api/v1"

    # Database
    database_url: str = "postgresql+asyncpg://xacp:xacp_password@localhost:5432/xacp"
    database_url_sync: str = "postgresql://xacp:xacp_password@localhost:5432/xacp"
    database_pool_size: int = 20
    database_max_overflow: int = 10

    # Redis
    redis_url: str = "redis://localhost:6379/0"
    redis_pool_size: int = 50

    # JWT
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60
    jwt_refresh_token_expire_days: int = 7

    # Encryption
    encryption_key: str = "change-me-generate-a-32-byte-key"

    # Adapter Gateway
    adapter_internal_token: str = "xacp-internal-token-change-me"
    adapter_request_timeout: int = 30
    adapter_health_check_interval: int = 60

    # AI / LLM (DeepSeek)
    deepseek_api_key: str = ""
    deepseek_model: str = "deepseek-v4-flash"
    deepseek_base_url: str = "https://api.deepseek.com"
    ai_min_confidence: float = 0.70
    ai_max_auto_replies: int = 10
    ai_cooldown_seconds: int = 2
    
    # Legacy OpenAI config (deprecated)
    openai_api_key: str = ""
    openai_model: str = ""

    # Rate Limiting (relaxed for local/personal use)
    write_rate_limit_rpm: int = 10
    daily_item_write_limit: int = 100

    # Alerts
    alert_webhook_url: str = ""
    alert_webhook_type: str = "wecom"
    alert_p0_enabled: bool = True
    alert_p1_enabled: bool = True

    # Logging
    log_level: str = "INFO"
    log_format: str = "json"
    log_request_body: bool = False

    # CORS
    cors_origins: str = "http://localhost:5173,http://localhost:3000"

    # Docker
    postgres_user: str = "xacp"
    postgres_password: str = "xacp_password"
    postgres_db: str = "xacp"
    postgres_port: int = 5432
    redis_port: int = 6379

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse CORS origins from comma-separated string."""
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    """Cached settings instance."""
    return Settings()


# Global settings instance
settings = get_settings()
