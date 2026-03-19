/// @file demo_nexus.cpp
/// @brief 验证 Nexus 异步框架：Task 链式调用、并行执行、错误处理
#include <nexus/async/async.hpp>

#include <chrono>
#include <iostream>
#include <thread>
#include <vector>

using namespace nexus::async;
using namespace std::chrono_literals;

int main() {
    std::cout << "=== Nexus Async Framework Demo ===\n\n";

    // ── 1. 基础 Task：创建 → 等待 ──
    std::cout << "[1] Basic Task\n";
    auto t1 = Task<int>::create([](auto resolve, auto) {
        std::this_thread::sleep_for(10ms);
        resolve(42);
    });
    std::cout << "    result = " << t1.wait() << "\n\n";

    // ── 2. 链式调用：then → then → finally ──
    std::cout << "[2] Chaining (10 × 3 + 1 = 31)\n";
    auto t2 = Task<int>::resolved(10)
                  .then([](int v) { return v * 3; })
                  .then([](int v) { return v + 1; })
                  .finally([] { std::cout << "    chain done\n"; });
    std::cout << "    result = " << t2.wait() << "\n\n";

    // ── 3. 错误处理：reject → catch_error ──
    std::cout << "[3] Error Handling\n";
    auto t3 = Task<int>::create([](auto, auto reject) {
                  reject(std::make_exception_ptr(
                      std::runtime_error("something went wrong")));
              })
                  .catch_error([](std::exception_ptr ep) -> int {
                      try {
                          std::rethrow_exception(ep);
                      } catch (const std::exception& e) {
                          std::cout << "    caught: " << e.what() << "\n";
                      }
                      return -1;
                  });
    std::cout << "    recovered = " << t3.wait() << "\n\n";

    // ── 4. 并行执行：when_all ──
    std::cout << "[4] Parallel (when_all)\n";
    auto t4 = when_all(
        Task<int>::create([](auto resolve, auto) {
            std::this_thread::sleep_for(20ms);
            resolve(100);
        }),
        Task<int>::create([](auto resolve, auto) {
            std::this_thread::sleep_for(10ms);
            resolve(200);
        }),
        Task<int>::create([](auto resolve, auto) {
            std::this_thread::sleep_for(15ms);
            resolve(300);
        }));
    auto [a, b, c] = t4.wait();
    std::cout << "    sum = " << (a + b + c) << "\n\n";

    // ── 5. 竞速：when_any（最快的胜出） ──
    std::cout << "[5] Race (when_any)\n";
    std::vector<Task<std::string>> racers;
    racers.emplace_back(Task<std::string>::create([](auto resolve, auto) {
        std::this_thread::sleep_for(50ms);
        resolve(std::string("slow"));
    }));
    racers.emplace_back(Task<std::string>::create([](auto resolve, auto) {
        std::this_thread::sleep_for(5ms);
        resolve(std::string("fast"));
    }));
    std::cout << "    winner = " << when_any(std::move(racers)).wait()
              << "\n\n";

    std::cout << "=== All Nexus demos passed ===\n";
    return 0;
}
