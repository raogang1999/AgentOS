# Agent File Demo — 设计文档

> LangChain ReAct Agent + Cortex 管道实现文件读写与命令执行，验证端到端 Agent → 沙箱执行能力
>
> **状态：已完成** — Cortex v0.3.0 + Cell v0.5 Rootless

## 1. 目标

用一个能跑通的最小 demo 验证：

| 验证点 | 具体行为 |
|--------|---------|
| ACL 隔离 | Agent 只能调用被授权的工具 |
| 容器隔离 | 每次工具调用在独立 Cell 容器中执行 |
| 工作区约束 | Agent 只能操作 bind mount 进容器的 `/workspace` 目录 |
| 资源限制 | 容器有内存/PID 限额，超限可观测 |
| 端到端 | 自然语言 → LLM → 工具调用 → 容器执行 → 结果回传 → LLM 决策 |

## 2. 架构

```
用户 (自然语言)
    ↓
LangChain ReAct Agent (ChatOpenAI compatible)
    ↓  工具调用
CortexTool._arun()
    ↓
CortexClient.send(type="tool")
    ↓
C++ Runtime.exec_tool()   ← ACL → 配额 → 冲突检查
    ↓
Cell 容器 [内存 64MB, PID 32]
    /workspace ← bind mount (rw) ← 宿主 ~/workspace/Agent/Playground/agent-workspace/
    /tools     ← bind mount (ro) ← 宿主工具脚本目录
    ↓
file_tool.py 执行文件操作
    ↓
stdout → 逐层返回 → LLM → 下一步决策
```

## 3. 前置改造（已完成 ✅）

### 3.1 pybind11 扩展 — CellConfig 完整绑定 ✅

已在 Cortex v0.3.0 中实现，包括：
- `CellConfig` Builder 全 API：isolation, memory_mb, cpu, max_pids, mount, working_dir, env, seccomp
- `RootlessMode` 枚举：Auto / ForceOn / ForceOff
- `.rootless()` / `.get_rootless()` 方法

### 3.2 SDK send() 支持 cell_config 透传 ✅

`_exec_tool()` 已支持 `cell_config` 参数，每次工具调用可自定义容器配置。

### 3.3 CortexTool 支持 cell_config ✅

构造时传入预配置的 `cell_config`，每次调用自动附带。

## 4. 工具设计

一个 Python 脚本 `file_tool.py`，通过命令行参数选择操作：

```bash
# 列出文件
python3 /tools/file_tool.py list /workspace/subdir

# 读文件
python3 /tools/file_tool.py read /workspace/file.txt

# 创建/写入文件
python3 /tools/file_tool.py write /workspace/file.txt "内容"

# 追加
python3 /tools/file_tool.py append /workspace/file.txt "追加内容"
```

对应 4 个 LangChain Tool：

| 工具名 | 描述（给 LLM 看） | 容器内命令 |
|--------|-------------------|-----------|
| list_files | List files in a directory | `python3 /tools/file_tool.py list <path>` |
| read_file | Read content of a file | `python3 /tools/file_tool.py read <path>` |
| write_file | Create or overwrite a file | `python3 /tools/file_tool.py write <path> <content>` |
| append_file | Append content to a file | `python3 /tools/file_tool.py append <path> <content>` |
| run_command | Execute shell command | `/bin/sh -c <cmd>` |

### 命令审批系统

`run_command` 工具内置审批机制：
- **白名单**：`python3`, `g++`, `cmake`, `ls`, `cat` 等常用命令预批准
- **动态批准**：未知命令交互式询问用户 (y/n/a)
- **持久化**：批准结果存入 `tool_config.json`，下次自动放行

### 技能框架 (Skill Framework)

通过 `skills/` 目录自动发现和加载技能：
- 每个技能一个子目录，含 `skill.json` 清单 + 入口脚本
- 清单声明：内存限制、超时、网络访问、描述
- 每个技能独立的 `CellConfig`，在隔离容器中执行
- 已实现：`text_stats`（文字统计）、`weather`（天气查询）

### 为什么用单个 Python 脚本

- 避免 shell 转义问题（`bash -c` + 多行内容 = 噩梦）
- 文件内容通过 `sys.argv` 传入，Python 原生处理
- 安全：脚本只读挂载在 `/tools`，不可被 Agent 修改
- 可以加路径校验（只允许 `/workspace` 下的路径）

## 5. Rootless 模式（已实现）

Cell v0.5 已完成 User Namespace rootless 支持：

- `RootlessMode::Auto` — 自动检测：非 root 时启用 `CLONE_NEWUSER` + uid/gid 映射
- 移除 `CLONE_NEWNET`（User NS 内无 `CAP_NET_ADMIN`）
- 共享主机网络（与 Podman rootless 策略一致）
- cgroup 自动降级：无 systemd 委托时禁用 cgroup，不影响功能
- **性能**：890 exec/sec，User NS 仅增加 ~270μs 固定开销

无需任何 sudo / root 权限即可运行完整的 Agent 沙箱隔离。

## 6. 项目结构

```
Playground/
├── agent-file-demo/
│   ├── main.py              # 入口：初始化 Cortex + LangChain，运行 Agent
│   ├── design.md            # 本文档
│   ├── tools/
│   │   └── file_tool.py     # 容器内文件操作脚本（mount 到 /tools）
│   ├── skills/
│   │   ├── text_stats/      # 文字统计技能
│   │   │   ├── skill.json   # 技能清单
│   │   │   └── run.py       # 执行入口
│   │   └── weather/         # 天气查询技能
│   │       ├── skill.json
│   │       └── run.py
│   └── agent-workspace/     # Agent 工作区（mount 到 /workspace）
│       └── hello.txt        # 初始测试文件
```

## 7. 运行方式

```bash
# 设置 LLM（可选，已有默认值）
export OPENAI_API_KEY="..."
export OPENAI_BASE_URL="..."    # 如果用自定义 endpoint
export OPENAI_MODEL="..."       # 默认 gpt-4o

# 单次模式
cd Playground/agent-file-demo
python3 main.py "读取 hello.txt 的内容"
python3 main.py "列出工作区文件，然后创建一个 notes.txt 写入今天的日期"
python3 main.py "运行 python3 quicksort.py"

# 交互模式
python3 main.py
```

> **无需 sudo**，Cell v0.5 自动启用 User Namespace rootless 模式。

## 8. 实施步骤（全部完成 ✅）

1. ✅ **pybind11 扩展**：暴露 `CellConfig` 全 API + `RootlessMode` 枚举
2. ✅ **SDK 适配**：`send()` + `CortexTool` 支持 `cell_config` 透传
3. ✅ **file_tool.py**：容器内文件操作脚本（路径安全校验）
4. ✅ **main.py**：LangChain Agent 入口（单次 + 交互模式）
5. ✅ **run_command + 审批**：命令执行工具 + 白名单/动态批准
6. ✅ **技能框架**：`skills/` 自动发现 + 独立 CellConfig
7. ✅ **Rootless**：Cell v0.5 User Namespace，无需 sudo
8. ✅ **验证**：端到端运行，ACL / 隔离 / 限制行为正常
