# Algorithmic Arbitrage Trading Bot

A comprehensive algorithmic trading system for detecting and executing arbitrage opportunities across cryptocurrency exchanges and prediction markets.

## Features

- **Multi-Strategy Support**
  - Cross-exchange arbitrage (CEX-CEX)
  - DEX-CEX arbitrage
  - Triangular arbitrage
  - Statistical arbitrage
  - Prediction market arbitrage

- **Risk Management**
  - Position limits and exposure controls
  - Daily loss limits and drawdown protection
  - Circuit breaker for automated trading halt
  - Real-time risk monitoring

- **High Performance**
  - Asynchronous architecture with asyncio
  - Optimized data structures for fast detection
  - Sub-millisecond opportunity detection
  - Parallel execution support

- **Monitoring & Observability**
  - Prometheus metrics
  - Grafana dashboards
  - Structured logging
  - Health checks

## Project Structure

```
arbitrage-bot/
├── src/
│   └── arbitrage_bot/
│       ├── __init__.py
│       ├── main.py              # Entry point
│       ├── config/              # Configuration
│       ├── core/                # Core types & exceptions
│       ├── collectors/          # Exchange data collectors
│       ├── engine/              # Arbitrage detection
│       ├── executor/            # Trade execution
│       ├── risk/                # Risk management
│       ├── monitoring/          # Metrics & health
│       └── learning/            # ML optimization
├── tests/
│   ├── unit/
│   └── integration/
├── docs/                        # Documentation
├── config/                      # Configuration files
├── scripts/                     # Utility scripts
└── k8s/                         # Kubernetes manifests
```

## Quick Start

### Prerequisites

- Python 3.11+
- Docker and Docker Compose
- Redis
- PostgreSQL (optional, for persistence)

### Installation

1. Clone the repository:
```bash
git clone <repository-url>
cd arbitrage-bot
```

2. Create a virtual environment:
```bash
python -m venv venv
source venv/bin/activate  # Linux/Mac
# or
.\venv\Scripts\activate  # Windows
```

3. Install dependencies:
```bash
pip install -r requirements.txt
```

4. Set up environment variables:
```bash
cp .env.example .env
# Edit .env with your API keys
```

### Running with Docker

```bash
# Start all services
docker-compose up -d

# View logs
docker-compose logs -f arbitrage-bot

# Stop services
docker-compose down
```

### Running Locally

```bash
# Set environment variables
export CONFIG_PATH=config/default.yaml
export PAPER_TRADING=true

# Run the bot
python -m arbitrage_bot.main
```

## Configuration

Configuration is managed through YAML files and environment variables. See `config/default.yaml` for all options.

### Key Configuration Options

```yaml
trading:
  paper_trading: true          # Enable paper trading mode
  initial_capital: 10000       # Starting capital in USD
  enabled_strategies:
    - cross_exchange           # Enable cross-exchange strategy

risk:
  max_daily_loss: 1000         # Maximum daily loss
  max_drawdown_pct: 0.05       # Maximum drawdown (5%)
  max_single_trade: 5000       # Maximum single trade size
```

### Exchange Configuration

Set exchange API keys via environment variables:

```bash
export ARB_BOT_BINANCE_API_KEY=your_api_key
export ARB_BOT_BINANCE_API_SECRET=your_api_secret
```

## Testing

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=src/arbitrage_bot --cov-report=html

# Run specific test file
pytest tests/unit/test_types.py -v
```

## Architecture

The system follows a modular architecture with clear separation of concerns:

1. **Data Collection Layer**: Collects real-time price data from exchanges via WebSocket
2. **Detection Engine**: Analyzes prices to find arbitrage opportunities
3. **Risk Manager**: Validates opportunities against risk limits
4. **Execution Engine**: Executes approved opportunities
5. **Monitoring**: Tracks metrics and system health

### Data Flow

```
Exchange WebSocket → Collector → Engine → Risk Manager → Executor
                          ↓
                    Opportunity
                          ↓
                    Validation → Approved/Rejected
                          ↓
                    Execution
                          ↓
                    P&L Update
```

## Documentation

Detailed documentation is available in the `docs/` folder:

- [01 - Scope and Strategy](docs/01_scope_and_strategy.md)
- [02 - System Architecture](docs/02_system_architecture.md)
- [03 - Functional Specifications](docs/03_functional_specifications.md)
- [04 - Development Roadmap](docs/04_development_roadmap.md)
- [05 - Code Planning](docs/05_code_planning.md)
- [06 - Testing Framework](docs/06_testing_framework.md)
- [07 - Risk, Security & Monitoring](docs/07_risk_security_monitoring.md)
- [08 - Deployment & Automation](docs/08_deployment_automation.md)
- [09 - Optimization & Scaling](docs/09_optimization_scaling.md)
- [10 - Continuous Learning](docs/10_continuous_learning.md)

## API Endpoints

- `GET /health/live` - Liveness probe
- `GET /health/ready` - Readiness probe
- `GET /metrics` - Prometheus metrics

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Run tests and linting
5. Submit a pull request

## License

MIT License - see LICENSE file for details.

## Disclaimer

This software is for educational purposes only. Cryptocurrency trading involves substantial risk of loss. Use at your own risk. Always test thoroughly with paper trading before using real funds.
