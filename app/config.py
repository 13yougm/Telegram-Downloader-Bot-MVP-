from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="APP_", case_sensitive=False)

    bot_token: str
    redis_url: str = "redis://redis:6379/0"

    downloads_dir: str = "/tmp/downloads"
    log_level: str = "INFO"

    # Telegram bot limit: 2GB (with buffer)
    max_file_bytes: int = 2 * 1024 * 1024 * 1024 - 8 * 1024 * 1024

    # Free plan
    free_requests_per_hour: int = 10

    # Worker
    job_timeout_sec: int = 900
    max_concurrent_jobs: int = 2

    # Monetization hook
    premium_user_ids: str = ""

    # cobalt.tools fallback
    cobalt_enabled: bool = True
    cobalt_api_url: str = "https://api.cobalt.tools/api/json"
    cobalt_api_key: str = ""
    cobalt_timeout_sec: int = 25


settings = Settings()