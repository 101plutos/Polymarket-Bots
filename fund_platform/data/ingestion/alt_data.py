"""Alternative data ingestion: macro indicators, economic calendar, Reddit sentiment."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Dict, List, Optional

try:
    import httpx
    HAS_HTTPX = True
except ImportError:
    HAS_HTTPX = False

from fund_platform.core.config import settings
from fund_platform.core.logging import logger


class MacroIndicator:
    """A named macro economic data point."""

    def __init__(self, name: str, value: float, unit: str = "", date: Optional[datetime] = None):
        self.name = name
        self.value = value
        self.unit = unit
        self.date = date or datetime.utcnow()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "value": self.value,
            "unit": self.unit,
            "date": self.date.isoformat(),
        }


class AltDataIngester:
    """Fetches alternative and macroeconomic data."""

    def __init__(self):
        self._macro_cache: Dict[str, MacroIndicator] = {}
        self._fred_base = "https://fred.stlouisfed.org/graph/fredgraph.csv"

    # ── FRED (Federal Reserve Economic Data) ──────────────────────────────

    def _fetch_fred_series(self, series_id: str) -> Optional[float]:
        """Fetch the latest value of a FRED time series (no API key needed for CSV)."""
        if not HAS_HTTPX:
            return None
        try:
            url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
            resp = httpx.get(url, timeout=15, follow_redirects=True)
            lines = [l for l in resp.text.strip().split("\n") if l and not l.startswith("DATE")]
            if not lines:
                return None
            last = lines[-1].split(",")
            return float(last[1]) if last[1].strip() not in ("", ".") else None
        except Exception as exc:
            logger.debug(f"FRED {series_id} failed: {exc}")
            return None

    def fetch_macro_indicators(self) -> Dict[str, MacroIndicator]:
        """Fetch key macroeconomic indicators from FRED."""
        series_map = {
            "fed_funds_rate": ("FEDFUNDS", "%"),
            "cpi_yoy": ("CPIAUCSL", "%"),
            "unemployment_rate": ("UNRATE", "%"),
            "us_10y_yield": ("GS10", "%"),
            "us_2y_yield": ("GS2", "%"),
            "yield_curve_10y_2y": ("T10Y2Y", "bps"),
            "vix": ("VIXCLS", "index"),
            "gdp_growth_annualized": ("A191RL1Q225SBEA", "%"),
            "m2_money_supply": ("M2SL", "billion USD"),
            "credit_spread_hy": ("BAMLH0A0HYM2", "%"),
        }
        results: Dict[str, MacroIndicator] = {}
        for key, (series_id, unit) in series_map.items():
            value = self._fetch_fred_series(series_id)
            if value is not None:
                indicator = MacroIndicator(name=key, value=value, unit=unit)
                results[key] = indicator
                self._macro_cache[key] = indicator

        logger.info(f"Fetched {len(results)} macro indicators from FRED")
        return results

    # ── Sector Rotation / ETF flows ───────────────────────────────────────

    def fetch_sector_etf_performance(self) -> Dict[str, Any]:
        """
        Returns recent performance of major sector ETFs as a proxy for rotation signals.
        Uses yfinance.
        """
        sector_etfs = {
            "Technology": "XLK",
            "Healthcare": "XLV",
            "Financials": "XLF",
            "Energy": "XLE",
            "Consumer Discretionary": "XLY",
            "Consumer Staples": "XLP",
            "Industrials": "XLI",
            "Materials": "XLB",
            "Utilities": "XLU",
            "Real Estate": "XLRE",
            "Communication Services": "XLC",
        }
        try:
            import yfinance as yf
            results = {}
            for sector, ticker in sector_etfs.items():
                try:
                    hist = yf.Ticker(ticker).history(period="1mo")
                    if hist.empty:
                        continue
                    ret_1m = (hist["Close"].iloc[-1] / hist["Close"].iloc[0] - 1) * 100
                    ret_5d = (hist["Close"].iloc[-1] / hist["Close"].iloc[-6] - 1) * 100 if len(hist) > 5 else 0
                    results[sector] = {
                        "etf": ticker,
                        "return_1m_pct": round(ret_1m, 2),
                        "return_5d_pct": round(ret_5d, 2),
                        "current_price": round(float(hist["Close"].iloc[-1]), 2),
                    }
                except Exception:
                    pass
            return results
        except Exception as exc:
            logger.warning(f"Sector ETF fetch failed: {exc}")
            return {}

    # ── Fear & Greed proxy ─────────────────────────────────────────────────

    def compute_market_fear_greed(self, macro: Dict[str, MacroIndicator]) -> Dict[str, Any]:
        """
        Simple fear/greed index from VIX + yield curve + credit spread.
        Returns a score 0 (extreme fear) to 100 (extreme greed).
        """
        score = 50.0  # neutral baseline
        signals = {}

        vix = macro.get("vix")
        if vix:
            if vix.value < 15:
                score += 15
                signals["vix"] = "greed (low)"
            elif vix.value > 30:
                score -= 20
                signals["vix"] = "fear (high)"
            elif vix.value > 20:
                score -= 8
                signals["vix"] = "mild fear"
            else:
                signals["vix"] = "neutral"

        yc = macro.get("yield_curve_10y_2y")
        if yc:
            if yc.value < 0:
                score -= 15
                signals["yield_curve"] = "inverted (fear)"
            elif yc.value > 1.0:
                score += 10
                signals["yield_curve"] = "steep (greed)"
            else:
                signals["yield_curve"] = "flat/normal"

        cs = macro.get("credit_spread_hy")
        if cs:
            if cs.value > 5.0:
                score -= 15
                signals["credit_spread"] = "wide (fear)"
            elif cs.value < 3.0:
                score += 10
                signals["credit_spread"] = "tight (greed)"
            else:
                signals["credit_spread"] = "normal"

        score = max(0, min(100, score))
        label = (
            "Extreme Fear" if score < 25
            else "Fear" if score < 45
            else "Neutral" if score < 55
            else "Greed" if score < 75
            else "Extreme Greed"
        )
        return {"score": round(score, 1), "label": label, "signals": signals}

    def get_full_alt_data_context(self, symbols: List[str]) -> Dict[str, Any]:
        """Aggregate all alt data into a single context dict for agents."""
        macro = self.fetch_macro_indicators()
        sectors = self.fetch_sector_etf_performance()
        fear_greed = self.compute_market_fear_greed(macro)

        return {
            "macro_indicators": {k: v.to_dict() for k, v in macro.items()},
            "sector_performance": sectors,
            "fear_greed_index": fear_greed,
            "timestamp": datetime.utcnow().isoformat(),
        }


alt_data_ingester = AltDataIngester()
