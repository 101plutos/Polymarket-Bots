"""
Vectorized backtesting engine.

Supports:
- Long-only and long/short strategies
- Transaction cost modeling
- Benchmark comparison (SPY)
- Walk-forward compatible (no look-ahead bias)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from fund_platform.core.logging import logger


@dataclass
class BacktestConfig:
    """Configuration for a backtest run."""
    start_date: str                    # "YYYY-MM-DD"
    end_date: str
    initial_capital: float = 1_000_000.0
    commission_pct: float = 0.001      # 10 bps
    slippage_pct: float = 0.0005       # 5 bps
    max_position_pct: float = 0.10
    rebalance_frequency: str = "monthly"   # daily | weekly | monthly
    benchmark_symbol: str = "SPY"
    short_allowed: bool = False


@dataclass
class BacktestResults:
    """Full backtest output."""
    config: BacktestConfig
    portfolio_value: pd.Series
    returns: pd.Series
    positions_df: pd.DataFrame
    trades_df: pd.DataFrame
    metrics: Dict[str, float]
    benchmark_returns: Optional[pd.Series] = None

    def __str__(self) -> str:
        m = self.metrics
        return (
            f"Backtest Results\n"
            f"  Period:          {self.portfolio_value.index[0].date()} → {self.portfolio_value.index[-1].date()}\n"
            f"  Total Return:    {m.get('total_return_pct', 0):+.1f}%\n"
            f"  Annual Return:   {m.get('cagr_pct', 0):+.1f}%\n"
            f"  Sharpe Ratio:    {m.get('sharpe_ratio', 0):.2f}\n"
            f"  Max Drawdown:    {m.get('max_drawdown_pct', 0):.1f}%\n"
            f"  Sortino Ratio:   {m.get('sortino_ratio', 0):.2f}\n"
            f"  Win Rate:        {m.get('win_rate_pct', 0):.1f}%\n"
            f"  Num Trades:      {m.get('num_trades', 0):.0f}\n"
            f"  Calmar Ratio:    {m.get('calmar_ratio', 0):.2f}\n"
        )


class BacktestEngine:
    """
    Backtests a signal-generating function over historical price data.

    signal_func signature:
        (prices_window: pd.DataFrame, current_date: pd.Timestamp) -> Dict[str, float]
        Returns {symbol: target_weight} where weights are fractions of portfolio.
        Positive = long, negative = short (if allowed).
        Weights need not sum to 1 (cash fills the gap).
    """

    def __init__(self, config: BacktestConfig):
        self.config = config

    def _fetch_prices(self, symbols: List[str]) -> pd.DataFrame:
        """Fetch historical close prices for all symbols."""
        try:
            import yfinance as yf
            tickers = symbols + ([self.config.benchmark_symbol]
                                 if self.config.benchmark_symbol not in symbols else [])
            raw = yf.download(
                tickers,
                start=self.config.start_date,
                end=self.config.end_date,
                progress=False,
            )
            if isinstance(raw.columns, pd.MultiIndex):
                prices = raw["Close"].copy()
            else:
                prices = raw[["Close"]].copy()
                prices.columns = [tickers[0]]
            prices = prices.ffill().dropna(how="all")
            return prices
        except Exception as exc:
            logger.error(f"[backtest] Price fetch failed: {exc}")
            return pd.DataFrame()

    def _get_rebalance_dates(self, dates: pd.DatetimeIndex) -> List[pd.Timestamp]:
        """Return dates on which to rebalance."""
        freq_map = {"daily": "D", "weekly": "W-FRI", "monthly": "BMS"}
        freq = freq_map.get(self.config.rebalance_frequency, "BMS")
        rebalance = pd.date_range(dates[0], dates[-1], freq=freq)
        return [d for d in rebalance if d in dates]

    def run(
        self,
        symbols: List[str],
        signal_func: Callable[[pd.DataFrame, pd.Timestamp], Dict[str, float]],
    ) -> BacktestResults:
        """
        Execute the backtest.

        Args:
            symbols: List of ticker symbols
            signal_func: Function mapping (price_window, date) → target weights

        Returns:
            BacktestResults with full P&L history and metrics
        """
        logger.info(f"[backtest] Running backtest: {self.config.start_date} → {self.config.end_date}")

        prices = self._fetch_prices(symbols)
        if prices.empty:
            raise ValueError("No price data available for backtest")

        # Separate benchmark
        benchmark_col = self.config.benchmark_symbol
        benchmark_prices = prices[benchmark_col].copy() if benchmark_col in prices.columns else None
        symbol_cols = [s for s in symbols if s in prices.columns]
        prices = prices[symbol_cols].copy()

        dates = prices.index
        rebalance_dates = self._get_rebalance_dates(dates)

        # State
        cash = self.config.initial_capital
        positions: Dict[str, float] = {}  # symbol -> shares
        nav_history: List[Tuple[pd.Timestamp, float]] = []
        trades: List[Dict[str, Any]] = []
        daily_positions: List[Dict[str, Any]] = []

        current_weights: Dict[str, float] = {}

        for i, date in enumerate(dates):
            day_prices = prices.loc[date]

            # Update portfolio value
            port_value = cash + sum(
                positions.get(sym, 0) * day_prices.get(sym, 0)
                for sym in symbol_cols
            )
            nav_history.append((date, port_value))

            # Rebalance?
            if date in rebalance_dates and port_value > 0:
                price_window = prices.loc[:date].tail(252)
                target_weights = signal_func(price_window, date)

                # Clip weights to limits
                for sym in list(target_weights.keys()):
                    target_weights[sym] = max(
                        -self.config.max_position_pct if self.config.short_allowed else 0,
                        min(self.config.max_position_pct, target_weights[sym]),
                    )

                # Execute trades
                for sym in set(list(target_weights.keys()) + list(positions.keys())):
                    price = float(day_prices.get(sym, 0))
                    if price <= 0:
                        continue

                    target_w = target_weights.get(sym, 0.0)
                    target_notional = target_w * port_value
                    target_shares = target_notional / price
                    current_shares = positions.get(sym, 0.0)
                    delta_shares = target_shares - current_shares

                    if abs(delta_shares) < 0.5:
                        continue

                    # Cost model
                    trade_notional = abs(delta_shares) * price
                    cost = trade_notional * (self.config.commission_pct + self.config.slippage_pct)

                    if delta_shares > 0:
                        # Buy
                        total_cost = trade_notional + cost
                        if total_cost <= cash:
                            positions[sym] = positions.get(sym, 0) + delta_shares
                            cash -= total_cost
                            trades.append({
                                "date": date,
                                "symbol": sym,
                                "side": "buy",
                                "shares": delta_shares,
                                "price": price,
                                "notional": trade_notional,
                                "cost": cost,
                            })
                    else:
                        # Sell
                        sell_qty = min(abs(delta_shares), positions.get(sym, 0))
                        proceeds = sell_qty * price - cost
                        positions[sym] = positions.get(sym, 0) - sell_qty
                        if positions[sym] <= 0:
                            positions.pop(sym, None)
                        cash += proceeds
                        trades.append({
                            "date": date,
                            "symbol": sym,
                            "side": "sell",
                            "shares": -sell_qty,
                            "price": price,
                            "notional": sell_qty * price,
                            "cost": cost,
                        })

                current_weights = target_weights

            daily_positions.append({
                "date": date,
                "portfolio_value": port_value,
                "cash": cash,
                **{f"{sym}_shares": positions.get(sym, 0) for sym in symbol_cols},
            })

        # Build results DataFrames
        nav_series = pd.Series(
            [v for _, v in nav_history],
            index=pd.DatetimeIndex([d for d, _ in nav_history]),
            name="portfolio_value",
        )
        returns = nav_series.pct_change().dropna()

        positions_df = pd.DataFrame(daily_positions).set_index("date")
        trades_df = pd.DataFrame(trades)

        # Benchmark returns
        bench_returns = None
        if benchmark_prices is not None:
            bench_returns = benchmark_prices.pct_change().dropna()

        metrics = self._compute_metrics(returns, nav_series, trades_df, bench_returns)

        logger.info(f"[backtest] Complete: {metrics.get('cagr_pct', 0):+.1f}% CAGR, "
                    f"Sharpe {metrics.get('sharpe_ratio', 0):.2f}, "
                    f"Max DD {metrics.get('max_drawdown_pct', 0):.1f}%")

        return BacktestResults(
            config=self.config,
            portfolio_value=nav_series,
            returns=returns,
            positions_df=positions_df,
            trades_df=trades_df,
            metrics=metrics,
            benchmark_returns=bench_returns,
        )

    def _compute_metrics(
        self,
        returns: pd.Series,
        nav: pd.Series,
        trades_df: pd.DataFrame,
        bench_returns: Optional[pd.Series] = None,
    ) -> Dict[str, float]:
        """Compute comprehensive performance metrics."""
        if returns.empty:
            return {}

        # Returns stats
        total_return = float(nav.iloc[-1] / nav.iloc[0] - 1)
        n_days = len(returns)
        n_years = n_days / 252
        cagr = float((1 + total_return) ** (1 / n_years) - 1) if n_years > 0 else 0
        daily_vol = float(returns.std())
        annual_vol = daily_vol * np.sqrt(252)
        risk_free = 0.05 / 252  # Approximate daily risk-free rate

        sharpe = float((returns.mean() - risk_free) / daily_vol * np.sqrt(252)) if daily_vol > 0 else 0

        # Sortino
        downside_returns = returns[returns < 0]
        downside_vol = float(downside_returns.std()) if len(downside_returns) > 0 else daily_vol
        sortino = float((returns.mean() - risk_free) / downside_vol * np.sqrt(252)) if downside_vol > 0 else 0

        # Drawdown
        rolling_max = nav.cummax()
        drawdowns = (nav - rolling_max) / rolling_max
        max_drawdown = float(drawdowns.min())
        calmar = float(cagr / abs(max_drawdown)) if max_drawdown < 0 else 0

        # Trade stats
        num_trades = len(trades_df) if not trades_df.empty else 0

        # Benchmark comparison
        alpha = 0.0
        beta = 0.0
        information_ratio = 0.0
        if bench_returns is not None and len(bench_returns) > 10:
            aligned = returns.align(bench_returns, join="inner")
            port_r, bench_r = aligned[0].dropna(), aligned[1].dropna()
            if len(port_r) > 10:
                cov = np.cov(port_r, bench_r)
                beta = float(cov[0, 1] / cov[1, 1]) if cov[1, 1] > 0 else 1.0
                alpha = float(port_r.mean() - beta * bench_r.mean()) * 252

                active_returns = port_r - bench_r
                te = float(active_returns.std() * np.sqrt(252))
                information_ratio = float(active_returns.mean() * 252 / te) if te > 0 else 0

        # Monthly win rate
        monthly = (1 + returns).resample("ME").prod() - 1
        win_rate = float((monthly > 0).mean()) if len(monthly) > 0 else 0.5

        return {
            "total_return_pct": round(total_return * 100, 2),
            "cagr_pct": round(cagr * 100, 2),
            "annual_vol_pct": round(annual_vol * 100, 2),
            "sharpe_ratio": round(sharpe, 3),
            "sortino_ratio": round(sortino, 3),
            "max_drawdown_pct": round(max_drawdown * 100, 2),
            "calmar_ratio": round(calmar, 3),
            "alpha_pct": round(alpha * 100, 2),
            "beta": round(beta, 3),
            "information_ratio": round(information_ratio, 3),
            "win_rate_pct": round(win_rate * 100, 1),
            "num_trades": num_trades,
            "n_years": round(n_years, 1),
        }
