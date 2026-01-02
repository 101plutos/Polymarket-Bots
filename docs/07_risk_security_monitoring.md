# Stage 7: Risk, Security, and Monitoring Systems

## Overview

This document details the risk management, security protocols, and monitoring infrastructure for the arbitrage bot. These systems are critical for protecting capital, ensuring operational stability, and maintaining regulatory compliance.

---

## 1. Risk Management Framework

### 1.1 Risk Categories

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           RISK TAXONOMY                                      │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  ┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐              │
│  │  Market Risk    │  │ Execution Risk  │  │ Operational     │              │
│  ├─────────────────┤  ├─────────────────┤  │      Risk       │              │
│  │ • Price slippage│  │ • Latency       │  ├─────────────────┤              │
│  │ • Volatility    │  │ • Partial fills │  │ • System failure│              │
│  │ • Liquidity     │  │ • Rejections    │  │ • Network issues│              │
│  │ • Correlation   │  │ • API errors    │  │ • Data errors   │              │
│  └─────────────────┘  └─────────────────┘  └─────────────────┘              │
│                                                                              │
│  ┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐              │
│  │ Counterparty    │  │  Regulatory     │  │   Technical     │              │
│  │     Risk        │  │     Risk        │  │     Risk        │              │
│  ├─────────────────┤  ├─────────────────┤  ├─────────────────┤              │
│  │ • Exchange hack │  │ • Compliance    │  │ • Smart contract│              │
│  │ • Withdrawal    │  │ • Reporting     │  │ • Oracle failure│              │
│  │ • Insolvency    │  │ • Tax           │  │ • Bridge risk   │              │
│  └─────────────────┘  └─────────────────┘  └─────────────────┘              │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
```

### 1.2 Risk Manager Implementation

```python
# src/arbitrage_bot/risk/manager.py

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Dict, List, Optional, Callable
from datetime import datetime, timedelta
import asyncio


class RiskLevel(Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class CircuitBreakerState(Enum):
    CLOSED = "closed"      # Normal operation
    OPEN = "open"          # Trading halted
    HALF_OPEN = "half_open"  # Testing recovery


@dataclass
class RiskLimits:
    """Risk limits configuration"""
    # Position limits
    max_position_size: Decimal = Decimal("10000")      # Per asset
    max_total_exposure: Decimal = Decimal("100000")    # Total portfolio
    max_single_trade: Decimal = Decimal("5000")        # Per trade
    
    # Loss limits
    max_daily_loss: Decimal = Decimal("1000")          # Daily stop loss
    max_drawdown_pct: Decimal = Decimal("0.05")        # 5% max drawdown
    max_consecutive_losses: int = 5
    
    # Execution limits
    max_slippage_pct: Decimal = Decimal("0.005")       # 0.5% max slippage
    min_profit_threshold: Decimal = Decimal("0.001")   # 0.1% minimum profit
    max_execution_time_ms: int = 5000
    
    # Rate limits
    max_trades_per_minute: int = 10
    max_trades_per_hour: int = 100
    max_api_calls_per_second: int = 10
    
    # Concentration limits
    max_exchange_concentration: Decimal = Decimal("0.4")  # 40% per exchange
    max_asset_concentration: Decimal = Decimal("0.3")     # 30% per asset


@dataclass
class RiskMetrics:
    """Current risk metrics"""
    total_exposure: Decimal = Decimal("0")
    daily_pnl: Decimal = Decimal("0")
    current_drawdown: Decimal = Decimal("0")
    peak_equity: Decimal = Decimal("0")
    consecutive_losses: int = 0
    trades_last_minute: int = 0
    trades_last_hour: int = 0
    active_positions: Dict[str, Decimal] = field(default_factory=dict)
    exchange_exposure: Dict[str, Decimal] = field(default_factory=dict)
    var_95: Decimal = Decimal("0")          # Value at Risk (95%)
    var_99: Decimal = Decimal("0")          # Value at Risk (99%)
    sharpe_ratio: float = 0.0
    sortino_ratio: float = 0.0


@dataclass
class CircuitBreaker:
    """Circuit breaker for trading halt"""
    state: CircuitBreakerState = CircuitBreakerState.CLOSED
    failure_count: int = 0
    failure_threshold: int = 5
    recovery_timeout: int = 300  # seconds
    last_failure_time: Optional[datetime] = None
    half_open_success_count: int = 0
    half_open_threshold: int = 3


class RiskManager:
    """Central risk management system"""
    
    def __init__(
        self,
        limits: RiskLimits,
        initial_capital: Decimal
    ):
        self.limits = limits
        self.initial_capital = initial_capital
        self.metrics = RiskMetrics(peak_equity=initial_capital)
        self.circuit_breaker = CircuitBreaker()
        self._trade_history: List[Dict] = []
        self._alert_callbacks: List[Callable] = []
        self._lock = asyncio.Lock()
    
    async def validate_opportunity(
        self,
        opportunity: 'ArbitrageOpportunity'
    ) -> tuple[bool, str]:
        """
        Validate if an arbitrage opportunity should be executed.
        Returns (is_valid, reason)
        """
        async with self._lock:
            # Check circuit breaker
            if self.circuit_breaker.state == CircuitBreakerState.OPEN:
                return False, "Circuit breaker is OPEN"
            
            # Check daily loss limit
            if self.metrics.daily_pnl <= -self.limits.max_daily_loss:
                return False, "Daily loss limit reached"
            
            # Check drawdown limit
            if self.metrics.current_drawdown >= self.limits.max_drawdown_pct:
                return False, f"Max drawdown {self.limits.max_drawdown_pct}% reached"
            
            # Check position size
            if opportunity.required_capital > self.limits.max_single_trade:
                return False, f"Trade size {opportunity.required_capital} exceeds limit"
            
            # Check total exposure
            new_exposure = self.metrics.total_exposure + opportunity.required_capital
            if new_exposure > self.limits.max_total_exposure:
                return False, "Would exceed total exposure limit"
            
            # Check profit threshold
            if opportunity.net_profit_pct < self.limits.min_profit_threshold:
                return False, f"Profit {opportunity.net_profit_pct}% below threshold"
            
            # Check rate limits
            if self.metrics.trades_last_minute >= self.limits.max_trades_per_minute:
                return False, "Rate limit: too many trades per minute"
            
            if self.metrics.trades_last_hour >= self.limits.max_trades_per_hour:
                return False, "Rate limit: too many trades per hour"
            
            # Check consecutive losses
            if self.metrics.consecutive_losses >= self.limits.max_consecutive_losses:
                return False, f"Consecutive losses ({self.metrics.consecutive_losses}) limit reached"
            
            # Check exchange concentration
            for leg in opportunity.legs:
                exchange = leg.exchange
                leg_value = leg.amount * leg.expected_price
                current_exposure = self.metrics.exchange_exposure.get(exchange, Decimal("0"))
                new_exchange_exposure = (current_exposure + leg_value) / self.initial_capital
                
                if new_exchange_exposure > self.limits.max_exchange_concentration:
                    return False, f"Would exceed {exchange} concentration limit"
            
            return True, "Approved"
    
    async def validate_execution(
        self,
        opportunity: 'ArbitrageOpportunity',
        execution_result: 'ExecutionResult'
    ) -> tuple[bool, str]:
        """
        Validate execution result and check for anomalies.
        """
        # Check slippage
        for leg_result in execution_result.leg_results:
            expected_price = None
            for leg in opportunity.legs:
                if leg.exchange == leg_result.exchange:
                    expected_price = leg.expected_price
                    break
            
            if expected_price:
                slippage = abs(leg_result.filled_price - expected_price) / expected_price
                if slippage > self.limits.max_slippage_pct:
                    await self._record_failure("high_slippage")
                    return False, f"Slippage {slippage:.4f} exceeds limit"
        
        # Check execution time
        execution_time = execution_result.completed_at - execution_result.started_at
        if execution_time > self.limits.max_execution_time_ms:
            await self._record_failure("slow_execution")
            return False, f"Execution time {execution_time}ms exceeds limit"
        
        return True, "Execution validated"
    
    async def update_metrics(
        self,
        trade_result: 'TradeResult'
    ) -> None:
        """Update risk metrics after a trade"""
        async with self._lock:
            # Update PnL
            self.metrics.daily_pnl += trade_result.realized_pnl
            
            # Update peak equity and drawdown
            current_equity = self.initial_capital + self.metrics.daily_pnl
            if current_equity > self.metrics.peak_equity:
                self.metrics.peak_equity = current_equity
            
            self.metrics.current_drawdown = (
                (self.metrics.peak_equity - current_equity) / self.metrics.peak_equity
            )
            
            # Update consecutive losses
            if trade_result.realized_pnl < 0:
                self.metrics.consecutive_losses += 1
            else:
                self.metrics.consecutive_losses = 0
            
            # Update trade counters
            self._trade_history.append({
                "timestamp": datetime.now(),
                "pnl": trade_result.realized_pnl
            })
            self._update_trade_counters()
            
            # Update exposure
            self._update_exposure(trade_result)
            
            # Check for alerts
            await self._check_alerts()
    
    def _update_trade_counters(self) -> None:
        """Update trades per minute/hour counters"""
        now = datetime.now()
        minute_ago = now - timedelta(minutes=1)
        hour_ago = now - timedelta(hours=1)
        
        self.metrics.trades_last_minute = sum(
            1 for t in self._trade_history 
            if t["timestamp"] > minute_ago
        )
        self.metrics.trades_last_hour = sum(
            1 for t in self._trade_history 
            if t["timestamp"] > hour_ago
        )
        
        # Cleanup old history
        day_ago = now - timedelta(days=1)
        self._trade_history = [
            t for t in self._trade_history 
            if t["timestamp"] > day_ago
        ]
    
    def _update_exposure(self, trade_result: 'TradeResult') -> None:
        """Update exposure tracking"""
        # This would be more complex in production
        # tracking actual open positions
        pass
    
    async def _check_alerts(self) -> None:
        """Check and trigger risk alerts"""
        alerts = []
        
        # Drawdown warning
        if self.metrics.current_drawdown >= self.limits.max_drawdown_pct * Decimal("0.8"):
            alerts.append({
                "level": RiskLevel.HIGH,
                "type": "drawdown_warning",
                "message": f"Drawdown at {self.metrics.current_drawdown:.2%}"
            })
        
        # Daily loss warning
        if self.metrics.daily_pnl <= -self.limits.max_daily_loss * Decimal("0.8"):
            alerts.append({
                "level": RiskLevel.HIGH,
                "type": "daily_loss_warning",
                "message": f"Daily PnL at {self.metrics.daily_pnl}"
            })
        
        # Notify callbacks
        for alert in alerts:
            for callback in self._alert_callbacks:
                await callback(alert)
    
    async def _record_failure(self, failure_type: str) -> None:
        """Record a failure for circuit breaker"""
        self.circuit_breaker.failure_count += 1
        self.circuit_breaker.last_failure_time = datetime.now()
        
        if self.circuit_breaker.failure_count >= self.circuit_breaker.failure_threshold:
            self.circuit_breaker.state = CircuitBreakerState.OPEN
            await self._notify_circuit_breaker_open()
    
    async def _notify_circuit_breaker_open(self) -> None:
        """Notify that circuit breaker has opened"""
        for callback in self._alert_callbacks:
            await callback({
                "level": RiskLevel.CRITICAL,
                "type": "circuit_breaker_open",
                "message": "Trading halted due to repeated failures"
            })
    
    def on_alert(self, callback: Callable) -> None:
        """Register alert callback"""
        self._alert_callbacks.append(callback)
    
    async def reset_daily_metrics(self) -> None:
        """Reset daily metrics (called at end of trading day)"""
        async with self._lock:
            self.metrics.daily_pnl = Decimal("0")
            self.metrics.trades_last_minute = 0
            self.metrics.trades_last_hour = 0
            self._trade_history.clear()
```

### 1.3 Position Sizing Algorithm

```python
# src/arbitrage_bot/risk/position_sizing.py

from decimal import Decimal
from dataclasses import dataclass
from typing import Optional
import math


@dataclass
class PositionSizeResult:
    """Result of position sizing calculation"""
    recommended_size: Decimal
    max_allowed_size: Decimal
    kelly_fraction: float
    risk_adjusted_size: Decimal
    reasoning: str


class PositionSizer:
    """Calculates optimal position sizes"""
    
    def __init__(
        self,
        capital: Decimal,
        max_position_pct: Decimal = Decimal("0.1"),  # 10% max
        kelly_fraction: float = 0.25  # Quarter Kelly
    ):
        self.capital = capital
        self.max_position_pct = max_position_pct
        self.kelly_multiplier = kelly_fraction
    
    def calculate_size(
        self,
        opportunity: 'ArbitrageOpportunity',
        win_rate: float,
        avg_win: Decimal,
        avg_loss: Decimal,
        current_drawdown: Decimal = Decimal("0")
    ) -> PositionSizeResult:
        """
        Calculate optimal position size using modified Kelly Criterion
        with drawdown adjustment.
        """
        # Calculate Kelly fraction
        if avg_loss == 0:
            kelly = 0.0
        else:
            # b = avg_win / avg_loss (odds ratio)
            b = float(avg_win / avg_loss)
            # p = win rate, q = 1 - p
            p = win_rate
            q = 1 - p
            # Kelly: f* = (bp - q) / b
            kelly = max(0, (b * p - q) / b)
        
        # Apply Kelly fraction (quarter Kelly for conservative sizing)
        adjusted_kelly = kelly * self.kelly_multiplier
        
        # Calculate base position size
        kelly_size = self.capital * Decimal(str(adjusted_kelly))
        
        # Apply maximum position limit
        max_size = self.capital * self.max_position_pct
        
        # Adjust for current drawdown (reduce size during drawdowns)
        drawdown_multiplier = Decimal("1") - (current_drawdown * Decimal("2"))
        drawdown_multiplier = max(Decimal("0.25"), drawdown_multiplier)
        
        # Apply confidence adjustment
        confidence_multiplier = Decimal(str(opportunity.confidence))
        
        # Final risk-adjusted size
        risk_adjusted = min(kelly_size, max_size) * drawdown_multiplier * confidence_multiplier
        
        # Ensure minimum viable size
        min_size = Decimal("100")  # $100 minimum
        recommended = max(min_size, risk_adjusted)
        
        # Cap at opportunity's required capital
        recommended = min(recommended, opportunity.required_capital)
        
        return PositionSizeResult(
            recommended_size=recommended,
            max_allowed_size=max_size,
            kelly_fraction=adjusted_kelly,
            risk_adjusted_size=risk_adjusted,
            reasoning=f"Kelly={kelly:.4f}, Adjusted={adjusted_kelly:.4f}, "
                      f"DD_mult={drawdown_multiplier:.2f}, Conf={opportunity.confidence:.2f}"
        )
```

---

## 2. Security Framework

### 2.1 Security Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                          SECURITY LAYERS                                     │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  ┌─────────────────────────────────────────────────────────────────────┐    │
│  │                    APPLICATION SECURITY                              │    │
│  │  • Input validation    • Rate limiting    • Session management      │    │
│  └─────────────────────────────────────────────────────────────────────┘    │
│                                    │                                         │
│  ┌─────────────────────────────────────────────────────────────────────┐    │
│  │                    AUTHENTICATION & AUTHORIZATION                    │    │
│  │  • API key management  • Role-based access  • Multi-factor auth     │    │
│  └─────────────────────────────────────────────────────────────────────┘    │
│                                    │                                         │
│  ┌─────────────────────────────────────────────────────────────────────┐    │
│  │                    SECRETS MANAGEMENT                                │    │
│  │  • HashiCorp Vault    • AWS Secrets Manager  • Encrypted env vars   │    │
│  └─────────────────────────────────────────────────────────────────────┘    │
│                                    │                                         │
│  ┌─────────────────────────────────────────────────────────────────────┐    │
│  │                    NETWORK SECURITY                                  │    │
│  │  • TLS 1.3           • VPN/Private network   • Firewall rules       │    │
│  └─────────────────────────────────────────────────────────────────────┘    │
│                                    │                                         │
│  ┌─────────────────────────────────────────────────────────────────────┐    │
│  │                    INFRASTRUCTURE SECURITY                           │    │
│  │  • Container security • Host hardening      • Audit logging         │    │
│  └─────────────────────────────────────────────────────────────────────┘    │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
```

### 2.2 Secrets Manager Implementation

```python
# src/arbitrage_bot/security/secrets.py

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Dict, Optional
import os
import json
from pathlib import Path
from cryptography.fernet import Fernet
import base64
import hashlib


@dataclass
class APICredentials:
    """Exchange API credentials"""
    api_key: str
    api_secret: str
    passphrase: Optional[str] = None  # For some exchanges like Coinbase
    subaccount: Optional[str] = None


class SecretsProvider(ABC):
    """Abstract secrets provider"""
    
    @abstractmethod
    async def get_credentials(self, exchange: str) -> APICredentials:
        """Get API credentials for an exchange"""
        pass
    
    @abstractmethod
    async def get_secret(self, key: str) -> str:
        """Get a generic secret"""
        pass


class EnvironmentSecretsProvider(SecretsProvider):
    """Secrets from environment variables"""
    
    def __init__(self, prefix: str = "ARB_BOT"):
        self.prefix = prefix
    
    async def get_credentials(self, exchange: str) -> APICredentials:
        exchange_upper = exchange.upper()
        return APICredentials(
            api_key=os.environ[f"{self.prefix}_{exchange_upper}_API_KEY"],
            api_secret=os.environ[f"{self.prefix}_{exchange_upper}_API_SECRET"],
            passphrase=os.environ.get(f"{self.prefix}_{exchange_upper}_PASSPHRASE"),
            subaccount=os.environ.get(f"{self.prefix}_{exchange_upper}_SUBACCOUNT")
        )
    
    async def get_secret(self, key: str) -> str:
        return os.environ[f"{self.prefix}_{key.upper()}"]


class EncryptedFileSecretsProvider(SecretsProvider):
    """Secrets from encrypted file"""
    
    def __init__(self, file_path: Path, encryption_key: str):
        self.file_path = file_path
        # Derive Fernet key from password
        key = hashlib.sha256(encryption_key.encode()).digest()
        self.fernet = Fernet(base64.urlsafe_b64encode(key))
        self._secrets: Optional[Dict] = None
    
    async def _load_secrets(self) -> Dict:
        if self._secrets is None:
            with open(self.file_path, "rb") as f:
                encrypted_data = f.read()
            decrypted_data = self.fernet.decrypt(encrypted_data)
            self._secrets = json.loads(decrypted_data.decode())
        return self._secrets
    
    async def get_credentials(self, exchange: str) -> APICredentials:
        secrets = await self._load_secrets()
        creds = secrets["exchanges"][exchange]
        return APICredentials(
            api_key=creds["api_key"],
            api_secret=creds["api_secret"],
            passphrase=creds.get("passphrase"),
            subaccount=creds.get("subaccount")
        )
    
    async def get_secret(self, key: str) -> str:
        secrets = await self._load_secrets()
        return secrets["secrets"][key]


class VaultSecretsProvider(SecretsProvider):
    """HashiCorp Vault secrets provider"""
    
    def __init__(
        self,
        vault_addr: str,
        vault_token: str,
        mount_point: str = "secret"
    ):
        self.vault_addr = vault_addr
        self.vault_token = vault_token
        self.mount_point = mount_point
        self._client = None
    
    async def _get_client(self):
        if self._client is None:
            import hvac
            self._client = hvac.Client(
                url=self.vault_addr,
                token=self.vault_token
            )
        return self._client
    
    async def get_credentials(self, exchange: str) -> APICredentials:
        client = await self._get_client()
        response = client.secrets.kv.v2.read_secret_version(
            path=f"exchanges/{exchange}",
            mount_point=self.mount_point
        )
        data = response["data"]["data"]
        return APICredentials(
            api_key=data["api_key"],
            api_secret=data["api_secret"],
            passphrase=data.get("passphrase"),
            subaccount=data.get("subaccount")
        )
    
    async def get_secret(self, key: str) -> str:
        client = await self._get_client()
        response = client.secrets.kv.v2.read_secret_version(
            path=f"secrets/{key}",
            mount_point=self.mount_point
        )
        return response["data"]["data"]["value"]
```

### 2.3 API Key Security

```python
# src/arbitrage_bot/security/api_security.py

from dataclasses import dataclass
from typing import Dict, Set, Optional
from datetime import datetime, timedelta
import hmac
import hashlib
import time
import secrets
from enum import Enum, auto


class Permission(Enum):
    READ = auto()
    TRADE = auto()
    WITHDRAW = auto()


@dataclass
class APIKeyConfig:
    """API key configuration with permissions"""
    exchange: str
    permissions: Set[Permission]
    ip_whitelist: Optional[Set[str]] = None
    rate_limit: int = 10  # requests per second
    last_used: Optional[datetime] = None
    expires_at: Optional[datetime] = None


class APIKeyManager:
    """Manages API key security and validation"""
    
    def __init__(self):
        self._key_configs: Dict[str, APIKeyConfig] = {}
        self._usage_counts: Dict[str, int] = {}
        self._last_reset: datetime = datetime.now()
    
    def register_key(
        self,
        exchange: str,
        config: APIKeyConfig
    ) -> None:
        """Register an API key with its configuration"""
        self._key_configs[exchange] = config
        self._usage_counts[exchange] = 0
    
    def validate_request(
        self,
        exchange: str,
        permission: Permission,
        client_ip: Optional[str] = None
    ) -> tuple[bool, str]:
        """Validate if a request should be allowed"""
        config = self._key_configs.get(exchange)
        
        if not config:
            return False, f"No API key configured for {exchange}"
        
        # Check expiration
        if config.expires_at and datetime.now() > config.expires_at:
            return False, f"API key for {exchange} has expired"
        
        # Check permission
        if permission not in config.permissions:
            return False, f"API key lacks {permission.name} permission"
        
        # Check IP whitelist
        if config.ip_whitelist and client_ip:
            if client_ip not in config.ip_whitelist:
                return False, f"IP {client_ip} not in whitelist"
        
        # Check rate limit
        self._maybe_reset_counts()
        if self._usage_counts[exchange] >= config.rate_limit:
            return False, f"Rate limit exceeded for {exchange}"
        
        # Update usage
        self._usage_counts[exchange] += 1
        config.last_used = datetime.now()
        
        return True, "Request validated"
    
    def _maybe_reset_counts(self) -> None:
        """Reset usage counts every second"""
        now = datetime.now()
        if (now - self._last_reset).total_seconds() >= 1:
            for exchange in self._usage_counts:
                self._usage_counts[exchange] = 0
            self._last_reset = now
    
    @staticmethod
    def generate_signature(
        secret: str,
        message: str,
        algorithm: str = "sha256"
    ) -> str:
        """Generate HMAC signature for API requests"""
        return hmac.new(
            secret.encode(),
            message.encode(),
            getattr(hashlib, algorithm)
        ).hexdigest()
    
    @staticmethod
    def generate_nonce() -> str:
        """Generate a secure nonce"""
        return secrets.token_hex(16)
```

---

## 3. Monitoring and Alerting

### 3.1 Monitoring Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                       MONITORING INFRASTRUCTURE                              │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  ┌───────────────────────────────────────────────────────────────────────┐  │
│  │                         APPLICATION                                    │  │
│  │    ┌─────────┐    ┌─────────┐    ┌─────────┐    ┌─────────┐          │  │
│  │    │Collector│    │ Engine  │    │Executor │    │  Risk   │          │  │
│  │    └────┬────┘    └────┬────┘    └────┬────┘    └────┬────┘          │  │
│  │         │              │              │              │                │  │
│  │         └──────────────┴──────────────┴──────────────┘                │  │
│  │                              │                                         │  │
│  └──────────────────────────────┼───────────────────────────────────────┘  │
│                                 │                                           │
│                                 ▼                                           │
│  ┌──────────────────────────────────────────────────────────────────────┐  │
│  │                      METRICS COLLECTION                               │  │
│  │  ┌────────────────┐    ┌────────────────┐    ┌────────────────┐      │  │
│  │  │   Prometheus   │    │   StatsD       │    │   Custom       │      │  │
│  │  │   Exporter     │    │   Client       │    │   Metrics      │      │  │
│  │  └───────┬────────┘    └───────┬────────┘    └───────┬────────┘      │  │
│  │          └────────────────────┬┴─────────────────────┘               │  │
│  └───────────────────────────────┼──────────────────────────────────────┘  │
│                                  │                                          │
│                                  ▼                                          │
│  ┌──────────────────────────────────────────────────────────────────────┐  │
│  │                      DATA STORAGE                                     │  │
│  │  ┌────────────────┐    ┌────────────────┐    ┌────────────────┐      │  │
│  │  │   Prometheus   │    │   InfluxDB     │    │   PostgreSQL   │      │  │
│  │  │   TSDB         │    │   (optional)   │    │   TimescaleDB  │      │  │
│  │  └───────┬────────┘    └───────┬────────┘    └───────┬────────┘      │  │
│  │          └────────────────────┬┴─────────────────────┘               │  │
│  └───────────────────────────────┼──────────────────────────────────────┘  │
│                                  │                                          │
│                                  ▼                                          │
│  ┌──────────────────────────────────────────────────────────────────────┐  │
│  │                      VISUALIZATION & ALERTING                         │  │
│  │  ┌────────────────┐    ┌────────────────┐    ┌────────────────┐      │  │
│  │  │    Grafana     │    │  AlertManager  │    │   PagerDuty    │      │  │
│  │  │   Dashboards   │    │                │    │   Slack        │      │  │
│  │  └────────────────┘    └────────────────┘    └────────────────┘      │  │
│  └──────────────────────────────────────────────────────────────────────┘  │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
```

### 3.2 Metrics Implementation

```python
# src/arbitrage_bot/monitoring/metrics.py

from prometheus_client import Counter, Histogram, Gauge, Summary, Info
from dataclasses import dataclass
from typing import Dict, Optional
from decimal import Decimal
import time


# Define Prometheus metrics
class Metrics:
    """Centralized metrics collection"""
    
    # Counters
    opportunities_detected = Counter(
        "arbitrage_opportunities_detected_total",
        "Total number of arbitrage opportunities detected",
        ["strategy", "symbol"]
    )
    
    opportunities_executed = Counter(
        "arbitrage_opportunities_executed_total",
        "Total number of opportunities executed",
        ["strategy", "symbol", "status"]
    )
    
    trades_executed = Counter(
        "trades_executed_total",
        "Total trades executed",
        ["exchange", "symbol", "side", "status"]
    )
    
    api_requests = Counter(
        "api_requests_total",
        "Total API requests",
        ["exchange", "endpoint", "status"]
    )
    
    errors = Counter(
        "errors_total",
        "Total errors",
        ["component", "error_type"]
    )
    
    # Histograms
    opportunity_profit = Histogram(
        "arbitrage_opportunity_profit_percent",
        "Profit percentage of opportunities",
        ["strategy"],
        buckets=(0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1)
    )
    
    execution_latency = Histogram(
        "execution_latency_milliseconds",
        "Trade execution latency in milliseconds",
        ["exchange"],
        buckets=(10, 25, 50, 100, 250, 500, 1000, 2500, 5000)
    )
    
    detection_latency = Histogram(
        "detection_latency_milliseconds",
        "Opportunity detection latency",
        ["strategy"],
        buckets=(1, 5, 10, 25, 50, 100, 250)
    )
    
    price_update_latency = Histogram(
        "price_update_latency_milliseconds",
        "Price update processing latency",
        ["exchange"],
        buckets=(1, 2, 5, 10, 25, 50, 100)
    )
    
    # Gauges
    portfolio_value = Gauge(
        "portfolio_value_usd",
        "Current portfolio value in USD"
    )
    
    daily_pnl = Gauge(
        "daily_pnl_usd",
        "Daily profit/loss in USD"
    )
    
    current_drawdown = Gauge(
        "current_drawdown_percent",
        "Current drawdown percentage"
    )
    
    active_positions = Gauge(
        "active_positions_count",
        "Number of active positions",
        ["exchange", "symbol"]
    )
    
    exchange_balance = Gauge(
        "exchange_balance_usd",
        "Balance per exchange in USD",
        ["exchange", "asset"]
    )
    
    spread = Gauge(
        "price_spread_percent",
        "Current price spread between exchanges",
        ["symbol", "exchange_pair"]
    )
    
    circuit_breaker_state = Gauge(
        "circuit_breaker_state",
        "Circuit breaker state (0=closed, 1=half_open, 2=open)"
    )
    
    # Info
    bot_info = Info(
        "arbitrage_bot",
        "Arbitrage bot information"
    )


class MetricsCollector:
    """Helper class for collecting metrics"""
    
    def __init__(self):
        self.metrics = Metrics()
        self._start_time = time.time()
    
    def record_opportunity(
        self,
        strategy: str,
        symbol: str,
        profit_pct: float,
        executed: bool,
        status: str = "success"
    ) -> None:
        """Record an arbitrage opportunity"""
        self.metrics.opportunities_detected.labels(
            strategy=strategy,
            symbol=symbol
        ).inc()
        
        self.metrics.opportunity_profit.labels(
            strategy=strategy
        ).observe(profit_pct)
        
        if executed:
            self.metrics.opportunities_executed.labels(
                strategy=strategy,
                symbol=symbol,
                status=status
            ).inc()
    
    def record_trade(
        self,
        exchange: str,
        symbol: str,
        side: str,
        status: str,
        latency_ms: float
    ) -> None:
        """Record a trade execution"""
        self.metrics.trades_executed.labels(
            exchange=exchange,
            symbol=symbol,
            side=side,
            status=status
        ).inc()
        
        self.metrics.execution_latency.labels(
            exchange=exchange
        ).observe(latency_ms)
    
    def record_api_request(
        self,
        exchange: str,
        endpoint: str,
        status: str,
        latency_ms: float
    ) -> None:
        """Record an API request"""
        self.metrics.api_requests.labels(
            exchange=exchange,
            endpoint=endpoint,
            status=status
        ).inc()
    
    def record_error(
        self,
        component: str,
        error_type: str
    ) -> None:
        """Record an error"""
        self.metrics.errors.labels(
            component=component,
            error_type=error_type
        ).inc()
    
    def update_portfolio_metrics(
        self,
        portfolio_value: Decimal,
        daily_pnl: Decimal,
        drawdown: Decimal
    ) -> None:
        """Update portfolio-related metrics"""
        self.metrics.portfolio_value.set(float(portfolio_value))
        self.metrics.daily_pnl.set(float(daily_pnl))
        self.metrics.current_drawdown.set(float(drawdown))
    
    def update_exchange_balance(
        self,
        exchange: str,
        asset: str,
        balance: Decimal
    ) -> None:
        """Update exchange balance"""
        self.metrics.exchange_balance.labels(
            exchange=exchange,
            asset=asset
        ).set(float(balance))
    
    def update_spread(
        self,
        symbol: str,
        exchange_pair: str,
        spread_pct: float
    ) -> None:
        """Update price spread"""
        self.metrics.spread.labels(
            symbol=symbol,
            exchange_pair=exchange_pair
        ).set(spread_pct)
    
    def set_bot_info(
        self,
        version: str,
        environment: str,
        strategies: str
    ) -> None:
        """Set bot information"""
        self.metrics.bot_info.info({
            "version": version,
            "environment": environment,
            "strategies": strategies,
            "start_time": str(self._start_time)
        })
```

### 3.3 Alerting System

```python
# src/arbitrage_bot/monitoring/alerts.py

from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Optional, Callable
from datetime import datetime
import asyncio
import aiohttp
import json


class AlertSeverity(Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class AlertChannel(Enum):
    SLACK = "slack"
    TELEGRAM = "telegram"
    PAGERDUTY = "pagerduty"
    EMAIL = "email"
    WEBHOOK = "webhook"


@dataclass
class Alert:
    """Alert data structure"""
    id: str
    severity: AlertSeverity
    title: str
    message: str
    component: str
    timestamp: datetime
    metadata: Dict = None
    resolved: bool = False
    resolved_at: Optional[datetime] = None


@dataclass
class AlertRule:
    """Alert rule definition"""
    name: str
    condition: Callable[..., bool]
    severity: AlertSeverity
    channels: List[AlertChannel]
    cooldown_seconds: int = 300  # 5 minutes
    auto_resolve: bool = True


class AlertManager:
    """Manages alerts and notifications"""
    
    def __init__(self):
        self._rules: Dict[str, AlertRule] = {}
        self._active_alerts: Dict[str, Alert] = {}
        self._alert_history: List[Alert] = []
        self._last_alert_time: Dict[str, datetime] = {}
        self._channel_handlers: Dict[AlertChannel, Callable] = {}
    
    def register_rule(self, rule: AlertRule) -> None:
        """Register an alert rule"""
        self._rules[rule.name] = rule
    
    def register_channel_handler(
        self,
        channel: AlertChannel,
        handler: Callable
    ) -> None:
        """Register a channel handler"""
        self._channel_handlers[channel] = handler
    
    async def check_and_alert(
        self,
        rule_name: str,
        **context
    ) -> Optional[Alert]:
        """Check a rule and send alert if triggered"""
        rule = self._rules.get(rule_name)
        if not rule:
            return None
        
        # Check cooldown
        last_alert = self._last_alert_time.get(rule_name)
        if last_alert:
            elapsed = (datetime.now() - last_alert).total_seconds()
            if elapsed < rule.cooldown_seconds:
                return None
        
        # Evaluate condition
        if not rule.condition(**context):
            # Auto-resolve if condition no longer true
            if rule.auto_resolve and rule_name in self._active_alerts:
                await self._resolve_alert(rule_name)
            return None
        
        # Create and send alert
        alert = Alert(
            id=f"{rule_name}_{int(datetime.now().timestamp())}",
            severity=rule.severity,
            title=rule_name.replace("_", " ").title(),
            message=self._format_message(rule_name, context),
            component=context.get("component", "unknown"),
            timestamp=datetime.now(),
            metadata=context
        )
        
        await self._send_alert(alert, rule.channels)
        
        self._active_alerts[rule_name] = alert
        self._alert_history.append(alert)
        self._last_alert_time[rule_name] = datetime.now()
        
        return alert
    
    async def _send_alert(
        self,
        alert: Alert,
        channels: List[AlertChannel]
    ) -> None:
        """Send alert to all specified channels"""
        for channel in channels:
            handler = self._channel_handlers.get(channel)
            if handler:
                await handler(alert)
    
    async def _resolve_alert(self, rule_name: str) -> None:
        """Resolve an active alert"""
        alert = self._active_alerts.pop(rule_name, None)
        if alert:
            alert.resolved = True
            alert.resolved_at = datetime.now()
    
    def _format_message(self, rule_name: str, context: Dict) -> str:
        """Format alert message"""
        messages = {
            "high_drawdown": f"Drawdown reached {context.get('drawdown', 'N/A')}%",
            "daily_loss_limit": f"Daily loss: ${context.get('loss', 'N/A')}",
            "circuit_breaker_open": "Trading halted due to repeated failures",
            "exchange_disconnected": f"Lost connection to {context.get('exchange', 'unknown')}",
            "high_slippage": f"Slippage: {context.get('slippage', 'N/A')}% on {context.get('exchange', 'unknown')}",
            "low_balance": f"Low balance on {context.get('exchange', 'unknown')}: ${context.get('balance', 'N/A')}",
        }
        return messages.get(rule_name, f"Alert triggered: {rule_name}")


class SlackNotifier:
    """Slack notification handler"""
    
    def __init__(self, webhook_url: str):
        self.webhook_url = webhook_url
    
    async def send(self, alert: Alert) -> None:
        """Send alert to Slack"""
        color_map = {
            AlertSeverity.INFO: "#36a64f",
            AlertSeverity.WARNING: "#ffcc00",
            AlertSeverity.ERROR: "#ff6600",
            AlertSeverity.CRITICAL: "#ff0000"
        }
        
        payload = {
            "attachments": [{
                "color": color_map[alert.severity],
                "title": f"[{alert.severity.value.upper()}] {alert.title}",
                "text": alert.message,
                "fields": [
                    {"title": "Component", "value": alert.component, "short": True},
                    {"title": "Time", "value": alert.timestamp.isoformat(), "short": True}
                ],
                "footer": f"Alert ID: {alert.id}"
            }]
        }
        
        async with aiohttp.ClientSession() as session:
            await session.post(
                self.webhook_url,
                json=payload
            )


class TelegramNotifier:
    """Telegram notification handler"""
    
    def __init__(self, bot_token: str, chat_id: str):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.base_url = f"https://api.telegram.org/bot{bot_token}"
    
    async def send(self, alert: Alert) -> None:
        """Send alert to Telegram"""
        emoji_map = {
            AlertSeverity.INFO: "ℹ️",
            AlertSeverity.WARNING: "⚠️",
            AlertSeverity.ERROR: "🔴",
            AlertSeverity.CRITICAL: "🚨"
        }
        
        message = (
            f"{emoji_map[alert.severity]} *{alert.title}*\n\n"
            f"{alert.message}\n\n"
            f"Component: `{alert.component}`\n"
            f"Time: `{alert.timestamp.isoformat()}`"
        )
        
        async with aiohttp.ClientSession() as session:
            await session.post(
                f"{self.base_url}/sendMessage",
                json={
                    "chat_id": self.chat_id,
                    "text": message,
                    "parse_mode": "Markdown"
                }
            )
```

### 3.4 Logging System

```python
# src/arbitrage_bot/monitoring/logging_config.py

import logging
import logging.handlers
import json
from datetime import datetime
from typing import Dict, Any
from pathlib import Path
import sys


class JSONFormatter(logging.Formatter):
    """JSON log formatter for structured logging"""
    
    def format(self, record: logging.LogRecord) -> str:
        log_data = {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
        }
        
        # Add extra fields
        if hasattr(record, "extra"):
            log_data.update(record.extra)
        
        # Add exception info
        if record.exc_info:
            log_data["exception"] = self.formatException(record.exc_info)
        
        return json.dumps(log_data)


class ContextLogger:
    """Logger with context support"""
    
    def __init__(self, name: str):
        self.logger = logging.getLogger(name)
        self._context: Dict[str, Any] = {}
    
    def set_context(self, **kwargs) -> None:
        """Set persistent context"""
        self._context.update(kwargs)
    
    def clear_context(self) -> None:
        """Clear context"""
        self._context.clear()
    
    def _log(
        self,
        level: int,
        msg: str,
        **kwargs
    ) -> None:
        extra = {**self._context, **kwargs}
        self.logger.log(level, msg, extra={"extra": extra})
    
    def debug(self, msg: str, **kwargs) -> None:
        self._log(logging.DEBUG, msg, **kwargs)
    
    def info(self, msg: str, **kwargs) -> None:
        self._log(logging.INFO, msg, **kwargs)
    
    def warning(self, msg: str, **kwargs) -> None:
        self._log(logging.WARNING, msg, **kwargs)
    
    def error(self, msg: str, **kwargs) -> None:
        self._log(logging.ERROR, msg, **kwargs)
    
    def critical(self, msg: str, **kwargs) -> None:
        self._log(logging.CRITICAL, msg, **kwargs)


def setup_logging(
    log_level: str = "INFO",
    log_file: str = "arbitrage_bot.log",
    json_format: bool = True,
    log_dir: Path = Path("logs")
) -> None:
    """Configure logging for the application"""
    
    # Create log directory
    log_dir.mkdir(parents=True, exist_ok=True)
    
    # Root logger configuration
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, log_level.upper()))
    
    # Choose formatter
    if json_format:
        formatter = JSONFormatter()
    else:
        formatter = logging.Formatter(
            "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
        )
    
    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)
    
    # File handler with rotation
    file_handler = logging.handlers.RotatingFileHandler(
        log_dir / log_file,
        maxBytes=10 * 1024 * 1024,  # 10 MB
        backupCount=10
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)
    root_logger.addHandler(file_handler)
    
    # Error file handler
    error_handler = logging.handlers.RotatingFileHandler(
        log_dir / "error.log",
        maxBytes=10 * 1024 * 1024,
        backupCount=5
    )
    error_handler.setLevel(logging.ERROR)
    error_handler.setFormatter(formatter)
    root_logger.addHandler(error_handler)
    
    # Trade log (separate file for audit)
    trade_logger = logging.getLogger("trades")
    trade_handler = logging.handlers.RotatingFileHandler(
        log_dir / "trades.log",
        maxBytes=50 * 1024 * 1024,  # 50 MB
        backupCount=20
    )
    trade_handler.setFormatter(formatter)
    trade_logger.addHandler(trade_handler)
    trade_logger.setLevel(logging.INFO)
```

---

## 4. Health Checks and Liveness Probes

### 4.1 Health Check Implementation

```python
# src/arbitrage_bot/monitoring/health.py

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List, Callable, Optional
from enum import Enum
import asyncio


class HealthStatus(Enum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"


@dataclass
class ComponentHealth:
    """Health status of a component"""
    name: str
    status: HealthStatus
    message: str
    last_check: datetime
    response_time_ms: Optional[float] = None
    details: Dict = field(default_factory=dict)


@dataclass
class SystemHealth:
    """Overall system health"""
    status: HealthStatus
    components: List[ComponentHealth]
    timestamp: datetime
    uptime_seconds: float
    version: str


class HealthChecker:
    """System health checker"""
    
    def __init__(self, version: str = "1.0.0"):
        self.version = version
        self._start_time = datetime.now()
        self._checks: Dict[str, Callable] = {}
        self._last_results: Dict[str, ComponentHealth] = {}
    
    def register_check(
        self,
        name: str,
        check_fn: Callable[[], ComponentHealth]
    ) -> None:
        """Register a health check function"""
        self._checks[name] = check_fn
    
    async def check_all(self) -> SystemHealth:
        """Run all health checks"""
        results = []
        
        for name, check_fn in self._checks.items():
            start_time = datetime.now()
            try:
                if asyncio.iscoroutinefunction(check_fn):
                    result = await check_fn()
                else:
                    result = check_fn()
                
                result.response_time_ms = (
                    datetime.now() - start_time
                ).total_seconds() * 1000
                
            except Exception as e:
                result = ComponentHealth(
                    name=name,
                    status=HealthStatus.UNHEALTHY,
                    message=str(e),
                    last_check=datetime.now()
                )
            
            results.append(result)
            self._last_results[name] = result
        
        # Determine overall status
        statuses = [r.status for r in results]
        if all(s == HealthStatus.HEALTHY for s in statuses):
            overall_status = HealthStatus.HEALTHY
        elif any(s == HealthStatus.UNHEALTHY for s in statuses):
            overall_status = HealthStatus.UNHEALTHY
        else:
            overall_status = HealthStatus.DEGRADED
        
        return SystemHealth(
            status=overall_status,
            components=results,
            timestamp=datetime.now(),
            uptime_seconds=(datetime.now() - self._start_time).total_seconds(),
            version=self.version
        )
    
    async def check_readiness(self) -> bool:
        """Check if system is ready to handle requests"""
        health = await self.check_all()
        return health.status != HealthStatus.UNHEALTHY
    
    async def check_liveness(self) -> bool:
        """Check if system is alive (basic check)"""
        return True


# Pre-defined health check functions
async def check_redis_health(redis_client) -> ComponentHealth:
    """Check Redis connection health"""
    try:
        start = datetime.now()
        await redis_client.ping()
        latency = (datetime.now() - start).total_seconds() * 1000
        
        return ComponentHealth(
            name="redis",
            status=HealthStatus.HEALTHY,
            message="Connected",
            last_check=datetime.now(),
            response_time_ms=latency
        )
    except Exception as e:
        return ComponentHealth(
            name="redis",
            status=HealthStatus.UNHEALTHY,
            message=str(e),
            last_check=datetime.now()
        )


async def check_database_health(db_pool) -> ComponentHealth:
    """Check database connection health"""
    try:
        start = datetime.now()
        async with db_pool.acquire() as conn:
            await conn.fetchval("SELECT 1")
        latency = (datetime.now() - start).total_seconds() * 1000
        
        return ComponentHealth(
            name="database",
            status=HealthStatus.HEALTHY,
            message="Connected",
            last_check=datetime.now(),
            response_time_ms=latency
        )
    except Exception as e:
        return ComponentHealth(
            name="database",
            status=HealthStatus.UNHEALTHY,
            message=str(e),
            last_check=datetime.now()
        )


async def check_exchange_health(
    exchange_name: str,
    adapter
) -> ComponentHealth:
    """Check exchange connection health"""
    try:
        start = datetime.now()
        # Simple API call to check connectivity
        await adapter.get_time()
        latency = (datetime.now() - start).total_seconds() * 1000
        
        status = HealthStatus.HEALTHY if latency < 1000 else HealthStatus.DEGRADED
        
        return ComponentHealth(
            name=f"exchange_{exchange_name}",
            status=status,
            message=f"Connected (latency: {latency:.0f}ms)",
            last_check=datetime.now(),
            response_time_ms=latency
        )
    except Exception as e:
        return ComponentHealth(
            name=f"exchange_{exchange_name}",
            status=HealthStatus.UNHEALTHY,
            message=str(e),
            last_check=datetime.now()
        )
```

---

## 5. Grafana Dashboard Configuration

### 5.1 Dashboard JSON Template

```json
{
  "dashboard": {
    "title": "Arbitrage Bot Dashboard",
    "tags": ["trading", "arbitrage", "crypto"],
    "timezone": "UTC",
    "panels": [
      {
        "title": "Portfolio Value",
        "type": "stat",
        "gridPos": {"x": 0, "y": 0, "w": 6, "h": 4},
        "targets": [
          {
            "expr": "portfolio_value_usd",
            "legendFormat": "Portfolio"
          }
        ]
      },
      {
        "title": "Daily P&L",
        "type": "stat",
        "gridPos": {"x": 6, "y": 0, "w": 6, "h": 4},
        "targets": [
          {
            "expr": "daily_pnl_usd",
            "legendFormat": "Daily PnL"
          }
        ]
      },
      {
        "title": "Current Drawdown",
        "type": "gauge",
        "gridPos": {"x": 12, "y": 0, "w": 6, "h": 4},
        "targets": [
          {
            "expr": "current_drawdown_percent",
            "legendFormat": "Drawdown"
          }
        ],
        "options": {
          "thresholds": [
            {"color": "green", "value": 0},
            {"color": "yellow", "value": 0.02},
            {"color": "red", "value": 0.05}
          ]
        }
      },
      {
        "title": "Circuit Breaker Status",
        "type": "stat",
        "gridPos": {"x": 18, "y": 0, "w": 6, "h": 4},
        "targets": [
          {
            "expr": "circuit_breaker_state",
            "legendFormat": "State"
          }
        ],
        "mappings": [
          {"value": 0, "text": "CLOSED", "color": "green"},
          {"value": 1, "text": "HALF-OPEN", "color": "yellow"},
          {"value": 2, "text": "OPEN", "color": "red"}
        ]
      },
      {
        "title": "Opportunities Detected (1h)",
        "type": "graph",
        "gridPos": {"x": 0, "y": 4, "w": 12, "h": 8},
        "targets": [
          {
            "expr": "rate(arbitrage_opportunities_detected_total[5m]) * 300",
            "legendFormat": "{{strategy}} - {{symbol}}"
          }
        ]
      },
      {
        "title": "Execution Latency",
        "type": "heatmap",
        "gridPos": {"x": 12, "y": 4, "w": 12, "h": 8},
        "targets": [
          {
            "expr": "rate(execution_latency_milliseconds_bucket[5m])",
            "legendFormat": "{{exchange}}"
          }
        ]
      },
      {
        "title": "Trade Success Rate",
        "type": "graph",
        "gridPos": {"x": 0, "y": 12, "w": 12, "h": 8},
        "targets": [
          {
            "expr": "sum(rate(trades_executed_total{status=\"success\"}[1h])) / sum(rate(trades_executed_total[1h])) * 100",
            "legendFormat": "Success Rate %"
          }
        ]
      },
      {
        "title": "Exchange Balances",
        "type": "table",
        "gridPos": {"x": 12, "y": 12, "w": 12, "h": 8},
        "targets": [
          {
            "expr": "exchange_balance_usd",
            "legendFormat": "{{exchange}} - {{asset}}"
          }
        ]
      },
      {
        "title": "Error Rate",
        "type": "graph",
        "gridPos": {"x": 0, "y": 20, "w": 24, "h": 6},
        "targets": [
          {
            "expr": "rate(errors_total[5m])",
            "legendFormat": "{{component}} - {{error_type}}"
          }
        ],
        "alert": {
          "name": "High Error Rate",
          "conditions": [
            {
              "evaluator": {"type": "gt", "params": [0.1]},
              "reducer": {"type": "avg"},
              "query": {"params": ["A", "5m", "now"]}
            }
          ]
        }
      }
    ]
  }
}
```

---

## 6. Alert Rules Configuration

### 6.1 Prometheus Alert Rules

```yaml
# prometheus/alert_rules.yml

groups:
  - name: arbitrage_bot_alerts
    rules:
      # Trading Alerts
      - alert: HighDrawdown
        expr: current_drawdown_percent > 0.03
        for: 1m
        labels:
          severity: warning
        annotations:
          summary: "High drawdown detected"
          description: "Drawdown is {{ $value | humanizePercentage }}"
      
      - alert: CriticalDrawdown
        expr: current_drawdown_percent > 0.05
        for: 30s
        labels:
          severity: critical
        annotations:
          summary: "Critical drawdown - trading may be halted"
          description: "Drawdown is {{ $value | humanizePercentage }}"
      
      - alert: DailyLossLimit
        expr: daily_pnl_usd < -1000
        for: 1m
        labels:
          severity: critical
        annotations:
          summary: "Daily loss limit reached"
          description: "Daily PnL is ${{ $value }}"
      
      - alert: CircuitBreakerOpen
        expr: circuit_breaker_state == 2
        for: 0s
        labels:
          severity: critical
        annotations:
          summary: "Circuit breaker is OPEN"
          description: "Trading has been halted due to failures"
      
      # Performance Alerts
      - alert: HighExecutionLatency
        expr: histogram_quantile(0.95, rate(execution_latency_milliseconds_bucket[5m])) > 1000
        for: 5m
        labels:
          severity: warning
        annotations:
          summary: "High execution latency on {{ $labels.exchange }}"
          description: "P95 latency is {{ $value }}ms"
      
      - alert: LowSuccessRate
        expr: |
          sum(rate(trades_executed_total{status="success"}[1h])) 
          / sum(rate(trades_executed_total[1h])) < 0.9
        for: 10m
        labels:
          severity: warning
        annotations:
          summary: "Low trade success rate"
          description: "Success rate is {{ $value | humanizePercentage }}"
      
      # Infrastructure Alerts
      - alert: ExchangeDisconnected
        expr: up{job="exchange_health"} == 0
        for: 1m
        labels:
          severity: critical
        annotations:
          summary: "Exchange {{ $labels.exchange }} is disconnected"
      
      - alert: HighErrorRate
        expr: rate(errors_total[5m]) > 0.1
        for: 5m
        labels:
          severity: warning
        annotations:
          summary: "High error rate in {{ $labels.component }}"
          description: "Error rate is {{ $value }}/s"
      
      - alert: LowExchangeBalance
        expr: exchange_balance_usd{asset="USDT"} < 1000
        for: 5m
        labels:
          severity: warning
        annotations:
          summary: "Low USDT balance on {{ $labels.exchange }}"
          description: "Balance is ${{ $value }}"
      
      # System Alerts
      - alert: HighMemoryUsage
        expr: process_resident_memory_bytes / 1024 / 1024 > 500
        for: 5m
        labels:
          severity: warning
        annotations:
          summary: "High memory usage"
          description: "Memory usage is {{ $value }}MB"
```

---

## Summary

This document covers the complete risk, security, and monitoring infrastructure:

1. **Risk Management**: Position limits, loss limits, circuit breakers, and position sizing algorithms
2. **Security**: Secrets management, API key security, and authentication
3. **Monitoring**: Prometheus metrics, Grafana dashboards, and structured logging
4. **Alerting**: Multi-channel notifications (Slack, Telegram, PagerDuty) with configurable rules
5. **Health Checks**: Liveness and readiness probes for all components

→ Proceed to **Stage 8: Deployment and Automation Planning**
