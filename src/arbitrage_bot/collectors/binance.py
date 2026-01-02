"""Binance exchange data collector."""

from decimal import Decimal
from typing import List, Dict, Optional, Any
import asyncio
import logging
import time
import json

import aiohttp

from arbitrage_bot.core.types import PriceUpdate, OrderBook, OrderBookLevel
from arbitrage_bot.collectors.base import BaseCollector


logger = logging.getLogger(__name__)


class BinanceCollector(BaseCollector):
    """
    Data collector for Binance exchange.
    
    Uses WebSocket streams for real-time price and orderbook updates.
    Supports both spot and futures markets.
    
    Example:
        collector = BinanceCollector()
        collector.on_price(handle_price)
        await collector.start(["BTC/USDT", "ETH/USDT"])
    """
    
    # Binance WebSocket endpoints
    WS_BASE_URL = "wss://stream.binance.com:9443/ws"
    WS_COMBINED_URL = "wss://stream.binance.com:9443/stream"
    REST_BASE_URL = "https://api.binance.com"
    
    def __init__(
        self,
        testnet: bool = False,
        orderbook_depth: int = 10
    ):
        super().__init__("binance")
        self.testnet = testnet
        self.orderbook_depth = orderbook_depth
        
        if testnet:
            self.WS_BASE_URL = "wss://testnet.binance.vision/ws"
            self.WS_COMBINED_URL = "wss://testnet.binance.vision/stream"
            self.REST_BASE_URL = "https://testnet.binance.vision"
        
        self._session: Optional[aiohttp.ClientSession] = None
        self._ws: Optional[aiohttp.ClientWebSocketResponse] = None
        self._reconnect_delay = 1
        self._max_reconnect_delay = 60
        self._symbol_map: Dict[str, str] = {}  # exchange symbol -> standard symbol
    
    async def start(self, symbols: List[str]) -> None:
        """Start collecting data for symbols."""
        if self._running:
            logger.warning("Collector already running")
            return
        
        self._running = True
        self._session = aiohttp.ClientSession()
        
        # Build symbol map
        for symbol in symbols:
            exchange_symbol = self._exchange_symbol(symbol)
            self._symbol_map[exchange_symbol.lower()] = symbol
            self._subscribed_symbols.add(symbol)
        
        # Start WebSocket connection
        self._tasks.append(
            asyncio.create_task(self._run_websocket())
        )
        
        logger.info(f"Binance collector started for {len(symbols)} symbols")
    
    async def stop(self) -> None:
        """Stop the collector."""
        self._running = False
        
        # Cancel all tasks
        for task in self._tasks:
            task.cancel()
        
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
        
        # Close WebSocket
        if self._ws and not self._ws.closed:
            await self._ws.close()
        
        # Close session
        if self._session:
            await self._session.close()
            self._session = None
        
        self._connected = False
        logger.info("Binance collector stopped")
    
    async def subscribe(self, symbols: List[str]) -> None:
        """Subscribe to additional symbols."""
        if not self._ws or self._ws.closed:
            logger.warning("WebSocket not connected, cannot subscribe")
            return
        
        # Build subscription message
        streams = []
        for symbol in symbols:
            exchange_symbol = self._exchange_symbol(symbol).lower()
            self._symbol_map[exchange_symbol] = symbol
            self._subscribed_symbols.add(symbol)
            
            streams.append(f"{exchange_symbol}@bookTicker")
            streams.append(f"{exchange_symbol}@depth{self.orderbook_depth}@100ms")
        
        subscribe_msg = {
            "method": "SUBSCRIBE",
            "params": streams,
            "id": int(time.time() * 1000)
        }
        
        await self._ws.send_json(subscribe_msg)
        logger.info(f"Subscribed to {len(symbols)} additional symbols")
    
    async def unsubscribe(self, symbols: List[str]) -> None:
        """Unsubscribe from symbols."""
        if not self._ws or self._ws.closed:
            return
        
        streams = []
        for symbol in symbols:
            exchange_symbol = self._exchange_symbol(symbol).lower()
            self._symbol_map.pop(exchange_symbol, None)
            self._subscribed_symbols.discard(symbol)
            
            streams.append(f"{exchange_symbol}@bookTicker")
            streams.append(f"{exchange_symbol}@depth{self.orderbook_depth}@100ms")
        
        unsubscribe_msg = {
            "method": "UNSUBSCRIBE",
            "params": streams,
            "id": int(time.time() * 1000)
        }
        
        await self._ws.send_json(unsubscribe_msg)
    
    async def _run_websocket(self) -> None:
        """Main WebSocket loop with reconnection."""
        while self._running:
            try:
                await self._connect_websocket()
                self._reconnect_delay = 1
                await self._receive_loop()
            except aiohttp.WSServerHandshakeError as e:
                logger.error(f"WebSocket handshake failed: {e}")
            except Exception as e:
                logger.error(f"WebSocket error: {e}")
            finally:
                self._connected = False
            
            if self._running:
                logger.info(f"Reconnecting in {self._reconnect_delay}s...")
                await asyncio.sleep(self._reconnect_delay)
                self._reconnect_delay = min(
                    self._reconnect_delay * 2,
                    self._max_reconnect_delay
                )
    
    async def _connect_websocket(self) -> None:
        """Connect to WebSocket and subscribe to streams."""
        # Build combined stream URL
        streams = []
        for symbol in self._subscribed_symbols:
            exchange_symbol = self._exchange_symbol(symbol).lower()
            streams.append(f"{exchange_symbol}@bookTicker")
            streams.append(f"{exchange_symbol}@depth{self.orderbook_depth}@100ms")
        
        url = f"{self.WS_COMBINED_URL}?streams={'/'.join(streams)}"
        
        self._ws = await self._session.ws_connect(
            url,
            heartbeat=30,
            receive_timeout=60
        )
        
        self._connected = True
        logger.info(f"Connected to Binance WebSocket with {len(streams)} streams")
    
    async def _receive_loop(self) -> None:
        """Process incoming WebSocket messages."""
        async for msg in self._ws:
            if msg.type == aiohttp.WSMsgType.TEXT:
                try:
                    data = json.loads(msg.data)
                    await self._handle_message(data)
                except json.JSONDecodeError as e:
                    logger.error(f"Failed to parse message: {e}")
                except Exception as e:
                    logger.error(f"Error handling message: {e}")
            
            elif msg.type == aiohttp.WSMsgType.ERROR:
                raise Exception(f"WebSocket error: {self._ws.exception()}")
            
            elif msg.type == aiohttp.WSMsgType.CLOSED:
                break
    
    async def _handle_message(self, data: Dict[str, Any]) -> None:
        """Handle incoming WebSocket message."""
        if "stream" not in data:
            return
        
        stream = data["stream"]
        payload = data["data"]
        
        if "@bookTicker" in stream:
            await self._handle_book_ticker(payload)
        elif "@depth" in stream:
            await self._handle_depth(payload)
    
    async def _handle_book_ticker(self, data: Dict[str, Any]) -> None:
        """Handle book ticker (best bid/ask) update."""
        exchange_symbol = data["s"].lower()
        standard_symbol = self._symbol_map.get(exchange_symbol)
        
        if not standard_symbol:
            return
        
        update = PriceUpdate(
            exchange=self.exchange_name,
            symbol=standard_symbol,
            bid=Decimal(data["b"]),
            ask=Decimal(data["a"]),
            bid_size=Decimal(data["B"]),
            ask_size=Decimal(data["A"]),
            timestamp=int(time.time() * 1000)
        )
        
        await self._notify_price(update)
    
    async def _handle_depth(self, data: Dict[str, Any]) -> None:
        """Handle order book depth update."""
        exchange_symbol = data.get("s", "").lower()
        if not exchange_symbol:
            # Extract from event type for partial depth
            return
        
        standard_symbol = self._symbol_map.get(exchange_symbol)
        if not standard_symbol:
            return
        
        bids = [
            OrderBookLevel(
                price=Decimal(level[0]),
                size=Decimal(level[1])
            )
            for level in data.get("bids", data.get("b", []))
        ]
        
        asks = [
            OrderBookLevel(
                price=Decimal(level[0]),
                size=Decimal(level[1])
            )
            for level in data.get("asks", data.get("a", []))
        ]
        
        orderbook = OrderBook(
            exchange=self.exchange_name,
            symbol=standard_symbol,
            bids=bids,
            asks=asks,
            timestamp=data.get("E", int(time.time() * 1000))
        )
        
        await self._notify_orderbook(orderbook)
    
    def _exchange_symbol(self, symbol: str) -> str:
        """Convert standard symbol to Binance format."""
        # BTC/USDT -> BTCUSDT
        return symbol.replace("/", "").upper()
    
    def _normalize_symbol(self, symbol: str) -> str:
        """Convert Binance symbol to standard format."""
        # BTCUSDT -> BTC/USDT (simplified, real impl would use exchange info)
        symbol = symbol.upper()
        if symbol.endswith("USDT"):
            return f"{symbol[:-4]}/USDT"
        elif symbol.endswith("BTC"):
            return f"{symbol[:-3]}/BTC"
        return symbol
