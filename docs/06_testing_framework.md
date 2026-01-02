# Stage 6: Simulated Run & Testing Framework

## 🧪 Testing Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                           TESTING FRAMEWORK                                      │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                  │
│  ┌──────────────────┐  ┌──────────────────┐  ┌──────────────────┐              │
│  │   Unit Tests     │  │ Integration Tests│  │  Simulation      │              │
│  │   (pytest)       │  │   (pytest)       │  │   Environment    │              │
│  └──────────────────┘  └──────────────────┘  └──────────────────┘              │
│           │                     │                     │                         │
│           └─────────────────────┼─────────────────────┘                         │
│                                 ▼                                               │
│                    ┌──────────────────────┐                                    │
│                    │    Test Runner       │                                    │
│                    │    (pytest + tox)    │                                    │
│                    └──────────────────────┘                                    │
│                                                                                  │
│  ┌──────────────────────────────────────────────────────────────────────────┐  │
│  │                      BACKTESTING ENGINE                                   │  │
│  │  ┌────────────┐  ┌────────────┐  ┌────────────┐  ┌────────────┐         │  │
│  │  │ Historical │  │   Event    │  │  Strategy  │  │   Report   │         │  │
│  │  │    Data    │──│   Replay   │──│  Executor  │──│  Generator │         │  │
│  │  └────────────┘  └────────────┘  └────────────┘  └────────────┘         │  │
│  └──────────────────────────────────────────────────────────────────────────┘  │
│                                                                                  │
└─────────────────────────────────────────────────────────────────────────────────┘
```

---

## 1. Unit Testing Structure

### Test Organization
```
tests/
├── __init__.py
├── conftest.py                 # Shared fixtures
├── unit/
│   ├── __init__.py
│   ├── test_types.py           # Core type tests
│   ├── test_config.py          # Configuration tests
│   ├── test_calculator.py      # Profit calculator tests
│   ├── test_detectors/
│   │   ├── __init__.py
│   │   ├── test_cross_exchange.py
│   │   ├── test_triangular.py
│   │   └── test_prediction.py
│   ├── test_risk_manager.py
│   └── test_executor.py
├── integration/
│   ├── __init__.py
│   ├── test_binance_adapter.py
│   ├── test_coinbase_adapter.py
│   └── test_full_pipeline.py
└── simulation/
    ├── __init__.py
    ├── test_backtest.py
    └── test_paper_trading.py
```

### Pytest Configuration (`conftest.py`)
```python
import pytest
from decimal import Decimal
from typing import Dict
import asyncio

from arbitrage_bot.core.types import (
    PriceUpdate, OrderBook, OrderBookLevel, ArbitrageOpportunity,
    TradeLeg, OrderSide, ArbitrageStrategy
)
from arbitrage_bot.config.settings import Settings, RiskConfig


@pytest.fixture
def event_loop():
    """Create event loop for async tests."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def sample_settings() -> Settings:
    """Create sample settings for testing."""
    return Settings(
        environment="test",
        paper_trading=True,
        risk=RiskConfig(
            max_position_per_asset_usd=Decimal("1000"),
            max_daily_loss_usd=Decimal("100"),
            min_profit_threshold_usd=Decimal("0.50"),
            min_profit_threshold_pct=Decimal("0.05")
        )
    )


@pytest.fixture
def sample_price_update() -> PriceUpdate:
    """Create sample price update."""
    return PriceUpdate(
        exchange="binance",
        symbol="BTC/USDT",
        bid=Decimal("42000.00"),
        ask=Decimal("42010.00"),
        bid_size=Decimal("1.5"),
        ask_size=Decimal("2.0"),
        timestamp=1704067200000
    )


@pytest.fixture
def sample_orderbook() -> OrderBook:
    """Create sample order book."""
    return OrderBook(
        exchange="binance",
        symbol="BTC/USDT",
        bids=[
            OrderBookLevel(price=Decimal("42000"), size=Decimal("1.0")),
            OrderBookLevel(price=Decimal("41990"), size=Decimal("2.0")),
            OrderBookLevel(price=Decimal("41980"), size=Decimal("3.0")),
        ],
        asks=[
            OrderBookLevel(price=Decimal("42010"), size=Decimal("1.0")),
            OrderBookLevel(price=Decimal("42020"), size=Decimal("2.0")),
            OrderBookLevel(price=Decimal("42030"), size=Decimal("3.0")),
        ],
        timestamp=1704067200000
    )


@pytest.fixture
def multi_exchange_prices() -> Dict[str, Dict[str, PriceUpdate]]:
    """Create prices across multiple exchanges."""
    return {
        "binance": {
            "BTC/USDT": PriceUpdate(
                exchange="binance",
                symbol="BTC/USDT",
                bid=Decimal("42000"),
                ask=Decimal("42010"),
                bid_size=Decimal("2.0"),
                ask_size=Decimal("2.0"),
                timestamp=1704067200000
            )
        },
        "coinbase": {
            "BTC/USDT": PriceUpdate(
                exchange="coinbase",
                symbol="BTC/USDT",
                bid=Decimal("42100"),  # Higher bid - sell here
                ask=Decimal("42110"),
                bid_size=Decimal("1.5"),
                ask_size=Decimal("1.5"),
                timestamp=1704067200000
            )
        }
    }


@pytest.fixture
def sample_opportunity() -> ArbitrageOpportunity:
    """Create sample arbitrage opportunity."""
    return ArbitrageOpportunity(
        id="test_opp_001",
        strategy=ArbitrageStrategy.CROSS_EXCHANGE,
        legs=[
            TradeLeg(
                exchange="binance",
                symbol="BTC/USDT",
                side=OrderSide.BUY,
                amount=Decimal("0.1"),
                expected_price=Decimal("42010")
            ),
            TradeLeg(
                exchange="coinbase",
                symbol="BTC/USDT",
                side=OrderSide.SELL,
                amount=Decimal("0.1"),
                expected_price=Decimal("42100")
            )
        ],
        gross_profit=Decimal("9.00"),  # (42100 - 42010) * 0.1
        total_fees=Decimal("0.84"),    # ~0.1% each side
        net_profit=Decimal("8.16"),
        net_profit_pct=Decimal("0.19"),
        required_capital=Decimal("4201"),
        confidence=0.8,
        detected_at=1704067200000,
        valid_until=1704067201000
    )
```

### Example Unit Tests
```python
# tests/unit/test_types.py
import pytest
from decimal import Decimal

from arbitrage_bot.core.types import PriceUpdate, OrderBook, OrderSide


class TestPriceUpdate:
    """Tests for PriceUpdate dataclass."""
    
    def test_mid_price_calculation(self, sample_price_update):
        """Test mid price is calculated correctly."""
        expected = Decimal("42005.00")
        assert sample_price_update.mid_price == expected
    
    def test_spread_calculation(self, sample_price_update):
        """Test spread is calculated correctly."""
        expected = Decimal("10.00")
        assert sample_price_update.spread == expected
    
    def test_spread_pct_calculation(self, sample_price_update):
        """Test spread percentage is calculated correctly."""
        # spread / mid_price * 100 = 10 / 42005 * 100 ≈ 0.0238%
        spread_pct = sample_price_update.spread_pct
        assert Decimal("0.02") < spread_pct < Decimal("0.03")


class TestOrderBook:
    """Tests for OrderBook dataclass."""
    
    def test_best_bid(self, sample_orderbook):
        """Test best bid is returned correctly."""
        assert sample_orderbook.best_bid.price == Decimal("42000")
    
    def test_best_ask(self, sample_orderbook):
        """Test best ask is returned correctly."""
        assert sample_orderbook.best_ask.price == Decimal("42010")
    
    def test_executable_price_buy_small(self, sample_orderbook):
        """Test executable price for small buy order."""
        price = sample_orderbook.get_executable_price(
            OrderSide.BUY, Decimal("0.5")
        )
        # Should fill at first ask level
        assert price == Decimal("42010")
    
    def test_executable_price_buy_large(self, sample_orderbook):
        """Test executable price for large buy order spans levels."""
        price = sample_orderbook.get_executable_price(
            OrderSide.BUY, Decimal("2.5")
        )
        # 1.0 @ 42010 + 1.5 @ 42020 = 42010 + 63030 = 105040 / 2.5 = 42016
        expected = (Decimal("42010") + Decimal("42020") * Decimal("1.5")) / Decimal("2.5")
        assert price == expected
    
    def test_executable_price_insufficient_liquidity(self, sample_orderbook):
        """Test None returned when insufficient liquidity."""
        price = sample_orderbook.get_executable_price(
            OrderSide.BUY, Decimal("10")  # More than available
        )
        assert price is None
```

```python
# tests/unit/test_detectors/test_cross_exchange.py
import pytest
from decimal import Decimal

from arbitrage_bot.engine.detectors.cross_exchange import CrossExchangeDetector
from arbitrage_bot.config.settings import StrategyConfig


class TestCrossExchangeDetector:
    """Tests for cross-exchange arbitrage detection."""
    
    @pytest.fixture
    def detector(self):
        """Create detector with test config."""
        config = StrategyConfig(
            enabled=True,
            min_profit_pct=Decimal("0.1")
        )
        return CrossExchangeDetector(config)
    
    @pytest.mark.asyncio
    async def test_detect_opportunity_exists(
        self, detector, multi_exchange_prices, sample_price_update
    ):
        """Test opportunity is detected when spread exists."""
        opportunities = await detector.detect(
            multi_exchange_prices,
            {},  # No orderbooks needed for basic detection
            sample_price_update
        )
        
        assert len(opportunities) == 1
        opp = opportunities[0]
        
        # Should buy on binance (lower ask), sell on coinbase (higher bid)
        assert opp.metadata["ask_exchange"] == "binance"
        assert opp.metadata["bid_exchange"] == "coinbase"
    
    @pytest.mark.asyncio
    async def test_no_opportunity_when_spread_too_small(self, detector):
        """Test no opportunity when spread below threshold."""
        prices = {
            "binance": {
                "BTC/USDT": PriceUpdate(
                    exchange="binance",
                    symbol="BTC/USDT",
                    bid=Decimal("42000"),
                    ask=Decimal("42005"),
                    bid_size=Decimal("1.0"),
                    ask_size=Decimal("1.0"),
                    timestamp=1704067200000
                )
            },
            "coinbase": {
                "BTC/USDT": PriceUpdate(
                    exchange="coinbase",
                    symbol="BTC/USDT",
                    bid=Decimal("42010"),  # Only $5 spread
                    ask=Decimal("42015"),
                    bid_size=Decimal("1.0"),
                    ask_size=Decimal("1.0"),
                    timestamp=1704067200000
                )
            }
        }
        
        trigger = prices["binance"]["BTC/USDT"]
        opportunities = await detector.detect(prices, {}, trigger)
        
        # Spread is 5/42005 = 0.012%, below 0.1% threshold
        assert len(opportunities) == 0
```

---

## 2. Mock Data Generation

### Price Data Generator
```python
# tests/simulation/data_generator.py
from dataclasses import dataclass
from decimal import Decimal
from typing import List, Iterator, Optional
import random
import time

from arbitrage_bot.core.types import PriceUpdate, OrderBook, OrderBookLevel


@dataclass
class PriceScenario:
    """Defines a price simulation scenario."""
    name: str
    base_price: Decimal
    volatility: Decimal  # Standard deviation as percentage
    spread_bps: int      # Spread in basis points
    trend: Decimal       # Drift per tick


class MockPriceGenerator:
    """Generate realistic mock price data."""
    
    def __init__(
        self,
        exchanges: List[str],
        symbols: List[str],
        base_prices: dict[str, Decimal],
        seed: Optional[int] = None
    ):
        self.exchanges = exchanges
        self.symbols = symbols
        self.base_prices = base_prices
        self.current_prices = {s: p for s, p in base_prices.items()}
        
        if seed:
            random.seed(seed)
    
    def generate_tick(self) -> List[PriceUpdate]:
        """Generate one tick of price updates across all exchanges."""
        updates = []
        timestamp = int(time.time() * 1000)
        
        for symbol in self.symbols:
            # Move base price (random walk)
            price = self.current_prices[symbol]
            change = Decimal(str(random.gauss(0, 0.0001)))  # 0.01% std
            price = price * (1 + change)
            self.current_prices[symbol] = price
            
            for exchange in self.exchanges:
                # Add exchange-specific noise
                exchange_noise = Decimal(str(random.gauss(0, 0.0002)))
                exchange_price = price * (1 + exchange_noise)
                
                # Generate spread
                spread_pct = Decimal(str(random.uniform(0.0001, 0.0005)))
                half_spread = exchange_price * spread_pct / 2
                
                bid = exchange_price - half_spread
                ask = exchange_price + half_spread
                
                updates.append(PriceUpdate(
                    exchange=exchange,
                    symbol=symbol,
                    bid=bid.quantize(Decimal("0.01")),
                    ask=ask.quantize(Decimal("0.01")),
                    bid_size=Decimal(str(random.uniform(0.5, 5.0))),
                    ask_size=Decimal(str(random.uniform(0.5, 5.0))),
                    timestamp=timestamp
                ))
        
        return updates
    
    def generate_arbitrage_opportunity(
        self,
        symbol: str,
        spread_pct: Decimal = Decimal("0.3")
    ) -> List[PriceUpdate]:
        """Generate prices with guaranteed arbitrage opportunity."""
        timestamp = int(time.time() * 1000)
        base_price = self.current_prices[symbol]
        
        updates = []
        
        # First exchange: lower price
        low_ask = base_price * (1 - spread_pct / 200)
        updates.append(PriceUpdate(
            exchange=self.exchanges[0],
            symbol=symbol,
            bid=low_ask - Decimal("5"),
            ask=low_ask,
            bid_size=Decimal("1.0"),
            ask_size=Decimal("1.0"),
            timestamp=timestamp
        ))
        
        # Second exchange: higher price
        high_bid = base_price * (1 + spread_pct / 200)
        updates.append(PriceUpdate(
            exchange=self.exchanges[1],
            symbol=symbol,
            bid=high_bid,
            ask=high_bid + Decimal("5"),
            bid_size=Decimal("1.0"),
            ask_size=Decimal("1.0"),
            timestamp=timestamp
        ))
        
        return updates


class HistoricalDataReplay:
    """Replay historical data for backtesting."""
    
    def __init__(self, data_path: str):
        self.data_path = data_path
        self._data: List[PriceUpdate] = []
        self._index = 0
    
    def load(self) -> None:
        """Load historical data from file."""
        # Implementation would load from CSV/Parquet
        pass
    
    def __iter__(self) -> Iterator[List[PriceUpdate]]:
        """Iterate through historical data."""
        self._index = 0
        return self
    
    def __next__(self) -> List[PriceUpdate]:
        """Get next batch of price updates."""
        if self._index >= len(self._data):
            raise StopIteration
        
        # Group updates by timestamp
        current_ts = self._data[self._index].timestamp
        batch = []
        
        while (self._index < len(self._data) and 
               self._data[self._index].timestamp == current_ts):
            batch.append(self._data[self._index])
            self._index += 1
        
        return batch
```

---

## 3. Backtesting Engine

```python
# src/arbitrage_bot/backtest/engine.py
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Dict, List, Optional
import logging
from datetime import datetime

from ..core.types import (
    ArbitrageOpportunity, ExecutionResult, PriceUpdate
)
from ..engine.arbitrage_engine import ArbitrageEngine
from ..executor.trade_executor import TradeExecutor
from ..risk.risk_manager import RiskManager
from ..config.settings import Settings


@dataclass
class BacktestConfig:
    """Backtesting configuration."""
    start_date: datetime
    end_date: datetime
    initial_capital: Decimal = Decimal("10000")
    slippage_model: str = "fixed"  # fixed, variable, orderbook
    slippage_bps: int = 5
    include_fees: bool = True


@dataclass
class BacktestResult:
    """Results of a backtest run."""
    # Performance metrics
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    total_profit: Decimal = Decimal("0")
    total_fees: Decimal = Decimal("0")
    net_profit: Decimal = Decimal("0")
    
    # Risk metrics
    max_drawdown: Decimal = Decimal("0")
    sharpe_ratio: float = 0.0
    sortino_ratio: float = 0.0
    
    # Execution metrics
    avg_execution_time_ms: float = 0.0
    avg_slippage_bps: float = 0.0
    
    # Time series
    equity_curve: List[Decimal] = field(default_factory=list)
    daily_returns: List[Decimal] = field(default_factory=list)
    trade_log: List[ExecutionResult] = field(default_factory=list)
    
    @property
    def win_rate(self) -> float:
        if self.total_trades == 0:
            return 0.0
        return self.winning_trades / self.total_trades
    
    @property
    def profit_factor(self) -> float:
        """Gross profit / Gross loss."""
        gross_profit = sum(
            t.actual_profit for t in self.trade_log 
            if t.actual_profit > 0
        )
        gross_loss = abs(sum(
            t.actual_profit for t in self.trade_log 
            if t.actual_profit < 0
        ))
        
        if gross_loss == 0:
            return float('inf') if gross_profit > 0 else 0.0
        return float(gross_profit / gross_loss)


class BacktestEngine:
    """Engine for running historical backtests."""
    
    def __init__(self, settings: Settings, config: BacktestConfig):
        self.settings = settings
        self.config = config
        self.logger = logging.getLogger("backtest")
        
        # Components
        self.arb_engine = ArbitrageEngine(settings)
        self.risk_manager = RiskManager(settings.risk)
        
        # State
        self._capital = config.initial_capital
        self._peak_capital = config.initial_capital
        self._result = BacktestResult()
        self._detected_opportunities: List[ArbitrageOpportunity] = []
    
    async def run(
        self, 
        price_stream: List[List[PriceUpdate]]
    ) -> BacktestResult:
        """Run backtest on price stream."""
        self.logger.info(
            f"Starting backtest: {self.config.start_date} to "
            f"{self.config.end_date}"
        )
        
        # Register opportunity callback
        self.arb_engine.on_opportunity(self._on_opportunity)
        
        for tick_data in price_stream:
            await self._process_tick(tick_data)
        
        # Calculate final metrics
        self._calculate_metrics()
        
        self.logger.info(
            f"Backtest complete: {self._result.total_trades} trades, "
            f"net profit: {self._result.net_profit}"
        )
        
        return self._result
    
    async def _process_tick(self, updates: List[PriceUpdate]) -> None:
        """Process one tick of data."""
        # Update prices
        for update in updates:
            self.arb_engine.update_price(update)
        
        # Process any detected opportunities
        for opp in self._detected_opportunities:
            await self._execute_opportunity(opp)
        
        self._detected_opportunities.clear()
        
        # Update equity curve
        self._result.equity_curve.append(self._capital)
    
    def _on_opportunity(self, opportunity: ArbitrageOpportunity) -> None:
        """Callback for detected opportunities."""
        self._detected_opportunities.append(opportunity)
    
    async def _execute_opportunity(
        self, 
        opportunity: ArbitrageOpportunity
    ) -> None:
        """Execute opportunity in backtest mode."""
        # Validate with risk manager
        validation = await self.risk_manager.validate_opportunity(opportunity)
        
        if not validation.approved:
            self.logger.debug(
                f"Opportunity rejected: {validation.reasons}"
            )
            return
        
        # Simulate execution
        result = self._simulate_execution(opportunity)
        
        # Update state
        self._capital += result.actual_profit
        self._result.total_trades += 1
        self._result.total_fees += result.total_fees
        self._result.trade_log.append(result)
        
        if result.actual_profit > 0:
            self._result.winning_trades += 1
        else:
            self._result.losing_trades += 1
        
        # Update peak for drawdown
        if self._capital > self._peak_capital:
            self._peak_capital = self._capital
        
        # Update risk manager
        await self.risk_manager.update_after_trade(result)
    
    def _simulate_execution(
        self, 
        opportunity: ArbitrageOpportunity
    ) -> ExecutionResult:
        """Simulate trade execution with slippage."""
        # Apply slippage
        slippage_factor = Decimal(self.config.slippage_bps) / Decimal("10000")
        
        actual_profit = opportunity.net_profit * (1 - slippage_factor)
        
        return ExecutionResult(
            opportunity_id=opportunity.id,
            strategy=opportunity.strategy,
            success=True,
            legs=[],  # Simplified for backtest
            expected_profit=opportunity.net_profit,
            actual_profit=actual_profit,
            total_fees=opportunity.total_fees,
            execution_time_ms=50  # Simulated
        )
    
    def _calculate_metrics(self) -> None:
        """Calculate final performance metrics."""
        self._result.total_profit = sum(
            t.actual_profit for t in self._result.trade_log
        )
        self._result.net_profit = (
            self._result.total_profit - self._result.total_fees
        )
        
        # Max drawdown
        peak = self.config.initial_capital
        max_dd = Decimal("0")
        
        for equity in self._result.equity_curve:
            if equity > peak:
                peak = equity
            dd = (peak - equity) / peak
            if dd > max_dd:
                max_dd = dd
        
        self._result.max_drawdown = max_dd * 100  # As percentage
        
        # Daily returns and Sharpe
        if len(self._result.equity_curve) > 1:
            returns = []
            for i in range(1, len(self._result.equity_curve)):
                ret = (
                    (self._result.equity_curve[i] - 
                     self._result.equity_curve[i-1]) /
                    self._result.equity_curve[i-1]
                )
                returns.append(float(ret))
            
            if returns:
                import statistics
                avg_return = statistics.mean(returns)
                std_return = statistics.stdev(returns) if len(returns) > 1 else 0
                
                if std_return > 0:
                    # Annualized Sharpe (assuming daily data)
                    self._result.sharpe_ratio = (
                        avg_return / std_return * (252 ** 0.5)
                    )
```

---

## 4. Evaluation Metrics

### Metrics Collector
```python
# src/arbitrage_bot/backtest/metrics.py
from dataclasses import dataclass
from decimal import Decimal
from typing import List
import statistics


@dataclass
class PerformanceMetrics:
    """Comprehensive performance metrics."""
    
    # Returns
    total_return_pct: float
    annualized_return_pct: float
    
    # Risk
    volatility_pct: float
    max_drawdown_pct: float
    var_95_pct: float  # Value at Risk
    
    # Risk-adjusted
    sharpe_ratio: float
    sortino_ratio: float
    calmar_ratio: float
    
    # Trading
    total_trades: int
    win_rate: float
    profit_factor: float
    avg_profit_per_trade: Decimal
    avg_win: Decimal
    avg_loss: Decimal
    
    # Execution
    avg_slippage_bps: float
    avg_execution_time_ms: float
    fill_rate: float


def calculate_metrics(
    equity_curve: List[Decimal],
    trade_results: List[dict],
    risk_free_rate: float = 0.0
) -> PerformanceMetrics:
    """Calculate comprehensive performance metrics."""
    
    # Calculate returns
    returns = []
    for i in range(1, len(equity_curve)):
        ret = float(
            (equity_curve[i] - equity_curve[i-1]) / equity_curve[i-1]
        )
        returns.append(ret)
    
    # Total return
    total_return = float(
        (equity_curve[-1] - equity_curve[0]) / equity_curve[0]
    ) if equity_curve else 0
    
    # Annualized return (assuming daily data, 252 trading days)
    n_periods = len(returns)
    annualized_return = (
        ((1 + total_return) ** (252 / n_periods) - 1)
        if n_periods > 0 else 0
    )
    
    # Volatility
    volatility = statistics.stdev(returns) if len(returns) > 1 else 0
    annualized_vol = volatility * (252 ** 0.5)
    
    # Max drawdown
    peak = equity_curve[0] if equity_curve else Decimal("1")
    max_dd = 0
    for equity in equity_curve:
        if equity > peak:
            peak = equity
        dd = float((peak - equity) / peak)
        max_dd = max(max_dd, dd)
    
    # VaR (95%)
    sorted_returns = sorted(returns)
    var_index = int(len(sorted_returns) * 0.05)
    var_95 = sorted_returns[var_index] if sorted_returns else 0
    
    # Sharpe ratio
    excess_return = annualized_return - risk_free_rate
    sharpe = excess_return / annualized_vol if annualized_vol > 0 else 0
    
    # Sortino ratio (downside deviation)
    negative_returns = [r for r in returns if r < 0]
    downside_dev = (
        statistics.stdev(negative_returns) * (252 ** 0.5)
        if len(negative_returns) > 1 else 0
    )
    sortino = excess_return / downside_dev if downside_dev > 0 else 0
    
    # Calmar ratio
    calmar = annualized_return / max_dd if max_dd > 0 else 0
    
    # Trading metrics
    wins = [t for t in trade_results if t.get("profit", 0) > 0]
    losses = [t for t in trade_results if t.get("profit", 0) <= 0]
    
    avg_win = (
        statistics.mean([t["profit"] for t in wins])
        if wins else 0
    )
    avg_loss = (
        statistics.mean([abs(t["profit"]) for t in losses])
        if losses else 0
    )
    
    return PerformanceMetrics(
        total_return_pct=total_return * 100,
        annualized_return_pct=annualized_return * 100,
        volatility_pct=annualized_vol * 100,
        max_drawdown_pct=max_dd * 100,
        var_95_pct=var_95 * 100,
        sharpe_ratio=sharpe,
        sortino_ratio=sortino,
        calmar_ratio=calmar,
        total_trades=len(trade_results),
        win_rate=len(wins) / len(trade_results) if trade_results else 0,
        profit_factor=sum(t["profit"] for t in wins) / sum(abs(t["profit"]) for t in losses) if losses else float('inf'),
        avg_profit_per_trade=Decimal(str(statistics.mean([t["profit"] for t in trade_results]))) if trade_results else Decimal("0"),
        avg_win=Decimal(str(avg_win)),
        avg_loss=Decimal(str(avg_loss)),
        avg_slippage_bps=statistics.mean([t.get("slippage_bps", 0) for t in trade_results]) if trade_results else 0,
        avg_execution_time_ms=statistics.mean([t.get("execution_ms", 0) for t in trade_results]) if trade_results else 0,
        fill_rate=sum(1 for t in trade_results if t.get("filled", False)) / len(trade_results) if trade_results else 0
    )
```

---

## 5. Test Commands

```bash
# Run all tests
pytest tests/ -v

# Run unit tests only
pytest tests/unit/ -v

# Run with coverage
pytest tests/ --cov=src/arbitrage_bot --cov-report=html

# Run specific test file
pytest tests/unit/test_detectors/test_cross_exchange.py -v

# Run tests matching pattern
pytest tests/ -k "test_detect" -v

# Run async tests with timeout
pytest tests/ --timeout=30

# Run integration tests (requires API keys)
pytest tests/integration/ -v --env=test
```

---

## Next Steps
→ Proceed to **Stage 7: Risk, Security, and Monitoring Systems**
