"""Interactive Brokers adapter (requires ib_insync library)."""

from __future__ import annotations

from typing import Any, Dict

from fund_platform.core.config import settings
from fund_platform.core.logging import logger
from fund_platform.execution.brokers.base import BaseBroker, OrderResult


class IBKRBroker(BaseBroker):
    """
    Live Interactive Brokers adapter via ib_insync.

    Requires: pip install ib_insync
    Requires TWS or IB Gateway running locally.
    """

    def __init__(self):
        self._ib = self._connect()

    def _connect(self):
        try:
            from ib_insync import IB
            ib = IB()
            ib.connect(
                host=settings.ibkr_host,
                port=settings.ibkr_port,
                clientId=settings.ibkr_client_id,
            )
            logger.info(f"[ibkr] Connected to TWS at {settings.ibkr_host}:{settings.ibkr_port}")
            return ib
        except ImportError:
            raise ImportError("ib_insync not installed. Run: pip install ib_insync")
        except Exception as exc:
            logger.error(f"[ibkr] Connection failed: {exc}")
            raise

    @property
    def name(self) -> str:
        return "ibkr"

    def get_portfolio_value(self) -> float:
        try:
            summary = self._ib.accountSummary()
            for item in summary:
                if item.tag == "NetLiquidation" and item.currency == settings.fund_currency:
                    return float(item.value)
            return 0.0
        except Exception as exc:
            logger.error(f"[ibkr] Failed to get portfolio value: {exc}")
            return 0.0

    def get_cash(self) -> float:
        try:
            summary = self._ib.accountSummary()
            for item in summary:
                if item.tag == "AvailableFunds" and item.currency == settings.fund_currency:
                    return float(item.value)
            return 0.0
        except Exception as exc:
            logger.error(f"[ibkr] Failed to get cash: {exc}")
            return 0.0

    def get_positions(self) -> Dict[str, Dict[str, Any]]:
        try:
            positions = {}
            for pos in self._ib.positions():
                sym = pos.contract.symbol
                qty = float(pos.position)
                avg = float(pos.avgCost)
                positions[sym] = {
                    "quantity": qty,
                    "avg_cost": avg,
                    "current_price": avg,  # Will be updated by market data
                    "market_value": qty * avg,
                    "unrealized_pnl": float(pos.unrealizedPNL) if hasattr(pos, "unrealizedPNL") else 0,
                    "unrealized_pnl_pct": 0.0,
                }
            return positions
        except Exception as exc:
            logger.error(f"[ibkr] Failed to get positions: {exc}")
            return {}

    def submit_market_order(self, symbol: str, side: str, quantity: float) -> OrderResult:
        try:
            from ib_insync import Stock, MarketOrder
            contract = Stock(symbol, "SMART", settings.fund_currency)
            action = "BUY" if side == "buy" else "SELL"
            order = MarketOrder(action, int(quantity))
            trade = self._ib.placeOrder(contract, order)
            self._ib.sleep(1)  # Allow order to propagate

            return OrderResult(
                broker=self.name,
                symbol=symbol,
                side=side,
                quantity=quantity,
                order_type="market",
                status="submitted",
                broker_order_id=str(trade.order.orderId),
            )
        except Exception as exc:
            logger.error(f"[ibkr] Market order failed {symbol}: {exc}")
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
            from ib_insync import Stock, LimitOrder
            contract = Stock(symbol, "SMART", settings.fund_currency)
            action = "BUY" if side == "buy" else "SELL"
            order = LimitOrder(action, int(quantity), limit_price)
            trade = self._ib.placeOrder(contract, order)
            self._ib.sleep(1)

            return OrderResult(
                broker=self.name,
                symbol=symbol,
                side=side,
                quantity=quantity,
                order_type="limit",
                status="submitted",
                broker_order_id=str(trade.order.orderId),
            )
        except Exception as exc:
            logger.error(f"[ibkr] Limit order failed {symbol}: {exc}")
            return OrderResult(
                broker=self.name,
                symbol=symbol,
                side=side,
                quantity=quantity,
                order_type="limit",
                status="failed",
                error_message=str(exc),
            )
