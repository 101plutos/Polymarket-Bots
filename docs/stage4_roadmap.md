# Stage 4: Development Roadmap

## Phase 1: MVP (Minimum Viable Product)
**Goal:** Functional Cross-Exchange Arbitrage on 2 CEXs (e.g., Binance & Kraken) for 1 asset (SOL).
- [ ] Setup Project Structure & Git.
- [ ] **Data Collector:** Implement `ccxt` WebSocket watcher for 2 exchanges.
- [ ] **Strategy:** Implement simple Cross-Exchange spread detector.
- [ ] **Executor:** Implement paper-trading (logging trades without executing).
- [ ] **Testing:** Run simulation on 1 hour of live data.

## Phase 2: Live CEX Trading
**Goal:** Execute real trades with small capital on CEXs.
- [ ] **Executor:** Implement real API execution with `ccxt`.
- [ ] **Risk:** Add balance checks and max trade size limits.
- [ ] **secrets:** Secure API key management (.env / Vault).
- [ ] **Ops:** Deploy to a cloud instance (AWS/DigitalOcean) with `systemd` or Docker.

## Phase 3: DEX Integration (Solana)
**Goal:** Expand arbitrage to include Raydium (Solana).
- [ ] **Data:** Integrate Solana RPC/WebSocket for Raydium pools.
- [ ] **Executor:** Implement Solana transaction builder and signer.
- [ ] **Strategy:** Adapt logic for AMM pricing (slippage calculation based on K=X*Y).

## Phase 4: Prediction Markets (Polymarket)
**Goal:** Arbitrage on Polymarket (Polygon).
- [ ] **Data:** Connect to Polymarket CLOB (Central Limit Order Book) API.
- [ ] **Strategy:** Implement "Yes+No < 1" strategy.
- [ ] **Executor:** Integrate Polygon (EVM) transaction signing.

## Phase 5: Optimization & Scaling
**Goal:** Reduce latency and increase throughput.
- [ ] **Perf:** Profile Python code, optimize hot paths.
- [ ] **Infra:** Move to co-located servers if needed.
- [ ] **Risk:** Implement complex portfolio rebalancing scripts.
