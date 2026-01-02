# Stage 3: Functional & Technical Specifications

## Module Specifications

---

## 1. Data Collector Module

### 1.1 Purpose and Responsibilities
- Aggregate real-time market data from CEXs, DEXs, and prediction markets
- Normalize data into a unified format
- Maintain low-latency price cache
- Handle connection management and reconnection

### 1.2 Input/Output Data Formats

#### Input: Raw Exchange Data
```python
# CEX WebSocket Message (Binance example)
{
    "e": "trade",
    "s": "BTCUSDT",
    "p": "42000.50",
    "q": "0.5",
    "T": 1704067200000
}

# DEX Event (Uniswap example)
{
    "event": "Swap",
    "args": {
        "amount0In": "1000000000000000000",
        "amount1Out": "420050000000",
        "sender": "0x..."
    }
}
```

#### Output: Normalized Price Update
```python
@dataclass
class PriceUpdate:
    exchange: str           # "binance", "uniswap_v3"
    symbol: str             # "BTC/USDT"
    bid: Decimal            # Best bid price
    ask: Decimal            # Best ask price
    bid_size: Decimal       # Bid volume at best price
    ask_size: Decimal       # Ask volume at best price
    timestamp: int          # Unix timestamp (ms)
    source: str             # "websocket", "rest", "blockchain"
```

### 1.3 API Interfaces

```python
class BaseCollector(ABC):
    """Abstract base class for all data collectors."""
    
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
        """Subscribe to price updates for given symbols."""
        pass
    
    @abstractmethod
    async def get_orderbook(self, symbol: str, depth: int = 10) -> OrderBook:
        """Fetch order book snapshot."""
        pass
    
    @property
    @abstractmethod
    def is_connected(self) -> bool:
        """Check if collector is connected."""
        pass


class CEXCollector(BaseCollector):
    """Collector for centralized exchanges."""
    
    async def get_ticker(self, symbol: str) -> Ticker:
        """Get current ticker data."""
        pass
    
    async def get_recent_trades(self, symbol: str, limit: int = 100) -> List[Trade]:
        """Fetch recent trades."""
        pass


class DEXCollector(BaseCollector):
    """Collector for decentralized exchanges."""
    
    async def get_pool_state(self, pool_address: str) -> PoolState:
        """Get DEX pool liquidity state."""
        pass
    
    async def estimate_swap(self, token_in: str, token_out: str, amount: Decimal) -> SwapQuote:
        """Estimate swap output."""
        pass
```

### 1.4 Performance Requirements
| Metric | Requirement |
|--------|-------------|
| WebSocket Latency | <5ms from exchange |
| Price Cache Update | <1ms |
| Reconnection Time | <5s |
| Message Throughput | 10,000 msg/sec |
| Memory per Symbol | <1KB |

### 1.5 Fault Tolerance
- Automatic reconnection with exponential backoff
- Failover to REST API if WebSocket fails
- Stale data detection (>5s without update)
- Health check endpoints

---

## 2. Arbitrage Engine Module

### 2.1 Purpose and Responsibilities
- Detect arbitrage opportunities across all strategies
- Calculate profitability including all fees
- Prioritize opportunities by expected profit
- Emit signals for trade execution

### 2.2 Input/Output Data Formats

#### Input: Price Updates from Cache
```python
@dataclass
class MarketState:
    prices: Dict[str, Dict[str, PriceUpdate]]  # exchange -> symbol -> price
    orderbooks: Dict[str, Dict[str, OrderBook]]
    timestamp: int
```

#### Output: Arbitrage Opportunity
```python
@dataclass
class ArbitrageOpportunity:
    id: str                          # Unique opportunity ID
    strategy: ArbitrageStrategy      # CROSS_EXCHANGE, TRIANGULAR, etc.
    legs: List[TradeLeg]             # Individual trades to execute
    gross_profit: Decimal            # Profit before fees
    total_fees: Decimal              # All fees (trading + gas + withdrawal)
    net_profit: Decimal              # Final profit
    net_profit_pct: Decimal          # Percentage return
    required_capital: Decimal        # Capital needed
    confidence: float                # 0-1 confidence score
    valid_until: int                 # Expiration timestamp (ms)
    detected_at: int                 # Detection timestamp (ms)


@dataclass
class TradeLeg:
    exchange: str
    symbol: str
    side: OrderSide                  # BUY or SELL
    amount: Decimal
    expected_price: Decimal
    max_slippage: Decimal
```

### 2.3 Detection Algorithms

#### Cross-Exchange Arbitrage
```python
def detect_cross_exchange(
    prices: Dict[str, Dict[str, PriceUpdate]],
    symbol: str,
    min_spread_pct: Decimal = Decimal("0.001")
) -> Optional[ArbitrageOpportunity]:
    """
    Detect cross-exchange arbitrage.
    
    Algorithm:
    1. Find lowest ask across all exchanges
    2. Find highest bid across all exchanges
    3. If bid > ask (after fees), opportunity exists
    """
    pass
```

#### Triangular Arbitrage
```python
def detect_triangular(
    orderbook: Dict[str, OrderBook],
    base: str,
    quote: str,
    intermediate: str,
    amount: Decimal
) -> Optional[ArbitrageOpportunity]:
    """
    Detect triangular arbitrage within single exchange.
    
    Path: BASE -> INTERMEDIATE -> QUOTE -> BASE
    
    Algorithm:
    1. Calculate forward path: BASE->INT->QUOTE->BASE
    2. Calculate reverse path: BASE->QUOTE->INT->BASE
    3. Return most profitable if > threshold
    """
    pass
```

#### Prediction Market Arbitrage
```python
def detect_prediction_market(
    markets: Dict[str, PredictionMarket],
    correlation_matrix: pd.DataFrame
) -> List[ArbitrageOpportunity]:
    """
    Detect prediction market inefficiencies.
    
    Types:
    1. Binary completeness (Yes + No != 100%)
    2. Cross-platform price differences
    3. Correlated event mispricing
    """
    pass
```

### 2.4 Performance Requirements
| Metric | Requirement |
|--------|-------------|
| Detection Latency | <5ms per cycle |
| Cycle Frequency | Every price update |
| Memory Usage | <100MB |
| Opportunity Queue Size | 1000 max |

---

## 3. Trade Executor Module

### 3.1 Purpose and Responsibilities
- Execute trades with minimal latency
- Handle partial fills and retries
- Coordinate multi-leg trades
- Track execution status and costs

### 3.2 Input/Output Data Formats

#### Input: Execution Request
```python
@dataclass
class ExecutionRequest:
    opportunity_id: str
    legs: List[TradeLeg]
    execution_mode: ExecutionMode    # PARALLEL, SEQUENTIAL, ATOMIC
    max_slippage: Decimal
    timeout_ms: int
    retry_count: int
```

#### Output: Execution Result
```python
@dataclass
class ExecutionResult:
    opportunity_id: str
    status: ExecutionStatus          # SUCCESS, PARTIAL, FAILED
    legs: List[LegResult]
    total_cost: Decimal
    total_received: Decimal
    actual_profit: Decimal
    execution_time_ms: int
    errors: List[str]


@dataclass
class LegResult:
    leg_id: str
    status: LegStatus
    filled_amount: Decimal
    average_price: Decimal
    fees: Decimal
    order_ids: List[str]
    exchange_response: dict
```

### 3.3 Execution Strategies

```python
class ExecutionStrategy(ABC):
    """Base execution strategy."""
    
    @abstractmethod
    async def execute(self, request: ExecutionRequest) -> ExecutionResult:
        pass


class ParallelExecutor(ExecutionStrategy):
    """Execute all legs simultaneously."""
    
    async def execute(self, request: ExecutionRequest) -> ExecutionResult:
        tasks = [self._execute_leg(leg) for leg in request.legs]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        return self._aggregate_results(results)


class SequentialExecutor(ExecutionStrategy):
    """Execute legs one by one with confirmation."""
    
    async def execute(self, request: ExecutionRequest) -> ExecutionResult:
        results = []
        for leg in request.legs:
            result = await self._execute_leg(leg)
            if result.status == LegStatus.FAILED:
                await self._rollback(results)
                break
            results.append(result)
        return self._aggregate_results(results)
```

### 3.4 Performance Requirements
| Metric | Requirement |
|--------|-------------|
| Order Placement (CEX) | <50ms |
| Order Placement (DEX) | <2 blocks |
| Fill Confirmation | <100ms (CEX) |
| Retry Delay | 100ms, 500ms, 2000ms |
| Max Concurrent Orders | 50 |

---

## 4. Risk Manager Module

### 4.1 Purpose and Responsibilities
- Validate trades against risk limits
- Monitor portfolio exposure
- Trigger circuit breakers on anomalies
- Generate risk alerts

### 4.2 Risk Parameters

```python
@dataclass
class RiskLimits:
    # Position Limits
    max_position_per_asset: Decimal        # Max $ in single asset
    max_position_per_exchange: Decimal     # Max $ on single exchange
    max_total_exposure: Decimal            # Max total capital at risk
    
    # Loss Limits
    max_loss_per_trade: Decimal            # Max loss per trade
    max_daily_loss: Decimal                # Daily stop-loss
    max_drawdown: Decimal                  # Max drawdown from peak
    
    # Execution Limits
    max_slippage: Decimal                  # Max allowed slippage
    min_liquidity_ratio: Decimal           # Min liquidity vs order size
    max_order_size_pct: Decimal            # Max % of order book
    
    # Rate Limits
    max_trades_per_minute: int
    max_trades_per_hour: int
    cooldown_after_loss: int               # Seconds to wait after loss


@dataclass
class CircuitBreakerConfig:
    # Trigger Conditions
    consecutive_losses: int = 5            # Stop after N losses
    loss_rate_threshold: float = 0.3       # Stop if >30% loss rate (1hr)
    api_error_threshold: int = 10          # Stop on repeated API errors
    latency_threshold_ms: int = 500        # Stop if latency >500ms
    
    # Recovery
    cooldown_period: int = 300             # 5 min cooldown
    manual_reset_required: bool = False    # Require human approval
```

### 4.3 Validation Flow

```python
class RiskManager:
    """Central risk management."""
    
    async def validate_opportunity(
        self, 
        opportunity: ArbitrageOpportunity
    ) -> RiskValidation:
        """
        Validate opportunity against all risk rules.
        
        Returns:
            RiskValidation with approved/rejected status and reasons
        """
        checks = [
            self._check_position_limits(opportunity),
            self._check_exposure(opportunity),
            self._check_liquidity(opportunity),
            self._check_circuit_breakers(),
            self._check_rate_limits(),
        ]
        
        results = await asyncio.gather(*checks)
        return self._aggregate_validations(results)
    
    async def update_after_trade(self, result: ExecutionResult) -> None:
        """Update risk state after trade completion."""
        await self._update_positions(result)
        await self._update_pnl(result)
        await self._check_loss_triggers(result)
```

### 4.4 Monitoring Metrics
| Metric | Type | Alert Threshold |
|--------|------|-----------------|
| Total Exposure | Gauge | >80% of limit |
| Daily P&L | Gauge | <-5% daily |
| Win Rate (1hr) | Gauge | <50% |
| Avg Slippage | Histogram | >0.1% |
| API Errors | Counter | >5/min |
| Latency p99 | Histogram | >200ms |

---

## 5. Portfolio Manager Module

### 5.1 Purpose and Responsibilities
- Track balances across all exchanges
- Calculate real-time P&L
- Manage capital allocation
- Handle fund transfers

### 5.2 Data Structures

```python
@dataclass
class Portfolio:
    balances: Dict[str, Dict[str, Decimal]]  # exchange -> asset -> amount
    positions: Dict[str, Position]            # Active positions
    total_value_usd: Decimal
    unrealized_pnl: Decimal
    realized_pnl: Decimal
    last_updated: int


@dataclass
class Position:
    asset: str
    exchange: str
    amount: Decimal
    entry_price: Decimal
    current_price: Decimal
    unrealized_pnl: Decimal
    opened_at: int


@dataclass
class AllocationConfig:
    strategy_allocations: Dict[str, Decimal]  # strategy -> % allocation
    exchange_allocations: Dict[str, Decimal]  # exchange -> % allocation
    reserve_ratio: Decimal                    # % kept as reserve
    rebalance_threshold: Decimal              # Trigger rebalance at % drift
```

### 5.3 Balance Tracking

```python
class BalanceTracker:
    """Track balances across exchanges."""
    
    async def sync_all_balances(self) -> Dict[str, Dict[str, Decimal]]:
        """Fetch latest balances from all exchanges."""
        pass
    
    async def get_available_balance(
        self, 
        exchange: str, 
        asset: str
    ) -> Decimal:
        """Get available (non-locked) balance."""
        pass
    
    async def reserve_balance(
        self, 
        exchange: str, 
        asset: str, 
        amount: Decimal,
        opportunity_id: str
    ) -> bool:
        """Reserve balance for pending trade."""
        pass
    
    async def release_reservation(self, opportunity_id: str) -> None:
        """Release reserved balance."""
        pass
```

---

## 6. Exchange Adapters

### 6.1 Unified Interface

```python
class ExchangeAdapter(ABC):
    """Unified interface for all exchanges."""
    
    # Connection
    @abstractmethod
    async def connect(self) -> None: pass
    
    @abstractmethod
    async def disconnect(self) -> None: pass
    
    # Market Data
    @abstractmethod
    async def get_ticker(self, symbol: str) -> Ticker: pass
    
    @abstractmethod
    async def get_orderbook(self, symbol: str, depth: int) -> OrderBook: pass
    
    @abstractmethod
    async def subscribe_trades(self, symbol: str, callback: Callable) -> None: pass
    
    # Trading
    @abstractmethod
    async def place_order(self, order: Order) -> OrderResponse: pass
    
    @abstractmethod
    async def cancel_order(self, order_id: str) -> bool: pass
    
    @abstractmethod
    async def get_order_status(self, order_id: str) -> OrderStatus: pass
    
    # Account
    @abstractmethod
    async def get_balances(self) -> Dict[str, Decimal]: pass
    
    @abstractmethod
    async def get_positions(self) -> List[Position]: pass
    
    # Metadata
    @property
    @abstractmethod
    def exchange_name(self) -> str: pass
    
    @property
    @abstractmethod
    def supported_symbols(self) -> List[str]: pass
    
    @property
    @abstractmethod
    def fee_structure(self) -> FeeStructure: pass
```

### 6.2 CEX Adapter Implementation (Binance Example)

```python
class BinanceAdapter(ExchangeAdapter):
    """Binance exchange adapter."""
    
    def __init__(self, config: BinanceConfig):
        self.api_key = config.api_key
        self.api_secret = config.api_secret
        self.client: Optional[AsyncClient] = None
        self.ws_manager: Optional[BinanceSocketManager] = None
    
    async def connect(self) -> None:
        self.client = await AsyncClient.create(
            api_key=self.api_key,
            api_secret=self.api_secret
        )
        self.ws_manager = BinanceSocketManager(self.client)
    
    async def place_order(self, order: Order) -> OrderResponse:
        response = await self.client.create_order(
            symbol=order.symbol.replace("/", ""),
            side=order.side.value,
            type=order.type.value,
            quantity=str(order.amount),
            price=str(order.price) if order.price else None,
            timeInForce=order.time_in_force.value
        )
        return self._parse_order_response(response)
```

### 6.3 DEX Adapter Implementation (Uniswap Example)

```python
class UniswapV3Adapter(ExchangeAdapter):
    """Uniswap V3 adapter."""
    
    def __init__(self, config: UniswapConfig):
        self.rpc_url = config.rpc_url
        self.private_key = config.private_key
        self.router_address = config.router_address
        self.web3: Optional[AsyncWeb3] = None
    
    async def connect(self) -> None:
        self.web3 = AsyncWeb3(AsyncHTTPProvider(self.rpc_url))
        self.router = self.web3.eth.contract(
            address=self.router_address,
            abi=UNISWAP_ROUTER_ABI
        )
    
    async def place_order(self, order: Order) -> OrderResponse:
        # Build swap transaction
        tx = await self._build_swap_tx(order)
        
        # Sign and send
        signed = self.web3.eth.account.sign_transaction(
            tx, self.private_key
        )
        tx_hash = await self.web3.eth.send_raw_transaction(
            signed.rawTransaction
        )
        
        # Wait for confirmation
        receipt = await self.web3.eth.wait_for_transaction_receipt(tx_hash)
        return self._parse_swap_receipt(receipt)
```

### 6.4 Prediction Market Adapter (Polymarket Example)

```python
class PolymarketAdapter(ExchangeAdapter):
    """Polymarket CLOB adapter."""
    
    def __init__(self, config: PolymarketConfig):
        self.api_url = config.api_url
        self.private_key = config.private_key
        self.chain_id = 137  # Polygon
    
    async def get_markets(self) -> List[PredictionMarket]:
        """Fetch all active markets."""
        pass
    
    async def get_market_orderbook(
        self, 
        condition_id: str
    ) -> PredictionOrderBook:
        """Get order book for a specific market."""
        pass
    
    async def place_order(self, order: PredictionOrder) -> OrderResponse:
        """Place order on CLOB."""
        # Sign order with EIP-712
        signed_order = self._sign_order(order)
        
        # Submit to CLOB
        response = await self._submit_order(signed_order)
        return response
```

---

## 7. Logging & Monitoring Module

### 7.1 Logging Structure

```python
@dataclass
class TradeLog:
    timestamp: int
    opportunity_id: str
    strategy: str
    legs: List[dict]
    expected_profit: Decimal
    actual_profit: Decimal
    execution_time_ms: int
    status: str
    errors: List[str]
    metadata: dict


# Structured logging format
{
    "timestamp": "2025-01-02T10:30:00.000Z",
    "level": "INFO",
    "service": "arbitrage-bot",
    "module": "executor",
    "event": "trade_completed",
    "data": {
        "opportunity_id": "opp_abc123",
        "strategy": "cross_exchange",
        "profit_usd": "15.50",
        "execution_ms": 45
    },
    "trace_id": "trace_xyz789"
}
```

### 7.2 Metrics (Prometheus)

```python
# Counters
trades_total = Counter(
    'arbitrage_trades_total',
    'Total trades executed',
    ['strategy', 'exchange', 'status']
)

# Gauges
current_exposure = Gauge(
    'arbitrage_exposure_usd',
    'Current USD exposure',
    ['exchange']
)

# Histograms
execution_latency = Histogram(
    'arbitrage_execution_latency_seconds',
    'Trade execution latency',
    ['strategy'],
    buckets=[0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0]
)

profit_distribution = Histogram(
    'arbitrage_profit_usd',
    'Profit per trade',
    ['strategy'],
    buckets=[-10, -5, -1, 0, 1, 5, 10, 25, 50, 100]
)
```

### 7.3 Alert Configuration

```yaml
alerts:
  - name: high_loss_rate
    condition: "rate(trades_total{status='failed'}[5m]) / rate(trades_total[5m]) > 0.3"
    severity: critical
    action: pause_trading
    
  - name: high_latency
    condition: "histogram_quantile(0.99, execution_latency) > 0.5"
    severity: warning
    action: notify
    
  - name: low_balance
    condition: "portfolio_balance_usd < 1000"
    severity: critical
    action: pause_trading
```

---

## Next Steps
→ Proceed to **Stage 4: Development Roadmap**
