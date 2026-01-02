# Stage 2: System Architecture Design

## 🏗️ High-Level Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                              ARBITRAGE BOT SYSTEM                                │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                  │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐    ┌──────────────┐  │
│  │   Data       │    │  Arbitrage   │    │    Trade     │    │    Risk      │  │
│  │  Collector   │───▶│   Engine     │───▶│   Executor   │───▶│   Manager    │  │
│  └──────────────┘    └──────────────┘    └──────────────┘    └──────────────┘  │
│         │                   │                   │                   │           │
│         ▼                   ▼                   ▼                   ▼           │
│  ┌─────────────────────────────────────────────────────────────────────────┐   │
│  │                         MESSAGE BUS (Redis/ZeroMQ)                       │   │
│  └─────────────────────────────────────────────────────────────────────────┘   │
│         │                   │                   │                   │           │
│         ▼                   ▼                   ▼                   ▼           │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐    ┌──────────────┐  │
│  │   Portfolio  │    │   Strategy   │    │   Logging &  │    │   Config     │  │
│  │   Manager    │    │   Optimizer  │    │   Monitoring │    │   Manager    │  │
│  └──────────────┘    └──────────────┘    └──────────────┘    └──────────────┘  │
│                                                                                  │
└─────────────────────────────────────────────────────────────────────────────────┘
                                        │
                    ┌───────────────────┼───────────────────┐
                    ▼                   ▼                   ▼
            ┌──────────────┐    ┌──────────────┐    ┌──────────────┐
            │    CEX       │    │    DEX       │    │  Prediction  │
            │   Adapters   │    │   Adapters   │    │   Markets    │
            └──────────────┘    └──────────────┘    └──────────────┘
                    │                   │                   │
        ┌───────────┼───────────┐       │       ┌───────────┼───────────┐
        ▼           ▼           ▼       ▼       ▼           ▼           ▼
    ┌───────┐   ┌───────┐   ┌───────┐ ┌───────┐ ┌───────┐ ┌───────┐ ┌───────┐
    │Binance│   │Coinbase│  │Kraken │ │Uniswap│ │Raydium│ │Polymar│ │ Kalshi│
    └───────┘   └───────┘   └───────┘ └───────┘ └───────┘ └───────┘ └───────┘
```

---

## 📦 Core Components

### 1. Data Collector Module
**Purpose**: Aggregate real-time market data from all sources

```
┌─────────────────────────────────────────────────────────────┐
│                     DATA COLLECTOR                           │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐         │
│  │  WebSocket  │  │    REST     │  │  Blockchain │         │
│  │   Handler   │  │   Poller    │  │   Listener  │         │
│  └──────┬──────┘  └──────┬──────┘  └──────┬──────┘         │
│         │                │                │                 │
│         └────────────────┼────────────────┘                 │
│                          ▼                                  │
│                  ┌──────────────┐                           │
│                  │    Data      │                           │
│                  │  Normalizer  │                           │
│                  └──────┬───────┘                           │
│                         ▼                                   │
│                  ┌──────────────┐                           │
│                  │   Price      │                           │
│                  │   Cache      │                           │
│                  └──────────────┘                           │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

**Sub-components**:
- WebSocket Handler: Real-time price feeds
- REST Poller: Periodic data fetching (backup)
- Blockchain Listener: On-chain events (DEX swaps, etc.)
- Data Normalizer: Unified data format across exchanges
- Price Cache: In-memory cache with TTL

---

### 2. Arbitrage Engine Module
**Purpose**: Detect arbitrage opportunities across all strategies

```
┌─────────────────────────────────────────────────────────────┐
│                     ARBITRAGE ENGINE                         │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  ┌─────────────────────────────────────────────────────┐   │
│  │              Opportunity Detector                    │   │
│  ├─────────────────────────────────────────────────────┤   │
│  │  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌────────┐ │   │
│  │  │Cross-Exch│ │Triangular│ │  DEX-CEX │ │Predict │ │   │
│  │  │ Detector │ │ Detector │ │ Detector │ │ Market │ │   │
│  │  └──────────┘ └──────────┘ └──────────┘ └────────┘ │   │
│  └─────────────────────────────────────────────────────┘   │
│                          │                                  │
│                          ▼                                  │
│                  ┌──────────────┐                           │
│                  │ Profitability│                           │
│                  │  Calculator  │                           │
│                  └──────┬───────┘                           │
│                         ▼                                   │
│                  ┌──────────────┐                           │
│                  │  Opportunity │                           │
│                  │    Queue     │                           │
│                  └──────────────┘                           │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

**Sub-components**:
- Cross-Exchange Detector: Price spreads between exchanges
- Triangular Detector: Three-way arbitrage paths
- DEX-CEX Detector: On-chain vs off-chain price gaps
- Prediction Market Detector: Polymarket inefficiencies
- Profitability Calculator: Net profit after fees/gas
- Opportunity Queue: Priority queue for execution

---

### 3. Trade Executor Module
**Purpose**: Execute trades with optimal timing and routing

```
┌─────────────────────────────────────────────────────────────┐
│                     TRADE EXECUTOR                           │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  ┌─────────────────────────────────────────────────────┐   │
│  │              Order Router                            │   │
│  ├─────────────────────────────────────────────────────┤   │
│  │  ┌──────────┐ ┌──────────┐ ┌──────────┐            │   │
│  │  │   CEX    │ │   DEX    │ │  Hybrid  │            │   │
│  │  │  Router  │ │  Router  │ │  Router  │            │   │
│  │  └──────────┘ └──────────┘ └──────────┘            │   │
│  └─────────────────────────────────────────────────────┘   │
│                          │                                  │
│         ┌────────────────┼────────────────┐                │
│         ▼                ▼                ▼                │
│  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐       │
│  │    Order     │ │   Position   │ │   Execution  │       │
│  │   Builder    │ │   Tracker    │ │   Reporter   │       │
│  └──────────────┘ └──────────────┘ └──────────────┘       │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

**Sub-components**:
- Order Router: Select optimal execution path
- CEX Router: Centralized exchange order management
- DEX Router: Smart contract interaction
- Hybrid Router: Coordinated CEX + DEX execution
- Order Builder: Construct optimal order parameters
- Position Tracker: Track open positions
- Execution Reporter: Log execution results

---

### 4. Risk Manager Module
**Purpose**: Enforce risk limits and protect capital

```
┌─────────────────────────────────────────────────────────────┐
│                      RISK MANAGER                            │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐      │
│  │   Position   │  │   Exposure   │  │   Circuit    │      │
│  │    Limits    │  │   Monitor    │  │   Breakers   │      │
│  └──────────────┘  └──────────────┘  └──────────────┘      │
│                                                              │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐      │
│  │   Drawdown   │  │  Correlation │  │   Slippage   │      │
│  │   Monitor    │  │   Tracker    │  │   Guard      │      │
│  └──────────────┘  └──────────────┘  └──────────────┘      │
│                                                              │
│                  ┌──────────────┐                           │
│                  │    Risk      │                           │
│                  │   Reporter   │                           │
│                  └──────────────┘                           │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

**Sub-components**:
- Position Limits: Max size per asset/exchange
- Exposure Monitor: Total capital at risk
- Circuit Breakers: Emergency stop conditions
- Drawdown Monitor: Track portfolio losses
- Correlation Tracker: Avoid correlated positions
- Slippage Guard: Reject high-slippage trades
- Risk Reporter: Risk metrics dashboard

---

### 5. Portfolio Manager Module
**Purpose**: Track balances and manage capital allocation

```
┌─────────────────────────────────────────────────────────────┐
│                    PORTFOLIO MANAGER                         │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐      │
│  │   Balance    │  │  Allocation  │  │  Rebalance   │      │
│  │   Tracker    │  │   Engine     │  │   Scheduler  │      │
│  └──────────────┘  └──────────────┘  └──────────────┘      │
│                                                              │
│  ┌──────────────┐  ┌──────────────┐                        │
│  │     P&L      │  │   Transfer   │                        │
│  │   Calculator │  │   Manager    │                        │
│  └──────────────┘  └──────────────┘                        │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

---

### 6. Exchange Adapters
**Purpose**: Unified interface to all exchanges/platforms

```
┌─────────────────────────────────────────────────────────────┐
│                   EXCHANGE ADAPTERS                          │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  ┌─────────────────────────────────────────────────────┐   │
│  │              Base Exchange Adapter                   │   │
│  │  - connect() / disconnect()                          │   │
│  │  - get_ticker() / get_orderbook()                   │   │
│  │  - place_order() / cancel_order()                   │   │
│  │  - get_balance() / get_positions()                  │   │
│  └─────────────────────────────────────────────────────┘   │
│                          │                                  │
│         ┌────────────────┼────────────────┐                │
│         ▼                ▼                ▼                │
│  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐       │
│  │     CEX      │ │     DEX      │ │  Prediction  │       │
│  │   Adapters   │ │   Adapters   │ │   Adapters   │       │
│  └──────────────┘ └──────────────┘ └──────────────┘       │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

---

## 🔄 Data Flow

### Price Update Flow
```
Exchange WebSocket → Data Collector → Price Cache → Arbitrage Engine
                                                          │
                                                          ▼
                                              Opportunity Detected
                                                          │
                                                          ▼
                                                Risk Manager (Validate)
                                                          │
                                                          ▼
                                                Trade Executor (Execute)
                                                          │
                                                          ▼
                                              Portfolio Manager (Update)
```

### Order Execution Flow
```
┌────────────────────────────────────────────────────────────────────┐
│                        ORDER EXECUTION FLOW                         │
├────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  1. Opportunity     2. Risk Check      3. Build Orders             │
│  ┌──────────┐      ┌──────────┐       ┌──────────┐                │
│  │ Arb Opp  │ ───▶ │  Risk    │ ───▶  │  Order   │                │
│  │ Detected │      │  Approve │       │  Builder │                │
│  └──────────┘      └──────────┘       └──────────┘                │
│                                              │                      │
│  ┌───────────────────────────────────────────┘                     │
│  │                                                                  │
│  │  4. Execute (Parallel)                                          │
│  │  ┌──────────────────────────────────────────────┐              │
│  │  │  ┌──────────┐    ┌──────────┐               │              │
│  │  │  │  Buy     │    │  Sell    │               │              │
│  │  │  │ Exchange │    │ Exchange │               │              │
│  │  │  │    A     │    │    B     │               │              │
│  │  │  └──────────┘    └──────────┘               │              │
│  │  └──────────────────────────────────────────────┘              │
│  │                          │                                      │
│  │  5. Confirm             ▼                                      │
│  │  ┌──────────────────────────────────────────────┐              │
│  │  │  ┌──────────┐    ┌──────────┐    ┌────────┐ │              │
│  │  │  │ Confirm  │    │  Update  │    │  Log   │ │              │
│  │  │  │  Fills   │───▶│ Portfolio│───▶│ Result │ │              │
│  │  │  └──────────┘    └──────────┘    └────────┘ │              │
│  │  └──────────────────────────────────────────────┘              │
│  │                                                                  │
│                                                                     │
└────────────────────────────────────────────────────────────────────┘
```

---

## 🛠️ Technology Stack

### Core Technologies
| Component | Technology | Rationale |
|-----------|------------|-----------|
| Language | Python 3.11+ | Async support, ecosystem |
| Async Runtime | asyncio + uvloop | High-performance async |
| Message Bus | Redis Pub/Sub | Fast, lightweight |
| Cache | Redis | Sub-ms latency |
| Database | PostgreSQL + TimescaleDB | Time-series data |
| Web Framework | FastAPI | Async, fast, typed |

### Exchange Integration
| Type | Libraries |
|------|-----------|
| CEX APIs | ccxt, binance-connector, coinbase-advanced-py |
| DEX Integration | web3.py, solana-py, sui-sdk |
| Blockchain | ethers, solders |

### Infrastructure
| Component | Technology |
|-----------|------------|
| Containerization | Docker |
| Orchestration | Docker Compose (dev), Kubernetes (prod) |
| CI/CD | GitHub Actions |
| Monitoring | Prometheus + Grafana |
| Logging | Structured logging + ELK stack |
| Secrets | HashiCorp Vault / AWS Secrets Manager |

### Data Processing
| Component | Technology |
|-----------|------------|
| Numerical | NumPy, Pandas |
| Analysis | SciPy, statsmodels |
| ML (optional) | scikit-learn, PyTorch |

---

## 📁 Project Structure

```
arbitrage-bot/
├── src/
│   ├── arbitrage_bot/
│   │   ├── __init__.py
│   │   ├── main.py                 # Entry point
│   │   ├── config/
│   │   │   ├── __init__.py
│   │   │   ├── settings.py         # Configuration management
│   │   │   └── exchanges.py        # Exchange configurations
│   │   ├── core/
│   │   │   ├── __init__.py
│   │   │   ├── types.py            # Core type definitions
│   │   │   ├── events.py           # Event system
│   │   │   └── exceptions.py       # Custom exceptions
│   │   ├── collectors/
│   │   │   ├── __init__.py
│   │   │   ├── base.py             # Base collector
│   │   │   ├── cex_collector.py    # CEX data collector
│   │   │   ├── dex_collector.py    # DEX data collector
│   │   │   └── prediction_collector.py
│   │   ├── engine/
│   │   │   ├── __init__.py
│   │   │   ├── arbitrage_engine.py # Main engine
│   │   │   ├── detectors/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── cross_exchange.py
│   │   │   │   ├── triangular.py
│   │   │   │   ├── dex_cex.py
│   │   │   │   └── prediction_market.py
│   │   │   └── calculator.py       # Profit calculator
│   │   ├── executor/
│   │   │   ├── __init__.py
│   │   │   ├── trade_executor.py   # Main executor
│   │   │   ├── order_builder.py    # Order construction
│   │   │   └── routers/
│   │   │       ├── __init__.py
│   │   │       ├── cex_router.py
│   │   │       └── dex_router.py
│   │   ├── risk/
│   │   │   ├── __init__.py
│   │   │   ├── risk_manager.py     # Risk management
│   │   │   ├── limits.py           # Position limits
│   │   │   └── circuit_breaker.py  # Emergency stops
│   │   ├── portfolio/
│   │   │   ├── __init__.py
│   │   │   ├── portfolio_manager.py
│   │   │   └── balance_tracker.py
│   │   ├── adapters/
│   │   │   ├── __init__.py
│   │   │   ├── base.py             # Base adapter
│   │   │   ├── cex/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── binance.py
│   │   │   │   ├── coinbase.py
│   │   │   │   └── kraken.py
│   │   │   ├── dex/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── uniswap.py
│   │   │   │   └── raydium.py
│   │   │   └── prediction/
│   │   │       ├── __init__.py
│   │   │       └── polymarket.py
│   │   ├── monitoring/
│   │   │   ├── __init__.py
│   │   │   ├── metrics.py          # Prometheus metrics
│   │   │   └── alerts.py           # Alert system
│   │   └── utils/
│   │       ├── __init__.py
│   │       ├── logging.py          # Logging setup
│   │       └── helpers.py          # Utility functions
│   └── tests/
│       ├── __init__.py
│       ├── conftest.py
│       ├── unit/
│       ├── integration/
│       └── simulation/
├── scripts/
│   ├── run_simulation.py
│   └── backtest.py
├── config/
│   ├── default.yaml
│   ├── development.yaml
│   └── production.yaml
├── docker/
│   ├── Dockerfile
│   └── docker-compose.yml
├── docs/
├── pyproject.toml
├── requirements.txt
└── README.md
```

---

## 🔒 Security Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                   SECURITY LAYERS                            │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  Layer 1: Network Security                                  │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  - VPN / Private Network                             │   │
│  │  - Firewall rules (allowlist IPs)                   │   │
│  │  - TLS 1.3 for all connections                      │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                              │
│  Layer 2: Authentication & Secrets                          │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  - API keys in secure vault                          │   │
│  │  - Private keys HSM-protected                        │   │
│  │  - Key rotation schedule                             │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                              │
│  Layer 3: Application Security                              │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  - Input validation                                  │   │
│  │  - Rate limiting                                     │   │
│  │  - Audit logging                                     │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

---

## 📊 Scalability Considerations

### Horizontal Scaling
- **Data Collectors**: Multiple instances per exchange
- **Arbitrage Engine**: Partitioned by strategy type
- **Executors**: Pool of workers with load balancing

### Vertical Scaling
- **CPU**: Async I/O minimizes CPU bottlenecks
- **Memory**: Redis cluster for distributed caching
- **Network**: Co-located servers near exchange datacenters

### Performance Targets
| Metric | Target |
|--------|--------|
| Price Update Latency | <10ms |
| Opportunity Detection | <5ms |
| Order Placement (CEX) | <50ms |
| Order Placement (DEX) | <2 blocks |
| System Throughput | 10,000 price updates/sec |

---

## Next Steps
→ Proceed to **Stage 3: Functional & Technical Specifications**
