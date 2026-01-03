/**
 * @file strategy_engine.hpp
 * @brief High-frequency trading strategy engine with microarchitecture optimizations
 * 
 * Implements the HFT engine pipeline from the paper:
 * - Per-stage SPSC rings for lock-free communication
 * - Pre-warming of caches and branch predictors
 * - Branchless signal generation
 * - NUMA-aware thread pinning
 */

#pragma once

#include "../core/platform.hpp"
#include "../core/spsc_queue.hpp"
#include "../core/memory_pool.hpp"
#include "../orderbook/order_book.hpp"
#include "../network/market_data_parser.hpp"
#include <atomic>
#include <thread>
#include <vector>
#include <functional>
#include <unordered_map>
#include <string>

namespace hft {
namespace strategy {

using namespace core;
using namespace orderbook;
using namespace network;

//==============================================================================
// TRADING SIGNALS
//==============================================================================

enum class Signal : int8_t {
    NONE = 0,
    BUY = 1,
    SELL = -1,
    CANCEL = 2
};

enum class OrderType : uint8_t {
    LIMIT = 0,
    MARKET = 1,
    IOC = 2,      // Immediate or Cancel
    FOK = 3,      // Fill or Kill
    POST_ONLY = 4
};

//==============================================================================
// ORDER REQUEST (sent to execution layer)
//==============================================================================

struct HFT_CACHE_ALIGNED OrderRequest {
    uint32_t symbol_id;
    OrderId client_order_id;
    Price price;
    Quantity quantity;
    Signal side;
    OrderType type;
    uint8_t urgency;  // 0-255, higher = more urgent
    uint8_t reserved;
    Timestamp timestamp;
    
    // Risk parameters
    Price max_slippage;
    Quantity max_position;
};

//==============================================================================
// ORDER RESPONSE (from execution layer)
//==============================================================================

struct HFT_CACHE_ALIGNED OrderResponse {
    OrderId client_order_id;
    OrderId exchange_order_id;
    uint32_t symbol_id;
    Price filled_price;
    Quantity filled_quantity;
    Quantity remaining_quantity;
    uint8_t status;  // 0=new, 1=partial, 2=filled, 3=cancelled, 4=rejected
    uint8_t error_code;
    Timestamp exchange_timestamp;
    Timestamp receive_timestamp;
};

//==============================================================================
// POSITION TRACKING
//==============================================================================

struct HFT_CACHE_ALIGNED Position {
    int64_t quantity;      // Signed: positive = long, negative = short
    Price avg_entry_price;
    Price unrealized_pnl;
    Price realized_pnl;
    Quantity total_bought;
    Quantity total_sold;
    uint32_t trade_count;
    Timestamp last_update;
    
    void update_from_fill(Signal side, Price price, Quantity qty) noexcept {
        const int64_t signed_qty = (side == Signal::BUY) ? qty : -qty;
        const int64_t prev_qty = quantity;
        
        // Update average entry price
        if ((prev_qty >= 0 && side == Signal::BUY) || 
            (prev_qty <= 0 && side == Signal::SELL)) {
            // Increasing position
            const int64_t total_value = avg_entry_price * std::abs(prev_qty) + price * qty;
            quantity += signed_qty;
            if (quantity != 0) {
                avg_entry_price = total_value / std::abs(quantity);
            }
        } else {
            // Reducing position
            const Quantity closing_qty = std::min(qty, static_cast<Quantity>(std::abs(prev_qty)));
            realized_pnl += (price - avg_entry_price) * closing_qty * 
                           ((prev_qty > 0) ? 1 : -1);
            quantity += signed_qty;
        }
        
        if (side == Signal::BUY) {
            total_bought += qty;
        } else {
            total_sold += qty;
        }
        
        ++trade_count;
        last_update = rdtscp();
    }
    
    void update_unrealized_pnl(Price current_price) noexcept {
        if (quantity > 0) {
            unrealized_pnl = (current_price - avg_entry_price) * quantity;
        } else if (quantity < 0) {
            unrealized_pnl = (avg_entry_price - current_price) * (-quantity);
        } else {
            unrealized_pnl = 0;
        }
    }
};

//==============================================================================
// STRATEGY PARAMETERS
//==============================================================================

struct HFT_CACHE_ALIGNED StrategyParams {
    // Position limits
    Quantity max_position = 1000;
    Quantity min_order_size = 1;
    Quantity max_order_size = 100;
    
    // Price limits
    Price max_spread = to_fixed_price(0.10);  // Max spread to trade
    Price min_edge = to_fixed_price(0.001);   // Minimum edge required
    
    // Risk limits
    Price max_loss = to_fixed_price(1000.0);  // Max loss before stopping
    int max_orders_per_second = 100;
    
    // Timing parameters
    uint64_t min_quote_age_ns = 1000;         // Minimum time since last quote
    uint64_t max_quote_age_ns = 100000000;    // Maximum quote age (100ms)
    
    // Signal thresholds
    double imbalance_threshold = 0.3;         // Order book imbalance threshold
    int imbalance_levels = 3;                 // Number of levels for imbalance calc
};

//==============================================================================
// STRATEGY BASE CLASS
//==============================================================================

/**
 * @brief Base class for trading strategies
 * 
 * Strategies must implement on_quote() and on_trade() which are called
 * from the hot path. These should be optimized for minimum latency.
 */
class IStrategy {
public:
    virtual ~IStrategy() = default;
    
    // Hot path callbacks
    virtual Signal on_quote(uint32_t symbol_id, const OrderBook<>& book, 
                           Timestamp ts) noexcept = 0;
    virtual Signal on_trade(uint32_t symbol_id, Price price, Quantity qty,
                           uint8_t side, Timestamp ts) noexcept = 0;
    
    // Lifecycle
    virtual void on_fill(const OrderResponse& response) noexcept = 0;
    virtual void on_start() noexcept = 0;
    virtual void on_stop() noexcept = 0;
    
    // Pre-warming
    virtual void warm() noexcept = 0;
};

//==============================================================================
// MARKET MAKING STRATEGY
//==============================================================================

/**
 * @brief Simple market making strategy with order book imbalance signal
 * 
 * Uses weighted mid-price and imbalance to decide when to quote.
 * Optimized for low latency with branchless signal generation.
 */
class HFT_CACHE_ALIGNED MarketMakingStrategy : public IStrategy {
public:
    MarketMakingStrategy(const StrategyParams& params) 
        : params_(params)
        , position_{}
        , last_signal_(Signal::NONE)
        , last_signal_ts_(0)
        , signal_count_(0) {}
    
    HFT_HOT Signal on_quote(uint32_t symbol_id, const OrderBook<>& book,
                            Timestamp ts) noexcept override {
        // Calculate microstructure signals
        const Price spread = book.spread();
        const Price mid = book.mid_price();
        const Price weighted_mid = book.weighted_mid();
        const double imbalance = book.imbalance(params_.imbalance_levels);
        
        // Quick rejection checks (branchless-style)
        const bool spread_ok = spread != INVALID_PRICE && spread <= params_.max_spread;
        const bool position_ok = std::abs(position_.quantity) < params_.max_position;
        
        if (HFT_UNLIKELY(!spread_ok || !position_ok)) {
            return Signal::NONE;
        }
        
        // Calculate fair value adjustment based on imbalance
        // Positive imbalance (more bids) -> fair value slightly higher
        const Price fair_adjust = static_cast<Price>(imbalance * spread / 4);
        const Price fair_value = weighted_mid + fair_adjust;
        
        // Determine signal using branchless comparison
        Signal signal = Signal::NONE;
        
        // Buy signal: imbalance strongly positive and we're not max long
        const bool buy_signal = imbalance > params_.imbalance_threshold &&
                                position_.quantity < params_.max_position;
        
        // Sell signal: imbalance strongly negative and we're not max short
        const bool sell_signal = imbalance < -params_.imbalance_threshold &&
                                 position_.quantity > -params_.max_position;
        
        // Branchless signal assignment
        signal = static_cast<Signal>(
            buy_signal * static_cast<int>(Signal::BUY) +
            sell_signal * static_cast<int>(Signal::SELL)
        );
        
        if (signal != Signal::NONE) {
            last_signal_ = signal;
            last_signal_ts_ = ts;
            ++signal_count_;
            
            // Store signal context
            signal_price_ = (signal == Signal::BUY) ? book.best_ask() : book.best_bid();
            signal_qty_ = std::min(params_.max_order_size, 
                                   (signal == Signal::BUY) ? book.best_ask_qty() : book.best_bid_qty());
        }
        
        return signal;
    }
    
    HFT_HOT Signal on_trade(uint32_t symbol_id, Price price, Quantity qty,
                            uint8_t side, Timestamp ts) noexcept override {
        // Update position unrealized P&L on each trade
        position_.update_unrealized_pnl(price);
        
        // Check for adverse selection (we got picked off)
        if (last_signal_ != Signal::NONE && 
            ts - last_signal_ts_ < params_.min_quote_age_ns) {
            // Trade happened very quickly after our signal - might be adverse
            // Consider cancelling
            if ((last_signal_ == Signal::BUY && side == 2) ||  // We wanted to buy, sells hitting
                (last_signal_ == Signal::SELL && side == 1)) { // We wanted to sell, buys hitting
                return Signal::CANCEL;
            }
        }
        
        return Signal::NONE;
    }
    
    void on_fill(const OrderResponse& response) noexcept override {
        if (response.filled_quantity > 0) {
            const Signal side = (response.status == 1 || response.status == 2) ? 
                               last_signal_ : Signal::NONE;
            if (side != Signal::NONE) {
                position_.update_from_fill(side, response.filled_price, 
                                          response.filled_quantity);
            }
        }
    }
    
    void on_start() noexcept override {
        position_ = Position{};
        last_signal_ = Signal::NONE;
        signal_count_ = 0;
    }
    
    void on_stop() noexcept override {
        // Log final position
    }
    
    void warm() noexcept override {
        // Exercise the signal generation path
        OrderBook<> dummy_book;
        dummy_book.update_bid(to_fixed_price(100.0), 1000);
        dummy_book.update_ask(to_fixed_price(100.01), 1000);
        
        for (int i = 0; i < 10; ++i) {
            on_quote(0, dummy_book, rdtscp());
            on_trade(0, to_fixed_price(100.005), 10, 1, rdtscp());
        }
        
        position_ = Position{};
        last_signal_ = Signal::NONE;
        signal_count_ = 0;
    }
    
    // Accessors
    const Position& position() const noexcept { return position_; }
    Signal last_signal() const noexcept { return last_signal_; }
    Price signal_price() const noexcept { return signal_price_; }
    Quantity signal_qty() const noexcept { return signal_qty_; }
    uint64_t signal_count() const noexcept { return signal_count_; }

private:
    StrategyParams params_;
    Position position_;
    
    Signal last_signal_;
    Timestamp last_signal_ts_;
    Price signal_price_;
    Quantity signal_qty_;
    uint64_t signal_count_;
};

//==============================================================================
// MOMENTUM STRATEGY
//==============================================================================

/**
 * @brief Momentum-based strategy using trade flow imbalance
 */
class HFT_CACHE_ALIGNED MomentumStrategy : public IStrategy {
public:
    MomentumStrategy(const StrategyParams& params, size_t window_size = 100)
        : params_(params)
        , position_{}
        , window_size_(window_size)
        , trade_idx_(0)
        , buy_volume_(0)
        , sell_volume_(0) {
        trade_prices_.resize(window_size, 0);
        trade_sides_.resize(window_size, 0);
        trade_volumes_.resize(window_size, 0);
    }
    
    HFT_HOT Signal on_quote(uint32_t symbol_id, const OrderBook<>& book,
                            Timestamp ts) noexcept override {
        // Momentum strategy primarily relies on trade flow
        return Signal::NONE;
    }
    
    HFT_HOT Signal on_trade(uint32_t symbol_id, Price price, Quantity qty,
                            uint8_t side, Timestamp ts) noexcept override {
        // Update rolling window
        const size_t idx = trade_idx_ % window_size_;
        
        // Remove old trade from totals
        if (trade_sides_[idx] == 1) {
            buy_volume_ -= trade_volumes_[idx];
        } else if (trade_sides_[idx] == 2) {
            sell_volume_ -= trade_volumes_[idx];
        }
        
        // Add new trade
        trade_prices_[idx] = price;
        trade_sides_[idx] = side;
        trade_volumes_[idx] = qty;
        
        if (side == 1) {  // Buy aggressor
            buy_volume_ += qty;
        } else if (side == 2) {  // Sell aggressor
            sell_volume_ += qty;
        }
        
        ++trade_idx_;
        
        // Calculate momentum signal
        if (trade_idx_ < window_size_) {
            return Signal::NONE;  // Not enough data
        }
        
        const Quantity total_volume = buy_volume_ + sell_volume_;
        if (total_volume == 0) return Signal::NONE;
        
        const double buy_ratio = static_cast<double>(buy_volume_) / total_volume;
        
        // Strong buy momentum
        if (buy_ratio > 0.65 && position_.quantity < params_.max_position) {
            return Signal::BUY;
        }
        
        // Strong sell momentum
        if (buy_ratio < 0.35 && position_.quantity > -params_.max_position) {
            return Signal::SELL;
        }
        
        return Signal::NONE;
    }
    
    void on_fill(const OrderResponse& response) noexcept override {
        if (response.filled_quantity > 0 && response.status <= 2) {
            // Determine side from order context
            Signal side = (response.filled_price <= signal_price_) ? Signal::BUY : Signal::SELL;
            position_.update_from_fill(side, response.filled_price, response.filled_quantity);
        }
    }
    
    void on_start() noexcept override {
        position_ = Position{};
        trade_idx_ = 0;
        buy_volume_ = 0;
        sell_volume_ = 0;
        std::fill(trade_prices_.begin(), trade_prices_.end(), 0);
        std::fill(trade_sides_.begin(), trade_sides_.end(), 0);
        std::fill(trade_volumes_.begin(), trade_volumes_.end(), 0);
    }
    
    void on_stop() noexcept override {}
    
    void warm() noexcept override {
        for (size_t i = 0; i < window_size_; ++i) {
            on_trade(0, to_fixed_price(100.0), 10, (i % 2) + 1, rdtscp());
        }
        on_start();
    }
    
    const Position& position() const noexcept { return position_; }

private:
    StrategyParams params_;
    Position position_;
    Price signal_price_;
    
    size_t window_size_;
    size_t trade_idx_;
    Quantity buy_volume_;
    Quantity sell_volume_;
    
    std::vector<Price> trade_prices_;
    std::vector<uint8_t> trade_sides_;
    std::vector<Quantity> trade_volumes_;
};

//==============================================================================
// STRATEGY ENGINE
//==============================================================================

/**
 * @brief Main trading engine coordinating market data, strategy, and execution
 * 
 * Pipeline: Market Data → Parser → Order Book → Strategy → Risk → Execution
 * Each stage communicates via SPSC queues for lock-free operation.
 */
class HFT_CACHE_ALIGNED StrategyEngine {
public:
    StrategyEngine(int numa_node = -1) 
        : running_(false)
        , numa_node_(numa_node)
        , order_id_counter_(0) {
        // Pin to NUMA node
        NumaAllocator::pin_thread_to_numa_node(numa_node);
    }
    
    /**
     * @brief Register a strategy
     */
    void add_strategy(std::shared_ptr<IStrategy> strategy) {
        strategies_.push_back(std::move(strategy));
    }
    
    /**
     * @brief Register a symbol
     */
    uint32_t register_symbol(const std::string& symbol) {
        const uint32_t id = hash_symbol(symbol.c_str(), symbol.c_str() + symbol.length());
        books_.register_symbol(id);
        symbol_names_[id] = symbol;
        return id;
    }
    
    /**
     * @brief Set execution callback
     */
    void set_execution_callback(std::function<void(const OrderRequest&)> callback) {
        execution_callback_ = std::move(callback);
    }
    
    /**
     * @brief Process a quote update
     */
    HFT_HOT void on_quote(const QuoteUpdate& quote) noexcept {
        const uint64_t start_ts = rdtscp();
        
        // Update order book
        auto* book = books_.get_book(quote.symbol_id);
        if (HFT_UNLIKELY(!book)) return;
        
        if (quote.bid_price != INVALID_PRICE) {
            book->update_bid(quote.bid_price, quote.bid_qty);
        }
        if (quote.ask_price != INVALID_PRICE) {
            book->update_ask(quote.ask_price, quote.ask_qty);
        }
        
        // Run strategies
        for (auto& strategy : strategies_) {
            const Signal signal = strategy->on_quote(quote.symbol_id, *book, quote.receive_ts);
            
            if (signal != Signal::NONE && signal != Signal::CANCEL) {
                process_signal(quote.symbol_id, signal, *book);
            }
        }
        
        // Record latency
        const uint64_t latency = rdtscp() - start_ts;
        update_latency_stats(latency);
    }
    
    /**
     * @brief Process a trade
     */
    HFT_HOT void on_trade(const TradeMessage& trade) noexcept {
        auto* book = books_.get_book(trade.symbol_id);
        if (HFT_UNLIKELY(!book)) return;
        
        // Update book (reduce qty at price)
        book->process_trade(trade.price, trade.quantity, trade.aggressor_side == 1);
        
        // Run strategies
        for (auto& strategy : strategies_) {
            const Signal signal = strategy->on_trade(trade.symbol_id, trade.price,
                                                     trade.quantity, trade.aggressor_side,
                                                     trade.receive_ts);
            
            if (signal != Signal::NONE) {
                process_signal(trade.symbol_id, signal, *book);
            }
        }
    }
    
    /**
     * @brief Process execution report
     */
    void on_execution(const OrderResponse& response) noexcept {
        for (auto& strategy : strategies_) {
            strategy->on_fill(response);
        }
    }
    
    /**
     * @brief Start the engine
     */
    void start() {
        running_ = true;
        
        // Warm up
        warm();
        
        for (auto& strategy : strategies_) {
            strategy->on_start();
        }
    }
    
    /**
     * @brief Stop the engine
     */
    void stop() {
        running_ = false;
        
        for (auto& strategy : strategies_) {
            strategy->on_stop();
        }
    }
    
    /**
     * @brief Pre-warm the engine
     */
    void warm() noexcept {
        books_.warm();
        
        for (auto& strategy : strategies_) {
            strategy->warm();
        }
        
        // Reset latency stats after warmup
        min_latency_ = std::numeric_limits<uint64_t>::max();
        max_latency_ = 0;
        total_latency_ = 0;
        latency_count_ = 0;
    }
    
    // Statistics
    uint64_t min_latency() const noexcept { return min_latency_; }
    uint64_t max_latency() const noexcept { return max_latency_; }
    double avg_latency() const noexcept {
        return latency_count_ > 0 ? 
               static_cast<double>(total_latency_) / latency_count_ : 0.0;
    }
    uint64_t message_count() const noexcept { return latency_count_; }

private:
    HFT_FORCE_INLINE void process_signal(uint32_t symbol_id, Signal signal,
                                         const OrderBook<>& book) noexcept {
        if (!execution_callback_) return;
        
        OrderRequest request{};
        request.symbol_id = symbol_id;
        request.client_order_id = ++order_id_counter_;
        request.side = signal;
        request.type = OrderType::IOC;
        request.timestamp = rdtscp();
        
        if (signal == Signal::BUY) {
            request.price = book.best_ask();
            request.quantity = std::min(Quantity(100), book.best_ask_qty());
        } else if (signal == Signal::SELL) {
            request.price = book.best_bid();
            request.quantity = std::min(Quantity(100), book.best_bid_qty());
        }
        
        if (request.price != INVALID_PRICE && request.quantity > 0) {
            execution_callback_(request);
        }
    }
    
    HFT_FORCE_INLINE void update_latency_stats(uint64_t latency) noexcept {
        if (latency < min_latency_) min_latency_ = latency;
        if (latency > max_latency_) max_latency_ = latency;
        total_latency_ += latency;
        ++latency_count_;
    }
    
    static uint32_t hash_symbol(const char* start, const char* end) noexcept {
        uint32_t hash = 2166136261u;
        while (start < end) {
            hash ^= static_cast<uint8_t>(*start++);
            hash *= 16777619u;
        }
        return hash;
    }

    std::atomic<bool> running_;
    int numa_node_;
    std::atomic<OrderId> order_id_counter_;
    
    OrderBookManager<1024> books_;
    std::vector<std::shared_ptr<IStrategy>> strategies_;
    std::unordered_map<uint32_t, std::string> symbol_names_;
    
    std::function<void(const OrderRequest&)> execution_callback_;
    
    // Latency statistics
    uint64_t min_latency_ = std::numeric_limits<uint64_t>::max();
    uint64_t max_latency_ = 0;
    uint64_t total_latency_ = 0;
    uint64_t latency_count_ = 0;
};

} // namespace strategy
} // namespace hft
