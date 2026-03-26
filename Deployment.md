# Agent — 本地 Agent 执行环境

> LLM Agent 的本地执行环境 OS 层：隔离、调度、权限、状态管理。

## 架构总览

```
┌──────────────────────────────────────────────────────────┐
│  Python 层 — Agent 逻辑 (LangChain / LangGraph / 自定义)  │
├──────────────────────────────────────────────────────────┤
│  Cortex — Agent 语义层 (Runtime Facade + Python SDK)     │
│    ToolRegistry · AdmissionController · ToolExecutor     │
│    AgentStateStore · StorageProxy · RuntimeMetrics       │
├────────────┬────────────────┬────────────────────────────┤
│  Cell      │  Nexus         │  Engram                    │
│  空间隔离   │  时间调度       │  语义存储                   │
│  容器/cgroup│  线程池/协程    │  向量索引/KV                │
└────────────┴────────────────┴────────────────────────────┘
```

| 模块 | 定位 | C++ 标准 | 版本 |
|------|------|---------|------|
| **Cell** | 轻量级 Linux 容器库（namespace/cgroup/seccomp） | C++20 | v0.4 |
| **Nexus** | C++20 异步任务框架（ThreadPool/EventLoop/协程） | C++20 | v0.1.0 |
| **Engram** | 语义文件系统（RocksDB + FAISS 向量检索） | C++23 | Phase 0 |
| **Cortex** | Agent OS Runtime（整合 Cell + Nexus + Engram） | C++20 | v0.4.0 |
| **Playground** | 集成演示 & Agent 交互式 Demo | C++20 | — |

---

## 环境要求

### 操作系统

- **Linux**（必须）— Cell 依赖 Linux 内核特性（namespace、cgroup、seccomp-bpf）
- 推荐：Ubuntu 22.04+ / Debian 12+

### 编译器

| 要求 | 最低版本 | 推荐版本 |
|------|---------|---------|
| **GCC** | 13+ | 13.2+ |
| CMake | 3.20+ | 3.28+ |

> Engram 使用 C++23，需要 GCC 13+。其他模块 C++20 即可。

### Python

| 要求 | 版本 |
|------|------|
| **Python** | ≥ 3.12 |
| **uv**（推荐） | 最新 |

### 系统依赖

```bash
# ── 编译工具链 ──
sudo apt-get update
sudo apt-get install -y \
    build-essential gcc-13 g++-13 cmake ninja-build git curl

# ── Engram 依赖（RocksDB + FAISS）──
sudo apt-get install -y \
    libsnappy-dev libzstd-dev liblz4-dev libz-dev \
    libopenblas-dev libomp-dev libssl-dev

# ── Cell 容器隔离（可选，Full 隔离模式需要）──
# 确保内核支持 user namespace:
sysctl kernel.unprivileged_userns_clone  # 需为 1
# 如未启用:
# sudo sysctl -w kernel.unprivileged_userns_clone=1
```

### 可选依赖

| 工具 | 用途 | 安装 |
|------|------|------|
| Docker | Cell rootfs 准备 | `apt install docker.io` |
| clang-format | 代码格式化 | `apt install clang-format` |
| valgrind | 内存检查 | `apt install valgrind` |
| perf | 性能分析 | `apt install linux-tools-common` |

---

## 快速开始

### 1. 克隆仓库

```bash
git clone --recursive <repo-url> Agent
cd Agent
```

> 如果忘记加 `--recursive`，需补充拉取 submodule：
> ```bash
> git submodule update --init --recursive
> ```

### 2. Python 环境

```bash
# 推荐使用 uv
curl -LsSf https://astral.sh/uv/install.sh | sh

cd /path/to/Agent
uv venv .venv
source .venv/bin/activate
uv pip install -e .
```

<details>
<summary>如果不使用 uv</summary>

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```
</details>

### 3. 构建 C++ 模块

所有模块使用 CMake Presets，统一的构建流程：

```bash
# ── Cell ──
cd Cell
cmake --preset linux-gcc-debug
cmake --build build/linux-gcc-debug -j$(nproc)
cd ..

# ── Nexus ──
cd Nexus
cmake --preset linux-gcc-debug
cmake --build build/linux-gcc-debug -j$(nproc)
cd ..

# ── Engram ──
cd Engram
cmake --preset linux-gcc-debug
cmake --build build/linux-gcc-debug -j$(nproc)
cd ..

# ── Cortex（会自动构建 Cell + Nexus + Engram 作为子库）──
cd Cortex
cmake --preset linux-gcc-debug
cmake --build build/linux-gcc-debug -j$(nproc)
cd ..
```

> **只构建 Cortex 即可**：Cortex 的 CMake 会通过 `add_subdirectory` 自动构建 Cell、Nexus、Engram。
> 单独构建各模块仅在独立开发/调试时需要。

### 4. 运行测试

```bash
# ── Cell C++ 测试 ──
cd Cell
ctest --test-dir build/linux-gcc-debug
cd ..

# ── Nexus C++ 测试 ──
cd Nexus
ctest --test-dir build/linux-gcc-debug
cd ..

# ── Cortex C++ 测试 ──
cd Cortex
ctest --test-dir build/linux-gcc-debug -L user-tests

# ── Cortex Python 测试 ──
cd build/linux-gcc-debug
python3 -m pytest ../../tests_py/ -v
cd ../..
```

### 5. 验证安装

```bash
# 快速验证 Cortex Python binding 可用
cd Cortex/build/linux-gcc-debug
python3 -c "import cortex_py; print('cortex_py OK, version:', cortex_py.__version__)"
```

---

## 各模块构建详情

### Cell — 容器库

```bash
cd Cell

# Debug
cmake --preset linux-gcc-debug
cmake --build build/linux-gcc-debug -j$(nproc)
ctest --test-dir build/linux-gcc-debug

# Release
cmake --preset linux-gcc-release
cmake --build build/linux-gcc-release -j$(nproc)
```

**rootfs 准备**（Full 隔离模式需要）：

```bash
# 使用 Docker 方式（推荐）
./scripts/prepare_rootfs.sh ./rootfs/alpine

# 或手动下载 Alpine minirootfs（无 Docker 环境）
./scripts/prepare_rootfs.sh ./rootfs/alpine  # 自动 fallback 到 curl 下载
```

**CMake 选项：**

| 选项 | 默认 | 说明 |
|------|------|------|
| `CELL_BUILD_TESTS` | ON | 编译 C++ 测试 |
| `CELL_BUILD_LEARNING` | ON | 编译教程示例 |
| `CELL_BUILD_BENCHMARKS` | ON | 编译性能基准 |

**权限说明：**
- `IsolationLevel::None` — 无需额外权限
- `IsolationLevel::Partial` — 需要 user namespace 支持（`kernel.unprivileged_userns_clone=1`）
- `IsolationLevel::Full` — 需要 root 权限或 CAP_SYS_ADMIN

---

### Nexus — 异步框架

```bash
cd Nexus

# Linux
cmake --preset linux-gcc-debug
cmake --build build/linux-gcc-debug -j$(nproc)
ctest --test-dir build/linux-gcc-debug
```

<details>
<summary>Windows（MSVC）</summary>

```powershell
cmake --preset windows-msvc-release
cmake --build --preset build-release
ctest --preset test-release
```
</details>

**CMake 选项：**

| 选项 | 默认 | 说明 |
|------|------|------|
| `NEXUS_BUILD_TESTS` | ON | 编译测试（114 tests） |
| `NEXUS_BUILD_EXAMPLES` | OFF | 编译示例程序 |
| `NEXUS_BUILD_BENCHMARKS` | ON | 编译性能基准 |

> Nexus 是纯 C++20 标准库实现，无外部依赖。

---

### Engram — 语义文件系统

```bash
cd Engram

cmake --preset linux-gcc-debug
cmake --build build/linux-gcc-debug -j$(nproc)
ctest --test-dir build/linux-gcc-debug
```

**系统依赖（构建前必须安装）：**

```bash
sudo apt-get install -y \
    libsnappy-dev libzstd-dev liblz4-dev libz-dev \
    libopenblas-dev libomp-dev
```

**FetchContent 依赖（自动下载）：**

| 依赖 | 版本 | 用途 |
|------|------|------|
| Google Test | v1.14.0 | C++ 测试 |
| RocksDB | v9.10.0 | 元数据 KV 存储 |
| FAISS | v1.9.0 | 向量相似度搜索 |
| pybind11 | v2.13.0 | C++/Python 桥接 |
| Google Benchmark | v1.8.5 | 性能基准（可选） |

> ⚠️ RocksDB 和 FAISS 首次构建通过源码编译，耗时较长（约 5-15 分钟）。后续构建会使用缓存。

**CMake 选项：**

| 选项 | 默认 | 说明 |
|------|------|------|
| `ENGRAM_BUILD_TESTS` | ON | 编译 C++ 测试 |
| `ENGRAM_BUILD_BENCHMARKS` | OFF | 编译性能基准 |
| `ENGRAM_BUILD_PYTHON` | ON | 编译 pybind11 模块 |

---

### Cortex — Agent Runtime

```bash
cd Cortex

# Debug（含测试 + 示例 + Python binding）
cmake --preset linux-gcc-debug
cmake --build build/linux-gcc-debug -j$(nproc)

# C++ 测试
ctest --test-dir build/linux-gcc-debug -L user-tests

# Python 测试
cd build/linux-gcc-debug
python3 -m pytest ../../tests_py/ -v
```

**FetchContent 依赖（自动下载）：**

| 依赖 | 版本 | 用途 |
|------|------|------|
| nlohmann/json | v3.11.3 | JSON 序列化 |
| pybind11 | v2.12.0 | C++/Python binding |

**子库依赖（通过 libs/ 目录）：**

| 子库 | 路径 | 说明 |
|------|------|------|
| Cell | `libs/cell` | 容器隔离 |
| Nexus | `libs/nexus-async` | 异步调度 |
| Engram | `libs/engram` | 语义存储 |

**CMake 选项：**

| 选项 | 默认 | 说明 |
|------|------|------|
| `CORTEX_BUILD_TESTS` | ON | 编译 C++ 测试 |
| `CORTEX_BUILD_EXAMPLES` | ON | 编译教程示例 |
| `CORTEX_BUILD_BENCHMARKS` | OFF | 编译性能基准 |
| `CORTEX_BUILD_PYTHON` | ON | 编译 cortex_py.so |

**Benchmark：**

```bash
# C++ benchmark
cmake --preset linux-gcc-debug -DCORTEX_BUILD_BENCHMARKS=ON
cmake --build build/linux-gcc-debug --target bench_cortex
./build/linux-gcc-debug/benchmarks/bench_cortex

# Python benchmark
cd build/linux-gcc-debug
python3 ../../benchmarks/bench_cortex.py
```

---

### Playground — 集成演示

```bash
cd Playground

cmake --preset linux-gcc-debug
cmake --build build/linux-gcc-debug -j$(nproc)

# 运行 Nexus demo（无需 root）
./build/linux-gcc-debug/demo_nexus

# 运行 Cortex demo（无需 root）
./build/linux-gcc-debug/demo_cortex

# 运行带容器执行的 demo（需要配置好 rootfs）
sudo ./build/linux-gcc-debug/demo_cortex --exec
```

**Agent File Demo（Python 交互式 Agent）：**

```bash
# 前置：确保 Cortex 已构建、Python 环境已激活
source .venv/bin/activate

# 设置 LLM API
export OPENAI_API_KEY="your-key"
export OPENAI_BASE_URL="https://api.openai.com/v1"  # 或其他兼容 API
export OPENAI_MODEL="gpt-4"

cd Playground/agent-file-demo
python main.py
```

---

## 项目结构

```
Agent/
├── pyproject.toml          # 统一 Python 依赖
├── .venv/                  # Python 虚拟环境
├── README.md               # ← 本文档
│
├── Cell/                   # 容器隔离库
│   ├── libcell/            #   核心库源码
│   ├── scripts/            #   rootfs 准备脚本
│   └── doc/                #   设计文档
│
├── Nexus/                  # 异步任务框架
│   ├── include/nexus/      #   公共头文件
│   ├── src/                #   实现
│   └── doc/                #   手册
│
├── Engram/                 # 语义文件系统
│   ├── engine/             #   C++ 存储引擎
│   ├── python/engram/      #   Python 语义层
│   └── doc/                #   设计文档
│
├── Cortex/                 # Agent Runtime（整合层）
│   ├── include/cortex/     #   公共头文件
│   ├── src/                #   C++ 实现
│   ├── python/cortex/      #   Python SDK
│   ├── tests/              #   C++ 测试
│   ├── tests_py/           #   Python 测试
│   └── libs/               #   子库 (cell, nexus-async, engram)
│
├── Playground/             # 集成演示
│   ├── src/                #   C++ Demo
│   └── agent-file-demo/    #   Python Agent Demo
│
└── Backup/                 # Git bundle 备份
```

---

## 常见问题

### Q: 只想尝试 Cortex 的 Python SDK，最少需要构建什么？

只需构建 Cortex（会自动拉起 Cell + Nexus + Engram）：

```bash
source .venv/bin/activate
cd Cortex
cmake --preset linux-gcc-debug
cmake --build build/linux-gcc-debug -j$(nproc)
cd build/linux-gcc-debug
python3 -c "import cortex_py; print('OK')"
```

### Q: 构建 Engram 时 RocksDB/FAISS 编译太慢？

这是首次 FetchContent 下载 + 源码编译导致的。后续增量构建很快。可以只关闭不需要的模块：

```bash
cmake --preset linux-gcc-debug -DENGRAM_BUILD_BENCHMARKS=OFF
```

### Q: Cell 需要 root 权限吗？

- `IsolationLevel::None` — 不需要
- `IsolationLevel::Partial` — 不需要 root，但需要内核启用 user namespace
- `IsolationLevel::Full` — 需要 root 或 `CAP_SYS_ADMIN`
- Cortex v0.3.0+ 支持 **Rootless 模式**，普通用户可运行 Partial 隔离

```bash
# 检查 user namespace 是否启用
cat /proc/sys/kernel/unprivileged_userns_clone
# 1 = 已启用，0 = 未启用

# 临时启用
sudo sysctl -w kernel.unprivileged_userns_clone=1
```

### Q: Nexus 能在 Windows 上构建吗？

可以。Nexus 是纯 C++20 标准库实现，支持 MSVC 2022：

```powershell
cmake --preset windows-msvc-release
cmake --build --preset build-release
```

其他模块（Cell、Engram、Cortex）仅支持 Linux。

### Q: Python 测试报 `ModuleNotFoundError: cortex_py`？

需要在 Cortex 的 build 目录下运行，或将 `.so` 文件所在目录加入 `PYTHONPATH`：

```bash
cd Cortex/build/linux-gcc-debug
python3 -m pytest ../../tests_py/ -v

# 或
export PYTHONPATH=/path/to/Agent/Cortex/build/linux-gcc-debug/python:$PYTHONPATH
```

---

## 文档索引

| 文档 | 路径 |
|------|------|
| Cell 设计文档 | `Cell/doc/09-ContainerLib设计文档.md` |
| Nexus 实战手册 | `Nexus/doc/07-C++异步任务框架实战手册.md` |
| Cortex 设计文档 | `Cortex/doc/08-Cortex设计文档.md` |
| Engram 设计文档 | `Engram/doc/10-LSFS语义文件系统设计文档.md` |
| AIOS 内核架构 | `Cortex/doc/02-AIOS内核架构-调度与系统调用.md` |
| 项目 SOP 工作流 | `*/doc/00-SOP-项目实施工作流.md` |

## License

Private — All rights reserved.
