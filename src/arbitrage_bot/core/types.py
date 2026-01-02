"""Core data types for the arbitrage bot."""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Dict, List, Optional, Any
from datetime import datetime

from arbitrage_bot.core.enums import (
    ArbitrageStrategy,
    OrderSide,
    OrderType,
    OrderStatus,
    ExecutionOutcome,
)


@dataclass(slots=True)
class PriceUpdate:
    """
    Normalized price update from an exchange.
    
    Attributes:
        exchange: Exchange identifier
        symbol: Trading pair symbol (e.g., "BTC/USDT")
        bid: Best bid price
        ask: Best ask price
        bid_size: Size available at best bid
        ask_size: Size available at best ask
        timestamp: Unix timestamp in milliseconds
    """
    exchange: str
    symbol: str
    bid: Decimal
    ask: Decimal
    bid_size: Decimal
    ask_size: Decimal
    timestamp: int
    
    @property
    def spread(self) -> Decimal:
        """Calculate bid-ask spread."""
        return self.ask - self.bid
    
    @property
    def spread_pct(self) -> Decimal:
        """Calculate spread as percentage of mid price."""
        mid = (self.bid + self.ask) / 2
        if mid == 0:
            return Decimal("0")
        return self.spread / mid
    
    @property
    def mid_price(self) -> Decimal:
        """Calculate mid price."""
        return (self.bid + self.ask) / 2


@dataclass(slots=True)
class OrderBookLevel:
    """Single level in an order book."""
    price: Decimal
    size: Decimal


@dataclass
class OrderBook:
    """
    Order book snapshot from an exchange.
    
    Attributes:
        exchange: Exchange identifier
        symbol: Trading pair symbol
        bids: List of bid levels (price, size), sorted best to worst
        asks: List of ask levels (price, size), sorted best to worst
        timestamp: Unix timestamp in milliseconds
    """
    exchange: str
    symbol: str
    bids: List[OrderBookLevel]
    asks: List[OrderBookLevel]
    timestamp: int
    
    @property
    def best_bid(self) -> Optional[OrderBookLevel]:
        """Get best bid level."""
        return self.bids[0] if self.bids else None
    
    @property
    def best_ask(self) -> Optional[OrderBookLevel]:
        """Get best ask level."""
        return self.asks[0] if self.asks else None
    
    @property
    def spread(self) -> Optional[Decimal]:
        """Calculate spread."""
        if self.best_bid and self.best_ask:
            return self.best_ask.price - self.best_bid.price
        return None
    
    def get_depth(self, side: OrderSide, levels: int = 10) -> Decimal:
        """Get total depth for n levels on a side."""
        book = self.bids if side == OrderSide.BUY else self.asks
        return sum(level.size for level in book[:levels])
    
    def get_vwap(self, side: OrderSide, size: Decimal) -> Optional[Decimal]:
        """
        Calculate volume-weighted average price for a given size.
        
        Args:
            side: Which side to execute on (BUY = asks, SELL = bids)
            size: Size to fill
            
        Returns:
            VWAP or None if insufficient liquidity
        """
        book = self.asks if side == OrderSide.BUY else self.bids
        remaining = size
        total_cost = Decimal("0")
        
        for level in book:
            if remaining <= 0:
                break
            
            fill_size = min(remaining, level.size)
            total_cost += fill_size * level.price
            remaining -= fill_size
        
        if remaining > 0:
            return None  # Insufficient liquidity
        
        return total_cost / size


@dataclass
class TradeLeg:
    """
    Single leg of an arbitrage trade.
    
    Attributes:
        exchange: Exchange to execute on
        symbol: Trading pair
        side: Buy or sell
        amount: Amount to trade
        expected_price: Expected execution price
        order_type: Type of order to use
    """
    exchange: str
    symbol: str
    side: OrderSide
    amount: Decimal
    expected_price: Decimal
    order_type: OrderType = OrderType.LIMIT_IOC
    
    @property
    def notional_value(self) -> Decimal:
        """Calculate notional value of the leg."""
        return self.amount * self.expected_price


@dataclass
class ArbitrageOpportunity:
    """
    Detected arbitrage opportunity.
    
    Attributes:
        id: Unique identifier
        strategy: Type of arbitrage strategy
        legs: List of trade legs to execute
        gross_profit: Expected gross profit before fees
        total_fees: Estimated total fees
        net_profit: Expected net profit after fees
        net_profit_pct: Net profit as percentage of capital
        required_capital: Capital required to execute
        confidence: Confidence score (0-1)
        valid_until: Timestamp when opportunity expires
        detected_at: Timestamp when detected
        metadata: Additional strategy-specific data
    """
    id: str
    strategy: ArbitrageStrategy
    legs: List[TradeLeg]
    gross_profit: Decimal
    total_fees: Decimal
    net_profit: Decimal
    net_profit_pct: Decimal
    required_capital: Decimal
    confidence: float
    valid_until: int
    detected_at: int
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    @property
    def is_valid(self) -> bool:
        """Check if opportunity is still valid."""
        import time
        return int(time.time() * 1000) < self.valid_until
    
    @property
    def age_ms(self) -> int:
        """Get age of opportunity in milliseconds."""
        import time
        return int(time.time() * 1000) - self.detected_at


@dataclass
class LegResult:
    """Result of executing a single trade leg."""
    exchange: str
    symbol: str
    side: OrderSide
    order_id: str
    status: OrderStatus
    requested_amount: Decimal
    filled_amount: Decimal
    filled_price: Decimal
    fee: Decimal
    fee_currency: str
    started_at: int
    completed_at: int
    error: Optional[str] = None
    
    @property
    def slippage(self) -> Decimal:
        """Calculate slippage from expected price."""
        # Would need expected_price to calculate
        return Decimal("0")
    
    @property
    def execution_time_ms(self) -> int:
        """Get execution time in milliseconds."""
        return self.completed_at - self.started_at


@dataclass
class ExecutionResult:
    """Result of executing an arbitrage opportunity."""
    opportunity_id: str
    leg_results: List[LegResult]
    started_at: int
    completed_at: int
    success: bool
    error: Optional[str] = None
    
    @property
    def total_fees(self) -> Decimal:
        """Calculate total fees across all legs."""
        return sum(leg.fee for leg in self.leg_results)
    
    @property
    def execution_time_ms(self) -> int:
        """Get total execution time in milliseconds."""
        return self.completed_at - self.started_at


@dataclass
class TradeResult:
    """
    Complete trade result with profit/loss calculation.
    
    Attributes:
        opportunity: Original opportunity
        execution: Execution result
        realized_pnl: Actual profit/loss after execution
        expected_pnl: Expected profit/loss before execution
        slippage: Total slippage across all legs
    """
    opportunity: ArbitrageOpportunity
    execution: ExecutionResult
    realized_pnl: Decimal
    expected_pnl: Decimal
    slippage: Decimal
    outcome: ExecutionOutcome
    
    @property
    def pnl_deviation(self) -> Decimal:
        """Calculate deviation from expected PnL."""
        if self.expected_pnl == 0:
            return Decimal("0")
        return (self.realized_pnl - self.expected_pnl) / abs(self.expected_pnl)


@dataclass
class Balance:
    """Account balance for a single asset."""
    asset: str
    free: Decimal
    locked: Decimal
    
    @property
    def total(self) -> Decimal:
        """Get total balance."""
        return self.free + self.locked


@dataclass
class Position:
    """Open position tracking."""
    exchange: str
    symbol: str
    side: OrderSide
    amount: Decimal
    entry_price: Decimal
    current_price: Decimal
    unrealized_pnl: Decimal
    opened_at: int


@dataclass
class ExchangeInfo:
    """Exchange configuration and limits."""
    exchange: str
    maker_fee: Decimal
    taker_fee: Decimal
    min_order_size: Dict[str, Decimal]  # symbol -> min size
    price_precision: Dict[str, int]      # symbol -> decimal places
    size_precision: Dict[str, int]       # symbol -> decimal places
    rate_limits: Dict[str, int]          # endpoint -> requests per minute
