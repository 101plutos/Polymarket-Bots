# Stage 5: Code Planning and Prototyping

## 🏗️ Module Implementation Details

---

## 1. Core Types Module (`src/arbitrage_bot/core/types.py`)

### Key Data Structures

```python
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Dict, List, Optional
import time


class OrderSide(Enum):
    BUY = "buy"
    SELL = "sell"


class OrderType(Enum):
    MARKET = "market"
    LIMIT = "limit"
    LIMIT_IOC = "limit_ioc"  # Immediate or cancel


class OrderStatus(Enum):
    PENDING = "pending"
    OPEN = "open"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    EXPIRED = "expired"


class ArbitrageStrategy(Enum):
    CROSS_EXCHANGE = "cross_exchange"
    TRIANGULAR = "triangular"
    DEX_CEX = "dex_cex"
    PREDICTION_MARKET = "prediction_market"
    STATISTICAL = "statistical"


class ExecutionMode(Enum):
    PARALLEL = "parallel"      # Execute all legs simultaneously
    SEQUENTIAL = "sequential"  # Execute one by one
    ATOMIC = "atomic"          # All or nothing (DEX only)


@dataclass
class PriceUpdate:
    """Normalized price update from any exchange."""
    exchange: str
    symbol: str
    bid: Decimal
    ask: Decimal
    bid_size: Decimal
    ask_size: Decimal
    timestamp: int  # Unix ms
    
    @property
    def mid_price(self) -> Decimal:
        return (self.bid + self.ask) / 2
    
    @property
    def spread(self) -> Decimal:
        return self.ask - self.bid
    
    @property
    def spread_pct(self) -> Decimal:
        return (self.spread / self.mid_price) * 100


@dataclass
class OrderBookLevel:
    """Single level in order book."""
    price: Decimal
    size: Decimal


@dataclass
class OrderBook:
    """Order book snapshot."""
    exchange: str
    symbol: str
    bids: List[OrderBookLevel]  # Sorted high to low
    asks: List[OrderBookLevel]  # Sorted low to high
    timestamp: int
    
    @property
    def best_bid(self) -> Optional[OrderBookLevel]:
        return self.bids[0] if self.bids else None
    
    @property
    def best_ask(self) -> Optional[OrderBookLevel]:
        return self.asks[0] if self.asks else None
    
    def get_executable_price(self, side: OrderSide, amount: Decimal) -> Optional[Decimal]:
        """Calculate average executable price for given amount."""
        levels = self.asks if side == OrderSide.BUY else self.bids
        remaining = amount
        total_cost = Decimal("0")
        
        for level in levels:
            fill_amount = min(remaining, level.size)
            total_cost += fill_amount * level.price
            remaining -= fill_amount
            if remaining <= 0:
                break
        
        if remaining > 0:
            return None  # Insufficient liquidity
        return total_cost / amount


@dataclass
class TradeLeg:
    """Single leg of an arbitrage trade."""
    exchange: str
    symbol: str
    side: OrderSide
    amount: Decimal
    expected_price: Decimal
    max_slippage: Decimal = Decimal("0.001")  # 0.1%
    
    @property
    def limit_price(self) -> Decimal:
        """Calculate limit price with slippage protection."""
        if self.side == OrderSide.BUY:
            return self.expected_price * (1 + self.max_slippage)
        return self.expected_price * (1 - self.max_slippage)


@dataclass
class ArbitrageOpportunity:
    """Detected arbitrage opportunity."""
    id: str
    strategy: ArbitrageStrategy
    legs: List[TradeLeg]
    gross_profit: Decimal
    total_fees: Decimal
    net_profit: Decimal
    net_profit_pct: Decimal
    required_capital: Decimal
    confidence: float  # 0-1
    detected_at: int
    valid_until: int
    metadata: Dict = field(default_factory=dict)
    
    @property
    def is_expired(self) -> bool:
        return int(time.time() * 1000) > self.valid_until
    
    @property
    def is_profitable(self) -> bool:
        return self.net_profit > 0


@dataclass
class Order:
    """Order to be placed on exchange."""
    id: str
    exchange: str
    symbol: str
    side: OrderSide
    type: OrderType
    amount: Decimal
    price: Optional[Decimal] = None
    time_in_force: str = "GTC"
    client_order_id: Optional[str] = None


@dataclass
class OrderResult:
    """Result of order execution."""
    order_id: str
    client_order_id: Optional[str]
    exchange: str
    symbol: str
    side: OrderSide
    status: OrderStatus
    requested_amount: Decimal
    filled_amount: Decimal
    average_price: Decimal
    fees: Decimal
    fee_currency: str
    timestamp: int
    raw_response: Dict = field(default_factory=dict)


@dataclass
class ExecutionResult:
    """Result of full arbitrage execution."""
    opportunity_id: str
    strategy: ArbitrageStrategy
    success: bool
    legs: List[OrderResult]
    expected_profit: Decimal
    actual_profit: Decimal
    total_fees: Decimal
    execution_time_ms: int
    errors: List[str] = field(default_factory=list)


@dataclass
class Balance:
    """Asset balance on exchange."""
    asset: str
    free: Decimal
    locked: Decimal
    
    @property
    def total(self) -> Decimal:
        return self.free + self.locked


@dataclass
class FeeStructure:
    """Exchange fee structure."""
    maker_fee: Decimal
    taker_fee: Decimal
    withdrawal_fees: Dict[str, Decimal] = field(default_factory=dict)
```

---

## 2. Configuration Module (`src/arbitrage_bot/config/settings.py`)

```python
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Optional
import os
import yaml


@dataclass
class ExchangeConfig:
    """Configuration for a single exchange."""
    name: str
    enabled: bool = True
    api_key: str = ""
    api_secret: str = ""
    passphrase: Optional[str] = None  # For Coinbase
    testnet: bool = False
    rate_limit: int = 10  # requests per second
    symbols: List[str] = field(default_factory=list)
    
    def __post_init__(self):
        # Load from environment if not set
        env_prefix = f"{self.name.upper()}_"
        if not self.api_key:
            self.api_key = os.getenv(f"{env_prefix}API_KEY", "")
        if not self.api_secret:
            self.api_secret = os.getenv(f"{env_prefix}API_SECRET", "")


@dataclass
class RiskConfig:
    """Risk management configuration."""
    max_position_per_asset_usd: Decimal = Decimal("10000")
    max_position_per_exchange_usd: Decimal = Decimal("25000")
    max_total_exposure_usd: Decimal = Decimal("50000")
    max_loss_per_trade_usd: Decimal = Decimal("100")
    max_daily_loss_usd: Decimal = Decimal("500")
    max_drawdown_pct: Decimal = Decimal("10")
    max_slippage_pct: Decimal = Decimal("0.5")
    min_profit_threshold_usd: Decimal = Decimal("1")
    min_profit_threshold_pct: Decimal = Decimal("0.05")
    max_trades_per_minute: int = 10
    cooldown_after_loss_seconds: int = 60


@dataclass
class StrategyConfig:
    """Strategy-specific configuration."""
    enabled: bool = True
    allocation_pct: Decimal = Decimal("25")
    min_profit_pct: Decimal = Decimal("0.1")
    max_execution_time_ms: int = 5000
    
    
@dataclass
class StrategiesConfig:
    """All strategy configurations."""
    cross_exchange: StrategyConfig = field(default_factory=StrategyConfig)
    triangular: StrategyConfig = field(default_factory=StrategyConfig)
    dex_cex: StrategyConfig = field(default_factory=lambda: StrategyConfig(enabled=False))
    prediction_market: StrategyConfig = field(default_factory=lambda: StrategyConfig(enabled=False))


@dataclass
class MonitoringConfig:
    """Monitoring configuration."""
    prometheus_port: int = 9090
    log_level: str = "INFO"
    log_file: Optional[str] = "logs/arbitrage_bot.log"
    alert_webhook_url: Optional[str] = None
    enable_dashboard: bool = True


@dataclass
class Settings:
    """Main application settings."""
    environment: str = "development"
    paper_trading: bool = True
    
    # Sub-configs
    exchanges: Dict[str, ExchangeConfig] = field(default_factory=dict)
    risk: RiskConfig = field(default_factory=RiskConfig)
    strategies: StrategiesConfig = field(default_factory=StrategiesConfig)
    monitoring: MonitoringConfig = field(default_factory=MonitoringConfig)
    
    # Cache settings
    price_cache_ttl_ms: int = 1000
    orderbook_depth: int = 10
    
    @classmethod
    def from_yaml(cls, path: Path) -> "Settings":
        """Load settings from YAML file."""
        with open(path) as f:
            data = yaml.safe_load(f)
        return cls._from_dict(data)
    
    @classmethod
    def _from_dict(cls, data: dict) -> "Settings":
        """Create Settings from dictionary."""
        settings = cls()
        settings.environment = data.get("environment", "development")
        settings.paper_trading = data.get("paper_trading", True)
        
        # Load exchanges
        for name, exc_data in data.get("exchanges", {}).items():
            settings.exchanges[name] = ExchangeConfig(name=name, **exc_data)
        
        # Load risk config
        if "risk" in data:
            settings.risk = RiskConfig(**{
                k: Decimal(str(v)) if "pct" in k or "usd" in k else v
                for k, v in data["risk"].items()
            })
        
        return settings


def load_settings(config_path: Optional[str] = None) -> Settings:
    """Load settings from file or defaults."""
    if config_path:
        return Settings.from_yaml(Path(config_path))
    
    # Try default locations
    for path in ["config/local.yaml", "config/development.yaml", "config/default.yaml"]:
        if Path(path).exists():
            return Settings.from_yaml(Path(path))
    
    return Settings()
```

---

## 3. Data Collector Implementation (`src/arbitrage_bot/collectors/`)

### Base Collector
```python
# base.py
from abc import ABC, abstractmethod
from typing import Callable, Dict, List, Optional
import asyncio
import logging

from ..core.types import PriceUpdate, OrderBook


class BaseCollector(ABC):
    """Abstract base class for data collectors."""
    
    def __init__(self, exchange_name: str):
        self.exchange_name = exchange_name
        self.logger = logging.getLogger(f"collector.{exchange_name}")
        self._connected = False
        self._subscriptions: Dict[str, List[Callable]] = {}
    
    @abstractmethod
    async def connect(self) -> None:
        """Establish connection to data source."""
        pass
    
    @abstractmethod
    async def disconnect(self) -> None:
        """Close connection gracefully."""
        pass
    
    @abstractmethod
    async def subscribe(self, symbols: List[str]) -> None:
        """Subscribe to price updates for symbols."""
        pass
    
    @abstractmethod
    async def get_orderbook(self, symbol: str, depth: int = 10) -> OrderBook:
        """Fetch order book snapshot."""
        pass
    
    @property
    def is_connected(self) -> bool:
        return self._connected
    
    def add_price_callback(self, symbol: str, callback: Callable[[PriceUpdate], None]) -> None:
        """Register callback for price updates."""
        if symbol not in self._subscriptions:
            self._subscriptions[symbol] = []
        self._subscriptions[symbol].append(callback)
    
    async def _notify_callbacks(self, update: PriceUpdate) -> None:
        """Notify all registered callbacks."""
        callbacks = self._subscriptions.get(update.symbol, [])
        for callback in callbacks:
            try:
                if asyncio.iscoroutinefunction(callback):
                    await callback(update)
                else:
                    callback(update)
            except Exception as e:
                self.logger.error(f"Callback error: {e}")
```

### CEX Collector (Binance)
```python
# cex_collector.py
from decimal import Decimal
from typing import Dict, List, Optional
import asyncio
import time

from binance import AsyncClient, BinanceSocketManager

from .base import BaseCollector
from ..core.types import PriceUpdate, OrderBook, OrderBookLevel
from ..config.settings import ExchangeConfig


class BinanceCollector(BaseCollector):
    """Binance data collector using WebSocket."""
    
    def __init__(self, config: ExchangeConfig):
        super().__init__("binance")
        self.config = config
        self._client: Optional[AsyncClient] = None
        self._bsm: Optional[BinanceSocketManager] = None
        self._ws_tasks: List[asyncio.Task] = []
    
    async def connect(self) -> None:
        """Connect to Binance."""
        self._client = await AsyncClient.create(
            api_key=self.config.api_key,
            api_secret=self.config.api_secret,
            testnet=self.config.testnet
        )
        self._bsm = BinanceSocketManager(self._client)
        self._connected = True
        self.logger.info("Connected to Binance")
    
    async def disconnect(self) -> None:
        """Disconnect from Binance."""
        for task in self._ws_tasks:
            task.cancel()
        if self._client:
            await self._client.close_connection()
        self._connected = False
        self.logger.info("Disconnected from Binance")
    
    async def subscribe(self, symbols: List[str]) -> None:
        """Subscribe to ticker streams for symbols."""
        for symbol in symbols:
            # Convert BTC/USDT to btcusdt
            stream_symbol = symbol.replace("/", "").lower()
            
            # Start book ticker stream (best bid/ask)
            task = asyncio.create_task(
                self._handle_book_ticker(stream_symbol, symbol)
            )
            self._ws_tasks.append(task)
    
    async def _handle_book_ticker(self, stream_symbol: str, symbol: str) -> None:
        """Handle book ticker WebSocket stream."""
        async with self._bsm.book_ticker_socket(symbol=stream_symbol) as stream:
            while True:
                msg = await stream.recv()
                if msg:
                    update = PriceUpdate(
                        exchange=self.exchange_name,
                        symbol=symbol,
                        bid=Decimal(msg["b"]),
                        ask=Decimal(msg["a"]),
                        bid_size=Decimal(msg["B"]),
                        ask_size=Decimal(msg["A"]),
                        timestamp=int(time.time() * 1000)
                    )
                    await self._notify_callbacks(update)
    
    async def get_orderbook(self, symbol: str, depth: int = 10) -> OrderBook:
        """Fetch order book from REST API."""
        rest_symbol = symbol.replace("/", "")
        data = await self._client.get_order_book(symbol=rest_symbol, limit=depth)
        
        return OrderBook(
            exchange=self.exchange_name,
            symbol=symbol,
            bids=[
                OrderBookLevel(price=Decimal(b[0]), size=Decimal(b[1]))
                for b in data["bids"]
            ],
            asks=[
                OrderBookLevel(price=Decimal(a[0]), size=Decimal(a[1]))
                for a in data["asks"]
            ],
            timestamp=int(time.time() * 1000)
        )
```

---

## 4. Arbitrage Engine Implementation (`src/arbitrage_bot/engine/`)

### Main Engine
```python
# arbitrage_engine.py
from decimal import Decimal
from typing import Dict, List, Optional
import asyncio
import logging
import time
import uuid

from ..core.types import (
    ArbitrageOpportunity, ArbitrageStrategy, PriceUpdate, 
    OrderBook, TradeLeg, OrderSide
)
from ..config.settings import Settings
from .detectors.cross_exchange import CrossExchangeDetector
from .detectors.triangular import TriangularDetector
from .calculator import ProfitCalculator


class ArbitrageEngine:
    """Main arbitrage detection engine."""
    
    def __init__(self, settings: Settings):
        self.settings = settings
        self.logger = logging.getLogger("engine")
        
        # Price cache: exchange -> symbol -> PriceUpdate
        self._price_cache: Dict[str, Dict[str, PriceUpdate]] = {}
        
        # Order book cache: exchange -> symbol -> OrderBook
        self._orderbook_cache: Dict[str, Dict[str, OrderBook]] = {}
        
        # Initialize detectors
        self._detectors = self._init_detectors()
        
        # Calculator
        self._calculator = ProfitCalculator(settings)
        
        # Opportunity callbacks
        self._opportunity_callbacks: List[callable] = []
    
    def _init_detectors(self) -> Dict[ArbitrageStrategy, object]:
        """Initialize enabled detectors."""
        detectors = {}
        
        if self.settings.strategies.cross_exchange.enabled:
            detectors[ArbitrageStrategy.CROSS_EXCHANGE] = CrossExchangeDetector(
                self.settings.strategies.cross_exchange
            )
        
        if self.settings.strategies.triangular.enabled:
            detectors[ArbitrageStrategy.TRIANGULAR] = TriangularDetector(
                self.settings.strategies.triangular
            )
        
        return detectors
    
    def update_price(self, update: PriceUpdate) -> None:
        """Process new price update and check for opportunities."""
        # Update cache
        if update.exchange not in self._price_cache:
            self._price_cache[update.exchange] = {}
        self._price_cache[update.exchange][update.symbol] = update
        
        # Run detection
        asyncio.create_task(self._detect_opportunities(update))
    
    def update_orderbook(self, orderbook: OrderBook) -> None:
        """Update order book cache."""
        if orderbook.exchange not in self._orderbook_cache:
            self._orderbook_cache[orderbook.exchange] = {}
        self._orderbook_cache[orderbook.exchange][orderbook.symbol] = orderbook
    
    async def _detect_opportunities(self, trigger: PriceUpdate) -> None:
        """Run all detectors and emit opportunities."""
        for strategy, detector in self._detectors.items():
            try:
                opportunities = await detector.detect(
                    self._price_cache,
                    self._orderbook_cache,
                    trigger
                )
                
                for opp in opportunities:
                    # Calculate exact profit
                    opp = self._calculator.calculate_profit(opp)
                    
                    if opp.is_profitable:
                        await self._emit_opportunity(opp)
                        
            except Exception as e:
                self.logger.error(f"Detection error ({strategy}): {e}")
    
    async def _emit_opportunity(self, opportunity: ArbitrageOpportunity) -> None:
        """Notify all registered callbacks."""
        for callback in self._opportunity_callbacks:
            try:
                if asyncio.iscoroutinefunction(callback):
                    await callback(opportunity)
                else:
                    callback(opportunity)
            except Exception as e:
                self.logger.error(f"Opportunity callback error: {e}")
    
    def on_opportunity(self, callback: callable) -> None:
        """Register callback for opportunities."""
        self._opportunity_callbacks.append(callback)
    
    def get_price(self, exchange: str, symbol: str) -> Optional[PriceUpdate]:
        """Get cached price."""
        return self._price_cache.get(exchange, {}).get(symbol)
    
    def get_all_prices(self, symbol: str) -> Dict[str, PriceUpdate]:
        """Get prices for symbol across all exchanges."""
        return {
            exchange: prices[symbol]
            for exchange, prices in self._price_cache.items()
            if symbol in prices
        }
```

### Cross-Exchange Detector
```python
# detectors/cross_exchange.py
from decimal import Decimal
from typing import Dict, List, Optional
import time
import uuid

from ...core.types import (
    ArbitrageOpportunity, ArbitrageStrategy, PriceUpdate,
    OrderBook, TradeLeg, OrderSide
)
from ...config.settings import StrategyConfig


class CrossExchangeDetector:
    """Detect cross-exchange arbitrage opportunities."""
    
    def __init__(self, config: StrategyConfig):
        self.config = config
        self.min_profit_pct = config.min_profit_pct
    
    async def detect(
        self,
        prices: Dict[str, Dict[str, PriceUpdate]],
        orderbooks: Dict[str, Dict[str, OrderBook]],
        trigger: PriceUpdate
    ) -> List[ArbitrageOpportunity]:
        """Detect cross-exchange opportunities."""
        opportunities = []
        symbol = trigger.symbol
        
        # Get all prices for this symbol
        symbol_prices = {
            exchange: p[symbol]
            for exchange, p in prices.items()
            if symbol in p
        }
        
        if len(symbol_prices) < 2:
            return opportunities
        
        # Find best bid (sell) and best ask (buy)
        best_bid_exchange = max(
            symbol_prices.keys(),
            key=lambda e: symbol_prices[e].bid
        )
        best_ask_exchange = min(
            symbol_prices.keys(),
            key=lambda e: symbol_prices[e].ask
        )
        
        if best_bid_exchange == best_ask_exchange:
            return opportunities
        
        best_bid = symbol_prices[best_bid_exchange].bid
        best_ask = symbol_prices[best_ask_exchange].ask
        
        # Check if profitable
        spread = best_bid - best_ask
        spread_pct = (spread / best_ask) * 100
        
        if spread_pct < self.min_profit_pct:
            return opportunities
        
        # Determine trade size based on available liquidity
        bid_size = symbol_prices[best_bid_exchange].bid_size
        ask_size = symbol_prices[best_ask_exchange].ask_size
        trade_amount = min(bid_size, ask_size)
        
        # Create opportunity
        opportunity = ArbitrageOpportunity(
            id=f"ce_{uuid.uuid4().hex[:8]}",
            strategy=ArbitrageStrategy.CROSS_EXCHANGE,
            legs=[
                TradeLeg(
                    exchange=best_ask_exchange,
                    symbol=symbol,
                    side=OrderSide.BUY,
                    amount=trade_amount,
                    expected_price=best_ask
                ),
                TradeLeg(
                    exchange=best_bid_exchange,
                    symbol=symbol,
                    side=OrderSide.SELL,
                    amount=trade_amount,
                    expected_price=best_bid
                )
            ],
            gross_profit=spread * trade_amount,
            total_fees=Decimal("0"),  # Calculated later
            net_profit=Decimal("0"),
            net_profit_pct=spread_pct,
            required_capital=best_ask * trade_amount,
            confidence=0.8,
            detected_at=int(time.time() * 1000),
            valid_until=int(time.time() * 1000) + 1000,  # 1 second validity
            metadata={
                "bid_exchange": best_bid_exchange,
                "ask_exchange": best_ask_exchange,
                "spread_pct": float(spread_pct)
            }
        )
        
        opportunities.append(opportunity)
        return opportunities
```

### Triangular Detector
```python
# detectors/triangular.py
from decimal import Decimal
from typing import Dict, List, Optional, Tuple
import time
import uuid
import itertools

from ...core.types import (
    ArbitrageOpportunity, ArbitrageStrategy, PriceUpdate,
    OrderBook, TradeLeg, OrderSide
)
from ...config.settings import StrategyConfig


class TriangularDetector:
    """Detect triangular arbitrage within single exchange."""
    
    # Common triangular paths
    PATHS = [
        ("BTC", "ETH", "USDT"),
        ("BTC", "SOL", "USDT"),
        ("ETH", "SOL", "USDT"),
        ("BTC", "XRP", "USDT"),
        ("BTC", "AVAX", "USDT"),
    ]
    
    def __init__(self, config: StrategyConfig):
        self.config = config
        self.min_profit_pct = config.min_profit_pct
    
    async def detect(
        self,
        prices: Dict[str, Dict[str, PriceUpdate]],
        orderbooks: Dict[str, Dict[str, OrderBook]],
        trigger: PriceUpdate
    ) -> List[ArbitrageOpportunity]:
        """Detect triangular opportunities."""
        opportunities = []
        exchange = trigger.exchange
        
        if exchange not in prices:
            return opportunities
        
        exchange_prices = prices[exchange]
        
        for path in self.PATHS:
            opp = self._check_path(exchange, exchange_prices, path)
            if opp:
                opportunities.append(opp)
        
        return opportunities
    
    def _check_path(
        self,
        exchange: str,
        prices: Dict[str, PriceUpdate],
        path: Tuple[str, str, str]
    ) -> Optional[ArbitrageOpportunity]:
        """Check a specific triangular path."""
        a, b, c = path
        
        # Required pairs
        pairs = [
            f"{a}/{b}",
            f"{b}/{c}",
            f"{a}/{c}"
        ]
        
        # Check all pairs exist
        for pair in pairs:
            if pair not in prices:
                return None
        
        # Calculate forward path: A -> B -> C -> A
        # Start with 1 unit of A
        amount_a = Decimal("1")
        
        # A -> B (sell A for B)
        ab_price = prices[f"{a}/{b}"]
        amount_b = amount_a * ab_price.bid
        
        # B -> C (sell B for C)
        bc_price = prices[f"{b}/{c}"]
        amount_c = amount_b * bc_price.bid
        
        # C -> A (buy A with C)
        ac_price = prices[f"{a}/{c}"]
        final_amount_a = amount_c / ac_price.ask
        
        profit_pct = ((final_amount_a - amount_a) / amount_a) * 100
        
        if profit_pct < self.min_profit_pct:
            # Try reverse path
            # A -> C -> B -> A
            amount_c = amount_a * ac_price.bid
            amount_b = amount_c / bc_price.ask
            final_amount_a = amount_b / ab_price.ask
            
            profit_pct = ((final_amount_a - amount_a) / amount_a) * 100
            
            if profit_pct < self.min_profit_pct:
                return None
        
        # Create opportunity (simplified - actual implementation needs proper legs)
        return ArbitrageOpportunity(
            id=f"tri_{uuid.uuid4().hex[:8]}",
            strategy=ArbitrageStrategy.TRIANGULAR,
            legs=[],  # Would be populated with actual trade legs
            gross_profit=profit_pct * amount_a / 100,
            total_fees=Decimal("0"),
            net_profit=Decimal("0"),
            net_profit_pct=profit_pct,
            required_capital=amount_a,
            confidence=0.7,
            detected_at=int(time.time() * 1000),
            valid_until=int(time.time() * 1000) + 500,
            metadata={
                "path": path,
                "exchange": exchange
            }
        )
```

---

## 5. Trade Executor Implementation (`src/arbitrage_bot/executor/`)

```python
# trade_executor.py
from decimal import Decimal
from typing import Dict, List, Optional
import asyncio
import logging
import time

from ..core.types import (
    ArbitrageOpportunity, ExecutionResult, OrderResult,
    Order, OrderType, OrderStatus, ExecutionMode
)
from ..adapters.base import ExchangeAdapter
from ..config.settings import Settings


class TradeExecutor:
    """Execute arbitrage trades across exchanges."""
    
    def __init__(
        self,
        settings: Settings,
        adapters: Dict[str, ExchangeAdapter]
    ):
        self.settings = settings
        self.adapters = adapters
        self.logger = logging.getLogger("executor")
        self._paper_balances: Dict[str, Dict[str, Decimal]] = {}
    
    async def execute(
        self,
        opportunity: ArbitrageOpportunity,
        mode: ExecutionMode = ExecutionMode.PARALLEL
    ) -> ExecutionResult:
        """Execute an arbitrage opportunity."""
        start_time = time.time()
        
        self.logger.info(
            f"Executing opportunity {opportunity.id} "
            f"({opportunity.strategy.value})"
        )
        
        if self.settings.paper_trading:
            result = await self._execute_paper(opportunity)
        else:
            if mode == ExecutionMode.PARALLEL:
                result = await self._execute_parallel(opportunity)
            else:
                result = await self._execute_sequential(opportunity)
        
        result.execution_time_ms = int((time.time() - start_time) * 1000)
        
        self.logger.info(
            f"Execution complete: {opportunity.id} "
            f"profit={result.actual_profit} "
            f"time={result.execution_time_ms}ms"
        )
        
        return result
    
    async def _execute_parallel(
        self,
        opportunity: ArbitrageOpportunity
    ) -> ExecutionResult:
        """Execute all legs in parallel."""
        tasks = []
        
        for leg in opportunity.legs:
            adapter = self.adapters.get(leg.exchange)
            if not adapter:
                return ExecutionResult(
                    opportunity_id=opportunity.id,
                    strategy=opportunity.strategy,
                    success=False,
                    legs=[],
                    expected_profit=opportunity.net_profit,
                    actual_profit=Decimal("0"),
                    total_fees=Decimal("0"),
                    execution_time_ms=0,
                    errors=[f"No adapter for {leg.exchange}"]
                )
            
            order = Order(
                id=f"{opportunity.id}_{leg.exchange}",
                exchange=leg.exchange,
                symbol=leg.symbol,
                side=leg.side,
                type=OrderType.LIMIT,
                amount=leg.amount,
                price=leg.limit_price
            )
            
            tasks.append(adapter.place_order(order))
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        leg_results = []
        errors = []
        total_fees = Decimal("0")
        
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                errors.append(str(result))
            else:
                leg_results.append(result)
                total_fees += result.fees
        
        # Calculate actual profit
        actual_profit = self._calculate_actual_profit(leg_results)
        
        return ExecutionResult(
            opportunity_id=opportunity.id,
            strategy=opportunity.strategy,
            success=len(errors) == 0,
            legs=leg_results,
            expected_profit=opportunity.net_profit,
            actual_profit=actual_profit,
            total_fees=total_fees,
            execution_time_ms=0,
            errors=errors
        )
    
    async def _execute_sequential(
        self,
        opportunity: ArbitrageOpportunity
    ) -> ExecutionResult:
        """Execute legs sequentially with confirmation."""
        leg_results = []
        errors = []
        total_fees = Decimal("0")
        
        for leg in opportunity.legs:
            adapter = self.adapters.get(leg.exchange)
            if not adapter:
                errors.append(f"No adapter for {leg.exchange}")
                break
            
            order = Order(
                id=f"{opportunity.id}_{leg.exchange}",
                exchange=leg.exchange,
                symbol=leg.symbol,
                side=leg.side,
                type=OrderType.LIMIT,
                amount=leg.amount,
                price=leg.limit_price
            )
            
            try:
                result = await adapter.place_order(order)
                leg_results.append(result)
                total_fees += result.fees
                
                if result.status not in [OrderStatus.FILLED, OrderStatus.PARTIALLY_FILLED]:
                    errors.append(f"Order failed: {result.status}")
                    break
                    
            except Exception as e:
                errors.append(str(e))
                break
        
        actual_profit = self._calculate_actual_profit(leg_results)
        
        return ExecutionResult(
            opportunity_id=opportunity.id,
            strategy=opportunity.strategy,
            success=len(errors) == 0,
            legs=leg_results,
            expected_profit=opportunity.net_profit,
            actual_profit=actual_profit,
            total_fees=total_fees,
            execution_time_ms=0,
            errors=errors
        )
    
    async def _execute_paper(
        self,
        opportunity: ArbitrageOpportunity
    ) -> ExecutionResult:
        """Execute in paper trading mode (simulation)."""
        leg_results = []
        total_fees = Decimal("0")
        
        for leg in opportunity.legs:
            # Simulate fill at expected price with small slippage
            slippage = Decimal("0.0005")  # 0.05%
            if leg.side.value == "buy":
                fill_price = leg.expected_price * (1 + slippage)
            else:
                fill_price = leg.expected_price * (1 - slippage)
            
            fee = leg.amount * fill_price * Decimal("0.001")  # 0.1% fee
            
            result = OrderResult(
                order_id=f"paper_{opportunity.id}_{leg.exchange}",
                client_order_id=None,
                exchange=leg.exchange,
                symbol=leg.symbol,
                side=leg.side,
                status=OrderStatus.FILLED,
                requested_amount=leg.amount,
                filled_amount=leg.amount,
                average_price=fill_price,
                fees=fee,
                fee_currency="USDT",
                timestamp=int(time.time() * 1000)
            )
            
            leg_results.append(result)
            total_fees += fee
        
        actual_profit = self._calculate_actual_profit(leg_results)
        
        return ExecutionResult(
            opportunity_id=opportunity.id,
            strategy=opportunity.strategy,
            success=True,
            legs=leg_results,
            expected_profit=opportunity.net_profit,
            actual_profit=actual_profit,
            total_fees=total_fees,
            execution_time_ms=0,
            errors=[]
        )
    
    def _calculate_actual_profit(self, leg_results: List[OrderResult]) -> Decimal:
        """Calculate actual profit from executed legs."""
        if len(leg_results) < 2:
            return Decimal("0")
        
        total_cost = Decimal("0")
        total_received = Decimal("0")
        
        for result in leg_results:
            value = result.filled_amount * result.average_price
            if result.side.value == "buy":
                total_cost += value + result.fees
            else:
                total_received += value - result.fees
        
        return total_received - total_cost
```

---

## 6. Risk Manager Implementation (`src/arbitrage_bot/risk/`)

```python
# risk_manager.py
from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, List, Optional
import asyncio
import logging
import time

from ..core.types import ArbitrageOpportunity, ExecutionResult
from ..config.settings import RiskConfig


@dataclass
class RiskValidation:
    """Result of risk validation."""
    approved: bool
    reasons: List[str]
    adjusted_size: Optional[Decimal] = None


class RiskManager:
    """Central risk management."""
    
    def __init__(self, config: RiskConfig):
        self.config = config
        self.logger = logging.getLogger("risk")
        
        # State tracking
        self._positions: Dict[str, Dict[str, Decimal]] = {}  # exchange -> asset -> amount
        self._daily_pnl = Decimal("0")
        self._daily_trades = 0
        self._last_trade_time = 0
        self._consecutive_losses = 0
        self._circuit_breaker_active = False
        self._peak_portfolio_value = Decimal("0")
        self._current_portfolio_value = Decimal("0")
        
        # Rate limiting
        self._trade_timestamps: List[int] = []
    
    async def validate_opportunity(
        self,
        opportunity: ArbitrageOpportunity
    ) -> RiskValidation:
        """Validate opportunity against all risk rules."""
        reasons = []
        
        # Check circuit breaker
        if self._circuit_breaker_active:
            return RiskValidation(
                approved=False,
                reasons=["Circuit breaker active"]
            )
        
        # Check minimum profit threshold
        if opportunity.net_profit < self.config.min_profit_threshold_usd:
            reasons.append(
                f"Profit {opportunity.net_profit} below minimum "
                f"{self.config.min_profit_threshold_usd}"
            )
        
        if opportunity.net_profit_pct < self.config.min_profit_threshold_pct:
            reasons.append(
                f"Profit % {opportunity.net_profit_pct} below minimum "
                f"{self.config.min_profit_threshold_pct}"
            )
        
        # Check position limits
        for leg in opportunity.legs:
            position_size = leg.amount * leg.expected_price
            if position_size > self.config.max_position_per_asset_usd:
                reasons.append(
                    f"Position size {position_size} exceeds limit "
                    f"{self.config.max_position_per_asset_usd}"
                )
        
        # Check daily loss limit
        if self._daily_pnl < -self.config.max_daily_loss_usd:
            reasons.append(
                f"Daily loss {self._daily_pnl} exceeds limit "
                f"{self.config.max_daily_loss_usd}"
            )
        
        # Check rate limits
        if not self._check_rate_limits():
            reasons.append("Rate limit exceeded")
        
        # Check cooldown after loss
        if self._consecutive_losses > 0:
            cooldown_end = self._last_trade_time + (
                self.config.cooldown_after_loss_seconds * 1000
            )
            if int(time.time() * 1000) < cooldown_end:
                reasons.append("Cooldown period active after loss")
        
        return RiskValidation(
            approved=len(reasons) == 0,
            reasons=reasons
        )
    
    def _check_rate_limits(self) -> bool:
        """Check if within rate limits."""
        now = int(time.time() * 1000)
        minute_ago = now - 60000
        
        # Clean old timestamps
        self._trade_timestamps = [
            t for t in self._trade_timestamps if t > minute_ago
        ]
        
        return len(self._trade_timestamps) < self.config.max_trades_per_minute
    
    async def update_after_trade(self, result: ExecutionResult) -> None:
        """Update risk state after trade."""
        self._trade_timestamps.append(int(time.time() * 1000))
        self._last_trade_time = int(time.time() * 1000)
        self._daily_trades += 1
        self._daily_pnl += result.actual_profit
        
        # Track consecutive losses
        if result.actual_profit < 0:
            self._consecutive_losses += 1
        else:
            self._consecutive_losses = 0
        
        # Check for circuit breaker triggers
        await self._check_circuit_breakers()
        
        self.logger.info(
            f"Risk state updated: daily_pnl={self._daily_pnl}, "
            f"trades={self._daily_trades}, "
            f"consecutive_losses={self._consecutive_losses}"
        )
    
    async def _check_circuit_breakers(self) -> None:
        """Check if circuit breakers should be triggered."""
        triggers = []
        
        # Consecutive losses
        if self._consecutive_losses >= 5:
            triggers.append(f"Consecutive losses: {self._consecutive_losses}")
        
        # Daily loss limit
        if self._daily_pnl < -self.config.max_daily_loss_usd:
            triggers.append(f"Daily loss exceeded: {self._daily_pnl}")
        
        # Drawdown check
        if self._peak_portfolio_value > 0:
            drawdown = (
                (self._peak_portfolio_value - self._current_portfolio_value)
                / self._peak_portfolio_value * 100
            )
            if drawdown > self.config.max_drawdown_pct:
                triggers.append(f"Drawdown exceeded: {drawdown}%")
        
        if triggers:
            self._circuit_breaker_active = True
            self.logger.critical(
                f"Circuit breaker triggered: {triggers}"
            )
    
    def reset_daily_stats(self) -> None:
        """Reset daily statistics (call at day boundary)."""
        self._daily_pnl = Decimal("0")
        self._daily_trades = 0
        self.logger.info("Daily stats reset")
    
    def reset_circuit_breaker(self) -> None:
        """Manually reset circuit breaker."""
        self._circuit_breaker_active = False
        self._consecutive_losses = 0
        self.logger.warning("Circuit breaker manually reset")
```

---

## Next Steps
→ Proceed to **Stage 6: Simulated Run & Testing Framework**
