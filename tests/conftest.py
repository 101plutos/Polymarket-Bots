"""Pytest configuration and fixtures."""

import pytest
from decimal import Decimal
from typing import Dict

from arbitrage_bot.core.types import (
    PriceUpdate,
    OrderBook,
    OrderBookLevel,
    ArbitrageOpportunity,
    TradeLeg,
)
from arbitrage_bot.core.enums import ArbitrageStrategy, OrderSide, OrderType


@pytest.fixture
def sample_price_update() -> PriceUpdate:
    """Create a sample price update."""
    return PriceUpdate(
        exchange="binance",
        symbol="BTC/USDT",
        bid=Decimal("42000"),
        ask=Decimal("42010"),
        bid_size=Decimal("1.5"),
        ask_size=Decimal("2.0"),
        timestamp=1704067200000,
    )


@pytest.fixture
def sample_orderbook() -> OrderBook:
    """Create a sample order book."""
    return OrderBook(
        exchange="binance",
        symbol="BTC/USDT",
        bids=[
            OrderBookLevel(price=Decimal("42000"), size=Decimal("1.0")),
            OrderBookLevel(price=Decimal("41990"), size=Decimal("2.0")),
            OrderBookLevel(price=Decimal("41980"), size=Decimal("3.0")),
        ],
        asks=[
            OrderBookLevel(price=Decimal("42010"), size=Decimal("1.5")),
            OrderBookLevel(price=Decimal("42020"), size=Decimal("2.5")),
            OrderBookLevel(price=Decimal("42030"), size=Decimal("3.5")),
        ],
        timestamp=1704067200000,
    )


@pytest.fixture
def sample_opportunity() -> ArbitrageOpportunity:
    """Create a sample arbitrage opportunity."""
    return ArbitrageOpportunity(
        id="test_opp_001",
        strategy=ArbitrageStrategy.CROSS_EXCHANGE,
        legs=[
            TradeLeg(
                exchange="binance",
                symbol="BTC/USDT",
                side=OrderSide.BUY,
                amount=Decimal("0.1"),
                expected_price=Decimal("42010"),
                order_type=OrderType.LIMIT_IOC,
            ),
            TradeLeg(
                exchange="coinbase",
                symbol="BTC/USDT",
                side=OrderSide.SELL,
                amount=Decimal("0.1"),
                expected_price=Decimal("42100"),
                order_type=OrderType.LIMIT_IOC,
            ),
        ],
        gross_profit=Decimal("9.00"),
        total_fees=Decimal("0.84"),
        net_profit=Decimal("8.16"),
        net_profit_pct=Decimal("0.0019"),
        required_capital=Decimal("4201"),
        confidence=0.8,
        detected_at=1704067200000,
        valid_until=1704067201000,
    )


@pytest.fixture
def multi_exchange_prices() -> Dict[str, PriceUpdate]:
    """Create prices from multiple exchanges."""
    return {
        "binance": PriceUpdate(
            exchange="binance",
            symbol="BTC/USDT",
            bid=Decimal("42000"),
            ask=Decimal("42010"),
            bid_size=Decimal("1.0"),
            ask_size=Decimal("1.0"),
            timestamp=1704067200000,
        ),
        "coinbase": PriceUpdate(
            exchange="coinbase",
            symbol="BTC/USDT",
            bid=Decimal("42050"),
            ask=Decimal("42060"),
            bid_size=Decimal("1.0"),
            ask_size=Decimal("1.0"),
            timestamp=1704067200000,
        ),
        "kraken": PriceUpdate(
            exchange="kraken",
            symbol="BTC/USDT",
            bid=Decimal("42020"),
            ask=Decimal("42030"),
            bid_size=Decimal("1.0"),
            ask_size=Decimal("1.0"),
            timestamp=1704067200000,
        ),
    }


@pytest.fixture
def mock_fees() -> Dict[str, Decimal]:
    """Create mock fee rates."""
    return {
        "binance": Decimal("0.001"),
        "coinbase": Decimal("0.004"),
        "kraken": Decimal("0.002"),
    }
