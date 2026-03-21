"""Trade plan data structure and builder."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional


@dataclass
class TradePlan:
    """An auditable, position-sized trade plan ready for risk-checking and execution."""

    symbol: str
    side: str              # buy | sell
    target_shares: float
    target_notional: float
    target_weight: float
    current_price: float
    conviction: float      # 0–1
    rationale: str
    limit_price: Optional[float] = None
    stop_loss_price: Optional[float] = None
    take_profit_price: Optional[float] = None
    risk_status: str = "pending"   # pending | pass | warn | fail
    risk_notes: List[str] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return {
            "symbol": self.symbol,
            "side": self.side,
            "target_shares": self.target_shares,
            "target_notional": self.target_notional,
            "target_weight": self.target_weight,
            "current_price": self.current_price,
            "conviction": self.conviction,
            "limit_price": self.limit_price,
            "stop_loss_price": self.stop_loss_price,
            "take_profit_price": self.take_profit_price,
            "risk_status": self.risk_status,
            "risk_notes": self.risk_notes,
            "created_at": self.created_at,
        }


def build_trade_plan(
    symbol: str,
    side: str,
    target_weight: float,
    current_price: float,
    portfolio_value: float,
    rationale: str,
    conviction: float = 0.6,
    stop_loss_offset_pct: float = 0.05,
    take_profit_offset_pct: float = 0.15,
) -> TradePlan:
    """
    Build a TradePlan from high-level parameters.

    Args:
        symbol: Ticker
        side: 'buy' or 'sell'
        target_weight: Fraction of portfolio (0.0–1.0)
        current_price: Current market price
        portfolio_value: Total portfolio NAV
        rationale: Human-readable rationale
        conviction: Agent conviction score 0–1
        stop_loss_offset_pct: Distance below entry for stop (buys)
        take_profit_offset_pct: Distance above entry for take-profit (buys)
    """
    notional = portfolio_value * target_weight
    shares = math.floor(notional / current_price) if current_price > 0 else 0
    actual_notional = shares * current_price
    actual_weight = actual_notional / portfolio_value if portfolio_value > 0 else 0

    # Price levels
    if side == "buy":
        stop_loss = round(current_price * (1 - stop_loss_offset_pct), 2)
        take_profit = round(current_price * (1 + take_profit_offset_pct), 2)
    else:
        stop_loss = round(current_price * (1 + stop_loss_offset_pct), 2)
        take_profit = round(current_price * (1 - take_profit_offset_pct), 2)

    return TradePlan(
        symbol=symbol,
        side=side,
        target_shares=shares,
        target_notional=actual_notional,
        target_weight=actual_weight,
        current_price=current_price,
        conviction=conviction,
        rationale=rationale,
        limit_price=None,  # Market order by default
        stop_loss_price=stop_loss,
        take_profit_price=take_profit,
    )
