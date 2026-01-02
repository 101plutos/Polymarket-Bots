"""Main entry point for the arbitrage bot."""

import asyncio
import signal
import logging
import sys
from decimal import Decimal
from typing import Optional
from pathlib import Path

from arbitrage_bot.config.settings import Settings, get_settings, set_settings
from arbitrage_bot.core.events import EventBus, Event, EventType, get_event_bus, set_event_bus
from arbitrage_bot.core.types import ArbitrageOpportunity, TradeResult
from arbitrage_bot.collectors.binance import BinanceCollector
from arbitrage_bot.engine.detector import ArbitrageEngine, DetectorConfig
from arbitrage_bot.engine.cross_exchange import CrossExchangeDetector
from arbitrage_bot.executor.paper import PaperExecutor
from arbitrage_bot.risk.manager import RiskManager, RiskLimits
from arbitrage_bot.monitoring.metrics import MetricsCollector
from arbitrage_bot.monitoring.health import HealthChecker, HealthStatus


logger = logging.getLogger(__name__)


class ArbitrageBot:
    """
    Main arbitrage bot application.
    
    Orchestrates all components:
    - Data collectors
    - Arbitrage engine
    - Trade executor
    - Risk manager
    - Monitoring
    """
    
    def __init__(self, settings: Optional[Settings] = None):
        self.settings = settings or get_settings()
        self._running = False
        
        # Components
        self.event_bus: Optional[EventBus] = None
        self.collectors: dict = {}
        self.engine: Optional[ArbitrageEngine] = None
        self.executor: Optional[PaperExecutor] = None
        self.risk_manager: Optional[RiskManager] = None
        self.metrics: Optional[MetricsCollector] = None
        self.health_checker: Optional[HealthChecker] = None
        
        # Stats
        self._opportunities_seen = 0
        self._opportunities_executed = 0
    
    async def start(self) -> None:
        """Start the arbitrage bot."""
        logger.info("Starting arbitrage bot...")
        
        # Initialize components
        await self._setup_components()
        
        # Register signal handlers
        self._setup_signal_handlers()
        
        # Start all components
        await self._start_components()
        
        self._running = True
        logger.info("Arbitrage bot started successfully")
        
        # Run main loop
        await self._run()
    
    async def stop(self) -> None:
        """Stop the arbitrage bot."""
        logger.info("Stopping arbitrage bot...")
        self._running = False
        
        # Stop components in reverse order
        for name, collector in self.collectors.items():
            try:
                await collector.stop()
                logger.info(f"Stopped collector: {name}")
            except Exception as e:
                logger.error(f"Error stopping collector {name}: {e}")
        
        if self.event_bus:
            await self.event_bus.stop()
        
        logger.info("Arbitrage bot stopped")
    
    async def _setup_components(self) -> None:
        """Initialize all components."""
        # Event bus
        self.event_bus = EventBus()
        set_event_bus(self.event_bus)
        
        # Metrics
        self.metrics = MetricsCollector()
        self.metrics.set_bot_info(
            version="0.1.0",
            environment=self.settings.environment,
            strategies=",".join(self.settings.trading.enabled_strategies),
        )
        
        # Health checker
        self.health_checker = HealthChecker(version="0.1.0")
        
        # Risk manager
        risk_limits = RiskLimits(
            max_position_size=self.settings.risk.max_position_size,
            max_total_exposure=self.settings.risk.max_total_exposure,
            max_single_trade=self.settings.risk.max_single_trade,
            max_daily_loss=self.settings.risk.max_daily_loss,
            max_drawdown_pct=self.settings.risk.max_drawdown_pct,
            max_slippage_pct=self.settings.risk.max_slippage_pct,
            min_profit_threshold=self.settings.risk.min_profit_threshold,
        )
        self.risk_manager = RiskManager(
            limits=risk_limits,
            initial_capital=self.settings.trading.initial_capital,
        )
        self.risk_manager.on_alert(self._handle_risk_alert)
        
        # Executor (paper trading by default)
        self.executor = PaperExecutor(
            initial_balances={
                "binance": {"USDT": Decimal("10000"), "BTC": Decimal("0.1")},
                "coinbase": {"USDT": Decimal("10000"), "BTC": Decimal("0.1")},
            },
        )
        
        # Arbitrage engine
        self.engine = ArbitrageEngine(self.settings)
        
        # Register detectors
        if "cross_exchange" in self.settings.trading.enabled_strategies:
            cross_exchange_detector = CrossExchangeDetector(
                min_spread_pct=self.settings.trading.cross_exchange_min_spread_pct,
            )
            self.engine.register_detector(
                "cross_exchange",
                cross_exchange_detector,
                DetectorConfig(
                    min_profit_pct=self.settings.trading.cross_exchange_min_spread_pct,
                    max_staleness_ms=self.settings.trading.price_staleness_ms,
                    enabled=True,
                ),
            )
        
        # Register opportunity handler
        self.engine.on_opportunity(self._handle_opportunity)
        
        # Initialize collectors
        await self._setup_collectors()
    
    async def _setup_collectors(self) -> None:
        """Set up data collectors for enabled exchanges."""
        for name, config in self.settings.exchanges.items():
            if not config.enabled:
                continue
            
            if name == "binance":
                collector = BinanceCollector(
                    testnet=config.testnet,
                )
                collector.on_price(self.engine.process_price)
                collector.on_orderbook(self.engine.process_orderbook)
                self.collectors[name] = collector
                
                logger.info(f"Configured collector for {name}")
    
    async def _start_components(self) -> None:
        """Start all components."""
        # Start event bus
        await self.event_bus.start()
        
        # Start collectors
        for name, collector in self.collectors.items():
            config = self.settings.exchanges.get(name)
            if config and config.symbols:
                await collector.start(config.symbols)
                logger.info(f"Started collector for {name}")
    
    async def _run(self) -> None:
        """Main event loop."""
        while self._running:
            try:
                # Periodic tasks
                await self._periodic_tasks()
                await asyncio.sleep(1)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in main loop: {e}")
    
    async def _periodic_tasks(self) -> None:
        """Run periodic maintenance tasks."""
        # Check circuit breaker recovery
        await self.risk_manager.check_circuit_breaker_recovery()
        
        # Update metrics
        self.metrics.update_portfolio_metrics(
            portfolio_value=self.settings.trading.initial_capital + self.risk_manager.metrics.daily_pnl,
            daily_pnl=self.risk_manager.metrics.daily_pnl,
            drawdown=self.risk_manager.metrics.current_drawdown,
        )
    
    async def _handle_opportunity(self, opportunity: ArbitrageOpportunity) -> None:
        """Handle a detected arbitrage opportunity."""
        self._opportunities_seen += 1
        
        # Record metric
        self.metrics.record_opportunity_detected(
            strategy=opportunity.strategy.value,
            symbol=opportunity.legs[0].symbol if opportunity.legs else "unknown",
            profit_pct=float(opportunity.net_profit_pct),
        )
        
        # Validate with risk manager
        is_valid, reason = await self.risk_manager.validate_opportunity(opportunity)
        
        if not is_valid:
            logger.debug(f"Opportunity {opportunity.id} rejected: {reason}")
            return
        
        logger.info(
            f"Executing opportunity {opportunity.id}: "
            f"profit={opportunity.net_profit_pct:.4f}%, "
            f"capital={opportunity.required_capital}"
        )
        
        # Execute
        result = await self.executor.execute(opportunity)
        
        # Update risk metrics
        await self.risk_manager.update_metrics(result)
        
        # Record metrics
        self.metrics.record_opportunity_executed(
            strategy=opportunity.strategy.value,
            symbol=opportunity.legs[0].symbol if opportunity.legs else "unknown",
            status=result.outcome.value,
        )
        
        self._opportunities_executed += 1
        
        # Log result
        logger.info(
            f"Execution complete for {opportunity.id}: "
            f"outcome={result.outcome.value}, "
            f"realized_pnl={result.realized_pnl}, "
            f"expected_pnl={result.expected_pnl}"
        )
    
    async def _handle_risk_alert(self, alert: dict) -> None:
        """Handle risk alert."""
        logger.warning(
            f"Risk alert [{alert['level'].value}]: "
            f"{alert['type']} - {alert['message']}"
        )
        
        # Publish event
        await self.event_bus.publish(Event.create(
            EventType.RISK_ALERT,
            source="risk_manager",
            **alert,
        ))
    
    def _setup_signal_handlers(self) -> None:
        """Set up signal handlers for graceful shutdown."""
        loop = asyncio.get_event_loop()
        
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(
                sig,
                lambda: asyncio.create_task(self.stop())
            )
    
    @property
    def stats(self) -> dict:
        """Get bot statistics."""
        return {
            "running": self._running,
            "opportunities_seen": self._opportunities_seen,
            "opportunities_executed": self._opportunities_executed,
            "engine_stats": self.engine.stats if self.engine else {},
            "executor_stats": self.executor.stats if self.executor else {},
            "risk_metrics": {
                "daily_pnl": str(self.risk_manager.metrics.daily_pnl) if self.risk_manager else "0",
                "drawdown": str(self.risk_manager.metrics.current_drawdown) if self.risk_manager else "0",
            },
        }


def setup_logging(level: str = "INFO") -> None:
    """Configure logging."""
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
        ],
    )


async def main() -> None:
    """Main entry point."""
    # Setup logging
    setup_logging()
    
    # Create and run bot
    bot = ArbitrageBot()
    
    try:
        await bot.start()
    except KeyboardInterrupt:
        logger.info("Received keyboard interrupt")
    finally:
        await bot.stop()


if __name__ == "__main__":
    asyncio.run(main())
