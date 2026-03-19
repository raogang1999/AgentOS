cmake_minimum_required(VERSION 3.20)
project(playground VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

# ── 关闭子库的测试/示例/benchmark ──
set(CELL_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(CELL_BUILD_LEARNING OFF CACHE BOOL "" FORCE)
set(CELL_BUILD_BENCHMARKS OFF CACHE BOOL "" FORCE)
set(NEXUS_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(NEXUS_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(CORTEX_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(CORTEX_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(CORTEX_BUILD_BENCHMARKS OFF CACHE BOOL "" FORCE)
set(CORTEX_BUILD_PYTHON OFF CACHE BOOL "" FORCE)

# ── 只引入 Cortex（它会自动拉入 Cell + Nexus） ──
add_subdirectory(libs/cortex)        # targets: cortex_core, cell, nexus_async

# ── Demo 可执行文件 ──
add_executable(demo_nexus   src/demo_nexus.cpp)
target_link_libraries(demo_nexus PRIVATE nexus_async)

add_executable(demo_cortex  src/demo_cortex.cpp)
target_link_libraries(demo_cortex PRIVATE cortex_core)
