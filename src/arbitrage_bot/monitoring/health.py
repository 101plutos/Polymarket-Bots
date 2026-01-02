"""Health check system."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Callable, Optional, Any, Coroutine
from enum import Enum
import asyncio
import logging


logger = logging.getLogger(__name__)


class HealthStatus(str, Enum):
    """Health status levels."""
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"


@dataclass
class ComponentHealth:
    """Health status of a component."""
    name: str
    status: HealthStatus
    message: str
    last_check: datetime
    response_time_ms: Optional[float] = None
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SystemHealth:
    """Overall system health."""
    status: HealthStatus
    components: List[ComponentHealth]
    timestamp: datetime
    uptime_seconds: float
    version: str


HealthCheckFn = Callable[[], Coroutine[Any, Any, ComponentHealth]]


class HealthChecker:
    """
    System health checker.
    
    Manages health checks for all components and provides
    liveness and readiness endpoints.
    
    Example:
        checker = HealthChecker()
        checker.register_check("redis", check_redis)
        checker.register_check("database", check_db)
        
        health = await checker.check_all()
    """
    
    def __init__(self, version: str = "1.0.0"):
        self.version = version
        self._start_time = datetime.now()
        self._checks: Dict[str, HealthCheckFn] = {}
        self._last_results: Dict[str, ComponentHealth] = {}
    
    def register_check(
        self,
        name: str,
        check_fn: HealthCheckFn,
    ) -> None:
        """
        Register a health check function.
        
        Args:
            name: Component name
            check_fn: Async function that returns ComponentHealth
        """
        self._checks[name] = check_fn
    
    async def check_all(self) -> SystemHealth:
        """
        Run all health checks.
        
        Returns:
            SystemHealth with status of all components
        """
        results = []
        
        for name, check_fn in self._checks.items():
            start_time = datetime.now()
            try:
                result = await check_fn()
                result.response_time_ms = (
                    datetime.now() - start_time
                ).total_seconds() * 1000
            except Exception as e:
                result = ComponentHealth(
                    name=name,
                    status=HealthStatus.UNHEALTHY,
                    message=str(e),
                    last_check=datetime.now(),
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
            version=self.version,
        )
    
    async def check_readiness(self) -> bool:
        """
        Check if system is ready to handle requests.
        
        Returns:
            True if system is ready
        """
        health = await self.check_all()
        return health.status != HealthStatus.UNHEALTHY
    
    async def check_liveness(self) -> bool:
        """
        Check if system is alive (basic check).
        
        Returns:
            True if system is alive
        """
        return True
    
    def get_last_check(self, name: str) -> Optional[ComponentHealth]:
        """Get the last check result for a component."""
        return self._last_results.get(name)


# Pre-defined health check factories

def create_redis_check(redis_client) -> HealthCheckFn:
    """Create a Redis health check function."""
    async def check() -> ComponentHealth:
        try:
            start = datetime.now()
            await redis_client.ping()
            latency = (datetime.now() - start).total_seconds() * 1000
            
            return ComponentHealth(
                name="redis",
                status=HealthStatus.HEALTHY,
                message="Connected",
                last_check=datetime.now(),
                response_time_ms=latency,
            )
        except Exception as e:
            return ComponentHealth(
                name="redis",
                status=HealthStatus.UNHEALTHY,
                message=str(e),
                last_check=datetime.now(),
            )
    
    return check


def create_exchange_check(exchange_name: str, collector) -> HealthCheckFn:
    """Create an exchange health check function."""
    async def check() -> ComponentHealth:
        is_connected = collector.is_connected
        
        return ComponentHealth(
            name=f"exchange_{exchange_name}",
            status=HealthStatus.HEALTHY if is_connected else HealthStatus.UNHEALTHY,
            message="Connected" if is_connected else "Disconnected",
            last_check=datetime.now(),
            details={
                "subscribed_symbols": len(collector.subscribed_symbols),
            },
        )
    
    return check
