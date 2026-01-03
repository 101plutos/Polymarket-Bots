/**
 * @file main.cpp
 * @brief HFT Bot demonstration and benchmarking
 * 
 * This demonstrates the microarchitecture-optimized HFT system and runs benchmarks.
 */

#include "../include/hft_bot.hpp"
#include <iostream>
#include <iomanip>
#include <chrono>
#include <random>
#include <thread>

using namespace hft;
using namespace hft::core;
using namespace hft::orderbook;
using namespace hft::network;
using namespace hft::strategy;

//==============================================================================
// BENCHMARK UTILITIES
//==============================================================================

class Benchmark {
public:
    Benchmark(const std::string& name) : name_(name), count_(0), total_ns_(0) {}
    
    void start() {
        start_ts_ = rdtscp();
    }
    
    void stop() {
        const uint64_t elapsed = rdtscp() - start_ts_;
        samples_.push_back(elapsed);
        total_ns_ += elapsed;
        ++count_;
    }
    
    void report(double cycles_per_ns = 2.5) const {
        if (samples_.empty()) return;
        
        // Sort for percentiles
        auto sorted = samples_;
        std::sort(sorted.begin(), sorted.end());
        
        const double avg_cycles = static_cast<double>(total_ns_) / count_;
        const double min_cycles = sorted.front();
        const double max_cycles = sorted.back();
        const double p50_cycles = sorted[sorted.size() / 2];
        const double p99_cycles = sorted[sorted.size() * 99 / 100];
        const double p999_cycles = sorted[sorted.size() * 999 / 1000];
        
        std::cout << "\n=== " << name_ << " ===" << std::endl;
        std::cout << std::fixed << std::setprecision(1);
        std::cout << "Samples:     " << count_ << std::endl;
        std::cout << "Min:         " << min_cycles / cycles_per_ns << " ns (" << min_cycles << " cycles)" << std::endl;
        std::cout << "Max:         " << max_cycles / cycles_per_ns << " ns (" << max_cycles << " cycles)" << std::endl;
        std::cout << "Avg:         " << avg_cycles / cycles_per_ns << " ns (" << avg_cycles << " cycles)" << std::endl;
        std::cout << "P50:         " << p50_cycles / cycles_per_ns << " ns" << std::endl;
        std::cout << "P99:         " << p99_cycles / cycles_per_ns << " ns" << std::endl;
        std::cout << "P99.9:       " << p999_cycles / cycles_per_ns << " ns" << std::endl;
        std::cout << "Throughput:  " << std::setprecision(0) 
                  << (1e9 / (avg_cycles / cycles_per_ns)) << " msg/sec" << std::endl;
    }
    
private:
    std::string name_;
    uint64_t start_ts_;
    uint64_t count_;
    uint64_t total_ns_;
    std::vector<uint64_t> samples_;
};

//==============================================================================
// BENCHMARK FUNCTIONS
//==============================================================================

void benchmark_spsc_queue() {
    std::cout << "\n========================================" << std::endl;
    std::cout << "SPSC Queue Benchmark" << std::endl;
    std::cout << "========================================" << std::endl;
    
    SPSCQueue<uint64_t, 4096> queue;
    queue.warm();
    
    Benchmark push_bench("SPSC Push");
    Benchmark pop_bench("SPSC Pop");
    
    constexpr int ITERATIONS = 100000;
    
    // Benchmark push
    for (int i = 0; i < ITERATIONS; ++i) {
        push_bench.start();
        queue.push(static_cast<uint64_t>(i));
        push_bench.stop();
    }
    
    // Benchmark pop
    for (int i = 0; i < ITERATIONS; ++i) {
        pop_bench.start();
        auto val = queue.pop();
        pop_bench.stop();
        (void)val;
    }
    
    push_bench.report();
    pop_bench.report();
}

void benchmark_order_book() {
    std::cout << "\n========================================" << std::endl;
    std::cout << "Order Book Benchmark" << std::endl;
    std::cout << "========================================" << std::endl;
    
    OrderBook<256> book;
    book.warm();
    
    std::random_device rd;
    std::mt19937 gen(rd());
    std::uniform_real_distribution<> price_dist(99.0, 101.0);
    std::uniform_int_distribution<> qty_dist(1, 1000);
    
    Benchmark update_bench("Order Book Update");
    Benchmark read_bench("Order Book Read (BBO)");
    Benchmark imbalance_bench("Order Book Imbalance");
    
    constexpr int ITERATIONS = 100000;
    
    // Pre-populate book
    for (int i = 0; i < 100; ++i) {
        const Price bid = to_fixed_price(100.0 - i * 0.01);
        const Price ask = to_fixed_price(100.01 + i * 0.01);
        book.update_bid(bid, 100 * (i + 1));
        book.update_ask(ask, 100 * (i + 1));
    }
    
    // Benchmark updates
    for (int i = 0; i < ITERATIONS; ++i) {
        const Price price = to_fixed_price(price_dist(gen));
        const Quantity qty = qty_dist(gen);
        
        update_bench.start();
        book.update_bid(price, qty);
        update_bench.stop();
    }
    
    // Benchmark reads
    for (int i = 0; i < ITERATIONS; ++i) {
        read_bench.start();
        volatile Price bid = book.best_bid();
        volatile Price ask = book.best_ask();
        volatile Price spread = book.spread();
        read_bench.stop();
        (void)bid; (void)ask; (void)spread;
    }
    
    // Benchmark imbalance calculation
    for (int i = 0; i < ITERATIONS; ++i) {
        imbalance_bench.start();
        volatile double imb = book.imbalance(3);
        imbalance_bench.stop();
        (void)imb;
    }
    
    update_bench.report();
    read_bench.report();
    imbalance_bench.report();
}

void benchmark_parser() {
    std::cout << "\n========================================" << std::endl;
    std::cout << "Market Data Parser Benchmark" << std::endl;
    std::cout << "========================================" << std::endl;
    
    FixParser parser;
    parser.warm();
    
    // Sample FIX-like message
    const char* sample_msg = "35=W|55=BTC-USD|132=50000.50|133=50001.00|134=10000|135=15000|52=1704307200000000000|";
    const size_t msg_len = strlen(sample_msg);
    
    Benchmark parse_bench("FIX Message Parse");
    
    constexpr int ITERATIONS = 100000;
    
    for (int i = 0; i < ITERATIONS; ++i) {
        MessageType type;
        const char* ptr = sample_msg;
        
        parse_bench.start();
        parser.parse_message(ptr, ptr + msg_len, type);
        parse_bench.stop();
    }
    
    parse_bench.report();
    
    // JSON parser benchmark
    JsonMarketDataParser json_parser;
    const char* json_msg = R"({"symbol":"BTC-USD","bid":50000.50,"ask":50001.00,"bidSize":10000,"askSize":15000})";
    const size_t json_len = strlen(json_msg);
    
    Benchmark json_bench("JSON Quote Parse");
    
    for (int i = 0; i < ITERATIONS; ++i) {
        QuoteUpdate quote;
        
        json_bench.start();
        json_parser.parse_quote(json_msg, json_len, quote);
        json_bench.stop();
    }
    
    json_bench.report();
}

void benchmark_strategy() {
    std::cout << "\n========================================" << std::endl;
    std::cout << "Strategy Engine Benchmark" << std::endl;
    std::cout << "========================================" << std::endl;
    
    // Benchmark strategy signal generation directly (without full engine)
    StrategyParams params;
    params.max_position = 10000;
    params.imbalance_threshold = 0.2;
    
    MarketMakingStrategy strategy(params);
    OrderBook<256> book;
    
    // Pre-populate book with realistic data
    for (int i = 0; i < 50; ++i) {
        book.update_bid(to_fixed_price(50000.0 - i * 0.50), 100 * (50 - i));
        book.update_ask(to_fixed_price(50001.0 + i * 0.50), 100 * (50 - i));
    }
    
    strategy.warm();
    
    std::random_device rd;
    std::mt19937 gen(rd());
    std::uniform_int_distribution<> qty_dist(100, 10000);
    
    Benchmark signal_bench("Strategy Signal Generation");
    
    constexpr int ITERATIONS = 100000;
    
    for (int i = 0; i < ITERATIONS; ++i) {
        // Update BBO slightly
        Price bid = to_fixed_price(50000.0 + (i % 10) * 0.01);
        Price ask = to_fixed_price(50001.0 + (i % 10) * 0.01);
        book.update_bid(bid, qty_dist(gen));
        book.update_ask(ask, qty_dist(gen));
        
        signal_bench.start();
        volatile Signal sig = strategy.on_quote(0, book, rdtscp());
        signal_bench.stop();
        (void)sig;
    }
    
    signal_bench.report();
    
    std::cout << "\nStrategy Statistics:" << std::endl;
    std::cout << "  Signals generated: " << strategy.signal_count() << std::endl;
    std::cout << "  Final position: " << strategy.position().quantity << std::endl;
}

void benchmark_full_pipeline() {
    std::cout << "\n========================================" << std::endl;
    std::cout << "Full Pipeline Benchmark (End-to-End)" << std::endl;
    std::cout << "========================================" << std::endl;
    
    // Full pipeline: Parse -> OrderBook -> Strategy -> Signal
    FixParser parser;
    JsonMarketDataParser json_parser;
    OrderBook<256> book;
    
    StrategyParams params;
    params.max_position = 10000;
    params.imbalance_threshold = 0.2;
    MarketMakingStrategy strategy(params);
    
    // Warm up
    parser.warm();
    book.warm();
    strategy.warm();
    
    // Pre-populate book
    for (int i = 0; i < 50; ++i) {
        book.update_bid(to_fixed_price(50000.0 - i * 0.50), 100 * (50 - i));
        book.update_ask(to_fixed_price(50001.0 + i * 0.50), 100 * (50 - i));
    }
    
    // Prepare test messages
    const char* json_msg = R"({"symbol":"BTC-USD","bid":50000.50,"ask":50001.00,"bidSize":10000,"askSize":15000})";
    const size_t json_len = strlen(json_msg);
    
    std::random_device rd;
    std::mt19937 gen(rd());
    std::uniform_int_distribution<> qty_dist(100, 10000);
    
    int signals_generated = 0;
    
    Benchmark e2e_bench("Full Pipeline (Parse->Book->Strategy)");
    
    constexpr int ITERATIONS = 100000;
    
    for (int i = 0; i < ITERATIONS; ++i) {
        e2e_bench.start();
        
        // Step 1: Parse JSON message
        QuoteUpdate quote{};
        json_parser.parse_quote(json_msg, json_len, quote);
        
        // Step 2: Update order book
        if (quote.bid_price != INVALID_PRICE) {
            book.update_bid(quote.bid_price, qty_dist(gen));
        }
        if (quote.ask_price != INVALID_PRICE) {
            book.update_ask(quote.ask_price, qty_dist(gen));
        }
        
        // Step 3: Generate strategy signal
        Signal signal = strategy.on_quote(0, book, rdtscp());
        
        e2e_bench.stop();
        
        if (signal != Signal::NONE) {
            ++signals_generated;
        }
    }
    
    e2e_bench.report();
    
    std::cout << "\nPipeline Statistics:" << std::endl;
    std::cout << "  Messages processed: " << ITERATIONS << std::endl;
    std::cout << "  Signals generated: " << signals_generated << std::endl;
}

void print_system_info() {
    std::cout << "========================================" << std::endl;
    std::cout << "HFT Bot - Microarchitecture Optimized" << std::endl;
    std::cout << "Version: " << hft::VERSION << std::endl;
    std::cout << "========================================" << std::endl;
    std::cout << "\nSystem Configuration:" << std::endl;
    std::cout << "  Cache line size: " << CACHE_LINE_SIZE << " bytes" << std::endl;
    std::cout << "  sizeof(Order): " << sizeof(Order) << " bytes" << std::endl;
    std::cout << "  sizeof(QuoteUpdate): " << sizeof(QuoteUpdate) << " bytes" << std::endl;
    std::cout << "  sizeof(OrderBook<256>): " << sizeof(OrderBook<256>) << " bytes" << std::endl;
    
#ifdef __linux__
    std::cout << "  Platform: Linux" << std::endl;
#elif defined(__APPLE__)
    std::cout << "  Platform: macOS" << std::endl;
#elif defined(_WIN32)
    std::cout << "  Platform: Windows" << std::endl;
#endif
    
#if defined(__x86_64__)
    std::cout << "  Architecture: x86_64" << std::endl;
#elif defined(__aarch64__)
    std::cout << "  Architecture: ARM64" << std::endl;
#endif
    
    // Estimate CPU frequency
    const uint64_t start = rdtscp();
    std::this_thread::sleep_for(std::chrono::milliseconds(100));
    const uint64_t end = rdtscp();
    const double freq_ghz = (end - start) / 100000000.0;
    std::cout << "  Estimated CPU freq: " << std::fixed << std::setprecision(2) 
              << freq_ghz << " GHz" << std::endl;
}

//==============================================================================
// MAIN
//==============================================================================

int main(int argc, char* argv[]) {
    print_system_info();
    
    // Run benchmarks
    benchmark_spsc_queue();
    benchmark_order_book();
    benchmark_parser();
    benchmark_strategy();
    benchmark_full_pipeline();
    
    std::cout << "\n========================================" << std::endl;
    std::cout << "Benchmarks Complete" << std::endl;
    std::cout << "========================================" << std::endl;
    
    return 0;
}
