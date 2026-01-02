from __future__ import annotations

import logging
from typing import Any, Iterable

import httpx

from app.core.config import settings
from app.models.polymarket import Market, OrderBook, OrderBookLevel

logger = logging.getLogger(__name__)


def _to_levels(levels: Iterable[Any]) -> list[OrderBookLevel]:
    out: list[OrderBookLevel] = []
    for lvl in levels:
        # Polymarket CLOB commonly returns [price, size] as strings.
        if isinstance(lvl, (list, tuple)) and len(lvl) >= 2:
            try:
                out.append(OrderBookLevel(price=float(lvl[0]), size=float(lvl[1])))
            except Exception:
                continue
            continue

        if isinstance(lvl, dict):
            try:
                out.append(OrderBookLevel(price=float(lvl["price"]), size=float(lvl["size"])))
            except Exception:
                continue

    return out


class PolymarketClient:
    """
    Thin Polymarket API wrapper.

    - Gamma API: markets metadata
    - CLOB API: order books (read-only without auth)
    """

    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http

    async def list_markets(self, *, limit: int = 50, offset: int = 0, active: bool | None = True) -> list[Market]:
        params: dict[str, Any] = {"limit": limit, "offset": offset}
        if active is not None:
            params["active"] = str(active).lower()

        url = f"{settings.polymarket_gamma_base_url.rstrip('/')}/markets"
        r = await self._http.get(url, params=params)
        r.raise_for_status()

        payload = r.json()
        if isinstance(payload, dict) and "markets" in payload:
            payload = payload["markets"]

        if not isinstance(payload, list):
            logger.warning("Unexpected Gamma markets payload", extra={"type": type(payload).__name__})
            return []

        return [Market.model_validate(m) for m in payload]

    async def get_market(self, market_id: str) -> Market | None:
        # Gamma generally supports /markets/{id}; keep fallback to list-search if needed.
        url = f"{settings.polymarket_gamma_base_url.rstrip('/')}/markets/{market_id}"
        r = await self._http.get(url)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        payload = r.json()
        if isinstance(payload, dict) and "market" in payload:
            payload = payload["market"]
        if not isinstance(payload, dict):
            return None
        return Market.model_validate(payload)

    async def get_orderbook(self, token_id: str) -> OrderBook:
        """
        Best-effort fetch of an order book from Polymarket CLOB.
        Endpoint shapes have varied; try a small set of known paths.
        """

        base = settings.polymarket_clob_base_url.rstrip("/")
        candidates = [
            (f"{base}/book", {"token_id": token_id}),
            (f"{base}/book", {"tokenId": token_id}),
            (f"{base}/orderbook", {"token_id": token_id}),
            (f"{base}/orderbook", {"tokenId": token_id}),
        ]

        last_exc: Exception | None = None
        for url, params in candidates:
            try:
                r = await self._http.get(url, params=params)
                if r.status_code == 404:
                    continue
                r.raise_for_status()
                raw = r.json()
                bids = _to_levels(raw.get("bids", [])) if isinstance(raw, dict) else []
                asks = _to_levels(raw.get("asks", [])) if isinstance(raw, dict) else []
                return OrderBook(
                    token_id=token_id,
                    bids=bids,
                    asks=asks,
                    source="clob",
                    raw=raw if isinstance(raw, dict) else {"raw": raw},
                )
            except Exception as e:
                last_exc = e
                continue

        # If all candidates fail, return an empty book but preserve error context in logs.
        logger.warning(
            "Failed to fetch Polymarket orderbook",
            extra={"token_id": token_id, "error": repr(last_exc)},
        )
        return OrderBook(token_id=token_id, bids=[], asks=[], source="unknown", raw=None)

