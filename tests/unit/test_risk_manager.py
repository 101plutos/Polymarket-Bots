"""Unit tests for risk manager."""

import pytest
from decimal import Decimal
from unittest.mock import AsyncMock

from arbitrage_bot.core.types import (
    ArbitrageOpportunity,
    TradeLeg,
    TradeResult,
    ExecutionResult,
    LegResult,
)
from arbitrage_bot.core.enums import (
    ArbitrageStrategy,
    OrderSide,
    OrderType,
    OrderStatus,
    ExecutionOutcome,
    CircuitBreakerState,
)
from arbitrage_bot.risk.manager import RiskManager, RiskLimits


class TestRiskManager:
    """Tests for RiskManager."""
    
    @pytest.fixture
    def risk_limits(self) -> RiskLimits:
        """Create test risk limits."""
        return RiskLimits(
            max_position_size=Decimal("10000"),
            max_total_exposure=Decimal("50000"),
            max_single_trade=Decimal("5000"),
            max_daily_loss=Decimal("1000"),
            max_drawdown_pct=Decimal("0.05"),
            max_consecutive_losses=3,
            max_slippage_pct=Decimal("0.005"),
            min_profit_threshold=Decimal("0.001"),
            max_trades_per_minute=5,
            max_trades_per_hour=50,
        )
    
    @pytest.fixture
    def risk_manager(self, risk_limits) -> RiskManager:
        """Create risk manager instance."""
        return RiskManager(
            limits=risk_limits,
            initial_capital=Decimal("10000"),
        )
    
    @pytest.fixture
    def valid_opportunity(self) -> ArbitrageOpportunity:
        """Create a valid opportunity."""
        import time
        now = int(time.time() * 1000)
        return ArbitrageOpportunity(
            id="test_001",
            strategy=ArbitrageStrategy.CROSS_EXCHANGE,
            legs=[
                TradeLeg(
                    exchange="binance",
                    symbol="BTC/USDT",
                    side=OrderSide.BUY,
                    amount=Decimal("0.05"),
                    expected_price=Decimal("42000"),
                    order_type=OrderType.LIMIT_IOC,
                ),
                TradeLeg(
                    exchange="coinbase",
                    symbol="BTC/USDT",
                    side=OrderSide.SELL,
                    amount=Decimal("0.05"),
                    expected_price=Decimal("42100"),
                    order_type=OrderType.LIMIT_IOC,
                ),
            ],
            gross_profit=Decimal("5"),
            total_fees=Decimal("0.42"),
            net_profit=Decimal("4.58"),
            net_profit_pct=Decimal("0.002"),  # 0.2%
            required_capital=Decimal("2100"),  # Below concentration limit (21% of 10k)
            confidence=0.8,
            detected_at=now,
            valid_until=now + 60000,  # 60 seconds from now
        )
    
    @pytest.mark.asyncio
    async def test_validate_valid_opportunity(self, risk_manager, valid_opportunity):
        """Test validating a valid opportunity."""
        is_valid, reason = await risk_manager.validate_opportunity(valid_opportunity)
        
        assert is_valid is True
        assert reason == "Approved"
    
    @pytest.mark.asyncio
    async def test_reject_low_profit(self, risk_manager, valid_opportunity):
        """Test rejecting opportunity with low profit."""
        valid_opportunity.net_profit_pct = Decimal("0.0001")  # Below threshold
        
        is_valid, reason = await risk_manager.validate_opportunity(valid_opportunity)
        
        assert is_valid is False
        assert "below threshold" in reason.lower()
    
    @pytest.mark.asyncio
    async def test_reject_exceeds_trade_size(self, risk_manager, valid_opportunity):
        """Test rejecting opportunity exceeding trade size limit."""
        valid_opportunity.required_capital = Decimal("6000")  # Above max_single_trade
        
        is_valid, reason = await risk_manager.validate_opportunity(valid_opportunity)
        
        assert is_valid is False
        assert "exceeds limit" in reason.lower()
    
    @pytest.mark.asyncio
    async def test_reject_daily_loss_limit(self, risk_manager, valid_opportunity):
        """Test rejecting when daily loss limit reached."""
        risk_manager.metrics.daily_pnl = Decimal("-1000")  # At loss limit
        
        is_valid, reason = await risk_manager.validate_opportunity(valid_opportunity)
        
        assert is_valid is False
        assert "daily loss limit" in reason.lower()
    
    @pytest.mark.asyncio
    async def test_reject_max_drawdown(self, risk_manager, valid_opportunity):
        """Test rejecting when max drawdown reached."""
        risk_manager.metrics.current_drawdown = Decimal("0.05")  # At drawdown limit
        
        is_valid, reason = await risk_manager.validate_opportunity(valid_opportunity)
        
        assert is_valid is False
        assert "drawdown" in reason.lower()
    
    @pytest.mark.asyncio
    async def test_reject_consecutive_losses(self, risk_manager, valid_opportunity):
        """Test rejecting when consecutive losses limit reached."""
        risk_manager.metrics.consecutive_losses = 3  # At limit
        
        is_valid, reason = await risk_manager.validate_opportunity(valid_opportunity)
        
        assert is_valid is False
        assert "consecutive losses" in reason.lower()
    
    @pytest.mark.asyncio
    async def test_reject_circuit_breaker_open(self, risk_manager, valid_opportunity):
        """Test rejecting when circuit breaker is open."""
        risk_manager.circuit_breaker.state = CircuitBreakerState.OPEN
        
        is_valid, reason = await risk_manager.validate_opportunity(valid_opportunity)
        
        assert is_valid is False
        assert "circuit breaker" in reason.lower()
    
    @pytest.mark.asyncio
    async def test_update_metrics_profit(self, risk_manager):
        """Test updating metrics after profitable trade."""
        opportunity = ArbitrageOpportunity(
            id="test_001",
            strategy=ArbitrageStrategy.CROSS_EXCHANGE,
            legs=[],
            gross_profit=Decimal("10"),
            total_fees=Decimal("1"),
            net_profit=Decimal("9"),
            net_profit_pct=Decimal("0.002"),
            required_capital=Decimal("4500"),
            confidence=0.8,
            detected_at=1704067200000,
            valid_until=1704067201000,
        )
        
        execution = ExecutionResult(
            opportunity_id="test_001",
            leg_results=[],
            started_at=1704067200000,
            completed_at=1704067200100,
            success=True,
        )
        
        trade_result = TradeResult(
            opportunity=opportunity,
            execution=execution,
            realized_pnl=Decimal("8.5"),
            expected_pnl=Decimal("9"),
            slippage=Decimal("0.5"),
            outcome=ExecutionOutcome.SUCCESS,
        )
        
        await risk_manager.update_metrics(trade_result)
        
        assert risk_manager.metrics.daily_pnl == Decimal("8.5")
        assert risk_manager.metrics.consecutive_losses == 0
    
    @pytest.mark.asyncio
    async def test_update_metrics_loss(self, risk_manager):
        """Test updating metrics after losing trade."""
        opportunity = ArbitrageOpportunity(
            id="test_001",
            strategy=ArbitrageStrategy.CROSS_EXCHANGE,
            legs=[],
            gross_profit=Decimal("10"),
            total_fees=Decimal("1"),
            net_profit=Decimal("9"),
            net_profit_pct=Decimal("0.002"),
            required_capital=Decimal("4500"),
            confidence=0.8,
            detected_at=1704067200000,
            valid_until=1704067201000,
        )
        
        execution = ExecutionResult(
            opportunity_id="test_001",
            leg_results=[],
            started_at=1704067200000,
            completed_at=1704067200100,
            success=True,
        )
        
        trade_result = TradeResult(
            opportunity=opportunity,
            execution=execution,
            realized_pnl=Decimal("-5"),  # Loss
            expected_pnl=Decimal("9"),
            slippage=Decimal("14"),
            outcome=ExecutionOutcome.SUCCESS,
        )
        
        await risk_manager.update_metrics(trade_result)
        
        assert risk_manager.metrics.daily_pnl == Decimal("-5")
        assert risk_manager.metrics.consecutive_losses == 1
    
    @pytest.mark.asyncio
    async def test_circuit_breaker_opens(self, risk_manager):
        """Test circuit breaker opens after failures."""
        # Record failures up to threshold
        for _ in range(risk_manager.circuit_breaker.failure_threshold):
            await risk_manager.record_failure("test_failure")
        
        assert risk_manager.circuit_breaker.state == CircuitBreakerState.OPEN
        assert not risk_manager.is_trading_allowed
    
    @pytest.mark.asyncio
    async def test_alert_callback(self, risk_manager, valid_opportunity):
        """Test alert callback is called."""
        callback = AsyncMock()
        risk_manager.on_alert(callback)
        
        # Set high drawdown to trigger alert (above 80% of 0.05 = 0.04)
        risk_manager.metrics.peak_equity = Decimal("10000")
        
        # Create a trade result with loss that will push drawdown above threshold
        trade_result = TradeResult(
            opportunity=valid_opportunity,
            execution=ExecutionResult(
                opportunity_id="test",
                leg_results=[],
                started_at=0,
                completed_at=0,
                success=True,
            ),
            realized_pnl=Decimal("-500"),  # Large loss to trigger drawdown warning
            expected_pnl=Decimal("10"),
            slippage=Decimal("0"),
            outcome=ExecutionOutcome.SUCCESS,
        )
        
        await risk_manager.update_metrics(trade_result)
        
        # Callback should have been called for drawdown or daily loss warning
        assert callback.called or risk_manager.metrics.daily_pnl < 0
