#!/usr/bin/env python3
"""Agent File Demo — LangChain ReAct Agent + Cortex 隔离执行

验证：ACL 隔离、容器执行、工作区约束、端到端 LLM → 工具 → 容器 → 结果

用法:
    python3 main.py "读取 hello.txt 的内容"
    python3 main.py "列出工作区文件，然后创建一个 notes.txt 写入今天的日期"

环境变量:
    OPENAI_API_KEY  — LLM API key (默认使用内置 key)
    OPENAI_BASE_URL — LLM API endpoint (默认 https://api.openai.com/v1)
    OPENAI_MODEL    — 模型名 (默认 gpt-4o)
"""
import asyncio
import json
import os
import re
import sys

# ── 路径设置 ──
DEMO_DIR = os.path.dirname(os.path.abspath(__file__))
CORTEX_ROOT = os.path.join(DEMO_DIR, "..", "..", "Cortex")
sys.path.insert(0, os.path.join(CORTEX_ROOT, "build", "linux-gcc-debug", "python"))
sys.path.insert(0, os.path.join(CORTEX_ROOT, "python"))

import cortex_py
from cortex.sdk import CortexClient

from pydantic import ConfigDict
from langchain_core.messages import HumanMessage
from langchain_core.tools import BaseTool
from langchain_openai import ChatOpenAI
from langchain.agents import create_agent as create_react_agent

# ── 路径常量 ──
WORKSPACE_PATH = os.path.join(DEMO_DIR, "agent-workspace")
TOOLS_PATH = os.path.join(DEMO_DIR, "tools")
SKILLS_PATH = os.path.join(DEMO_DIR, "skills")
FILE_TOOL_CMD = "/usr/bin/python3"
FILE_TOOL_SCRIPT = "/tools/file_tool.py"  # 容器内路径


# ── 初始化 Cortex ──
def init_cortex() -> CortexClient:
    cfg = cortex_py.RuntimeConfig()
    cfg.thread_pool_size = 2
    cfg.global_tool_limit = 4
    client = CortexClient(cfg)

    # 注册 Agent
    quota = cortex_py.AgentQuota(max_concurrent_tools=2, max_concurrent_llm=1)
    client.runtime.register_agent("file-agent", quota)

    # 注册工具
    client.register_tool("file_op", FILE_TOOL_CMD)
    client.grant("file-agent", "file_op")

    return client


# ── 构建 CellConfig ──
def make_cell_config() -> cortex_py.CellConfig:
    return (cortex_py.CellConfig()
            .memory_mb(64)
            .max_pids(32)
            .seccomp(cortex_py.SeccompProfile.Permissive)
            .rootless(cortex_py.RootlessMode.Auto)
            .mount(WORKSPACE_PATH, "/workspace", False)   # rw
            .mount(TOOLS_PATH, "/tools", True)             # ro
            .working_dir("/workspace"))


# ── 文件操作工具 ──
class FileOpTool(BaseTool):
    """Base for file operation tools backed by Cortex containers"""
    model_config = ConfigDict(arbitrary_types_allowed=True)
    cortex_client: object = None
    cell_config: object = None

    def _exec_in_container(self, args: list[str]) -> str:
        """在 Cell 容器内执行 file_tool.py"""
        loop = asyncio.new_event_loop()
        try:
            result = loop.run_until_complete(
                self.cortex_client.send(
                    type="tool",
                    agent_id="file-agent",
                    tool_name="file_op",
                    command=FILE_TOOL_CMD,
                    args=[FILE_TOOL_SCRIPT] + args,
                    timeout_ms=10000,
                    cell_config=self.cell_config,
                )
            )
        finally:
            loop.close()
        if result["success"]:
            return result["stdout"]
        return f"[ERROR] exit={result['exit_code']}\n{result['stderr']}"


class ListFilesTool(FileOpTool):
    name: str = "list_files"
    description: str = (
        "List files in a directory inside the workspace. "
        "Input: a directory path relative to workspace root (e.g. '.'), "
        "or empty string for root. "
        "Output: list of files and directories with sizes."
    )

    def _run(self, query: str) -> str:
        path = query.strip() or "/workspace"
        return self._exec_in_container(["list", path])


class ReadFileTool(FileOpTool):
    name: str = "read_file"
    description: str = (
        "Read the content of a file in the workspace. "
        "Input: file path relative to workspace root (e.g. 'hello.txt'). "
        "Output: file content as text."
    )

    def _run(self, query: str) -> str:
        return self._exec_in_container(["read", query.strip()])


class WriteFileTool(FileOpTool):
    name: str = "write_file"
    description: str = (
        "Create or overwrite a file in the workspace. "
        "Input format: '<path>|||<content>' — path and content separated by |||. "
        "Example: 'notes.txt|||Hello World'. "
        "Output: confirmation message."
    )

    def _run(self, query: str) -> str:
        if "|||" not in query:
            return "ERROR: use format 'path|||content'"
        path, content = query.split("|||", 1)
        return self._exec_in_container(["write", path.strip(), content])


class AppendFileTool(FileOpTool):
    name: str = "append_file"
    description: str = (
        "Append content to an existing file in the workspace. "
        "Input format: '<path>|||<content>' — path and content separated by |||. "
        "Example: 'log.txt|||New line of text'. "
        "Output: confirmation message."
    )

    def _run(self, query: str) -> str:
        if "|||" not in query:
            return "ERROR: use format 'path|||content'"
        path, content = query.split("|||", 1)
        return self._exec_in_container(["append", path.strip(), content])


# ── 命令审批配置 ──
CONFIG_FILE = os.path.join(DEMO_DIR, "tool_config.json")

# Shell 内建命令，无需审批
SHELL_BUILTINS = {"cd", "echo", "export", "set", "unset", "test", "true", "false", "["}

DEFAULT_APPROVED = [
    "python3", "python", "bash", "sh",
    "ls", "cat", "head", "tail", "wc", "grep", "sort", "diff",
    "mkdir", "rm", "cp", "mv", "touch", "chmod",
]


def load_tool_config() -> dict:
    """加载命令审批配置"""
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE) as f:
            return json.load(f)
    config = {"approved_commands": list(DEFAULT_APPROVED)}
    save_tool_config(config)
    return config


def save_tool_config(config: dict) -> None:
    """持久化命令审批配置"""
    with open(CONFIG_FILE, "w") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)


def extract_commands(cmd: str) -> list[str]:
    """从 shell 命令字符串中提取所有命令名"""
    # 按 &&, ||, |, ; 分割
    segments = re.split(r'\s*(?:&&|\|\||\||;)\s*', cmd)
    commands = []
    for seg in segments:
        seg = seg.strip()
        if not seg:
            continue
        # 跳过 cd xxx 这类纯 shell 操作
        first_word = seg.split()[0]
        # 跳过工作区内的可执行文件（./xxx）
        if first_word.startswith("./") or first_word.startswith("/workspace/"):
            continue
        if first_word in SHELL_BUILTINS:
            continue
        commands.append(first_word)
    return commands


def check_approval(cmd: str) -> str | None:
    """检查命令是否已批准。返回 None 表示全部通过，否则返回拒绝原因。"""
    commands = extract_commands(cmd)
    config = load_tool_config()
    approved = set(config["approved_commands"])
    unapproved = [c for c in commands if c not in approved]

    if not unapproved:
        return None  # 全部已批准

    # 交互式询问用户
    print(f"\n⚠  Agent 请求使用未批准的命令: {', '.join(unapproved)}")
    print(f"   完整命令: {cmd}")
    print(f"   已批准列表: {', '.join(sorted(approved))}")
    try:
        choice = input("   允许? [y=本次允许 / a=永久批准 / n=拒绝]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        choice = "n"

    if choice == "a":
        config["approved_commands"].extend(unapproved)
        # 去重
        config["approved_commands"] = sorted(set(config["approved_commands"]))
        save_tool_config(config)
        print(f"   ✓ 已将 {', '.join(unapproved)} 加入永久批准列表")
        return None
    elif choice == "y":
        print(f"   ✓ 本次允许执行")
        return None
    else:
        return f"[DENIED] 用户拒绝执行命令: {', '.join(unapproved)}"


class RunCommandTool(FileOpTool):
    name: str = "run_command"
    description: str = (
        "Execute a shell command inside an isolated container. "
        "Input: a shell command string (e.g. 'python3 quicksort.py', "
        "'g++ -o main main.cpp && ./main', 'cmake .. && make'). "
        "The command runs in /workspace with a 30-second timeout. "
        "Use && to chain multiple commands. "
        "All paths are relative to /workspace. "
        "Some commands may require user approval before first use."
    )

    def _run(self, query: str) -> str:
        cmd = query.strip()
        if not cmd:
            return "ERROR: empty command"

        # 命令审批检查
        denial = check_approval(cmd)
        if denial:
            return denial

        loop = asyncio.new_event_loop()
        try:
            result = loop.run_until_complete(
                self.cortex_client.send(
                    type="tool",
                    agent_id="file-agent",
                    tool_name="file_op",
                    command="/bin/sh",
                    args=["-c", cmd],
                    timeout_ms=30000,
                    cell_config=self.cell_config,
                )
            )
        finally:
            loop.close()
        output = ""
        if result["stdout"]:
            output += result["stdout"]
        if result["stderr"]:
            output += f"\n[STDERR] {result['stderr']}"
        if not result["success"]:
            output += f"\n[EXIT CODE] {result['exit_code']}"
        return output or "(no output)"


# ── Skill 框架 ──
# 扫描 skills/ 目录，读取 skill.json 清单，自动为每个技能生成 LangChain 工具
# 技能代码在容器内只读挂载执行，网络/内存/超时由清单声明、由 CellConfig 强制

def load_skills(client: CortexClient) -> list[BaseTool]:
    """扫描 skills/ 目录，为每个有效技能生成一个 LangChain 工具"""
    if not os.path.isdir(SKILLS_PATH):
        return []

    loaded_tools = []
    for name in sorted(os.listdir(SKILLS_PATH)):
        skill_dir = os.path.join(SKILLS_PATH, name)
        manifest_path = os.path.join(skill_dir, "skill.json")
        if not os.path.isfile(manifest_path):
            continue

        with open(manifest_path) as f:
            manifest = json.load(f)

        entry = manifest.get("entry", "run.py")
        entry_path = os.path.join(skill_dir, entry)
        if not os.path.isfile(entry_path):
            print(f"    [SKIP] {name}: entry '{entry}' not found")
            continue

        # 根据清单构建每个 skill 独立的 CellConfig
        cfg = (cortex_py.CellConfig()
               .memory_mb(manifest.get("memory_mb", 32))
               .max_pids(manifest.get("max_pids", 8))
               .seccomp(cortex_py.SeccompProfile.Permissive)
               .rootless(cortex_py.RootlessMode.Auto)
               .mount(skill_dir, f"/skill", True)          # 技能代码只读
               .mount(WORKSPACE_PATH, "/workspace", False)  # 工作区读写
               .working_dir("/workspace"))

        # 网络控制：默认关闭
        if manifest.get("network", False):
            cfg = cfg.enable_network(True)

        timeout = manifest.get("timeout_ms", 10000)
        skill_name = manifest.get("name", name)
        description = manifest.get("description", f"Run skill: {name}")
        container_entry = f"/skill/{entry}"

        # 动态创建工具类 — 每个 skill 一个实例
        tool = _make_skill_tool(
            skill_name=skill_name,
            description=description,
            container_entry=container_entry,
            timeout_ms=timeout,
            cell_config=cfg,
            client=client,
        )
        loaded_tools.append(tool)
        net_flag = "🌐" if manifest.get("network") else "🔒"
        print(f"    - skill:{skill_name} {net_flag} "
              f"(mem={manifest.get('memory_mb', 32)}MB, "
              f"timeout={timeout}ms)")

    return loaded_tools


def _make_skill_tool(
    skill_name: str,
    description: str,
    container_entry: str,
    timeout_ms: int,
    cell_config,
    client: CortexClient,
) -> BaseTool:
    """为一个 skill 动态生成 LangChain BaseTool 子类"""

    class SkillTool(BaseTool):
        model_config = ConfigDict(arbitrary_types_allowed=True)
        name: str = f"skill_{skill_name}"
        description: str = ""
        _cortex_client: object = None
        _cell_config: object = None
        _container_entry: str = ""
        _timeout_ms: int = 10000

        def _run(self, query: str) -> str:
            args_list = [self._container_entry] + query.strip().split()
            loop = asyncio.new_event_loop()
            try:
                result = loop.run_until_complete(
                    self._cortex_client.send(
                        type="tool",
                        agent_id="file-agent",
                        tool_name="file_op",
                        command="/usr/bin/python3",
                        args=args_list,
                        timeout_ms=self._timeout_ms,
                        cell_config=self._cell_config,
                    )
                )
            finally:
                loop.close()
            output = ""
            if result["stdout"]:
                output += result["stdout"]
            if result["stderr"]:
                output += f"\n[STDERR] {result['stderr']}"
            if not result["success"]:
                output += f"\n[EXIT CODE] {result['exit_code']}"
            return output or "(no output)"

    tool = SkillTool()
    tool.description = description
    tool._cortex_client = client
    tool._cell_config = cell_config
    tool._container_entry = container_entry
    tool._timeout_ms = timeout_ms
    return tool


SYSTEM_PROMPT = (
    "You are a development agent operating in an isolated workspace container. "
    "You can list, read, create, modify files AND execute commands. "
    "All file paths are relative to the workspace root "
    "(e.g. 'hello.txt', not '/workspace/hello.txt'). "
    "For write_file and append_file, use format: path|||content. "
    "Use run_command to execute shell commands: python3, g++, gcc, cmake, make, bash, etc. "
    "You also have access to skills (tools prefixed with 'skill_'). "
    "Prefer using a specific skill over run_command when one matches the task. "
    "For example, use skill_weather to check weather instead of curl. "
    "You can chain commands with &&. "
    "Always list files first to understand the workspace. "
    "After creating or modifying files, verify by reading them back."
)


def main():
    # LLM 配置
    api_key = os.environ.get("OPENAI_API_KEY",
                             "REDACTED_API_KEY")
    base_url = os.environ.get("OPENAI_BASE_URL",
                              "https://api.openai.com/v1")
    model = os.environ.get("OPENAI_MODEL", "gpt-4o")

    print("=" * 60)
    print("Agent File Demo — LangChain + Cortex")
    print("=" * 60)

    # 初始化
    print("\n[1] Initializing Cortex Runtime...")
    client = init_cortex()
    cell_config = make_cell_config()
    print(f"    Workspace: {WORKSPACE_PATH}")
    print(f"    Tools mount: {TOOLS_PATH}")
    print(f"    CellConfig: {cell_config}")

    # 创建工具
    print("\n[2] Creating LangChain tools...")
    tool_kwargs = {"cortex_client": client, "cell_config": cell_config}
    tools = [
        ListFilesTool(**tool_kwargs),
        ReadFileTool(**tool_kwargs),
        WriteFileTool(**tool_kwargs),
        AppendFileTool(**tool_kwargs),
        RunCommandTool(**tool_kwargs),
    ]

    # 加载 Skills
    print("\n[2.1] Loading skills...")
    skill_tools = load_skills(client)
    tools.extend(skill_tools)
    if not skill_tools:
        print("    (no skills found)")

    print(f"\n    Total tools: {len(tools)}")
    for t in tools:
        print(f"    - {t.name}")

    # 配置 LLM
    print("\n[3] Connecting to LLM...")
    llm = ChatOpenAI(model=model, api_key=api_key,
                     base_url=base_url, temperature=0)
    print(f"    Model: {model}")

    # 创建 Agent (LangGraph ReAct)
    print("\n[4] Creating ReAct Agent...")
    agent = create_react_agent(llm, tools, system_prompt=SYSTEM_PROMPT)

    # 单次模式 or 交互模式
    if len(sys.argv) >= 2:
        # 单次执行
        user_request = sys.argv[1]
        print(f"\n[Run] \"{user_request}\"")
        print("-" * 60)
        result = agent.invoke({"messages": [HumanMessage(content=user_request)]})
        print("-" * 60)
        print(f"\n[Result] {result['messages'][-1].content}")
    else:
        # 交互模式
        print("\n" + "=" * 60)
        config = load_tool_config()
        print("交互模式 — 输入指令与 Agent 对话")
        print("输入 quit/exit 退出，输入 ls 快速查看工作区")
        print(f"已批准的命令: {', '.join(sorted(config['approved_commands']))}")
        print(f"配置文件: {CONFIG_FILE}")
        print("=" * 60)
        messages = []
        while True:
            try:
                user_input = input("\n> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not user_input:
                continue
            if user_input.lower() in ("quit", "exit", "q"):
                break
            if user_input == "ls":
                user_input = "列出工作区的所有文件"

            messages.append(HumanMessage(content=user_input))
            print("-" * 60)
            result = agent.invoke({"messages": messages})
            reply = result["messages"][-1].content
            print("-" * 60)
            print(f"\n{reply}")
            # 保留完整对话历史（保留原始消息对象，不可转元组，否则 ToolMessage 丢失 tool_call_id）
            messages = list(result["messages"])

    # 清理
    client.runtime.shutdown()
    print("\n[Done] Cortex Runtime shut down.")


if __name__ == "__main__":
    main()
