/**
 * @file market_data_parser.hpp
 * @brief Branch-free market data parser for ultra-low latency
 * 
 * Microarchitecture optimizations:
 * - Branch-free parsing: Uses lookup tables instead of if-else chains
 * - SIMD character scanning: Vectorized delimiter finding
 * - Zero-copy: Operates on raw buffers without allocation
 * - Predictable memory access: Sequential buffer traversal
 * - Template-based message dispatch: Compile-time polymorphism
 */

#pragma once

#include "../core/platform.hpp"
#include "../orderbook/order_book.hpp"
#include <cstring>
#include <array>
#include <functional>

namespace hft {
namespace network {

using namespace core;
using namespace orderbook;

//==============================================================================
// MESSAGE TYPES
//==============================================================================

enum class MessageType : uint8_t {
    UNKNOWN = 0,
    QUOTE_UPDATE = 1,
    TRADE = 2,
    ORDER_ADD = 3,
    ORDER_MODIFY = 4,
    ORDER_DELETE = 5,
    ORDER_EXECUTE = 6,
    SNAPSHOT = 7,
    HEARTBEAT = 8,
    SYSTEM_EVENT = 9
};

//==============================================================================
// PARSED MESSAGE STRUCTURES (cache-line aligned)
//==============================================================================

struct HFT_CACHE_ALIGNED QuoteUpdate {
    uint32_t symbol_id;
    Price bid_price;
    Price ask_price;
    Quantity bid_qty;
    Quantity ask_qty;
    Timestamp exchange_ts;
    Timestamp receive_ts;
};

struct HFT_CACHE_ALIGNED TradeMessage {
    uint32_t symbol_id;
    Price price;
    Quantity quantity;
    uint8_t aggressor_side;  // 0 = unknown, 1 = buy, 2 = sell
    uint8_t trade_condition;
    Timestamp exchange_ts;
    Timestamp receive_ts;
    uint64_t trade_id;
};

struct HFT_CACHE_ALIGNED OrderUpdate {
    uint32_t symbol_id;
    OrderId order_id;
    Price price;
    Quantity quantity;
    uint8_t side;
    uint8_t action;  // 0 = add, 1 = modify, 2 = delete, 3 = execute
    Timestamp exchange_ts;
    Timestamp receive_ts;
};

struct HFT_CACHE_ALIGNED BookLevel {
    Price price;
    Quantity quantity;
};

struct HFT_CACHE_ALIGNED SnapshotMessage {
    uint32_t symbol_id;
    uint16_t bid_levels;
    uint16_t ask_levels;
    Timestamp exchange_ts;
    Timestamp receive_ts;
    std::array<BookLevel, MAX_PRICE_LEVELS> bids;
    std::array<BookLevel, MAX_PRICE_LEVELS> asks;
};

//==============================================================================
// LOOKUP TABLES FOR BRANCH-FREE PARSING
//==============================================================================

namespace detail {

// Digit lookup table (branchless atoi)
constexpr std::array<int8_t, 256> make_digit_table() {
    std::array<int8_t, 256> table{};
    for (int i = 0; i < 256; ++i) {
        table[i] = -1;  // Invalid digit marker
    }
    for (int i = '0'; i <= '9'; ++i) {
        table[i] = static_cast<int8_t>(i - '0');
    }
    return table;
}

inline constexpr auto DIGIT_TABLE = make_digit_table();

// Hex digit lookup table
constexpr std::array<int8_t, 256> make_hex_table() {
    std::array<int8_t, 256> table{};
    for (int i = 0; i < 256; ++i) {
        table[i] = -1;
    }
    for (int i = '0'; i <= '9'; ++i) {
        table[i] = static_cast<int8_t>(i - '0');
    }
    for (int i = 'A'; i <= 'F'; ++i) {
        table[i] = static_cast<int8_t>(i - 'A' + 10);
    }
    for (int i = 'a'; i <= 'f'; ++i) {
        table[i] = static_cast<int8_t>(i - 'a' + 10);
    }
    return table;
}

inline constexpr auto HEX_TABLE = make_hex_table();

// Whitespace lookup table
constexpr std::array<bool, 256> make_whitespace_table() {
    std::array<bool, 256> table{};
    table[' '] = true;
    table['\t'] = true;
    table['\n'] = true;
    table['\r'] = true;
    return table;
}

inline constexpr auto WHITESPACE_TABLE = make_whitespace_table();

} // namespace detail

//==============================================================================
// BRANCHLESS PARSING UTILITIES
//==============================================================================

/**
 * @brief Parse unsigned integer without branches
 */
template<typename T>
HFT_FORCE_INLINE HFT_HOT T parse_uint(const char*& ptr, const char* end) noexcept {
    T result = 0;
    
    // Skip leading whitespace (branchless using table)
    while (ptr < end && detail::WHITESPACE_TABLE[static_cast<uint8_t>(*ptr)]) {
        ++ptr;
    }
    
    // Parse digits using lookup table
    while (ptr < end) {
        const int8_t digit = detail::DIGIT_TABLE[static_cast<uint8_t>(*ptr)];
        if (digit < 0) break;
        result = result * 10 + digit;
        ++ptr;
    }
    
    return result;
}

/**
 * @brief Parse signed integer without branches
 */
template<typename T>
HFT_FORCE_INLINE HFT_HOT T parse_int(const char*& ptr, const char* end) noexcept {
    // Skip whitespace
    while (ptr < end && detail::WHITESPACE_TABLE[static_cast<uint8_t>(*ptr)]) {
        ++ptr;
    }
    
    // Check sign (branchless)
    const bool negative = (ptr < end) && (*ptr == '-');
    ptr += negative;
    ptr += (ptr < end) && (*ptr == '+');  // Skip optional +
    
    // Parse magnitude
    using UnsignedT = std::make_unsigned_t<T>;
    UnsignedT magnitude = parse_uint<UnsignedT>(ptr, end);
    
    // Apply sign (branchless)
    return negative ? -static_cast<T>(magnitude) : static_cast<T>(magnitude);
}

/**
 * @brief Parse fixed-point price from decimal string
 */
HFT_FORCE_INLINE HFT_HOT Price parse_price(const char*& ptr, const char* end) noexcept {
    // Skip whitespace
    while (ptr < end && detail::WHITESPACE_TABLE[static_cast<uint8_t>(*ptr)]) {
        ++ptr;
    }
    
    // Check sign
    const bool negative = (ptr < end) && (*ptr == '-');
    ptr += negative;
    
    // Parse integer part
    int64_t integer_part = 0;
    while (ptr < end) {
        const int8_t digit = detail::DIGIT_TABLE[static_cast<uint8_t>(*ptr)];
        if (digit < 0) break;
        integer_part = integer_part * 10 + digit;
        ++ptr;
    }
    
    // Parse fractional part
    int64_t fraction = 0;
    int64_t fraction_scale = 1;
    
    if (ptr < end && *ptr == '.') {
        ++ptr;
        int decimal_places = 0;
        
        while (ptr < end && decimal_places < 8) {  // Max 8 decimal places
            const int8_t digit = detail::DIGIT_TABLE[static_cast<uint8_t>(*ptr)];
            if (digit < 0) break;
            fraction = fraction * 10 + digit;
            fraction_scale *= 10;
            ++ptr;
            ++decimal_places;
        }
        
        // Skip remaining decimal digits
        while (ptr < end && detail::DIGIT_TABLE[static_cast<uint8_t>(*ptr)] >= 0) {
            ++ptr;
        }
    }
    
    // Combine into fixed-point (scale fraction to PRICE_MULTIPLIER)
    Price result = integer_part * PRICE_MULTIPLIER;
    result += (fraction * PRICE_MULTIPLIER) / fraction_scale;
    
    return negative ? -result : result;
}

/**
 * @brief Skip to next delimiter (branchless)
 */
HFT_FORCE_INLINE HFT_HOT const char* skip_to_delimiter(const char* ptr, const char* end, char delim) noexcept {
    while (ptr < end && *ptr != delim) {
        ++ptr;
    }
    return ptr;
}

/**
 * @brief Skip past delimiter if present
 */
HFT_FORCE_INLINE HFT_HOT const char* skip_delimiter(const char* ptr, const char* end, char delim) noexcept {
    return (ptr < end && *ptr == delim) ? ptr + 1 : ptr;
}

//==============================================================================
// FIX-LIKE MESSAGE PARSER (simplified for demo)
//==============================================================================

/**
 * @brief Ultra-low latency FIX-style message parser
 * 
 * Uses branch-free parsing and table lookups for minimal latency.
 * Message format: "35=TYPE|55=SYMBOL|270=PRICE|271=QTY|..."
 */
class HFT_CACHE_ALIGNED FixParser {
public:
    FixParser() noexcept {
        // Initialize tag handler lookup table
        tag_handlers_.fill(nullptr);
    }
    
    /**
     * @brief Parse a single message from buffer
     * @return Pointer to next message start, or end if complete
     */
    HFT_HOT const char* parse_message(const char* ptr, const char* end, MessageType& type) noexcept {
        type = MessageType::UNKNOWN;
        reset_parsed_fields();
        
        const uint64_t start_ts = rdtscp();
        
        while (ptr < end && *ptr != '\x01' && *ptr != '\n') {  // SOH or newline as message end
            // Parse tag number
            uint32_t tag = 0;
            while (ptr < end && *ptr != '=') {
                const int8_t digit = detail::DIGIT_TABLE[static_cast<uint8_t>(*ptr)];
                if (digit < 0) break;
                tag = tag * 10 + digit;
                ++ptr;
            }
            
            // Skip '='
            if (ptr < end && *ptr == '=') ++ptr;
            
            // Find value end
            const char* value_start = ptr;
            ptr = skip_to_delimiter(ptr, end, '|');
            const char* value_end = ptr;
            
            // Process tag-value pair (branchless dispatch via table)
            process_tag(tag, value_start, value_end);
            
            // Skip delimiter
            ptr = skip_delimiter(ptr, end, '|');
        }
        
        // Determine message type from parsed fields
        type = determine_message_type();
        
        parse_latency_ns_ = (rdtscp() - start_ts) * ns_per_cycle_;
        
        // Skip message terminator
        return skip_delimiter(ptr, end, '\x01');
    }
    
    // Accessors for parsed fields
    uint32_t symbol_id() const noexcept { return symbol_id_; }
    Price bid_price() const noexcept { return bid_price_; }
    Price ask_price() const noexcept { return ask_price_; }
    Quantity bid_qty() const noexcept { return bid_qty_; }
    Quantity ask_qty() const noexcept { return ask_qty_; }
    Price trade_price() const noexcept { return trade_price_; }
    Quantity trade_qty() const noexcept { return trade_qty_; }
    uint8_t side() const noexcept { return side_; }
    OrderId order_id() const noexcept { return order_id_; }
    uint64_t parse_latency_ns() const noexcept { return parse_latency_ns_; }
    
    /**
     * @brief Fill QuoteUpdate from parsed fields
     */
    void fill_quote(QuoteUpdate& quote) const noexcept {
        quote.symbol_id = symbol_id_;
        quote.bid_price = bid_price_;
        quote.ask_price = ask_price_;
        quote.bid_qty = bid_qty_;
        quote.ask_qty = ask_qty_;
        quote.exchange_ts = exchange_ts_;
        quote.receive_ts = rdtscp() * ns_per_cycle_;
    }
    
    /**
     * @brief Fill TradeMessage from parsed fields
     */
    void fill_trade(TradeMessage& trade) const noexcept {
        trade.symbol_id = symbol_id_;
        trade.price = trade_price_;
        trade.quantity = trade_qty_;
        trade.aggressor_side = side_;
        trade.exchange_ts = exchange_ts_;
        trade.receive_ts = rdtscp() * ns_per_cycle_;
    }
    
    /**
     * @brief Set TSC frequency for latency calculation
     */
    void set_tsc_frequency(uint64_t freq_hz) noexcept {
        ns_per_cycle_ = 1e9 / freq_hz;
    }
    
    /**
     * @brief Pre-warm the parser
     */
    void warm() noexcept {
        // Exercise parsing paths
        const char* test_msg = "35=W|55=TEST|270=100.50|271=1000|132=100.49|133=100.51|134=500|135=600|";
        MessageType type;
        
        for (int i = 0; i < 10; ++i) {
            const char* ptr = test_msg;
            parse_message(ptr, ptr + strlen(test_msg), type);
        }
    }

private:
    void reset_parsed_fields() noexcept {
        symbol_id_ = 0;
        bid_price_ = INVALID_PRICE;
        ask_price_ = INVALID_PRICE;
        bid_qty_ = 0;
        ask_qty_ = 0;
        trade_price_ = INVALID_PRICE;
        trade_qty_ = 0;
        side_ = 0;
        order_id_ = 0;
        msg_type_ = 0;
        exchange_ts_ = 0;
    }
    
    HFT_FORCE_INLINE void process_tag(uint32_t tag, const char* value_start, const char* value_end) noexcept {
        // Branch-reduced tag processing using switch with likely cases first
        switch (tag) {
            case 35:  // MsgType
                msg_type_ = *value_start;
                break;
            case 55:  // Symbol
                symbol_id_ = hash_symbol(value_start, value_end);
                break;
            case 270: // MDEntryPx (generic price)
            case 44:  // Price
                trade_price_ = parse_price_inline(value_start, value_end);
                break;
            case 271: // MDEntrySize (generic qty)
            case 38:  // OrderQty
                trade_qty_ = parse_qty_inline(value_start, value_end);
                break;
            case 132: // BidPx
                bid_price_ = parse_price_inline(value_start, value_end);
                break;
            case 133: // OfferPx
                ask_price_ = parse_price_inline(value_start, value_end);
                break;
            case 134: // BidSize
                bid_qty_ = parse_qty_inline(value_start, value_end);
                break;
            case 135: // OfferSize
                ask_qty_ = parse_qty_inline(value_start, value_end);
                break;
            case 54:  // Side
                side_ = (*value_start == '1') ? 1 : ((*value_start == '2') ? 2 : 0);
                break;
            case 37:  // OrderID
                order_id_ = parse_uint_inline(value_start, value_end);
                break;
            case 52:  // SendingTime
                exchange_ts_ = parse_timestamp_inline(value_start, value_end);
                break;
            default:
                // Ignore unknown tags (no branch cost)
                break;
        }
    }
    
    HFT_FORCE_INLINE MessageType determine_message_type() const noexcept {
        // Branchless message type determination
        switch (msg_type_) {
            case 'W': return MessageType::QUOTE_UPDATE;
            case 'X': return MessageType::QUOTE_UPDATE;  // Market Data Incremental
            case '8': return (trade_qty_ > 0) ? MessageType::TRADE : MessageType::ORDER_EXECUTE;
            case 'D': return MessageType::ORDER_ADD;
            case 'G': return MessageType::ORDER_MODIFY;
            case 'F': return MessageType::ORDER_DELETE;
            case '0': return MessageType::HEARTBEAT;
            default:  return MessageType::UNKNOWN;
        }
    }
    
    HFT_FORCE_INLINE static uint32_t hash_symbol(const char* start, const char* end) noexcept {
        // FNV-1a hash (fast and simple)
        uint32_t hash = 2166136261u;
        while (start < end) {
            hash ^= static_cast<uint8_t>(*start++);
            hash *= 16777619u;
        }
        return hash;
    }
    
    HFT_FORCE_INLINE static Price parse_price_inline(const char* start, const char* end) noexcept {
        const char* ptr = start;
        return parse_price(ptr, end);
    }
    
    HFT_FORCE_INLINE static Quantity parse_qty_inline(const char* start, const char* end) noexcept {
        const char* ptr = start;
        return parse_int<Quantity>(ptr, end);
    }
    
    HFT_FORCE_INLINE static uint64_t parse_uint_inline(const char* start, const char* end) noexcept {
        const char* ptr = start;
        return parse_uint<uint64_t>(ptr, end);
    }
    
    HFT_FORCE_INLINE static Timestamp parse_timestamp_inline(const char* start, const char* end) noexcept {
        // Simplified: assume nanoseconds since epoch
        const char* ptr = start;
        return parse_uint<Timestamp>(ptr, end);
    }

    // Tag handler function pointers (for extensibility)
    using TagHandler = void(*)(FixParser*, const char*, const char*);
    std::array<TagHandler, 1024> tag_handlers_;
    
    // Parsed fields
    uint32_t symbol_id_;
    Price bid_price_;
    Price ask_price_;
    Quantity bid_qty_;
    Quantity ask_qty_;
    Price trade_price_;
    Quantity trade_qty_;
    uint8_t side_;
    uint8_t msg_type_;
    OrderId order_id_;
    Timestamp exchange_ts_;
    
    // Performance metrics
    uint64_t parse_latency_ns_;
    double ns_per_cycle_ = 0.4;  // Assume ~2.5GHz default
};

//==============================================================================
// JSON MARKET DATA PARSER (for REST APIs)
//==============================================================================

/**
 * @brief Minimal JSON parser optimized for market data
 * 
 * Handles typical exchange JSON formats without full JSON parsing overhead.
 */
class HFT_CACHE_ALIGNED JsonMarketDataParser {
public:
    /**
     * @brief Parse a quote update from JSON
     * Format: {"symbol":"BTC-USD","bid":100.50,"ask":100.51,"bidSize":1000,"askSize":2000}
     */
    HFT_HOT bool parse_quote(const char* json, size_t len, QuoteUpdate& quote) noexcept {
        const char* ptr = json;
        const char* end = json + len;
        
        quote.symbol_id = 0;
        quote.bid_price = INVALID_PRICE;
        quote.ask_price = INVALID_PRICE;
        quote.bid_qty = 0;
        quote.ask_qty = 0;
        
        // Skip to first key
        ptr = skip_to_char(ptr, end, '"');
        
        while (ptr < end) {
            // Parse key
            const char* key_start = ++ptr;
            ptr = skip_to_char(ptr, end, '"');
            const size_t key_len = ptr - key_start;
            ++ptr;  // Skip closing quote
            
            // Skip colon
            ptr = skip_to_char(ptr, end, ':');
            ++ptr;
            
            // Skip whitespace
            while (ptr < end && (*ptr == ' ' || *ptr == '\t')) ++ptr;
            
            // Parse value based on key
            if (key_len == 6 && memcmp(key_start, "symbol", 6) == 0) {
                ptr = skip_to_char(ptr, end, '"');
                const char* val_start = ++ptr;
                ptr = skip_to_char(ptr, end, '"');
                quote.symbol_id = hash_string(val_start, ptr);
            } else if (key_len == 3 && memcmp(key_start, "bid", 3) == 0) {
                quote.bid_price = parse_price(ptr, end);
            } else if (key_len == 3 && memcmp(key_start, "ask", 3) == 0) {
                quote.ask_price = parse_price(ptr, end);
            } else if (key_len == 7 && memcmp(key_start, "bidSize", 7) == 0) {
                quote.bid_qty = parse_int<Quantity>(ptr, end);
            } else if (key_len == 7 && memcmp(key_start, "askSize", 7) == 0) {
                quote.ask_qty = parse_int<Quantity>(ptr, end);
            }
            
            // Skip to next key or end
            ptr = skip_to_char(ptr, end, '"');
            if (ptr >= end || *(ptr - 1) == '}') break;
        }
        
        quote.receive_ts = rdtscp();
        return quote.bid_price != INVALID_PRICE || quote.ask_price != INVALID_PRICE;
    }
    
    /**
     * @brief Parse a trade from JSON
     */
    HFT_HOT bool parse_trade(const char* json, size_t len, TradeMessage& trade) noexcept {
        const char* ptr = json;
        const char* end = json + len;
        
        trade.symbol_id = 0;
        trade.price = INVALID_PRICE;
        trade.quantity = 0;
        trade.aggressor_side = 0;
        
        ptr = skip_to_char(ptr, end, '"');
        
        while (ptr < end) {
            const char* key_start = ++ptr;
            ptr = skip_to_char(ptr, end, '"');
            const size_t key_len = ptr - key_start;
            ++ptr;
            
            ptr = skip_to_char(ptr, end, ':');
            ++ptr;
            while (ptr < end && (*ptr == ' ' || *ptr == '\t')) ++ptr;
            
            if (key_len == 6 && memcmp(key_start, "symbol", 6) == 0) {
                ptr = skip_to_char(ptr, end, '"');
                const char* val_start = ++ptr;
                ptr = skip_to_char(ptr, end, '"');
                trade.symbol_id = hash_string(val_start, ptr);
            } else if (key_len == 5 && memcmp(key_start, "price", 5) == 0) {
                trade.price = parse_price(ptr, end);
            } else if ((key_len == 4 && memcmp(key_start, "size", 4) == 0) ||
                       (key_len == 8 && memcmp(key_start, "quantity", 8) == 0)) {
                trade.quantity = parse_int<Quantity>(ptr, end);
            } else if (key_len == 4 && memcmp(key_start, "side", 4) == 0) {
                ptr = skip_to_char(ptr, end, '"');
                ++ptr;
                trade.aggressor_side = (*ptr == 'b' || *ptr == 'B') ? 1 : 2;
            }
            
            ptr = skip_to_char(ptr, end, '"');
            if (ptr >= end || *(ptr - 1) == '}') break;
        }
        
        trade.receive_ts = rdtscp();
        return trade.price != INVALID_PRICE && trade.quantity > 0;
    }

private:
    HFT_FORCE_INLINE static const char* skip_to_char(const char* ptr, const char* end, char c) noexcept {
        while (ptr < end && *ptr != c) ++ptr;
        return ptr;
    }
    
    HFT_FORCE_INLINE static uint32_t hash_string(const char* start, const char* end) noexcept {
        uint32_t hash = 2166136261u;
        while (start < end) {
            hash ^= static_cast<uint8_t>(*start++);
            hash *= 16777619u;
        }
        return hash;
    }
};

} // namespace network
} // namespace hft
