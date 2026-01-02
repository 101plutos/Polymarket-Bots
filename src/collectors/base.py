import asyncio
from abc import ABC, abstractmethod
from typing import Callable, Awaitable

class BaseCollector(ABC):
    def __init__(self, exchange_id: str, symbols: list):
        self.exchange_id = exchange_id
        self.symbols = symbols
        self.callbacks: list[Callable[[dict], Awaitable[None]]] = []

    def register_callback(self, callback: Callable[[dict], Awaitable[None]]):
        self.callbacks.append(callback)

    async def emit_update(self, data):
        for callback in self.callbacks:
            await callback(data)

    @abstractmethod
    async def start(self):
        """Start data ingestion"""
        pass

    @abstractmethod
    async def stop(self):
        """Stop data ingestion"""
        pass
