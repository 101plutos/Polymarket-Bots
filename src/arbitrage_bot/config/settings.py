"""Application settings and configuration management."""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Dict, List, Optional, Any
from pathlib import Path
import os
import yaml
from functools import lru_cache


@dataclass
class ExchangeConfig:
    """Configuration for a single exchange."""
    
    name: str
    enabled: bool = True
    api_key_env: str = ""           # Environment variable for API key
    api_secret_env: str = ""        # Environment variable for API secret
    passphrase_env: Optional[str] = None
    testnet: bool = False
    rate_limit: int = 10            # Requests per second
    timeout_ms: int = 5000
    symbols: List[str] = field(default_factory=list)
    
    @property
    def api_key(self) -> str:
        """Get API key from environment."""
        return os.environ.get(self.api_key_env, "")
    
    @property
    def api_secret(self) -> str:
        """Get API secret from environment."""
        return os.environ.get(self.api_secret_env, "")
    
    @property
    def passphrase(self) -> Optional[str]:
        """Get passphrase from environment."""
        if self.passphrase_env:
            return os.environ.get(self.passphrase_env)
        return None


@dataclass
class RiskConfig:
    """Risk management configuration."""
    
    # Position limits
    max_position_size: Decimal = Decimal("10000")
    max_total_exposure: Decimal = Decimal("100000")
    max_single_trade: Decimal = Decimal("5000")
    
    # Loss limits
    max_daily_loss: Decimal = Decimal("1000")
    max_drawdown_pct: Decimal = Decimal("0.05")
    max_consecutive_losses: int = 5
    
    # Execution limits
    max_slippage_pct: Decimal = Decimal("0.005")
    min_profit_threshold: Decimal = Decimal("0.001")
    max_execution_time_ms: int = 5000
    
    # Rate limits
    max_trades_per_minute: int = 10
    max_trades_per_hour: int = 100
    
    # Concentration limits
    max_exchange_concentration: Decimal = Decimal("0.4")
    max_asset_concentration: Decimal = Decimal("0.3")
    
    # Circuit breaker
    circuit_breaker_threshold: int = 5
    circuit_breaker_timeout_sec: int = 300


@dataclass
class TradingConfig:
    """Trading strategy configuration."""
    
    # General
    paper_trading: bool = True
    initial_capital: Decimal = Decimal("10000")
    
    # Strategies
    enabled_strategies: List[str] = field(default_factory=lambda: ["cross_exchange"])
    
    # Cross-exchange settings
    cross_exchange_min_spread_pct: Decimal = Decimal("0.002")
    
    # Triangular settings
    triangular_min_profit_pct: Decimal = Decimal("0.001")
    
    # Execution
    default_order_type: str = "limit_ioc"
    order_timeout_ms: int = 3000
    retry_attempts: int = 2
    
    # Data
    price_staleness_ms: int = 5000
    orderbook_depth: int = 10


@dataclass
class LoggingConfig:
    """Logging configuration."""
    
    level: str = "INFO"
    format: str = "json"
    log_dir: str = "logs"
    max_size_mb: int = 10
    backup_count: int = 10
    
    # Separate log files
    trade_log: bool = True
    error_log: bool = True


@dataclass
class RedisConfig:
    """Redis configuration."""
    
    url: str = "redis://localhost:6379"
    max_connections: int = 10
    decode_responses: bool = True


@dataclass
class DatabaseConfig:
    """Database configuration."""
    
    url: str = "postgresql://localhost:5432/arbitrage"
    pool_size: int = 5
    pool_max_overflow: int = 10


@dataclass
class MonitoringConfig:
    """Monitoring configuration."""
    
    prometheus_port: int = 8080
    health_check_port: int = 8081
    
    # Alerting
    slack_webhook_env: str = "SLACK_WEBHOOK_URL"
    telegram_token_env: str = "TELEGRAM_BOT_TOKEN"
    telegram_chat_id_env: str = "TELEGRAM_CHAT_ID"


@dataclass
class Settings:
    """Main application settings."""
    
    # Environment
    environment: str = "development"
    debug: bool = False
    
    # Components
    exchanges: Dict[str, ExchangeConfig] = field(default_factory=dict)
    risk: RiskConfig = field(default_factory=RiskConfig)
    trading: TradingConfig = field(default_factory=TradingConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    redis: RedisConfig = field(default_factory=RedisConfig)
    database: DatabaseConfig = field(default_factory=DatabaseConfig)
    monitoring: MonitoringConfig = field(default_factory=MonitoringConfig)
    
    @classmethod
    def from_yaml(cls, path: str) -> "Settings":
        """Load settings from YAML file."""
        with open(path, "r") as f:
            data = yaml.safe_load(f)
        
        return cls._from_dict(data)
    
    @classmethod
    def from_env(cls) -> "Settings":
        """Load settings from environment variables."""
        config_path = os.environ.get("CONFIG_PATH")
        
        if config_path and Path(config_path).exists():
            settings = cls.from_yaml(config_path)
        else:
            settings = cls()
        
        # Override with environment variables
        settings._apply_env_overrides()
        
        return settings
    
    @classmethod
    def _from_dict(cls, data: Dict[str, Any]) -> "Settings":
        """Create settings from dictionary."""
        exchanges = {}
        for name, config in data.get("exchanges", {}).items():
            exchanges[name] = ExchangeConfig(name=name, **config)
        
        risk_data = data.get("risk", {})
        # Convert string decimals
        for key in ["max_position_size", "max_total_exposure", "max_single_trade",
                    "max_daily_loss", "max_drawdown_pct", "max_slippage_pct",
                    "min_profit_threshold", "max_exchange_concentration",
                    "max_asset_concentration"]:
            if key in risk_data:
                risk_data[key] = Decimal(str(risk_data[key]))
        
        trading_data = data.get("trading", {})
        for key in ["initial_capital", "cross_exchange_min_spread_pct",
                    "triangular_min_profit_pct"]:
            if key in trading_data:
                trading_data[key] = Decimal(str(trading_data[key]))
        
        return cls(
            environment=data.get("environment", "development"),
            debug=data.get("debug", False),
            exchanges=exchanges,
            risk=RiskConfig(**risk_data) if risk_data else RiskConfig(),
            trading=TradingConfig(**trading_data) if trading_data else TradingConfig(),
            logging=LoggingConfig(**data.get("logging", {})),
            redis=RedisConfig(**data.get("redis", {})),
            database=DatabaseConfig(**data.get("database", {})),
            monitoring=MonitoringConfig(**data.get("monitoring", {}))
        )
    
    def _apply_env_overrides(self) -> None:
        """Apply environment variable overrides."""
        # Environment
        if env := os.environ.get("ENV"):
            self.environment = env
        if debug := os.environ.get("DEBUG"):
            self.debug = debug.lower() in ("true", "1", "yes")
        
        # Redis
        if url := os.environ.get("REDIS_URL"):
            self.redis.url = url
        
        # Database
        if url := os.environ.get("DATABASE_URL"):
            self.database.url = url
        
        # Trading
        if paper := os.environ.get("PAPER_TRADING"):
            self.trading.paper_trading = paper.lower() in ("true", "1", "yes")
        
        # Logging
        if level := os.environ.get("LOG_LEVEL"):
            self.logging.level = level
    
    def get_exchange(self, name: str) -> Optional[ExchangeConfig]:
        """Get exchange configuration by name."""
        return self.exchanges.get(name)
    
    def get_enabled_exchanges(self) -> List[ExchangeConfig]:
        """Get list of enabled exchanges."""
        return [ex for ex in self.exchanges.values() if ex.enabled]


# Global settings instance
_settings: Optional[Settings] = None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Get the global settings instance."""
    global _settings
    if _settings is None:
        _settings = Settings.from_env()
    return _settings


def set_settings(settings: Settings) -> None:
    """Set the global settings instance."""
    global _settings
    _settings = settings
    get_settings.cache_clear()
