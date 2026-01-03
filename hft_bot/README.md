# HFT Bot - Microarchitecture-Optimized High-Frequency Trading System

A high-performance trading system built with CPU microarchitecture optimizations based on the principles from ["Why Microarchitecture Matters More Than Algorithms in High-Frequency Trading"](https://ibkrcampus.com/campus/ibkr-quant-news/why-microarchitecture-matters-more-than-algorithms-in-high-frequency-trading/).

## 🚀 Key Features

### Microarchitecture Optimizations

| Optimization | Description | Latency Impact |
|-------------|-------------|----------------|
| **Cache-Line Alignment** | All hot data structures aligned to 64-byte cache lines | Prevents false sharing, ~10-50ns savings |
| **Lock-Free SPSC Queues** | Single-producer single-consumer queues for inter-thread communication | No mutex contention, ~20-100ns savings |
| **SoA Layout** | Structure of Arrays for order book (prices, quantities, counts separate) | Better cache utilization, ~5-20ns savings |
| **Branch-Free Parsing** | Table-driven parsing eliminates branch mispredictions | Avoids 10-20 cycle pipeline stalls |
| **NUMA-Aware Allocation** | Memory allocated on same NUMA node as processing thread | Avoids ~40-100ns remote memory access |
| **Pre-warming** | Exercises hot paths before trading to prime caches and branch predictors | Consistent latency from first message |
| **Kernel Bypass Ready** | Abstraction layer for DPDK/io_uring integration | Saves ~1-10µs per packet |

### Performance Targets

```
Component               Target Latency    Notes
─────────────────────────────────────────────────
SPSC Queue Push         < 20 cycles       ~8 ns @ 2.5GHz
SPSC Queue Pop          < 20 cycles       ~8 ns @ 2.5GHz
Order Book Update       < 200 cycles      ~80 ns @ 2.5GHz
Order Book Read (BBO)   < 10 cycles       ~4 ns @ 2.5GHz
FIX Message Parse       < 300 cycles      ~120 ns @ 2.5GHz
Strategy Signal         < 500 cycles      ~200 ns @ 2.5GHz
Full Pipeline (E2E)     < 1000 cycles     ~400 ns @ 2.5GHz
```

## 📁 Project Structure

```
hft_bot/
├── include/
│   ├── core/
│   │   ├── platform.hpp       # CPU intrinsics, cache alignment, RDTSC
│   │   ├── spsc_queue.hpp     # Lock-free SPSC queues
│   │   └── memory_pool.hpp    # NUMA-aware memory allocation
│   ├── orderbook/
│   │   └── order_book.hpp     # SoA order book implementation
│   ├── network/
│   │   ├── market_data_parser.hpp  # Branch-free FIX/JSON parsers
│   │   └── kernel_bypass.hpp       # Network abstraction layer
│   ├── strategy/
│   │   └── strategy_engine.hpp     # Strategy framework
│   └── hft_bot.hpp            # Main header
├── src/
│   └── main.cpp               # Benchmarks and demo
├── python/
│   └── hft_bot.py             # Python implementation for backtesting
├── tests/                     # Unit tests
├── benchmarks/                # Performance benchmarks
├── config/                    # Configuration files
├── CMakeLists.txt             # Build system
└── README.md                  # This file
```

## 🛠️ Building

### Prerequisites

- C++17 compliant compiler (GCC 9+, Clang 10+)
- CMake 3.16+
- Linux recommended for full feature support (NUMA, kernel bypass)

### Build Commands

```bash
# Create build directory
mkdir build && cd build

# Configure (Release mode with optimizations)
cmake .. -DCMAKE_BUILD_TYPE=Release

# Build
make -j$(nproc)

# Run benchmarks
./hft_bot
```

### Build Options

```bash
# Enable tests (requires Google Test)
cmake .. -DBUILD_TESTS=ON

# Debug build
cmake .. -DCMAKE_BUILD_TYPE=Debug
```

## 🐍 Python Interface

For strategy development and backtesting:

```bash
# Install dependencies
pip install -r requirements.txt

# Run backtest demo
python python/hft_bot.py
```

### Python Example

```python
from hft_bot import (
    HFTBot, MarketMakingStrategy, StrategyParams,
    MarketSimulator, run_backtest
)

# Create bot
bot = HFTBot(enable_warmup=True)

# Configure strategy
params = StrategyParams(
    max_position=1000,
    imbalance_threshold=0.2
)
bot.add_strategy(MarketMakingStrategy(params))

# Run backtest
simulator = MarketSimulator("BTC-USD", initial_price=50000.0)
results = run_backtest(bot, simulator, num_quotes=100000)
```

## 📊 Latency Model

From the paper, the total tick-to-trade latency is:

```
L_total = L_prop + L_NIC + L_kernel + L_user + L_tx
```

Where:
- **L_prop**: Physical propagation (fiber/microwave) - fixed by geography
- **L_NIC**: NIC and DMA - fixed by hardware
- **L_kernel**: OS network stack - reduced via kernel bypass
- **L_user**: Application processing - reduced via microarchitecture optimization
- **L_tx**: Transmit path - fixed by hardware

**This implementation focuses on minimizing L_user and L_kernel.**

## 🏗️ Architecture

### Data Flow Pipeline

```
┌─────────────┐    ┌──────────┐    ┌────────────┐    ┌──────────┐    ┌───────────┐
│ Market Data │───▶│  Parser  │───▶│ Order Book │───▶│ Strategy │───▶│ Execution │
│   (NIC)     │    │ (branch- │    │   (SoA,    │    │ (branch- │    │   (NIC)   │
│             │    │   free)  │    │   cache-   │    │   free)  │    │           │
└─────────────┘    └──────────┘    │  aligned)  │    └──────────┘    └───────────┘
                         │         └────────────┘          │
                         │               │                 │
                         └───────────────┴─────────────────┘
                                   SPSC Queues
                              (lock-free, cache-aligned)
```

### Cache Hierarchy Optimization

```
┌─────────────────────────────────────────────────────────────┐
│ L1 Cache (~1ns, 32-64KB)                                    │
│ ┌─────────────────────────────────────────────────────────┐ │
│ │ Hot Data: BBO prices, current signal, position qty      │ │
│ └─────────────────────────────────────────────────────────┘ │
├─────────────────────────────────────────────────────────────┤
│ L2 Cache (~4ns, 256KB-512KB)                                │
│ ┌─────────────────────────────────────────────────────────┐ │
│ │ Warm Data: Top 10 levels, recent trades, SPSC heads     │ │
│ └─────────────────────────────────────────────────────────┘ │
├─────────────────────────────────────────────────────────────┤
│ L3 Cache (~12ns, 8-32MB)                                    │
│ ┌─────────────────────────────────────────────────────────┐ │
│ │ Cold Data: Full order book, historical data             │ │
│ └─────────────────────────────────────────────────────────┘ │
├─────────────────────────────────────────────────────────────┤
│ DRAM (~60-100ns)                                            │
│ ┌─────────────────────────────────────────────────────────┐ │
│ │ Rare Data: Logs, analytics, configuration               │ │
│ └─────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────┘
```

## 🔧 Configuration

### Strategy Parameters

```cpp
StrategyParams params;
params.max_position = 1000;           // Maximum position size
params.max_order_size = 100;          // Maximum order size
params.max_spread = 10_cents;         // Maximum tradeable spread
params.imbalance_threshold = 0.3;     // Order book imbalance threshold
params.imbalance_levels = 3;          // Levels for imbalance calculation
```

### System Tuning (Linux)

```bash
# Pin process to specific CPU cores
taskset -c 0-3 ./hft_bot

# Set real-time scheduling priority
chrt -f 99 ./hft_bot

# Disable CPU frequency scaling
echo performance | sudo tee /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor

# Enable huge pages (reduces TLB misses)
echo 1024 | sudo tee /proc/sys/vm/nr_hugepages

# Disable swap
sudo swapoff -a
```

## 📈 Strategies Included

### 1. Market Making Strategy
- Uses order book imbalance to predict short-term price direction
- Quotes on the side with more favorable imbalance
- Manages inventory through position limits

### 2. Momentum Strategy
- Tracks trade flow imbalance over rolling window
- Generates signals when buy/sell ratio exceeds thresholds
- Follows short-term price momentum

## ⚠️ Important Notes

1. **This is educational software** - Not intended for live trading without extensive testing
2. **Latency numbers are indicative** - Actual performance depends on hardware, load, and configuration
3. **Market risk** - High-frequency trading involves significant financial risk
4. **Regulatory compliance** - Ensure compliance with all applicable regulations

## 📚 References

1. [Why Microarchitecture Matters More Than Algorithms in HFT](https://ibkrcampus.com/campus/ibkr-quant-news/why-microarchitecture-matters-more-than-algorithms-in-high-frequency-trading/)
2. Intel 64 and IA-32 Architectures Optimization Reference Manual
3. What Every Programmer Should Know About Memory - Ulrich Drepper

## 📄 License

MIT License - See LICENSE file for details.

## 🤝 Contributing

Contributions welcome! Please read CONTRIBUTING.md for guidelines.
