/**
 * @file platform.hpp
 * @brief Platform-specific definitions and compiler intrinsics for HFT microarchitecture optimization
 * 
 * This file provides low-level platform abstractions following the principles from:
 * "Why Microarchitecture Matters More Than Algorithms in High-Frequency Trading"
 * 
 * Key optimizations:
 * - Cache line alignment (64 bytes)
 * - Branch prediction hints
 * - Memory barriers and fences
 * - CPU affinity and NUMA awareness
 * - Compiler intrinsics for performance
 */

#pragma once

#include <cstdint>
#include <cstddef>
#include <atomic>
#include <new>

namespace hft {
namespace core {

//==============================================================================
// CACHE LINE CONFIGURATION
// Prevents false sharing by ensuring hot data is on separate cache lines
//==============================================================================

#if defined(__cpp_lib_hardware_interference_size)
    constexpr size_t CACHE_LINE_SIZE = std::hardware_destructive_interference_size;
#else
    constexpr size_t CACHE_LINE_SIZE = 64;  // Most common cache line size
#endif

// Cache line alignment attribute for structs and variables
#define HFT_CACHE_ALIGNED alignas(hft::core::CACHE_LINE_SIZE)

// Padding to prevent false sharing
#define HFT_CACHE_PAD char _padding_[hft::core::CACHE_LINE_SIZE]

//==============================================================================
// BRANCH PREDICTION HINTS
// Reduces pipeline stalls by hinting the likely execution path
// Misprediction penalty: ~10-20 cycles
//==============================================================================

#if defined(__GNUC__) || defined(__clang__)
    #define HFT_LIKELY(x)   __builtin_expect(!!(x), 1)
    #define HFT_UNLIKELY(x) __builtin_expect(!!(x), 0)
#else
    #define HFT_LIKELY(x)   (x)
    #define HFT_UNLIKELY(x) (x)
#endif

//==============================================================================
// PREFETCH HINTS
// Pre-loads data into cache before it's needed
//==============================================================================

#if defined(__GNUC__) || defined(__clang__)
    // Read prefetch with temporal locality (data will be reused)
    #define HFT_PREFETCH_READ(addr)  __builtin_prefetch((addr), 0, 3)
    // Write prefetch with temporal locality
    #define HFT_PREFETCH_WRITE(addr) __builtin_prefetch((addr), 1, 3)
    // Non-temporal prefetch (data won't be reused soon)
    #define HFT_PREFETCH_NTA(addr)   __builtin_prefetch((addr), 0, 0)
#else
    #define HFT_PREFETCH_READ(addr)
    #define HFT_PREFETCH_WRITE(addr)
    #define HFT_PREFETCH_NTA(addr)
#endif

//==============================================================================
// MEMORY BARRIERS
// Ensures memory operations are ordered correctly for lock-free algorithms
//==============================================================================

#if defined(__GNUC__) || defined(__clang__)
    #define HFT_COMPILER_BARRIER() asm volatile("" ::: "memory")
    #if defined(__x86_64__) || defined(__i386__)
        #define HFT_MEMORY_FENCE()   asm volatile("mfence" ::: "memory")
        #define HFT_LOAD_FENCE()     asm volatile("lfence" ::: "memory")
        #define HFT_STORE_FENCE()    asm volatile("sfence" ::: "memory")
    #elif defined(__aarch64__)
        #define HFT_MEMORY_FENCE()   asm volatile("dmb ish" ::: "memory")
        #define HFT_LOAD_FENCE()     asm volatile("dmb ishld" ::: "memory")
        #define HFT_STORE_FENCE()    asm volatile("dmb ishst" ::: "memory")
    #else
        #define HFT_MEMORY_FENCE()   std::atomic_thread_fence(std::memory_order_seq_cst)
        #define HFT_LOAD_FENCE()     std::atomic_thread_fence(std::memory_order_acquire)
        #define HFT_STORE_FENCE()    std::atomic_thread_fence(std::memory_order_release)
    #endif
#else
    #define HFT_COMPILER_BARRIER()
    #define HFT_MEMORY_FENCE()   std::atomic_thread_fence(std::memory_order_seq_cst)
    #define HFT_LOAD_FENCE()     std::atomic_thread_fence(std::memory_order_acquire)
    #define HFT_STORE_FENCE()    std::atomic_thread_fence(std::memory_order_release)
#endif

//==============================================================================
// FUNCTION ATTRIBUTES
//==============================================================================

#if defined(__GNUC__) || defined(__clang__)
    #define HFT_FORCE_INLINE __attribute__((always_inline)) inline
    #define HFT_NOINLINE     __attribute__((noinline))
    #define HFT_HOT          __attribute__((hot))
    #define HFT_COLD         __attribute__((cold))
    #define HFT_PURE         __attribute__((pure))
    #define HFT_CONST        __attribute__((const))
    #define HFT_RESTRICT     __restrict__
#elif defined(_MSC_VER)
    #define HFT_FORCE_INLINE __forceinline
    #define HFT_NOINLINE     __declspec(noinline)
    #define HFT_HOT
    #define HFT_COLD
    #define HFT_PURE
    #define HFT_CONST
    #define HFT_RESTRICT     __restrict
#else
    #define HFT_FORCE_INLINE inline
    #define HFT_NOINLINE
    #define HFT_HOT
    #define HFT_COLD
    #define HFT_PURE
    #define HFT_CONST
    #define HFT_RESTRICT
#endif

//==============================================================================
// TIMESTAMP UTILITIES
// Nanosecond precision timing using RDTSC/RDTSCP on x86 or clock_gettime
//==============================================================================

#if defined(__x86_64__) || defined(__i386__)
    HFT_FORCE_INLINE uint64_t rdtsc() noexcept {
        uint32_t lo, hi;
        asm volatile("rdtsc" : "=a"(lo), "=d"(hi));
        return (static_cast<uint64_t>(hi) << 32) | lo;
    }
    
    // RDTSCP includes serialization, better for timing
    HFT_FORCE_INLINE uint64_t rdtscp() noexcept {
        uint32_t lo, hi, aux;
        asm volatile("rdtscp" : "=a"(lo), "=d"(hi), "=c"(aux));
        return (static_cast<uint64_t>(hi) << 32) | lo;
    }
#elif defined(__aarch64__)
    HFT_FORCE_INLINE uint64_t rdtsc() noexcept {
        uint64_t val;
        asm volatile("mrs %0, cntvct_el0" : "=r"(val));
        return val;
    }
    
    HFT_FORCE_INLINE uint64_t rdtscp() noexcept {
        asm volatile("isb" ::: "memory");
        return rdtsc();
    }
#else
    #include <chrono>
    HFT_FORCE_INLINE uint64_t rdtsc() noexcept {
        return std::chrono::high_resolution_clock::now().time_since_epoch().count();
    }
    HFT_FORCE_INLINE uint64_t rdtscp() noexcept {
        return rdtsc();
    }
#endif

//==============================================================================
// CPU PAUSE INSTRUCTION
// Reduces power consumption and improves performance in spin loops
//==============================================================================

HFT_FORCE_INLINE void cpu_pause() noexcept {
#if defined(__x86_64__) || defined(__i386__)
    asm volatile("pause");
#elif defined(__aarch64__)
    asm volatile("yield");
#else
    // Fallback: compiler barrier
    HFT_COMPILER_BARRIER();
#endif
}

//==============================================================================
// POWER OF TWO UTILITIES
// Used for efficient ring buffer implementations
//==============================================================================

constexpr bool is_power_of_two(size_t n) noexcept {
    return n && !(n & (n - 1));
}

constexpr size_t next_power_of_two(size_t n) noexcept {
    n--;
    n |= n >> 1;
    n |= n >> 2;
    n |= n >> 4;
    n |= n >> 8;
    n |= n >> 16;
    n |= n >> 32;
    return n + 1;
}

//==============================================================================
// FIXED-POINT PRICE REPRESENTATION
// Avoids floating-point operations in hot paths
//==============================================================================

using Price = int64_t;      // Fixed-point: actual_price * 100000000 (8 decimal places)
using Quantity = int64_t;   // Shares/contracts
using OrderId = uint64_t;   // Unique order identifier
using Timestamp = uint64_t; // Nanoseconds since epoch

constexpr int64_t PRICE_MULTIPLIER = 100000000LL;  // 10^8 for 8 decimal places

HFT_FORCE_INLINE constexpr Price to_fixed_price(double price) noexcept {
    return static_cast<Price>(price * PRICE_MULTIPLIER + 0.5);
}

HFT_FORCE_INLINE constexpr double from_fixed_price(Price price) noexcept {
    return static_cast<double>(price) / PRICE_MULTIPLIER;
}

} // namespace core
} // namespace hft
