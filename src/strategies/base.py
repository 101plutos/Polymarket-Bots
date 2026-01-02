from abc import ABC, abstractmethod
from typing import Optional
from src.utils.types import OrderBook, TradeSignal

class BaseStrategy(ABC):
    @abstractmethod
    async def on_market_update(self, book: OrderBook) -> Optional[TradeSignal]:
        pass
