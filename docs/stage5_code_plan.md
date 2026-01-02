# Stage 5: Code Planning and Prototyping

## Directory Structure
```
/workspace/
├── docs/                 # Documentation
├── src/
│   ├── __init__.py
│   ├── config.py         # Configuration (Keys, Pairs, Thresholds)
│   ├── main.py           # Entry point
│   ├── collectors/       # Data ingestion
│   │   ├── __init__.py
│   │   ├── base.py       # BaseCollector class
│   │   ├── binance.py
│   │   └── polymarket.py
│   ├── strategies/       # Arb logic
│   │   ├── __init__.py
│   │   ├── base.py
│   │   └── cross_exchange.py
│   ├── risk/             # Risk management
│   │   ├── __init__.py
│   │   └── manager.py
│   ├── executors/        # Trade execution
│   │   ├── __init__.py
│   │   ├── base.py
│   │   └── ccxt_executor.py
│   └── utils/
│       ├── logger.py
│       └── types.py      # Data classes (OrderBook, Signal)
├── tests/
├── .env.example
├── requirements.txt
└── Dockerfile
```

## Key Modules & Classes

### `src/utils/types.py`
```python
from dataclasses import dataclass
from typing import List, Optional

@dataclass
class OrderBook:
    exchange: str
    symbol: str
    bids: List[List[float]] # [[price, size], ...]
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
```

### `src/collectors/base.py`
```python
import asyncio
from abc import ABC, abstractmethod
from src.utils.types import OrderBook

class BaseCollector(ABC):
    def __init__(self, exchange_id: str, symbols: list):
        self.exchange_id = exchange_id
        self.symbols = symbols
        self.queue = asyncio.Queue()

    @abstractmethod
    async def start(self):
        """Start the websocket connection"""
        pass
    
    @abstractmethod
    async def get_latest_book(self, symbol) -> OrderBook:
        """Return latest state"""
        pass
```

### `src/strategies/cross_exchange.py`
```python
class CrossExchangeStrategy:
    def __init__(self, min_profit_pct: float):
        self.min_profit_pct = min_profit_pct

    def analyze(self, book_a: OrderBook, book_b: OrderBook) -> Optional[Opportunity]:
        # Simple check: Buy A, Sell B
        ask_a = book_a.asks[0][0]
        bid_b = book_b.bids[0][0]
        
        spread = (bid_b - ask_a) / ask_a
        if spread > self.min_profit_pct:
            return Opportunity(
                buy_exchange=book_a.exchange,
                sell_exchange=book_b.exchange,
                symbol=book_a.symbol,
                buy_price=ask_a,
                sell_price=bid_b,
                profit_pct=spread,
                timestamp=time.time()
            )
        return None
```

## Implementation Notes
- **AsyncIO:** Use `asyncio` for the main event loop to handle multiple WS connections concurrently.
- **CCXT Pro:** Ideally use `ccxt.pro` for standardized WebSocket support if a license is available. For MVP open-source, standard `ccxt` REST or specific `websockets` libraries for each exchange might be needed, or standard `ccxt` with aggressive polling (less ideal). *Note: We will assume standard CCXT + custom WS for MVP.*
- **Precision:** Use `decimal.Decimal` for financial calculations to avoid floating point errors.
