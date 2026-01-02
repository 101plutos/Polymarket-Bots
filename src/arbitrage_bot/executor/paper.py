"""Paper trading executor for simulation."""

from decimal import Decimal
from typing import Dict, Optional
import asyncio
import logging
import random
import time

from arbitrage_bot.core.types import (
    ArbitrageOpportunity,
    TradeLeg,
    ExecutionResult,
    LegResult,
    TradeResult,
    Balance,
)
from arbitrage_bot.core.enums import OrderStatus, ExecutionOutcome, OrderSide
from arbitrage_bot.core.exceptions import InsufficientBalanceError


logger = logging.getLogger(__name__)


class PaperExecutor:
    """
    Paper trading executor that simulates trades without real execution.
    
    Features:
    - Simulated order execution with realistic latency
    - Balance tracking
    - Slippage simulation
    - Fee calculation
    """
    
    def __init__(
        self,
        initial_balances: Optional[Dict[str, Dict[str, Decimal]]] = None,
        slippage_mean: float = 0.0005,
        slippage_std: float = 0.001,
        latency_ms: int = 50,
        fee_rate: Decimal = Decimal("0.001"),
    ):
        """
        Initialize paper executor.
        
        Args:
            initial_balances: Dict of exchange -> {asset: balance}
            slippage_mean: Mean slippage percentage
            slippage_std: Standard deviation of slippage
            latency_ms: Simulated execution latency
            fee_rate: Trading fee rate
        """
        self.slippage_mean = slippage_mean
        self.slippage_std = slippage_std
        self.latency_ms = latency_ms
        self.fee_rate = fee_rate
        
        # Initialize balances
        self._balances: Dict[str, Dict[str, Decimal]] = initial_balances or {}
        
        # Track execution history
        self._trade_history: list = []
        self._total_pnl = Decimal("0")
        self._total_fees = Decimal("0")
        self._trade_count = 0
        self._win_count = 0
    
    def set_balance(
        self,
        exchange: str,
        asset: str,
        amount: Decimal
    ) -> None:
        """Set balance for an exchange/asset."""
        if exchange not in self._balances:
            self._balances[exchange] = {}
        self._balances[exchange][asset] = amount
    
    def get_balance(self, exchange: str, asset: str) -> Decimal:
        """Get balance for an exchange/asset."""
        return self._balances.get(exchange, {}).get(asset, Decimal("0"))
    
    async def execute(
        self,
        opportunity: ArbitrageOpportunity,
    ) -> TradeResult:
        """
        Simulate execution of an opportunity.
        
        Args:
            opportunity: Opportunity to execute
            
        Returns:
            Simulated TradeResult
        """
        start_time = int(time.time() * 1000)
        leg_results = []
        
        try:
            # Validate balances
            self._validate_balances(opportunity)
            
            # Execute each leg
            for leg in opportunity.legs:
                result = await self._execute_leg(leg)
                leg_results.append(result)
                
                # Update balances
                self._update_balance(leg, result)
            
            completed_time = int(time.time() * 1000)
            
            execution = ExecutionResult(
                opportunity_id=opportunity.id,
                leg_results=leg_results,
                started_at=start_time,
                completed_at=completed_time,
                success=True,
            )
            
            # Calculate P&L
            result = self._calculate_result(opportunity, execution)
            
            # Update stats
            self._update_stats(result)
            
            return result
            
        except InsufficientBalanceError as e:
            logger.warning(f"Insufficient balance: {e}")
            
            execution = ExecutionResult(
                opportunity_id=opportunity.id,
                leg_results=leg_results,
                started_at=start_time,
                completed_at=int(time.time() * 1000),
                success=False,
                error=str(e),
            )
            
            return TradeResult(
                opportunity=opportunity,
                execution=execution,
                realized_pnl=Decimal("0"),
                expected_pnl=opportunity.net_profit,
                slippage=Decimal("0"),
                outcome=ExecutionOutcome.FAILED,
            )
    
    def _validate_balances(self, opportunity: ArbitrageOpportunity) -> None:
        """Validate we have sufficient balances for all legs."""
        for leg in opportunity.legs:
            base, quote = leg.symbol.split("/")
            
            if leg.side == OrderSide.BUY:
                # Need quote currency to buy
                required = leg.amount * leg.expected_price
                available = self.get_balance(leg.exchange, quote)
                
                if available < required:
                    raise InsufficientBalanceError(
                        f"Need {required} {quote} but have {available}",
                        exchange=leg.exchange,
                        asset=quote,
                        required=str(required),
                        available=str(available),
                    )
            else:
                # Need base currency to sell
                required = leg.amount
                available = self.get_balance(leg.exchange, base)
                
                if available < required:
                    raise InsufficientBalanceError(
                        f"Need {required} {base} but have {available}",
                        exchange=leg.exchange,
                        asset=base,
                        required=str(required),
                        available=str(available),
                    )
    
    async def _execute_leg(self, leg: TradeLeg) -> LegResult:
        """Simulate execution of a single leg."""
        start_time = int(time.time() * 1000)
        
        # Simulate latency
        await asyncio.sleep(self.latency_ms / 1000)
        
        # Calculate slippage
        slippage_pct = random.gauss(self.slippage_mean, self.slippage_std)
        
        # Slippage direction depends on side
        if leg.side == OrderSide.BUY:
            # Buying - price might be higher
            slippage_pct = abs(slippage_pct)
        else:
            # Selling - price might be lower
            slippage_pct = -abs(slippage_pct)
        
        filled_price = leg.expected_price * (Decimal("1") + Decimal(str(slippage_pct)))
        
        # Calculate fee
        notional = leg.amount * filled_price
        fee = notional * self.fee_rate
        
        completed_time = int(time.time() * 1000)
        
        return LegResult(
            exchange=leg.exchange,
            symbol=leg.symbol,
            side=leg.side,
            order_id=f"paper_{start_time}_{leg.exchange}",
            status=OrderStatus.FILLED,
            requested_amount=leg.amount,
            filled_amount=leg.amount,
            filled_price=filled_price,
            fee=fee,
            fee_currency="USDT",  # Simplified
            started_at=start_time,
            completed_at=completed_time,
        )
    
    def _update_balance(self, leg: TradeLeg, result: LegResult) -> None:
        """Update balances after leg execution."""
        base, quote = leg.symbol.split("/")
        exchange = leg.exchange
        
        if exchange not in self._balances:
            self._balances[exchange] = {}
        
        notional = result.filled_amount * result.filled_price
        
        if leg.side == OrderSide.BUY:
            # Spent quote, received base
            current_quote = self._balances[exchange].get(quote, Decimal("0"))
            current_base = self._balances[exchange].get(base, Decimal("0"))
            
            self._balances[exchange][quote] = current_quote - notional - result.fee
            self._balances[exchange][base] = current_base + result.filled_amount
        else:
            # Spent base, received quote
            current_quote = self._balances[exchange].get(quote, Decimal("0"))
            current_base = self._balances[exchange].get(base, Decimal("0"))
            
            self._balances[exchange][base] = current_base - result.filled_amount
            self._balances[exchange][quote] = current_quote + notional - result.fee
    
    def _calculate_result(
        self,
        opportunity: ArbitrageOpportunity,
        execution: ExecutionResult,
    ) -> TradeResult:
        """Calculate trade result."""
        total_cost = Decimal("0")
        total_revenue = Decimal("0")
        total_slippage = Decimal("0")
        
        for leg, leg_result in zip(opportunity.legs, execution.leg_results):
            value = leg_result.filled_amount * leg_result.filled_price
            
            if leg.side == OrderSide.BUY:
                total_cost += value
            else:
                total_revenue += value
            
            # Calculate slippage
            expected_value = leg.amount * leg.expected_price
            slippage = abs(value - expected_value)
            total_slippage += slippage
        
        realized_pnl = total_revenue - total_cost - execution.total_fees
        
        return TradeResult(
            opportunity=opportunity,
            execution=execution,
            realized_pnl=realized_pnl,
            expected_pnl=opportunity.net_profit,
            slippage=total_slippage,
            outcome=ExecutionOutcome.SUCCESS,
        )
    
    def _update_stats(self, result: TradeResult) -> None:
        """Update statistics."""
        self._trade_history.append(result)
        self._total_pnl += result.realized_pnl
        self._total_fees += result.execution.total_fees
        self._trade_count += 1
        
        if result.realized_pnl > 0:
            self._win_count += 1
    
    @property
    def stats(self) -> Dict:
        """Get execution statistics."""
        return {
            "total_trades": self._trade_count,
            "winning_trades": self._win_count,
            "win_rate": self._win_count / self._trade_count if self._trade_count > 0 else 0,
            "total_pnl": str(self._total_pnl),
            "total_fees": str(self._total_fees),
            "balances": {
                ex: {asset: str(bal) for asset, bal in balances.items()}
                for ex, balances in self._balances.items()
            },
        }
