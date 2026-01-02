"""Triangular arbitrage detector."""

from decimal import Decimal
from typing import Dict, List, Tuple, Optional, Set
import time
import uuid
from dataclasses import dataclass

from arbitrage_bot.core.types import (
    PriceUpdate,
    OrderBook,
    ArbitrageOpportunity,
    TradeLeg,
)
from arbitrage_bot.core.enums import ArbitrageStrategy, OrderSide, OrderType


@dataclass
class TriangularPath:
    """Represents a triangular arbitrage path."""
    legs: List[Tuple[str, str, bool]]  # [(pair, symbol, is_buy), ...]
    start_currency: str
    
    def __hash__(self):
        return hash(tuple(self.legs))


class TriangularDetector:
    """
    Detects triangular arbitrage opportunities within a single exchange.
    
    Finds opportunities where trading through three currency pairs
    results in more of the starting currency.
    
    Example path: USDT -> BTC -> ETH -> USDT
    - Buy BTC/USDT
    - Buy ETH/BTC  
    - Sell ETH/USDT
    
    If 1 USDT -> X BTC -> Y ETH -> Z USDT, and Z > 1, it's profitable.
    """
    
    def __init__(
        self,
        min_profit_pct: Decimal = Decimal("0.001"),
        opportunity_ttl_ms: int = 500,
    ):
        """
        Initialize triangular detector.
        
        Args:
            min_profit_pct: Minimum profit percentage to consider
            opportunity_ttl_ms: How long opportunities remain valid
        """
        self.min_profit_pct = min_profit_pct
        self.opportunity_ttl_ms = opportunity_ttl_ms
        
        # Pre-computed paths
        self._paths: Dict[str, List[TriangularPath]] = {}  # exchange -> paths
        self._path_symbols: Dict[str, Set[str]] = {}  # exchange -> symbols needed
    
    def add_paths(self, exchange: str, symbols: List[str]) -> None:
        """
        Pre-compute triangular paths for an exchange.
        
        Args:
            exchange: Exchange name
            symbols: List of available trading pairs
        """
        paths = self._find_triangular_paths(symbols)
        self._paths[exchange] = paths
        
        # Track which symbols are needed
        needed_symbols = set()
        for path in paths:
            for _, symbol, _ in path.legs:
                needed_symbols.add(symbol)
        self._path_symbols[exchange] = needed_symbols
    
    async def detect(
        self,
        prices: Dict[str, PriceUpdate],
        orderbooks: Dict[str, OrderBook],
        trigger: PriceUpdate,
        fees: Dict[str, Decimal],
    ) -> List[ArbitrageOpportunity]:
        """
        Detect triangular arbitrage opportunities.
        
        For triangular, we need prices from multiple symbols on the same exchange.
        The prices dict here would be keyed by exchange, but we need to restructure.
        """
        opportunities = []
        exchange = trigger.exchange
        
        if exchange not in self._paths:
            return []
        
        # Get all prices for this exchange
        # Note: In practice, you'd need a different data structure
        # that provides all prices for an exchange
        exchange_prices = prices  # Simplified - assumes prices dict has what we need
        
        fee_rate = fees.get(exchange, Decimal("0.001"))
        now = int(time.time() * 1000)
        
        for path in self._paths.get(exchange, []):
            opportunity = self._evaluate_path(
                path=path,
                prices=exchange_prices,
                fee_rate=fee_rate,
                exchange=exchange,
                now=now,
            )
            
            if opportunity:
                opportunities.append(opportunity)
        
        return opportunities
    
    def _find_triangular_paths(self, symbols: List[str]) -> List[TriangularPath]:
        """
        Find all valid triangular paths from available symbols.
        
        Args:
            symbols: List of trading pairs (e.g., ["BTC/USDT", "ETH/USDT", "ETH/BTC"])
            
        Returns:
            List of valid triangular paths
        """
        # Build currency graph
        pairs: Dict[Tuple[str, str], str] = {}
        currencies: Set[str] = set()
        
        for symbol in symbols:
            if "/" not in symbol:
                continue
            base, quote = symbol.split("/")
            currencies.add(base)
            currencies.add(quote)
            pairs[(base, quote)] = symbol
        
        paths = []
        
        # Find all triangular paths starting and ending with each currency
        for start in currencies:
            for mid1 in currencies:
                if mid1 == start:
                    continue
                
                # First leg: start -> mid1
                leg1 = self._get_leg(pairs, start, mid1)
                if leg1 is None:
                    continue
                
                for mid2 in currencies:
                    if mid2 == start or mid2 == mid1:
                        continue
                    
                    # Second leg: mid1 -> mid2
                    leg2 = self._get_leg(pairs, mid1, mid2)
                    if leg2 is None:
                        continue
                    
                    # Third leg: mid2 -> start
                    leg3 = self._get_leg(pairs, mid2, start)
                    if leg3 is None:
                        continue
                    
                    path = TriangularPath(
                        legs=[leg1, leg2, leg3],
                        start_currency=start
                    )
                    paths.append(path)
        
        return paths
    
    def _get_leg(
        self,
        pairs: Dict[Tuple[str, str], str],
        from_currency: str,
        to_currency: str
    ) -> Optional[Tuple[str, str, bool]]:
        """
        Get trading leg to convert from one currency to another.
        
        Returns:
            Tuple of (pair_key, symbol, is_buy) or None if no path
        """
        # Direct pair: from/to exists (sell from to get to)
        if (from_currency, to_currency) in pairs:
            symbol = pairs[(from_currency, to_currency)]
            return ((from_currency, to_currency), symbol, False)  # Sell
        
        # Reverse pair: to/from exists (buy to with from)
        if (to_currency, from_currency) in pairs:
            symbol = pairs[(to_currency, from_currency)]
            return ((to_currency, from_currency), symbol, True)  # Buy
        
        return None
    
    def _evaluate_path(
        self,
        path: TriangularPath,
        prices: Dict[str, PriceUpdate],
        fee_rate: Decimal,
        exchange: str,
        now: int,
    ) -> Optional[ArbitrageOpportunity]:
        """
        Evaluate if a triangular path is profitable.
        
        Args:
            path: Triangular path to evaluate
            prices: Price data (symbol -> PriceUpdate)
            fee_rate: Trading fee rate
            exchange: Exchange name
            now: Current timestamp
            
        Returns:
            ArbitrageOpportunity if profitable, None otherwise
        """
        # Start with 1 unit of starting currency
        amount = Decimal("1")
        legs = []
        
        for pair_key, symbol, is_buy in path.legs:
            price_data = prices.get(symbol)
            if price_data is None:
                return None
            
            if is_buy:
                # Buying base with quote
                # amount is in quote, we get base
                price = price_data.ask
                new_amount = amount / price
                expected_price = price
                side = OrderSide.BUY
            else:
                # Selling base for quote
                # amount is in base, we get quote
                price = price_data.bid
                new_amount = amount * price
                expected_price = price
                side = OrderSide.SELL
            
            # Apply fee
            new_amount = new_amount * (Decimal("1") - fee_rate)
            
            base, quote = symbol.split("/")
            legs.append(TradeLeg(
                exchange=exchange,
                symbol=symbol,
                side=side,
                amount=amount if not is_buy else new_amount,
                expected_price=expected_price,
                order_type=OrderType.LIMIT_IOC,
            ))
            
            amount = new_amount
        
        # Calculate profit
        profit = amount - Decimal("1")
        profit_pct = profit  # Since we started with 1
        
        if profit_pct < self.min_profit_pct:
            return None
        
        # Calculate required capital (value of first leg)
        first_leg = legs[0]
        required_capital = first_leg.amount * first_leg.expected_price
        
        # Gross profit before fees
        gross_profit = profit + (Decimal("3") * fee_rate)  # Add back fees for gross
        total_fees = gross_profit - profit
        
        # Confidence based on profit margin
        confidence = min(0.9, float(profit_pct) * 50)  # 2% profit = 0.9 confidence
        
        return ArbitrageOpportunity(
            id=str(uuid.uuid4())[:8],
            strategy=ArbitrageStrategy.TRIANGULAR,
            legs=legs,
            gross_profit=gross_profit * required_capital,
            total_fees=total_fees * required_capital,
            net_profit=profit * required_capital,
            net_profit_pct=profit_pct,
            required_capital=required_capital,
            confidence=max(0.1, confidence),
            detected_at=now,
            valid_until=now + self.opportunity_ttl_ms,
            metadata={
                "path": [l[1] for l in path.legs],
                "start_currency": path.start_currency,
                "exchange": exchange,
                "profit_ratio": str(amount),
            },
        )
