# Stage 7: Risk, Security, and Monitoring Systems

## Risk Management Framework

### 1. Operational Risk Checks (Pre-Trade)
The `RiskManager` module must enforce:
- **Max Trade Size:** Never risk more than X% of portfolio on one trade.
- **Minimum Profitability:** `(Estimated Profit - Fees) > $0.50` (or minimal threshold).
- **Daily Loss Limit:** If loss > 5% in 24h, halt all trading (Circuit Breaker).
- **Spread Thresholds:** Don't trade if spread is suspicious (e.g., > 50% might be a glitch or bad data).

### 2. Security

#### API Key Management
- **Environment Variables:** NEVER store keys in code. Use `.env` file (added to `.gitignore`).
- **Permissions:** API keys should have "Trade" permission enabled but "Withdrawal" permission DISABLED.
- **IP Whitelisting:** Restrict API key usage to the bot's server IP address.

#### Wallet Security (DEX)
- **Private Keys:** Encrypt private keys at rest (e.g., using `ansible-vault` or AWS Secrets Manager).
- **Approvals:** Revoke infinite token approvals periodically.

### 3. Monitoring & Alerting

#### System Health
- **Heartbeat:** Log "I am alive" every minute.
- **Watchdog:** External script/service (e.g., UptimeRobot) checking an endpoint or log file timestamp.

#### Alerts
- **Channels:** Discord Webhooks / Telegram Bot / Email.
- **Triggers:**
    - High Profit Trade Execution (> 1%).
    - Execution Failure.
    - Low Balance Warning.
    - Crash / Exception.

#### Logging
- **Trade Log:** CSV/Database of every executed trade.
- **Error Log:** Stack traces for debugging.
