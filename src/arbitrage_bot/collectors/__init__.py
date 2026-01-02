"""Data collectors for exchanges."""

from arbitrage_bot.collectors.base import BaseCollector
from arbitrage_bot.collectors.binance import BinanceCollector

__all__ = [
    "BaseCollector",
    "BinanceCollector",
]
