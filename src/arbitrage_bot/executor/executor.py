"""Trade execution manager."""

from decimal import Decimal
from typing import Dict, List, Optional, Any, Callable, Coroutine
import asyncio
import logging
import time

from arbitrage_bot.core.types import (
    ArbitrageOpportunity,
    TradeLeg,
    ExecutionResult,
    LegResult,
    TradeResult,
)
from arbitrage_bot.core.enums import OrderStatus, ExecutionOutcome
from arbitrage_bot.core.exceptions import (
    ExecutionError,
    TimeoutError,
    SlippageError,
)
from arbitrage_bot.config.settings import Settings, get_settings


logger = logging.getLogger(__name__)

ExecutionCallback = Callable[[TradeResult], Coroutine[Any, Any, None]]


class TradeExecutor:
    """
    Executes arbitrage opportunities across exchanges.
    
    Responsibilities:
    - Validate opportunities before execution
    - Execute trade legs (potentially in parallel)
    - Handle partial fills and failures
    - Calculate actual P&L
    
    Example:
        executor = TradeExecutor(adapters)
        executor.on_execution(handle_result)
        
        result = await executor.execute(opportunity)
    """
    
    def __init__(
        self,
        exchange_adapters: Dict[str, Any],
        settings: Optional[Settings] = None,
        paper_trading: bool = True,
    ):
        """
        Initialize trade executor.
        
        Args:
            exchange_adapters: Dict of exchange name -> adapter instance
            settings: Application settings
            paper_trading: If True, simulate trades instead of real execution
        """
        self.adapters = exchange_adapters
        self.settings = settings or get_settings()
        self.paper_trading = paper_trading
        
        self._callbacks: List[ExecutionCallback] = []
        self._active_executions: Dict[str, asyncio.Task] = {}
        
        # Execution limits
        self.max_execution_time_ms = self.settings.risk.max_execution_time_ms
        self.max_slippage_pct = self.settings.risk.max_slippage_pct
        self.retry_attempts = self.settings.trading.retry_attempts
    
    def on_execution(self, callback: ExecutionCallback) -> None:
        """Register callback for execution results."""
        self._callbacks.append(callback)
    
    async def execute(
        self,
        opportunity: ArbitrageOpportunity,
        validate: bool = True,
    ) -> TradeResult:
        """
        Execute an arbitrage opportunity.
        
        Args:
            opportunity: Opportunity to execute
            validate: Whether to validate before execution
            
        Returns:
            TradeResult with execution details
        """
        start_time = int(time.time() * 1000)
        
        try:
            # Validate opportunity
            if validate:
                self._validate_opportunity(opportunity)
            
            # Execute legs
            execution = await self._execute_legs(opportunity)
            
            # Calculate actual P&L
            result = self._calculate_result(opportunity, execution)
            
            # Notify callbacks
            await self._notify_callbacks(result)
            
            return result
            
        except Exception as e:
            logger.error(f"Execution failed for {opportunity.id}: {e}")
            
            # Create failed result
            execution = ExecutionResult(
                opportunity_id=opportunity.id,
                leg_results=[],
                started_at=start_time,
                completed_at=int(time.time() * 1000),
                success=False,
                error=str(e),
            )
            
            result = TradeResult(
                opportunity=opportunity,
                execution=execution,
                realized_pnl=Decimal("0"),
                expected_pnl=opportunity.net_profit,
                slippage=Decimal("0"),
                outcome=ExecutionOutcome.FAILED,
            )
            
            await self._notify_callbacks(result)
            return result
    
    def _validate_opportunity(self, opportunity: ArbitrageOpportunity) -> None:
        """Validate opportunity before execution."""
        # Check if still valid
        if not opportunity.is_valid:
            raise ExecutionError(
                f"Opportunity {opportunity.id} has expired",
                opportunity_id=opportunity.id,
            )
        
        # Check we have adapters for all exchanges
        for leg in opportunity.legs:
            if leg.exchange not in self.adapters:
                raise ExecutionError(
                    f"No adapter for exchange: {leg.exchange}",
                    opportunity_id=opportunity.id,
                )
    
    async def _execute_legs(
        self,
        opportunity: ArbitrageOpportunity,
    ) -> ExecutionResult:
        """Execute all legs of the opportunity."""
        start_time = int(time.time() * 1000)
        leg_results = []
        
        # For simplicity, execute legs sequentially
        # In production, you might execute in parallel for speed
        # but need careful handling of partial fills
        
        for i, leg in enumerate(opportunity.legs):
            try:
                result = await self._execute_leg(leg, opportunity.id, i)
                leg_results.append(result)
                
                # Check for failure
                if result.status not in [OrderStatus.FILLED, OrderStatus.PARTIAL]:
                    break
                    
            except Exception as e:
                logger.error(f"Leg {i} failed: {e}")
                leg_results.append(self._create_failed_leg_result(leg, str(e)))
                break
        
        completed_time = int(time.time() * 1000)
        
        # Determine overall success
        success = all(
            r.status == OrderStatus.FILLED
            for r in leg_results
        ) and len(leg_results) == len(opportunity.legs)
        
        return ExecutionResult(
            opportunity_id=opportunity.id,
            leg_results=leg_results,
            started_at=start_time,
            completed_at=completed_time,
            success=success,
        )
    
    async def _execute_leg(
        self,
        leg: TradeLeg,
        opportunity_id: str,
        leg_index: int,
    ) -> LegResult:
        """Execute a single trade leg."""
        start_time = int(time.time() * 1000)
        
        if self.paper_trading:
            # Simulate execution
            return await self._simulate_leg(leg, start_time)
        
        # Real execution
        adapter = self.adapters[leg.exchange]
        
        try:
            # Place order with timeout
            order = await asyncio.wait_for(
                adapter.place_order(
                    symbol=leg.symbol,
                    side=leg.side.value,
                    order_type=leg.order_type.value,
                    amount=leg.amount,
                    price=leg.expected_price,
                ),
                timeout=self.max_execution_time_ms / 1000,
            )
            
            # Wait for fill
            filled_order = await asyncio.wait_for(
                adapter.wait_for_fill(order["id"]),
                timeout=self.max_execution_time_ms / 1000,
            )
            
            completed_time = int(time.time() * 1000)
            
            # Check slippage
            slippage = abs(
                filled_order["price"] - leg.expected_price
            ) / leg.expected_price
            
            if slippage > self.max_slippage_pct:
                logger.warning(
                    f"High slippage on {leg.exchange}: "
                    f"{float(slippage * 100):.2f}%"
                )
            
            return LegResult(
                exchange=leg.exchange,
                symbol=leg.symbol,
                side=leg.side,
                order_id=filled_order["id"],
                status=OrderStatus.FILLED,
                requested_amount=leg.amount,
                filled_amount=Decimal(str(filled_order["filled"])),
                filled_price=Decimal(str(filled_order["price"])),
                fee=Decimal(str(filled_order.get("fee", 0))),
                fee_currency=filled_order.get("fee_currency", "USDT"),
                started_at=start_time,
                completed_at=completed_time,
            )
            
        except asyncio.TimeoutError:
            raise TimeoutError(
                f"Execution timeout on {leg.exchange}",
                timeout_ms=self.max_execution_time_ms,
            )
    
    async def _simulate_leg(self, leg: TradeLeg, start_time: int) -> LegResult:
        """Simulate leg execution for paper trading."""
        # Simulate small latency
        await asyncio.sleep(0.05)  # 50ms
        
        # Simulate small slippage
        import random
        slippage_pct = Decimal(str(random.uniform(-0.001, 0.002)))
        filled_price = leg.expected_price * (Decimal("1") + slippage_pct)
        
        # Simulate fee
        fee_rate = Decimal("0.001")
        fee = leg.amount * filled_price * fee_rate
        
        completed_time = int(time.time() * 1000)
        
        return LegResult(
            exchange=leg.exchange,
            symbol=leg.symbol,
            side=leg.side,
            order_id=f"paper_{start_time}",
            status=OrderStatus.FILLED,
            requested_amount=leg.amount,
            filled_amount=leg.amount,
            filled_price=filled_price,
            fee=fee,
            fee_currency="USDT",
            started_at=start_time,
            completed_at=completed_time,
        )
    
    def _create_failed_leg_result(self, leg: TradeLeg, error: str) -> LegResult:
        """Create a failed leg result."""
        now = int(time.time() * 1000)
        return LegResult(
            exchange=leg.exchange,
            symbol=leg.symbol,
            side=leg.side,
            order_id="",
            status=OrderStatus.FAILED,
            requested_amount=leg.amount,
            filled_amount=Decimal("0"),
            filled_price=Decimal("0"),
            fee=Decimal("0"),
            fee_currency="USDT",
            started_at=now,
            completed_at=now,
            error=error,
        )
    
    def _calculate_result(
        self,
        opportunity: ArbitrageOpportunity,
        execution: ExecutionResult,
    ) -> TradeResult:
        """Calculate final trade result with P&L."""
        # Calculate realized P&L from leg results
        total_cost = Decimal("0")
        total_revenue = Decimal("0")
        total_fees = execution.total_fees
        total_slippage = Decimal("0")
        
        for leg, leg_result in zip(opportunity.legs, execution.leg_results):
            value = leg_result.filled_amount * leg_result.filled_price
            
            if leg.side.value == "buy":
                total_cost += value
            else:
                total_revenue += value
            
            # Calculate slippage
            expected_value = leg.amount * leg.expected_price
            actual_value = value
            slippage = abs(actual_value - expected_value)
            total_slippage += slippage
        
        realized_pnl = total_revenue - total_cost - total_fees
        
        # Determine outcome
        if not execution.success:
            outcome = ExecutionOutcome.FAILED
        elif any(r.status == OrderStatus.PARTIAL for r in execution.leg_results):
            outcome = ExecutionOutcome.PARTIAL_FILL
        else:
            outcome = ExecutionOutcome.SUCCESS
        
        return TradeResult(
            opportunity=opportunity,
            execution=execution,
            realized_pnl=realized_pnl,
            expected_pnl=opportunity.net_profit,
            slippage=total_slippage,
            outcome=outcome,
        )
    
    async def _notify_callbacks(self, result: TradeResult) -> None:
        """Notify all callbacks of execution result."""
        for callback in self._callbacks:
            try:
                await callback(result)
            except Exception as e:
                logger.error(f"Error in execution callback: {e}")
