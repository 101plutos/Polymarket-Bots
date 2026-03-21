"""Position sizing: Kelly criterion, volatility targeting, and liquidity checks."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from fund_platform.core.config import settings
from fund_platform.core.logging import logger


@dataclass
class SizingResult:
    symbol: str
    target_shares: float
    target_notional: float
    target_weight: float
    method: str
    notes: str


class PositionSizer:
    """
    Computes position sizes using multiple methods:
    1. Fractional Kelly (primary)
    2. Volatility targeting (secondary)
    3. Hard cap enforcement
    """

    def __init__(self, kelly_fraction: float = 0.25):
        """
        Args:
            kelly_fraction: Fraction of full Kelly to use (0.25 = quarter-Kelly).
                            Quarter-Kelly is standard for risk management.
        """
        self.kelly_fraction = kelly_fraction

    def kelly_size(
        self,
        portfolio_value: float,
        conviction: float,
        win_rate: float = 0.55,
        avg_win_pct: float = 0.10,
        avg_loss_pct: float = 0.05,
    ) -> float:
        """
        Compute fractional Kelly position size.

        Kelly formula: f* = (bp - q) / b
        where b = odds (avg_win / avg_loss), p = win_rate, q = 1 - p

        Scales by conviction and applies the kelly_fraction safety factor.
        """
        b = avg_win_pct / avg_loss_pct if avg_loss_pct > 0 else 2.0
        p = win_rate
        q = 1.0 - p

        full_kelly = (b * p - q) / b
        full_kelly = max(0.0, min(full_kelly, 1.0))

        # Scale by conviction and apply fractional Kelly
        sized_kelly = full_kelly * conviction * self.kelly_fraction

        # Apply hard cap
        final_weight = min(sized_kelly, settings.max_position_pct)

        return portfolio_value * final_weight

    def vol_target_size(
        self,
        portfolio_value: float,
        returns: pd.Series,
        target_vol_pct: float = 0.01,
    ) -> float:
        """
        Size based on volatility targeting.
        Allocates so that the position contributes target_vol_pct daily vol to the portfolio.
        """
        if returns is None or len(returns) < 20:
            return portfolio_value * 0.05  # default 5%

        daily_vol = float(returns.std())
        if daily_vol <= 0:
            return portfolio_value * 0.05

        # Target daily P&L contribution = target_vol_pct * portfolio_value
        target_pnl = target_vol_pct * portfolio_value
        notional = target_pnl / daily_vol

        # Apply hard cap
        return min(notional, portfolio_value * settings.max_position_pct)

    def compute_size(
        self,
        symbol: str,
        side: str,
        current_price: float,
        portfolio_value: float,
        conviction: float,
        target_weight: Optional[float] = None,
        returns: Optional[pd.Series] = None,
    ) -> SizingResult:
        """
        Compute final position size using the best available method.

        Priority:
        1. Explicit target_weight (from orchestrator synthesis)
        2. Vol-targeting (if returns available)
        3. Kelly
        """
        if current_price <= 0:
            return SizingResult(
                symbol=symbol,
                target_shares=0,
                target_notional=0,
                target_weight=0,
                method="none",
                notes="Invalid price",
            )

        if target_weight is not None:
            # Respect the orchestrator's explicit sizing
            weight = min(target_weight, settings.max_position_pct)
            notional = portfolio_value * weight
            method = "explicit_weight"
            notes = f"Orchestrator-specified weight={weight:.1%}"

        elif returns is not None and len(returns) >= 20:
            notional = self.vol_target_size(portfolio_value, returns)
            weight = notional / portfolio_value
            method = "vol_targeting"
            notes = f"Daily vol={float(returns.std()):.3%}"

        else:
            notional = self.kelly_size(portfolio_value, conviction)
            weight = notional / portfolio_value
            method = "fractional_kelly"
            notes = f"Kelly fraction={self.kelly_fraction}, conviction={conviction:.0%}"

        shares = math.floor(notional / current_price)
        actual_notional = shares * current_price
        actual_weight = actual_notional / portfolio_value if portfolio_value > 0 else 0

        logger.debug(
            f"[sizer] {symbol}: {shares:.0f} shares @ ${current_price:.2f} = "
            f"${actual_notional:,.0f} ({actual_weight:.1%}) via {method}"
        )

        return SizingResult(
            symbol=symbol,
            target_shares=shares,
            target_notional=actual_notional,
            target_weight=actual_weight,
            method=method,
            notes=notes,
        )


position_sizer = PositionSizer(kelly_fraction=0.25)
