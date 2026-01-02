"""Custom exceptions for the arbitrage bot."""

from typing import Optional, Dict, Any


class ArbitrageBotError(Exception):
    """Base exception for all arbitrage bot errors."""
    
    def __init__(
        self,
        message: str,
        details: Optional[Dict[str, Any]] = None
    ):
        super().__init__(message)
        self.message = message
        self.details = details or {}
    
    def __str__(self) -> str:
        if self.details:
            return f"{self.message} | Details: {self.details}"
        return self.message


class ConfigurationError(ArbitrageBotError):
    """Error in configuration."""
    pass


class ExchangeError(ArbitrageBotError):
    """Error from exchange API."""
    
    def __init__(
        self,
        message: str,
        exchange: str,
        error_code: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None
    ):
        super().__init__(message, details)
        self.exchange = exchange
        self.error_code = error_code


class ConnectionError(ExchangeError):
    """Connection error to exchange."""
    pass


class RateLimitError(ExchangeError):
    """Rate limit exceeded on exchange."""
    
    def __init__(
        self,
        message: str,
        exchange: str,
        retry_after: Optional[int] = None,
        details: Optional[Dict[str, Any]] = None
    ):
        super().__init__(message, exchange, "RATE_LIMIT", details)
        self.retry_after = retry_after  # seconds to wait


class AuthenticationError(ExchangeError):
    """Authentication failed."""
    pass


class ExecutionError(ArbitrageBotError):
    """Error during trade execution."""
    
    def __init__(
        self,
        message: str,
        opportunity_id: Optional[str] = None,
        leg_index: Optional[int] = None,
        details: Optional[Dict[str, Any]] = None
    ):
        super().__init__(message, details)
        self.opportunity_id = opportunity_id
        self.leg_index = leg_index


class InsufficientBalanceError(ExecutionError):
    """Insufficient balance for trade."""
    
    def __init__(
        self,
        message: str,
        exchange: str,
        asset: str,
        required: str,
        available: str,
        details: Optional[Dict[str, Any]] = None
    ):
        super().__init__(message, details=details)
        self.exchange = exchange
        self.asset = asset
        self.required = required
        self.available = available


class OrderRejectedError(ExecutionError):
    """Order rejected by exchange."""
    
    def __init__(
        self,
        message: str,
        exchange: str,
        reason: str,
        details: Optional[Dict[str, Any]] = None
    ):
        super().__init__(message, details=details)
        self.exchange = exchange
        self.reason = reason


class SlippageError(ExecutionError):
    """Slippage exceeded threshold."""
    
    def __init__(
        self,
        message: str,
        expected_price: str,
        actual_price: str,
        slippage_pct: str,
        details: Optional[Dict[str, Any]] = None
    ):
        super().__init__(message, details=details)
        self.expected_price = expected_price
        self.actual_price = actual_price
        self.slippage_pct = slippage_pct


class TimeoutError(ExecutionError):
    """Operation timed out."""
    
    def __init__(
        self,
        message: str,
        timeout_ms: int,
        details: Optional[Dict[str, Any]] = None
    ):
        super().__init__(message, details=details)
        self.timeout_ms = timeout_ms


class RiskLimitError(ArbitrageBotError):
    """Risk limit exceeded."""
    
    def __init__(
        self,
        message: str,
        limit_type: str,
        current_value: str,
        limit_value: str,
        details: Optional[Dict[str, Any]] = None
    ):
        super().__init__(message, details)
        self.limit_type = limit_type
        self.current_value = current_value
        self.limit_value = limit_value


class CircuitBreakerError(RiskLimitError):
    """Circuit breaker is open."""
    
    def __init__(
        self,
        message: str = "Circuit breaker is open - trading halted",
        details: Optional[Dict[str, Any]] = None
    ):
        super().__init__(
            message,
            limit_type="circuit_breaker",
            current_value="open",
            limit_value="closed",
            details=details
        )


class ValidationError(ArbitrageBotError):
    """Validation error."""
    
    def __init__(
        self,
        message: str,
        field: Optional[str] = None,
        value: Optional[Any] = None,
        details: Optional[Dict[str, Any]] = None
    ):
        super().__init__(message, details)
        self.field = field
        self.value = value


class DataError(ArbitrageBotError):
    """Error with data processing."""
    pass


class StaleDataError(DataError):
    """Data is stale/outdated."""
    
    def __init__(
        self,
        message: str,
        data_age_ms: int,
        max_age_ms: int,
        details: Optional[Dict[str, Any]] = None
    ):
        super().__init__(message, details)
        self.data_age_ms = data_age_ms
        self.max_age_ms = max_age_ms
