"""Main arbitrage detection engine."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, List, Callable, Coroutine, Any, Optional, Set
import asyncio
import logging
import time
import uuid

from arbitrage_bot.core.types import (
    PriceUpdate,
    OrderBook,
    ArbitrageOpportunity,
    TradeLeg,
)
from arbitrage_bot.core.enums import ArbitrageStrategy, OrderSide, OrderType
from arbitrage_bot.config.settings import Settings, get_settings


logger = logging.getLogger(__name__)

OpportunityCallback = Callable[[ArbitrageOpportunity], Coroutine[Any, Any, None]]


@dataclass
class DetectorConfig:
    """Configuration for a detector."""
    min_profit_pct: Decimal
    max_staleness_ms: int
    enabled: bool = True


class ArbitrageEngine:
    """
    Main arbitrage detection engine.
    
    Coordinates multiple detection strategies and manages price/orderbook data.
    Detectors are run on each price update to find opportunities.
    
    Example:
        engine = ArbitrageEngine()
        engine.on_opportunity(handle_opportunity)
        
        # Feed price updates
        await engine.process_price(price_update)
    """
    
    def __init__(self, settings: Optional[Settings] = None):
        self.settings = settings or get_settings()
        
        # Price and orderbook caches
        # Structure: {symbol: {exchange: PriceUpdate}}
        self._prices: Dict[str, Dict[str, PriceUpdate]] = {}
        self._orderbooks: Dict[str, Dict[str, OrderBook]] = {}
        
        # Detectors
        self._detectors: Dict[str, Any] = {}
        
        # Callbacks
        self._opportunity_callbacks: List[OpportunityCallback] = []
        
        # Tracking
        self._opportunities_detected = 0
        self._last_opportunity_time = 0
        
        # Fees by exchange (simplified - would load from config)
        self._fees: Dict[str, Decimal] = {
            "binance": Decimal("0.001"),
            "coinbase": Decimal("0.004"),
            "kraken": Decimal("0.002"),
            "okx": Decimal("0.001"),
        }
    
    def register_detector(
        self,
        name: str,
        detector: Any,
        config: DetectorConfig
    ) -> None:
        """
        Register a detector strategy.
        
        Args:
            name: Unique name for the detector
            detector: Detector instance with detect() method
            config: Detector configuration
        """
        self._detectors[name] = {
            "detector": detector,
            "config": config
        }
        logger.info(f"Registered detector: {name}")
    
    def on_opportunity(self, callback: OpportunityCallback) -> None:
        """Register callback for detected opportunities."""
        self._opportunity_callbacks.append(callback)
    
    async def process_price(self, update: PriceUpdate) -> None:
        """
        Process a price update and run detection.
        
        Args:
            update: Price update to process
        """
        # Update cache
        if update.symbol not in self._prices:
            self._prices[update.symbol] = {}
        self._prices[update.symbol][update.exchange] = update
        
        # Run detection
        await self._run_detection(update)
    
    async def process_orderbook(self, orderbook: OrderBook) -> None:
        """
        Process an orderbook update.
        
        Args:
            orderbook: Orderbook to process
        """
        if orderbook.symbol not in self._orderbooks:
            self._orderbooks[orderbook.symbol] = {}
        self._orderbooks[orderbook.symbol][orderbook.exchange] = orderbook
    
    async def _run_detection(self, trigger: PriceUpdate) -> None:
        """Run all enabled detectors."""
        for name, entry in self._detectors.items():
            config = entry["config"]
            
            if not config.enabled:
                continue
            
            detector = entry["detector"]
            
            try:
                # Get prices for this symbol
                prices = self._prices.get(trigger.symbol, {})
                orderbooks = self._orderbooks.get(trigger.symbol, {})
                
                # Filter stale prices
                now = int(time.time() * 1000)
                fresh_prices = {
                    ex: p for ex, p in prices.items()
                    if now - p.timestamp < config.max_staleness_ms
                }
                
                if len(fresh_prices) < 2:
                    continue
                
                # Run detection
                opportunities = await detector.detect(
                    prices=fresh_prices,
                    orderbooks=orderbooks,
                    trigger=trigger,
                    fees=self._fees
                )
                
                # Filter by minimum profit
                for opp in opportunities:
                    if opp.net_profit_pct >= config.min_profit_pct:
                        await self._notify_opportunity(opp)
            
            except Exception as e:
                logger.error(f"Error in detector {name}: {e}")
    
    async def _notify_opportunity(self, opportunity: ArbitrageOpportunity) -> None:
        """Notify all callbacks of a detected opportunity."""
        self._opportunities_detected += 1
        self._last_opportunity_time = opportunity.detected_at
        
        for callback in self._opportunity_callbacks:
            try:
                await callback(opportunity)
            except Exception as e:
                logger.error(f"Error in opportunity callback: {e}")
    
    def get_price(self, symbol: str, exchange: str) -> Optional[PriceUpdate]:
        """Get latest price for a symbol on an exchange."""
        return self._prices.get(symbol, {}).get(exchange)
    
    def get_all_prices(self, symbol: str) -> Dict[str, PriceUpdate]:
        """Get all prices for a symbol across exchanges."""
        return self._prices.get(symbol, {}).copy()
    
    def get_exchanges_for_symbol(self, symbol: str) -> Set[str]:
        """Get set of exchanges that have prices for a symbol."""
        return set(self._prices.get(symbol, {}).keys())
    
    @property
    def stats(self) -> Dict[str, Any]:
        """Get engine statistics."""
        return {
            "opportunities_detected": self._opportunities_detected,
            "last_opportunity_time": self._last_opportunity_time,
            "symbols_tracked": len(self._prices),
            "detectors_active": sum(
                1 for e in self._detectors.values()
                if e["config"].enabled
            ),
        }
