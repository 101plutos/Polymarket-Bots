"""Paper trading broker – realistic simulation with fill modeling."""

from __future__ import annotations

import json
import random
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from fund_platform.core.config import settings
from fund_platform.core.logging import logger
from fund_platform.execution.brokers.base import BaseBroker, OrderResult
from fund_platform.execution.trade_plan import TradePlan


class PaperBroker(BaseBroker):
    """
    Simulated paper trading broker with:
    - Realistic fill modeling (slight slippage)
    - Commission-free (like Robinhood)
    - Persistent state to a JSON file
    """

    STATE_FILE = "paper_portfolio.json"

    def __init__(self):
        self._state = self._load_state()

    def _load_state(self) -> Dict[str, Any]:
        path = Path(self.STATE_FILE)
        if path.exists():
            try:
                with open(path) as f:
                    return json.load(f)
            except Exception:
                pass
        return {
            "cash": settings.paper_initial_capital,
            "positions": {},
            "orders": [],
            "nav_history": [],
        }

    def _save_state(self):
        try:
            with open(self.STATE_FILE, "w") as f:
                json.dump(self._state, f, indent=2, default=str)
        except Exception as exc:
            logger.warning(f"[paper] Failed to save state: {exc}")

    @property
    def name(self) -> str:
        return "paper"

    def get_portfolio_value(self) -> float:
        total = self._state["cash"]
        for sym, pos in self._state["positions"].items():
            total += pos.get("market_value", pos["quantity"] * pos["avg_cost"])
        return total

    def get_cash(self) -> float:
        return self._state["cash"]

    def get_positions(self) -> Dict[str, Dict[str, Any]]:
        return dict(self._state["positions"])

    def _update_market_values(self):
        """Update market values from latest prices (best-effort)."""
        try:
            from fund_platform.data.ingestion.market_data import market_ingester
            for sym, pos in self._state["positions"].items():
                snap = market_ingester.fetch_snapshot(sym)
                if snap and snap.close > 0:
                    pos["current_price"] = snap.close
                    pos["market_value"] = pos["quantity"] * snap.close
                    pos["unrealized_pnl"] = (snap.close - pos["avg_cost"]) * pos["quantity"]
                    pos["unrealized_pnl_pct"] = (snap.close / pos["avg_cost"] - 1) * 100 if pos["avg_cost"] > 0 else 0
                    pos["sector"] = snap.sector
        except Exception as exc:
            logger.debug(f"[paper] Market value update failed: {exc}")

    def submit_market_order(self, symbol: str, side: str, quantity: float) -> OrderResult:
        """Simulate a market order with slight slippage."""
        self._update_market_values()

        # Get current price
        try:
            from fund_platform.data.ingestion.market_data import market_ingester
            snap = market_ingester.fetch_snapshot(symbol)
            market_price = snap.close if snap else 0.0
        except Exception:
            market_price = 0.0

        if market_price <= 0:
            # Try to get from existing position
            pos = self._state["positions"].get(symbol, {})
            market_price = pos.get("current_price", pos.get("avg_cost", 0.0))

        if market_price <= 0:
            return OrderResult(
                broker=self.name,
                symbol=symbol,
                side=side,
                quantity=quantity,
                order_type="market",
                status="rejected",
                error_message="Cannot determine market price",
            )

        # Apply slippage: 1–5 basis points
        slippage = random.uniform(0.0001, 0.0005)
        if side == "buy":
            fill_price = round(market_price * (1 + slippage), 4)
        else:
            fill_price = round(market_price * (1 - slippage), 4)

        fill_notional = fill_price * quantity

        # Check buying power
        if side == "buy" and fill_notional > self._state["cash"]:
            # Reduce quantity to fit cash
            quantity = int(self._state["cash"] / fill_price)
            fill_notional = fill_price * quantity
            if quantity <= 0:
                return OrderResult(
                    broker=self.name,
                    symbol=symbol,
                    side=side,
                    quantity=0,
                    order_type="market",
                    status="rejected",
                    error_message="Insufficient cash",
                )

        order_id = str(uuid.uuid4())[:8]
        now = datetime.utcnow().isoformat()

        # Update positions
        if side == "buy":
            self._state["cash"] -= fill_notional
            pos = self._state["positions"].get(symbol, {"quantity": 0, "avg_cost": 0.0, "market_value": 0.0})
            total_quantity = pos["quantity"] + quantity
            if total_quantity > 0:
                pos["avg_cost"] = (pos["quantity"] * pos.get("avg_cost", 0) + quantity * fill_price) / total_quantity
            pos["quantity"] = total_quantity
            pos["current_price"] = fill_price
            pos["market_value"] = total_quantity * fill_price
            pos["symbol"] = symbol
            self._state["positions"][symbol] = pos

        elif side == "sell":
            pos = self._state["positions"].get(symbol)
            if not pos:
                return OrderResult(
                    broker=self.name,
                    symbol=symbol,
                    side=side,
                    quantity=quantity,
                    order_type="market",
                    status="rejected",
                    error_message=f"No position in {symbol}",
                )
            fill_quantity = min(quantity, pos["quantity"])
            proceeds = fill_price * fill_quantity
            self._state["cash"] += proceeds
            pos["quantity"] -= fill_quantity
            if pos["quantity"] <= 0:
                del self._state["positions"][symbol]
            else:
                pos["market_value"] = pos["quantity"] * fill_price

        # Record order
        order_record = {
            "id": order_id,
            "symbol": symbol,
            "side": side,
            "quantity": quantity,
            "fill_price": fill_price,
            "fill_notional": fill_notional,
            "status": "filled",
            "timestamp": now,
        }
        self._state["orders"].append(order_record)
        self._save_state()

        logger.info(
            f"[paper] {side.upper()} {quantity:.0f} {symbol} @ ${fill_price:.2f} "
            f"= ${fill_notional:,.0f} | Cash: ${self._state['cash']:,.0f}"
        )

        return OrderResult(
            broker=self.name,
            symbol=symbol,
            side=side,
            quantity=quantity,
            order_type="market",
            status="filled",
            broker_order_id=order_id,
            fill_price=fill_price,
            fill_quantity=quantity,
            commission=0.0,
            submitted_at=now,
            filled_at=now,
        )

    def submit_limit_order(self, symbol: str, side: str, quantity: float, limit_price: float) -> OrderResult:
        """For paper trading, treat limit orders as market orders (immediate fill simulation)."""
        return self.submit_market_order(symbol, side, quantity)

    def reset(self, initial_capital: Optional[float] = None):
        """Reset portfolio to initial state."""
        capital = initial_capital or settings.paper_initial_capital
        self._state = {
            "cash": capital,
            "positions": {},
            "orders": [],
            "nav_history": [],
        }
        self._save_state()
        logger.info(f"[paper] Portfolio reset to ${capital:,.0f}")
