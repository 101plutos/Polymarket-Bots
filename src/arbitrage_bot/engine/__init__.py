"""Arbitrage detection engine."""

from arbitrage_bot.engine.detector import ArbitrageEngine
from arbitrage_bot.engine.cross_exchange import CrossExchangeDetector
from arbitrage_bot.engine.triangular import TriangularDetector

__all__ = [
    "ArbitrageEngine",
    "CrossExchangeDetector",
    "TriangularDetector",
]
