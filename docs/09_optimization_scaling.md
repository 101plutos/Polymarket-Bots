# Stage 9: Optimization & Scaling

## Overview

This document details performance optimization strategies, latency reduction techniques, and scaling approaches for the arbitrage bot system. High-frequency trading requires extreme attention to performance at every layer.

---

## 1. Performance Optimization Goals

### 1.1 Target Metrics

| Metric | Current Target | Optimal Target | Critical Threshold |
|--------|---------------|----------------|-------------------|
| Price Update Latency | < 10ms | < 5ms | > 50ms |
| Opportunity Detection | < 5ms | < 2ms | > 20ms |
| Trade Execution (CEX) | < 100ms | < 50ms | > 500ms |
| Trade Execution (DEX) | < 2s | < 1s | > 5s |
| End-to-End Latency | < 200ms | < 100ms | > 1s |
| Message Bus Latency | < 1ms | < 0.5ms | > 5ms |
| Database Write | < 10ms | < 5ms | > 50ms |

### 1.2 Optimization Layers

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                        OPTIMIZATION STACK                                    │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  ┌─────────────────────────────────────────────────────────────────────┐    │
│  │  ALGORITHM OPTIMIZATION                                              │    │
│  │  • Detection algorithms   • Data structures   • Caching strategies  │    │
│  └─────────────────────────────────────────────────────────────────────┘    │
│                                    │                                         │
│  ┌─────────────────────────────────────────────────────────────────────┐    │
│  │  CODE OPTIMIZATION                                                   │    │
│  │  • Async patterns   • Memory management   • Hot path optimization   │    │
│  └─────────────────────────────────────────────────────────────────────┘    │
│                                    │                                         │
│  ┌─────────────────────────────────────────────────────────────────────┐    │
│  │  RUNTIME OPTIMIZATION                                                │    │
│  │  • uvloop event loop   • Connection pooling   • JIT compilation     │    │
│  └─────────────────────────────────────────────────────────────────────┘    │
│                                    │                                         │
│  ┌─────────────────────────────────────────────────────────────────────┐    │
│  │  NETWORK OPTIMIZATION                                                │    │
│  │  • Co-location   • TCP tuning   • Connection reuse   • HTTP/2       │    │
│  └─────────────────────────────────────────────────────────────────────┘    │
│                                    │                                         │
│  ┌─────────────────────────────────────────────────────────────────────┐    │
│  │  INFRASTRUCTURE OPTIMIZATION                                         │    │
│  │  • Server placement   • Resource allocation   • OS tuning           │    │
│  └─────────────────────────────────────────────────────────────────────┘    │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Algorithm Optimization

### 2.1 Optimized Data Structures

```python
# src/arbitrage_bot/optimizations/data_structures.py

from decimal import Decimal
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass
from collections import OrderedDict
import heapq
import time


@dataclass(slots=True)  # Use slots for memory efficiency
class OptimizedPriceUpdate:
    """Memory-efficient price update using slots"""
    exchange: str
    symbol: str
    bid: Decimal
    ask: Decimal
    bid_size: Decimal
    ask_size: Decimal
    timestamp: int


class PriceCache:
    """
    Optimized price cache with O(1) lookups and automatic expiry.
    Uses dict with tuple keys for fast access.
    """
    
    __slots__ = ['_data', '_timestamps', '_ttl_ms', '_max_size']
    
    def __init__(self, ttl_ms: int = 5000, max_size: int = 10000):
        self._data: Dict[Tuple[str, str], OptimizedPriceUpdate] = {}
        self._timestamps: Dict[Tuple[str, str], int] = {}
        self._ttl_ms = ttl_ms
        self._max_size = max_size
    
    def set(self, update: OptimizedPriceUpdate) -> None:
        """Set price with O(1) complexity"""
        key = (update.exchange, update.symbol)
        self._data[key] = update
        self._timestamps[key] = update.timestamp
        
        # Evict if over size limit (simplified LRU)
        if len(self._data) > self._max_size:
            self._evict_oldest()
    
    def get(self, exchange: str, symbol: str) -> Optional[OptimizedPriceUpdate]:
        """Get price with O(1) complexity and TTL check"""
        key = (exchange, symbol)
        update = self._data.get(key)
        
        if update is None:
            return None
        
        # Check TTL
        now = int(time.time() * 1000)
        if now - self._timestamps[key] > self._ttl_ms:
            del self._data[key]
            del self._timestamps[key]
            return None
        
        return update
    
    def get_all_for_symbol(self, symbol: str) -> Dict[str, OptimizedPriceUpdate]:
        """Get all prices for a symbol across exchanges"""
        result = {}
        now = int(time.time() * 1000)
        
        for (exchange, sym), update in self._data.items():
            if sym == symbol and now - self._timestamps[(exchange, sym)] <= self._ttl_ms:
                result[exchange] = update
        
        return result
    
    def _evict_oldest(self) -> None:
        """Evict oldest entries"""
        if not self._timestamps:
            return
        
        # Find oldest
        oldest_key = min(self._timestamps, key=self._timestamps.get)
        del self._data[oldest_key]
        del self._timestamps[oldest_key]


class BestPriceTracker:
    """
    Tracks best bid/ask across exchanges with O(log n) updates.
    Uses heaps for efficient min/max tracking.
    """
    
    def __init__(self):
        # Max heap for bids (negate values), Min heap for asks
        self._bid_heaps: Dict[str, List[Tuple[Decimal, str]]] = {}  # symbol -> [(neg_price, exchange)]
        self._ask_heaps: Dict[str, List[Tuple[Decimal, str]]] = {}  # symbol -> [(price, exchange)]
        self._current_prices: Dict[Tuple[str, str], Tuple[Decimal, Decimal]] = {}  # (exchange, symbol) -> (bid, ask)
    
    def update(self, update: OptimizedPriceUpdate) -> Tuple[bool, Optional[Decimal]]:
        """
        Update price and return if new arbitrage spread exists.
        Returns (has_opportunity, spread_pct)
        """
        symbol = update.symbol
        exchange = update.exchange
        
        # Initialize heaps if needed
        if symbol not in self._bid_heaps:
            self._bid_heaps[symbol] = []
            self._ask_heaps[symbol] = []
        
        # Store current price
        self._current_prices[(exchange, symbol)] = (update.bid, update.ask)
        
        # Add to heaps (we can't efficiently remove from heaps, so we verify on read)
        heapq.heappush(self._bid_heaps[symbol], (-update.bid, exchange))
        heapq.heappush(self._ask_heaps[symbol], (update.ask, exchange))
        
        # Get best prices (lazy deletion)
        best_bid, bid_exchange = self._get_best_bid(symbol)
        best_ask, ask_exchange = self._get_best_ask(symbol)
        
        if best_bid is None or best_ask is None:
            return False, None
        
        # Check for arbitrage (best bid > best ask on different exchanges)
        if bid_exchange != ask_exchange and best_bid > best_ask:
            spread = (best_bid - best_ask) / best_ask
            return True, spread
        
        return False, None
    
    def _get_best_bid(self, symbol: str) -> Tuple[Optional[Decimal], Optional[str]]:
        """Get best bid with lazy deletion of stale entries"""
        heap = self._bid_heaps.get(symbol, [])
        
        while heap:
            neg_price, exchange = heap[0]
            current = self._current_prices.get((exchange, symbol))
            
            if current and current[0] == -neg_price:
                return -neg_price, exchange
            
            heapq.heappop(heap)
        
        return None, None
    
    def _get_best_ask(self, symbol: str) -> Tuple[Optional[Decimal], Optional[str]]:
        """Get best ask with lazy deletion of stale entries"""
        heap = self._ask_heaps.get(symbol, [])
        
        while heap:
            price, exchange = heap[0]
            current = self._current_prices.get((exchange, symbol))
            
            if current and current[1] == price:
                return price, exchange
            
            heapq.heappop(heap)
        
        return None, None
    
    def get_spread(self, symbol: str) -> Optional[Dict]:
        """Get current spread information"""
        best_bid, bid_exchange = self._get_best_bid(symbol)
        best_ask, ask_exchange = self._get_best_ask(symbol)
        
        if best_bid is None or best_ask is None:
            return None
        
        return {
            "symbol": symbol,
            "best_bid": best_bid,
            "bid_exchange": bid_exchange,
            "best_ask": best_ask,
            "ask_exchange": ask_exchange,
            "spread": best_bid - best_ask,
            "spread_pct": (best_bid - best_ask) / best_ask if best_ask else Decimal("0")
        }
```

### 2.2 Optimized Detection Algorithm

```python
# src/arbitrage_bot/optimizations/fast_detector.py

from decimal import Decimal
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
import numpy as np
from numba import jit, float64
import asyncio


@dataclass
class FastOpportunity:
    """Lightweight opportunity for fast processing"""
    __slots__ = ['symbol', 'buy_exchange', 'sell_exchange', 'buy_price', 
                 'sell_price', 'spread_pct', 'max_size', 'timestamp']
    
    symbol: str
    buy_exchange: str
    sell_exchange: str
    buy_price: Decimal
    sell_price: Decimal
    spread_pct: float
    max_size: Decimal
    timestamp: int


# JIT-compiled spread calculation for numpy arrays
@jit(float64[:](float64[:], float64[:]), nopython=True, cache=True)
def calculate_spreads_jit(bids: np.ndarray, asks: np.ndarray) -> np.ndarray:
    """
    Calculate spreads between all bid/ask pairs.
    Uses JIT compilation for maximum speed.
    
    Returns flattened array of spreads: spread[i*n + j] = bids[i] - asks[j]
    """
    n = len(bids)
    m = len(asks)
    spreads = np.empty(n * m, dtype=np.float64)
    
    for i in range(n):
        for j in range(m):
            spreads[i * m + j] = (bids[i] - asks[j]) / asks[j]
    
    return spreads


@jit(nopython=True, cache=True)
def find_profitable_pairs_jit(
    spreads: np.ndarray,
    n_exchanges: int,
    min_spread: float
) -> List[Tuple[int, int, float]]:
    """
    Find all profitable exchange pairs from spread matrix.
    """
    profitable = []
    
    for i in range(n_exchanges):
        for j in range(n_exchanges):
            if i != j:  # Different exchanges
                spread = spreads[i * n_exchanges + j]
                if spread > min_spread:
                    profitable.append((i, j, spread))
    
    return profitable


class FastCrossExchangeDetector:
    """
    High-performance cross-exchange arbitrage detector using
    NumPy arrays and JIT compilation.
    """
    
    def __init__(
        self,
        exchanges: List[str],
        min_profit_pct: float = 0.001,
        fee_pct: float = 0.001
    ):
        self.exchanges = exchanges
        self.exchange_indices = {ex: i for i, ex in enumerate(exchanges)}
        self.min_profit_pct = min_profit_pct
        self.fee_pct = fee_pct
        self.n_exchanges = len(exchanges)
        
        # Pre-allocated arrays for each symbol
        self._bid_arrays: Dict[str, np.ndarray] = {}
        self._ask_arrays: Dict[str, np.ndarray] = {}
        self._size_arrays: Dict[str, np.ndarray] = {}
        self._valid_mask: Dict[str, np.ndarray] = {}
    
    def _ensure_arrays(self, symbol: str) -> None:
        """Ensure arrays exist for symbol"""
        if symbol not in self._bid_arrays:
            self._bid_arrays[symbol] = np.zeros(self.n_exchanges, dtype=np.float64)
            self._ask_arrays[symbol] = np.full(self.n_exchanges, np.inf, dtype=np.float64)
            self._size_arrays[symbol] = np.zeros(self.n_exchanges, dtype=np.float64)
            self._valid_mask[symbol] = np.zeros(self.n_exchanges, dtype=np.bool_)
    
    def update_price(
        self,
        exchange: str,
        symbol: str,
        bid: float,
        ask: float,
        size: float
    ) -> None:
        """Update price arrays for an exchange"""
        self._ensure_arrays(symbol)
        
        idx = self.exchange_indices.get(exchange)
        if idx is None:
            return
        
        self._bid_arrays[symbol][idx] = bid
        self._ask_arrays[symbol][idx] = ask
        self._size_arrays[symbol][idx] = size
        self._valid_mask[symbol][idx] = True
    
    def detect(self, symbol: str) -> List[FastOpportunity]:
        """
        Detect arbitrage opportunities for a symbol.
        Uses JIT-compiled functions for maximum speed.
        """
        if symbol not in self._bid_arrays:
            return []
        
        bids = self._bid_arrays[symbol]
        asks = self._ask_arrays[symbol]
        sizes = self._size_arrays[symbol]
        valid = self._valid_mask[symbol]
        
        # Calculate minimum profitable spread (accounting for fees)
        min_spread = self.min_profit_pct + (2 * self.fee_pct)
        
        # Use JIT-compiled spread calculation
        spreads = calculate_spreads_jit(bids, asks)
        
        opportunities = []
        timestamp = int(asyncio.get_event_loop().time() * 1000)
        
        # Find profitable pairs
        for i in range(self.n_exchanges):
            if not valid[i]:
                continue
            
            for j in range(self.n_exchanges):
                if i == j or not valid[j]:
                    continue
                
                spread = spreads[i * self.n_exchanges + j]
                
                if spread > min_spread:
                    # Buy on j (lower ask), sell on i (higher bid)
                    max_size = min(sizes[i], sizes[j])
                    
                    opportunities.append(FastOpportunity(
                        symbol=symbol,
                        buy_exchange=self.exchanges[j],
                        sell_exchange=self.exchanges[i],
                        buy_price=Decimal(str(asks[j])),
                        sell_price=Decimal(str(bids[i])),
                        spread_pct=spread,
                        max_size=Decimal(str(max_size)),
                        timestamp=timestamp
                    ))
        
        # Sort by spread (highest first)
        opportunities.sort(key=lambda x: x.spread_pct, reverse=True)
        
        return opportunities


class TriangularPathFinder:
    """
    Optimized triangular arbitrage path finder using
    adjacency matrix representation.
    """
    
    def __init__(self, symbols: List[str]):
        # Build currency graph
        self.currencies = set()
        self.pairs: Dict[Tuple[str, str], str] = {}  # (base, quote) -> symbol
        
        for symbol in symbols:
            base, quote = symbol.split("/")
            self.currencies.add(base)
            self.currencies.add(quote)
            self.pairs[(base, quote)] = symbol
        
        self.currency_list = list(self.currencies)
        self.currency_indices = {c: i for i, c in enumerate(self.currency_list)}
        self.n_currencies = len(self.currency_list)
        
        # Pre-compute all triangular paths
        self._triangular_paths = self._find_all_triangular_paths()
    
    def _find_all_triangular_paths(self) -> List[List[Tuple[str, str, bool]]]:
        """
        Pre-compute all valid triangular paths.
        Each path is: [(pair1, symbol1, is_buy), (pair2, symbol2, is_buy), (pair3, symbol3, is_buy)]
        """
        paths = []
        
        for start in self.currency_list:
            # Find all paths: start -> mid -> end -> start
            for mid in self.currency_list:
                if mid == start:
                    continue
                
                # First leg: start -> mid
                leg1 = self._get_leg(start, mid)
                if leg1 is None:
                    continue
                
                for end in self.currency_list:
                    if end == start or end == mid:
                        continue
                    
                    # Second leg: mid -> end
                    leg2 = self._get_leg(mid, end)
                    if leg2 is None:
                        continue
                    
                    # Third leg: end -> start
                    leg3 = self._get_leg(end, start)
                    if leg3 is None:
                        continue
                    
                    paths.append([leg1, leg2, leg3])
        
        return paths
    
    def _get_leg(self, from_currency: str, to_currency: str) -> Optional[Tuple[str, str, bool]]:
        """
        Get trading leg to convert from_currency to to_currency.
        Returns (pair, symbol, is_buy)
        """
        # Direct pair exists
        if (from_currency, to_currency) in self.pairs:
            symbol = self.pairs[(from_currency, to_currency)]
            return ((from_currency, to_currency), symbol, False)  # Sell base for quote
        
        # Reverse pair exists
        if (to_currency, from_currency) in self.pairs:
            symbol = self.pairs[(to_currency, from_currency)]
            return ((to_currency, from_currency), symbol, True)  # Buy base with quote
        
        return None
    
    def get_paths(self) -> List[List[Tuple[str, str, bool]]]:
        """Get pre-computed triangular paths"""
        return self._triangular_paths
```

---

## 3. Code-Level Optimizations

### 3.1 Async Optimization Patterns

```python
# src/arbitrage_bot/optimizations/async_patterns.py

import asyncio
from typing import List, Any, Callable, Coroutine, TypeVar
from functools import wraps
import time

T = TypeVar('T')


class AsyncBatcher:
    """
    Batches async operations for efficiency.
    Useful for database writes and API calls.
    """
    
    def __init__(
        self,
        batch_size: int = 100,
        flush_interval: float = 0.1,  # 100ms
        processor: Callable[[List[Any]], Coroutine]
    ):
        self.batch_size = batch_size
        self.flush_interval = flush_interval
        self.processor = processor
        self._buffer: List[Any] = []
        self._lock = asyncio.Lock()
        self._last_flush = time.monotonic()
        self._flush_task: asyncio.Task = None
    
    async def add(self, item: Any) -> None:
        """Add item to batch"""
        async with self._lock:
            self._buffer.append(item)
            
            if len(self._buffer) >= self.batch_size:
                await self._flush()
            elif self._flush_task is None:
                self._flush_task = asyncio.create_task(self._scheduled_flush())
    
    async def _scheduled_flush(self) -> None:
        """Flush after interval"""
        await asyncio.sleep(self.flush_interval)
        async with self._lock:
            await self._flush()
            self._flush_task = None
    
    async def _flush(self) -> None:
        """Flush buffer to processor"""
        if not self._buffer:
            return
        
        batch = self._buffer
        self._buffer = []
        self._last_flush = time.monotonic()
        
        await self.processor(batch)
    
    async def flush(self) -> None:
        """Manual flush"""
        async with self._lock:
            await self._flush()
            if self._flush_task:
                self._flush_task.cancel()
                self._flush_task = None


class ParallelExecutor:
    """
    Execute multiple coroutines in parallel with concurrency limit.
    """
    
    def __init__(self, max_concurrency: int = 10):
        self.semaphore = asyncio.Semaphore(max_concurrency)
    
    async def execute(
        self,
        coroutines: List[Coroutine[Any, Any, T]]
    ) -> List[T]:
        """Execute coroutines with concurrency limit"""
        async def limited_coro(coro: Coroutine) -> T:
            async with self.semaphore:
                return await coro
        
        return await asyncio.gather(
            *[limited_coro(coro) for coro in coroutines],
            return_exceptions=True
        )
    
    async def execute_first(
        self,
        coroutines: List[Coroutine[Any, Any, T]],
        predicate: Callable[[T], bool] = lambda x: x is not None
    ) -> T:
        """Execute and return first result matching predicate"""
        pending = set()
        
        for coro in coroutines:
            task = asyncio.create_task(coro)
            pending.add(task)
        
        while pending:
            done, pending = await asyncio.wait(
                pending,
                return_when=asyncio.FIRST_COMPLETED
            )
            
            for task in done:
                try:
                    result = task.result()
                    if predicate(result):
                        # Cancel remaining tasks
                        for p in pending:
                            p.cancel()
                        return result
                except Exception:
                    continue
        
        return None


def debounce(wait: float):
    """
    Debounce decorator for async functions.
    Delays execution until wait period has passed without new calls.
    """
    def decorator(func: Callable) -> Callable:
        pending_task = None
        
        @wraps(func)
        async def wrapper(*args, **kwargs):
            nonlocal pending_task
            
            if pending_task:
                pending_task.cancel()
            
            async def delayed():
                await asyncio.sleep(wait)
                return await func(*args, **kwargs)
            
            pending_task = asyncio.create_task(delayed())
            return await pending_task
        
        return wrapper
    return decorator


def throttle(rate: float):
    """
    Throttle decorator - limits calls to rate per second.
    """
    def decorator(func: Callable) -> Callable:
        min_interval = 1.0 / rate
        last_call = 0.0
        lock = asyncio.Lock()
        
        @wraps(func)
        async def wrapper(*args, **kwargs):
            nonlocal last_call
            
            async with lock:
                now = time.monotonic()
                elapsed = now - last_call
                
                if elapsed < min_interval:
                    await asyncio.sleep(min_interval - elapsed)
                
                last_call = time.monotonic()
                return await func(*args, **kwargs)
        
        return wrapper
    return decorator


class ConnectionPool:
    """
    Generic async connection pool for reusing connections.
    """
    
    def __init__(
        self,
        factory: Callable[[], Coroutine],
        min_size: int = 1,
        max_size: int = 10,
        max_idle_time: float = 300  # 5 minutes
    ):
        self.factory = factory
        self.min_size = min_size
        self.max_size = max_size
        self.max_idle_time = max_idle_time
        
        self._pool: asyncio.Queue = asyncio.Queue(maxsize=max_size)
        self._size = 0
        self._lock = asyncio.Lock()
    
    async def initialize(self) -> None:
        """Initialize pool with minimum connections"""
        for _ in range(self.min_size):
            conn = await self.factory()
            await self._pool.put((conn, time.monotonic()))
            self._size += 1
    
    async def acquire(self):
        """Acquire a connection from pool"""
        while True:
            try:
                conn, created_at = self._pool.get_nowait()
                
                # Check if connection is too old
                if time.monotonic() - created_at > self.max_idle_time:
                    self._size -= 1
                    continue
                
                return conn
            
            except asyncio.QueueEmpty:
                async with self._lock:
                    if self._size < self.max_size:
                        conn = await self.factory()
                        self._size += 1
                        return conn
                
                # Wait for available connection
                conn, _ = await self._pool.get()
                return conn
    
    async def release(self, conn) -> None:
        """Release connection back to pool"""
        try:
            self._pool.put_nowait((conn, time.monotonic()))
        except asyncio.QueueFull:
            # Pool is full, discard connection
            self._size -= 1
```

### 3.2 Memory Optimization

```python
# src/arbitrage_bot/optimizations/memory.py

from typing import Dict, Any, Iterator
import sys
from collections import OrderedDict
from weakref import WeakValueDictionary
import gc


class LRUCache:
    """
    Memory-efficient LRU cache with size limit.
    """
    
    def __init__(self, max_size: int = 1000, max_memory_mb: float = 100):
        self._cache: OrderedDict = OrderedDict()
        self._max_size = max_size
        self._max_memory = max_memory_mb * 1024 * 1024  # Convert to bytes
        self._current_memory = 0
    
    def get(self, key: str) -> Any:
        """Get item and move to end (most recently used)"""
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        return None
    
    def set(self, key: str, value: Any) -> None:
        """Set item with memory tracking"""
        value_size = sys.getsizeof(value)
        
        # Remove if exists
        if key in self._cache:
            old_size = sys.getsizeof(self._cache[key])
            self._current_memory -= old_size
            del self._cache[key]
        
        # Evict until we have space
        while (
            len(self._cache) >= self._max_size or 
            self._current_memory + value_size > self._max_memory
        ):
            if not self._cache:
                break
            
            oldest_key, oldest_value = self._cache.popitem(last=False)
            self._current_memory -= sys.getsizeof(oldest_value)
        
        self._cache[key] = value
        self._current_memory += value_size
    
    def clear(self) -> None:
        """Clear cache"""
        self._cache.clear()
        self._current_memory = 0
    
    @property
    def memory_usage(self) -> float:
        """Current memory usage in MB"""
        return self._current_memory / (1024 * 1024)


class ObjectPool:
    """
    Object pool for reusing frequently created objects.
    Reduces GC pressure and allocation overhead.
    """
    
    def __init__(
        self,
        factory: callable,
        reset_fn: callable = None,
        initial_size: int = 10,
        max_size: int = 100
    ):
        self.factory = factory
        self.reset_fn = reset_fn or (lambda x: x)
        self.max_size = max_size
        
        self._pool = []
        
        # Pre-allocate
        for _ in range(initial_size):
            self._pool.append(factory())
    
    def acquire(self) -> Any:
        """Acquire object from pool or create new"""
        if self._pool:
            return self._pool.pop()
        return self.factory()
    
    def release(self, obj: Any) -> None:
        """Release object back to pool"""
        if len(self._pool) < self.max_size:
            self.reset_fn(obj)
            self._pool.append(obj)


class CircularBuffer:
    """
    Fixed-size circular buffer for streaming data.
    No memory reallocation after initialization.
    """
    
    def __init__(self, size: int):
        self._buffer = [None] * size
        self._size = size
        self._head = 0
        self._count = 0
    
    def append(self, item: Any) -> None:
        """Append item (overwrites oldest if full)"""
        self._buffer[self._head] = item
        self._head = (self._head + 1) % self._size
        self._count = min(self._count + 1, self._size)
    
    def __iter__(self) -> Iterator:
        """Iterate from oldest to newest"""
        if self._count < self._size:
            start = 0
        else:
            start = self._head
        
        for i in range(self._count):
            yield self._buffer[(start + i) % self._size]
    
    def __len__(self) -> int:
        return self._count
    
    @property
    def latest(self) -> Any:
        """Get most recent item"""
        if self._count == 0:
            return None
        return self._buffer[(self._head - 1) % self._size]


def optimize_gc():
    """
    Configure garbage collector for trading workloads.
    """
    # Disable automatic GC
    gc.disable()
    
    # Set thresholds (higher = less frequent collection)
    gc.set_threshold(50000, 500, 100)
    
    # Return function to manually trigger GC
    def manual_gc():
        gc.collect(0)  # Generation 0 only (fast)
    
    return manual_gc


def periodic_gc(interval_seconds: float = 60):
    """
    Decorator for periodic GC during idle periods.
    """
    import asyncio
    
    async def gc_task():
        while True:
            await asyncio.sleep(interval_seconds)
            gc.collect(1)  # Generation 0 and 1
    
    return gc_task
```

---

## 4. Network Optimization

### 4.1 HTTP Client Optimization

```python
# src/arbitrage_bot/optimizations/http_client.py

import aiohttp
from aiohttp import TCPConnector, ClientTimeout
from typing import Dict, Optional
import ssl


def create_optimized_session(
    max_connections: int = 100,
    per_host_limit: int = 30,
    keepalive_timeout: int = 60,
    read_timeout: int = 10,
    connect_timeout: int = 5
) -> aiohttp.ClientSession:
    """
    Create an optimized aiohttp session for high-frequency requests.
    """
    # Configure TCP connector
    connector = TCPConnector(
        limit=max_connections,
        limit_per_host=per_host_limit,
        keepalive_timeout=keepalive_timeout,
        enable_cleanup_closed=True,
        force_close=False,  # Keep connections alive
        ssl=ssl.create_default_context(),
    )
    
    # Configure timeouts
    timeout = ClientTimeout(
        total=read_timeout + connect_timeout,
        connect=connect_timeout,
        sock_read=read_timeout
    )
    
    # Create session with optimized settings
    session = aiohttp.ClientSession(
        connector=connector,
        timeout=timeout,
        headers={
            "Connection": "keep-alive",
            "Accept-Encoding": "gzip, deflate",
        },
        raise_for_status=True
    )
    
    return session


class HTTPConnectionManager:
    """
    Manages HTTP connections to exchanges with per-exchange optimization.
    """
    
    def __init__(self):
        self._sessions: Dict[str, aiohttp.ClientSession] = {}
        self._configs: Dict[str, Dict] = {
            "binance": {
                "base_url": "https://api.binance.com",
                "max_connections": 50,
                "rate_limit": 1200  # per minute
            },
            "coinbase": {
                "base_url": "https://api.exchange.coinbase.com",
                "max_connections": 30,
                "rate_limit": 600
            },
            "kraken": {
                "base_url": "https://api.kraken.com",
                "max_connections": 20,
                "rate_limit": 60
            }
        }
    
    async def get_session(self, exchange: str) -> aiohttp.ClientSession:
        """Get or create optimized session for exchange"""
        if exchange not in self._sessions:
            config = self._configs.get(exchange, {})
            self._sessions[exchange] = create_optimized_session(
                max_connections=config.get("max_connections", 30),
                per_host_limit=config.get("max_connections", 30)
            )
        return self._sessions[exchange]
    
    async def close_all(self) -> None:
        """Close all sessions"""
        for session in self._sessions.values():
            await session.close()
        self._sessions.clear()
```

### 4.2 WebSocket Optimization

```python
# src/arbitrage_bot/optimizations/websocket.py

import asyncio
import aiohttp
from typing import Callable, Optional
import json
import time


class OptimizedWebSocket:
    """
    Optimized WebSocket client for exchange data streams.
    Features:
    - Automatic reconnection with exponential backoff
    - Message buffering
    - Latency tracking
    """
    
    def __init__(
        self,
        url: str,
        on_message: Callable,
        on_connect: Callable = None,
        heartbeat: float = 30,
        reconnect_delay: float = 1,
        max_reconnect_delay: float = 60
    ):
        self.url = url
        self.on_message = on_message
        self.on_connect = on_connect
        self.heartbeat = heartbeat
        self.reconnect_delay = reconnect_delay
        self.max_reconnect_delay = max_reconnect_delay
        
        self._ws: Optional[aiohttp.ClientWebSocketResponse] = None
        self._session: Optional[aiohttp.ClientSession] = None
        self._running = False
        self._current_delay = reconnect_delay
        
        # Metrics
        self._messages_received = 0
        self._last_message_time = 0
        self._latencies: list = []
    
    async def connect(self) -> None:
        """Establish WebSocket connection"""
        self._running = True
        
        while self._running:
            try:
                self._session = aiohttp.ClientSession()
                self._ws = await self._session.ws_connect(
                    self.url,
                    heartbeat=self.heartbeat,
                    compress=15  # Enable compression
                )
                
                self._current_delay = self.reconnect_delay
                
                if self.on_connect:
                    await self.on_connect(self._ws)
                
                await self._receive_loop()
                
            except aiohttp.WSServerHandshakeError as e:
                print(f"WebSocket handshake failed: {e}")
                await self._handle_disconnect()
            except Exception as e:
                print(f"WebSocket error: {e}")
                await self._handle_disconnect()
    
    async def _receive_loop(self) -> None:
        """Main message receive loop"""
        async for msg in self._ws:
            if msg.type == aiohttp.WSMsgType.TEXT:
                receive_time = time.monotonic()
                self._messages_received += 1
                
                try:
                    data = json.loads(msg.data)
                    
                    # Track latency if message has timestamp
                    if "T" in data or "timestamp" in data:
                        msg_time = data.get("T") or data.get("timestamp")
                        if msg_time:
                            latency = time.time() * 1000 - msg_time
                            self._latencies.append(latency)
                            if len(self._latencies) > 1000:
                                self._latencies = self._latencies[-1000:]
                    
                    await self.on_message(data)
                    
                except json.JSONDecodeError:
                    await self.on_message(msg.data)
                
                self._last_message_time = receive_time
            
            elif msg.type == aiohttp.WSMsgType.ERROR:
                raise Exception(f"WebSocket error: {self._ws.exception()}")
    
    async def _handle_disconnect(self) -> None:
        """Handle disconnection with exponential backoff"""
        if self._ws and not self._ws.closed:
            await self._ws.close()
        if self._session:
            await self._session.close()
        
        if self._running:
            await asyncio.sleep(self._current_delay)
            self._current_delay = min(
                self._current_delay * 2,
                self.max_reconnect_delay
            )
    
    async def send(self, data: dict) -> None:
        """Send message through WebSocket"""
        if self._ws and not self._ws.closed:
            await self._ws.send_json(data)
    
    async def close(self) -> None:
        """Close WebSocket connection"""
        self._running = False
        if self._ws:
            await self._ws.close()
        if self._session:
            await self._session.close()
    
    @property
    def avg_latency(self) -> float:
        """Average message latency in ms"""
        if not self._latencies:
            return 0
        return sum(self._latencies) / len(self._latencies)
    
    @property
    def p99_latency(self) -> float:
        """P99 message latency in ms"""
        if not self._latencies:
            return 0
        sorted_latencies = sorted(self._latencies)
        idx = int(len(sorted_latencies) * 0.99)
        return sorted_latencies[idx]
```

---

## 5. Infrastructure Scaling

### 5.1 Horizontal Scaling Architecture

```
┌─────────────────────────────────────────────────────────────────────────────────────────┐
│                         SCALED ARCHITECTURE                                              │
├─────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                          │
│  ┌─────────────────────────────────────────────────────────────────────────────────┐    │
│  │                        DATA COLLECTION TIER (Scalable)                           │    │
│  │  ┌─────────┐  ┌─────────┐  ┌─────────┐  ┌─────────┐  ┌─────────┐              │    │
│  │  │Collector│  │Collector│  │Collector│  │Collector│  │Collector│              │    │
│  │  │Binance  │  │Coinbase │  │ Kraken  │  │  OKX    │  │  DEX    │              │    │
│  │  └────┬────┘  └────┬────┘  └────┬────┘  └────┬────┘  └────┬────┘              │    │
│  └───────┼───────────┼───────────┼───────────┼───────────┼──────────────────────┘    │
│          └───────────┴───────────┼───────────┴───────────┘                            │
│                                  ▼                                                     │
│  ┌─────────────────────────────────────────────────────────────────────────────────┐    │
│  │                           MESSAGE BUS (Redis Cluster)                            │    │
│  │  ┌───────────┐  ┌───────────┐  ┌───────────┐                                   │    │
│  │  │  Master   │  │  Master   │  │  Master   │                                   │    │
│  │  │  Shard 1  │  │  Shard 2  │  │  Shard 3  │                                   │    │
│  │  │  + Replica│  │  + Replica│  │  + Replica│                                   │    │
│  │  └───────────┘  └───────────┘  └───────────┘                                   │    │
│  └─────────────────────────────────┬───────────────────────────────────────────────┘    │
│                                    ▼                                                    │
│  ┌─────────────────────────────────────────────────────────────────────────────────┐    │
│  │                      DETECTION TIER (Scalable per Symbol)                        │    │
│  │  ┌──────────────────┐  ┌──────────────────┐  ┌──────────────────┐              │    │
│  │  │  Engine          │  │  Engine          │  │  Engine          │              │    │
│  │  │  BTC/USDT        │  │  ETH/USDT        │  │  SOL/USDT        │              │    │
│  │  │  + related pairs │  │  + related pairs │  │  + related pairs │              │    │
│  │  └────────┬─────────┘  └────────┬─────────┘  └────────┬─────────┘              │    │
│  └───────────┼──────────────────────┼──────────────────────┼────────────────────────┘    │
│              └──────────────────────┼──────────────────────┘                            │
│                                     ▼                                                   │
│  ┌─────────────────────────────────────────────────────────────────────────────────┐    │
│  │                    EXECUTION TIER (Limited - Risk Control)                       │    │
│  │  ┌──────────────────────────────────────────────────────────────────┐           │    │
│  │  │                   Single Executor Instance                        │           │    │
│  │  │     (Ensures no duplicate orders, maintains position state)       │           │    │
│  │  └──────────────────────────────────────────────────────────────────┘           │    │
│  └─────────────────────────────────────────────────────────────────────────────────┘    │
│                                                                                          │
└─────────────────────────────────────────────────────────────────────────────────────────┘
```

### 5.2 Redis Cluster Configuration

```yaml
# redis/cluster.conf

# Cluster configuration
cluster-enabled yes
cluster-config-file nodes.conf
cluster-node-timeout 5000
cluster-replica-validity-factor 10
cluster-migration-barrier 1
cluster-require-full-coverage yes

# Memory optimization
maxmemory 4gb
maxmemory-policy volatile-lru
lazyfree-lazy-eviction yes
lazyfree-lazy-expire yes

# Network optimization
tcp-backlog 511
tcp-keepalive 300
timeout 0

# Performance
io-threads 4
io-threads-do-reads yes
```

### 5.3 Database Partitioning

```sql
-- TimescaleDB partitioning for price history

-- Create hypertable with optimal chunk size
SELECT create_hypertable(
    'price_history',
    'time',
    chunk_time_interval => INTERVAL '4 hours',
    partitioning_column => 'symbol',
    number_partitions => 8
);

-- Enable compression for older data
ALTER TABLE price_history SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'exchange,symbol',
    timescaledb.compress_orderby = 'time DESC'
);

-- Add compression policy (compress chunks older than 1 day)
SELECT add_compression_policy('price_history', INTERVAL '1 day');

-- Add retention policy (delete data older than 30 days)
SELECT add_retention_policy('price_history', INTERVAL '30 days');

-- Create continuous aggregate for hourly OHLCV
CREATE MATERIALIZED VIEW price_hourly
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('1 hour', time) AS bucket,
    exchange,
    symbol,
    first(bid, time) AS open_bid,
    max(bid) AS high_bid,
    min(bid) AS low_bid,
    last(bid, time) AS close_bid,
    avg(bid) AS avg_bid,
    count(*) AS tick_count
FROM price_history
GROUP BY bucket, exchange, symbol;

-- Refresh policy for continuous aggregate
SELECT add_continuous_aggregate_policy('price_hourly',
    start_offset => INTERVAL '3 hours',
    end_offset => INTERVAL '1 hour',
    schedule_interval => INTERVAL '1 hour'
);
```

---

## 6. Performance Benchmarking

### 6.1 Benchmark Suite

```python
# tests/benchmarks/benchmark_detection.py

import asyncio
import time
from decimal import Decimal
import statistics
from typing import List
import random


class DetectionBenchmark:
    """Benchmark suite for arbitrage detection"""
    
    def __init__(self, detector, iterations: int = 10000):
        self.detector = detector
        self.iterations = iterations
        self.results: List[float] = []
    
    def generate_test_data(self, n_exchanges: int = 5):
        """Generate realistic test price data"""
        base_price = 42000.0
        spread = 0.001  # 0.1% typical spread
        
        data = []
        for _ in range(self.iterations):
            prices = {}
            for i in range(n_exchanges):
                exchange = f"exchange_{i}"
                # Add some variance between exchanges
                variance = random.uniform(-0.002, 0.002)
                mid = base_price * (1 + variance)
                prices[exchange] = {
                    "bid": mid * (1 - spread / 2),
                    "ask": mid * (1 + spread / 2),
                    "size": random.uniform(0.1, 10)
                }
            data.append(prices)
        
        return data
    
    async def run_benchmark(self) -> dict:
        """Run detection benchmark"""
        test_data = self.generate_test_data()
        
        # Warm up
        for _ in range(100):
            for exchange, prices in test_data[0].items():
                self.detector.update_price(
                    exchange, "BTC/USDT",
                    prices["bid"], prices["ask"], prices["size"]
                )
            self.detector.detect("BTC/USDT")
        
        # Benchmark
        self.results = []
        
        for prices in test_data:
            # Update prices
            for exchange, p in prices.items():
                self.detector.update_price(
                    exchange, "BTC/USDT",
                    p["bid"], p["ask"], p["size"]
                )
            
            # Time detection
            start = time.perf_counter_ns()
            self.detector.detect("BTC/USDT")
            end = time.perf_counter_ns()
            
            self.results.append((end - start) / 1_000_000)  # Convert to ms
        
        return {
            "iterations": self.iterations,
            "mean_ms": statistics.mean(self.results),
            "median_ms": statistics.median(self.results),
            "stdev_ms": statistics.stdev(self.results),
            "p95_ms": sorted(self.results)[int(self.iterations * 0.95)],
            "p99_ms": sorted(self.results)[int(self.iterations * 0.99)],
            "min_ms": min(self.results),
            "max_ms": max(self.results),
            "ops_per_second": 1000 / statistics.mean(self.results)
        }


async def run_all_benchmarks():
    """Run complete benchmark suite"""
    from arbitrage_bot.optimizations.fast_detector import FastCrossExchangeDetector
    
    exchanges = ["binance", "coinbase", "kraken", "okx", "bybit"]
    detector = FastCrossExchangeDetector(exchanges)
    
    benchmark = DetectionBenchmark(detector)
    results = await benchmark.run_benchmark()
    
    print("=" * 60)
    print("DETECTION BENCHMARK RESULTS")
    print("=" * 60)
    print(f"Iterations: {results['iterations']}")
    print(f"Mean latency: {results['mean_ms']:.4f} ms")
    print(f"Median latency: {results['median_ms']:.4f} ms")
    print(f"P95 latency: {results['p95_ms']:.4f} ms")
    print(f"P99 latency: {results['p99_ms']:.4f} ms")
    print(f"Operations/second: {results['ops_per_second']:.0f}")
    print("=" * 60)
    
    return results


if __name__ == "__main__":
    asyncio.run(run_all_benchmarks())
```

---

## Summary

This document covers comprehensive optimization and scaling strategies:

1. **Algorithm Optimization**: JIT-compiled detection, optimized data structures, pre-computed paths
2. **Code Optimization**: Async patterns, memory management, object pooling
3. **Network Optimization**: Connection pooling, WebSocket optimization, HTTP client tuning
4. **Infrastructure Scaling**: Horizontal scaling architecture, Redis clustering, database partitioning
5. **Benchmarking**: Performance measurement and tracking tools

Key performance targets:
- Detection latency: < 2ms
- Execution latency: < 100ms (CEX)
- Message bus latency: < 0.5ms
- > 100,000 price updates/second processing capacity

→ Proceed to **Stage 10: Continuous Learning & Feedback Loop**
