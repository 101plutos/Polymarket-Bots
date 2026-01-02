"""Cross-exchange arbitrage detector."""

from decimal import Decimal
from typing import Dict, List, Optional
import time
import uuid

from arbitrage_bot.core.types import (
    PriceUpdate,
    OrderBook,
    ArbitrageOpportunity,
    TradeLeg,
)
from arbitrage_bot.core.enums import ArbitrageStrategy, OrderSide, OrderType


class CrossExchangeDetector:
    """
    Detects cross-exchange arbitrage opportunities.
    
    Finds opportunities where the same asset can be bought on one exchange
    and sold on another at a profit.
    
    Strategy:
    1. Compare best bid/ask prices across exchanges
    2. Find cases where best_bid(exchange_A) > best_ask(exchange_B)
    3. Calculate net profit after fees
    4. Generate opportunity if profitable
    """
    
    def __init__(
        self,
        min_spread_pct: Decimal = Decimal("0.002"),
        opportunity_ttl_ms: int = 1000,
    ):
        """
        Initialize cross-exchange detector.
        
        Args:
            min_spread_pct: Minimum spread percentage to consider
            opportunity_ttl_ms: How long opportunities remain valid
        """
        self.min_spread_pct = min_spread_pct
        self.opportunity_ttl_ms = opportunity_ttl_ms
    
    async def detect(
        self,
        prices: Dict[str, PriceUpdate],
        orderbooks: Dict[str, OrderBook],
        trigger: PriceUpdate,
        fees: Dict[str, Decimal],
    ) -> List[ArbitrageOpportunity]:
        """
        Detect cross-exchange arbitrage opportunities.
        
        Args:
            prices: Dict of exchange -> PriceUpdate for the symbol
            orderbooks: Dict of exchange -> OrderBook for the symbol
            trigger: The price update that triggered detection
            fees: Dict of exchange -> fee rate
            
        Returns:
            List of detected opportunities
        """
        if len(prices) < 2:
            return []
        
        opportunities = []
        symbol = trigger.symbol
        now = int(time.time() * 1000)
        
        # Find best bid and ask across all exchanges
        exchanges = list(prices.keys())
        
        for buy_exchange in exchanges:
            for sell_exchange in exchanges:
                if buy_exchange == sell_exchange:
                    continue
                
                buy_price = prices[buy_exchange]
                sell_price = prices[sell_exchange]
                
                # Check if profitable: sell bid > buy ask
                if sell_price.bid <= buy_price.ask:
                    continue
                
                # Calculate gross spread
                spread = sell_price.bid - buy_price.ask
                spread_pct = spread / buy_price.ask
                
                # Get fee rates
                buy_fee = fees.get(buy_exchange, Decimal("0.001"))
                sell_fee = fees.get(sell_exchange, Decimal("0.001"))
                total_fee_pct = buy_fee + sell_fee
                
                # Calculate net profit after fees
                net_spread_pct = spread_pct - total_fee_pct
                
                if net_spread_pct < self.min_spread_pct:
                    continue
                
                # Determine trade size (limited by available liquidity)
                max_buy_size = buy_price.ask_size
                max_sell_size = sell_price.bid_size
                trade_size = min(max_buy_size, max_sell_size)
                
                if trade_size <= 0:
                    continue
                
                # Calculate financials
                buy_cost = trade_size * buy_price.ask
                sell_revenue = trade_size * sell_price.bid
                gross_profit = sell_revenue - buy_cost
                buy_fee_amount = buy_cost * buy_fee
                sell_fee_amount = sell_revenue * sell_fee
                total_fees = buy_fee_amount + sell_fee_amount
                net_profit = gross_profit - total_fees
                
                # Calculate confidence based on spread size and liquidity
                confidence = self._calculate_confidence(
                    spread_pct=float(spread_pct),
                    trade_size=float(trade_size),
                    buy_depth=float(buy_price.ask_size),
                    sell_depth=float(sell_price.bid_size),
                )
                
                # Create opportunity
                opportunity = ArbitrageOpportunity(
                    id=str(uuid.uuid4())[:8],
                    strategy=ArbitrageStrategy.CROSS_EXCHANGE,
                    legs=[
                        TradeLeg(
                            exchange=buy_exchange,
                            symbol=symbol,
                            side=OrderSide.BUY,
                            amount=trade_size,
                            expected_price=buy_price.ask,
                            order_type=OrderType.LIMIT_IOC,
                        ),
                        TradeLeg(
                            exchange=sell_exchange,
                            symbol=symbol,
                            side=OrderSide.SELL,
                            amount=trade_size,
                            expected_price=sell_price.bid,
                            order_type=OrderType.LIMIT_IOC,
                        ),
                    ],
                    gross_profit=gross_profit,
                    total_fees=total_fees,
                    net_profit=net_profit,
                    net_profit_pct=net_spread_pct,
                    required_capital=buy_cost,
                    confidence=confidence,
                    detected_at=now,
                    valid_until=now + self.opportunity_ttl_ms,
                    metadata={
                        "buy_exchange": buy_exchange,
                        "sell_exchange": sell_exchange,
                        "spread_bps": float(spread_pct * 10000),
                        "buy_price": str(buy_price.ask),
                        "sell_price": str(sell_price.bid),
                    },
                )
                
                opportunities.append(opportunity)
        
        # Sort by net profit descending
        opportunities.sort(key=lambda x: x.net_profit, reverse=True)
        
        return opportunities
    
    def _calculate_confidence(
        self,
        spread_pct: float,
        trade_size: float,
        buy_depth: float,
        sell_depth: float,
    ) -> float:
        """
        Calculate confidence score for opportunity.
        
        Factors:
        - Spread size (larger = more confidence)
        - Available liquidity (more = more confidence)
        - Trade size relative to depth (smaller = more confidence)
        """
        # Base confidence from spread
        spread_confidence = min(1.0, spread_pct * 100)  # 1% spread = 1.0
        
        # Liquidity factor
        min_depth = min(buy_depth, sell_depth)
        depth_ratio = trade_size / min_depth if min_depth > 0 else 1.0
        liquidity_confidence = max(0.1, 1.0 - depth_ratio)
        
        # Combined confidence
        confidence = (spread_confidence * 0.6 + liquidity_confidence * 0.4)
        
        return min(0.95, max(0.1, confidence))
