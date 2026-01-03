/**
 * @file spsc_queue.hpp
 * @brief Lock-free Single Producer Single Consumer (SPSC) Queue
 * 
 * Implements a bounded SPSC queue optimized for HFT:
 * - Lock-free: No mutex contention, constant-time operations
 * - Cache-aligned: Prevents false sharing between producer and consumer
 * - Zero-copy: Elements stored contiguously for cache efficiency
 * - Wait-free: Both push and pop are wait-free with bounded steps
 * 
 * Based on principles from "Why Microarchitecture Matters More Than Algorithms in HFT"
 */

#pragma once

#include "platform.hpp"
#include <array>
#include <atomic>
#include <optional>
#include <type_traits>

namespace hft {
namespace core {

/**
 * @brief Lock-free SPSC Queue with cache-line separation
 * 
 * @tparam T Element type (should be trivially copyable for best performance)
 * @tparam Capacity Queue capacity (must be power of 2 for efficient modulo)
 */
template<typename T, size_t Capacity>
class alignas(CACHE_LINE_SIZE) SPSCQueue {
    static_assert(is_power_of_two(Capacity), "Capacity must be a power of 2");
    static_assert(Capacity >= 2, "Capacity must be at least 2");

public:
    SPSCQueue() noexcept : head_(0), tail_(0) {
        static_assert(std::is_trivially_destructible_v<T>,
            "Element type should be trivially destructible for HFT performance");
    }

    ~SPSCQueue() = default;

    // Non-copyable, non-movable (cache-line alignment would be invalidated)
    SPSCQueue(const SPSCQueue&) = delete;
    SPSCQueue& operator=(const SPSCQueue&) = delete;
    SPSCQueue(SPSCQueue&&) = delete;
    SPSCQueue& operator=(SPSCQueue&&) = delete;

    /**
     * @brief Push element to queue (producer side only)
     * @return true if successful, false if queue is full
     */
    template<typename U>
    HFT_FORCE_INLINE HFT_HOT bool push(U&& item) noexcept {
        const size_t current_tail = tail_.load(std::memory_order_relaxed);
        const size_t next_tail = (current_tail + 1) & MASK;
        
        // Check if queue is full
        if (HFT_UNLIKELY(next_tail == head_.load(std::memory_order_acquire))) {
            return false;
        }
        
        // Store the item
        buffer_[current_tail] = std::forward<U>(item);
        
        // Publish the item (release ensures item is visible before tail update)
        tail_.store(next_tail, std::memory_order_release);
        return true;
    }

    /**
     * @brief Emplace element directly in queue (producer side only)
     * @return true if successful, false if queue is full
     */
    template<typename... Args>
    HFT_FORCE_INLINE HFT_HOT bool emplace(Args&&... args) noexcept {
        const size_t current_tail = tail_.load(std::memory_order_relaxed);
        const size_t next_tail = (current_tail + 1) & MASK;
        
        if (HFT_UNLIKELY(next_tail == head_.load(std::memory_order_acquire))) {
            return false;
        }
        
        new (&buffer_[current_tail]) T(std::forward<Args>(args)...);
        tail_.store(next_tail, std::memory_order_release);
        return true;
    }

    /**
     * @brief Pop element from queue (consumer side only)
     * @return Optional containing element if available
     */
    HFT_FORCE_INLINE HFT_HOT std::optional<T> pop() noexcept {
        const size_t current_head = head_.load(std::memory_order_relaxed);
        
        // Check if queue is empty
        if (HFT_UNLIKELY(current_head == tail_.load(std::memory_order_acquire))) {
            return std::nullopt;
        }
        
        // Load the item
        T item = std::move(buffer_[current_head]);
        
        // Advance head (release ensures item is consumed before head update)
        head_.store((current_head + 1) & MASK, std::memory_order_release);
        return item;
    }

    /**
     * @brief Peek at front element without removing (consumer side only)
     * @return Pointer to front element or nullptr if empty
     */
    HFT_FORCE_INLINE const T* peek() const noexcept {
        const size_t current_head = head_.load(std::memory_order_relaxed);
        
        if (HFT_UNLIKELY(current_head == tail_.load(std::memory_order_acquire))) {
            return nullptr;
        }
        
        return &buffer_[current_head];
    }

    /**
     * @brief Check if queue is empty
     */
    HFT_FORCE_INLINE bool empty() const noexcept {
        return head_.load(std::memory_order_acquire) == 
               tail_.load(std::memory_order_acquire);
    }

    /**
     * @brief Get approximate size (may be stale due to concurrent access)
     */
    HFT_FORCE_INLINE size_t size_approx() const noexcept {
        const size_t tail = tail_.load(std::memory_order_acquire);
        const size_t head = head_.load(std::memory_order_acquire);
        return (tail - head) & MASK;
    }

    /**
     * @brief Get capacity
     */
    static constexpr size_t capacity() noexcept {
        return Capacity - 1;  // One slot reserved for empty/full distinction
    }

    /**
     * @brief Pre-warm the queue to prime cache and branch predictor
     */
    void warm() noexcept {
        // Touch all cache lines
        for (size_t i = 0; i < Capacity; i += CACHE_LINE_SIZE / sizeof(T)) {
            HFT_PREFETCH_WRITE(&buffer_[i]);
        }
        
        // Exercise the hot paths a few times
        T dummy{};
        for (int i = 0; i < 10; ++i) {
            push(dummy);
            pop();
        }
    }

private:
    static constexpr size_t MASK = Capacity - 1;

    // Producer writes tail_, consumer reads tail_ (on different cache lines)
    // Consumer writes head_, producer reads head_ (on different cache lines)
    
    // Cache line 1: Head index (owned by consumer)
    HFT_CACHE_ALIGNED std::atomic<size_t> head_;
    
    // Cache line 2: Tail index (owned by producer)
    HFT_CACHE_ALIGNED std::atomic<size_t> tail_;
    
    // Cache line 3+: Data buffer
    HFT_CACHE_ALIGNED std::array<T, Capacity> buffer_;
};

/**
 * @brief Multi-element batch SPSC queue for higher throughput
 * 
 * Optimizes for batched operations to amortize atomic overhead
 */
template<typename T, size_t Capacity, size_t BatchSize = 8>
class alignas(CACHE_LINE_SIZE) BatchSPSCQueue {
    static_assert(is_power_of_two(Capacity), "Capacity must be power of 2");
    static_assert(BatchSize <= Capacity / 4, "BatchSize too large");

public:
    BatchSPSCQueue() noexcept : head_(0), tail_(0), cached_head_(0), cached_tail_(0) {}

    /**
     * @brief Push batch of elements
     * @param items Pointer to array of items
     * @param count Number of items to push
     * @return Number of items actually pushed
     */
    HFT_HOT size_t push_batch(const T* items, size_t count) noexcept {
        const size_t current_tail = tail_.load(std::memory_order_relaxed);
        
        // Refresh cached head if needed
        size_t available = (cached_head_ - current_tail - 1) & MASK;
        if (available < count) {
            cached_head_ = head_.load(std::memory_order_acquire);
            available = (cached_head_ - current_tail - 1) & MASK;
        }
        
        count = std::min(count, available);
        if (HFT_UNLIKELY(count == 0)) return 0;
        
        // Copy items
        for (size_t i = 0; i < count; ++i) {
            buffer_[(current_tail + i) & MASK] = items[i];
        }
        
        tail_.store((current_tail + count) & MASK, std::memory_order_release);
        return count;
    }

    /**
     * @brief Pop batch of elements
     * @param items Output array
     * @param max_count Maximum items to pop
     * @return Number of items popped
     */
    HFT_HOT size_t pop_batch(T* items, size_t max_count) noexcept {
        const size_t current_head = head_.load(std::memory_order_relaxed);
        
        // Refresh cached tail if needed
        size_t available = (cached_tail_ - current_head) & MASK;
        if (available < max_count) {
            cached_tail_ = tail_.load(std::memory_order_acquire);
            available = (cached_tail_ - current_head) & MASK;
        }
        
        size_t count = std::min(max_count, available);
        if (HFT_UNLIKELY(count == 0)) return 0;
        
        // Copy items
        for (size_t i = 0; i < count; ++i) {
            items[i] = buffer_[(current_head + i) & MASK];
        }
        
        head_.store((current_head + count) & MASK, std::memory_order_release);
        return count;
    }

private:
    static constexpr size_t MASK = Capacity - 1;

    HFT_CACHE_ALIGNED std::atomic<size_t> head_;
    size_t cached_head_;
    
    HFT_CACHE_ALIGNED std::atomic<size_t> tail_;
    size_t cached_tail_;
    
    HFT_CACHE_ALIGNED std::array<T, Capacity> buffer_;
};

} // namespace core
} // namespace hft
