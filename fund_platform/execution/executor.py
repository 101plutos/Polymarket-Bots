"""Trade executor – routes plans to the configured broker and reconciles portfolio."""

from __future__ import annotations

from typing import Any, Dict, Optional

from fund_platform.core.config import settings
from fund_platform.core.logging import logger
from fund_platform.execution.brokers.base import BaseBroker, OrderResult
from fund_platform.execution.trade_plan import TradePlan


def _create_broker() -> BaseBroker:
    """Factory: return the configured broker based on settings."""
    broker_name = settings.broker.lower()
    if broker_name == "paper":
        from fund_platform.execution.brokers.paper import PaperBroker
        return PaperBroker()
    elif broker_name == "robinhood":
        from fund_platform.execution.brokers.robinhood import RobinhoodBroker
        return RobinhoodBroker()
    elif broker_name == "ibkr":
        from fund_platform.execution.brokers.ibkr import IBKRBroker
        return IBKRBroker()
    else:
        logger.warning(f"Unknown broker '{broker_name}', falling back to paper")
        from fund_platform.execution.brokers.paper import PaperBroker
        return PaperBroker()


class TradeExecutor:
    """Wraps the broker and provides portfolio state queries."""

    def __init__(self):
        self._broker = _create_broker()
        logger.info(f"[executor] Using broker: {self._broker.name}")

    @property
    def broker(self) -> BaseBroker:
        return self._broker

    def execute(self, plan: TradePlan) -> Optional[OrderResult]:
        """Execute a risk-approved trade plan."""
        if plan.risk_status == "fail":
            logger.warning(f"[executor] Skipping {plan.symbol} – failed risk check")
            return None

        if plan.target_shares <= 0:
            logger.warning(f"[executor] Skipping {plan.symbol} – zero shares")
            return None

        logger.info(
            f"[executor] Executing: {plan.side.upper()} {plan.target_shares:.0f} {plan.symbol} "
            f"@ ~${plan.current_price:.2f} = ${plan.target_notional:,.0f}"
        )

        return self._broker.execute_plan(plan)

    def get_portfolio_summary(self) -> Dict[str, Any]:
        """Return a portfolio-level summary dict."""
        try:
            positions = self._broker.get_positions()
            cash = self._broker.get_cash()
            total_value = self._broker.get_portfolio_value()
            invested = total_value - cash

            # Compute daily P&L (approximate via position changes)
            daily_pnl = sum(
                p.get("unrealized_pnl", 0) for p in positions.values()
            )

            return {
                "total_value": total_value,
                "cash": cash,
                "cash_pct": cash / total_value if total_value > 0 else 1.0,
                "invested": invested,
                "invested_pct": invested / total_value if total_value > 0 else 0.0,
                "num_positions": len(positions),
                "daily_pnl": daily_pnl,
                "daily_return_pct": daily_pnl / total_value * 100 if total_value > 0 else 0.0,
            }
        except Exception as exc:
            logger.error(f"[executor] Failed to get portfolio summary: {exc}")
            return {
                "total_value": settings.paper_initial_capital,
                "cash": settings.paper_initial_capital,
                "cash_pct": 1.0,
                "invested": 0.0,
                "invested_pct": 0.0,
                "num_positions": 0,
                "daily_pnl": 0.0,
                "daily_return_pct": 0.0,
            }

    def get_positions(self) -> Dict[str, Any]:
        """Return current broker positions."""
        try:
            return self._broker.get_positions()
        except Exception as exc:
            logger.error(f"[executor] Failed to get positions: {exc}")
            return {}
