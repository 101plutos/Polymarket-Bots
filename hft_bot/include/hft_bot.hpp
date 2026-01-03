/**
 * @file hft_bot.hpp
 * @brief Main HFT Bot header - includes all components
 * 
 * This is the main entry point for the HFT Bot library.
 * Based on microarchitecture principles from:
 * "Why Microarchitecture Matters More Than Algorithms in High-Frequency Trading"
 * 
 * Key optimizations implemented:
 * - Cache-line aligned data structures (64 bytes)
 * - Lock-free SPSC queues for inter-thread communication
 * - NUMA-aware memory allocation
 * - Branch-free parsing and signal generation
 * - Structure of Arrays (SoA) for order book
 * - Kernel-bypass networking abstraction
 * - Pre-warming of caches and branch predictors
 */

#pragma once

// Core components
#include "core/platform.hpp"
#include "core/spsc_queue.hpp"
#include "core/memory_pool.hpp"

// Order book
#include "orderbook/order_book.hpp"

// Network layer
#include "network/market_data_parser.hpp"
#include "network/kernel_bypass.hpp"

// Strategy engine
#include "strategy/strategy_engine.hpp"

namespace hft {

/**
 * @brief Version information
 */
constexpr const char* VERSION = "1.0.0";
constexpr int VERSION_MAJOR = 1;
constexpr int VERSION_MINOR = 0;
constexpr int VERSION_PATCH = 0;

/**
 * @brief Complete HFT trading system
 * 
 * Integrates all components into a cohesive trading system:
 * - Market data reception (kernel-bypass when available)
 * - Low-latency parsing
 * - Order book management
 * - Strategy execution
 * - Order generation
 */
class HFTBot {
public:
    using QuoteCallback = std::function<void(const network::QuoteUpdate&)>;
    using TradeCallback = std::function<void(const network::TradeMessage&)>;
    using OrderCallback = std::function<void(const strategy::OrderRequest&)>;
    
    struct Config {
        int numa_node;
        bool enable_warmup;
        size_t quote_queue_size;
        size_t trade_queue_size;
        size_t order_queue_size;
        
        Config() : numa_node(-1), enable_warmup(true), quote_queue_size(4096),
                   trade_queue_size(4096), order_queue_size(1024) {}
    };
    
    explicit HFTBot(const Config& config = Config())
        : config_(config)
        , engine_(config.numa_node)
        , network_(config.numa_node)
        , running_(false) {
        
        // Set up internal callbacks
        engine_.set_execution_callback([this](const strategy::OrderRequest& req) {
            on_order_generated(req);
        });
    }
    
    //==========================================================================
    // CONFIGURATION
    //==========================================================================
    
    /**
     * @brief Register a trading symbol
     */
    uint32_t add_symbol(const std::string& symbol) {
        return engine_.register_symbol(symbol);
    }
    
    /**
     * @brief Add a trading strategy
     */
    void add_strategy(std::shared_ptr<strategy::IStrategy> strategy) {
        engine_.add_strategy(std::move(strategy));
    }
    
    /**
     * @brief Set callback for generated orders
     */
    void set_order_callback(OrderCallback callback) {
        order_callback_ = std::move(callback);
    }
    
    //==========================================================================
    // MARKET DATA INPUT
    //==========================================================================
    
    /**
     * @brief Process a quote update (main hot path)
     */
    HFT_HOT void on_quote(const network::QuoteUpdate& quote) {
        engine_.on_quote(quote);
    }
    
    /**
     * @brief Process a trade
     */
    HFT_HOT void on_trade(const network::TradeMessage& trade) {
        engine_.on_trade(trade);
    }
    
    /**
     * @brief Process raw market data (parses and routes)
     */
    HFT_HOT void on_market_data(const char* data, size_t length) {
        network::MessageType type;
        const char* ptr = data;
        const char* end = data + length;
        
        while (ptr < end) {
            ptr = parser_.parse_message(ptr, end, type);
            
            if (type == network::MessageType::QUOTE_UPDATE) {
                network::QuoteUpdate quote;
                parser_.fill_quote(quote);
                engine_.on_quote(quote);
            } else if (type == network::MessageType::TRADE) {
                network::TradeMessage trade;
                parser_.fill_trade(trade);
                engine_.on_trade(trade);
            }
        }
    }
    
    //==========================================================================
    // LIFECYCLE
    //==========================================================================
    
    /**
     * @brief Start the trading bot
     */
    void start() {
        if (config_.enable_warmup) {
            warm();
        }
        
        running_ = true;
        engine_.start();
    }
    
    /**
     * @brief Stop the trading bot
     */
    void stop() {
        running_ = false;
        engine_.stop();
    }
    
    /**
     * @brief Check if running
     */
    bool is_running() const { return running_; }
    
    /**
     * @brief Pre-warm all components
     */
    void warm() {
        parser_.warm();
        network_.warm();
        engine_.warm();
    }
    
    //==========================================================================
    // STATISTICS
    //==========================================================================
    
    /**
     * @brief Get processing latency statistics (in CPU cycles)
     */
    struct LatencyStats {
        uint64_t min_cycles;
        uint64_t max_cycles;
        double avg_cycles;
        uint64_t message_count;
        
        // Approximate nanoseconds (assumes 2.5GHz clock)
        double min_ns() const { return min_cycles * 0.4; }
        double max_ns() const { return max_cycles * 0.4; }
        double avg_ns() const { return avg_cycles * 0.4; }
    };
    
    LatencyStats get_latency_stats() const {
        return LatencyStats{
            engine_.min_latency(),
            engine_.max_latency(),
            engine_.avg_latency(),
            engine_.message_count()
        };
    }
    
    /**
     * @brief Get network statistics
     */
    const network::NetworkStats& get_network_stats() const {
        return network_.stats();
    }

private:
    void on_order_generated(const strategy::OrderRequest& req) {
        if (order_callback_) {
            order_callback_(req);
        }
    }
    
    Config config_;
    strategy::StrategyEngine engine_;
    network::NetworkEngine network_;
    network::FixParser parser_;
    
    std::atomic<bool> running_;
    OrderCallback order_callback_;
};

} // namespace hft
