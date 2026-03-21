"""Robinhood broker adapter (requires robin_stocks library)."""

from __future__ import annotations

from typing import Any, Dict, Optional

from fund_platform.core.config import settings
from fund_platform.core.logging import logger
from fund_platform.execution.brokers.base import BaseBroker, OrderResult


class RobinhoodBroker(BaseBroker):
    """
    Live Robinhood broker adapter.

    Requires: pip install robin_stocks
    Set ROBINHOOD_USERNAME and ROBINHOOD_PASSWORD in .env
    """

    def __init__(self):
        self._rh = self._login()

    def _login(self):
        try:
            import robin_stocks.robinhood as rh
            rh.login(
                username=settings.robinhood_username,
                password=settings.robinhood_password,
                expiresIn=86400,
                store_session=True,
            )
            logger.info("[robinhood] Logged in successfully")
            return rh
        except ImportError:
            raise ImportError(
                "robin_stocks not installed. Run: pip install robin_stocks"
            )
        except Exception as exc:
            logger.error(f"[robinhood] Login failed: {exc}")
            raise

    @property
    def name(self) -> str:
        return "robinhood"

    def get_portfolio_value(self) -> float:
        try:
            profile = self._rh.account.load_portfolio_profile()
            return float(profile.get("extended_hours_equity") or profile.get("equity", 0))
        except Exception as exc:
            logger.error(f"[robinhood] Failed to get portfolio value: {exc}")
            return 0.0

    def get_cash(self) -> float:
        try:
            profile = self._rh.account.load_account_profile()
            return float(profile.get("buying_power", 0))
        except Exception as exc:
            logger.error(f"[robinhood] Failed to get cash: {exc}")
            return 0.0

    def get_positions(self) -> Dict[str, Dict[str, Any]]:
        try:
            positions = {}
            for pos in self._rh.account.get_open_stock_positions():
                sym = self._rh.stocks.get_symbol_by_url(pos["instrument"])
                qty = float(pos.get("quantity", 0))
                avg_cost = float(pos.get("average_buy_price", 0))
                quote = self._rh.stocks.get_latest_price(sym)
                current = float(quote[0]) if quote else avg_cost
                positions[sym] = {
                    "quantity": qty,
                    "avg_cost": avg_cost,
                    "current_price": current,
                    "market_value": qty * current,
                    "unrealized_pnl": (current - avg_cost) * qty,
                    "unrealized_pnl_pct": (current / avg_cost - 1) * 100 if avg_cost > 0 else 0,
                }
            return positions
        except Exception as exc:
            logger.error(f"[robinhood] Failed to get positions: {exc}")
            return {}

    def submit_market_order(self, symbol: str, side: str, quantity: float) -> OrderResult:
        try:
            if side == "buy":
                result = self._rh.orders.order_buy_market(symbol, int(quantity))
            else:
                result = self._rh.orders.order_sell_market(symbol, int(quantity))

            return OrderResult(
                broker=self.name,
                symbol=symbol,
                side=side,
                quantity=quantity,
                order_type="market",
                status="submitted",
                broker_order_id=result.get("id", ""),
            )
        except Exception as exc:
            logger.error(f"[robinhood] Order failed {symbol}: {exc}")
            return OrderResult(
                broker=self.name,
                symbol=symbol,
                side=side,
                quantity=quantity,
                order_type="market",
                status="failed",
                error_message=str(exc),
            )

    def submit_limit_order(self, symbol: str, side: str, quantity: float, limit_price: float) -> OrderResult:
        try:
            if side == "buy":
                result = self._rh.orders.order_buy_limit(symbol, int(quantity), limit_price)
            else:
                result = self._rh.orders.order_sell_limit(symbol, int(quantity), limit_price)

            return OrderResult(
                broker=self.name,
                symbol=symbol,
                side=side,
                quantity=quantity,
                order_type="limit",
                status="submitted",
                broker_order_id=result.get("id", ""),
            )
        except Exception as exc:
            logger.error(f"[robinhood] Limit order failed {symbol}: {exc}")
            return OrderResult(
                broker=self.name,
                symbol=symbol,
                side=side,
                quantity=quantity,
                order_type="limit",
                status="failed",
                error_message=str(exc),
            )
