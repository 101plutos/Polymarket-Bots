"""Unit tests for cross-exchange detector."""

import pytest
from decimal import Decimal

from arbitrage_bot.core.types import PriceUpdate
from arbitrage_bot.core.enums import ArbitrageStrategy
from arbitrage_bot.engine.cross_exchange import CrossExchangeDetector


class TestCrossExchangeDetector:
    """Tests for CrossExchangeDetector."""
    
    @pytest.fixture
    def detector(self) -> CrossExchangeDetector:
        """Create a detector instance."""
        return CrossExchangeDetector(
            min_spread_pct=Decimal("0.001"),  # 0.1%
            opportunity_ttl_ms=1000,
        )
    
    @pytest.fixture
    def profitable_prices(self) -> dict:
        """Create prices with profitable spread."""
        return {
            "binance": PriceUpdate(
                exchange="binance",
                symbol="BTC/USDT",
                bid=Decimal("42000"),
                ask=Decimal("42010"),  # Lower ask - buy here
                bid_size=Decimal("1.0"),
                ask_size=Decimal("1.0"),
                timestamp=1704067200000,
            ),
            "coinbase": PriceUpdate(
                exchange="coinbase",
                symbol="BTC/USDT",
                bid=Decimal("42150"),  # Higher bid - sell here
                ask=Decimal("42160"),
                bid_size=Decimal("1.0"),
                ask_size=Decimal("1.0"),
                timestamp=1704067200000,
            ),
        }
    
    @pytest.fixture
    def unprofitable_prices(self) -> dict:
        """Create prices with no profitable spread."""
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
                bid=Decimal("42005"),  # Bid lower than binance ask
                ask=Decimal("42015"),
                bid_size=Decimal("1.0"),
                ask_size=Decimal("1.0"),
                timestamp=1704067200000,
            ),
        }
    
    @pytest.mark.asyncio
    async def test_detect_profitable_opportunity(self, detector, profitable_prices):
        """Test detecting a profitable opportunity."""
        trigger = profitable_prices["binance"]
        fees = {"binance": Decimal("0.001"), "coinbase": Decimal("0.001")}
        
        opportunities = await detector.detect(
            prices=profitable_prices,
            orderbooks={},
            trigger=trigger,
            fees=fees,
        )
        
        assert len(opportunities) > 0
        
        opp = opportunities[0]
        assert opp.strategy == ArbitrageStrategy.CROSS_EXCHANGE
        assert len(opp.legs) == 2
        assert opp.net_profit > 0
        assert opp.net_profit_pct > Decimal("0.001")
    
    @pytest.mark.asyncio
    async def test_no_opportunity_unprofitable(self, detector, unprofitable_prices):
        """Test no opportunity when spread is unprofitable."""
        trigger = unprofitable_prices["binance"]
        fees = {"binance": Decimal("0.001"), "coinbase": Decimal("0.001")}
        
        opportunities = await detector.detect(
            prices=unprofitable_prices,
            orderbooks={},
            trigger=trigger,
            fees=fees,
        )
        
        assert len(opportunities) == 0
    
    @pytest.mark.asyncio
    async def test_single_exchange_no_opportunity(self, detector):
        """Test no opportunity with single exchange."""
        prices = {
            "binance": PriceUpdate(
                exchange="binance",
                symbol="BTC/USDT",
                bid=Decimal("42000"),
                ask=Decimal("42010"),
                bid_size=Decimal("1.0"),
                ask_size=Decimal("1.0"),
                timestamp=1704067200000,
            ),
        }
        trigger = prices["binance"]
        fees = {"binance": Decimal("0.001")}
        
        opportunities = await detector.detect(
            prices=prices,
            orderbooks={},
            trigger=trigger,
            fees=fees,
        )
        
        assert len(opportunities) == 0
    
    @pytest.mark.asyncio
    async def test_opportunity_metadata(self, detector, profitable_prices):
        """Test opportunity metadata."""
        trigger = profitable_prices["binance"]
        fees = {"binance": Decimal("0.001"), "coinbase": Decimal("0.001")}
        
        opportunities = await detector.detect(
            prices=profitable_prices,
            orderbooks={},
            trigger=trigger,
            fees=fees,
        )
        
        assert len(opportunities) > 0
        
        opp = opportunities[0]
        assert "buy_exchange" in opp.metadata
        assert "sell_exchange" in opp.metadata
        assert "spread_bps" in opp.metadata
    
    @pytest.mark.asyncio
    async def test_opportunity_legs_correct(self, detector, profitable_prices):
        """Test that opportunity legs are correctly set up."""
        trigger = profitable_prices["binance"]
        fees = {"binance": Decimal("0.001"), "coinbase": Decimal("0.001")}
        
        opportunities = await detector.detect(
            prices=profitable_prices,
            orderbooks={},
            trigger=trigger,
            fees=fees,
        )
        
        assert len(opportunities) > 0
        
        opp = opportunities[0]
        buy_leg = next(l for l in opp.legs if l.side.value == "buy")
        sell_leg = next(l for l in opp.legs if l.side.value == "sell")
        
        # Buy on exchange with lower ask
        assert buy_leg.exchange == "binance"
        assert buy_leg.expected_price == Decimal("42010")
        
        # Sell on exchange with higher bid
        assert sell_leg.exchange == "coinbase"
        assert sell_leg.expected_price == Decimal("42150")
