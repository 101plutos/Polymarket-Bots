# Stage 6: Simulated Run & Testing Framework

## Simulation Architecture

To test the bot without risking real capital, we will implement a `MarketSimulator` class that mocks exchange interactions.

### 1. Backtesting vs. Live Simulation
- **Backtesting:** Replaying historical data (CSV/DB) to verify strategy logic over a long period.
- **Live Paper Trading:** Connecting to live WebSockets but intercepting `Executor` calls to log orders instead of sending them.

### 2. Components

#### `src/simulation/market_simulator.py`
```python
class MarketSimulator:
    def __init__(self):
        self.balances = {"USDT": 10000, "BTC": 0.5, "SOL": 100}
        self.orders = []

    async def place_order(self, exchange, symbol, side, price, size):
        # Simulate latency
        await asyncio.sleep(0.05) 
        
        # Simulate Fill (assuming liquidity exists)
        cost = price * size
        fee = cost * 0.001 # 0.1% fee
        
        if side == 'buy':
            if self.balances["USDT"] >= cost + fee:
                self.balances["USDT"] -= (cost + fee)
                self.balances[symbol.split('/')[0]] += size
                return {"status": "filled", "filled": size}
        elif side == 'sell':
            # Logic for sell...
            pass
            
        return {"status": "rejected"}
```

#### `tests/test_strategy.py`
Standard `pytest` unit tests to check math.
- **Test Case 1:** Bids < Asks (No Arb).
- **Test Case 2:** Bid Exchange A > Ask Exchange B (Arb).
- **Test Case 3:** Spread > Fee (Profitable Arb).
- **Test Case 4:** Spread < Fee (Unprofitable Arb).

### 3. Evaluation Metrics
The simulation should output a report:
- **Total Return:** Net profit/loss in USD.
- **Win Rate:** % of profitable trades.
- **Max Drawdown:** Largest drop in capital.
- **Slippage Impact:** Compare "Expected Price" vs "Execution Price" (simulated).

## Testing Plan
1. **Unit Tests:** Verify `Spread` calculation functions.
2. **Integration Tests:** Connect `Collector` -> `Strategy` -> `MockExecutor` and feed synthetic data.
3. **Live Paper Trade:** Run for 24h connected to real Binance/Coinbase streams but with `MockExecutor`.
