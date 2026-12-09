from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    yahoo_base_url: str = "https://query1.finance.yahoo.com"
    collect_interval_minutes: int = 5
    stale_after_minutes: int = 60
    rate_limit: str = "60/minute"
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
