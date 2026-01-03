/**
 * @file memory_pool.hpp
 * @brief NUMA-aware, cache-aligned memory pool for HFT
 * 
 * Key optimizations:
 * - NUMA locality: Allocates memory on the same node as the calling thread
 * - Cache alignment: All allocations are cache-line aligned
 * - Lock-free allocation: Uses atomic free-list for fast alloc/free
 * - Pre-allocation: All memory allocated upfront to avoid runtime allocation
 * - Zero fragmentation: Fixed-size blocks eliminate fragmentation
 */

#pragma once

#include "platform.hpp"
#include <atomic>
#include <memory>
#include <vector>
#include <cstring>
#include <cstdlib>

#ifdef __linux__
#include <sched.h>
#include <sys/mman.h>
#include <unistd.h>
#include <pthread.h>
// NUMA support is optional - compile with -DHAVE_NUMA if libnuma is available
#ifdef HAVE_NUMA
#include <numa.h>
#include <numaif.h>
#endif
#endif

namespace hft {
namespace core {

/**
 * @brief NUMA-aware allocator that pins memory to the local node
 */
class NumaAllocator {
public:
#ifdef __linux__
    static void* allocate(size_t size, int numa_node = -1) {
        void* ptr = nullptr;
        
#ifdef HAVE_NUMA
        if (numa_node < 0) {
            numa_node = get_current_numa_node();
        }
        
        if (numa_available() >= 0 && numa_node >= 0) {
            // Allocate on specific NUMA node
            ptr = numa_alloc_onnode(size, numa_node);
        } else
#endif
        {
            // Fallback to regular aligned allocation
            ptr = aligned_alloc(CACHE_LINE_SIZE, size);
        }
        
        if (ptr) {
            // Lock pages in memory to prevent swapping
            mlock(ptr, size);
            
            // Pre-fault pages
            memset(ptr, 0, size);
        }
        
        return ptr;
    }
    
    static void deallocate(void* ptr, size_t size) {
        if (ptr) {
            munlock(ptr, size);
#ifdef HAVE_NUMA
            if (numa_available() >= 0) {
                numa_free(ptr, size);
            } else
#endif
            {
                free(ptr);
            }
        }
    }
    
    static int get_current_numa_node() {
#ifdef HAVE_NUMA
        if (numa_available() < 0) return 0;
        return numa_node_of_cpu(sched_getcpu());
#else
        return 0;
#endif
    }
    
    static void pin_thread_to_cpu(int cpu) {
        cpu_set_t cpuset;
        CPU_ZERO(&cpuset);
        CPU_SET(cpu, &cpuset);
        pthread_setaffinity_np(pthread_self(), sizeof(cpu_set_t), &cpuset);
    }
    
    static void pin_thread_to_numa_node(int node) {
#ifdef HAVE_NUMA
        if (numa_available() >= 0) {
            numa_run_on_node(node);
            numa_set_preferred(node);
        }
#else
        (void)node;  // Suppress unused parameter warning
#endif
    }
#else
    // Non-Linux fallbacks
    static void* allocate(size_t size, int /*numa_node*/ = -1) {
        void* ptr = nullptr;
#if defined(_MSC_VER)
        ptr = _aligned_malloc(size, CACHE_LINE_SIZE);
#else
        if (posix_memalign(&ptr, CACHE_LINE_SIZE, size) != 0) {
            ptr = nullptr;
        }
#endif
        if (ptr) memset(ptr, 0, size);
        return ptr;
    }
    
    static void deallocate(void* ptr, size_t /*size*/) {
#if defined(_MSC_VER)
        _aligned_free(ptr);
#else
        free(ptr);
#endif
    }
    
    static int get_current_numa_node() { return 0; }
    static void pin_thread_to_cpu(int /*cpu*/) {}
    static void pin_thread_to_numa_node(int /*node*/) {}
#endif
};

/**
 * @brief Fixed-size object pool with lock-free allocation
 * 
 * @tparam T Object type
 * @tparam PoolSize Number of objects in pool
 */
template<typename T, size_t PoolSize>
class alignas(CACHE_LINE_SIZE) ObjectPool {
    static_assert(PoolSize > 0, "Pool size must be positive");
    
    // Each block stores either the object or a pointer to next free block
    struct Block {
        alignas(CACHE_LINE_SIZE) union {
            T object;
            Block* next;
        };
        std::atomic<bool> in_use{false};
        
        Block() : next(nullptr) {}
        ~Block() {
            if (in_use.load(std::memory_order_relaxed)) {
                object.~T();
            }
        }
    };

public:
    ObjectPool(int numa_node = -1) {
        // Allocate pool memory on NUMA node
        const size_t alloc_size = sizeof(Block) * PoolSize;
        blocks_ = static_cast<Block*>(NumaAllocator::allocate(alloc_size, numa_node));
        
        if (!blocks_) {
            throw std::bad_alloc();
        }
        
        // Initialize free list
        for (size_t i = 0; i < PoolSize - 1; ++i) {
            new (&blocks_[i]) Block();
            blocks_[i].next = &blocks_[i + 1];
        }
        new (&blocks_[PoolSize - 1]) Block();
        blocks_[PoolSize - 1].next = nullptr;
        
        free_list_.store(&blocks_[0], std::memory_order_release);
        allocation_size_ = alloc_size;
    }
    
    ~ObjectPool() {
        for (size_t i = 0; i < PoolSize; ++i) {
            blocks_[i].~Block();
        }
        NumaAllocator::deallocate(blocks_, allocation_size_);
    }
    
    // Non-copyable, non-movable
    ObjectPool(const ObjectPool&) = delete;
    ObjectPool& operator=(const ObjectPool&) = delete;
    
    /**
     * @brief Allocate and construct object
     * @return Pointer to constructed object, or nullptr if pool exhausted
     */
    template<typename... Args>
    HFT_FORCE_INLINE HFT_HOT T* allocate(Args&&... args) noexcept {
        Block* block = pop_free_block();
        if (HFT_UNLIKELY(!block)) {
            return nullptr;
        }
        
        block->in_use.store(true, std::memory_order_relaxed);
        return new (&block->object) T(std::forward<Args>(args)...);
    }
    
    /**
     * @brief Destroy and deallocate object
     */
    HFT_FORCE_INLINE HFT_HOT void deallocate(T* obj) noexcept {
        if (HFT_UNLIKELY(!obj)) return;
        
        obj->~T();
        
        // Find block from object pointer
        Block* block = reinterpret_cast<Block*>(
            reinterpret_cast<char*>(obj) - offsetof(Block, object));
        
        block->in_use.store(false, std::memory_order_relaxed);
        push_free_block(block);
    }
    
    /**
     * @brief Get number of allocated objects
     */
    size_t allocated_count() const noexcept {
        size_t count = 0;
        for (size_t i = 0; i < PoolSize; ++i) {
            if (blocks_[i].in_use.load(std::memory_order_relaxed)) {
                ++count;
            }
        }
        return count;
    }
    
    /**
     * @brief Pre-warm the pool to prime caches
     */
    void warm() noexcept {
        // Touch all cache lines
        for (size_t i = 0; i < PoolSize; i += CACHE_LINE_SIZE / sizeof(Block)) {
            HFT_PREFETCH_WRITE(&blocks_[i]);
        }
        
        // Allocate and deallocate a few objects to warm up paths
        std::vector<T*> warmup;
        for (size_t i = 0; i < std::min(size_t(10), PoolSize); ++i) {
            if (auto* obj = allocate()) {
                warmup.push_back(obj);
            }
        }
        for (auto* obj : warmup) {
            deallocate(obj);
        }
    }

private:
    HFT_FORCE_INLINE Block* pop_free_block() noexcept {
        Block* head = free_list_.load(std::memory_order_acquire);
        while (head) {
            if (free_list_.compare_exchange_weak(
                    head, head->next,
                    std::memory_order_acq_rel,
                    std::memory_order_acquire)) {
                return head;
            }
            cpu_pause();
        }
        return nullptr;
    }
    
    HFT_FORCE_INLINE void push_free_block(Block* block) noexcept {
        Block* head = free_list_.load(std::memory_order_relaxed);
        do {
            block->next = head;
        } while (!free_list_.compare_exchange_weak(
                     head, block,
                     std::memory_order_release,
                     std::memory_order_relaxed));
    }

    Block* blocks_;
    size_t allocation_size_;
    HFT_CACHE_ALIGNED std::atomic<Block*> free_list_;
};

/**
 * @brief Pre-allocated message buffer for zero-allocation hot paths
 */
template<size_t BufferSize, size_t MaxMessages>
class alignas(CACHE_LINE_SIZE) MessageBuffer {
public:
    MessageBuffer(int numa_node = -1) : write_pos_(0) {
        buffer_ = static_cast<char*>(
            NumaAllocator::allocate(BufferSize, numa_node));
        if (!buffer_) throw std::bad_alloc();
    }
    
    ~MessageBuffer() {
        NumaAllocator::deallocate(buffer_, BufferSize);
    }
    
    /**
     * @brief Allocate space for a message
     * @return Pointer to message space, or nullptr if buffer full
     */
    HFT_FORCE_INLINE char* allocate(size_t size) noexcept {
        // Align size to cache line
        size = (size + CACHE_LINE_SIZE - 1) & ~(CACHE_LINE_SIZE - 1);
        
        size_t pos = write_pos_;
        if (HFT_UNLIKELY(pos + size > BufferSize)) {
            return nullptr;
        }
        
        write_pos_ = pos + size;
        return buffer_ + pos;
    }
    
    /**
     * @brief Reset buffer for reuse
     */
    void reset() noexcept {
        write_pos_ = 0;
    }
    
    /**
     * @brief Get current usage
     */
    size_t used() const noexcept { return write_pos_; }
    size_t available() const noexcept { return BufferSize - write_pos_; }

private:
    char* buffer_;
    size_t write_pos_;
};

} // namespace core
} // namespace hft
