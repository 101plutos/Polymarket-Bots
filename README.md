# Algorithmic Arbitrage Bot

This project is an algorithmic trading bot designed for arbitrage opportunities across cryptocurrencies (CEX & DEX) and prediction markets (Polymarket).

## Development Framework

The project follows a 10-stage development framework. Documentation for each stage is available in the `docs/` directory:

- [Stage 1: Define Scope and Strategy](docs/stage1_scope_strategy.md)
- [Stage 2: System Architecture Design](docs/stage2_architecture.md)
- [Stage 3: Functional & Technical Specifications](docs/stage3_specs.md)
- [Stage 4: Development Roadmap](docs/stage4_roadmap.md)
- [Stage 5: Code Planning and Prototyping](docs/stage5_code_plan.md)
- [Stage 6: Simulated Run & Testing Framework](docs/stage6_testing.md)
- [Stage 7: Risk, Security, and Monitoring Systems](docs/stage7_risk_security.md)
- [Stage 8: Deployment and Automation Planning](docs/stage8_deployment.md)
- [Stage 9: Optimization & Scaling](docs/stage9_optimization.md)
- [Stage 10: Continuous Learning & Feedback Loop](docs/stage10_feedback.md)

## Project Structure

```
/workspace/
├── docs/                 # Documentation for each stage
├── src/
│   ├── collectors/       # Data ingestion (CEX, DEX, Prediction Markets)
│   ├── strategies/       # Arbitrage logic
│   ├── risk/             # Risk management
│   ├── executors/        # Trade execution
│   └── utils/            # Shared types and logging
├── tests/                # Unit and integration tests
```

## Getting Started

1. **Install Dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Run the Bot (Simulation):**
   ```bash
   python src/main.py --mode simulation
   ```
