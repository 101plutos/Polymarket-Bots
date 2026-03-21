"""Central configuration loaded from environment / .env file."""

from __future__ import annotations

import os
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Core
    anthropic_api_key: str = ""
    fund_name: str = "Agentic Fund I"
    fund_currency: str = "USD"

    # Database
    database_url: str = "sqlite:///./fund_platform.db"

    # Market data
    alpha_vantage_api_key: str = ""
    news_api_key: str = ""

    # Broker
    broker: str = "paper"  # paper | robinhood | ibkr
    paper_initial_capital: float = 1_000_000.0

    # Robinhood
    robinhood_username: str = ""
    robinhood_password: str = ""

    # IBKR
    ibkr_host: str = "127.0.0.1"
    ibkr_port: int = 7497
    ibkr_client_id: int = 1

    # Risk guardrails
    max_position_pct: float = 0.10
    max_sector_pct: float = 0.30
    max_daily_var_pct: float = 0.02
    max_gross_leverage: float = 1.5
    min_cash_pct: float = 0.05

    # Agent loop
    research_loop_interval_minutes: int = 30
    execution_check_interval_minutes: int = 5
    watchlist: str = "SPY,QQQ,AAPL,MSFT,GOOGL,AMZN,NVDA,META,TSLA,JPM,GS"

    # API
    api_host: str = "0.0.0.0"
    api_port: int = 8000

    @property
    def watchlist_symbols(self) -> List[str]:
        return [s.strip() for s in self.watchlist.split(",") if s.strip()]


def get_settings() -> Settings:
    return Settings()


settings = get_settings()
