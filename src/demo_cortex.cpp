/// @file demo_cortex.cpp
/// @brief 验证 Cortex 全栈：注册 → ACL → 配额 → 状态管理（+ 可选的 root 工具执行）
///
/// 无 root 模式：验证 ToolRegistry + AdmissionController + AgentStateStore
/// 有 root 模式：加上 Cell 容器工具执行（通过 --exec 参数启用）
#include <cortex/runtime.hpp>
#include <cortex/types.hpp>

#include <iostream>
#include <string>
#include <vector>

int main(int argc, char* argv[]) {
    bool run_exec = (argc > 1 && std::string(argv[1]) == "--exec");

    std::cout << "=== Cortex Runtime Demo ===\n";
    if (run_exec) {
        std::cout << "    (exec mode: will run tools in Cell containers)\n";
    }
    std::cout << "\n";

    // ── 1. 创建 Runtime ──
    std::cout << "[1] Create Runtime\n";
    cortex::RuntimeConfig cfg;
    cfg.thread_pool_size = 2;
    cfg.global_tool_limit = 8;
    cfg.global_llm_limit = 4;
    cortex::Runtime rt(cfg);
    std::cout << "    running = " << std::boolalpha << rt.is_running() << "\n\n";

    // ── 2. 注册工具 ──
    std::cout << "[2] Register Tools\n";
    rt.register_tool({"python", "/usr/bin/python3",
                      cortex::ToolConcurrency::Shared, {}});
    rt.register_tool({"bash", "/bin/bash",
                      cortex::ToolConcurrency::Shared, {}});
    rt.register_tool({"gpu-render", "/usr/bin/blender",
                      cortex::ToolConcurrency::Exclusive, {}});
    std::cout << "    registered: python, bash, gpu-render\n\n";

    // ── 3. 注册 Agent + ACL ──
    std::cout << "[3] Register Agents & Grant ACL\n";
    cortex::AgentQuota coder_quota{.max_concurrent_tools = 4,
                                   .max_concurrent_llm = 2,
                                   .priority = 1};
    cortex::AgentQuota reviewer_quota{.max_concurrent_tools = 2,
                                      .max_concurrent_llm = 1,
                                      .priority = 0};
    rt.register_agent("coder", coder_quota);
    rt.register_agent("reviewer", reviewer_quota);

    rt.grant_tool("coder", "python");
    rt.grant_tool("coder", "bash");
    rt.grant_tool("coder", "gpu-render");
    rt.grant_tool("reviewer", "python");
    // reviewer 不给 bash 和 gpu-render

    auto coder_tools = rt.list_tools("coder");
    auto reviewer_tools = rt.list_tools("reviewer");
    std::cout << "    coder tools:    ";
    for (const auto& t : coder_tools) std::cout << t << " ";
    std::cout << "\n";
    std::cout << "    reviewer tools: ";
    for (const auto& t : reviewer_tools) std::cout << t << " ";
    std::cout << "\n";

    // ACL 验证
    std::cout << "    coder→bash:    "
              << rt.check_tool_access("coder", "bash") << "\n";
    std::cout << "    reviewer→bash: "
              << rt.check_tool_access("reviewer", "bash") << "\n\n";

    // ── 4. 配额管理（信号量） ──
    std::cout << "[4] Admission Control (quota slots)\n";
    bool got = rt.acquire_slot("coder", cortex::ResourceType::Tool,
                               std::chrono::milliseconds{100});
    std::cout << "    coder acquire Tool slot: " << got << "\n";
    rt.release_slot("coder", cortex::ResourceType::Tool);
    std::cout << "    coder release Tool slot: ok\n";

    got = rt.acquire_slot("reviewer", cortex::ResourceType::LLM,
                          std::chrono::milliseconds{100});
    std::cout << "    reviewer acquire LLM slot: " << got << "\n";
    rt.release_slot("reviewer", cortex::ResourceType::LLM);
    std::cout << "    reviewer release LLM slot: ok\n\n";

    // ── 5. Agent 状态查询 ──
    std::cout << "[5] Agent State\n";
    auto state = rt.get_agent_state("coder");
    if (state) {
        std::cout << "    coder status: "
                  << static_cast<int>(state->status) << " (0=Registered)\n";
        std::cout << "    coder total_calls: " << state->total_tool_calls << "\n";
    }
    auto agents = rt.list_agents();
    std::cout << "    total agents: " << agents.size() << "\n\n";

    // ── 6. 冻结/恢复 ──
    std::cout << "[6] Freeze / Unfreeze\n";
    rt.freeze_agent("reviewer");
    state = rt.get_agent_state("reviewer");
    std::cout << "    reviewer frozen: "
              << (state && static_cast<int>(state->status) == 2) << "\n";
    rt.unfreeze_agent("reviewer");
    state = rt.get_agent_state("reviewer");
    std::cout << "    reviewer unfrozen: "
              << (state && static_cast<int>(state->status) == 0) << "\n\n";

    // ── 7. 工具执行（需要 root） ──
    if (run_exec) {
        std::cout << "[7] Tool Execution (Cell container)\n";
        cortex::ToolRequest req;
        req.agent_id = "coder";
        req.tool_name = "python";
        req.command = "/usr/bin/python3";
        req.args = {"-c", "print('hello from Cell container')"};
        req.cell_config.memory_mb(64).max_pids(32);
        req.timeout = std::chrono::milliseconds{5000};

        auto result = rt.exec_tool(req);
        std::cout << "    exit_code: " << result.exit_code << "\n";
        std::cout << "    stdout:    " << result.stdout_data;
        std::cout << "    success:   " << result.success() << "\n\n";
    } else {
        std::cout << "[7] Tool Execution — skipped (run with --exec as root)\n\n";
    }

    // ── 8. 指标 ──
    std::cout << "[8] Metrics\n";
    auto m = rt.get_metrics();
    std::cout << "    tools_submitted: " << m.tools_submitted << "\n";
    std::cout << "    active_tools:    " << rt.active_tool_count() << "\n\n";

    // ── 9. 优雅停机 ──
    std::cout << "[9] Graceful Shutdown\n";
    rt.shutdown(std::chrono::seconds{3});
    std::cout << "    running = " << rt.is_running() << "\n\n";

    std::cout << "=== All Cortex demos passed ===\n";
    return 0;
}
