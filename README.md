# Playground

> 快速验证 Cell / Nexus / Cortex 三库集成

## 结构

```
Playground/
├── CMakeLists.txt          # 顶层构建，通过 Cortex 引入三库
├── CMakePresets.json
├── libs/
│   └── cortex → ../../Cortex   # symlink（内含 Cell + Nexus submodule）
└── src/
    ├── demo_nexus.cpp      # Nexus 异步框架演示（无 root）
    └── demo_cortex.cpp     # Cortex 全栈演示（无 root / --exec 需 root）
```

## 构建

```bash
# 创建 symlink（已完成则跳过）
mkdir -p libs
ln -sfn ../../Cortex libs/cortex

# 配置 & 编译
cmake --preset linux-gcc-debug
cmake --build build/linux-gcc-debug -j$(nproc)
```

## 运行

```bash
# Nexus 异步框架
./build/linux-gcc-debug/demo_nexus

# Cortex（无 root — 注册/ACL/配额/状态）
./build/linux-gcc-debug/demo_cortex

# Cortex（有 root — 包含 Cell 容器执行）
sudo ./build/linux-gcc-debug/demo_cortex --exec
```

## 各 Demo 覆盖内容

| Demo | 验证内容 | 需 root |
|------|---------|---------|
| demo_nexus | Task 创建/等待、链式调用、错误处理、when_all、when_any | 否 |
| demo_cortex | 工具注册、ACL、配额信号量、Agent 状态、冻结/恢复、指标、停机 | 否 |
| demo_cortex --exec | + Cell 容器内工具执行 | 是 |

---

## Agent File Demo（Python 交互式 Agent）

基于 LangChain ReAct + Cortex Runtime 的交互式开发助手，在 Cell 容器内执行文件操作和 Shell 命令，集成 Engram 语义存储。

### 前置条件

**1. 构建 Cortex C++ 绑定**

```bash
cd ../Cortex
cmake --preset linux-gcc-debug
cmake --build build/linux-gcc-debug -j$(nproc)
```

确保 `Cortex/build/linux-gcc-debug/python/cortex_py.*.so` 已生成。

**2. 安装 Python 依赖**

项目使用统一虚拟环境 `Agent/.venv/`：

```bash
cd /path/to/Agent
# 首次创建（推荐 uv）
uv venv .venv
source .venv/bin/activate
uv pip install -e .

# 或用 pip
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

**3. LLM API 配置**

在 `main.py` 顶部配置（或通过环境变量覆盖）：

```python
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "sk-...")
OPENAI_BASE_URL = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o")
```

支持任意 OpenAI 兼容 API（Ollama、vLLM、Azure 等），设置对应的 `BASE_URL` 和 `API_KEY` 即可。

### 运行

```bash
cd Playground/agent-file-demo
source ../../.venv/bin/activate

# 交互模式（推荐）
python main.py

# 单次执行
python main.py "列出工作区里的文件"
```

首次启动会自动下载 embedding 模型（`BAAI/bge-large-zh-v1.5`，约 1.3GB），后续从 `~/.cache/huggingface/` 缓存加载。

### 启动流程

```
1. 初始化 Cortex Runtime（线程池、配额、工具注册）
2. 加载 Engram Embedder（bge-large-zh-v1.5, dim=1024）
3. 后台预加载文档（Cell/Cortex/Engram 文档 → 语义索引）
4. 加载 skills/（动态发现技能清单）
5. 连接 LLM → 创建 ReAct Agent
6. 进入交互模式（输入 quit/exit 退出）
```

### 目录结构

```
agent-file-demo/
├── main.py              # 入口：Agent 初始化 + 交互循环
├── tools/
│   └── file_tool.py     # 容器内文件操作（挂载到 /tools）
├── skills/              # 技能插件（自动发现）
│   ├── text_stats/      # 文本统计分析
│   └── weather/         # 天气查询（需网络）
├── agent-workspace/     # 工作区（挂载到容器 /workspace，读写）
├── agent-storage/       # Engram 向量数据库（自动创建）
└── tool_config.json     # 命令审批列表（自动生成）
```

### Agent 工具一览

| 工具 | 功能 | 路径权限 |
|------|------|---------|
| `list_files` | 列出目录内容 | `/workspace` + `/tmp/projects`（只读） |
| `read_file` | 读取文件 | `/workspace` + `/tmp/projects`（只读） |
| `write_file` | 创建/覆盖文件 | 仅 `/workspace` |
| `append_file` | 追加内容 | 仅 `/workspace` |
| `run_command` | 执行 Shell 命令 | 容器内，30s 超时，需审批 |
| `storage_ingest` | 存储文档到语义索引 | — |
| `storage_search` | 语义搜索已存储文档 | — |

**容器内路径映射：**

| 宿主路径 | 容器路径 | 权限 |
|---------|---------|------|
| `agent-workspace/` | `/workspace` | 读写 |
| `tools/` | `/tools` | 只读 |
| `Agent/`（项目根） | `/tmp/projects` | 只读 |

### 命令审批

首次使用未批准的命令时会交互询问：

```
⚠  Agent 请求使用未批准的命令: g++
   允许? [y=本次允许 / a=永久批准 / n=拒绝]:
```

默认已批准：`python3, bash, ls, cat, head, tail, grep, mkdir, rm, cp, mv` 等。
审批列表持久化在 `tool_config.json`。

### 添加技能

在 `skills/` 下创建目录，包含 `skill.json` 清单：

```json
{
  "name": "my_skill",
  "description": "技能描述",
  "entrypoint": "python3 /skill/run.py",
  "memory_mb": 32,
  "max_pids": 8,
  "timeout_ms": 10000,
  "network": false
}
```

技能代码只读挂载到容器 `/skill`，资源限制由清单声明。
