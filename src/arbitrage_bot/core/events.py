"""Event system for inter-component communication."""

from dataclasses import dataclass, field
from typing import Dict, List, Callable, Any, Optional, Coroutine
from enum import Enum
import asyncio
from datetime import datetime
import logging

logger = logging.getLogger(__name__)


class EventType(str, Enum):
    """Types of events in the system."""
    
    # Price events
    PRICE_UPDATE = "price_update"
    ORDERBOOK_UPDATE = "orderbook_update"
    
    # Opportunity events
    OPPORTUNITY_DETECTED = "opportunity_detected"
    OPPORTUNITY_EXPIRED = "opportunity_expired"
    
    # Execution events
    EXECUTION_STARTED = "execution_started"
    EXECUTION_COMPLETED = "execution_completed"
    EXECUTION_FAILED = "execution_failed"
    
    # Order events
    ORDER_PLACED = "order_placed"
    ORDER_FILLED = "order_filled"
    ORDER_CANCELLED = "order_cancelled"
    ORDER_REJECTED = "order_rejected"
    
    # Risk events
    RISK_ALERT = "risk_alert"
    CIRCUIT_BREAKER_TRIGGERED = "circuit_breaker_triggered"
    CIRCUIT_BREAKER_RESET = "circuit_breaker_reset"
    
    # System events
    EXCHANGE_CONNECTED = "exchange_connected"
    EXCHANGE_DISCONNECTED = "exchange_disconnected"
    SYSTEM_ERROR = "system_error"
    SYSTEM_SHUTDOWN = "system_shutdown"


@dataclass
class Event:
    """Base event class."""
    
    type: EventType
    timestamp: int
    source: str
    data: Dict[str, Any] = field(default_factory=dict)
    
    @classmethod
    def create(
        cls,
        event_type: EventType,
        source: str,
        **data
    ) -> "Event":
        """Create a new event with current timestamp."""
        import time
        return cls(
            type=event_type,
            timestamp=int(time.time() * 1000),
            source=source,
            data=data
        )


EventHandler = Callable[[Event], Coroutine[Any, Any, None]]


class EventBus:
    """
    Async event bus for pub/sub communication between components.
    
    Example usage:
        bus = EventBus()
        
        async def handle_price(event: Event):
            print(f"Price update: {event.data}")
        
        bus.subscribe(EventType.PRICE_UPDATE, handle_price)
        
        await bus.publish(Event.create(
            EventType.PRICE_UPDATE,
            source="binance",
            symbol="BTC/USDT",
            price=42000
        ))
    """
    
    def __init__(self):
        self._handlers: Dict[EventType, List[EventHandler]] = {}
        self._global_handlers: List[EventHandler] = []
        self._lock = asyncio.Lock()
        self._event_queue: asyncio.Queue = asyncio.Queue()
        self._running = False
        self._processor_task: Optional[asyncio.Task] = None
    
    def subscribe(
        self,
        event_type: EventType,
        handler: EventHandler
    ) -> None:
        """Subscribe to a specific event type."""
        if event_type not in self._handlers:
            self._handlers[event_type] = []
        self._handlers[event_type].append(handler)
    
    def subscribe_all(self, handler: EventHandler) -> None:
        """Subscribe to all events."""
        self._global_handlers.append(handler)
    
    def unsubscribe(
        self,
        event_type: EventType,
        handler: EventHandler
    ) -> None:
        """Unsubscribe from a specific event type."""
        if event_type in self._handlers:
            self._handlers[event_type] = [
                h for h in self._handlers[event_type]
                if h != handler
            ]
    
    async def publish(self, event: Event) -> None:
        """
        Publish an event to all subscribers.
        
        Events are processed asynchronously in the background.
        """
        await self._event_queue.put(event)
    
    async def publish_sync(self, event: Event) -> None:
        """
        Publish an event and wait for all handlers to complete.
        
        Use this when you need to ensure all handlers have processed
        the event before continuing.
        """
        await self._dispatch_event(event)
    
    async def _dispatch_event(self, event: Event) -> None:
        """Dispatch event to all handlers."""
        handlers = self._handlers.get(event.type, []) + self._global_handlers
        
        if not handlers:
            return
        
        # Execute all handlers concurrently
        tasks = [handler(event) for handler in handlers]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Log any errors
        for handler, result in zip(handlers, results):
            if isinstance(result, Exception):
                logger.error(
                    f"Error in event handler {handler.__name__} "
                    f"for {event.type}: {result}"
                )
    
    async def start(self) -> None:
        """Start the event processor."""
        self._running = True
        self._processor_task = asyncio.create_task(self._process_events())
    
    async def stop(self) -> None:
        """Stop the event processor."""
        self._running = False
        
        if self._processor_task:
            self._processor_task.cancel()
            try:
                await self._processor_task
            except asyncio.CancelledError:
                pass
    
    async def _process_events(self) -> None:
        """Process events from the queue."""
        while self._running:
            try:
                event = await asyncio.wait_for(
                    self._event_queue.get(),
                    timeout=1.0
                )
                await self._dispatch_event(event)
            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error processing event: {e}")


# Global event bus instance
_event_bus: Optional[EventBus] = None


def get_event_bus() -> EventBus:
    """Get the global event bus instance."""
    global _event_bus
    if _event_bus is None:
        _event_bus = EventBus()
    return _event_bus


def set_event_bus(bus: EventBus) -> None:
    """Set the global event bus instance."""
    global _event_bus
    _event_bus = bus
