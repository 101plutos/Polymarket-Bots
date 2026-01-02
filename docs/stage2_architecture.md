# Stage 2: System Architecture Design

## High-Level Architecture

The system follows a modular, event-driven architecture designed for low latency and scalability.

```mermaid
graph TD
    Market[Market Data Sources] --> |WebSockets/REST| Collector[Data Collector Service]
    Collector --> |Normalized Data| Strategy[Arbitrage Engine]
    Strategy --> |Signals| Risk[Risk Management Module]
    Risk --> |Approved Orders| Executor[Trade Executor]
    Executor --> |Orders| Exch[Exchanges / Blockchains]
    Exch --> |Fills/Status| Executor
    Executor --> |Trade Result| DB[(Database / Logger)]
    
    subgraph Core System
    Collector
    Strategy
    Risk
    Executor
    end
```

## Core Components

### 1. Data Collector Service
- **Purpose:** Ingest real-time order book and trade data.
- **Inputs:** WebSocket streams (Binance, Coinbase), RPC subscriptions (Solana, Ethereum), Polymarket API (CLOB).
- **Outputs:** Normalized `OrderBook` and `Ticker` objects pushed to an internal event bus or queue.

### 2. Arbitrage Engine (The Brain)
- **Purpose:** Analyze normalized data for price discrepancies based on defined strategies.
- **Logic:**
    - **Triangular:** Graph search (Bellman-Ford or simple ratio check).
    - **Cross-Exchange:** Simple spread calculation (`(Bid_B - Ask_A) / Ask_A`).
    - **Prediction:** Summing probabilities (`Yes + No`).
- **Outputs:** `Signal` objects containing opportunity details (Buy Exchange, Sell Exchange, Asset, Price, Volume).

### 3. Risk Management Module
- **Purpose:** Validate signals against safety checks before execution.
- **Checks:**
    - Is the profit > (Fees + Gas + Slippage Buffer)?
    - Do we have enough balance on both exchanges?
    - Is the exposure within daily limits?
    - Is the exchange healthy?
- **Outputs:** `TradeOrder` (Approved) or Drop Signal.

### 4. Trade Executor
- **Purpose:** Execute orders on target platforms reliably.
- **Features:**
    - **CEX:** API execution (Limit/Market/IOC).
    - **DEX:** Transaction construction, signing, and submission via RPC.
    - **Atomic Transactions:** For on-chain arb, bundle transactions if possible.
- **Outputs:** Order IDs, Fill Status.

### 5. Database & Logger
- **Purpose:** Store trade history, performance metrics, and errors.
- **Tech:** TimescaleDB or InfluxDB for time-series data; Postgres for trade records.

## Technology Stack

- **Language:** Python 3.10+ (Great ecosystem, fast enough for HFT with async).
    - *Alternative:* Rust for the hot path (Arbitrage Engine) if Python proves too slow later.
- **Libraries:**
    - `ccxt`: Unified API for CEXs.
    - `web3.py` / `solana-py`: Blockchain interaction.
    - `aiohttp` / `websockets`: Async networking.
    - `pandas` / `numpy`: Data analysis (offline/backtesting).
    - `pydantic`: Data validation.
- **Infrastructure:**
    - Docker: Containerization.
    - Redis: In-memory pub/sub for inter-component communication (optional for MVP, good for scale).

## Data Flow
1. **Ingest:** WS connection receives `depthUpdate`.
2. **Normalize:** Convert to standard `OrderBook` struct.
3. **Analyze:** Strategy calculates spread. If > Threshold -> `Signal`.
4. **Filter:** Risk Manager checks balances and fees. If Pass -> `Order`.
5. **Execute:** API call sent to Exchange A (Buy) and Exchange B (Sell).
6. **Confirm:** Wait for fill confirmation.
7. **Log:** Record PnL.
