"""Portfolio-level risk metrics: VaR, correlation, concentration, drawdown."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from fund_platform.core.config import settings
from fund_platform.core.logging import logger


@dataclass
class PortfolioRiskMetrics:
    total_value: float
    var_1d_pct: float          # 1-day 95% VaR as % of portfolio
    var_1d_usd: float
    max_single_position_pct: float
    top_sector_pct: float
    gross_leverage: float
    net_exposure_pct: float
    correlation_concentration: float  # avg pairwise correlation
    daily_vol_annualized: float
    sharpe_estimate: float
    num_positions: int
    notes: List[str]


class PortfolioRiskAnalyzer:
    """Compute portfolio-level risk metrics for the current holdings."""

    def compute_var(
        self,
        weights: np.ndarray,
        returns_matrix: pd.DataFrame,
        confidence: float = 0.95,
        method: str = "historical",
    ) -> float:
        """
        Compute 1-day portfolio VaR.

        Args:
            weights: array of portfolio weights (sum to 1 for long-only)
            returns_matrix: DataFrame of daily returns per symbol
            confidence: VaR confidence level (0.95 = 95%)
            method: 'historical' or 'parametric'

        Returns:
            VaR as positive percentage (e.g., 0.02 = 2% loss at confidence level)
        """
        if returns_matrix.empty or len(weights) == 0:
            return 0.0

        try:
            portfolio_returns = returns_matrix.dot(weights)

            if method == "historical":
                var = -np.percentile(portfolio_returns.dropna(), (1 - confidence) * 100)
            else:
                mu = portfolio_returns.mean()
                sigma = portfolio_returns.std()
                from scipy import stats
                var = -(mu - stats.norm.ppf(1 - confidence) * sigma)

            return float(max(0.0, var))
        except Exception as exc:
            logger.warning(f"[risk] VaR computation failed: {exc}")
            return 0.0

    def compute_correlation_concentration(self, returns_matrix: pd.DataFrame) -> float:
        """
        Average pairwise correlation as a portfolio concentration metric.
        Higher = more correlated = less diversified.
        """
        if returns_matrix.shape[1] < 2:
            return 1.0
        try:
            corr = returns_matrix.corr()
            # Upper triangle without diagonal
            mask = np.triu(np.ones(corr.shape, dtype=bool), k=1)
            values = corr.values[mask]
            return float(np.mean(values)) if len(values) > 0 else 0.0
        except Exception:
            return 0.5

    def compute_metrics(
        self,
        positions: Dict[str, Dict],
        returns_matrix: Optional[pd.DataFrame] = None,
        portfolio_value: float = 0.0,
    ) -> PortfolioRiskMetrics:
        """
        Full portfolio risk computation.

        Args:
            positions: {symbol: {"quantity": N, "market_value": $, "sector": "..."}}
            returns_matrix: historical returns DataFrame
            portfolio_value: total portfolio value
        """
        notes = []

        if not positions:
            return PortfolioRiskMetrics(
                total_value=portfolio_value,
                var_1d_pct=0.0,
                var_1d_usd=0.0,
                max_single_position_pct=0.0,
                top_sector_pct=0.0,
                gross_leverage=0.0,
                net_exposure_pct=0.0,
                correlation_concentration=0.0,
                daily_vol_annualized=0.0,
                sharpe_estimate=0.0,
                num_positions=0,
                notes=["No positions"],
            )

        # Position weights
        total_market_value = sum(p.get("market_value", 0) for p in positions.values())
        if portfolio_value == 0:
            portfolio_value = total_market_value

        weights_dict = {
            sym: p.get("market_value", 0) / portfolio_value
            for sym, p in positions.items()
            if portfolio_value > 0
        }

        # Concentration
        max_pos_pct = max(weights_dict.values(), default=0.0)
        if max_pos_pct > settings.max_position_pct:
            notes.append(f"WARN: Largest position {max_pos_pct:.1%} exceeds limit {settings.max_position_pct:.1%}")

        # Sector concentration
        sector_weights: Dict[str, float] = {}
        for sym, pos in positions.items():
            sector = pos.get("sector", "Unknown")
            sector_weights[sector] = sector_weights.get(sector, 0.0) + weights_dict.get(sym, 0.0)
        top_sector_pct = max(sector_weights.values(), default=0.0)
        if top_sector_pct > settings.max_sector_pct:
            top_sector = max(sector_weights, key=sector_weights.get)
            notes.append(f"WARN: {top_sector} sector at {top_sector_pct:.1%} exceeds {settings.max_sector_pct:.1%} limit")

        # Leverage
        gross = sum(abs(p.get("market_value", 0)) for p in positions.values()) / portfolio_value
        net = sum(p.get("market_value", 0) for p in positions.values()) / portfolio_value

        # VaR
        var_pct = 0.0
        daily_vol = 0.0
        corr_conc = 0.0
        sharpe = 0.0

        if returns_matrix is not None and not returns_matrix.empty:
            common_syms = [s for s in positions.keys() if s in returns_matrix.columns]
            if common_syms:
                sub_returns = returns_matrix[common_syms].dropna()
                w = np.array([weights_dict.get(s, 0) for s in common_syms])
                w_sum = w.sum()
                if w_sum > 0:
                    w = w / w_sum
                var_pct = self.compute_var(w, sub_returns)
                corr_conc = self.compute_correlation_concentration(sub_returns)
                port_returns = sub_returns.dot(w)
                daily_vol = float(port_returns.std())
                daily_vol_ann = daily_vol * np.sqrt(252)
                avg_daily_ret = float(port_returns.mean())
                sharpe = (avg_daily_ret / daily_vol * np.sqrt(252)) if daily_vol > 0 else 0.0

        if var_pct > settings.max_daily_var_pct:
            notes.append(f"WARN: VaR {var_pct:.2%} exceeds limit {settings.max_daily_var_pct:.2%}")

        return PortfolioRiskMetrics(
            total_value=portfolio_value,
            var_1d_pct=var_pct,
            var_1d_usd=var_pct * portfolio_value,
            max_single_position_pct=max_pos_pct,
            top_sector_pct=top_sector_pct,
            gross_leverage=gross,
            net_exposure_pct=net,
            correlation_concentration=corr_conc,
            daily_vol_annualized=daily_vol * np.sqrt(252) if daily_vol else 0.0,
            sharpe_estimate=sharpe,
            num_positions=len(positions),
            notes=notes,
        )


portfolio_risk_analyzer = PortfolioRiskAnalyzer()
