"""Abstract broker interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional

from fund_platform.execution.trade_plan import TradePlan


@dataclass
class OrderResult:
    """Standardized result from any broker order submission."""
    broker: str
    symbol: str
    side: str
    quantity: float
    order_type: str
    status: str           # submitted | filled | rejected | failed
    broker_order_id: str = ""
    fill_price: Optional[float] = None
    fill_quantity: Optional[float] = None
    commission: float = 0.0
    error_message: str = ""
    submitted_at: str = ""
    filled_at: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return self.__dict__


class BaseBroker(ABC):
    """Abstract base class for all broker adapters."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Broker name identifier."""

    @abstractmethod
    def get_portfolio_value(self) -> float:
        """Return total portfolio NAV."""

    @abstractmethod
    def get_cash(self) -> float:
        """Return available cash."""

    @abstractmethod
    def get_positions(self) -> Dict[str, Dict[str, Any]]:
        """
        Return current positions as:
        {symbol: {"quantity": N, "avg_cost": $, "market_value": $, "current_price": $}}
        """

    @abstractmethod
    def submit_market_order(
        self,
        symbol: str,
        side: str,  # buy | sell
        quantity: float,
    ) -> OrderResult:
        """Submit a market order."""

    @abstractmethod
    def submit_limit_order(
        self,
        symbol: str,
        side: str,
        quantity: float,
        limit_price: float,
    ) -> OrderResult:
        """Submit a limit order."""

    def execute_plan(self, plan: TradePlan) -> Optional[OrderResult]:
        """Execute a trade plan. Uses market order by default."""
        if plan.target_shares <= 0:
            return None

        if plan.limit_price:
            return self.submit_limit_order(
                symbol=plan.symbol,
                side=plan.side,
                quantity=plan.target_shares,
                limit_price=plan.limit_price,
            )
        else:
            return self.submit_market_order(
                symbol=plan.symbol,
                side=plan.side,
                quantity=plan.target_shares,
            )
