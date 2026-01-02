from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class PolymarketModel(BaseModel):
    model_config = ConfigDict(extra="allow")


class Token(PolymarketModel):
    token_id: str | None = Field(default=None, alias="tokenId")
    symbol: str | None = None
    outcome: str | None = None


class Market(PolymarketModel):
    """
    Best-effort model for Gamma market payloads.
    """

    id: str | None = None
    condition_id: str | None = Field(default=None, alias="conditionId")
    question: str | None = None
    description: str | None = None
    active: bool | None = None
    closed: bool | None = None
    end_date_iso: str | None = Field(default=None, alias="endDateIso")
    category: str | None = None
    tokens: list[Token] = Field(default_factory=list)


class OrderBookLevel(PolymarketModel):
    price: float
    size: float


class OrderBook(PolymarketModel):
    token_id: str = Field(alias="token_id")
    bids: list[OrderBookLevel]
    asks: list[OrderBookLevel]
    source: Literal["clob", "unknown"] = "unknown"
    raw: dict[str, Any] | None = None

