#!/usr/bin/env python3
"""
HFT Bot Benchmarks - Python Implementation

Measures latency and throughput of the Python HFT bot components.
Note: Python will be ~10-100x slower than C++ for hot paths.
Use C++ implementation for production.
"""

import sys
import time
import statistics
from typing import List, Callable, Any
import random

# Add parent directory to path
sys.path.insert(0, '../python')

from hft_bot import (
    OrderBook, MarketMakingStrategy, MomentumStrategy,
    StrategyParams, StrategyEngine, HFTBot,
    QuoteUpdate, TradeMessage, Position,
    to_fixed_price, from_fixed_price, INVALID_PRICE
)


def benchmark(name: str, func: Callable[[], Any], iterations: int = 100000) -> dict:
    """Run a benchmark and return statistics."""
    # Warmup
    for _ in range(min(1000, iterations // 10)):
        func()
    
    # Measure
    latencies = []
    for _ in range(iterations):
        start = time.perf_counter_ns()
        func()
        elapsed = time.perf_counter_ns() - start
        latencies.append(elapsed)
    
    latencies.sort()
    
    result = {
        "name": name,
        "iterations": iterations,
        "min_ns": latencies[0],
        "max_ns": latencies[-1],
        "avg_ns": statistics.mean(latencies),
        "median_ns": statistics.median(latencies),
        "p99_ns": latencies[int(len(latencies) * 0.99)],
        "p999_ns": latencies[int(len(latencies) * 0.999)],
        "stdev_ns": statistics.stdev(latencies) if len(latencies) > 1 else 0,
    }
    
    return result


def print_result(result: dict) -> None:
    """Pretty print benchmark result."""
    print(f"\n{'=' * 60}")
    print(f"Benchmark: {result['name']}")
    print(f"{'=' * 60}")
    print(f"Iterations: {result['iterations']:,}")
    print(f"Min:        {result['min_ns']:,.0f} ns ({result['min_ns']/1000:.1f} µs)")
    print(f"Max:        {result['max_ns']:,.0f} ns ({result['max_ns']/1000:.1f} µs)")
    print(f"Avg:        {result['avg_ns']:,.0f} ns ({result['avg_ns']/1000:.1f} µs)")
    print(f"Median:     {result['median_ns']:,.0f} ns ({result['median_ns']/1000:.1f} µs)")
    print(f"P99:        {result['p99_ns']:,.0f} ns ({result['p99_ns']/1000:.1f} µs)")
    print(f"P99.9:      {result['p999_ns']:,.0f} ns ({result['p999_ns']/1000:.1f} µs)")
    print(f"Throughput: {1e9 / result['avg_ns']:,.0f} ops/sec")


def benchmark_order_book():
    """Benchmark order book operations."""
    print("\n" + "=" * 60)
    print("ORDER BOOK BENCHMARKS")
    print("=" * 60)
    
    book = OrderBook()
    rng = random.Random(42)
    
    # Pre-populate
    for i in range(100):
        book.update_bid(to_fixed_price(100.0 - i * 0.01), 100 * (i + 1))
        book.update_ask(to_fixed_price(100.01 + i * 0.01), 100 * (i + 1))
    
    # Benchmark update
    def update_op():
        price = to_fixed_price(99.5 + rng.random())
        qty = rng.randint(100, 10000)
        book.update_bid(price, qty)
    
    result = benchmark("Order Book Update", update_op, 50000)
    print_result(result)
    
    # Benchmark BBO read
    def bbo_op():
        _ = book.best_bid
        _ = book.best_ask
        _ = book.spread
    
    result = benchmark("Order Book BBO Read", bbo_op, 100000)
    print_result(result)
    
    # Benchmark imbalance
    def imbalance_op():
        _ = book.imbalance(3)
    
    result = benchmark("Order Book Imbalance", imbalance_op, 100000)
    print_result(result)
    
    # Benchmark weighted mid
    def weighted_mid_op():
        _ = book.weighted_mid
    
    result = benchmark("Order Book Weighted Mid", weighted_mid_op, 100000)
    print_result(result)


def benchmark_strategy():
    """Benchmark strategy signal generation."""
    print("\n" + "=" * 60)
    print("STRATEGY BENCHMARKS")
    print("=" * 60)
    
    params = StrategyParams(max_position=10000, imbalance_threshold=0.2)
    strategy = MarketMakingStrategy(params)
    strategy.warm()
    
    book = OrderBook()
    rng = random.Random(42)
    base_price = 50000.0
    
    def populate_book():
        nonlocal base_price
        base_price *= (1.0 + rng.gauss(0, 0.0001))
        
        for i in range(10):
            book.update_bid(
                to_fixed_price(base_price - 0.50 - i * 0.01),
                rng.randint(100, 5000)
            )
            book.update_ask(
                to_fixed_price(base_price + 0.50 + i * 0.01),
                rng.randint(100, 5000)
            )
    
    # Benchmark signal generation
    def signal_op():
        populate_book()
        _ = strategy.on_quote(0, book, time.time_ns())
    
    result = benchmark("Strategy Signal (Market Making)", signal_op, 50000)
    print_result(result)
    
    # Benchmark momentum strategy
    momentum = MomentumStrategy(params, window_size=100)
    
    def momentum_op():
        price = to_fixed_price(base_price)
        side = rng.randint(1, 2)
        qty = rng.randint(10, 100)
        _ = momentum.on_trade(0, price, qty, side, time.time_ns())
    
    # Warm up momentum strategy
    for _ in range(150):
        momentum_op()
    
    result = benchmark("Strategy Signal (Momentum)", momentum_op, 50000)
    print_result(result)


def benchmark_position():
    """Benchmark position tracking."""
    print("\n" + "=" * 60)
    print("POSITION BENCHMARKS")
    print("=" * 60)
    
    position = Position()
    rng = random.Random(42)
    
    from hft_bot import Signal
    
    def fill_op():
        side = Signal.BUY if rng.random() > 0.5 else Signal.SELL
        price = to_fixed_price(50000.0 + rng.gauss(0, 100))
        qty = rng.randint(1, 100)
        position.update_from_fill(side, price, qty)
    
    result = benchmark("Position Update from Fill", fill_op, 100000)
    print_result(result)
    
    def pnl_op():
        price = to_fixed_price(50000.0 + rng.gauss(0, 100))
        position.update_unrealized_pnl(price)
    
    result = benchmark("Position P&L Update", pnl_op, 100000)
    print_result(result)


def benchmark_full_pipeline():
    """Benchmark full end-to-end processing."""
    print("\n" + "=" * 60)
    print("FULL PIPELINE BENCHMARKS")
    print("=" * 60)
    
    bot = HFTBot(enable_warmup=True)
    
    params = StrategyParams(max_position=10000, imbalance_threshold=0.2)
    bot.add_strategy(MarketMakingStrategy(params))
    
    symbol_id = bot.add_symbol("BTC-USD")
    
    orders = []
    bot.set_order_callback(lambda o: orders.append(o))
    
    bot.start()
    
    rng = random.Random(42)
    base_price = 50000.0
    
    def e2e_op():
        nonlocal base_price
        base_price *= (1.0 + rng.gauss(0, 0.0001))
        
        quote = QuoteUpdate(
            symbol_id=symbol_id,
            bid_price=to_fixed_price(base_price - 0.50),
            ask_price=to_fixed_price(base_price + 0.50),
            bid_qty=rng.randint(100, 10000),
            ask_qty=rng.randint(100, 10000),
            receive_ts=time.time_ns()
        )
        
        bot.on_quote(quote)
    
    result = benchmark("Full Pipeline (E2E)", e2e_op, 50000)
    print_result(result)
    
    bot.stop()
    
    print(f"\nOrders generated: {len(orders)}")


def benchmark_price_conversion():
    """Benchmark price conversion functions."""
    print("\n" + "=" * 60)
    print("PRICE CONVERSION BENCHMARKS")
    print("=" * 60)
    
    rng = random.Random(42)
    
    def to_fixed_op():
        price = 50000.0 + rng.gauss(0, 1000)
        _ = to_fixed_price(price)
    
    result = benchmark("Float to Fixed Price", to_fixed_op, 100000)
    print_result(result)
    
    fixed_price = to_fixed_price(50000.12345678)
    
    def from_fixed_op():
        _ = from_fixed_price(fixed_price)
    
    result = benchmark("Fixed to Float Price", from_fixed_op, 100000)
    print_result(result)


def main():
    print("=" * 60)
    print("HFT Bot Python Benchmarks")
    print("=" * 60)
    print("\nNote: Python implementation is for development/backtesting.")
    print("Use C++ implementation for production (10-100x faster).")
    
    benchmark_price_conversion()
    benchmark_order_book()
    benchmark_position()
    benchmark_strategy()
    benchmark_full_pipeline()
    
    print("\n" + "=" * 60)
    print("Benchmarks Complete")
    print("=" * 60)


if __name__ == "__main__":
    main()
