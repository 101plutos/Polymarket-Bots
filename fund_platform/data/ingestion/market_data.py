"""Market data ingestion – yfinance primary, Alpha Vantage fallback."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import pandas as pd

from fund_platform.core.config import settings
from fund_platform.core.logging import logger


class MarketDataSnapshot:
    """Normalized single-symbol market snapshot."""

    def __init__(
        self,
        symbol: str,
        close: float,
        open_: float = 0.0,
        high: float = 0.0,
        low: float = 0.0,
        volume: float = 0.0,
        vwap: float = 0.0,
        market_cap: float = 0.0,
        pe_ratio: float = 0.0,
        beta: float = 1.0,
        sector: str = "",
        industry: str = "",
        timestamp: Optional[datetime] = None,
        extra: Optional[Dict[str, Any]] = None,
    ):
        self.symbol = symbol
        self.close = close
        self.open = open_
        self.high = high
        self.low = low
        self.volume = volume
        self.vwap = vwap
        self.market_cap = market_cap
        self.pe_ratio = pe_ratio
        self.beta = beta
        self.sector = sector
        self.industry = industry
        self.timestamp = timestamp or datetime.utcnow()
        self.extra = extra or {}

    def to_dict(self) -> Dict[str, Any]:
        return {
            "symbol": self.symbol,
            "close": self.close,
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "volume": self.volume,
            "vwap": self.vwap,
            "market_cap": self.market_cap,
            "pe_ratio": self.pe_ratio,
            "beta": self.beta,
            "sector": self.sector,
            "industry": self.industry,
            "timestamp": self.timestamp.isoformat(),
        }


class MarketDataIngester:
    """Fetches and normalizes market data from yfinance."""

    def __init__(self):
        self._price_cache: Dict[str, MarketDataSnapshot] = {}
        self._history_cache: Dict[str, pd.DataFrame] = {}

    def fetch_snapshot(self, symbol: str) -> Optional[MarketDataSnapshot]:
        """Fetch current quote for a single symbol."""
        try:
            import yfinance as yf

            ticker = yf.Ticker(symbol)
            info = ticker.info

            close = info.get("currentPrice") or info.get("regularMarketPrice") or 0.0
            if close == 0.0:
                # Fallback: last bar of 1d history
                hist = ticker.history(period="1d")
                if not hist.empty:
                    close = float(hist["Close"].iloc[-1])

            snap = MarketDataSnapshot(
                symbol=symbol,
                close=close,
                open_=info.get("regularMarketOpen", 0.0),
                high=info.get("regularMarketDayHigh", 0.0),
                low=info.get("regularMarketDayLow", 0.0),
                volume=info.get("regularMarketVolume", 0.0),
                vwap=info.get("regularMarketPrice", close),
                market_cap=info.get("marketCap", 0.0),
                pe_ratio=info.get("trailingPE", 0.0),
                beta=info.get("beta", 1.0),
                sector=info.get("sector", ""),
                industry=info.get("industry", ""),
                extra={
                    "52w_high": info.get("fiftyTwoWeekHigh"),
                    "52w_low": info.get("fiftyTwoWeekLow"),
                    "avg_volume": info.get("averageVolume"),
                    "forward_pe": info.get("forwardPE"),
                    "dividend_yield": info.get("dividendYield"),
                    "short_percent": info.get("shortPercentOfFloat"),
                    "analyst_target": info.get("targetMeanPrice"),
                    "recommendation": info.get("recommendationKey"),
                },
            )
            self._price_cache[symbol] = snap
            logger.debug(f"Fetched snapshot: {symbol} @ {close:.2f}")
            return snap

        except Exception as exc:
            logger.warning(f"Failed to fetch snapshot for {symbol}: {exc}")
            return self._price_cache.get(symbol)  # return stale if available

    def fetch_history(
        self,
        symbol: str,
        period: str = "1y",
        interval: str = "1d",
    ) -> Optional[pd.DataFrame]:
        """Return OHLCV history as a DataFrame."""
        try:
            import yfinance as yf

            hist = yf.Ticker(symbol).history(period=period, interval=interval)
            hist.index = pd.to_datetime(hist.index)
            hist = hist[["Open", "High", "Low", "Close", "Volume"]].copy()
            hist.columns = [c.lower() for c in hist.columns]
            hist["returns"] = hist["close"].pct_change()
            self._history_cache[symbol] = hist
            return hist
        except Exception as exc:
            logger.warning(f"Failed to fetch history for {symbol}: {exc}")
            return self._history_cache.get(symbol)

    def fetch_all_snapshots(self, symbols: List[str]) -> Dict[str, MarketDataSnapshot]:
        """Batch fetch snapshots for all symbols."""
        results: Dict[str, MarketDataSnapshot] = {}
        for symbol in symbols:
            snap = self.fetch_snapshot(symbol)
            if snap:
                results[symbol] = snap
        return results

    def get_returns_matrix(self, symbols: List[str], period: str = "1y") -> pd.DataFrame:
        """Return a DataFrame of daily returns for correlation/VaR analysis."""
        frames = {}
        for sym in symbols:
            hist = self.fetch_history(sym, period=period)
            if hist is not None:
                frames[sym] = hist["returns"]
        if not frames:
            return pd.DataFrame()
        return pd.DataFrame(frames).dropna()

    def compute_technicals(self, df: pd.DataFrame) -> Dict[str, float]:
        """Compute basic technical indicators from OHLCV DataFrame."""
        if df is None or df.empty or len(df) < 20:
            return {}

        close = df["close"]
        volume = df["volume"]

        # Moving averages
        sma20 = float(close.rolling(20).mean().iloc[-1])
        sma50 = float(close.rolling(50).mean().iloc[-1]) if len(df) >= 50 else sma20
        sma200 = float(close.rolling(200).mean().iloc[-1]) if len(df) >= 200 else sma50

        # RSI (14)
        delta = close.diff()
        gain = delta.clip(lower=0).rolling(14).mean()
        loss = (-delta.clip(upper=0)).rolling(14).mean()
        rs = gain / loss.replace(0, float("inf"))
        rsi = float((100 - 100 / (1 + rs)).iloc[-1])

        # Bollinger Bands
        std20 = float(close.rolling(20).std().iloc[-1])
        bb_upper = sma20 + 2 * std20
        bb_lower = sma20 - 2 * std20

        # Volume trend
        avg_vol_20 = float(volume.rolling(20).mean().iloc[-1])
        vol_ratio = float(volume.iloc[-1] / avg_vol_20) if avg_vol_20 > 0 else 1.0

        current = float(close.iloc[-1])

        return {
            "current_price": current,
            "sma_20": sma20,
            "sma_50": sma50,
            "sma_200": sma200,
            "rsi_14": rsi,
            "bb_upper": bb_upper,
            "bb_lower": bb_lower,
            "vol_ratio_vs_20d_avg": vol_ratio,
            "pct_above_sma20": (current - sma20) / sma20 * 100,
            "pct_above_sma200": (current - sma200) / sma200 * 100,
        }


# Module-level singleton
market_ingester = MarketDataIngester()
