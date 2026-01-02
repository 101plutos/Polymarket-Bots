"""Core module containing types, enums, and exceptions."""

from arbitrage_bot.core.types import (
    PriceUpdate,
    OrderBook,
    OrderBookLevel,
    ArbitrageOpportunity,
    TradeLeg,
    TradeResult,
    ExecutionResult,
    LegResult,
)
from arbitrage_bot.core.enums import (
    ArbitrageStrategy,
    OrderSide,
    OrderType,
    OrderStatus,
    ExchangeType,
)
from arbitrage_bot.core.exceptions import (
    ArbitrageBotError,
    ConfigurationError,
    ExchangeError,
    ExecutionError,
    RiskLimitError,
    InsufficientBalanceError,
    RateLimitError,
    ConnectionError,
    ValidationError,
)

__all__ = [
    # Types
    "PriceUpdate",
    "OrderBook",
    "OrderBookLevel",
    "ArbitrageOpportunity",
    "TradeLeg",
    "TradeResult",
    "ExecutionResult",
    "LegResult",
    # Enums
    "ArbitrageStrategy",
    "OrderSide",
    "OrderType",
    "OrderStatus",
    "ExchangeType",
    # Exceptions
    "ArbitrageBotError",
    "ConfigurationError",
    "ExchangeError",
    "ExecutionError",
    "RiskLimitError",
    "InsufficientBalanceError",
    "RateLimitError",
    "ConnectionError",
    "ValidationError",
]
