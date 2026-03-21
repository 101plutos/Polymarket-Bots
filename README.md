# Agentic Fund Platform

> **Full-stack fund in a box** — an agentic platform that runs a continuous research → risk → execution loop end-to-end, with 1-2 humans supervising, not 10 analysts on terminals.

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                     DATA INGESTION LAYER                         │
│  Market Data (yfinance) │ News (RSS/NewsAPI) │ Alt Data (FRED)  │
└───────────────────────────────┬─────────────────────────────────┘
                                │
┌───────────────────────────────▼─────────────────────────────────┐
│               SPECIALIZED RESEARCH AGENTS (claude-opus-4-6)      │
│  ┌──────────┐  ┌─────────┐  ┌───────────────┐  ┌────────────┐  │
│  │  Macro   │  │ Factor  │  │Microstructure │  │  Alt Data  │  │
│  │  Agent   │  │  Agent  │  │    Agent      │  │   Agent    │  │
│  └────┬─────┘  └────┬────┘  └──────┬────────┘  └─────┬──────┘  │
└───────┼─────────────┼──────────────┼───────────────────┼────────┘
        └─────────────┴──────────────┴───────────────────┘
                                │
                    ┌───────────▼──────────┐
                    │    ORCHESTRATOR       │
                    │  Signal Synthesis     │
                    │  (CIO-level Claude)   │
                    └───────────┬──────────┘
                                │
                    ┌───────────▼──────────┐
                    │    RISK GUARDRAILS    │
                    │  Position Sizing      │
                    │  Portfolio VaR        │
                    │  Hard Limits          │
                    └───────────┬──────────┘
                                │
                    ┌───────────▼──────────┐
                    │   EXECUTION ENGINE    │
                    │  Paper | Robinhood    │
                    │  IBKR  | (extensible) │
                    └───────────┬──────────┘
                                │
                    ┌───────────▼──────────┐
                    │  COMPLIANCE TRAIL     │
                    │  IC Memo Generator    │
                    │  Audit Log (JSONL+DB) │
                    └──────────────────────┘
```

## Features

### Specialized Claude Agents (claude-opus-4-6 + Adaptive Thinking)
| Agent | Role |
|-------|------|
| **Macro** | Monetary policy, economic cycles, thematic megatrends |
| **Factor** | Momentum, value, quality, sentiment scoring |
| **Microstructure** | Technical analysis, entry timing, key levels |
| **Alt Data** | Macro regime, fear/greed, sector rotation signals |

All agents run **concurrently** using Claude claude-opus-4-6 with adaptive thinking and structured tool-use loops that produce auditable `emit_signal` outputs.

### Data Ingestion
- **Market data**: yfinance (real-time quotes + full OHLCV history)
- **News & sentiment**: Yahoo Finance RSS + optional NewsAPI, rule-based scoring
- **Macro**: FRED (Fed funds rate, CPI, VIX, yield curve, credit spreads, GDP)
- **Sector flows**: 11 SPDR sector ETFs with 1M and 5D returns
- **Fear & Greed**: Synthetic index from VIX + yield curve + credit spread

### Risk Management
- **Position sizing**: Fractional Kelly (¼ Kelly) × conviction scoring
- **Volatility targeting**: Size positions to target daily contribution
- **Hard guardrails**: Max position (10%), max sector (30%), max VaR (2%), min cash (5%)
- **Portfolio VaR**: Historical simulation with correlation analysis

### Broker Integration
| Broker | Status |
|--------|--------|
| **Paper** | Full simulation with slippage, persistent state |
| **Robinhood** | Adapter ready (requires `robin_stocks`) |
| **IBKR** | Adapter ready (requires `ib_insync` + TWS/Gateway) |

### Compliance & Audit Trail
- **IC Memos**: Auto-generated Investment Committee memos per research cycle (Claude-written, saved as Markdown + DB)
- **Audit Log**: Immutable append-only JSONL file + SQLite DB for every action
- **Trade attribution**: Every order traced back to which agents drove it

### Backtesting Engine
- **Vectorized** simulation over any date range
- **Built-in strategies**: Momentum (12-1M), Mean Reversion, Trend Following, Equal Weight
- **Full metrics**: CAGR, Sharpe, Sortino, Max Drawdown, Calmar, Alpha, Beta, IR
- **Transaction costs**: Commission + slippage modeling

### FastAPI Dashboard & REST API
- Real-time HTML dashboard with live portfolio, macro, and audit views
- Full REST API: portfolio, positions, risk, market data, news, backtest, audit
- Swagger UI at `/docs`

## Quick Start

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure environment
```bash
cp .env.example .env
# Edit .env and add your ANTHROPIC_API_KEY
```

### 3. Start the dashboard
```bash
python main.py serve
# Open http://localhost:8000
```

### 4. Run a research cycle
```bash
python main.py cycle
```

### 5. Continuous operation (every 30 minutes)
```bash
python main.py cycle --watch
```

### 6. View portfolio
```bash
python main.py portfolio
```

### 7. Run a backtest
```bash
python main.py backtest --symbols=AAPL,MSFT,GOOGL,NVDA,AMZN --start=2020-01-01 --end=2024-12-31 --strategy=momentum
```

### 8. View audit trail
```bash
python main.py audit
```

## API Reference

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/` | Interactive dashboard |
| `GET` | `/health` | Health check |
| `POST` | `/cycle/run` | Trigger research cycle |
| `GET` | `/portfolio/summary` | Portfolio NAV, P&L |
| `GET` | `/portfolio/positions` | All open positions |
| `GET` | `/portfolio/risk` | VaR, concentration metrics |
| `GET` | `/market/snapshot/{symbol}` | Quote + fundamentals |
| `GET` | `/market/watchlist` | All watchlist quotes |
| `GET` | `/market/technicals/{symbol}` | RSI, SMA, Bollinger Bands |
| `GET` | `/macro/indicators` | FRED macro data |
| `GET` | `/macro/fear-greed` | Fear & Greed index |
| `GET` | `/macro/sectors` | Sector ETF performance |
| `GET` | `/news/sentiment` | News sentiment per symbol |
| `GET` | `/audit/trail` | Recent audit events |
| `GET` | `/memos/list` | IC memo files |
| `POST` | `/backtest/run` | Historical backtest |

## Project Structure

```
fund_platform/
├── core/           # Config, database models, logging
├── data/ingestion/ # Market data, news, alt data ingesters
├── agents/         # Claude agent implementations
│   ├── base.py        # Base agent with tool-use loop
│   ├── macro.py       # Macro strategy agent
│   ├── factor.py      # Quantitative factor agent
│   ├── microstructure.py  # Technical analysis agent
│   ├── alt_data_agent.py  # Alternative data agent
│   └── orchestrator.py    # Master coordinator
├── risk/           # Position sizing, VaR, guardrails
├── execution/      # Trade plans, broker adapters
│   └── brokers/    # Paper, Robinhood, IBKR
├── compliance/     # Audit logger, IC memo generator
├── backtest/       # Vectorized backtest engine
└── api/            # FastAPI dashboard + REST endpoints
```

## Live Broker Setup

### Robinhood
```bash
pip install robin_stocks
# Set BROKER=robinhood, ROBINHOOD_USERNAME, ROBINHOOD_PASSWORD in .env
```

### Interactive Brokers
```bash
pip install ib_insync
# Requires TWS or IB Gateway running
# Set BROKER=ibkr, IBKR_HOST, IBKR_PORT, IBKR_CLIENT_ID in .env
```

## Security Notes

- **Never commit** your `.env` file (it's in `.gitignore`)
- Paper broker is the **safe default** — set `BROKER=paper`
- All live broker orders require the risk guardrails to pass first
- The platform is designed for **supervised operation**: humans review IC memos and can intervene

## License

MIT
