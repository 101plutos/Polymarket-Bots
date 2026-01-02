"""Unit tests for core types."""

import pytest
from decimal import Decimal

from arbitrage_bot.core.types import (
    PriceUpdate,
    OrderBook,
    OrderBookLevel,
    ArbitrageOpportunity,
    TradeLeg,
)
from arbitrage_bot.core.enums import ArbitrageStrategy, OrderSide, OrderType


class TestPriceUpdate:
    """Tests for PriceUpdate dataclass."""
    
    def test_create_price_update(self):
        """Test creating a price update."""
        update = PriceUpdate(
            exchange="binance",
            symbol="BTC/USDT",
            bid=Decimal("42000"),
            ask=Decimal("42010"),
            bid_size=Decimal("1.5"),
            ask_size=Decimal("2.0"),
            timestamp=1704067200000,
        )
        
        assert update.exchange == "binance"
        assert update.symbol == "BTC/USDT"
        assert update.bid == Decimal("42000")
        assert update.ask == Decimal("42010")
    
    def test_spread_calculation(self):
        """Test spread calculation."""
        update = PriceUpdate(
            exchange="binance",
            symbol="BTC/USDT",
            bid=Decimal("42000"),
            ask=Decimal("42010"),
            bid_size=Decimal("1.5"),
            ask_size=Decimal("2.0"),
            timestamp=1704067200000,
        )
        
        assert update.spread == Decimal("10")
    
    def test_spread_pct_calculation(self):
        """Test spread percentage calculation."""
        update = PriceUpdate(
            exchange="binance",
            symbol="BTC/USDT",
            bid=Decimal("42000"),
            ask=Decimal("42010"),
            bid_size=Decimal("1.5"),
            ask_size=Decimal("2.0"),
            timestamp=1704067200000,
        )
        
        mid = (Decimal("42000") + Decimal("42010")) / 2
        expected_spread_pct = Decimal("10") / mid
        assert update.spread_pct == expected_spread_pct
    
    def test_mid_price(self):
        """Test mid price calculation."""
        update = PriceUpdate(
            exchange="binance",
            symbol="BTC/USDT",
            bid=Decimal("42000"),
            ask=Decimal("42010"),
            bid_size=Decimal("1.5"),
            ask_size=Decimal("2.0"),
            timestamp=1704067200000,
        )
        
        assert update.mid_price == Decimal("42005")


class TestOrderBook:
    """Tests for OrderBook dataclass."""
    
    @pytest.fixture
    def sample_orderbook(self) -> OrderBook:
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
    
    def test_best_bid(self, sample_orderbook):
        """Test getting best bid."""
        best_bid = sample_orderbook.best_bid
        assert best_bid is not None
        assert best_bid.price == Decimal("42000")
        assert best_bid.size == Decimal("1.0")
    
    def test_best_ask(self, sample_orderbook):
        """Test getting best ask."""
        best_ask = sample_orderbook.best_ask
        assert best_ask is not None
        assert best_ask.price == Decimal("42010")
        assert best_ask.size == Decimal("1.5")
    
    def test_spread(self, sample_orderbook):
        """Test spread calculation."""
        assert sample_orderbook.spread == Decimal("10")
    
    def test_get_depth(self, sample_orderbook):
        """Test getting depth."""
        bid_depth = sample_orderbook.get_depth(OrderSide.BUY, levels=2)
        assert bid_depth == Decimal("3.0")  # 1.0 + 2.0
        
        ask_depth = sample_orderbook.get_depth(OrderSide.SELL, levels=2)
        assert ask_depth == Decimal("4.0")  # 1.5 + 2.5
    
    def test_vwap_buy(self, sample_orderbook):
        """Test VWAP calculation for buy order."""
        # Buy 2 BTC - should fill at asks
        # 1.5 @ 42010 + 0.5 @ 42020
        vwap = sample_orderbook.get_vwap(OrderSide.BUY, Decimal("2"))
        
        expected_cost = Decimal("1.5") * Decimal("42010") + Decimal("0.5") * Decimal("42020")
        expected_vwap = expected_cost / Decimal("2")
        
        assert vwap == expected_vwap
    
    def test_vwap_insufficient_liquidity(self, sample_orderbook):
        """Test VWAP with insufficient liquidity."""
        # Try to buy more than available
        vwap = sample_orderbook.get_vwap(OrderSide.BUY, Decimal("100"))
        assert vwap is None


class TestArbitrageOpportunity:
    """Tests for ArbitrageOpportunity dataclass."""
    
    @pytest.fixture
    def sample_opportunity(self) -> ArbitrageOpportunity:
        """Create a sample opportunity."""
        return ArbitrageOpportunity(
            id="test_001",
            strategy=ArbitrageStrategy.CROSS_EXCHANGE,
            legs=[
                TradeLeg(
                    exchange="binance",
                    symbol="BTC/USDT",
                    side=OrderSide.BUY,
                    amount=Decimal("0.1"),
                    expected_price=Decimal("42000"),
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
            gross_profit=Decimal("10"),
            total_fees=Decimal("0.84"),
            net_profit=Decimal("9.16"),
            net_profit_pct=Decimal("0.00218"),
            required_capital=Decimal("4200"),
            confidence=0.8,
            detected_at=1704067200000,
            valid_until=1704067201000,
        )
    
    def test_opportunity_creation(self, sample_opportunity):
        """Test creating an opportunity."""
        assert sample_opportunity.id == "test_001"
        assert sample_opportunity.strategy == ArbitrageStrategy.CROSS_EXCHANGE
        assert len(sample_opportunity.legs) == 2
        assert sample_opportunity.net_profit == Decimal("9.16")
    
    def test_opportunity_validity(self, sample_opportunity):
        """Test opportunity validity check."""
        # The opportunity is from the past, so it should be invalid
        assert not sample_opportunity.is_valid
    
    def test_opportunity_age(self, sample_opportunity):
        """Test opportunity age calculation."""
        # Age should be current time - detected_at
        age = sample_opportunity.age_ms
        assert age > 0  # Should be positive since detected_at is in the past


class TestTradeLeg:
    """Tests for TradeLeg dataclass."""
    
    def test_notional_value(self):
        """Test notional value calculation."""
        leg = TradeLeg(
            exchange="binance",
            symbol="BTC/USDT",
            side=OrderSide.BUY,
            amount=Decimal("0.5"),
            expected_price=Decimal("42000"),
            order_type=OrderType.LIMIT_IOC,
        )
        
        assert leg.notional_value == Decimal("21000")
