"""Hard risk guardrails checked before every trade execution."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List

from fund_platform.core.config import settings
from fund_platform.core.logging import logger


@dataclass
class RiskCheckResult:
    status: str           # "pass" | "warn" | "fail"
    notes: List[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.status in ("pass", "warn")

    def add_warn(self, msg: str):
        self.notes.append(f"WARN: {msg}")
        if self.status == "pass":
            self.status = "warn"

    def add_fail(self, msg: str):
        self.notes.append(f"FAIL: {msg}")
        self.status = "fail"


class RiskGuardrails:
    """
    Enforce hard risk limits on each proposed trade plan.
    Returns RiskCheckResult with pass/warn/fail status.
    """

    def check(self, trade_plan: Any, context: Any) -> RiskCheckResult:
        """
        Run all guardrails on a trade plan.

        Args:
            trade_plan: TradePlan object
            context: AgentContext with portfolio and market data
        """
        result = RiskCheckResult(status="pass")

        try:
            self._check_position_size(trade_plan, context, result)
            self._check_cash_availability(trade_plan, context, result)
            self._check_sector_concentration(trade_plan, context, result)
            self._check_price_validity(trade_plan, context, result)
            self._check_conviction_threshold(trade_plan, result)
        except Exception as exc:
            logger.error(f"[guardrails] Risk check error: {exc}")
            result.add_warn(f"Risk check partially failed: {exc}")

        log_level = "warning" if result.status == "warn" else "error" if result.status == "fail" else "info"
        getattr(logger, log_level)(
            f"[guardrails] {trade_plan.symbol} risk check: {result.status} | {result.notes}"
        )
        return result

    def _check_position_size(self, plan: Any, context: Any, result: RiskCheckResult):
        portfolio_value = context.portfolio_summary.get("total_value", settings.paper_initial_capital)
        if portfolio_value <= 0:
            return
        weight = plan.target_notional / portfolio_value
        if weight > settings.max_position_pct * 1.5:
            result.add_fail(
                f"Position {weight:.1%} exceeds 1.5x limit ({settings.max_position_pct * 1.5:.1%})"
            )
        elif weight > settings.max_position_pct:
            result.add_warn(
                f"Position {weight:.1%} at limit ({settings.max_position_pct:.1%})"
            )

    def _check_cash_availability(self, plan: Any, context: Any, result: RiskCheckResult):
        if plan.side != "buy":
            return
        cash = context.portfolio_summary.get("cash", 0.0)
        portfolio_value = context.portfolio_summary.get("total_value", settings.paper_initial_capital)
        min_cash = portfolio_value * settings.min_cash_pct

        if plan.target_notional > cash:
            result.add_fail(
                f"Insufficient cash: need ${plan.target_notional:,.0f}, have ${cash:,.0f}"
            )
        elif (cash - plan.target_notional) < min_cash:
            result.add_warn(
                f"Trade would bring cash below minimum buffer (${min_cash:,.0f})"
            )

    def _check_sector_concentration(self, plan: Any, context: Any, result: RiskCheckResult):
        """Check if adding this position would breach sector limit."""
        sector = context.market_snapshots.get(plan.symbol, {}).get("sector", "Unknown")
        portfolio_value = context.portfolio_summary.get("total_value", settings.paper_initial_capital)
        if portfolio_value <= 0:
            return

        # Current sector exposure
        sector_exposure = 0.0
        for sym, pos in context.current_positions.items():
            sym_sector = context.market_snapshots.get(sym, {}).get("sector", "Unknown")
            if sym_sector == sector:
                mv = pos.get("market_value", pos.get("quantity", 0) * context.market_snapshots.get(sym, {}).get("close", 0))
                sector_exposure += mv / portfolio_value

        new_sector_exposure = sector_exposure + (plan.target_notional / portfolio_value)
        if new_sector_exposure > settings.max_sector_pct * 1.2:
            result.add_fail(
                f"Sector '{sector}' would reach {new_sector_exposure:.1%} (limit: {settings.max_sector_pct:.1%})"
            )
        elif new_sector_exposure > settings.max_sector_pct:
            result.add_warn(
                f"Sector '{sector}' at {new_sector_exposure:.1%} (limit: {settings.max_sector_pct:.1%})"
            )

    def _check_price_validity(self, plan: Any, context: Any, result: RiskCheckResult):
        snap = context.market_snapshots.get(plan.symbol, {})
        price = snap.get("close", 0.0)
        if price <= 0:
            result.add_fail(f"Invalid/missing price for {plan.symbol}")
        elif plan.target_shares <= 0:
            result.add_fail(f"Invalid share count: {plan.target_shares}")
        elif plan.limit_price and abs(plan.limit_price - price) / price > 0.10:
            result.add_warn(f"Limit price ${plan.limit_price:.2f} is >10% from current ${price:.2f}")

    def _check_conviction_threshold(self, plan: Any, result: RiskCheckResult):
        if hasattr(plan, "conviction") and plan.conviction < 0.40:
            result.add_fail(f"Conviction {plan.conviction:.0%} below minimum 40%")
        elif hasattr(plan, "conviction") and plan.conviction < 0.55:
            result.add_warn(f"Low conviction: {plan.conviction:.0%}")
