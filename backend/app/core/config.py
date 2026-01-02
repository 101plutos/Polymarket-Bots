from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Runtime configuration.

    Keep this minimal for MVP; expand as you add exchanges and trading.
    """

    model_config = SettingsConfigDict(env_file=".env", env_prefix="", case_sensitive=False)

    # App
    app_name: str = "Polymarket Bots API"
    env: str = "dev"
    cors_allow_origins: str = "http://localhost:3000"

    # Polymarket (public APIs; auth is optional for read-only)
    polymarket_gamma_base_url: str = "https://gamma-api.polymarket.com"
    polymarket_clob_base_url: str = "https://clob.polymarket.com"
    polymarket_timeout_s: float = 10.0


settings = Settings()

