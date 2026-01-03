/**
 * @file order_book.hpp
 * @brief Ultra-low latency order book with Structure of Arrays (SoA) layout
 * 
 * Microarchitecture optimizations:
 * - SoA layout: Separates hot and cold data for cache efficiency
 * - Price levels in arrays: Sequential memory access for SIMD and prefetching
 * - Branchless updates: Minimizes branch mispredictions
 * - Pre-allocated memory: No runtime allocation in hot path
 * - Compact representation: Fits more levels in cache
 */

#pragma once

#include "../core/platform.hpp"
#include "../core/memory_pool.hpp"
#include <array>
#include <limits>
#include <algorithm>

namespace hft {
namespace orderbook {

using namespace core;

//==============================================================================
// ORDER BOOK CONSTANTS
//==============================================================================

constexpr size_t MAX_PRICE_LEVELS = 256;  // Typically top 256 levels are enough
constexpr size_t MAX_ORDERS_PER_LEVEL = 1024;
constexpr Price INVALID_PRICE = std::numeric_limits<Price>::max();
constexpr Quantity INVALID_QTY = 0;

//==============================================================================
// ORDER STRUCTURE (kept small for cache efficiency)
//==============================================================================

struct HFT_CACHE_ALIGNED Order {
    OrderId id;
    Price price;
    Quantity quantity;
    Timestamp timestamp;
    uint8_t side;  // 0 = buy, 1 = sell
    uint8_t type;  // 0 = limit, 1 = market, etc.
    uint16_t flags;
    uint32_t reserved;
};

static_assert(sizeof(Order) == 64, "Order should fit in one cache line");

//==============================================================================
// PRICE LEVEL - Structure of Arrays (SoA) for cache efficiency
//==============================================================================

/**
 * @brief Price level using SoA layout
 * 
 * Instead of: struct { Price price; Quantity qty; OrderCount count; } levels[N];
 * We use:     Price prices[N]; Quantity quantities[N]; OrderCount counts[N];
 * 
 * This allows:
 * - Scanning prices without loading quantities (better cache utilization)
 * - SIMD operations on price arrays
 * - Prefetching next price while processing current
 */
template<size_t MaxLevels = MAX_PRICE_LEVELS>
struct alignas(CACHE_LINE_SIZE) PriceLevelsSoA {
    // Hot data: prices (frequently compared)
    alignas(CACHE_LINE_SIZE) std::array<Price, MaxLevels> prices;
    
    // Warm data: quantities (loaded when level matches)
    alignas(CACHE_LINE_SIZE) std::array<Quantity, MaxLevels> quantities;
    
    // Cold data: order counts (rarely needed in hot path)
    alignas(CACHE_LINE_SIZE) std::array<uint32_t, MaxLevels> order_counts;
    
    // Number of active levels
    uint32_t count = 0;
    
    void clear() noexcept {
        count = 0;
        // Only need to invalidate prices for empty check
        prices.fill(INVALID_PRICE);
        quantities.fill(0);
        order_counts.fill(0);
    }
    
    /**
     * @brief Find level index for price using branchless binary search
     */
    HFT_FORCE_INLINE HFT_HOT uint32_t find_price_index(Price price, bool ascending) const noexcept {
        if (count == 0) return 0;
        
        // Branchless binary search
        uint32_t lo = 0;
        uint32_t hi = count;
        
        while (lo < hi) {
            const uint32_t mid = lo + (hi - lo) / 2;
            HFT_PREFETCH_READ(&prices[mid + (hi - lo) / 4]);  // Prefetch next comparison
            
            // Branchless comparison
            const bool cmp = ascending ? (prices[mid] < price) : (prices[mid] > price);
            lo = cmp ? mid + 1 : lo;
            hi = cmp ? hi : mid;
        }
        
        return lo;
    }
    
    /**
     * @brief Insert or update price level
     * @return Index where level was inserted/updated
     */
    HFT_HOT uint32_t insert_or_update(Price price, Quantity qty, bool ascending) noexcept {
        const uint32_t idx = find_price_index(price, ascending);
        
        // Check if price exists at index
        if (idx < count && prices[idx] == price) {
            quantities[idx] = qty;
            return idx;
        }
        
        // Insert new level (shift elements)
        if (count < MaxLevels) {
            // Shift elements to make room
            for (uint32_t i = count; i > idx; --i) {
                prices[i] = prices[i - 1];
                quantities[i] = quantities[i - 1];
                order_counts[i] = order_counts[i - 1];
            }
            
            prices[idx] = price;
            quantities[idx] = qty;
            order_counts[idx] = 1;
            ++count;
        }
        
        return idx;
    }
    
    /**
     * @brief Remove price level
     */
    HFT_HOT bool remove(Price price, bool ascending) noexcept {
        const uint32_t idx = find_price_index(price, ascending);
        
        if (idx >= count || prices[idx] != price) {
            return false;
        }
        
        // Shift elements
        for (uint32_t i = idx; i < count - 1; ++i) {
            prices[i] = prices[i + 1];
            quantities[i] = quantities[i + 1];
            order_counts[i] = order_counts[i + 1];
        }
        --count;
        
        return true;
    }
};

//==============================================================================
// ORDER BOOK
//==============================================================================

/**
 * @brief High-performance order book with SoA layout and branchless operations
 * 
 * @tparam MaxLevels Maximum price levels per side
 */
template<size_t MaxLevels = MAX_PRICE_LEVELS>
class alignas(CACHE_LINE_SIZE) OrderBook {
public:
    OrderBook() noexcept {
        bids_.clear();
        asks_.clear();
    }
    
    //==========================================================================
    // MARKET DATA ACCESS (Hot path - must be ultra-fast)
    //==========================================================================
    
    /**
     * @brief Get best bid price
     */
    HFT_FORCE_INLINE HFT_HOT Price best_bid() const noexcept {
        return HFT_LIKELY(bids_.count > 0) ? bids_.prices[0] : INVALID_PRICE;
    }
    
    /**
     * @brief Get best ask price
     */
    HFT_FORCE_INLINE HFT_HOT Price best_ask() const noexcept {
        return HFT_LIKELY(asks_.count > 0) ? asks_.prices[0] : INVALID_PRICE;
    }
    
    /**
     * @brief Get bid quantity at best price
     */
    HFT_FORCE_INLINE HFT_HOT Quantity best_bid_qty() const noexcept {
        return HFT_LIKELY(bids_.count > 0) ? bids_.quantities[0] : 0;
    }
    
    /**
     * @brief Get ask quantity at best price
     */
    HFT_FORCE_INLINE HFT_HOT Quantity best_ask_qty() const noexcept {
        return HFT_LIKELY(asks_.count > 0) ? asks_.quantities[0] : 0;
    }
    
    /**
     * @brief Get spread (ask - bid)
     */
    HFT_FORCE_INLINE HFT_HOT Price spread() const noexcept {
        const Price bid = best_bid();
        const Price ask = best_ask();
        return (bid != INVALID_PRICE && ask != INVALID_PRICE) ? (ask - bid) : INVALID_PRICE;
    }
    
    /**
     * @brief Get mid price
     */
    HFT_FORCE_INLINE HFT_HOT Price mid_price() const noexcept {
        const Price bid = best_bid();
        const Price ask = best_ask();
        return (bid != INVALID_PRICE && ask != INVALID_PRICE) ? ((bid + ask) / 2) : INVALID_PRICE;
    }
    
    /**
     * @brief Get bid price at level (0 = best)
     */
    HFT_FORCE_INLINE HFT_HOT Price bid_price(uint32_t level) const noexcept {
        return HFT_LIKELY(level < bids_.count) ? bids_.prices[level] : INVALID_PRICE;
    }
    
    /**
     * @brief Get ask price at level (0 = best)
     */
    HFT_FORCE_INLINE HFT_HOT Price ask_price(uint32_t level) const noexcept {
        return HFT_LIKELY(level < asks_.count) ? asks_.prices[level] : INVALID_PRICE;
    }
    
    /**
     * @brief Get bid quantity at level
     */
    HFT_FORCE_INLINE HFT_HOT Quantity bid_qty(uint32_t level) const noexcept {
        return HFT_LIKELY(level < bids_.count) ? bids_.quantities[level] : 0;
    }
    
    /**
     * @brief Get ask quantity at level
     */
    HFT_FORCE_INLINE HFT_HOT Quantity ask_qty(uint32_t level) const noexcept {
        return HFT_LIKELY(level < asks_.count) ? asks_.quantities[level] : 0;
    }
    
    /**
     * @brief Calculate volume-weighted average price for quantity
     */
    HFT_HOT Price vwap_bid(Quantity target_qty) const noexcept {
        if (HFT_UNLIKELY(target_qty <= 0 || bids_.count == 0)) {
            return INVALID_PRICE;
        }
        
        int64_t total_value = 0;
        Quantity remaining = target_qty;
        
        for (uint32_t i = 0; i < bids_.count && remaining > 0; ++i) {
            const Quantity fill = std::min(remaining, bids_.quantities[i]);
            total_value += fill * bids_.prices[i];
            remaining -= fill;
        }
        
        if (remaining > 0) return INVALID_PRICE;
        return static_cast<Price>(total_value / target_qty);
    }
    
    HFT_HOT Price vwap_ask(Quantity target_qty) const noexcept {
        if (HFT_UNLIKELY(target_qty <= 0 || asks_.count == 0)) {
            return INVALID_PRICE;
        }
        
        int64_t total_value = 0;
        Quantity remaining = target_qty;
        
        for (uint32_t i = 0; i < asks_.count && remaining > 0; ++i) {
            const Quantity fill = std::min(remaining, asks_.quantities[i]);
            total_value += fill * asks_.prices[i];
            remaining -= fill;
        }
        
        if (remaining > 0) return INVALID_PRICE;
        return static_cast<Price>(total_value / target_qty);
    }
    
    //==========================================================================
    // ORDER BOOK UPDATES
    //==========================================================================
    
    /**
     * @brief Update bid level (insert, update, or remove)
     */
    HFT_HOT void update_bid(Price price, Quantity qty) noexcept {
        if (qty == 0) {
            bids_.remove(price, false);  // Bids sorted descending
        } else {
            bids_.insert_or_update(price, qty, false);
        }
    }
    
    /**
     * @brief Update ask level
     */
    HFT_HOT void update_ask(Price price, Quantity qty) noexcept {
        if (qty == 0) {
            asks_.remove(price, true);  // Asks sorted ascending
        } else {
            asks_.insert_or_update(price, qty, true);
        }
    }
    
    /**
     * @brief Process trade (reduce quantity at price level)
     */
    HFT_HOT void process_trade(Price price, Quantity qty, bool is_bid) noexcept {
        auto& levels = is_bid ? bids_ : asks_;
        const bool ascending = !is_bid;
        const uint32_t idx = levels.find_price_index(price, ascending);
        
        if (idx < levels.count && levels.prices[idx] == price) {
            levels.quantities[idx] -= qty;
            if (levels.quantities[idx] <= 0) {
                levels.remove(price, ascending);
            }
        }
    }
    
    /**
     * @brief Clear all levels
     */
    void clear() noexcept {
        bids_.clear();
        asks_.clear();
    }
    
    /**
     * @brief Get number of bid levels
     */
    uint32_t bid_levels() const noexcept { return bids_.count; }
    
    /**
     * @brief Get number of ask levels
     */
    uint32_t ask_levels() const noexcept { return asks_.count; }
    
    //==========================================================================
    // BOOK IMBALANCE METRICS (Strategy signals)
    //==========================================================================
    
    /**
     * @brief Calculate order book imbalance at top N levels
     * @return Value between -1 (all asks) and +1 (all bids)
     */
    HFT_HOT double imbalance(uint32_t levels = 1) const noexcept {
        Quantity bid_qty = 0;
        Quantity ask_qty = 0;
        
        for (uint32_t i = 0; i < levels; ++i) {
            bid_qty += bid_qty_at(i);
            ask_qty += ask_qty_at(i);
        }
        
        const Quantity total = bid_qty + ask_qty;
        if (total == 0) return 0.0;
        
        return static_cast<double>(bid_qty - ask_qty) / total;
    }
    
    /**
     * @brief Calculate weighted mid price (microstructure signal)
     */
    HFT_HOT Price weighted_mid() const noexcept {
        const Price bid = best_bid();
        const Price ask = best_ask();
        const Quantity bid_q = best_bid_qty();
        const Quantity ask_q = best_ask_qty();
        
        if (bid == INVALID_PRICE || ask == INVALID_PRICE) {
            return INVALID_PRICE;
        }
        
        const Quantity total = bid_q + ask_q;
        if (total == 0) return (bid + ask) / 2;
        
        // Weighted towards the side with less liquidity
        return static_cast<Price>((bid * ask_q + ask * bid_q) / total);
    }
    
    //==========================================================================
    // PRE-WARMING
    //==========================================================================
    
    /**
     * @brief Pre-warm the order book to prime caches and branch predictor
     */
    void warm() noexcept {
        // Touch all cache lines
        for (size_t i = 0; i < MaxLevels; i += CACHE_LINE_SIZE / sizeof(Price)) {
            HFT_PREFETCH_WRITE(&bids_.prices[i]);
            HFT_PREFETCH_WRITE(&asks_.prices[i]);
        }
        
        // Exercise hot paths
        for (int i = 0; i < 10; ++i) {
            const Price price = to_fixed_price(100.0 + i * 0.01);
            const Quantity qty = 100;
            
            update_bid(price, qty);
            update_ask(price + 100, qty);
            
            // Exercise reads
            (void)best_bid();
            (void)best_ask();
            (void)spread();
            (void)imbalance();
        }
        
        clear();
    }

private:
    HFT_FORCE_INLINE Quantity bid_qty_at(uint32_t level) const noexcept {
        return HFT_LIKELY(level < bids_.count) ? bids_.quantities[level] : 0;
    }
    
    HFT_FORCE_INLINE Quantity ask_qty_at(uint32_t level) const noexcept {
        return HFT_LIKELY(level < asks_.count) ? asks_.quantities[level] : 0;
    }

    // Separate cache lines for bids and asks to prevent false sharing
    HFT_CACHE_ALIGNED PriceLevelsSoA<MaxLevels> bids_;
    HFT_CACHE_ALIGNED PriceLevelsSoA<MaxLevels> asks_;
};

//==============================================================================
// MULTI-SYMBOL ORDER BOOK MANAGER
//==============================================================================

/**
 * @brief Manages multiple order books with O(1) symbol lookup
 * 
 * @tparam MaxSymbols Maximum number of symbols
 * @tparam MaxLevels Maximum levels per book
 */
template<size_t MaxSymbols = 1024, size_t MaxLevels = MAX_PRICE_LEVELS>
class alignas(CACHE_LINE_SIZE) OrderBookManager {
public:
    using Book = OrderBook<MaxLevels>;
    
    OrderBookManager() noexcept {
        symbol_to_index_.fill(INVALID_INDEX);
        next_index_ = 0;
    }
    
    /**
     * @brief Get or create order book for symbol
     * @param symbol_id Numeric symbol identifier (pre-computed hash)
     */
    HFT_FORCE_INLINE HFT_HOT Book* get_book(uint32_t symbol_id) noexcept {
        const uint32_t slot = symbol_id & (MaxSymbols - 1);
        const uint32_t idx = symbol_to_index_[slot];
        
        if (HFT_LIKELY(idx != INVALID_INDEX)) {
            return &books_[idx];
        }
        
        return nullptr;
    }
    
    /**
     * @brief Register a new symbol
     */
    Book* register_symbol(uint32_t symbol_id) noexcept {
        const uint32_t slot = symbol_id & (MaxSymbols - 1);
        
        if (symbol_to_index_[slot] != INVALID_INDEX) {
            return &books_[symbol_to_index_[slot]];
        }
        
        if (next_index_ >= MaxSymbols) {
            return nullptr;
        }
        
        const uint32_t idx = next_index_++;
        symbol_to_index_[slot] = idx;
        symbol_ids_[idx] = symbol_id;
        return &books_[idx];
    }
    
    /**
     * @brief Pre-warm all registered books
     */
    void warm() noexcept {
        for (uint32_t i = 0; i < next_index_; ++i) {
            books_[i].warm();
        }
    }

private:
    static constexpr uint32_t INVALID_INDEX = std::numeric_limits<uint32_t>::max();
    
    HFT_CACHE_ALIGNED std::array<uint32_t, MaxSymbols> symbol_to_index_;
    HFT_CACHE_ALIGNED std::array<uint32_t, MaxSymbols> symbol_ids_;
    HFT_CACHE_ALIGNED std::array<Book, MaxSymbols> books_;
    uint32_t next_index_;
};

} // namespace orderbook
} // namespace hft
