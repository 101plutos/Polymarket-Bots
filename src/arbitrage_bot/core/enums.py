"""Enumerations used throughout the arbitrage bot."""

from enum import Enum, auto


class ArbitrageStrategy(str, Enum):
    """Types of arbitrage strategies."""
    
    CROSS_EXCHANGE = "cross_exchange"
    DEX_CEX = "dex_cex"
    TRIANGULAR = "triangular"
    STATISTICAL = "statistical"
    PREDICTION_MARKET = "prediction_market"


class OrderSide(str, Enum):
    """Order side (buy or sell)."""
    
    BUY = "buy"
    SELL = "sell"


class OrderType(str, Enum):
    """Order types."""
    
    MARKET = "market"
    LIMIT = "limit"
    LIMIT_IOC = "limit_ioc"  # Immediate or Cancel
    LIMIT_FOK = "limit_fok"  # Fill or Kill


class OrderStatus(str, Enum):
    """Order execution status."""
    
    PENDING = "pending"
    OPEN = "open"
    PARTIAL = "partial"
    FILLED = "filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    EXPIRED = "expired"
    FAILED = "failed"


class ExchangeType(str, Enum):
    """Type of exchange."""
    
    CEX = "cex"  # Centralized Exchange
    DEX = "dex"  # Decentralized Exchange
    PREDICTION = "prediction"  # Prediction Market


class CircuitBreakerState(str, Enum):
    """Circuit breaker states."""
    
    CLOSED = "closed"      # Normal operation
    OPEN = "open"          # Trading halted
    HALF_OPEN = "half_open"  # Testing recovery


class RiskLevel(str, Enum):
    """Risk severity levels."""
    
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class MarketRegime(str, Enum):
    """Market regime types."""
    
    LOW_VOLATILITY = "low_volatility"
    NORMAL = "normal"
    HIGH_VOLATILITY = "high_volatility"
    TRENDING_UP = "trending_up"
    TRENDING_DOWN = "trending_down"
    RANGING = "ranging"
    CRISIS = "crisis"


class ExecutionOutcome(str, Enum):
    """Trade execution outcome."""
    
    SUCCESS = "success"
    PARTIAL_FILL = "partial_fill"
    FAILED = "failed"
    TIMEOUT = "timeout"
    REJECTED = "rejected"


class AlertSeverity(str, Enum):
    """Alert severity levels."""
    
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class AlertChannel(str, Enum):
    """Notification channels."""
    
    SLACK = "slack"
    TELEGRAM = "telegram"
    PAGERDUTY = "pagerduty"
    EMAIL = "email"
    WEBHOOK = "webhook"
