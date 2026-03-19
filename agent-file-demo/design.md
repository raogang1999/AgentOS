# Agent File Demo — 设计文档

> 用 LangChain ReAct Agent + Cortex 管道实现文件读写，验证端到端能力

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

## 3. 前置改造（能力补全）

当前 Python binding 缺少 `CellConfig` 暴露，无法从 Python 配置 mount point。需要补：

### 3.1 pybind11 扩展 — CellConfig + ToolRequest.cell_config

```cpp
// bindings.cpp 新增
py::class_<cell::CellConfig>(m, "CellConfig")
    .def(py::init<>())
    .def("memory_mb", &cell::CellConfig::memory_mb, py::return_value_policy::reference)
    .def("max_pids", &cell::CellConfig::max_pids, py::return_value_policy::reference)
    .def("mount", &cell::CellConfig::mount, py::return_value_policy::reference,
         py::arg("host"), py::arg("container"), py::arg("readonly") = true)
    .def("working_dir", &cell::CellConfig::working_dir, py::return_value_policy::reference);

// ToolRequest 增加 cell_config
py::class_<cortex::ToolRequest>(m, "ToolRequest")
    // ... 现有字段 ...
    .def_readwrite("cell_config", &cortex::ToolRequest::cell_config);
```

### 3.2 SDK send() 支持 cell_config 透传

`_exec_tool()` 中把 `kwargs` 里的 `cell_config` 设到 `ToolRequest` 上：

```python
async def _exec_tool(self, agent_id, *, tool_name, command,
                     args=None, timeout_ms=30000, cell_config=None):
    req = cortex_py.ToolRequest(...)
    if cell_config:
        req.cell_config = cell_config
    ...
```

### 3.3 CortexTool 支持 cell_config

`CortexTool` 构造时传入预配置的 `cell_config`，每次调用自动附带。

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

### 为什么用单个 Python 脚本

- 避免 shell 转义问题（`bash -c` + 多行内容 = 噩梦）
- 文件内容通过 `sys.argv` 传入，Python 原生处理
- 安全：脚本只读挂载在 `/tools`，不可被 Agent 修改
- 可以加路径校验（只允许 `/workspace` 下的路径）

## 5. Root 问题与后续解法

**当前**：Cell 使用 `CLONE_NEWPID | CLONE_NEWNS` 等 namespace flag + cgroup v2，需要 `CAP_SYS_ADMIN`，必须 root。

**Docker 怎么做的**：
- docker daemon 以 root 运行，用户通过 socket 通信（权限等价于 root）
- Rootless Docker（v20.10+）：通过 `user namespace` 先建一个，在其中获得"伪 root"，再创建其他 namespace
- podman/buildah：完全 rootless，底层也是 `CLONE_NEWUSER` + `newuidmap/newgidmap`

**Cell 后续可做**：
1. 启用 `CLONE_NEWUSER`（User Namespace），在 userns 内获得 root 映射
2. 使用 cgroup v2 委托（`nsdelegate`），让非特权进程管理子 cgroup
3. 通过 `newuidmap` / `newgidmap` setuid helper 配置 uid/gid 映射

这是一个 Cell v0.5 级别的改进，不影响本次 demo。**本次用 sudo 运行**。

## 6. 项目结构

```
Playground/
├── agent-file-demo/
│   ├── main.py              # 入口：初始化 Cortex + LangChain，运行 Agent
│   ├── tools/
│   │   └── file_tool.py     # 容器内文件操作脚本（mount 到 /tools）
│   └── agent-workspace/     # Agent 工作区（mount 到 /workspace）
│       └── hello.txt        # 初始测试文件
```

## 7. 运行方式

```bash
# 设置 LLM （OpenAI 兼容）
export OPENAI_API_KEY="..."
export OPENAI_API_BASE="..."    # 如果用自定义 endpoint

# 运行
cd Playground/agent-file-demo
sudo -E python3 main.py "读取 hello.txt 的内容，然后创建一个 summary.txt 写入摘要"
```

## 8. 实施步骤

1. **pybind11 扩展**：暴露 `CellConfig`，`ToolRequest.cell_config`
2. **SDK 适配**：`send()` + `CortexTool` 支持 `cell_config` 透传
3. **file_tool.py**：容器内文件操作脚本
4. **main.py**：LangChain Agent 入口
5. **验证**：端到端运行，观察 ACL / 隔离 / 限制行为
