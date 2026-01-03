# Polymarket-Bots
Variety of different Bots for Polymarket

## HFT Bot - Microarchitecture-Optimized Trading System

A high-performance trading system built with CPU microarchitecture optimizations based on the principles from ["Why Microarchitecture Matters More Than Algorithms in High-Frequency Trading"](https://ibkrcampus.com/campus/ibkr-quant-news/why-microarchitecture-matters-more-than-algorithms-in-high-frequency-trading/).

See [hft_bot/README.md](hft_bot/README.md) for full documentation.

### Quick Start

```bash
# Python (for strategy development and backtesting)
cd hft_bot/python
python hft_bot.py

# C++ (for production - maximum performance)
cd hft_bot
mkdir build && cd build
cmake .. -DCMAKE_BUILD_TYPE=Release
make -j$(nproc)
./hft_bot
```

### Key Features

- **Sub-microsecond latency** - Optimized for ~400ns end-to-end processing
- **Cache-line aligned structures** - Prevents false sharing
- **Lock-free SPSC queues** - No mutex contention
- **SoA order book** - Structure of Arrays for cache efficiency
- **Branch-free parsing** - Eliminates pipeline stalls
- **NUMA-aware allocation** - Memory locality optimization
- **Pre-warming** - Primes caches before trading
