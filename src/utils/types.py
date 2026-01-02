from dataclasses import dataclass
from typing import List, Tuple, Optional

@dataclass
class OrderBook:
    exchange: str
    symbol: str
    bids: List[List[float]]  # [[price, size], ...]
    asks: List[List[float]]
    timestamp: float

@dataclass
class Opportunity:
    buy_exchange: str
    sell_exchange: str
    symbol: str
    buy_price: float
    sell_price: float
    profit_pct: float
    timestamp: float
    estimated_profit_usd: float = 0.0

@dataclass
class TradeSignal:
    opportunity: Opportunity
    size: float
    execute: bool = False
    reason: str = ""
