"""
Arbitrage Bot - Algorithmic trading bot for cryptocurrency arbitrage.

This package provides a comprehensive framework for detecting and executing
arbitrage opportunities across centralized and decentralized exchanges.
"""

__version__ = "0.1.0"
__author__ = "Arbitrage Bot Team"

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

__all__ = [
    "PriceUpdate",
    "OrderBook",
    "OrderBookLevel",
    "ArbitrageOpportunity",
    "TradeLeg",
    "TradeResult",
    "ExecutionResult",
    "LegResult",
    "ArbitrageStrategy",
    "OrderSide",
    "OrderType",
    "OrderStatus",
    "ExchangeType",
]
