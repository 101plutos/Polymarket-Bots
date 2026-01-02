"""Risk management system."""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Dict, List, Optional, Callable, Coroutine, Any
from datetime import datetime, timedelta
import asyncio
import logging

from arbitrage_bot.core.types import ArbitrageOpportunity, TradeResult
from arbitrage_bot.core.enums import CircuitBreakerState, RiskLevel
from arbitrage_bot.core.exceptions import RiskLimitError, CircuitBreakerError


logger = logging.getLogger(__name__)

AlertCallback = Callable[[Dict[str, Any]], Coroutine[Any, Any, None]]


@dataclass
class RiskLimits:
    """Risk limits configuration."""
    
    # Position limits
    max_position_size: Decimal = Decimal("10000")
    max_total_exposure: Decimal = Decimal("100000")
    max_single_trade: Decimal = Decimal("5000")
    
    # Loss limits
    max_daily_loss: Decimal = Decimal("1000")
    max_drawdown_pct: Decimal = Decimal("0.05")
    max_consecutive_losses: int = 5
    
    # Execution limits
    max_slippage_pct: Decimal = Decimal("0.005")
    min_profit_threshold: Decimal = Decimal("0.001")
    max_execution_time_ms: int = 5000
    
    # Rate limits
    max_trades_per_minute: int = 10
    max_trades_per_hour: int = 100
    
    # Concentration limits
    max_exchange_concentration: Decimal = Decimal("0.4")
    max_asset_concentration: Decimal = Decimal("0.3")


@dataclass
class RiskMetrics:
    """Current risk metrics."""
    
    total_exposure: Decimal = Decimal("0")
    daily_pnl: Decimal = Decimal("0")
    current_drawdown: Decimal = Decimal("0")
    peak_equity: Decimal = Decimal("0")
    consecutive_losses: int = 0
    trades_last_minute: int = 0
    trades_last_hour: int = 0
    active_positions: Dict[str, Decimal] = field(default_factory=dict)
    exchange_exposure: Dict[str, Decimal] = field(default_factory=dict)


@dataclass
class CircuitBreaker:
    """Circuit breaker for trading halt."""
    
    state: CircuitBreakerState = CircuitBreakerState.CLOSED
    failure_count: int = 0
    failure_threshold: int = 5
    recovery_timeout: int = 300  # seconds
    last_failure_time: Optional[datetime] = None
    half_open_success_count: int = 0
    half_open_threshold: int = 3


class RiskManager:
    """
    Central risk management system.
    
    Responsibilities:
    - Validate opportunities against risk limits
    - Track exposure and P&L
    - Manage circuit breaker
    - Generate risk alerts
    
    Example:
        risk_manager = RiskManager(limits, initial_capital=10000)
        
        is_valid, reason = await risk_manager.validate_opportunity(opp)
        if is_valid:
            # Execute trade
            await risk_manager.update_metrics(result)
    """
    
    def __init__(
        self,
        limits: RiskLimits,
        initial_capital: Decimal,
    ):
        self.limits = limits
        self.initial_capital = initial_capital
        self.metrics = RiskMetrics(peak_equity=initial_capital)
        self.circuit_breaker = CircuitBreaker()
        
        self._trade_history: List[Dict] = []
        self._alert_callbacks: List[AlertCallback] = []
        self._lock = asyncio.Lock()
    
    async def validate_opportunity(
        self,
        opportunity: ArbitrageOpportunity,
    ) -> tuple[bool, str]:
        """
        Validate if an arbitrage opportunity should be executed.
        
        Args:
            opportunity: Opportunity to validate
            
        Returns:
            Tuple of (is_valid, reason)
        """
        async with self._lock:
            # Check circuit breaker
            if self.circuit_breaker.state == CircuitBreakerState.OPEN:
                return False, "Circuit breaker is OPEN"
            
            # Check daily loss limit
            if self.metrics.daily_pnl <= -self.limits.max_daily_loss:
                return False, "Daily loss limit reached"
            
            # Check drawdown limit
            if self.metrics.current_drawdown >= self.limits.max_drawdown_pct:
                return False, f"Max drawdown {self.limits.max_drawdown_pct}% reached"
            
            # Check position size
            if opportunity.required_capital > self.limits.max_single_trade:
                return False, f"Trade size {opportunity.required_capital} exceeds limit"
            
            # Check total exposure
            new_exposure = self.metrics.total_exposure + opportunity.required_capital
            if new_exposure > self.limits.max_total_exposure:
                return False, "Would exceed total exposure limit"
            
            # Check profit threshold
            if opportunity.net_profit_pct < self.limits.min_profit_threshold:
                return False, f"Profit {opportunity.net_profit_pct}% below threshold"
            
            # Check rate limits
            self._update_trade_counters()
            
            if self.metrics.trades_last_minute >= self.limits.max_trades_per_minute:
                return False, "Rate limit: too many trades per minute"
            
            if self.metrics.trades_last_hour >= self.limits.max_trades_per_hour:
                return False, "Rate limit: too many trades per hour"
            
            # Check consecutive losses
            if self.metrics.consecutive_losses >= self.limits.max_consecutive_losses:
                return False, f"Consecutive losses ({self.metrics.consecutive_losses}) limit reached"
            
            # Check exchange concentration
            for leg in opportunity.legs:
                exchange = leg.exchange
                leg_value = leg.amount * leg.expected_price
                current_exposure = self.metrics.exchange_exposure.get(exchange, Decimal("0"))
                new_exchange_exposure = (current_exposure + leg_value) / self.initial_capital
                
                if new_exchange_exposure > self.limits.max_exchange_concentration:
                    return False, f"Would exceed {exchange} concentration limit"
            
            return True, "Approved"
    
    async def update_metrics(self, trade_result: TradeResult) -> None:
        """
        Update risk metrics after a trade.
        
        Args:
            trade_result: Result of the executed trade
        """
        async with self._lock:
            # Update PnL
            self.metrics.daily_pnl += trade_result.realized_pnl
            
            # Update peak equity and drawdown
            current_equity = self.initial_capital + self.metrics.daily_pnl
            if current_equity > self.metrics.peak_equity:
                self.metrics.peak_equity = current_equity
            
            if self.metrics.peak_equity > 0:
                self.metrics.current_drawdown = (
                    (self.metrics.peak_equity - current_equity) / self.metrics.peak_equity
                )
            
            # Update consecutive losses
            if trade_result.realized_pnl < 0:
                self.metrics.consecutive_losses += 1
            else:
                self.metrics.consecutive_losses = 0
            
            # Update trade counters
            self._trade_history.append({
                "timestamp": datetime.now(),
                "pnl": trade_result.realized_pnl,
            })
            self._update_trade_counters()
            
            # Check for alerts
            await self._check_alerts()
            
            # Log metrics
            logger.info(
                f"Risk metrics updated: PnL={self.metrics.daily_pnl}, "
                f"Drawdown={self.metrics.current_drawdown:.2%}"
            )
    
    def _update_trade_counters(self) -> None:
        """Update trades per minute/hour counters."""
        now = datetime.now()
        minute_ago = now - timedelta(minutes=1)
        hour_ago = now - timedelta(hours=1)
        
        self.metrics.trades_last_minute = sum(
            1 for t in self._trade_history
            if t["timestamp"] > minute_ago
        )
        self.metrics.trades_last_hour = sum(
            1 for t in self._trade_history
            if t["timestamp"] > hour_ago
        )
        
        # Cleanup old history
        day_ago = now - timedelta(days=1)
        self._trade_history = [
            t for t in self._trade_history
            if t["timestamp"] > day_ago
        ]
    
    async def _check_alerts(self) -> None:
        """Check and trigger risk alerts."""
        alerts = []
        
        # Drawdown warning
        if self.metrics.current_drawdown >= self.limits.max_drawdown_pct * Decimal("0.8"):
            alerts.append({
                "level": RiskLevel.HIGH,
                "type": "drawdown_warning",
                "message": f"Drawdown at {self.metrics.current_drawdown:.2%}",
            })
        
        # Daily loss warning
        if self.metrics.daily_pnl <= -self.limits.max_daily_loss * Decimal("0.8"):
            alerts.append({
                "level": RiskLevel.HIGH,
                "type": "daily_loss_warning",
                "message": f"Daily PnL at {self.metrics.daily_pnl}",
            })
        
        # Consecutive losses warning
        if self.metrics.consecutive_losses >= self.limits.max_consecutive_losses - 1:
            alerts.append({
                "level": RiskLevel.MEDIUM,
                "type": "consecutive_losses_warning",
                "message": f"Consecutive losses: {self.metrics.consecutive_losses}",
            })
        
        # Notify callbacks
        for alert in alerts:
            for callback in self._alert_callbacks:
                try:
                    await callback(alert)
                except Exception as e:
                    logger.error(f"Error in alert callback: {e}")
    
    async def record_failure(self, failure_type: str) -> None:
        """
        Record a failure for circuit breaker.
        
        Args:
            failure_type: Type of failure
        """
        async with self._lock:
            self.circuit_breaker.failure_count += 1
            self.circuit_breaker.last_failure_time = datetime.now()
            
            if self.circuit_breaker.failure_count >= self.circuit_breaker.failure_threshold:
                self.circuit_breaker.state = CircuitBreakerState.OPEN
                await self._notify_circuit_breaker_open()
                logger.warning("Circuit breaker OPENED")
    
    async def record_success(self) -> None:
        """Record a successful execution for circuit breaker recovery."""
        async with self._lock:
            if self.circuit_breaker.state == CircuitBreakerState.HALF_OPEN:
                self.circuit_breaker.half_open_success_count += 1
                
                if self.circuit_breaker.half_open_success_count >= self.circuit_breaker.half_open_threshold:
                    self.circuit_breaker.state = CircuitBreakerState.CLOSED
                    self.circuit_breaker.failure_count = 0
                    self.circuit_breaker.half_open_success_count = 0
                    logger.info("Circuit breaker CLOSED")
    
    async def check_circuit_breaker_recovery(self) -> None:
        """Check if circuit breaker should transition to half-open."""
        if self.circuit_breaker.state != CircuitBreakerState.OPEN:
            return
        
        if self.circuit_breaker.last_failure_time is None:
            return
        
        elapsed = (datetime.now() - self.circuit_breaker.last_failure_time).total_seconds()
        
        if elapsed >= self.circuit_breaker.recovery_timeout:
            self.circuit_breaker.state = CircuitBreakerState.HALF_OPEN
            self.circuit_breaker.half_open_success_count = 0
            logger.info("Circuit breaker moved to HALF_OPEN")
    
    async def _notify_circuit_breaker_open(self) -> None:
        """Notify that circuit breaker has opened."""
        for callback in self._alert_callbacks:
            try:
                await callback({
                    "level": RiskLevel.CRITICAL,
                    "type": "circuit_breaker_open",
                    "message": "Trading halted due to repeated failures",
                })
            except Exception as e:
                logger.error(f"Error notifying circuit breaker: {e}")
    
    def on_alert(self, callback: AlertCallback) -> None:
        """Register alert callback."""
        self._alert_callbacks.append(callback)
    
    async def reset_daily_metrics(self) -> None:
        """Reset daily metrics (called at end of trading day)."""
        async with self._lock:
            self.metrics.daily_pnl = Decimal("0")
            self.metrics.trades_last_minute = 0
            self.metrics.trades_last_hour = 0
            self._trade_history.clear()
            logger.info("Daily risk metrics reset")
    
    @property
    def is_trading_allowed(self) -> bool:
        """Check if trading is currently allowed."""
        return self.circuit_breaker.state != CircuitBreakerState.OPEN
