"""Base collector interface for exchange data collection."""

from abc import ABC, abstractmethod
from typing import List, Callable, Coroutine, Any, Optional, Set
import asyncio
import logging

from arbitrage_bot.core.types import PriceUpdate, OrderBook


logger = logging.getLogger(__name__)

# Type alias for callbacks
PriceCallback = Callable[[PriceUpdate], Coroutine[Any, Any, None]]
OrderBookCallback = Callable[[OrderBook], Coroutine[Any, Any, None]]


class BaseCollector(ABC):
    """
    Abstract base class for exchange data collectors.
    
    Collectors are responsible for:
    - Connecting to exchange data feeds (WebSocket/REST)
    - Normalizing data into standard formats
    - Notifying registered callbacks of updates
    
    Example usage:
        collector = BinanceCollector()
        collector.on_price(my_price_handler)
        await collector.start(["BTC/USDT", "ETH/USDT"])
    """
    
    def __init__(self, exchange_name: str):
        self.exchange_name = exchange_name
        self._price_callbacks: List[PriceCallback] = []
        self._orderbook_callbacks: List[OrderBookCallback] = []
        self._running = False
        self._connected = False
        self._subscribed_symbols: Set[str] = set()
        self._tasks: List[asyncio.Task] = []
    
    @abstractmethod
    async def start(self, symbols: List[str]) -> None:
        """
        Start collecting data for the specified symbols.
        
        Args:
            symbols: List of trading pair symbols (e.g., ["BTC/USDT"])
        """
        pass
    
    @abstractmethod
    async def stop(self) -> None:
        """Stop the collector and cleanup resources."""
        pass
    
    @abstractmethod
    async def subscribe(self, symbols: List[str]) -> None:
        """
        Subscribe to additional symbols.
        
        Args:
            symbols: List of symbols to subscribe to
        """
        pass
    
    @abstractmethod
    async def unsubscribe(self, symbols: List[str]) -> None:
        """
        Unsubscribe from symbols.
        
        Args:
            symbols: List of symbols to unsubscribe from
        """
        pass
    
    def on_price(self, callback: PriceCallback) -> None:
        """
        Register a callback for price updates.
        
        Args:
            callback: Async function to call on each price update
        """
        self._price_callbacks.append(callback)
    
    def on_orderbook(self, callback: OrderBookCallback) -> None:
        """
        Register a callback for order book updates.
        
        Args:
            callback: Async function to call on each orderbook update
        """
        self._orderbook_callbacks.append(callback)
    
    async def _notify_price(self, update: PriceUpdate) -> None:
        """Notify all price callbacks of an update."""
        for callback in self._price_callbacks:
            try:
                await callback(update)
            except Exception as e:
                logger.error(
                    f"Error in price callback for {self.exchange_name}: {e}"
                )
    
    async def _notify_orderbook(self, orderbook: OrderBook) -> None:
        """Notify all orderbook callbacks of an update."""
        for callback in self._orderbook_callbacks:
            try:
                await callback(orderbook)
            except Exception as e:
                logger.error(
                    f"Error in orderbook callback for {self.exchange_name}: {e}"
                )
    
    @property
    def is_running(self) -> bool:
        """Check if collector is running."""
        return self._running
    
    @property
    def is_connected(self) -> bool:
        """Check if collector is connected."""
        return self._connected
    
    @property
    def subscribed_symbols(self) -> Set[str]:
        """Get set of subscribed symbols."""
        return self._subscribed_symbols.copy()
    
    def _normalize_symbol(self, symbol: str) -> str:
        """
        Normalize symbol to standard format.
        
        Default implementation assumes exchange uses "/" separator.
        Override for exchanges that use different formats.
        """
        return symbol.upper()
    
    def _exchange_symbol(self, symbol: str) -> str:
        """
        Convert standard symbol to exchange-specific format.
        
        Override for exchanges that use different formats.
        """
        return symbol.replace("/", "")
