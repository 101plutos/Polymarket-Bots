"""Pre-built signal functions for backtesting."""

from __future__ import annotations

from typing import Dict

import numpy as np
import pandas as pd


def momentum_strategy(
    prices: pd.DataFrame,
    date: pd.Timestamp,
    lookback: int = 252,
    n_top: int = 5,
    exclude_last_month: bool = True,
) -> Dict[str, float]:
    """
    12-1 month momentum: buy top N performers, equal weight.
    """
    if len(prices) < lookback:
        return {}

    window = prices.tail(lookback)

    if exclude_last_month and len(window) > 21:
        returns = window.iloc[-lookback:-21].iloc[-1] / window.iloc[-lookback] - 1
    else:
        returns = window.iloc[-1] / window.iloc[0] - 1

    returns = returns.dropna().sort_values(ascending=False)
    top = returns.head(n_top).index.tolist()
    weight = 1.0 / n_top if n_top > 0 else 0.0
    return {sym: weight for sym in top}


def mean_reversion_strategy(
    prices: pd.DataFrame,
    date: pd.Timestamp,
    lookback: int = 20,
    z_threshold: float = 1.5,
) -> Dict[str, float]:
    """
    Buy oversold names (Z-score < -z_threshold) in proportion to deviation.
    """
    if len(prices) < lookback:
        return {}

    window = prices.tail(lookback)
    mean = window.mean()
    std = window.std()
    current = window.iloc[-1]

    z_scores = (current - mean) / std.replace(0, np.nan)
    oversold = z_scores[z_scores < -z_threshold].dropna()

    if oversold.empty:
        return {}

    # Weight proportional to z-score magnitude
    weights = (-oversold).abs()
    weights = weights / weights.sum() * 0.8  # Use 80% of portfolio
    return weights.to_dict()


def equal_weight_strategy(
    prices: pd.DataFrame,
    date: pd.Timestamp,
) -> Dict[str, float]:
    """Simple equal-weight across all symbols."""
    n = len(prices.columns)
    if n == 0:
        return {}
    weight = 1.0 / n
    return {sym: weight for sym in prices.columns}


def trend_following_strategy(
    prices: pd.DataFrame,
    date: pd.Timestamp,
    fast_ma: int = 50,
    slow_ma: int = 200,
    n_top: int = 5,
) -> Dict[str, float]:
    """
    Buy names where fast MA > slow MA (uptrend), equal weight top N.
    """
    if len(prices) < slow_ma:
        return {}

    trending = []
    for sym in prices.columns:
        series = prices[sym].dropna()
        if len(series) < slow_ma:
            continue
        if series.rolling(fast_ma).mean().iloc[-1] > series.rolling(slow_ma).mean().iloc[-1]:
            trending.append(sym)

    trending = trending[:n_top]
    if not trending:
        return {}

    weight = 1.0 / len(trending)
    return {sym: weight for sym in trending}
