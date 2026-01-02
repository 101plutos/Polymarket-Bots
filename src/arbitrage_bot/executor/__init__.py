"""Trade execution module."""

from arbitrage_bot.executor.executor import TradeExecutor
from arbitrage_bot.executor.paper import PaperExecutor

__all__ = [
    "TradeExecutor",
    "PaperExecutor",
]
