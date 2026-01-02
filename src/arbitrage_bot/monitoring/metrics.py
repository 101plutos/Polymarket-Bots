"""Prometheus metrics collection."""

from decimal import Decimal
from typing import Dict, Optional
import time
import logging

try:
    from prometheus_client import Counter, Histogram, Gauge, Info, generate_latest
    PROMETHEUS_AVAILABLE = True
except ImportError:
    PROMETHEUS_AVAILABLE = False


logger = logging.getLogger(__name__)


class MetricsCollector:
    """
    Centralized metrics collection for Prometheus.
    
    Collects and exposes metrics about:
    - Opportunities detected and executed
    - Trade execution latency
    - Portfolio value and P&L
    - Exchange connectivity
    - Error rates
    """
    
    def __init__(self):
        self._start_time = time.time()
        self._enabled = PROMETHEUS_AVAILABLE
        
        if not self._enabled:
            logger.warning("prometheus_client not installed, metrics disabled")
            return
        
        # Counters
        self.opportunities_detected = Counter(
            "arbitrage_opportunities_detected_total",
            "Total number of arbitrage opportunities detected",
            ["strategy", "symbol"]
        )
        
        self.opportunities_executed = Counter(
            "arbitrage_opportunities_executed_total",
            "Total number of opportunities executed",
            ["strategy", "symbol", "status"]
        )
        
        self.trades_executed = Counter(
            "trades_executed_total",
            "Total trades executed",
            ["exchange", "symbol", "side", "status"]
        )
        
        self.errors = Counter(
            "errors_total",
            "Total errors",
            ["component", "error_type"]
        )
        
        # Histograms
        self.opportunity_profit = Histogram(
            "arbitrage_opportunity_profit_percent",
            "Profit percentage of opportunities",
            ["strategy"],
            buckets=(0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1)
        )
        
        self.execution_latency = Histogram(
            "execution_latency_milliseconds",
            "Trade execution latency in milliseconds",
            ["exchange"],
            buckets=(10, 25, 50, 100, 250, 500, 1000, 2500, 5000)
        )
        
        self.detection_latency = Histogram(
            "detection_latency_milliseconds",
            "Opportunity detection latency",
            ["strategy"],
            buckets=(1, 5, 10, 25, 50, 100, 250)
        )
        
        # Gauges
        self.portfolio_value = Gauge(
            "portfolio_value_usd",
            "Current portfolio value in USD"
        )
        
        self.daily_pnl = Gauge(
            "daily_pnl_usd",
            "Daily profit/loss in USD"
        )
        
        self.current_drawdown = Gauge(
            "current_drawdown_percent",
            "Current drawdown percentage"
        )
        
        self.exchange_connected = Gauge(
            "exchange_connected",
            "Exchange connection status (1=connected, 0=disconnected)",
            ["exchange"]
        )
        
        self.circuit_breaker_state = Gauge(
            "circuit_breaker_state",
            "Circuit breaker state (0=closed, 1=half_open, 2=open)"
        )
        
        # Info
        self.bot_info = Info(
            "arbitrage_bot",
            "Arbitrage bot information"
        )
    
    def record_opportunity_detected(
        self,
        strategy: str,
        symbol: str,
        profit_pct: float,
    ) -> None:
        """Record a detected opportunity."""
        if not self._enabled:
            return
        
        self.opportunities_detected.labels(
            strategy=strategy,
            symbol=symbol
        ).inc()
        
        self.opportunity_profit.labels(
            strategy=strategy
        ).observe(profit_pct)
    
    def record_opportunity_executed(
        self,
        strategy: str,
        symbol: str,
        status: str,
    ) -> None:
        """Record an executed opportunity."""
        if not self._enabled:
            return
        
        self.opportunities_executed.labels(
            strategy=strategy,
            symbol=symbol,
            status=status
        ).inc()
    
    def record_trade(
        self,
        exchange: str,
        symbol: str,
        side: str,
        status: str,
        latency_ms: float,
    ) -> None:
        """Record a trade execution."""
        if not self._enabled:
            return
        
        self.trades_executed.labels(
            exchange=exchange,
            symbol=symbol,
            side=side,
            status=status
        ).inc()
        
        self.execution_latency.labels(
            exchange=exchange
        ).observe(latency_ms)
    
    def record_error(
        self,
        component: str,
        error_type: str,
    ) -> None:
        """Record an error."""
        if not self._enabled:
            return
        
        self.errors.labels(
            component=component,
            error_type=error_type
        ).inc()
    
    def update_portfolio_metrics(
        self,
        portfolio_value: Decimal,
        daily_pnl: Decimal,
        drawdown: Decimal,
    ) -> None:
        """Update portfolio-related metrics."""
        if not self._enabled:
            return
        
        self.portfolio_value.set(float(portfolio_value))
        self.daily_pnl.set(float(daily_pnl))
        self.current_drawdown.set(float(drawdown))
    
    def set_exchange_status(self, exchange: str, connected: bool) -> None:
        """Set exchange connection status."""
        if not self._enabled:
            return
        
        self.exchange_connected.labels(
            exchange=exchange
        ).set(1 if connected else 0)
    
    def set_circuit_breaker_state(self, state: int) -> None:
        """Set circuit breaker state (0=closed, 1=half_open, 2=open)."""
        if not self._enabled:
            return
        
        self.circuit_breaker_state.set(state)
    
    def set_bot_info(
        self,
        version: str,
        environment: str,
        strategies: str,
    ) -> None:
        """Set bot information."""
        if not self._enabled:
            return
        
        self.bot_info.info({
            "version": version,
            "environment": environment,
            "strategies": strategies,
            "start_time": str(self._start_time),
        })
    
    def generate_metrics(self) -> bytes:
        """Generate metrics in Prometheus format."""
        if not self._enabled:
            return b""
        return generate_latest()
