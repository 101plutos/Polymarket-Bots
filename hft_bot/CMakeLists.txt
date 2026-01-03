cmake_minimum_required(VERSION 3.16)
project(hft_bot VERSION 1.0.0 LANGUAGES CXX)

# Require C++17 or higher
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# Build type
if(NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Release)
endif()

# Compiler flags for maximum performance
set(CMAKE_CXX_FLAGS_RELEASE "-O3 -DNDEBUG -march=native -mtune=native -ffast-math -funroll-loops")
set(CMAKE_CXX_FLAGS_DEBUG "-g -O0 -DDEBUG")

# Additional optimization flags
if(CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
    add_compile_options(
        -Wall
        -Wextra
        -Wpedantic
        -Wno-unused-parameter
        -fno-rtti                    # Disable RTTI for smaller binary
        -fno-exceptions              # Disable exceptions (optional, for max perf)
        -flto                        # Link-time optimization
    )
    
    # Architecture-specific optimizations
    if(CMAKE_SYSTEM_PROCESSOR MATCHES "x86_64")
        add_compile_options(-mavx2 -mfma)  # Enable AVX2 and FMA
    elseif(CMAKE_SYSTEM_PROCESSOR MATCHES "aarch64")
        add_compile_options(-mcpu=native)
    endif()
endif()

# Include directories
include_directories(${CMAKE_SOURCE_DIR}/include)

# Check for NUMA support
find_library(NUMA_LIBRARY numa)
if(NUMA_LIBRARY)
    add_definitions(-DHAVE_NUMA)
    message(STATUS "NUMA support enabled")
endif()

# Main executable
add_executable(hft_bot
    src/main.cpp
)

# Link libraries
target_link_libraries(hft_bot
    pthread
)

if(NUMA_LIBRARY)
    target_link_libraries(hft_bot ${NUMA_LIBRARY})
endif()

# Benchmark executable
add_executable(hft_benchmark
    src/main.cpp
)

target_compile_definitions(hft_benchmark PRIVATE BENCHMARK_MODE=1)
target_link_libraries(hft_benchmark pthread)

if(NUMA_LIBRARY)
    target_link_libraries(hft_benchmark ${NUMA_LIBRARY})
endif()

# Tests (optional, requires Google Test)
option(BUILD_TESTS "Build tests" OFF)

if(BUILD_TESTS)
    enable_testing()
    find_package(GTest REQUIRED)
    
    add_executable(hft_tests
        tests/test_spsc_queue.cpp
        tests/test_order_book.cpp
        tests/test_parser.cpp
    )
    
    target_link_libraries(hft_tests
        GTest::GTest
        GTest::Main
        pthread
    )
    
    if(NUMA_LIBRARY)
        target_link_libraries(hft_tests ${NUMA_LIBRARY})
    endif()
    
    add_test(NAME hft_tests COMMAND hft_tests)
endif()

# Installation
install(TARGETS hft_bot RUNTIME DESTINATION bin)
install(DIRECTORY include/ DESTINATION include/hft_bot)

# Print configuration
message(STATUS "")
message(STATUS "HFT Bot Configuration:")
message(STATUS "  Build type: ${CMAKE_BUILD_TYPE}")
message(STATUS "  Compiler: ${CMAKE_CXX_COMPILER_ID}")
message(STATUS "  CXX flags: ${CMAKE_CXX_FLAGS_${CMAKE_BUILD_TYPE}}")
message(STATUS "  Processor: ${CMAKE_SYSTEM_PROCESSOR}")
message(STATUS "")
