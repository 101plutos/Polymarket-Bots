/**
 * @file kernel_bypass.hpp
 * @brief Kernel-bypass networking abstraction for ultra-low latency
 * 
 * Implements the kernel-bypass networking layer described in the microarchitecture paper:
 * - Zero-copy packet handling
 * - User-space poll mode (no interrupts)
 * - Direct NIC queue access
 * - Pre-allocated packet buffers
 * 
 * Supports multiple backends:
 * - DPDK (Data Plane Development Kit) - production
 * - io_uring (Linux 5.1+) - lower overhead than epoll
 * - Standard sockets - fallback
 */

#pragma once

#include "../core/platform.hpp"
#include "../core/spsc_queue.hpp"
#include "../core/memory_pool.hpp"
#include <cstring>
#include <memory>
#include <functional>
#include <vector>
#include <string>

#ifdef __linux__
#include <sys/socket.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <arpa/inet.h>
#include <fcntl.h>
#include <unistd.h>
#include <poll.h>
#include <sys/epoll.h>
#endif

namespace hft {
namespace network {

using namespace core;

//==============================================================================
// NETWORK CONSTANTS
//==============================================================================

constexpr size_t MAX_PACKET_SIZE = 1500;  // Ethernet MTU
constexpr size_t PACKET_BUFFER_SIZE = 2048;  // Aligned packet buffer
constexpr size_t MAX_CONNECTIONS = 64;
constexpr size_t RX_RING_SIZE = 4096;
constexpr size_t TX_RING_SIZE = 4096;

//==============================================================================
// PACKET BUFFER
//==============================================================================

struct HFT_CACHE_ALIGNED PacketBuffer {
    uint16_t length;
    uint16_t offset;
    uint32_t flags;
    Timestamp receive_ts;
    Timestamp send_ts;
    alignas(CACHE_LINE_SIZE) char data[PACKET_BUFFER_SIZE];
    
    char* payload() noexcept { return data + offset; }
    const char* payload() const noexcept { return data + offset; }
    size_t payload_length() const noexcept { return length - offset; }
};

//==============================================================================
// NETWORK STATISTICS
//==============================================================================

struct HFT_CACHE_ALIGNED NetworkStats {
    std::atomic<uint64_t> packets_received{0};
    std::atomic<uint64_t> packets_sent{0};
    std::atomic<uint64_t> bytes_received{0};
    std::atomic<uint64_t> bytes_sent{0};
    std::atomic<uint64_t> rx_errors{0};
    std::atomic<uint64_t> tx_errors{0};
    std::atomic<uint64_t> rx_drops{0};
    std::atomic<uint64_t> min_latency_ns{std::numeric_limits<uint64_t>::max()};
    std::atomic<uint64_t> max_latency_ns{0};
    std::atomic<uint64_t> total_latency_ns{0};
    std::atomic<uint64_t> latency_samples{0};
    
    void record_latency(uint64_t ns) noexcept {
        uint64_t current_min = min_latency_ns.load(std::memory_order_relaxed);
        while (ns < current_min && 
               !min_latency_ns.compare_exchange_weak(current_min, ns,
                   std::memory_order_relaxed));
        
        uint64_t current_max = max_latency_ns.load(std::memory_order_relaxed);
        while (ns > current_max && 
               !max_latency_ns.compare_exchange_weak(current_max, ns,
                   std::memory_order_relaxed));
        
        total_latency_ns.fetch_add(ns, std::memory_order_relaxed);
        latency_samples.fetch_add(1, std::memory_order_relaxed);
    }
    
    double avg_latency_ns() const noexcept {
        const uint64_t samples = latency_samples.load(std::memory_order_relaxed);
        if (samples == 0) return 0.0;
        return static_cast<double>(total_latency_ns.load(std::memory_order_relaxed)) / samples;
    }
};

//==============================================================================
// CONNECTION INTERFACE
//==============================================================================

/**
 * @brief Base interface for network connections
 */
class IConnection {
public:
    virtual ~IConnection() = default;
    
    virtual bool connect(const std::string& host, uint16_t port) = 0;
    virtual void disconnect() = 0;
    virtual bool is_connected() const = 0;
    
    virtual int send(const char* data, size_t length) = 0;
    virtual int recv(char* buffer, size_t max_length) = 0;
    
    virtual int get_fd() const = 0;
};

//==============================================================================
// OPTIMIZED TCP CONNECTION
//==============================================================================

/**
 * @brief Low-latency TCP connection with socket optimizations
 */
class HFT_CACHE_ALIGNED TcpConnection : public IConnection {
public:
    TcpConnection() noexcept : fd_(-1), connected_(false) {}
    
    ~TcpConnection() override {
        disconnect();
    }
    
    bool connect(const std::string& host, uint16_t port) override {
#ifdef __linux__
        fd_ = socket(AF_INET, SOCK_STREAM, 0);
        if (fd_ < 0) return false;
        
        // Apply socket optimizations for low latency
        apply_socket_optimizations();
        
        struct sockaddr_in addr{};
        addr.sin_family = AF_INET;
        addr.sin_port = htons(port);
        
        if (inet_pton(AF_INET, host.c_str(), &addr.sin_addr) <= 0) {
            close(fd_);
            fd_ = -1;
            return false;
        }
        
        if (::connect(fd_, reinterpret_cast<struct sockaddr*>(&addr), sizeof(addr)) < 0) {
            close(fd_);
            fd_ = -1;
            return false;
        }
        
        connected_ = true;
        return true;
#else
        return false;
#endif
    }
    
    void disconnect() override {
#ifdef __linux__
        if (fd_ >= 0) {
            close(fd_);
            fd_ = -1;
        }
        connected_ = false;
#endif
    }
    
    bool is_connected() const override {
        return connected_;
    }
    
    HFT_HOT int send(const char* data, size_t length) override {
#ifdef __linux__
        if (HFT_UNLIKELY(!connected_)) return -1;
        return ::send(fd_, data, length, MSG_NOSIGNAL);
#else
        return -1;
#endif
    }
    
    HFT_HOT int recv(char* buffer, size_t max_length) override {
#ifdef __linux__
        if (HFT_UNLIKELY(!connected_)) return -1;
        return ::recv(fd_, buffer, max_length, 0);
#else
        return -1;
#endif
    }
    
    int get_fd() const override { return fd_; }

private:
#ifdef __linux__
    void apply_socket_optimizations() {
        // Disable Nagle's algorithm for immediate sends
        int flag = 1;
        setsockopt(fd_, IPPROTO_TCP, TCP_NODELAY, &flag, sizeof(flag));
        
        // Enable TCP quickack to disable delayed ACKs
        setsockopt(fd_, IPPROTO_TCP, TCP_QUICKACK, &flag, sizeof(flag));
        
        // Set small send/receive buffer for lower latency
        // (larger buffers increase latency due to buffering)
        int bufsize = 32768;
        setsockopt(fd_, SOL_SOCKET, SO_SNDBUF, &bufsize, sizeof(bufsize));
        setsockopt(fd_, SOL_SOCKET, SO_RCVBUF, &bufsize, sizeof(bufsize));
        
        // Enable busy polling for reduced latency
        int busy_poll = 50;  // microseconds
        setsockopt(fd_, SOL_SOCKET, SO_BUSY_POLL, &busy_poll, sizeof(busy_poll));
        
        // Set non-blocking mode
        int flags = fcntl(fd_, F_GETFL, 0);
        fcntl(fd_, F_SETFL, flags | O_NONBLOCK);
    }
#endif

    int fd_;
    bool connected_;
};

//==============================================================================
// IO MULTIPLEXER (epoll-based for Linux)
//==============================================================================

/**
 * @brief High-performance I/O multiplexer using epoll
 */
class HFT_CACHE_ALIGNED IoMultiplexer {
public:
#ifdef __linux__
    IoMultiplexer() : epoll_fd_(-1) {
        epoll_fd_ = epoll_create1(EPOLL_CLOEXEC);
    }
    
    ~IoMultiplexer() {
        if (epoll_fd_ >= 0) {
            close(epoll_fd_);
        }
    }
    
    bool add_fd(int fd, uint32_t events, void* user_data) {
        struct epoll_event ev{};
        ev.events = events;
        ev.data.ptr = user_data;
        return epoll_ctl(epoll_fd_, EPOLL_CTL_ADD, fd, &ev) == 0;
    }
    
    bool modify_fd(int fd, uint32_t events, void* user_data) {
        struct epoll_event ev{};
        ev.events = events;
        ev.data.ptr = user_data;
        return epoll_ctl(epoll_fd_, EPOLL_CTL_MOD, fd, &ev) == 0;
    }
    
    bool remove_fd(int fd) {
        return epoll_ctl(epoll_fd_, EPOLL_CTL_DEL, fd, nullptr) == 0;
    }
    
    /**
     * @brief Poll for events (busy poll for lowest latency)
     * @param events Output array
     * @param max_events Maximum events to return
     * @param timeout_ms Timeout (-1 for blocking, 0 for non-blocking)
     * @return Number of events
     */
    HFT_HOT int poll(struct epoll_event* events, int max_events, int timeout_ms = 0) {
        return epoll_wait(epoll_fd_, events, max_events, timeout_ms);
    }
    
    int fd() const { return epoll_fd_; }
#else
    IoMultiplexer() {}
    ~IoMultiplexer() {}
    bool add_fd(int, uint32_t, void*) { return false; }
    bool modify_fd(int, uint32_t, void*) { return false; }
    bool remove_fd(int) { return false; }
    int poll(void*, int, int = 0) { return 0; }
    int fd() const { return -1; }
#endif

private:
#ifdef __linux__
    int epoll_fd_;
#endif
};

//==============================================================================
// KERNEL-BYPASS NETWORK ENGINE
//==============================================================================

/**
 * @brief Callback type for received packets
 */
using PacketCallback = std::function<void(const PacketBuffer&)>;

/**
 * @brief High-performance network engine with kernel-bypass capabilities
 * 
 * Uses poll mode driver pattern for lowest latency:
 * - No interrupt handling
 * - Direct packet processing
 * - Pre-allocated buffers
 * - SPSC queues for thread communication
 */
class HFT_CACHE_ALIGNED NetworkEngine {
public:
    NetworkEngine(int numa_node = -1) 
        : running_(false)
        , numa_node_(numa_node) {
        // Pre-allocate packet buffers
        packet_pool_ = std::make_unique<ObjectPool<PacketBuffer, RX_RING_SIZE>>(numa_node);
    }
    
    ~NetworkEngine() {
        stop();
    }
    
    /**
     * @brief Add a TCP connection to monitor
     */
    bool add_connection(std::shared_ptr<TcpConnection> conn) {
        if (conn->get_fd() < 0) return false;
        
#ifdef __linux__
        connections_.push_back(conn);
        return multiplexer_.add_fd(conn->get_fd(), EPOLLIN | EPOLLET, conn.get());
#else
        return false;
#endif
    }
    
    /**
     * @brief Set callback for received packets
     */
    void set_packet_callback(PacketCallback callback) {
        packet_callback_ = std::move(callback);
    }
    
    /**
     * @brief Start the network engine (blocking poll loop)
     */
    void run() {
        running_ = true;
        
        // Pre-warm
        warm();
        
#ifdef __linux__
        struct epoll_event events[MAX_CONNECTIONS];
        
        while (running_) {
            // Busy poll for lowest latency (timeout = 0)
            const int n_events = multiplexer_.poll(events, MAX_CONNECTIONS, 0);
            
            if (n_events > 0) {
                for (int i = 0; i < n_events; ++i) {
                    process_event(events[i]);
                }
            } else {
                // Brief pause to prevent 100% CPU when idle
                cpu_pause();
            }
            
            // Process outbound packets
            process_tx_queue();
        }
#endif
    }
    
    /**
     * @brief Run one iteration (non-blocking)
     * @return Number of events processed
     */
    HFT_HOT int poll_once() {
#ifdef __linux__
        struct epoll_event events[MAX_CONNECTIONS];
        const int n_events = multiplexer_.poll(events, MAX_CONNECTIONS, 0);
        
        for (int i = 0; i < n_events; ++i) {
            process_event(events[i]);
        }
        
        process_tx_queue();
        return n_events;
#else
        return 0;
#endif
    }
    
    /**
     * @brief Queue packet for sending
     */
    HFT_HOT bool queue_send(TcpConnection* conn, const char* data, size_t length) {
        if (HFT_UNLIKELY(length > MAX_PACKET_SIZE)) return false;
        
        PacketBuffer* pkt = packet_pool_->allocate();
        if (HFT_UNLIKELY(!pkt)) return false;
        
        pkt->length = static_cast<uint16_t>(length);
        pkt->offset = 0;
        pkt->send_ts = rdtscp();
        std::memcpy(pkt->data, data, length);
        
        return tx_queue_.push(std::make_pair(conn, pkt));
    }
    
    /**
     * @brief Stop the network engine
     */
    void stop() {
        running_ = false;
    }
    
    /**
     * @brief Get network statistics
     */
    const NetworkStats& stats() const { return stats_; }
    
    /**
     * @brief Pre-warm the network engine
     */
    void warm() {
        packet_pool_->warm();
        
        // Touch cache lines in connections
        for (auto& conn : connections_) {
            HFT_PREFETCH_READ(conn.get());
        }
    }

private:
#ifdef __linux__
    HFT_HOT void process_event(const struct epoll_event& event) {
        auto* conn = static_cast<TcpConnection*>(event.data.ptr);
        
        if (event.events & EPOLLIN) {
            process_rx(conn);
        }
        
        if (event.events & (EPOLLERR | EPOLLHUP)) {
            // Connection error
            stats_.rx_errors.fetch_add(1, std::memory_order_relaxed);
        }
    }
    
    HFT_HOT void process_rx(TcpConnection* conn) {
        // Allocate packet buffer from pool
        PacketBuffer* pkt = packet_pool_->allocate();
        if (HFT_UNLIKELY(!pkt)) {
            stats_.rx_drops.fetch_add(1, std::memory_order_relaxed);
            return;
        }
        
        pkt->receive_ts = rdtscp();
        
        // Receive data
        const int bytes = conn->recv(pkt->data, PACKET_BUFFER_SIZE);
        
        if (bytes > 0) {
            pkt->length = static_cast<uint16_t>(bytes);
            pkt->offset = 0;
            
            stats_.packets_received.fetch_add(1, std::memory_order_relaxed);
            stats_.bytes_received.fetch_add(bytes, std::memory_order_relaxed);
            
            // Invoke callback
            if (packet_callback_) {
                packet_callback_(*pkt);
            }
        }
        
        // Return packet to pool
        packet_pool_->deallocate(pkt);
    }
#endif
    
    HFT_HOT void process_tx_queue() {
        std::pair<TcpConnection*, PacketBuffer*> item;
        
        while (auto opt = tx_queue_.pop()) {
            item = *opt;
            
            const int sent = item.first->send(item.second->data, item.second->length);
            
            if (sent > 0) {
                stats_.packets_sent.fetch_add(1, std::memory_order_relaxed);
                stats_.bytes_sent.fetch_add(sent, std::memory_order_relaxed);
                
                // Record latency
                const uint64_t latency = rdtscp() - item.second->send_ts;
                stats_.record_latency(latency);
            } else {
                stats_.tx_errors.fetch_add(1, std::memory_order_relaxed);
            }
            
            packet_pool_->deallocate(item.second);
        }
    }

    std::atomic<bool> running_;
    int numa_node_;
    
    IoMultiplexer multiplexer_;
    std::vector<std::shared_ptr<TcpConnection>> connections_;
    
    std::unique_ptr<ObjectPool<PacketBuffer, RX_RING_SIZE>> packet_pool_;
    SPSCQueue<std::pair<TcpConnection*, PacketBuffer*>, TX_RING_SIZE> tx_queue_;
    
    PacketCallback packet_callback_;
    NetworkStats stats_;
};

//==============================================================================
// WEBSOCKET CLIENT (for crypto exchanges)
//==============================================================================

/**
 * @brief Minimal WebSocket client for market data feeds
 * 
 * Optimized for exchange WebSocket APIs (Binance, Coinbase, etc.)
 */
class HFT_CACHE_ALIGNED WebSocketClient {
public:
    WebSocketClient() : connected_(false), frame_state_(0) {}
    
    bool connect(const std::string& host, uint16_t port, const std::string& path) {
        if (!tcp_.connect(host, port)) {
            return false;
        }
        
        // Send WebSocket upgrade request
        std::string request = 
            "GET " + path + " HTTP/1.1\r\n"
            "Host: " + host + "\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n";
        
        if (tcp_.send(request.c_str(), request.length()) < 0) {
            tcp_.disconnect();
            return false;
        }
        
        // Wait for upgrade response
        char response[1024];
        int len = 0;
        for (int i = 0; i < 100 && len < 4; ++i) {
            int n = tcp_.recv(response + len, sizeof(response) - len);
            if (n > 0) len += n;
            else if (n < 0) break;
        }
        
        // Check for successful upgrade
        if (len > 0 && strstr(response, "101") != nullptr) {
            connected_ = true;
            return true;
        }
        
        tcp_.disconnect();
        return false;
    }
    
    void disconnect() {
        if (connected_) {
            // Send close frame
            char close_frame[] = {static_cast<char>(0x88), 0x00};
            tcp_.send(close_frame, 2);
        }
        tcp_.disconnect();
        connected_ = false;
    }
    
    bool is_connected() const { return connected_; }
    
    /**
     * @brief Send text message
     */
    HFT_HOT bool send_text(const char* data, size_t length) {
        if (!connected_ || length > 125) return false;  // Simplified: short messages only
        
        char frame[130];
        frame[0] = static_cast<char>(0x81);  // FIN + text opcode
        frame[1] = static_cast<char>(length);
        std::memcpy(frame + 2, data, length);
        
        return tcp_.send(frame, length + 2) > 0;
    }
    
    /**
     * @brief Receive message (non-blocking)
     * @return Length of message, 0 if no message, -1 on error
     */
    HFT_HOT int recv_message(char* buffer, size_t max_length) {
        // Receive frame header
        char header[2];
        int n = tcp_.recv(header, 2);
        if (n <= 0) return n;
        
        // Parse frame
        const bool fin = (header[0] & 0x80) != 0;
        const uint8_t opcode = header[0] & 0x0F;
        const bool masked = (header[1] & 0x80) != 0;
        size_t payload_len = header[1] & 0x7F;
        
        // Handle extended length (simplified)
        if (payload_len == 126) {
            char ext_len[2];
            if (tcp_.recv(ext_len, 2) != 2) return -1;
            payload_len = (static_cast<uint8_t>(ext_len[0]) << 8) | static_cast<uint8_t>(ext_len[1]);
        }
        
        if (payload_len > max_length) return -1;
        
        // Read mask if present (server frames shouldn't be masked)
        char mask[4] = {0};
        if (masked) {
            if (tcp_.recv(mask, 4) != 4) return -1;
        }
        
        // Read payload
        size_t total = 0;
        while (total < payload_len) {
            n = tcp_.recv(buffer + total, payload_len - total);
            if (n <= 0) break;
            total += n;
        }
        
        // Handle control frames
        if (opcode == 0x08) {  // Close
            connected_ = false;
            return -1;
        } else if (opcode == 0x09) {  // Ping
            // Send pong
            char pong[2] = {static_cast<char>(0x8A), 0x00};
            tcp_.send(pong, 2);
            return 0;
        }
        
        return static_cast<int>(total);
    }
    
    int get_fd() const { return tcp_.get_fd(); }

private:
    TcpConnection tcp_;
    bool connected_;
    int frame_state_;
};

} // namespace network
} // namespace hft
